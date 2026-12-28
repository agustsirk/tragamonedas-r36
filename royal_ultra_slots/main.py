#!/usr/bin/env python3
"""
Royal Ultra 2027 — Giant 2D New Year Edition (720x720 for R36 Ultra)
- Frameless top (NO marquee sign) -> HUGE 5x3 2D symbols filling the screen!
- Pure crisp 2D reel scrolling, 1/3 second faster spin (~1.56s)
- Always-Auto betting loop: press [A] to start auto-betting, press [A] again to STOP!
- Exact 30% default win chance + Strict $1,000 MXN hard cap (never exceeds $1,000)
- Direct raw SDL2 joystick polling (SELECT btn 8/12/16 + L2 btn 6, START btn 9)
- UDP auto-discovery so one phone switches between all your R36 Ultra consoles in 1 tap!
"""
import argparse
import math
import os
import random
import signal
import subprocess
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
    SDLK_TAB,
    SDLK_UP,
    SDLK_b,
    SDLK_f,
    SDLK_m,
    SDLK_q,
    SDLK_x,
    SDLK_y,
)
from slot_engine import (
    MAX_CREDITS,
    PAYLINES,
    PAYLINE_COLORS,
    PAYTABLE,
    SYMBOLS,
    SYMBOL_LABELS,
    SlotEngine,
)
from web_server import SlotWebServer, get_local_ip

# Layout constants — Giant 2D 5x3 Reel Bay (NO top marquee!)
SCREEN_W = 720
SCREEN_H = 720
BAY_X = 27
BAY_Y = 16
CELL_W = 130
CELL_H = 160
COL_GAP = 4
ROW_GAP = 4
ROW_STRIDE = CELL_H + ROW_GAP       # 164
BAY_W = 5 * CELL_W + 4 * COL_GAP    # 666
BAY_H = 3 * CELL_H + 2 * ROW_GAP    # 488


def reel_x(col: int) -> int:
    return BAY_X + col * (CELL_W + COL_GAP)


def cell_y(row: int) -> int:
    return BAY_Y + row * ROW_STRIDE


