#!/usr/bin/env python3
"""
Royal Ultra Slots — Main 720x720 SDL2 Game Loop for R36 Ultra (ArkOS / PortMaster)
60 FPS hardware-accelerated 5-reel x 3-row, 20-payline modern casino slot machine
with real-time phone control (Remote Player + Master Admin Panel) over Wi-Fi Hotspot.
"""
import argparse
import math
import os
import random
import signal
import subprocess
import sys
import threading
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")
STATE_PATH = os.path.join(BASE_DIR, "state.json")

from audio_synth import CasinoAudio
from qr_gen import make_qr_matrix
from sdl2_runtime import (
    SDL2Runtime,
    SDL_BLENDMODE_ADD,
    SDL_CONTROLLER_AXIS_LEFTX,
    SDL_CONTROLLER_AXIS_LEFTY,
    SDL_CONTROLLER_BUTTON_A,
    SDL_CONTROLLER_BUTTON_B,
    SDL_CONTROLLER_BUTTON_BACK,
    SDL_CONTROLLER_BUTTON_DPAD_DOWN,
    SDL_CONTROLLER_BUTTON_DPAD_LEFT,
    SDL_CONTROLLER_BUTTON_DPAD_RIGHT,
    SDL_CONTROLLER_BUTTON_DPAD_UP,
    SDL_CONTROLLER_BUTTON_LEFTSHOULDER,
    SDL_CONTROLLER_BUTTON_RIGHTSHOULDER,
    SDL_CONTROLLER_BUTTON_START,
    SDL_CONTROLLER_BUTTON_X,
    SDL_CONTROLLER_BUTTON_Y,
    SDL_HAT_DOWN,
    SDL_HAT_LEFT,
    SDL_HAT_RIGHT,
    SDL_HAT_UP,
    SDLK_DOWN,
    SDLK_ESCAPE,
    SDLK_LEFT,
    SDLK_RETURN,
    SDLK_RIGHT,
    SDLK_SPACE,
    SDLK_UP,
    SDLK_b,
    SDLK_m,
    SDLK_q,
    SDLK_x,
    SDLK_y,
)
from slot_engine import (
    PAYLINES,
    PAYLINE_COLORS,
    PAYTABLE,
    SYMBOLS,
    SYMBOL_LABELS,
    SlotEngine,
)
from web_server import SlotWebServer, get_local_ip

# Layout constants (720x720 1:1 R36 Ultra display)
SCREEN_W = 720
SCREEN_H = 720
BAY_X = 42
BAY_Y = 120
CELL_W = 124
CELL_H = 124
REEL_GAP = 4
BAY_W = 5 * CELL_W + 4 * REEL_GAP   # 636
BAY_H = 3 * CELL_H                   # 372


def reel_x(col: int) -> int:
    return BAY_X + col * (CELL_W + REEL_GAP)


