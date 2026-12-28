"""
Zero-dependency HTTP + Server-Sent Events (SSE) server for controlling
Royal Ultra Slots from any phone browser over the R36 Ultra Wi-Fi Hotspot.
"""
import json
import os
import socket
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")

MASTER_ACTIONS = {
    "queue_outcome",
    "clear_queue",
    "remove_queue_item",
    "set_rtp",
    "add_credits",
    "set_credits",
    "empty_credits",
    "set_jackpot",
    "set_lock_buttons",
    "set_one_button_mode",
    "show_banner",
    "celebrate",
    "fireworks",
    "toggle_qr",
    "switch_network",
    "reset_machine",
    "set_pin",
}


def get_local_ip() -> str:
    """Detect primary non-loopback IPv4 address (prefers hotspot 10.42.0.1 if up)."""
    # Try UDP socket trick first
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.2)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    # Fallback: parse `ip -4 addr` or hostname
    try:
        import subprocess
        out = subprocess.check_output(["ip", "-4", "-o", "addr", "show"], text=True, timeout=1.5)
        ips = []
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 4:
                ip = parts[3].split("/")[0]
                if not ip.startswith("127."):
                    ips.append(ip)
        for ip in ips:
            if ip.startswith("10.42."):
                return ip
        if ips:
            return ips[0]
    except Exception:
        pass
    return "127.0.0.1"


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _make_handler(engine):
    index_path = os.path.join(WEB_DIR, "index.html")

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):
            # Keep console logs clean on ArkOS
            return

        def _send_json(self, obj: dict, status=HTTPStatus.OK):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Master-Pin")
            self.end_headers()

        def do_GET(self):
            path = self.path.split("?", 1)[0]

            if path == "/" or path == "/index.html":
                try:
                    with open(index_path, "rb") as f:
                        data = f.read()
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-cache")
                    self.end_headers()
                    self.wfile.write(data)
                except Exception as e:
                    self._send_json({"error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)
                return

            if path == "/api/state":
                self._send_json(engine.snapshot())
                return

            if path == "/api/events":
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.send_header("X-Accel-Buffering", "no")
                self.end_headers()

                last_ver = -1
                try:
                    while True:
                        snap = engine.snapshot()
                        ver = snap["version"]
                        if ver != last_ver:
                            last_ver = ver
                            payload = f"data: {json.dumps(snap, ensure_ascii=False)}\n\n".encode("utf-8")
                            self.wfile.write(payload)
                            self.wfile.flush()
                        else:
                            # Keepalive comment for mobile Safari/Chrome
                            self.wfile.write(b": ping\n\n")
                            self.wfile.flush()

                        with engine.event_cond:
                            engine.event_cond.wait_for(lambda: engine.version != last_ver, timeout=8.0)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return

            # Captive portal / unknown paths -> redirect to root app
            self.send_response(HTTPStatus.FOUND)
            self.send_header("Location", "/")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if path != "/api/action":
                self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
                return

            length = int(self.headers.get("Content-Length", "0") or "0")
            raw = self.rfile.read(min(length, 65536)) if length > 0 else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except Exception:
                self._send_json({"error": "JSON inválido"}, HTTPStatus.BAD_REQUEST)
                return

            action = str(body.get("action", ""))
            pin = str(body.get("pin", "") or self.headers.get("X-Master-Pin", ""))

            # Verify Master PIN if set
            if action == "verify_pin":
                ok = (not engine.master_pin) or (pin == engine.master_pin)
                self._send_json({"ok": ok, "pin_enabled": bool(engine.master_pin)})
                return

            if action in MASTER_ACTIONS and engine.master_pin and pin != engine.master_pin:
                self._send_json({"ok": False, "error": "PIN incorrecto", "need_pin": True}, HTTPStatus.FORBIDDEN)
                return

            # Dispatch action
            try:
                if action == "spin":
                    engine.enqueue_command("spin")
                elif action == "bet_up":
                    engine.adjust_bet(+1)
                elif action == "bet_down":
                    engine.adjust_bet(-1)
                elif action == "set_bet_idx":
                    engine.set_bet_index(int(body.get("value", 0)))
                elif action == "set_lines":
                    engine.set_lines_value(int(body.get("value", 20)))
                elif action == "max_bet":
                    engine.set_max_bet()
                elif action == "toggle_auto":
                    with engine.lock:
                        engine.auto_spin = not engine.auto_spin
                        engine._notify()
                elif action == "set_audio":
                    muted = body.get("muted") if "muted" in body else None
                    volume = body.get("volume") if "volume" in body else None
                    engine.set_audio(muted=muted, volume=volume)
                    engine.enqueue_command("audio_changed")

                # Master Control actions
                elif action == "queue_outcome":
                    mode = str(body.get("mode", ""))
                    replace_next = bool(body.get("replace", False))
                    if not engine.queue_outcome(mode, replace_next=replace_next):
                        self._send_json({"ok": False, "error": "Resultado inválido"}, HTTPStatus.BAD_REQUEST)
                        return
                elif action == "clear_queue":
                    engine.clear_queue()
                elif action == "remove_queue_item":
                    engine.remove_queue_item(int(body.get("index", 0)))
                elif action == "set_rtp":
                    engine.set_rtp(int(body.get("value", 96)))
                elif action == "add_credits":
                    engine.add_credits(int(body.get("amount", 0)))
                elif action == "set_credits":
                    engine.set_credits(int(body.get("amount", 0)))
                elif action == "empty_credits":
                    engine.set_credits(0)
                elif action == "set_jackpot":
                    engine.set_jackpot(int(body.get("amount", 25000)))
                elif action == "set_lock_buttons":
                    engine.set_buttons_locked(bool(body.get("locked", False)))
                elif action == "set_one_button_mode":
                    engine.set_one_button_mode(bool(body.get("enabled", True)))
                elif action == "show_banner":
                    engine.set_custom_banner(str(body.get("text", "")), float(body.get("duration", 10.0)))
                elif action == "celebrate":
                    engine.enqueue_command("celebrate", {
                        "title": str(body.get("title", "¡FELIZ AÑO 2027!")),
                        "sub": str(body.get("sub", "FIN DE AÑO 2026 · 2027")),
                        "amount": int(body.get("amount", 0)),
                    })
                elif action == "fireworks":
                    engine.enqueue_command("fireworks")
                elif action == "toggle_qr":
                    with engine.lock:
                        engine.show_qr_overlay = not engine.show_qr_overlay
                        engine._notify()
                    engine.enqueue_command("refresh_network")
                elif action == "switch_network":
                    engine.enqueue_command("switch_network", {"mode": str(body.get("mode", "hotspot"))})
                elif action == "reset_machine":
                    engine.reset_machine()
                elif action == "set_pin":
                    new_pin = str(body.get("new_pin", "")).strip()[:8]
                    with engine.lock:
                        engine.master_pin = new_pin
                        engine._notify()
                    engine.save_state()
                else:
                    self._send_json({"ok": False, "error": f"Acción desconocida: {action}"}, HTTPStatus.BAD_REQUEST)
                    return

                self._send_json({"ok": True, "state": engine.snapshot()})
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    return Handler


class SlotWebServer:
    def __init__(self, engine, host="0.0.0.0", port=8080):
        self.engine = engine
        self.host = host
        self.port = port
        self.httpd = None
        self.thread = None

    def start(self):
        handler = _make_handler(self.engine)
        self.httpd = _QuietThreadingHTTPServer((self.host, self.port), handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.4}, daemon=True)
        self.thread.start()

    def stop(self):
        if self.httpd:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            except Exception:
                pass
            self.httpd = None