def cell_center(col: int, row: int):
    return (reel_x(col) + CELL_W // 2, cell_y(row) + CELL_H // 2)


def fmt_num(n: int) -> str:
    return f"{int(n):,}"


class ReelStrip2D:
    """Fast, snappy 2D vertical reel column (1/3 second faster spin!)."""

    def __init__(self, col: int, initial_syms):
        self.col = col
        self.visible = list(initial_syms)
        self.target = list(initial_syms)
        self.state = "idle"  # idle | kick | spin | bounce
        self.timer = 0.0
        self.stop_at = 0.0
        self.scroll_px = 0.0
        self.speed = 2650.0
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
        self.strip = [random.choice(SYMBOLS) for _ in range(32)]
        self.strip_idx = 0

    def force_stop(self):
        if self.state in ("kick", "spin"):
            self.visible = list(self.target)
            self.state = "bounce"
            self.bounce_t = 0.0
            self.offset_y = 14.0
            self.just_stopped = True

    def update(self, dt: float) -> bool:
        self.just_stopped = False
        if self.state == "idle":
            self.offset_y = 0.0
            return False

        self.timer += dt
        if self.state == "kick":
            dur = 0.055
            p = min(1.0, self.timer / dur)
            self.offset_y = -14.0 * math.sin(p * math.pi * 0.5)
            if self.timer >= dur:
                self.state = "spin"
                self.scroll_px = 0.0
            return False

        if self.state == "spin":
            spd = self.speed * (1.18 if self.anticipation else 1.0)
            self.scroll_px += spd * dt
            while self.scroll_px >= ROW_STRIDE:
                self.scroll_px -= ROW_STRIDE
                self.strip_idx = (self.strip_idx + 1) % len(self.strip)
                new_top = self.strip[self.strip_idx]
                self.visible = [new_top, self.visible[0], self.visible[1]]
            self.offset_y = self.scroll_px
            if self.timer >= self.stop_at:
                self.visible = list(self.target)
                self.state = "bounce"
                self.bounce_t = 0.0
                self.offset_y = 15.0
                self.just_stopped = True
                return True
            return False

        if self.state == "bounce":
            self.bounce_t += dt
            dur = 0.15
            if self.bounce_t >= dur:
                self.state = "idle"
                self.offset_y = 0.0
            else:
                p = self.bounce_t / dur
                self.offset_y = 15.0 * math.exp(-6.0 * p) * math.cos(p * math.pi * 1.5)
            return False
        return False


class Particle:
    __slots__ = ("kind", "x", "y", "vx", "vy", "angle", "vangle", "size", "life", "max_life", "color")

    def __init__(self, kind, x, y, vx, vy, size=32, life=1.3, color=(255, 225, 110)):
        self.kind = kind
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.angle = random.uniform(0, 360)
        self.vangle = random.uniform(-340, 340)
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

        self.rt = SDL2Runtime(SCREEN_W, SCREEN_H, "Royal Ultra 2027 — 2D", fullscreen=fullscreen)
        self.audio = CasinoAudio(self.rt)
        self.engine = SlotEngine(STATE_PATH)
        self.audio.muted = self.engine.muted
        self.audio.volume = self.engine.volume

        # Load giant 2D textures & bitmap fonts
        self.bg_tex = self.rt.load_zimg(os.path.join(ASSETS_DIR, "bg_cabinet.zimg"))
        self.shade_tex = self.rt.load_zimg(os.path.join(ASSETS_DIR, "reel_shade.zimg"))
        self.coin_tex = self.rt.load_zimg(os.path.join(ASSETS_DIR, "coin.zimg"))
        self.spark_tex = self.rt.load_zimg(os.path.join(ASSETS_DIR, "spark.zimg"))
        self.spark_tex.set_blend(SDL_BLENDMODE_ADD)
        self.btn_start_tex = self.rt.load_zimg(os.path.join(ASSETS_DIR, "btn_spin_up.zimg"))
        self.btn_stop_tex = self.rt.load_zimg(os.path.join(ASSETS_DIR, "btn_spin_down.zimg"))

        self.sym_tex = {}
        for s in SYMBOLS:
            self.sym_tex[s] = self.rt.load_zimg(os.path.join(ASSETS_DIR, f"sym_{s.lower()}.zimg"))

        self.f_small = self.rt.load_font(ASSETS_DIR, "font_small")
        self.f_ui = self.rt.load_font(ASSETS_DIR, "font_ui")
        self.f_med = self.rt.load_font(ASSETS_DIR, "font_med")
        self.f_title = self.rt.load_font(ASSETS_DIR, "font_title")
        self.f_big = self.rt.load_font(ASSETS_DIR, "font_big")

        # 2D Reels
        self.reels = [ReelStrip2D(c, self.engine.grid[c]) for c in range(5)]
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
        self.celebration = None
        self.status_msg = "¡FELIZ AÑO NUEVO 2027! PULSA [A] PARA INICIAR AUTO"
        self.status_color = (255, 236, 150)
        self.auto_delay = 0.0

        # Modals
        self.show_paytable = False
        self.qr_cache_key = None
        self.qr_wifi_mat = None
        self.qr_url_mat = None

        # Raw joystick edge tracking
        self.prev_joy_btns = set()
        self.prev_joy_hat = 0
        self.axis_cooldown = 0.0

        self._refresh_network_info()
        self.web_server = SlotWebServer(self.engine, host="0.0.0.0", port=self.port)
        self.web_server.start()

    def _refresh_network_info(self):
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

    # --- Particle & Firework spawners ---
    def spawn_coins(self, count: int, origin_y: int = 380):
        for _ in range(count):
            x = random.uniform(110, 610)
            vx = random.uniform(-230, 230)
            vy = random.uniform(-560, -240)
            sz = random.randint(24, 40)
            self.particles.append(Particle("coin", x, origin_y, vx, vy, size=sz, life=random.uniform(1.2, 2.0)))

    def spawn_sparks(self, cx: int, cy: int, count: int = 10, color=(255, 235, 135)):
        for _ in range(count):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(45, 210)
            self.particles.append(
                Particle("spark", cx, cy, math.cos(ang) * spd, math.sin(ang) * spd,
                         size=random.randint(18, 38), life=random.uniform(0.4, 0.85), color=color)
            )

    def spawn_firework(self, cx: int = None, cy: int = None, play_sound: bool = False):
        if cx is None:
            cx = random.randint(90, 630)
        if cy is None:
            cy = random.randint(80, 320)
        palette = [
            (255, 225, 78),
            (95, 240, 255),
            (255, 95, 185),
            (110, 255, 165),
            (255, 135, 75),
        ]
        col = random.choice(palette)
        col2 = random.choice(palette)
        n_rays = 24
        for i in range(n_rays):
            ang = (i / n_rays) * math.tau + random.uniform(-0.08, 0.08)
            spd = random.uniform(115, 260)
            self.particles.append(
                Particle("firework", cx, cy, math.cos(ang) * spd, math.sin(ang) * spd,
                         size=random.randint(18, 34), life=random.uniform(0.6, 1.15),
                         color=col if i % 2 == 0 else col2)
            )
        if play_sound:
            self.audio.play("firework")

    # --- Always-Auto Toggle & Fast Spin Orchestration ---
    def toggle_auto_play(self, source: str = "console"):
        """
        Siempre automático:
        - Si está detenido -> activa auto_spin=True y arranca de inmediato.
        - Si está girando / en automático -> detiene auto_spin=False y frena los rodillos!
        """
        with self.engine.lock:
            was_auto = self.engine.auto_spin

        if was_auto or self.active_spin is not None:
            with self.engine.lock:
                self.engine.auto_spin = False
                self.engine._notify()
            self.audio.play("click")
            if self.active_spin is not None:
                for r in self.reels:
                    r.force_stop()
            else:
                self.status_msg = "DETENIDO · PULSA [A] PARA VOLVER A APOSTAR AUTO"
                self.status_color = (255, 210, 120)
            return

        # Check $1,000 cap before starting
        if self.engine.credits >= MAX_CREDITS and self.engine.free_spins == 0:
            self.audio.play("win_small")
            self.status_msg = f"¡TOPE MÁXIMO ${fmt_num(MAX_CREDITS)} ALCANZADO!"
            self.status_color = (120, 255, 165)
            return

        if self.engine.credits < self.engine.total_bet and self.engine.free_spins == 0:
            self.audio.play("error")
            self.status_msg = "¡SIN CRÉDITOS! RECARGA DESDE TU TELÉFONO"
            self.status_color = (255, 115, 115)
            return

        with self.engine.lock:
            self.engine.auto_spin = True
            self.engine._notify()
        self.start_spin(source=source)

    def start_spin(self, source: str = "console"):
        if self.active_spin is not None:
            for r in self.reels:
                r.force_stop()
            return

        if self.celebration and self.celebration["timer"] > 0.3:
            self.celebration = None

        pkg = self.engine.prepare_spin(source=source)
        if not pkg:
            return
        if "error" in pkg:
            self.audio.play("error")
            self.status_msg = "¡SIN CRÉDITOS! RECARGA DESDE TU TELÉFONO"
            self.status_color = (255, 115, 115)
            with self.engine.lock:
                self.engine.auto_spin = False
                self.engine._notify()
            return

        self.active_spin = pkg
        self.anticipation_reel = None
        self.celebration = None
        self.displayed_win = 0.0
        self.target_win = 0
        self.win_display_timer = 0.0

        self.audio.play("spin_start", interrupt=True)
        if pkg["is_free"]:
            self.status_msg = f"GIRO GRATIS 2027 (×{pkg['multiplier']}) · QUEDAN {self.engine.free_spins}"
            self.status_color = (110, 255, 195)
        elif self.engine.auto_spin:
            self.status_msg = "APUESTA AUTOMÁTICA ACTIVA · PULSA [A] PARA DETENER"
            self.status_color = (255, 228, 125)
        else:
            self.status_msg = "¡SUERTE PARA EL 2027!"
            self.status_color = (255, 236, 155)

        # 1/3 second FASTER spin than before (was 1.92s -> now 1.56s!)
        ant_from = pkg.get("anticipation_from")
        base_delays = [0.44, 0.72, 1.00, 1.28, 1.56]
        extra = 0.0
        for c in range(5):
            is_ant = (ant_from is not None and c >= ant_from)
            if is_ant:
                extra += 0.45
            self.reels[c].start_spin(pkg["grid"][c], base_delays[c] + extra, anticipation=is_ant)

    def _on_spin_finished(self):
        pkg = self.active_spin
        self.active_spin = None
        self.anticipation_reel = None
        self.engine.finalize_spin(pkg)

        ev = pkg["eval"]
        credited = ev.get("credited_win", ev["total_win"])
        hit_cap = ev.get("hit_cap", False)
        self.target_win = credited
        self.displayed_win = 0.0
        self.win_display_timer = 0.0
        self.win_cycle_idx = 0

        if hit_cap or ev["is_jackpot"]:
            self.audio.play("jackpot", interrupt=True)
            self.spawn_coins(70, 400)
            for fx, fy in [(150, 160), (360, 120), (570, 160), (240, 260), (480, 260)]:
                self.spawn_firework(fx, fy, play_sound=False)
            self.celebration = {
                "title": "¡TOPE $1,000!" if hit_cap and not ev["is_jackpot"] else "¡JACKPOT 2027!",
                "sub": "¡FELIZ 2027! PREMIO MÁXIMO",
                "amount": credited,
                "timer": 0.0,
                "dur": 4.2,
                "color": (255, 224, 65),
                "accent": (255, 65, 90),
            }
            self.status_msg = f"¡¡¡TOPE MÁXIMO ${fmt_num(MAX_CREDITS)}!!! +${fmt_num(credited)}"
            self.status_color = (255, 228, 85)

        elif ev["tier"] == "mega":
            self.audio.play("jackpot", interrupt=True)
            self.spawn_coins(46, 390)
            self.spawn_firework(180, 160)
            self.spawn_firework(540, 160)
            self.celebration = {
                "title": "¡MEGA WIN 2027!",
                "sub": f"{len(ev['line_wins'])} LÍNEAS GANADORAS",
                "amount": credited,
                "timer": 0.0,
                "dur": 3.0,
                "color": (255, 175, 55),
                "accent": (255, 75, 195),
            }
            self.status_msg = f"¡MEGA PREMIO 2027! +${fmt_num(credited)}"
            self.status_color = (255, 200, 75)

        elif ev["tier"] == "big":
            self.audio.play("win_big", interrupt=True)
            self.spawn_coins(28, 390)
            self.spawn_firework(360, 150)
            self.celebration = {
                "title": "¡BIG WIN!",
                "sub": "¡BRINDIS POR EL 2027!",
                "amount": credited,
                "timer": 0.0,
                "dur": 2.4,
                "color": (95, 238, 255),
                "accent": (255, 215, 75),
            }
            self.status_msg = f"¡GRAN PREMIO 2027! +${fmt_num(credited)}"
            self.status_color = (110, 242, 255)

        elif ev["free_spins_awarded"] > 0:
            self.audio.play("free_spins", interrupt=True)
            self.spawn_coins(24, 380)
            self.spawn_firework(220, 170)
            self.spawn_firework(500, 170)
            self.celebration = {
                "title": "¡12 CAMPANADAS!",
                "sub": f"+{ev['free_spins_awarded']} GIROS GRATIS (×{self.engine.free_spin_mult})",
                "amount": credited,
                "timer": 0.0,
                "dur": 2.6,
                "color": (95, 255, 195),
                "accent": (255, 228, 88),
            }
            self.status_msg = f"¡MEDIANOCHE! +{ev['free_spins_awarded']} GIROS GRATIS"
            self.status_color = (110, 255, 195)

        elif credited > 0:
            self.audio.play("win_small", interrupt=True)
            self.spawn_coins(12, 380)
            for lw in ev["line_wins"][:3]:
                for c, r in lw["cells"]:
                    cx, cy = cell_center(c, r)
                    self.spawn_sparks(cx, cy, 4, (255, 235, 130))
            first = ev["line_wins"][0]
            self.status_msg = (
                f"¡GANASTE ${fmt_num(credited)}! · LÍNEA {first['line']}: "
                f"{first['count']}× {SYMBOL_LABELS[first['symbol']].upper()}"
            )
            self.status_color = (130, 255, 160)
        else:
            if pkg.get("forced_mode") == "near_miss":
                self.status_msg = "¡UF! ¡CASI JACKPOT 2027! SIGUE ATENTO"
                self.status_color = (255, 185, 95)
            elif self.engine.credits < self.engine.total_bet and self.engine.free_spins == 0:
                self.status_msg = "SIN CRÉDITOS · AUMENTA DESDE EL TELÉFONO"
                self.status_color = (255, 130, 125)
                with self.engine.lock:
                    self.engine.auto_spin = False
                    self.engine._notify()
            elif self.engine.auto_spin:
                self.status_msg = "AUTO ACTIVO · PULSA [A] PARA DETENER"
                self.status_color = (255, 228, 125)
            else:
                self.status_msg = "¡FELIZ 2027! PULSA [A] PARA INICIAR AUTO"
                self.status_color = (220, 210, 245)

        # Snappy auto-bet delay so players stay alert!
        self.auto_delay = 1.15 if credited > 0 else 0.52

    # --- Input & Remote Commands ---
    def _process_remote_commands(self):
        for cmd, payload in self.engine.pop_commands():
            if cmd == "spin":
                self.toggle_auto_play(source="phone")
            elif cmd == "single_spin":
                self.start_spin(source="phone")
            elif cmd == "celebrate":
                self.audio.play("jackpot", interrupt=True)
                self.spawn_coins(60, 400)
                for fx, fy in [(150, 150), (360, 120), (570, 150)]:
                    self.spawn_firework(fx, fy, play_sound=False)
                text = payload.get("title", "¡FELIZ AÑO 2027!")
                self.celebration = {
                    "title": text[:20],
                    "sub": payload.get("sub", "FIN DE AÑO 2026 · 2027")[:28],
                    "amount": min(MAX_CREDITS, int(payload.get("amount", 0))),
                    "timer": 0.0,
                    "dur": 3.5,
                    "color": (255, 224, 72),
                    "accent": (255, 85, 165),
                }
            elif cmd == "fireworks":
                self.spawn_firework(160, 160, play_sound=True)
                self.spawn_firework(360, 120, play_sound=False)
                self.spawn_firework(560, 165, play_sound=False)
            elif cmd == "audio_changed":
                self.audio.muted = self.engine.muted
                self.audio.volume = self.engine.volume
            elif cmd == "switch_network":
                self._switch_network_mode(payload.get("mode", "hotspot"))
            elif cmd == "refresh_network":
                self._refresh_network_info()

    def _handle_action(self, action: str):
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
                self.audio.play("click")
                cur = self.engine.network_info.get("mode", "hotspot")
                self._switch_network_mode("wifi" if cur == "hotspot" else "hotspot")
            return

        if self.show_paytable:
            if action in ("paytable", "back", "spin"):
                self.audio.play("click")
                self.show_paytable = False
            return

        if self.engine.buttons_locked:
            self.audio.play("error")
            self.status_msg = "PAUSA DEL ANFITRIÓN · ESPERA UN MOMENTO"
            self.status_color = (255, 178, 95)
            return

        # 1-BUTTON ALWAYS-AUTO MODE (default ON):
        # Pressing [A] starts automatic betting; pressing [A] again STOPS it!
        if self.engine.one_button_mode:
            if action == "spin":
                self.toggle_auto_play(source="console")
            return

        # Full-button mode (optional, if toggled off from phone)
        if action == "spin":
            self.toggle_auto_play(source="console")
        elif action == "bet_up":
            self.engine.adjust_bet(+1)
            self.audio.play("bet_up")
        elif action == "bet_down":
            self.engine.adjust_bet(-1)
            self.audio.play("bet_down")
        elif action == "lines_up":
            self.engine.adjust_lines(+1)
            self.audio.play("bet_up")
        elif action == "lines_down":
            self.engine.adjust_lines(-1)
            self.audio.play("bet_down")
        elif action == "max_bet":
            self.engine.set_max_bet()
            self.audio.play("bet_up")
        elif action == "auto":
            self.toggle_auto_play(source="console")
        elif action == "paytable":
            self.audio.play("click")
            self.show_paytable = True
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
                elif val in (SDLK_TAB, SDLK_q, SDLK_f):
                    self._handle_action("toggle_qr")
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
                elif val == SDLK_b:
                    self._handle_action("back")

        # Direct Raw Joystick Polling (R36 Ultra ArkOS hardware IDs!)
        btns, hat, ax0, ax1 = self.rt.read_joystick_state()
        rising = btns - self.prev_joy_btns

        select_held = bool(btns & {8, 12, 16})
        start_held = bool(btns & {9, 10, 11})

        if select_held and start_held and (rising & {8, 9, 10, 11, 12, 16}):
            self.running = False
            self.prev_joy_btns = btns
            return

        if 0 in rising:
            self._handle_action("spin")
        elif rising & {8, 12, 16, 6}:
            self._handle_action("toggle_qr")
        elif 1 in rising:
            self._handle_action("back")
        elif 2 in rising:
            self._handle_action("auto")
        elif 3 in rising:
            self._handle_action("paytable")
        elif 4 in rising:
            self._handle_action("mute")
        elif 5 in rising:
            self._handle_action("max_bet")
        elif (9 in rising) and not select_held:
            self._handle_action("spin")

        hat_rising = hat & (~self.prev_joy_hat)
        if hat_rising & SDL_HAT_RIGHT:
            self._handle_action("bet_up")
        elif hat_rising & SDL_HAT_LEFT:
            self._handle_action("bet_down")
        elif hat_rising & SDL_HAT_UP:
            self._handle_action("lines_up")
        elif hat_rising & SDL_HAT_DOWN:
            self._handle_action("lines_down")

        if self.axis_cooldown <= 0:
            if abs(ax0) > 22000:
                self._handle_action("bet_up" if ax0 > 0 else "bet_down")
                self.axis_cooldown = 0.22
            elif abs(ax1) > 22000:
                self._handle_action("lines_down" if ax1 > 0 else "lines_up")
                self.axis_cooldown = 0.22

        self.prev_joy_btns = btns
        self.prev_joy_hat = hat

    # --- Update loop ---
    def update(self, dt: float):
        self.elapsed += dt
        self._process_remote_commands()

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
                        self.spawn_sparks(cx, cy, 10, (95, 255, 195))
                    elif r.visible[1] == "777" and idx >= 1:
                        cx, cy = cell_center(idx, 1)
                        self.spawn_sparks(cx, cy, 8, (255, 224, 85))
                if r.state != "idle":
                    any_spinning = True
                    if r.state == "spin" and r.anticipation and next_ant is None:
                        if idx == 0 or self.reels[idx - 1].state in ("idle", "bounce"):
                            next_ant = idx

            if next_ant is not None and next_ant != self.anticipation_reel:
                self.audio.play("tension")
            self.anticipation_reel = next_ant

            self.tick_accum += dt
            if self.tick_accum >= 0.075:
                self.tick_accum = 0.0
                if any(r.state == "spin" for r in self.reels):
                    self.audio.play("tick")

            if not any_spinning:
                self._on_spin_finished()
        else:
            if self.target_win > 0 and self.displayed_win < self.target_win:
                step = max(25.0, self.target_win * 1.8) * dt
                self.displayed_win = min(float(self.target_win), self.displayed_win + step)

            if self.engine.last_result and self.engine.last_result["line_wins"]:
                self.win_display_timer += dt
                n_lines = len(self.engine.last_result["line_wins"])
                if self.win_display_timer > 1.0:
                    self.win_cycle_idx = int((self.win_display_timer - 1.0) / 1.2) % (n_lines + 1)

            # Continuous auto-bet loop (stops cleanly if user presses [A] or hits $1,000 cap!)
            if self.celebration is None and (self.engine.auto_spin or self.engine.free_spins > 0):
                if self.engine.credits >= MAX_CREDITS:
                    with self.engine.lock:
                        self.engine.auto_spin = False
                        self.engine._notify()
                else:
                    self.auto_delay -= dt
                    if self.auto_delay <= 0 and not self.show_paytable and not self.engine.show_qr_overlay:
                        if self.engine.free_spins > 0 or self.engine.credits >= self.engine.total_bet:
                            self.start_spin(source="auto")
                        else:
                            with self.engine.lock:
                                self.engine.auto_spin = False
                                self.engine._notify()

        if self.celebration:
            self.celebration["timer"] += dt
            if self.celebration["timer"] >= self.celebration["dur"]:
                self.celebration = None

        alive = []
        for p in self.particles:
            p.life -= dt
            if p.life <= 0:
                continue
            p.x += p.vx * dt
            p.y += p.vy * dt
            if p.kind == "coin":
                p.vy += 960.0 * dt
            elif p.kind == "firework":
                p.vx *= (1.0 - 1.9 * dt)
                p.vy = p.vy * (1.0 - 1.9 * dt) + 120.0 * dt
            else:
                p.vx *= (1.0 - 1.6 * dt)
                p.vy *= (1.0 - 1.6 * dt)
            p.angle += p.vangle * dt
            alive.append(p)
        self.particles = alive

    # --- Rendering ---
    def render(self):
        rt = self.rt
        rt.clear(10, 7, 24, 255)

        # 1. Frameless-top Giant 2D Cabinet Backdrop
        rt.blit(self.bg_tex, 0, 0)

        # 2. Payline Number Badges (1..10 left rail, 11..20 right rail)
        self._draw_payline_badges()

        # 3. Clipped GIANT 2D 5x3 Reel Bay (y: 16..504, 666x488 px!)
        rt.set_clip((BAY_X, BAY_Y, BAY_W, BAY_H))
        for col, reel in enumerate(self.reels):
            rx = reel_x(col)
            if self.anticipation_reel == col:
                glow_a = int(65 + 45 * math.sin(self.elapsed * 18.0))
                rt.fill_rect(rx, BAY_Y, CELL_W, BAY_H, (255, 205, 45), glow_a)

            off = int(round(reel.offset_y))
            if reel.state == "spin":
                top_extra = reel.strip[(reel.strip_idx + 1) % len(reel.strip)]
                rt.blit(self.sym_tex[top_extra], rx, BAY_Y - ROW_STRIDE + off, CELL_W, CELL_H)
            for row in range(3):
                sym = reel.visible[row]
                rt.blit(self.sym_tex[sym], rx, cell_y(row) + off, CELL_W, CELL_H)
            if reel.state == "kick":
                bot_extra = reel.strip[0]
                rt.blit(self.sym_tex[bot_extra], rx, BAY_Y + 3 * ROW_STRIDE + off, CELL_W, CELL_H)

            if self.anticipation_reel == col:
                rt.draw_rect(rx + 2, BAY_Y + 2, CELL_W - 4, BAY_H - 4, (255, 228, 95), 255, 4)

        rt.blit(self.shade_tex, 0, 0)

        # 4. Winning Paylines & Highlights
        if self.active_spin is None and self.engine.last_result:
            self._draw_winning_lines()
        rt.set_clip(None)

        # 5. Info Ticker Strip (or Custom Banner from Phone)
        now = time.time()
        if self.engine.custom_banner and now < self.engine.custom_banner_until:
            pulse = int(45 + 30 * math.sin(self.elapsed * 7.0))
            rt.fill_rect(12, 518, 696, 36, (148, 24, 92), 235)
            rt.draw_rect(12, 518, 696, 36, (255, 224, 98), 255, 2)
            self.f_ui.draw(f"★  {self.engine.custom_banner.upper()}  ★", 360, 526, (255, 248, 165 + pulse // 2), align="center", shadow=True)
        else:
            self.f_ui.draw(self.status_msg, 360, 526, self.status_color, align="center", scale=0.92, shadow=True)

        # 6. Bottom HUD Deck + [A] INICIAR / DETENER Button
        self._draw_hud_deck()

        # 7. Footer Strip (with subtle wireless status dot + console name)
        self._draw_footer_bar()

        # 8. 2D Coins + Fireworks + Sparks
        for p in self.particles:
            alpha = int(255 * min(1.0, p.life / max(0.01, p.max_life * 0.45)))
            if p.kind == "coin":
                rt.blit(self.coin_tex, p.x - p.size / 2, p.y - p.size / 2, p.size, p.size, angle=p.angle, alpha=alpha)
            else:
                rt.blit(self.spark_tex, p.x - p.size / 2, p.y - p.size / 2, p.size, p.size,
                        angle=p.angle, alpha=alpha, color=p.color)

        # 9. Celebration Banner Overlay
        if self.celebration:
            self._draw_celebration()

        # 10. Modals
        if self.show_paytable:
            self._draw_paytable_modal()
        elif self.engine.show_qr_overlay:
            self._draw_connection_modal()

        rt.present()

    def _draw_payline_badges(self):
        rt = self.rt
        active_n = self.engine.active_lines
        win_lines = set()
        if self.active_spin is None and self.engine.last_result:
            for lw in self.engine.last_result["line_wins"]:
                win_lines.add(lw["line"])

        # 10 badges evenly spaced along the 488px tall reel bay
        for i in range(10):
            y = BAY_Y + 8 + i * 48
            ln_l = i + 1
            col_l = PAYLINE_COLORS[i]
            is_on_l = ln_l <= active_n
            is_win_l = ln_l in win_lines
            rt.fill_rect(7, y, 17, 36, col_l if is_on_l else (38, 34, 56), 255 if is_win_l else (195 if is_on_l else 55))
            if is_win_l:
                rt.draw_rect(6, y - 1, 19, 38, (255, 255, 255), 255, 2)
            self.f_small.draw(str(ln_l), 15, y + 10, (10, 8, 18) if is_on_l else (110, 105, 135), align="center", scale=0.80)

            ln_r = i + 11
            col_r = PAYLINE_COLORS[i + 10]
            is_on_r = ln_r <= active_n
            is_win_r = ln_r in win_lines
            rt.fill_rect(696, y, 17, 36, col_r if is_on_r else (38, 34, 56), 255 if is_win_r else (195 if is_on_r else 55))
            if is_win_r:
                rt.draw_rect(695, y - 1, 19, 38, (255, 255, 255), 255, 2)
            self.f_small.draw(str(ln_r), 704, y + 10, (10, 8, 18) if is_on_r else (110, 105, 135), align="center", scale=0.80)

    def _draw_winning_lines(self):
        rt = self.rt
        ev = self.engine.last_result
        lws = ev["line_wins"]
        sc_pos = ev["scatter_positions"] if ev["scatter_count"] >= 3 else []
        if not lws and not sc_pos:
            return

        pulse = 0.5 + 0.5 * math.sin(self.elapsed * 8.0)
        if self.win_display_timer <= 1.0 or self.win_cycle_idx == 0:
            to_show = lws
        else:
            to_show = [lws[(self.win_cycle_idx - 1) % len(lws)]]

        for lw in to_show:
            lidx = lw["line"] - 1
            col = PAYLINE_COLORS[lidx % len(PAYLINE_COLORS)]
            pat = PAYLINES[lidx]
            for c in range(4):
                x1, y1 = cell_center(c, pat[c])
                x2, y2 = cell_center(c + 1, pat[c + 1])
                rt.draw_thick_line(x1, y1, x2, y2, 7, col, int(115 + 75 * pulse))
                rt.draw_thick_line(x1, y1, x2, y2, 3, (255, 255, 240), int(175 + 70 * pulse))

            for c, r in lw["cells"]:
                cx = reel_x(c) + 4
                cy = cell_y(r) + 4
                rt.draw_rect(cx, cy, CELL_W - 8, CELL_H - 8, col, int(195 + 60 * pulse), 4)
                rt.draw_rect(cx + 4, cy + 4, CELL_W - 16, CELL_H - 16, (255, 248, 195), int(160 + 85 * pulse), 2)

            if len(to_show) == 1:
                mid_c, mid_r = lw["cells"][len(lw["cells"]) // 2]
                px, py = cell_center(mid_c, mid_r)
                pill = f"+${fmt_num(lw['payout'])}"
                pw = self.f_med.measure(pill) + 28
                rt.fill_rect(px - pw // 2, py - 22, pw, 42, (18, 10, 32), 235)
                rt.draw_rect(px - pw // 2, py - 22, pw, 42, col, 255, 3)
                self.f_med.draw(pill, px, py - 15, (255, 242, 130), align="center", shadow=True)

        for c, r in sc_pos:
            cx = reel_x(c) + 4
            cy = cell_y(r) + 4
            rt.draw_rect(cx, cy, CELL_W - 8, CELL_H - 8, (95, 255, 195), int(195 + 60 * pulse), 5)

    def _draw_hud_deck(self):
        rt = self.rt
        # Box 1: CRÉDITOS (TOPE $1,000)
        lbl_cred = "CRÉDITOS · TOPE" if self.engine.credits >= MAX_CREDITS else "CRÉDITOS ($ MXN)"
        self.f_small.draw(lbl_cred, 108, 582, (120, 255, 165) if self.engine.credits >= MAX_CREDITS else (215, 190, 245), align="center", scale=0.86)
        cred_col = (120, 255, 165) if self.engine.credits >= MAX_CREDITS else (
            (255, 228, 105) if self.engine.credits >= self.engine.total_bet else (255, 110, 110)
        )
        self.f_med.draw(f"${fmt_num(self.engine.credits)}", 108, 616, cred_col, align="center", shadow=True)

        # Box 2: APUESTA
        bet_lbl = f"GRATIS ({self.engine.free_spins})" if self.engine.free_spins > 0 else f"APUESTA ({self.engine.active_lines}L)"
        self.f_small.draw(bet_lbl, 274, 582, (110, 255, 195) if self.engine.free_spins > 0 else (185, 225, 255), align="center", scale=0.88)
        self.f_med.draw(f"${fmt_num(self.engine.total_bet)}", 274, 616, (125, 232, 255), align="center", shadow=True)

        # Box 3: PREMIO
        self.f_small.draw("PREMIO", 414, 582, (195, 245, 215), align="center", scale=0.92)
        win_val = int(round(self.displayed_win)) if self.target_win > 0 else self.engine.last_win
        win_col = (105, 255, 155) if win_val > 0 else (120, 115, 145)
        self.f_med.draw(f"${fmt_num(win_val)}", 414, 616, win_col, align="center", shadow=True)

        # Box 4 (484..702): Big [A] INICIAR (Green) / [A] DETENER (Pulsing Red while Auto is ON!)
        is_running = self.engine.auto_spin or (self.active_spin is not None)
        btn_tex = self.btn_stop_tex if is_running else self.btn_start_tex
        pulse = int(225 + 30 * math.sin(self.elapsed * (10.0 if is_running else 4.5)))
        rt.blit(btn_tex, 484, 576, 218, 92, color=(255, pulse, pulse) if is_running else (pulse, 255, pulse))

    def _draw_footer_bar(self):
        rt = self.rt
        net_ok = bool(self.engine.network_info.get("ip"))
        rt.fill_rect(18, 696, 10, 10, (80, 245, 148) if net_ok else (255, 185, 70), 235)
        cname = self.engine.display_name().upper()
        msg = f"{cname}  ·  [A] AUTO ON/OFF  ·  [SELECT/L2] TELÉFONO  ·  [SELECT+START] SALIR"
        self.f_small.draw(msg, 368, 693, (230, 220, 175), align="center", scale=0.82)

    def _draw_celebration(self):
        rt = self.rt
        cel = self.celebration
        t = cel["timer"]
        scale_in = min(1.0, t / 0.22)
        pulse = 1.0 + 0.04 * math.sin(t * 10.0)
        sc = (0.5 + 0.5 * scale_in) * pulse

        rt.fill_rect(52, 140, 616, 244, (14, 6, 28), int(232 * scale_in))
        rt.draw_rect(52, 140, 616, 244, cel["color"], 255, 4)
        rt.draw_rect(60, 148, 600, 228, cel["accent"], 220, 2)

        self.f_big.draw(cel["title"], 360, 164, cel["color"], align="center", scale=min(1.0, sc), shadow=True)
        self.f_med.draw(cel["sub"], 360, 246, (255, 248, 225), align="center", shadow=True)
        if cel["amount"] > 0:
            shown = int(round(cel["amount"] * min(1.0, t / 0.9)))
            self.f_title.draw(f"+${fmt_num(shown)}", 360, 302, (120, 255, 155), align="center", shadow=True)

    def _draw_paytable_modal(self):
        rt = self.rt
        rt.fill_rect(26, 26, 668, 668, (14, 10, 30), 248)
        rt.draw_rect(26, 26, 668, 668, (245, 198, 72), 255, 3)

        self.f_title.draw("TABLA DE PAGOS 2027", 360, 42, (255, 225, 95), align="center", shadow=True)
        self.f_small.draw("TOPE MÁXIMO DE PREMIO Y SALDO: $1,000 PESOS", 360, 92, (120, 255, 175), align="center")

        for idx, sym in enumerate(SYMBOLS):
            col_i = idx % 2
            row_i = idx // 2
            bx = 46 + col_i * 320
            by = 122 + row_i * 98
            rt.fill_rect(bx, by, 306, 88, (26, 18, 52), 225)
            rt.draw_rect(bx, by, 306, 88, (125, 98, 175), 180, 1)
            rt.blit(self.sym_tex[sym], bx + 12, by + 6, 62, 76)
            self.f_ui.draw(SYMBOL_LABELS[sym].upper(), bx + 86, by + 10, (255, 228, 120), scale=0.88)

            if sym == "SCATTER":
                self.f_small.draw("3× = 5 GIROS GRATIS (×2)", bx + 86, by + 40, (110, 255, 195), scale=0.84)
                self.f_small.draw("4×=8 GIROS · 5×=10 (×3)", bx + 86, by + 60, (180, 240, 215), scale=0.82)
            else:
                pt = PAYTABLE[sym]
                if sym == "777":
                    self.f_small.draw("5× = JACKPOT $1,000!", bx + 86, by + 38, (255, 110, 110), scale=0.86)
                    self.f_small.draw(f"4×: {pt[4]}   3×: {pt[3]}", bx + 86, by + 60, (235, 230, 255), scale=0.88)
                elif sym == "WILD":
                    self.f_small.draw("SUSTITUYE TODOS (EX. BONUS)", bx + 86, by + 38, (240, 195, 255), scale=0.72)
                    self.f_small.draw(f"5×:{pt[5]}  4×:{pt[4]}  3×:{pt[3]}", bx + 86, by + 60, (235, 230, 255), scale=0.86)
                elif sym == "CHERRY":
                    self.f_small.draw(f"5×:{pt[5]}  4×:{pt[4]}  3×:{pt[3]}  2×:{pt[2]}", bx + 86, by + 46, (235, 230, 255), scale=0.84)
                else:
                    self.f_small.draw(f"5×: {pt[5]}   4×: {pt[4]}   3×: {pt[3]}", bx + 86, by + 46, (235, 230, 255), scale=0.88)

        self.f_ui.draw("PULSA [A] O [B] PARA VOLVER AL JUEGO", 360, 640, (255, 225, 115), align="center")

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

    def _draw_connection_modal(self):
        rt = self.rt
        ni = self.engine.network_info
        self._rebuild_qrs()

        rt.fill_rect(22, 22, 676, 676, (10, 8, 26), 252)
        rt.draw_rect(22, 22, 676, 676, (95, 235, 255), 255, 3)

        self.f_title.draw(f"CONTROL TELÉFONO ({self.engine.display_name().upper()})", 360, 36, (115, 240, 255), align="center", scale=0.86, shadow=True)
        self.f_ui.draw("SIN INSTALAR APK · ABRE CHROME O SAFARI", 360, 84, (255, 228, 105), align="center", scale=0.86)

        rt.fill_rect(42, 118, 636, 134, (22, 16, 48), 245)
        rt.draw_rect(42, 118, 636, 134, (250, 205, 78), 240, 2)
        if ni.get("mode") == "hotspot":
            self.f_ui.draw(f"1. WI-FI:  {ni.get('ssid', 'R36-SLOTS')}   |   CLAVE:  {ni.get('password', '77777777')}", 360, 134, (130, 255, 195), align="center", scale=0.86)
        else:
            self.f_ui.draw(f"1. MISMO WI-FI EN CONSOLAS Y TELÉFONO ({ni.get('status', '')})", 360, 134, (130, 255, 195), align="center", scale=0.82)
        self.f_small.draw("2. ESCRIBE ESTA DIRECCIÓN EN CHROME / SAFARI:", 360, 168, (220, 215, 245), align="center", scale=0.9)
        self.f_title.draw(ni.get("url", "http://10.42.0.1:8080"), 360, 196, (255, 236, 110), align="center", scale=0.92, shadow=True)

        if self.qr_wifi_mat:
            rt.fill_rect(58, 268, 286, 264, (18, 14, 40), 235)
            rt.draw_rect(58, 268, 286, 264, (245, 198, 72), 200, 1)
            self.f_small.draw("QR OPCIONAL 1: WI-FI", 201, 280, (255, 225, 110), align="center")
            self._draw_qr_matrix(self.qr_wifi_mat, 96, 308, 210)

            rt.fill_rect(376, 268, 286, 264, (18, 14, 40), 235)
            rt.draw_rect(376, 268, 286, 264, (95, 235, 255), 200, 1)
            self.f_small.draw("QR OPCIONAL 2: ABRIR WEB", 519, 280, (115, 240, 255), align="center")
            self._draw_qr_matrix(self.qr_url_mat, 414, 308, 210)
        else:
            rt.fill_rect(190, 268, 340, 264, (18, 14, 40), 235)
            rt.draw_rect(190, 268, 340, 264, (95, 235, 255), 200, 1)
            self.f_small.draw("QR OPCIONAL (CÁMARA DEL TELÉFONO)", 360, 280, (115, 240, 255), align="center")
            if self.qr_url_mat:
                self._draw_qr_matrix(self.qr_url_mat, 255, 308, 210)

        rt.fill_rect(42, 546, 636, 84, (20, 15, 40), 235)
        rt.draw_rect(42, 546, 636, 84, (130, 108, 190), 180, 1)
        self.f_small.draw("• TODAS LAS R36 EN EL MISMO WI-FI APARECEN AUTOMÁTICAMENTE ARRIBA EN TU CELULAR", 360, 560, (255, 232, 130), align="center", scale=0.72)
        self.f_small.draw("• CAMBIA ENTRE CONSOLAS EN 1 TOQUE · PROBABILIDAD 30% · TOPE $1,000 PESOS", 360, 585, (225, 222, 245), align="center", scale=0.74)
        self.f_small.draw("• EN EL TELÉFONO PUEDES VACIAR ($0) O AUMENTAR CRÉDITOS AL INSTANTE", 360, 608, (150, 245, 195), align="center", scale=0.76)

        self.f_ui.draw("[X] CAMBIAR HOTSPOT/WI-FI    [A / B / SELECT] VOLVER", 360, 646, (130, 248, 190), align="center", scale=0.86)

    def run(self):
        last_ticks = self.rt.ticks()
        while self.running:
            now = self.rt.ticks()
            dt = min(0.05, max(0.001, (now - last_ticks) / 1000.0))
            last_ticks = now

            self._poll_inputs(dt)
            self.update(dt)
            self.render()

            frame_ms = self.rt.ticks() - now
            if frame_ms < 16:
                self.rt.delay(16 - frame_ms)

        self.shutdown()

    def run_screenshot_test(self, out_dir: str):
        from PIL import Image
        os.makedirs(out_dir, exist_ok=True)

        def snap(fname):
            self.render()
            raw = self.rt.capture_rgba()
            img = Image.frombytes("RGBA", (SCREEN_W, SCREEN_H), raw)
            img.save(os.path.join(out_dir, fname))
            print(f"Saved screenshot: {os.path.join(out_dir, fname)}")

        # 1. Giant 2D Idle Cabinet (no top marquee, green [A] INICIAR)
        self.elapsed = 1.0
        snap("01_giant_2d_idle.png")

        # 2. Giant 2D Active Auto-Betting state (red [A] DETENER!)
        self.engine.auto_spin = True
        self.status_msg = "APUESTA AUTOMÁTICA ACTIVA · PULSA [A] PARA DETENER"
        self.status_color = (255, 228, 125)
        snap("02_giant_2d_auto_running.png")
        self.engine.auto_spin = False

        # 3. $1,000 Max Cap Jackpot 2027 Celebration + Fireworks
        self.engine.queue_outcome("jackpot", replace_next=True)
        pkg = self.engine.prepare_spin("phone")
        for c in range(5):
            self.reels[c].visible = pkg["grid"][c]
            self.reels[c].state = "idle"
        self.active_spin = pkg
        self._on_spin_finished()
        self.update(0.30)
        snap("03_jackpot_1000_cap.png")

        self.shutdown()

    def shutdown(self):
        self.engine.save_state()
        self.web_server.stop()
        self.rt.close()


def main():
    parser = argparse.ArgumentParser(description="Royal Ultra 2027 Giant 2D Slots for R36 Ultra")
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