def cell_center(col: int, row: int):
    return (reel_x(col) + CELL_W // 2, BAY_Y + row * CELL_H + CELL_H // 2)


def fmt_num(n: int) -> str:
    return f"{int(n):,}"


class ReelStrip:
    """Physics-driven single reel column with anticipation kickback and elastic stop bounce."""

    def __init__(self, col: int, initial_syms):
        self.col = col
        self.visible = list(initial_syms)  # [top, mid, bot]
        self.target = list(initial_syms)
        self.state = "idle"  # idle | kick | spin | bounce
        self.timer = 0.0
        self.stop_at = 0.0
        self.scroll_px = 0.0
        self.speed = 1850.0
        self.bounce_t = 0.0
        self.offset_y = 0.0
        self.strip = []
        self.strip_idx = 0
        self.anticipation = False
        self.just_stopped = False

    def start_spin(self, target_syms, stop_delay: float, anticipation: bool = False):
        self.target = list(target_syms)
        self.state = "kick"
        self.timer = 0.0
        self.stop_at = stop_delay
        self.scroll_px = 0.0
        self.bounce_t = 0.0
        self.offset_y = 0.0
        self.anticipation = anticipation
        self.just_stopped = False
        # Build a scrolling random strip
        self.strip = [random.choice(SYMBOLS) for _ in range(32)]
        self.strip_idx = 0

    def force_stop(self):
        if self.state in ("kick", "spin"):
            self.visible = list(self.target)
            self.state = "bounce"
            self.bounce_t = 0.0
            self.offset_y = 16.0
            self.just_stopped = True

    def update(self, dt: float) -> bool:
        """Return True on the exact frame the reel lands."""
        self.just_stopped = False
        if self.state == "idle":
            self.offset_y = 0.0
            return False

        self.timer += dt
        if self.state == "kick":
            # Brief upward recoil for physical weight feel
            dur = 0.085
            p = min(1.0, self.timer / dur)
            self.offset_y = -18.0 * math.sin(p * math.pi * 0.5)
            if self.timer >= dur:
                self.state = "spin"
                self.scroll_px = 0.0
            return False

        if self.state == "spin":
            spd = self.speed * (1.18 if self.anticipation else 1.0)
            self.scroll_px += spd * dt
            while self.scroll_px >= CELL_H:
                self.scroll_px -= CELL_H
                self.strip_idx = (self.strip_idx + 1) % len(self.strip)
                new_top = self.strip[self.strip_idx]
                self.visible = [new_top, self.visible[0], self.visible[1]]
            self.offset_y = self.scroll_px
            if self.timer >= self.stop_at:
                self.visible = list(self.target)
                self.state = "bounce"
                self.bounce_t = 0.0
                self.offset_y = 18.0
                self.just_stopped = True
                return True
            return False

        if self.state == "bounce":
            self.bounce_t += dt
            dur = 0.22
            if self.bounce_t >= dur:
                self.state = "idle"
                self.offset_y = 0.0
            else:
                p = self.bounce_t / dur
                self.offset_y = 18.0 * math.exp(-5.5 * p) * math.cos(p * math.pi * 1.5)
            return False
        return False


class Particle:
    __slots__ = ("kind", "x", "y", "vx", "vy", "angle", "vangle", "size", "life", "max_life", "color")

    def __init__(self, kind, x, y, vx, vy, size=32, life=1.4, color=(255, 225, 110)):
        self.kind = kind
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.angle = random.uniform(0, 360)
        self.vangle = random.uniform(-320, 320)
        self.size = size
        self.life = life
        self.max_life = life
        self.color = color


class RoyalUltraApp:
    def __init__(self, fullscreen=False, port=8080, hotspot_script=None):
        self.fullscreen = fullscreen
        self.port = port
        self.hotspot_script = hotspot_script
        self.running = True

        self.rt = SDL2Runtime(SCREEN_W, SCREEN_H, "Royal Ultra Slots 777", fullscreen=fullscreen)
        self.audio = CasinoAudio(self.rt)
        self.engine = SlotEngine(STATE_PATH)
        self.audio.muted = self.engine.muted
        self.audio.volume = self.engine.volume

        # Load textures & bitmap fonts
        self.bg_tex = self.rt.load_zimg(os.path.join(ASSETS_DIR, "bg_cabinet.zimg"))
        self.shade_tex = self.rt.load_zimg(os.path.join(ASSETS_DIR, "reel_shade.zimg"))
        self.coin_tex = self.rt.load_zimg(os.path.join(ASSETS_DIR, "coin.zimg"))
        self.spark_tex = self.rt.load_zimg(os.path.join(ASSETS_DIR, "spark.zimg"))
        self.spark_tex.set_blend(SDL_BLENDMODE_ADD)

        self.sym_tex = {}
        for s in SYMBOLS:
            self.sym_tex[s] = self.rt.load_zimg(os.path.join(ASSETS_DIR, f"sym_{s.lower()}.zimg"))

        self.f_small = self.rt.load_font(ASSETS_DIR, "font_small")
        self.f_ui = self.rt.load_font(ASSETS_DIR, "font_ui")
        self.f_med = self.rt.load_font(ASSETS_DIR, "font_med")
        self.f_title = self.rt.load_font(ASSETS_DIR, "font_title")
        self.f_big = self.rt.load_font(ASSETS_DIR, "font_big")

        # Reels
        self.reels = [ReelStrip(c, self.engine.grid[c]) for c in range(5)]
        self.active_spin = None
        self.anticipation_reel = None
        self.tick_accum = 0.0

        # Animations & celebration state
        self.elapsed = 0.0
        self.particles = []
        self.win_display_timer = 0.0
        self.win_cycle_idx = 0
        self.displayed_win = 0.0
        self.target_win = 0
        self.celebration = None  # dict: {title, sub, amount, timer, dur, color}
        self.status_msg = "¡BIENVENIDO! PULSA [A] PARA GIRAR"
        self.status_color = (255, 232, 145)
        self.auto_delay = 0.0
        self.flash_button = {}  # btn_name -> timer

        # Modals
        self.show_paytable = False
        self.qr_cache_key = None
        self.qr_wifi_mat = None
        self.qr_url_mat = None

        # Exit combo tracking (START + SELECT)
        self.held_start = False
        self.held_select = False
        self.axis_cooldown = 0.0

        # Refresh network info & start web server
        self._refresh_network_info()
        self.web_server = SlotWebServer(self.engine, host="0.0.0.0", port=self.port)
        self.web_server.start()

    def _refresh_network_info(self):
        """Read hotspot status file (if launcher created one) or detect active LAN IP."""
        info_file = os.path.join(BASE_DIR, ".netinfo")
        mode = "wifi"
        ssid = ""
        password = ""
        ip = get_local_ip()
        status = "Wi-Fi conectado"

        if os.path.exists(info_file):
            try:
                kv = {}
                with open(info_file, "r", encoding="utf-8") as f:
                    for line in f:
                        if "=" in line:
                            k, v = line.strip().split("=", 1)
                            kv[k.strip()] = v.strip()
                mode = kv.get("MODE", mode)
                ssid = kv.get("SSID", ssid)
                password = kv.get("PASSWORD", password)
                if kv.get("IP"):
                    ip = kv["IP"]
                status = kv.get("STATUS", status)
            except Exception:
                pass

        with self.engine.lock:
            self.engine.network_info = {
                "mode": mode,
                "ssid": ssid,
                "password": password,
                "ip": ip,
                "port": self.port,
                "url": f"http://{ip}:{self.port}",
                "status": status,
            }
            self.engine._notify()
        self._rebuild_qrs()

    def _rebuild_qrs(self):
        ni = self.engine.network_info
        key = (ni.get("mode"), ni.get("ssid"), ni.get("password"), ni.get("url"))
        if key == self.qr_cache_key:
            return
        self.qr_cache_key = key
        url = ni.get("url", f"http://10.42.0.1:{self.port}")
        self.qr_url_mat = make_qr_matrix(url)
        if ni.get("mode") == "hotspot" and ni.get("ssid"):
            wifi_str = f"WIFI:T:WPA;S:{ni['ssid']};P:{ni.get('password', '')};;"
            self.qr_wifi_mat = make_qr_matrix(wifi_str)
        else:
            self.qr_wifi_mat = None

    def _switch_network_mode(self, target_mode: str):
        if not self.hotspot_script or not os.path.exists(self.hotspot_script):
            self.status_msg = "CAMBIO DE RED DISPONIBLE EN R36 ULTRA"
            return

        def worker():
            try:
                cmd = ["bash", self.hotspot_script, "start" if target_mode == "hotspot" else "wifi"]
                subprocess.run(cmd, timeout=20, check=False)
            except Exception:
                pass
            self._refresh_network_info()

        self.engine.network_info["status"] = "Cambiando red..."
        threading.Thread(target=worker, daemon=True).start()

    # --- Particle spawners ---
    def spawn_coins(self, count: int, origin_y: int = 380):
        for _ in range(count):
            x = random.uniform(140, 580)
            vx = random.uniform(-220, 220)
            vy = random.uniform(-560, -240)
            sz = random.randint(24, 40)
            self.particles.append(Particle("coin", x, origin_y, vx, vy, size=sz, life=random.uniform(1.3, 2.2)))

    def spawn_sparks(self, cx: int, cy: int, count: int = 12, color=(255, 235, 135)):
        for _ in range(count):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(45, 210)
            self.particles.append(
                Particle("spark", cx, cy, math.cos(ang) * spd, math.sin(ang) * spd,
                         size=random.randint(20, 42), life=random.uniform(0.45, 0.95), color=color)
            )

    # --- Spin orchestration ---
    def start_spin(self, source: str = "console"):
        if self.active_spin is not None:
            # Fast-stop reels if user presses Spin again
            for r in self.reels:
                r.force_stop()
            return

        # Dismiss celebration if active
        if self.celebration and self.celebration["timer"] > 0.35:
            self.celebration = None

        pkg = self.engine.prepare_spin(source=source)
        if not pkg:
            return
        if "error" in pkg:
            self.audio.play("error")
            self.status_msg = "¡SIN CRÉDITOS! RECARGA DESDE TU TELÉFONO"
            self.status_color = (255, 110, 110)
            self.engine.auto_spin = False
            return

        self.active_spin = pkg
        self.anticipation_reel = None
        self.celebration = None
        self.displayed_win = 0.0
        self.target_win = 0
        self.win_display_timer = 0.0
        self.flash_button["A"] = 0.20

        self.audio.play("spin_start", interrupt=True)
        if pkg["is_free"]:
            self.status_msg = f"GIRO GRATIS (×{pkg['multiplier']}) · QUEDAN {self.engine.free_spins}"
            self.status_color = (110, 255, 190)
        else:
            self.status_msg = "¡BUENA SUERTE! GIRANDO RODILLOS..."
            self.status_color = (255, 235, 155)

        ant_from = pkg.get("anticipation_from")
        base_delays = [0.72, 1.02, 1.32, 1.62, 1.92]
        extra = 0.0
        for c in range(5):
            is_ant = (ant_from is not None and c >= ant_from)
            if is_ant:
                extra += 0.65
            self.reels[c].start_spin(pkg["grid"][c], base_delays[c] + extra, anticipation=is_ant)

    def _on_spin_finished(self):
        pkg = self.active_spin
        self.active_spin = None
        self.anticipation_reel = None
        self.engine.finalize_spin(pkg)

        ev = pkg["eval"]
        total_win = ev["total_win"]
        self.target_win = total_win
        self.displayed_win = 0.0
        self.win_display_timer = 0.0
        self.win_cycle_idx = 0

        if ev["is_jackpot"]:
            self.audio.play("jackpot", interrupt=True)
            self.spawn_coins(75, 420)
            for c in range(5):
                cx, cy = cell_center(c, 1)
                self.spawn_sparks(cx, cy, 18, (255, 215, 70))
            self.celebration = {
                "title": "¡GRAND JACKPOT!",
                "sub": "5× TRIPLE 777",
                "amount": total_win,
                "timer": 0.0,
                "dur": 5.5,
                "color": (255, 215, 50),
                "accent": (255, 65, 75),
            }
            self.status_msg = f"¡¡¡GRAND JACKPOT!!! +${fmt_num(total_win)}"
            self.status_color = (255, 225, 75)
            self.engine.auto_spin = False

        elif ev["tier"] == "mega":
            self.audio.play("jackpot", interrupt=True)
            self.spawn_coins(52, 410)
            self.celebration = {
                "title": "¡MEGA WIN!",
                "sub": f"{len(ev['line_wins'])} LÍNEAS GANADORAS",
                "amount": total_win,
                "timer": 0.0,
                "dur": 4.2,
                "color": (255, 165, 45),
                "accent": (255, 75, 195),
            }
            self.status_msg = f"¡MEGA PREMIO! +${fmt_num(total_win)}"
            self.status_color = (255, 195, 70)

        elif ev["tier"] == "big":
            self.audio.play("win_big", interrupt=True)
            self.spawn_coins(32, 400)
            self.celebration = {
                "title": "¡BIG WIN!",
                "sub": f"{len(ev['line_wins'])} LÍNEAS GANADORAS",
                "amount": total_win,
                "timer": 0.0,
                "dur": 3.2,
                "color": (90, 235, 255),
                "accent": (255, 210, 65),
            }
            self.status_msg = f"¡GRAN PREMIO! +${fmt_num(total_win)}"
            self.status_color = (110, 240, 255)

        elif ev["free_spins_awarded"] > 0:
            self.audio.play("free_spins", interrupt=True)
            self.spawn_coins(28, 380)
            for c, r in ev["scatter_positions"]:
                cx, cy = cell_center(c, r)
                self.spawn_sparks(cx, cy, 16, (95, 255, 195))
            self.celebration = {
                "title": "¡GIROS GRATIS!",
                "sub": f"+{ev['free_spins_awarded']} GIROS (×{self.engine.free_spin_mult})",
                "amount": total_win,
                "timer": 0.0,
                "dur": 3.5,
                "color": (95, 255, 190),
                "accent": (255, 225, 85),
            }
            self.status_msg = f"¡BONUS! +{ev['free_spins_awarded']} GIROS GRATIS"
            self.status_color = (110, 255, 190)

        elif total_win > 0:
            self.audio.play("win_small", interrupt=True)
            self.spawn_coins(12, 390)
            for lw in ev["line_wins"][:3]:
                for c, r in lw["cells"]:
                    cx, cy = cell_center(c, r)
                    self.spawn_sparks(cx, cy, 4, (255, 235, 130))
            first = ev["line_wins"][0]
            self.status_msg = (
                f"¡GANASTE ${fmt_num(total_win)}! · LÍNEA {first['line']}: "
                f"{first['count']}× {SYMBOL_LABELS[first['symbol']].upper()}"
            )
            self.status_color = (130, 255, 155)
        else:
            if pkg.get("forced_mode") == "near_miss":
                self.status_msg = "¡UF! ¡POR MUY POCO! INTENTA DE NUEVO"
                self.status_color = (255, 180, 95)
            elif self.engine.credits < self.engine.total_bet and self.engine.free_spins == 0:
                self.status_msg = "CRÉDITOS BAJOS · AJUSTA APUESTA O RECARGA"
                self.status_color = (255, 130, 120)
            else:
                self.status_msg = "PULSA [A] PARA GIRAR · ¡SUERTE!"
                self.status_color = (210, 200, 240)

        if ev["free_spins_awarded"] > 0 and ev["tier"] in ("big", "mega", "jackpot"):
            self.status_msg += f" (+{ev['free_spins_awarded']} GIROS GRATIS)"

        # Schedule auto-spin or free-spin continuation
        self.auto_delay = 1.65 if total_win > 0 else 0.75

    # --- Input & Remote Commands ---
    def _process_remote_commands(self):
        for cmd, payload in self.engine.pop_commands():
            if cmd == "spin":
                self.start_spin(source="phone")
            elif cmd == "celebrate":
                self.audio.play("jackpot", interrupt=True)
                self.spawn_coins(60, 410)
                text = payload.get("title", "¡FELICIDADES!")
                self.celebration = {
                    "title": text[:22],
                    "sub": payload.get("sub", "ROYAL ULTRA CASINO")[:30],
                    "amount": int(payload.get("amount", 0)),
                    "timer": 0.0,
                    "dur": 3.5,
                    "color": (255, 215, 65),
                    "accent": (255, 85, 165),
                }
            elif cmd == "audio_changed":
                self.audio.muted = self.engine.muted
                self.audio.volume = self.engine.volume
            elif cmd == "switch_network":
                self._switch_network_mode(payload.get("mode", "hotspot"))
            elif cmd == "refresh_network":
                self._refresh_network_info()

    def _handle_action(self, action: str):
        # Always allow SELECT (QR overlay) and exit combo even if buttons are locked
        if action == "toggle_qr":
            self.audio.play("click")
            self.show_paytable = False
            with self.engine.lock:
                self.engine.show_qr_overlay = not self.engine.show_qr_overlay
                self.engine._notify()
            if self.engine.show_qr_overlay:
                self._refresh_network_info()
            return

        if self.engine.show_qr_overlay:
            if action in ("back", "spin"):
                self.audio.play("click")
                with self.engine.lock:
                    self.engine.show_qr_overlay = False
                    self.engine._notify()
            elif action == "auto":
                # X inside QR overlay toggles Hotspot <-> Wi-Fi
                self.audio.play("click")
                cur = self.engine.network_info.get("mode", "hotspot")
                self._switch_network_mode("wifi" if cur == "hotspot" else "hotspot")
            return

        if self.show_paytable:
            if action in ("paytable", "back", "spin"):
                self.audio.play("click")
                self.show_paytable = False
            return

        # Respect Master Lock for gameplay actions
        if self.engine.buttons_locked:
            self.audio.play("error")
            self.status_msg = "CONTROLES EN PAUSA · ESPERANDO AL ANFITRIÓN"
            self.status_color = (255, 175, 95)
            return

        if action == "spin":
            self.start_spin(source="console")
        elif action == "bet_up":
            self.engine.adjust_bet(+1)
            self.audio.play("bet_up")
            self.flash_button["BET"] = 0.16
        elif action == "bet_down":
            self.engine.adjust_bet(-1)
            self.audio.play("bet_down")
            self.flash_button["BET"] = 0.16
        elif action == "lines_up":
            self.engine.adjust_lines(+1)
            self.audio.play("bet_up")
            self.flash_button["LINES"] = 0.16
        elif action == "lines_down":
            self.engine.adjust_lines(-1)
            self.audio.play("bet_down")
            self.flash_button["LINES"] = 0.16
        elif action == "max_bet":
            self.engine.set_max_bet()
            self.audio.play("bet_up")
            self.flash_button["MAX"] = 0.22
        elif action == "auto":
            with self.engine.lock:
                self.engine.auto_spin = not self.engine.auto_spin
                self.engine._notify()
            self.audio.play("click")
            self.flash_button["AUTO"] = 0.18
            if self.engine.auto_spin and self.active_spin is None:
                self.auto_delay = 0.15
        elif action == "paytable":
            self.audio.play("click")
            self.show_paytable = True
            self.flash_button["Y"] = 0.18
        elif action == "mute":
            self.engine.set_audio(muted=not self.engine.muted)
            self.audio.muted = self.engine.muted
        elif action == "back":
            if self.engine.auto_spin:
                with self.engine.lock:
                    self.engine.auto_spin = False
                    self.engine._notify()
                self.audio.play("click")
            elif self.celebration:
                self.celebration = None

    def _poll_inputs(self, dt: float):
        if self.axis_cooldown > 0:
            self.axis_cooldown = max(0.0, self.axis_cooldown - dt)

        for etype, val in self.rt.poll_events():
            if etype == "quit":
                self.running = False
            elif etype == "keydown":
                if val == SDLK_ESCAPE:
                    if self.show_paytable or self.engine.show_qr_overlay:
                        self.show_paytable = False
                        self.engine.show_qr_overlay = False
                    else:
                        self.running = False
                elif val in (SDLK_SPACE, SDLK_RETURN):
                    self._handle_action("spin")
                elif val == SDLK_RIGHT:
                    self._handle_action("bet_up")
                elif val == SDLK_LEFT:
                    self._handle_action("bet_down")
                elif val == SDLK_UP:
                    self._handle_action("lines_up")
                elif val == SDLK_DOWN:
                    self._handle_action("lines_down")
                elif val == SDLK_x:
                    self._handle_action("auto")
                elif val == SDLK_y:
                    self._handle_action("paytable")
                elif val == SDLK_m:
                    self._handle_action("max_bet")
                elif val == SDLK_q:
                    self._handle_action("toggle_qr")
                elif val == SDLK_b:
                    self._handle_action("back")

            elif etype == "cbtn_down":
                if val == SDL_CONTROLLER_BUTTON_START:
                    self.held_start = True
                    if self.held_select:
                        self.running = False
                    else:
                        self._handle_action("spin")
                elif val == SDL_CONTROLLER_BUTTON_BACK:
                    self.held_select = True
                    if self.held_start:
                        self.running = False
                    else:
                        self._handle_action("toggle_qr")
                elif val == SDL_CONTROLLER_BUTTON_A:
                    self._handle_action("spin")
                elif val == SDL_CONTROLLER_BUTTON_B:
                    self._handle_action("back")
                elif val == SDL_CONTROLLER_BUTTON_X:
                    self._handle_action("auto")
                elif val == SDL_CONTROLLER_BUTTON_Y:
                    self._handle_action("paytable")
                elif val == SDL_CONTROLLER_BUTTON_DPAD_RIGHT:
                    self._handle_action("bet_up")
                elif val == SDL_CONTROLLER_BUTTON_DPAD_LEFT:
                    self._handle_action("bet_down")
                elif val == SDL_CONTROLLER_BUTTON_DPAD_UP:
                    self._handle_action("lines_up")
                elif val == SDL_CONTROLLER_BUTTON_DPAD_DOWN:
                    self._handle_action("lines_down")
                elif val == SDL_CONTROLLER_BUTTON_RIGHTSHOULDER:
                    self._handle_action("max_bet")
                elif val == SDL_CONTROLLER_BUTTON_LEFTSHOULDER:
                    self._handle_action("mute")

            elif etype == "cbtn_up":
                if val == SDL_CONTROLLER_BUTTON_START:
                    self.held_start = False
                elif val == SDL_CONTROLLER_BUTTON_BACK:
                    self.held_select = False

            elif etype == "caxis" and self.axis_cooldown <= 0:
                axis, aval = val
                if axis == SDL_CONTROLLER_AXIS_LEFTX and abs(aval) > 22000:
                    self._handle_action("bet_up" if aval > 0 else "bet_down")
                    self.axis_cooldown = 0.22
                elif axis == SDL_CONTROLLER_AXIS_LEFTY and abs(aval) > 22000:
                    self._handle_action("lines_down" if aval > 0 else "lines_up")
                    self.axis_cooldown = 0.22

            # Raw joystick fallback (if SDL doesn't have a GameController mapping)
            elif etype == "jbtn_down":
                if val == 0:
                    self._handle_action("spin")
                elif val == 1:
                    self._handle_action("back")
                elif val == 2:
                    self._handle_action("auto")
                elif val == 3:
                    self._handle_action("paytable")
                elif val in (4, 6):
                    self._handle_action("mute")
                elif val in (5, 7):
                    self._handle_action("max_bet")
                elif val in (8, 10, 12, 16):
                    self._handle_action("toggle_qr")
            elif etype == "jhat":
                if val & SDL_HAT_RIGHT:
                    self._handle_action("bet_up")
                elif val & SDL_HAT_LEFT:
                    self._handle_action("bet_down")
                elif val & SDL_HAT_UP:
                    self._handle_action("lines_up")
                elif val & SDL_HAT_DOWN:
                    self._handle_action("lines_down")

    # --- Update loop ---
    def update(self, dt: float):
        self.elapsed += dt
        self._process_remote_commands()

        for k in list(self.flash_button.keys()):
            self.flash_button[k] -= dt
            if self.flash_button[k] <= 0:
                del self.flash_button[k]

        # Update reels
        if self.active_spin is not None:
            any_spinning = False
            next_ant = None
            for idx, r in enumerate(self.reels):
                landed = r.update(dt)
                if landed:
                    self.audio.play(f"stop_{idx}")
                    if "SCATTER" in r.visible:
                        self.audio.play("scatter_hit")
                        row = r.visible.index("SCATTER")
                        cx, cy = cell_center(idx, row)
                        self.spawn_sparks(cx, cy, 12, (95, 255, 195))
                    elif r.visible[1] == "777" and idx >= 1:
                        cx, cy = cell_center(idx, 1)
                        self.spawn_sparks(cx, cy, 8, (255, 215, 75))
                if r.state != "idle":
                    any_spinning = True
                    if r.state == "spin" and r.anticipation and next_ant is None:
                        # Highlight only once previous reel has stopped
                        if idx == 0 or self.reels[idx - 1].state in ("idle", "bounce"):
                            next_ant = idx

            if next_ant is not None and next_ant != self.anticipation_reel:
                self.audio.play("tension")
            self.anticipation_reel = next_ant

            # Subtle mechanical reel tick while spinning
            self.tick_accum += dt
            if self.tick_accum >= 0.085:
                self.tick_accum = 0.0
                if any(r.state == "spin" for r in self.reels):
                    self.audio.play("tick")

            if not any_spinning:
                self._on_spin_finished()
        else:
            # Idle win line cycling & rolling win count-up
            if self.target_win > 0 and self.displayed_win < self.target_win:
                step = max(20.0, self.target_win * 1.4) * dt
                self.displayed_win = min(float(self.target_win), self.displayed_win + step)

            if self.engine.last_result and self.engine.last_result["line_wins"]:
                self.win_display_timer += dt
                n_lines = len(self.engine.last_result["line_wins"])
                # First 1.2s show ALL winning lines, then cycle one by one
                if self.win_display_timer > 1.2:
                    self.win_cycle_idx = int((self.win_display_timer - 1.2) / 1.35) % (n_lines + 1)

            # Auto-spin or auto-continue free spins
            if self.celebration is None and (self.engine.auto_spin or self.engine.free_spins > 0):
                self.auto_delay -= dt
                if self.auto_delay <= 0 and not self.show_paytable and not self.engine.show_qr_overlay:
                    if self.engine.free_spins > 0 or self.engine.credits >= self.engine.total_bet:
                        self.start_spin(source="auto")
                    else:
                        self.engine.auto_spin = False

        # Celebration banner update
        if self.celebration:
            self.celebration["timer"] += dt
            if self.celebration["timer"] >= self.celebration["dur"]:
                self.celebration = None

        # Particles physics
        alive = []
        for p in self.particles:
            p.life -= dt
            if p.life <= 0:
                continue
            p.x += p.vx * dt
            p.y += p.vy * dt
            if p.kind == "coin":
                p.vy += 980.0 * dt
            else:
                p.vx *= (1.0 - 1.6 * dt)
                p.vy *= (1.0 - 1.6 * dt)
            p.angle += p.vangle * dt
            alive.append(p)
        self.particles = alive

    # --- Rendering ---
    def render(self):
        rt = self.rt
        rt.clear(10, 6, 22, 255)

        # 1. Luxury cabinet backdrop
        rt.blit(self.bg_tex, 0, 0)

        # 2. Animated marquee LED bulbs along top border
        self._draw_marquee_lights()

        # 3. Top Header: Title + Progressive Jackpot + Free Spins badge + Subtle Wi-Fi dot
        self.f_title.draw("ROYAL ULTRA", 360, 14, (255, 224, 92), align="center", shadow=True)
        # Jackpot value inside gold pill
        jp_text = f"JACKPOT  ${fmt_num(self.engine.jackpot_pool)}"
        jp_pulse = int(215 + 40 * math.sin(self.elapsed * 4.5))
        self.f_ui.draw(jp_text, 360, 60, (255, jp_pulse, 85), align="center", shadow=True)

        # Free spins pill (left side of marquee when active)
        if self.engine.free_spins > 0:
            rt.fill_rect(34, 56, 178, 28, (14, 95, 62), 235)
            rt.draw_rect(34, 56, 178, 28, (110, 255, 195), 255, 2)
            self.f_small.draw(f"GRATIS: {self.engine.free_spins} (×{self.engine.free_spin_mult})", 123, 62, (220, 255, 235), align="center")
        else:
            self.f_small.draw("5×3 · 20 LÍNEAS", 124, 63, (185, 165, 220), align="center", scale=0.92)

        # Right side of marquee: Audio & subtle wireless dot
        net_ok = bool(self.engine.network_info.get("ip"))
        dot_col = (80, 240, 145) if net_ok else (255, 185, 70)
        rt.fill_rect(672, 24, 10, 10, dot_col, 230)
        if self.engine.buttons_locked:
            rt.fill_rect(510, 56, 176, 28, (125, 45, 20), 220)
            rt.draw_rect(510, 56, 176, 28, (255, 180, 85), 240, 1)
            self.f_small.draw("PAUSA ANFITRIÓN", 598, 62, (255, 230, 175), align="center")
        else:
            vol_lbl = "SONIDO: OFF" if self.engine.muted else "SELECT: CONECTAR"
            self.f_small.draw(vol_lbl, 598, 63, (175, 165, 210), align="center")

        # 4. Left & Right Payline Number Badges (1..20)
        self._draw_payline_badges()

        # 5. Clipped 5x3 Reel Window
        rt.set_clip((BAY_X, BAY_Y, BAY_W, BAY_H))
        for col, reel in enumerate(self.reels):
            rx = reel_x(col)
            # Anticipation spotlight column glow
            if self.anticipation_reel == col:
                glow_a = int(65 + 45 * math.sin(self.elapsed * 18.0))
                rt.fill_rect(rx, BAY_Y, CELL_W, BAY_H, (255, 200, 45), glow_a)

            # Draw visible 3 symbols + 1 above/below during scroll/bounce
            off = int(round(reel.offset_y))
            # Extra top symbol during downward scroll
            if reel.state == "spin":
                top_extra = reel.strip[(reel.strip_idx + 1) % len(reel.strip)]
                rt.blit(self.sym_tex[top_extra], rx - 2, BAY_Y - CELL_H + off - 2, CELL_W + 4, CELL_H + 4)
            for row in range(3):
                sym = reel.visible[row]
                sy = BAY_Y + row * CELL_H + off
                rt.blit(self.sym_tex[sym], rx - 2, sy - 2, CELL_W + 4, CELL_H + 4)
            if reel.state == "kick":
                bot_extra = reel.strip[0]
                rt.blit(self.sym_tex[bot_extra], rx - 2, BAY_Y + 3 * CELL_H + off - 2, CELL_W + 4, CELL_H + 4)

            if self.anticipation_reel == col:
                rt.draw_rect(rx + 2, BAY_Y + 2, CELL_W - 4, BAY_H - 4, (255, 225, 95), 255, 4)

        # Cylindrical glass drum shadow overlay
        rt.blit(self.shade_tex, 0, 0)

        # 6. Winning Paylines & Pulsing Symbol Highlights
        if self.active_spin is None and self.engine.last_result:
            self._draw_winning_lines()

        rt.set_clip(None)

        # 7. Info Ticker Strip (or Custom Banner from Phone!)
        now = time.time()
        if self.engine.custom_banner and now < self.engine.custom_banner_until:
            pulse = int(45 + 30 * math.sin(self.elapsed * 7.0))
            rt.fill_rect(20, 514, 680, 44, (140, 26, 95), 220)
            rt.draw_rect(20, 514, 680, 44, (255, 215, 95), 255, 2)
            self.f_ui.draw(f"★  {self.engine.custom_banner.upper()}  ★", 360, 525, (255, 245, 165 + pulse // 2), align="center", shadow=True)
        else:
            self.f_ui.draw(self.status_msg, 360, 525, self.status_color, align="center", shadow=True)

        # 8. Bottom 4-Panel Digital HUD (CREDITS, BET, LINES, WIN)
        self._draw_hud()

        # 9. Bottom Physical Control Hints
        self._draw_controls_bar()

        # 10. Particles (Gold Coins + Additive Sparks)
        for p in self.particles:
            alpha = int(255 * min(1.0, p.life / max(0.01, p.max_life * 0.45)))
            if p.kind == "coin":
                rt.blit(self.coin_tex, p.x - p.size / 2, p.y - p.size / 2, p.size, p.size, angle=p.angle, alpha=alpha)
            else:
                rt.blit(self.spark_tex, p.x - p.size / 2, p.y - p.size / 2, p.size, p.size, angle=p.angle, alpha=alpha, color=p.color)

        # 11. Celebration Banner Overlay (Big Win / Mega Win / Jackpot / Free Spins)
        if self.celebration:
            self._draw_celebration()

        # 12. Paytable or Network/QR Modals
        if self.show_paytable:
            self._draw_paytable_modal()
        elif self.engine.show_qr_overlay:
            self._draw_qr_modal()

        rt.present()

    def _draw_marquee_lights(self):
        rt = self.rt
        phase = int(self.elapsed * 7.5)
        # Top edge & bottom edge of marquee
        for i in range(28):
            bx = 32 + i * 24
            lit = ((i + phase) % 3 == 0)
            col = (255, 235, 130) if lit else (120, 75, 28)
            rt.fill_rect(bx, 10, 6, 4, col, 255 if lit else 140)
            rt.fill_rect(bx, 94, 6, 4, col, 255 if lit else 140)

    def _draw_payline_badges(self):
        rt = self.rt
        active_n = self.engine.active_lines
        win_lines = set()
        if self.active_spin is None and self.engine.last_result:
            for lw in self.engine.last_result["line_wins"]:
                win_lines.add(lw["line"])

        # 10 on left (1..10), 10 on right (11..20)
        for i in range(10):
            y = BAY_Y + 8 + i * 36
            # Left badge: line i+1
            ln_l = i + 1
            col_l = PAYLINE_COLORS[i]
            is_on_l = ln_l <= active_n
            is_win_l = ln_l in win_lines
            alpha_l = 255 if is_win_l else (195 if is_on_l else 55)
            rt.fill_rect(21, y, 18, 28, col_l if is_on_l else (40, 35, 58), alpha_l)
            if is_win_l:
                rt.draw_rect(20, y - 1, 20, 30, (255, 255, 255), 255, 2)
            self.f_small.draw(str(ln_l), 30, y + 6, (10, 8, 18) if is_on_l else (110, 105, 135), align="center", scale=0.82)

            # Right badge: line i+11
            ln_r = i + 11
            col_r = PAYLINE_COLORS[i + 10]
            is_on_r = ln_r <= active_n
            is_win_r = ln_r in win_lines
            alpha_r = 255 if is_win_r else (195 if is_on_r else 55)
            rt.fill_rect(681, y, 18, 28, col_r if is_on_r else (40, 35, 58), alpha_r)
            if is_win_r:
                rt.draw_rect(680, y - 1, 20, 30, (255, 255, 255), 255, 2)
            self.f_small.draw(str(ln_r), 690, y + 6, (10, 8, 18) if is_on_r else (110, 105, 135), align="center", scale=0.82)

    def _draw_winning_lines(self):
        rt = self.rt
        ev = self.engine.last_result
        lws = ev["line_wins"]
        sc_pos = ev["scatter_positions"] if ev["scatter_count"] >= 3 else []
        if not lws and not sc_pos:
            return

        pulse = 0.5 + 0.5 * math.sin(self.elapsed * 8.0)

        # Determine which line wins to draw on this cycle
        if self.win_display_timer <= 1.2 or self.win_cycle_idx == 0:
            to_show = lws
        else:
            to_show = [lws[(self.win_cycle_idx - 1) % len(lws)]]

        for lw in to_show:
            lidx = lw["line"] - 1
            col = PAYLINE_COLORS[lidx % len(PAYLINE_COLORS)]
            pat = PAYLINES[lidx]
            # Draw glowing payline beam across all 5 reels
            for c in range(4):
                x1, y1 = cell_center(c, pat[c])
                x2, y2 = cell_center(c + 1, pat[c + 1])
                rt.draw_thick_line(x1, y1, x2, y2, 7, col, int(115 + 75 * pulse))
                rt.draw_thick_line(x1, y1, x2, y2, 3, (255, 255, 240), int(175 + 70 * pulse))

            # Highlight winning cells with pulsing golden border
            for c, r in lw["cells"]:
                cx = reel_x(c) + 4
                cy = BAY_Y + r * CELL_H + 4
                rt.draw_rect(cx, cy, CELL_W - 8, CELL_H - 8, col, int(190 + 65 * pulse), 4)
                rt.draw_rect(cx + 4, cy + 4, CELL_W - 16, CELL_H - 16, (255, 248, 190), int(160 + 85 * pulse), 2)

            # Floating payout pill when showing single line
            if len(to_show) == 1:
                mid_c, mid_r = lw["cells"][len(lw["cells"]) // 2]
                px, py = cell_center(mid_c, mid_r)
                pill = f"+${fmt_num(lw['payout'])}"
                pw = self.f_med.measure(pill) + 28
                rt.fill_rect(px - pw // 2, py - 22, pw, 42, (18, 10, 32), 235)
                rt.draw_rect(px - pw // 2, py - 22, pw, 42, col, 255, 3)
                self.f_med.draw(pill, px, py - 15, (255, 242, 130), align="center", shadow=True)

        # Highlight winning Scatters
        for c, r in sc_pos:
            cx = reel_x(c) + 4
            cy = BAY_Y + r * CELL_H + 4
            rt.draw_rect(cx, cy, CELL_W - 8, CELL_H - 8, (95, 255, 195), int(190 + 65 * pulse), 5)

    def _draw_hud(self):
        # 4 boxes: CREDITS (30..212), BET (222..376), LINES (386..514), WIN (524..690)
        # 1. CREDITS
        self.f_small.draw("CRÉDITOS", 121, 585, (185, 165, 225), align="center")
        cred_col = (255, 228, 105) if self.engine.credits >= self.engine.total_bet else (255, 110, 110)
        self.f_med.draw(f"${fmt_num(self.engine.credits)}", 121, 616, cred_col, align="center", shadow=True)

        # 2. TOTAL BET
        bet_hl = (255, 245, 150) if "BET" in self.flash_button or "MAX" in self.flash_button else (185, 165, 225)
        self.f_small.draw(f"APUESTA ({self.engine.bet_per_line}×L)", 299, 585, bet_hl, align="center")
        self.f_med.draw(f"${fmt_num(self.engine.total_bet)}", 299, 616, (125, 230, 255), align="center", shadow=True)

        # 3. LINES
        ln_hl = (255, 245, 150) if "LINES" in self.flash_button or "MAX" in self.flash_button else (185, 165, 225)
        self.f_small.draw("LÍNEAS", 450, 585, ln_hl, align="center")
        self.f_med.draw(str(self.engine.active_lines), 450, 616, (255, 165, 245), align="center", shadow=True)

        # 4. LAST WIN
        self.f_small.draw("PREMIO", 607, 585, (185, 165, 225), align="center")
        win_val = int(round(self.displayed_win)) if self.target_win > 0 else self.engine.last_win
        win_col = (105, 255, 150) if win_val > 0 else (120, 115, 145)
        self.f_med.draw(f"${fmt_num(win_val)}", 607, 616, win_col, align="center", shadow=True)

    def _draw_controls_bar(self):
        auto_lbl = "[X] AUTO:ON" if self.engine.auto_spin else "[X] AUTO"
        items = [
            ("[A] GIRAR", (255, 225, 95) if "A" not in self.flash_button else (255, 255, 255)),
            ("[◄►] APUESTA", (170, 215, 255)),
            ("[▲▼] LÍNEAS", (235, 175, 255)),
            (auto_lbl, (110, 255, 165) if self.engine.auto_spin else (185, 185, 210)),
            ("[Y] PAGOS", (215, 200, 240)),
            ("[R1] MAX", (255, 185, 110)),
        ]
        x = 32
        for txt, col in items:
            self.f_small.draw(txt, x, 692, col, scale=0.88)
            x += self.f_small.measure(txt, scale=0.88) + 21

    def _draw_celebration(self):
        rt = self.rt
        cel = self.celebration
        t = cel["timer"]
        scale_in = min(1.0, t / 0.25)
        pulse = 1.0 + 0.04 * math.sin(t * 10.0)
        sc = (0.5 + 0.5 * scale_in) * pulse

        # Dark backdrop vignette
        rt.fill_rect(60, 182, 600, 240, (14, 6, 28), int(225 * scale_in))
        rt.draw_rect(60, 182, 600, 240, cel["color"], 255, 4)
        rt.draw_rect(68, 190, 584, 224, cel["accent"], 220, 2)

        self.f_big.draw(cel["title"], 360, 204, cel["color"], align="center", scale=min(1.0, sc), shadow=True)
        self.f_med.draw(cel["sub"], 360, 286, (255, 248, 225), align="center", shadow=True)
        if cel["amount"] > 0:
            shown = int(round(cel["amount"] * min(1.0, t / 1.1)))
            self.f_title.draw(f"+${fmt_num(shown)}", 360, 340, (120, 255, 155), align="center", shadow=True)

    def _draw_paytable_modal(self):
        rt = self.rt
        rt.fill_rect(26, 26, 668, 668, (14, 10, 30), 248)
        rt.draw_rect(26, 26, 668, 668, (245, 198, 72), 255, 3)

        self.f_title.draw("TABLA DE PAGOS", 360, 42, (255, 225, 95), align="center", shadow=True)
        self.f_small.draw("MULTIPLICADORES POR APUESTA DE LÍNEA (20 LÍNEAS)", 360, 92, (185, 175, 225), align="center")

        # 2 columns x 5 rows of symbols
        for idx, sym in enumerate(SYMBOLS):
            col_i = idx % 2
            row_i = idx // 2
            bx = 46 + col_i * 320
            by = 122 + row_i * 98
            rt.fill_rect(bx, by, 306, 88, (26, 18, 52), 225)
            rt.draw_rect(bx, by, 306, 88, (125, 98, 175), 180, 1)
            rt.blit(self.sym_tex[sym], bx + 8, by + 6, 76, 76)
            self.f_ui.draw(SYMBOL_LABELS[sym].upper(), bx + 94, by + 10, (255, 228, 120), scale=0.88)

            if sym == "SCATTER":
                self.f_small.draw("3× = 10 GIROS GRATIS (×2)", bx + 94, by + 40, (110, 255, 195), scale=0.84)
                self.f_small.draw("4×=15 GIROS · 5×=20 (×3)", bx + 94, by + 60, (180, 240, 215), scale=0.82)
            else:
                pt = PAYTABLE[sym]
                if sym == "777":
                    self.f_small.draw("5× = GRAND JACKPOT!", bx + 94, by + 38, (255, 110, 110), scale=0.88)
                    self.f_small.draw(f"4×: {pt[4]}   3×: {pt[3]}", bx + 94, by + 60, (235, 230, 255), scale=0.88)
                elif sym == "WILD":
                    self.f_small.draw("SUSTITUYE TODOS (EX. BONUS)", bx + 94, by + 38, (240, 195, 255), scale=0.72)
                    self.f_small.draw(f"5×:{pt[5]}  4×:{pt[4]}  3×:{pt[3]}", bx + 94, by + 60, (235, 230, 255), scale=0.86)
                elif sym == "CHERRY":
                    self.f_small.draw(f"5×:{pt[5]}  4×:{pt[4]}  3×:{pt[3]}  2×:{pt[2]}", bx + 94, by + 46, (235, 230, 255), scale=0.84)
                else:
                    self.f_small.draw(f"5×: {pt[5]}   4×: {pt[4]}   3×: {pt[3]}", bx + 94, by + 46, (235, 230, 255), scale=0.88)

        self.f_ui.draw("PULSA [B] O [Y] PARA VOLVER AL JUEGO", 360, 640, (255, 225, 115), align="center")

    def _draw_qr_matrix(self, mat, x: int, y: int, box_size: int):
        rt = self.rt
        n = len(mat)
        quiet = 2
        total = n + quiet * 2
        cell = max(2, box_size // total)
        real_size = cell * total
        ox = x + (box_size - real_size) // 2
        oy = y + (box_size - real_size) // 2
        rt.fill_rect(ox, oy, real_size, real_size, (255, 255, 255), 255)
        for r in range(n):
            row = mat[r]
            py = oy + (r + quiet) * cell
            for c in range(n):
                if row[c]:
                    rt.fill_rect(ox + (c + quiet) * cell, py, cell, cell, (12, 10, 24), 255)

    def _draw_qr_modal(self):
        rt = self.rt
        ni = self.engine.network_info
        self._rebuild_qrs()

        rt.fill_rect(26, 26, 668, 668, (12, 10, 28), 250)
        rt.draw_rect(26, 26, 668, 668, (95, 235, 255), 255, 3)

        self.f_title.draw("CONTROL POR TELÉFONO", 360, 42, (115, 240, 255), align="center", shadow=True)
        mode_lbl = "MODO: HOTSPOT R36 ULTRA" if ni.get("mode") == "hotspot" else "MODO: RED WI-FI ACTUAL"
        self.f_ui.draw(f"{mode_lbl}  ·  {ni.get('status', '')}", 360, 94, (255, 225, 115), align="center", scale=0.9)

        if self.qr_wifi_mat:
            # Dual QR side-by-side: 1) Connect to Hotspot Wi-Fi, 2) Open Web Control
            # Left card: Wi-Fi QR
            rt.fill_rect(48, 134, 296, 366, (22, 18, 46), 240)
            rt.draw_rect(48, 134, 296, 366, (245, 198, 72), 220, 2)
            self.f_ui.draw("1. CONECTA AL WI-FI", 196, 148, (255, 225, 105), align="center", scale=0.92)
            self._draw_qr_matrix(self.qr_wifi_mat, 76, 184, 240)
            self.f_small.draw(f"RED: {ni.get('ssid', 'R36-SLOTS')}", 196, 438, (255, 255, 255), align="center")
            self.f_small.draw(f"CLAVE: {ni.get('password', '77777777')}", 196, 464, (145, 255, 195), align="center")

            # Right card: Control URL QR
            rt.fill_rect(376, 134, 296, 366, (22, 18, 46), 240)
            rt.draw_rect(376, 134, 296, 366, (95, 235, 255), 220, 2)
            self.f_ui.draw("2. ABRE EL CONTROL", 524, 148, (115, 240, 255), align="center", scale=0.92)
            self._draw_qr_matrix(self.qr_url_mat, 404, 184, 240)
            self.f_small.draw("ESCANEA O ESCRIBE:", 524, 438, (205, 200, 235), align="center")
            self.f_small.draw(ni.get("url", ""), 524, 464, (125, 245, 255), align="center")
        else:
            # Single centered Control URL QR (existing Wi-Fi LAN mode)
            rt.fill_rect(170, 134, 380, 366, (22, 18, 46), 240)
            rt.draw_rect(170, 134, 380, 366, (95, 235, 255), 220, 2)
            self.f_ui.draw("ESCANEA DESDE TU TELÉFONO", 360, 148, (115, 240, 255), align="center", scale=0.95)
            if self.qr_url_mat:
                self._draw_qr_matrix(self.qr_url_mat, 230, 184, 260)
            self.f_ui.draw(ni.get("url", ""), 360, 456, (255, 235, 120), align="center", scale=0.95)

        # Instructions box
        rt.fill_rect(48, 516, 624, 108, (20, 16, 40), 235)
        rt.draw_rect(48, 516, 624, 108, (125, 105, 185), 180, 1)
        self.f_small.draw("• CONECTA TU CELULAR AL HOTSPOT (SIN NECESIDAD DE INTERNET)", 64, 530, (225, 225, 245), scale=0.88)
        self.f_small.draw("• EN EL NAVEGADOR: MANDO REMOTO + PANEL MAESTRO SECRETO", 64, 556, (225, 225, 245), scale=0.88)
        self.f_small.draw("• PULSA [SELECT] EN CUALQUIER MOMENTO PARA OCULTAR ESTE MENÚ", 64, 582, (255, 225, 125), scale=0.88)

        # Action hints
        self.f_ui.draw("[X] CAMBIAR HOTSPOT/WI-FI     [B / SELECT] VOLVER", 360, 642, (130, 245, 185), align="center", scale=0.9)

    def run(self):
        last_ticks = self.rt.ticks()
        while self.running:
            now = self.rt.ticks()
            dt = min(0.05, max(0.001, (now - last_ticks) / 1000.0))
            last_ticks = now

            self._poll_inputs(dt)
            self.update(dt)
            self.render()

            # Cap ~60 FPS if VSync isn't active (e.g. software renderer)
            frame_ms = self.rt.ticks() - now
            if frame_ms < 16:
                self.rt.delay(16 - frame_ms)

        self.shutdown()

    def run_screenshot_test(self, out_dir: str):
        """Render key states to PNG screenshots for automated visual verification."""
        from PIL import Image
        os.makedirs(out_dir, exist_ok=True)

        def snap(fname):
            self.render()
            raw = self.rt.capture_rgba()
            img = Image.frombytes("RGBA", (SCREEN_W, SCREEN_H), raw)
            img.save(os.path.join(out_dir, fname))
            print(f"Saved screenshot: {os.path.join(out_dir, fname)}")

        # 1. Idle casino cabinet
        self.elapsed = 1.2
        snap("01_idle_cabinet.png")

        # 2. Forced Jackpot win + celebration + coin fountain
        self.engine.queue_outcome("jackpot", replace_next=True)
        pkg = self.engine.prepare_spin("phone")
        for c in range(5):
            self.reels[c].visible = pkg["grid"][c]
            self.reels[c].state = "idle"
        self.active_spin = pkg
        self._on_spin_finished()
        self.update(0.35)
        snap("02_jackpot_celebration.png")

        # 3. Winning paylines visible (after dismissing celebration)
        self.celebration = None
        self.win_display_timer = 0.5
        self.displayed_win = float(self.target_win)
        snap("03_winning_paylines.png")

        # 4. Paytable modal
        self.show_paytable = True
        snap("04_paytable.png")
        self.show_paytable = False

        # 5. Dual-QR Hotspot Connection modal
        self.engine.network_info = {
            "mode": "hotspot",
            "ssid": "R36-SLOTS",
            "password": "77777777",
            "ip": "10.42.0.1",
            "port": self.port,
            "url": f"http://10.42.0.1:{self.port}",
            "status": "Hotspot activo",
        }
        self.engine.show_qr_overlay = True
        snap("05_qr_hotspot.png")

        self.shutdown()

    def shutdown(self):
        self.engine.save_state()
        self.web_server.stop()
        self.rt.close()


def main():
    parser = argparse.ArgumentParser(description="Royal Ultra Slots 777 for R36 Ultra")
    parser.add_argument("--fullscreen", action="store_true", help="Run fullscreen (for R36 Ultra / ArkOS)")
    parser.add_argument("--port", type=int, default=8080, help="HTTP server port (default 8080)")
    parser.add_argument("--hotspot-script", default=os.path.join(BASE_DIR, "hotspot.sh"), help="Path to hotspot.sh")
    parser.add_argument("--screenshot-test", default="", help="Render verification screenshots to directory and exit")
    args = parser.parse_args()

    app = RoyalUltraApp(fullscreen=args.fullscreen, port=args.port, hotspot_script=args.hotspot_script)

    def _sig_handler(signum, frame):
        app.running = False

    signal.signal(signal.SIGTERM, _sig_handler)
    signal.signal(signal.SIGINT, _sig_handler)

    if args.screenshot_test:
        app.run_screenshot_test(args.screenshot_test)
    else:
        app.run()


if __name__ == "__main__":
    main()
