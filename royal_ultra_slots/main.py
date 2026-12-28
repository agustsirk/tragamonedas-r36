#!/usr/bin/env python3
"""
Royal Ultra 2027 — Fin de Año 2026 / ¡Feliz Año Nuevo 2027!
60 FPS 3D-Simulated 5-Reel x 3-Row (20-Payline) Slot Machine for R36 Ultra (720x720)
Features:
- True 3D cylindrical rotating drum projection with foreshortening & Lambertian lighting
- Live New Year 2026-2027 Fireworks & 3D tumbling gold coins
- 1-Button Mode (default ON: play using only [A]!) + toggleable full controls from phone
- Direct raw SDL2 joystick polling fixing R36 Ultra SELECT (btn 8/12/16) & START (btn 9)
- Offline Wi-Fi Hotspot + Mobile Remote & Master Control Panel (zero APK needed!)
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
    PAYLINES,
    PAYLINE_COLORS,
    PAYTABLE,
    SYMBOLS,
    SYMBOL_LABELS,
    SlotEngine,
)
from web_server import SlotWebServer, get_local_ip

# Layout constants (720x720 1:1 R36 Ultra IPS display)
SCREEN_W = 720
SCREEN_H = 720
BAY_X = 42
BAY_Y = 120
CELL_W = 124
CELL_H = 124
REEL_GAP = 4
BAY_W = 5 * CELL_W + 4 * REEL_GAP   # 636
BAY_H = 3 * CELL_H                   # 372

# 3D Cylinder geometry for the 5 rotating slot drums
DRUM_CY = BAY_Y + BAY_H / 2.0        # 306.0
DRUM_RADIUS = 238.0                  # Virtual 3D cylinder radius in px
DRUM_STEP_RAD = 0.515                # Angular spacing between adjacent faces (~29.5 deg)


def reel_x(col: int) -> int:
    return BAY_X + col * (CELL_W + REEL_GAP)


def cell_center_3d(col: int, row: int):
    """Screen center of a resting 3D cylinder face (row 0=top, 1=center, 2=bottom)."""
    theta = (row - 1) * DRUM_STEP_RAD
    cy = int(round(DRUM_CY + DRUM_RADIUS * math.sin(theta)))
    cx = reel_x(col) + CELL_W // 2
    return (cx, cy)


def fmt_num(n: int) -> str:
    return f"{int(n):,}"


class ReelStrip3D:
    """Physics-driven 3D rotating drum column with 5 visible angular faces (-1..+3)."""

    def __init__(self, col: int, initial_syms):
        self.col = col
        # visible = [row0, row1, row2]
        self.visible = list(initial_syms)
        self.top_peek = random.choice(SYMBOLS)
        self.bot_peek = random.choice(SYMBOLS)
        self.target = list(initial_syms)
        self.state = "idle"  # idle | kick | spin | bounce
        self.timer = 0.0
        self.stop_at = 0.0
        self.scroll_frac = 0.0  # fractional face offset (-0.3..1.0)
        self.speed_faces = 15.2  # faces/sec
        self.bounce_t = 0.0
        self.strip = []
        self.strip_idx = 0
        self.anticipation = False
        self.just_stopped = False

    def start_spin(self, target_syms, stop_delay: float, anticipation: bool = False):
        self.target = list(target_syms)
        self.state = "kick"
        self.timer = 0.0
        self.stop_at = stop_delay
        self.scroll_frac = 0.0
        self.bounce_t = 0.0
        self.anticipation = anticipation
        self.just_stopped = False
        self.strip = [random.choice(SYMBOLS) for _ in range(36)]
        self.strip_idx = 0

    def force_stop(self):
        if self.state in ("kick", "spin"):
            self.visible = list(self.target)
            self.top_peek = random.choice(SYMBOLS)
            self.bot_peek = random.choice(SYMBOLS)
            self.state = "bounce"
            self.bounce_t = 0.0
            self.scroll_frac = 0.16
            self.just_stopped = True

    def update(self, dt: float) -> bool:
        self.just_stopped = False
        if self.state == "idle":
            self.scroll_frac = 0.0
            return False

        self.timer += dt
        if self.state == "kick":
            dur = 0.085
            p = min(1.0, self.timer / dur)
            self.scroll_frac = -0.18 * math.sin(p * math.pi * 0.5)
            if self.timer >= dur:
                self.state = "spin"
                self.scroll_frac = 0.0
            return False

        if self.state == "spin":
            spd = self.speed_faces * (1.22 if self.anticipation else 1.0)
            self.scroll_frac += spd * dt
            while self.scroll_frac >= 1.0:
                self.scroll_frac -= 1.0
                self.strip_idx = (self.strip_idx + 1) % len(self.strip)
                self.bot_peek = self.visible[2]
                self.visible = [self.top_peek, self.visible[0], self.visible[1]]
                self.top_peek = self.strip[self.strip_idx]
            if self.timer >= self.stop_at:
                self.visible = list(self.target)
                self.top_peek = random.choice(SYMBOLS)
                self.bot_peek = random.choice(SYMBOLS)
                self.state = "bounce"
                self.bounce_t = 0.0
                self.scroll_frac = 0.17
                self.just_stopped = True
                return True
            return False

        if self.state == "bounce":
            self.bounce_t += dt
            dur = 0.24
            if self.bounce_t >= dur:
                self.state = "idle"
                self.scroll_frac = 0.0
            else:
                p = self.bounce_t / dur
                self.scroll_frac = 0.17 * math.exp(-5.2 * p) * math.cos(p * math.pi * 1.6)
            return False
        return False


class Particle:
    __slots__ = ("kind", "x", "y", "vx", "vy", "angle", "vangle", "size", "life", "max_life", "color", "spin3d")

    def __init__(self, kind, x, y, vx, vy, size=32, life=1.4, color=(255, 225, 110)):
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
        self.spin3d = random.uniform(0, math.tau)


class RoyalUltraApp:
    def __init__(self, fullscreen=False, port=8080, hotspot_script=None):
        self.fullscreen = fullscreen
        self.port = port
        self.hotspot_script = hotspot_script
        self.running = True

        self.rt = SDL2Runtime(SCREEN_W, SCREEN_H, "Royal Ultra 2027 — Año Nuevo 3D", fullscreen=fullscreen)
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
        self.btn_up_tex = self.rt.load_zimg(os.path.join(ASSETS_DIR, "btn_spin_up.zimg"))
        self.btn_dn_tex = self.rt.load_zimg(os.path.join(ASSETS_DIR, "btn_spin_down.zimg"))

        self.sym_tex = {}
        for s in SYMBOLS:
            self.sym_tex[s] = self.rt.load_zimg(os.path.join(ASSETS_DIR, f"sym_{s.lower()}.zimg"))

        self.f_small = self.rt.load_font(ASSETS_DIR, "font_small")
        self.f_ui = self.rt.load_font(ASSETS_DIR, "font_ui")
        self.f_med = self.rt.load_font(ASSETS_DIR, "font_med")
        self.f_title = self.rt.load_font(ASSETS_DIR, "font_title")
        self.f_big = self.rt.load_font(ASSETS_DIR, "font_big")

        # 3D Reels
        self.reels = [ReelStrip3D(c, self.engine.grid[c]) for c in range(5)]
        self.active_spin = None
        self.anticipation_reel = None
        self.tick_accum = 0.0

        # Animations, fireworks & celebration state
        self.elapsed = 0.0
        self.particles = []
        self.bg_fireworks = []  # Subtle festive sky fireworks behind/around marquee
        self.next_ambient_fw = 1.6
        self.win_display_timer = 0.0
        self.win_cycle_idx = 0
        self.displayed_win = 0.0
        self.target_win = 0
        self.celebration = None
        self.status_msg = "¡FELIZ AÑO NUEVO 2027! PULSA [A] PARA GIRAR"
        self.status_color = (255, 236, 150)
        self.auto_delay = 0.0
        self.spin_btn_press_t = 0.0

        # Modals
        self.show_paytable = False
        self.qr_cache_key = None
        self.qr_wifi_mat = None
        self.qr_url_mat = None

        # Raw joystick edge tracking (proven R36 Ultra ArkOS mapping!)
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
    def spawn_coins(self, count: int, origin_y: int = 390):
        for _ in range(count):
            x = random.uniform(110, 610)
            vx = random.uniform(-235, 235)
            vy = random.uniform(-590, -250)
            sz = random.randint(24, 42)
            self.particles.append(Particle("coin", x, origin_y, vx, vy, size=sz, life=random.uniform(1.3, 2.2)))

    def spawn_sparks(self, cx: int, cy: int, count: int = 12, color=(255, 235, 135)):
        for _ in range(count):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(45, 220)
            self.particles.append(
                Particle("spark", cx, cy, math.cos(ang) * spd, math.sin(ang) * spd,
                         size=random.randint(18, 40), life=random.uniform(0.45, 0.95), color=color)
            )

    def spawn_firework(self, cx: int = None, cy: int = None, play_sound: bool = False, foreground: bool = True):
        """Launch a festive multi-ring 2027 New Year firework burst!"""
        if cx is None:
            cx = random.randint(90, 630)
        if cy is None:
            cy = random.randint(135, 340) if foreground else random.randint(24, 96)
        palette = [
            (255, 225, 78),   # Champagne Gold
            (95, 240, 255),   # Electric Cyan
            (255, 95, 185),   # Festive Magenta
            (110, 255, 165),  # Emerald Spark
            (255, 135, 75),   # Warm Amber
        ]
        col = random.choice(palette)
        col2 = random.choice(palette)
        target_list = self.particles if foreground else self.bg_fireworks
        n_rays = 24 if foreground else 14
        for i in range(n_rays):
            ang = (i / n_rays) * math.tau + random.uniform(-0.08, 0.08)
            spd = random.uniform(120, 270) if foreground else random.uniform(55, 130)
            c = col if i % 2 == 0 else col2
            target_list.append(
                Particle("firework", cx, cy, math.cos(ang) * spd, math.sin(ang) * spd,
                         size=random.randint(18, 34) if foreground else random.randint(12, 22),
                         life=random.uniform(0.65, 1.25), color=c)
            )
        if play_sound:
            self.audio.play("firework")

    # --- Spin orchestration ---
    def start_spin(self, source: str = "console"):
        self.spin_btn_press_t = 0.22
        if self.active_spin is not None:
            for r in self.reels:
                r.force_stop()
            return

        if self.celebration and self.celebration["timer"] > 0.35:
            self.celebration = None

        pkg = self.engine.prepare_spin(source=source)
        if not pkg:
            return
        if "error" in pkg:
            self.audio.play("error")
            self.status_msg = "¡SIN CRÉDITOS! RECARGA DESDE TU TELÉFONO"
            self.status_color = (255, 115, 115)
            self.engine.auto_spin = False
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
        else:
            self.status_msg = "¡SUERTE PARA EL 2027! GIRANDO RODILLOS 3D..."
            self.status_color = (255, 236, 155)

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
            self.spawn_coins(80, 420)
            for fx, fy in [(140, 190), (360, 150), (580, 190), (240, 280), (480, 280)]:
                self.spawn_firework(fx, fy, play_sound=False, foreground=True)
            self.celebration = {
                "title": "¡JACKPOT 2027!",
                "sub": "¡FELIZ AÑO NUEVO! 5× 2027",
                "amount": total_win,
                "timer": 0.0,
                "dur": 5.5,
                "color": (255, 224, 65),
                "accent": (255, 65, 90),
            }
            self.status_msg = f"¡¡¡FELIZ 2027 GRAND JACKPOT!!! +${fmt_num(total_win)}"
            self.status_color = (255, 228, 85)
            self.engine.auto_spin = False

        elif ev["tier"] == "mega":
            self.audio.play("jackpot", interrupt=True)
            self.spawn_coins(55, 410)
            self.spawn_firework(180, 190, foreground=True)
            self.spawn_firework(540, 190, foreground=True)
            self.celebration = {
                "title": "¡MEGA WIN 2027!",
                "sub": f"{len(ev['line_wins'])} LÍNEAS GANADORAS",
                "amount": total_win,
                "timer": 0.0,
                "dur": 4.2,
                "color": (255, 175, 55),
                "accent": (255, 75, 195),
            }
            self.status_msg = f"¡MEGA PREMIO AÑO NUEVO! +${fmt_num(total_win)}"
            self.status_color = (255, 200, 75)

        elif ev["tier"] == "big":
            self.audio.play("win_big", interrupt=True)
            self.spawn_coins(34, 400)
            self.spawn_firework(360, 175, foreground=True)
            self.celebration = {
                "title": "¡BIG WIN!",
                "sub": "¡BRINDIS POR EL 2027!",
                "amount": total_win,
                "timer": 0.0,
                "dur": 3.2,
                "color": (95, 238, 255),
                "accent": (255, 215, 75),
            }
            self.status_msg = f"¡GRAN PREMIO 2027! +${fmt_num(total_win)}"
            self.status_color = (110, 242, 255)

        elif ev["free_spins_awarded"] > 0:
            self.audio.play("free_spins", interrupt=True)
            self.spawn_coins(28, 390)
            self.spawn_firework(220, 200, foreground=True)
            self.spawn_firework(500, 200, foreground=True)
            self.celebration = {
                "title": "¡MEDIANOCHE 12:00!",
                "sub": f"+{ev['free_spins_awarded']} GIROS GRATIS (×{self.engine.free_spin_mult})",
                "amount": total_win,
                "timer": 0.0,
                "dur": 3.6,
                "color": (95, 255, 195),
                "accent": (255, 228, 88),
            }
            self.status_msg = f"¡12 CAMPANADAS! +{ev['free_spins_awarded']} GIROS GRATIS"
            self.status_color = (110, 255, 195)

        elif total_win > 0:
            self.audio.play("win_small", interrupt=True)
            self.spawn_coins(14, 395)
            for lw in ev["line_wins"][:3]:
                for c, r in lw["cells"]:
                    cx, cy = cell_center_3d(c, r)
                    self.spawn_sparks(cx, cy, 4, (255, 235, 130))
            first = ev["line_wins"][0]
            self.status_msg = (
                f"¡GANASTE ${fmt_num(total_win)}! · LÍNEA {first['line']}: "
                f"{first['count']}× {SYMBOL_LABELS[first['symbol']].upper()}"
            )
            self.status_color = (130, 255, 160)
        else:
            if pkg.get("forced_mode") == "near_miss":
                self.status_msg = "¡UF! ¡CASI JACKPOT 2027! INTENTA DE NUEVO"
                self.status_color = (255, 185, 95)
            elif self.engine.credits < self.engine.total_bet and self.engine.free_spins == 0:
                self.status_msg = "SIN CRÉDITOS · AUMENTA DESDE EL TELÉFONO"
                self.status_color = (255, 130, 125)
            else:
                self.status_msg = "¡FELIZ 2027! PULSA [A] PARA GIRAR"
                self.status_color = (220, 210, 245)

        self.auto_delay = 1.65 if total_win > 0 else 0.75

    # --- Input & Remote Commands ---
    def _process_remote_commands(self):
        for cmd, payload in self.engine.pop_commands():
            if cmd == "spin":
                self.start_spin(source="phone")
            elif cmd == "celebrate":
                self.audio.play("jackpot", interrupt=True)
                self.spawn_coins(65, 410)
                for fx, fy in [(150, 180), (360, 150), (570, 180)]:
                    self.spawn_firework(fx, fy, play_sound=False, foreground=True)
                text = payload.get("title", "¡FELIZ AÑO 2027!")
                self.celebration = {
                    "title": text[:20],
                    "sub": payload.get("sub", "FIN DE AÑO 2026 · 2027")[:28],
                    "amount": int(payload.get("amount", 0)),
                    "timer": 0.0,
                    "dur": 4.0,
                    "color": (255, 224, 72),
                    "accent": (255, 85, 165),
                }
            elif cmd == "fireworks":
                self.spawn_firework(160, 190, play_sound=True, foreground=True)
                self.spawn_firework(360, 150, play_sound=False, foreground=True)
                self.spawn_firework(560, 200, play_sound=False, foreground=True)
            elif cmd == "audio_changed":
                self.audio.muted = self.engine.muted
                self.audio.volume = self.engine.volume
            elif cmd == "switch_network":
                self._switch_network_mode(payload.get("mode", "hotspot"))
            elif cmd == "refresh_network":
                self._refresh_network_info()

    def _handle_action(self, action: str):
        # SELECT / Connection modal ALWAYS works (even in 1-button mode or locked mode)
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

        # Respect Master Lock
        if self.engine.buttons_locked:
            self.audio.play("error")
            self.status_msg = "PAUSA DEL ANFITRIÓN · ESPERA UN MOMENTO"
            self.status_color = (255, 178, 95)
            return

        # 1-BUTTON MODE (default ON): only [A] spins (keeps gameplay super simple for everyone!)
        if self.engine.one_button_mode:
            if action == "spin":
                self.start_spin(source="console")
            return

        # Full-button mode (optional, toggleable from Phone Master Panel)
        if action == "spin":
            self.start_spin(source="console")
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
            with self.engine.lock:
                self.engine.auto_spin = not self.engine.auto_spin
                self.engine._notify()
            self.audio.play("click")
            if self.engine.auto_spin and self.active_spin is None:
                self.auto_delay = 0.15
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

        # 1. Keyboard & Window events (for PC testing)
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

        # 2. Direct Raw Joystick Polling (EXACT R36 Ultra ArkOS button mapping!)
        # 0=A, 1=B, 2=X, 3=Y, 4=L1, 5=R1, 6=L2, 7=R2, 8=SELECT (+12/16 FN/SELECT clones), 9=START
        btns, hat, ax0, ax1 = self.rt.read_joystick_state()
        rising = btns - self.prev_joy_btns

        select_held = bool(btns & {8, 12, 16})
        start_held = bool(btns & {9, 10, 11})

        # Safe exit combo: SELECT + START held simultaneously
        if select_held and start_held and (rising & {8, 9, 10, 11, 12, 16}):
            self.running = False
            self.prev_joy_btns = btns
            return

        # Button 0 = A (Primary 1-Button Spin!)
        if 0 in rising:
            self._handle_action("spin")
        # SELECT (btn 8, plus clone aliases 12 & 16, plus L2 btn 6 as easy backup!)
        elif rising & {8, 12, 16, 6}:
            self._handle_action("toggle_qr")
        # B (btn 1)
        elif 1 in rising:
            self._handle_action("back")
        # X (btn 2)
        elif 2 in rising:
            self._handle_action("auto")
        # Y (btn 3)
        elif 3 in rising:
            self._handle_action("paytable")
        # L1 (btn 4)
        elif 4 in rising:
            self._handle_action("mute")
        # R1 (btn 5)
        elif 5 in rising:
            self._handle_action("max_bet")
        # START (btn 9) when SELECT is not held
        elif (9 in rising) and not select_held:
            self._handle_action("spin")

        # D-Pad Hat & Left Stick (active in full-button mode)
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
        if self.spin_btn_press_t > 0:
            self.spin_btn_press_t = max(0.0, self.spin_btn_press_t - dt)
        self._process_remote_commands()

        # Subtle festive ambient fireworks in the top sky
        self.next_ambient_fw -= dt
        if self.next_ambient_fw <= 0:
            self.next_ambient_fw = random.uniform(2.2, 4.5)
            self.spawn_firework(
                cx=random.choice([random.randint(45, 195), random.randint(525, 675)]),
                cy=random.randint(24, 88),
                play_sound=False,
                foreground=False,
            )

        # Update 3D reels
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
                        cx, cy = cell_center_3d(idx, row)
                        self.spawn_sparks(cx, cy, 12, (95, 255, 195))
                    elif r.visible[1] == "777" and idx >= 1:
                        cx, cy = cell_center_3d(idx, 1)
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
            if self.tick_accum >= 0.085:
                self.tick_accum = 0.0
                if any(r.state == "spin" for r in self.reels):
                    self.audio.play("tick")

            if not any_spinning:
                self._on_spin_finished()
        else:
            if self.target_win > 0 and self.displayed_win < self.target_win:
                step = max(20.0, self.target_win * 1.4) * dt
                self.displayed_win = min(float(self.target_win), self.displayed_win + step)

            if self.engine.last_result and self.engine.last_result["line_wins"]:
                self.win_display_timer += dt
                n_lines = len(self.engine.last_result["line_wins"])
                if self.win_display_timer > 1.2:
                    self.win_cycle_idx = int((self.win_display_timer - 1.2) / 1.35) % (n_lines + 1)

            if self.celebration is None and (self.engine.auto_spin or self.engine.free_spins > 0):
                self.auto_delay -= dt
                if self.auto_delay <= 0 and not self.show_paytable and not self.engine.show_qr_overlay:
                    if self.engine.free_spins > 0 or self.engine.credits >= self.engine.total_bet:
                        self.start_spin(source="auto")
                    else:
                        self.engine.auto_spin = False

        if self.celebration:
            self.celebration["timer"] += dt
            if self.celebration["timer"] >= self.celebration["dur"]:
                self.celebration = None

        # Update foreground & background particles
        for plist in (self.particles, self.bg_fireworks):
            alive = []
            for p in plist:
                p.life -= dt
                if p.life <= 0:
                    continue
                p.x += p.vx * dt
                p.y += p.vy * dt
                if p.kind == "coin":
                    p.vy += 980.0 * dt
                    p.spin3d += 11.5 * dt
                elif p.kind == "firework":
                    p.vx *= (1.0 - 1.9 * dt)
                    p.vy = p.vy * (1.0 - 1.9 * dt) + 120.0 * dt
                else:
                    p.vx *= (1.0 - 1.6 * dt)
                    p.vy *= (1.0 - 1.6 * dt)
                p.angle += p.vangle * dt
                alive.append(p)
            plist[:] = alive

    # --- Rendering ---
    def render(self):
        rt = self.rt
        rt.clear(8, 5, 18, 255)

        # 1. 3D-Perspective New Year 2026-2027 Cabinet Backdrop
        rt.blit(self.bg_tex, 0, 0)

        # 2. Ambient festive fireworks glowing behind/over top sky
        for p in self.bg_fireworks:
            alpha = int(220 * min(1.0, p.life / max(0.01, p.max_life * 0.6)))
            rt.blit(self.spark_tex, p.x - p.size / 2, p.y - p.size / 2, p.size, p.size,
                    angle=p.angle, alpha=alpha, color=p.color)

        # 3. Animated Marquee Lights
        self._draw_marquee_lights()

        # 4. Top Header: ¡FELIZ 2027! + Progressive Jackpot + Fin de Año 2026 badge
        title_g = int(224 + 28 * math.sin(self.elapsed * 3.8))
        self.f_title.draw("¡FELIZ 2027!", 360, 14, (255, title_g, 92), align="center", shadow=True)
        jp_pulse = int(218 + 37 * math.sin(self.elapsed * 4.8))
        self.f_ui.draw(f"JACKPOT  ${fmt_num(self.engine.jackpot_pool)}", 360, 62, (255, jp_pulse, 85), align="center", shadow=True)

        if self.engine.free_spins > 0:
            rt.fill_rect(34, 58, 174, 28, (14, 98, 66), 240)
            rt.draw_rect(34, 58, 174, 28, (110, 255, 195), 255, 2)
            self.f_small.draw(f"GRATIS: {self.engine.free_spins} (×{self.engine.free_spin_mult})", 121, 64, (220, 255, 235), align="center")
        else:
            self.f_small.draw("FIN DE AÑO 2026", 121, 65, (255, 215, 130), align="center", scale=0.92)

        # Right side of marquee: subtle wireless dot + connection hint
        net_ok = bool(self.engine.network_info.get("ip"))
        rt.fill_rect(674, 24, 10, 10, (80, 245, 148) if net_ok else (255, 185, 70), 235)
        if self.engine.buttons_locked:
            rt.fill_rect(512, 58, 174, 28, (130, 45, 20), 225)
            rt.draw_rect(512, 58, 174, 28, (255, 185, 90), 245, 1)
            self.f_small.draw("PAUSA ANFITRIÓN", 599, 64, (255, 232, 175), align="center")
        else:
            self.f_small.draw("SELECT: TELÉFONO", 599, 65, (185, 215, 245), align="center", scale=0.9)

        # 5. Payline Badges (1..20)
        self._draw_payline_badges()

        # 6. Clipped 3D Cylindrical Rotating Drums
        rt.set_clip((BAY_X, BAY_Y, BAY_W, BAY_H))
        self._draw_3d_drums()
        # Curved 3D glass reflection & cylindrical shadow overlay
        rt.blit(self.shade_tex, 0, 0)

        # 7. Winning Paylines & Pulsing Highlights
        if self.active_spin is None and self.engine.last_result:
            self._draw_winning_lines()
        rt.set_clip(None)

        # 8. Info Ticker Strip (or Custom Banner from Phone)
        now = time.time()
        if self.engine.custom_banner and now < self.engine.custom_banner_until:
            pulse = int(45 + 30 * math.sin(self.elapsed * 7.0))
            rt.fill_rect(20, 516, 680, 40, (148, 24, 92), 230)
            rt.draw_rect(20, 516, 680, 40, (255, 224, 98), 255, 2)
            self.f_ui.draw(f"★  {self.engine.custom_banner.upper()}  ★", 360, 526, (255, 248, 165 + pulse // 2), align="center", shadow=True)
        else:
            self.f_ui.draw(self.status_msg, 360, 526, self.status_color, align="center", shadow=True)

        # 9. Bottom 3D Perspective Console Deck (HUD + Illuminated 3D Physical [A] Button!)
        self._draw_3d_deck_hud()

        # 10. Bottom Footer Strip
        self._draw_footer_bar()

        # 11. Foreground 3D Tumbling Gold Coins + Fireworks + Additive Sparks
        for p in self.particles:
            alpha = int(255 * min(1.0, p.life / max(0.01, p.max_life * 0.45)))
            if p.kind == "coin":
                # True 3D coin flip compression on X-axis as it spins!
                w3d = max(5, int(p.size * (0.22 + 0.78 * abs(math.cos(p.spin3d)))))
                rt.blit(self.coin_tex, p.x - w3d / 2, p.y - p.size / 2, w3d, p.size, angle=p.angle * 0.35, alpha=alpha)
            else:
                rt.blit(self.spark_tex, p.x - p.size / 2, p.y - p.size / 2, p.size, p.size,
                        angle=p.angle, alpha=alpha, color=p.color)

        # 12. Celebration Banner Overlay
        if self.celebration:
            self._draw_celebration()

        # 13. Modals (Paytable or No-APK Phone Connection / QR Screen)
        if self.show_paytable:
            self._draw_paytable_modal()
        elif self.engine.show_qr_overlay:
            self._draw_connection_modal()

        rt.present()

    def _draw_3d_drums(self):
        """Render all 5 reels projected mathematically onto rotating 3D cylinders."""
        rt = self.rt
        for col, reel in enumerate(self.reels):
            rx = reel_x(col)
            cx = rx + CELL_W / 2.0

            # Anticipation golden spotlight glow inside 3D drum bay
            if self.anticipation_reel == col:
                glow_a = int(75 + 45 * math.sin(self.elapsed * 18.0))
                rt.fill_rect(rx, BAY_Y, CELL_W, BAY_H, (255, 205, 45), glow_a)

            # 5 cylinder slots: -1 (top horizon peek), 0 (top), 1 (center), 2 (bottom), 3 (bottom horizon peek)
            faces = [
                (-1, reel.top_peek),
                (0, reel.visible[0]),
                (1, reel.visible[1]),
                (2, reel.visible[2]),
                (3, reel.bot_peek),
            ]
            # Sort back-to-front by |theta| so center face always draws cleanly on top!
            proj = []
            for slot, sym in faces:
                theta = (slot - 1.0 + reel.scroll_frac) * DRUM_STEP_RAD
                if abs(theta) >= 1.44:
                    continue
                cos_t = max(0.06, math.cos(theta))
                sin_t = math.sin(theta)
                cy = DRUM_CY + DRUM_RADIUS * sin_t
                h_draw = max(6, int(round(CELL_H * 0.99 * cos_t)))
                # Subtle 3D perspective width taper toward cylinder top/bottom horizon
                w_draw = max(24, int(round((CELL_W + 2) * (0.85 + 0.15 * cos_t))))
                # 3D Lambertian lighting on curved cylinder surface
                lum = int(255 * (0.34 + 0.66 * (cos_t ** 0.85)))
                proj.append((abs(theta), sym, cx - w_draw / 2.0, cy - h_draw / 2.0, w_draw, h_draw, lum))

            proj.sort(key=lambda item: -item[0])
            for _, sym, dx, dy, dw, dh, lum in proj:
                rt.blit(self.sym_tex[sym], dx, dy, dw, dh, alpha=255, color=(lum, lum, lum))

            if self.anticipation_reel == col:
                rt.draw_rect(rx + 2, BAY_Y + 2, CELL_W - 4, BAY_H - 4, (255, 228, 95), 255, 4)

    def _draw_marquee_lights(self):
        rt = self.rt
        phase = int(self.elapsed * 8.0)
        palette = [(255, 232, 110), (95, 240, 255), (255, 115, 195)]
        for i in range(28):
            bx = 34 + i * 24
            lit = ((i + phase) % 3 == 0)
            col = palette[(i + phase) % 3] if lit else (95, 62, 24)
            rt.fill_rect(bx, 12, 7, 4, col, 255 if lit else 120)
            rt.fill_rect(bx, 96, 7, 4, col, 255 if lit else 120)

    def _draw_payline_badges(self):
        rt = self.rt
        active_n = self.engine.active_lines
        win_lines = set()
        if self.active_spin is None and self.engine.last_result:
            for lw in self.engine.last_result["line_wins"]:
                win_lines.add(lw["line"])

        for i in range(10):
            y = BAY_Y + 8 + i * 36
            ln_l = i + 1
            col_l = PAYLINE_COLORS[i]
            is_on_l = ln_l <= active_n
            is_win_l = ln_l in win_lines
            rt.fill_rect(21, y, 18, 28, col_l if is_on_l else (40, 35, 58), 255 if is_win_l else (190 if is_on_l else 55))
            if is_win_l:
                rt.draw_rect(20, y - 1, 20, 30, (255, 255, 255), 255, 2)
            self.f_small.draw(str(ln_l), 30, y + 6, (10, 8, 18) if is_on_l else (110, 105, 135), align="center", scale=0.82)

            ln_r = i + 11
            col_r = PAYLINE_COLORS[i + 10]
            is_on_r = ln_r <= active_n
            is_win_r = ln_r in win_lines
            rt.fill_rect(681, y, 18, 28, col_r if is_on_r else (40, 35, 58), 255 if is_win_r else (190 if is_on_r else 55))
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
        if self.win_display_timer <= 1.2 or self.win_cycle_idx == 0:
            to_show = lws
        else:
            to_show = [lws[(self.win_cycle_idx - 1) % len(lws)]]

        for lw in to_show:
            lidx = lw["line"] - 1
            col = PAYLINE_COLORS[lidx % len(PAYLINE_COLORS)]
            pat = PAYLINES[lidx]
            for c in range(4):
                x1, y1 = cell_center_3d(c, pat[c])
                x2, y2 = cell_center_3d(c + 1, pat[c + 1])
                rt.draw_thick_line(x1, y1, x2, y2, 7, col, int(115 + 75 * pulse))
                rt.draw_thick_line(x1, y1, x2, y2, 3, (255, 255, 240), int(175 + 70 * pulse))

            for c, r in lw["cells"]:
                cx, cy = cell_center_3d(c, r)
                theta = (r - 1) * DRUM_STEP_RAD
                cos_t = math.cos(theta)
                bw = int((CELL_W - 8) * (0.86 + 0.14 * cos_t))
                bh = int((CELL_H - 10) * cos_t)
                rt.draw_rect(cx - bw // 2, cy - bh // 2, bw, bh, col, int(195 + 60 * pulse), 4)
                rt.draw_rect(cx - bw // 2 + 4, cy - bh // 2 + 4, bw - 8, bh - 8, (255, 248, 195), int(160 + 85 * pulse), 2)

            if len(to_show) == 1:
                mid_c, mid_r = lw["cells"][len(lw["cells"]) // 2]
                px, py = cell_center_3d(mid_c, mid_r)
                pill = f"+${fmt_num(lw['payout'])}"
                pw = self.f_med.measure(pill) + 28
                rt.fill_rect(px - pw // 2, py - 22, pw, 42, (18, 10, 32), 235)
                rt.draw_rect(px - pw // 2, py - 22, pw, 42, col, 255, 3)
                self.f_med.draw(pill, px, py - 15, (255, 242, 130), align="center", shadow=True)

        for c, r in sc_pos:
            cx, cy = cell_center_3d(c, r)
            theta = (r - 1) * DRUM_STEP_RAD
            cos_t = math.cos(theta)
            bw = int((CELL_W - 8) * (0.86 + 0.14 * cos_t))
            bh = int((CELL_H - 10) * cos_t)
            rt.draw_rect(cx - bw // 2, cy - bh // 2, bw, bh, (95, 255, 195), int(195 + 60 * pulse), 5)

    def _draw_3d_deck_hud(self):
        rt = self.rt
        # Box 1: CRÉDITOS (22..194)
        self.f_small.draw("CRÉDITOS", 108, 586, (215, 190, 245), align="center")
        cred_col = (255, 228, 105) if self.engine.credits >= self.engine.total_bet else (255, 110, 110)
        self.f_med.draw(f"${fmt_num(self.engine.credits)}", 108, 618, cred_col, align="center", shadow=True)

        # Box 2: APUESTA / LÍNEAS (204..342)
        self.f_small.draw(f"APUESTA ({self.engine.active_lines}L)", 273, 586, (185, 225, 255), align="center")
        self.f_med.draw(f"${fmt_num(self.engine.total_bet)}", 273, 618, (125, 232, 255), align="center", shadow=True)

        # Box 3: PREMIO (352..478)
        self.f_small.draw("PREMIO", 415, 586, (195, 245, 215), align="center")
        win_val = int(round(self.displayed_win)) if self.target_win > 0 else self.engine.last_win
        win_col = (105, 255, 155) if win_val > 0 else (120, 115, 145)
        self.f_med.draw(f"${fmt_num(win_val)}", 415, 618, win_col, align="center", scale=0.92 if win_val >= 10000 else 1.0, shadow=True)

        # Box 4 (486..702): 3D Illuminated Physical Arcade Button!
        is_pressed = (self.spin_btn_press_t > 0) or (0 in self.prev_joy_btns)
        btn_tex = self.btn_dn_tex if is_pressed else self.btn_up_tex
        glow_c = 255 if is_pressed else int(232 + 23 * math.sin(self.elapsed * 5.0))
        rt.blit(btn_tex, 486, 582, 216, 86, color=(255, glow_c, glow_c))

    def _draw_footer_bar(self):
        if self.engine.one_button_mode:
            msg = "MODO 1 BOTÓN: [A] GIRAR   ·   [SELECT / L2] TELÉFONO   ·   [SELECT+START] SALIR"
            self.f_small.draw(msg, 360, 695, (235, 222, 168), align="center", scale=0.84)
        else:
            auto_lbl = "[X] AUTO:ON" if self.engine.auto_spin else "[X] AUTO"
            items = [
                ("[A] GIRAR", (255, 225, 95)),
                ("[◄►] APUESTA", (170, 215, 255)),
                ("[▲▼] LÍNEAS", (235, 175, 255)),
                (auto_lbl, (110, 255, 165) if self.engine.auto_spin else (185, 185, 210)),
                ("[Y] PAGOS", (215, 200, 240)),
                ("[SELECT] TEL", (125, 240, 255)),
            ]
            x = 26
            for txt, col in items:
                self.f_small.draw(txt, x, 695, col, scale=0.84)
                x += self.f_small.measure(txt, scale=0.84) + 18

    def _draw_celebration(self):
        rt = self.rt
        cel = self.celebration
        t = cel["timer"]
        scale_in = min(1.0, t / 0.25)
        pulse = 1.0 + 0.04 * math.sin(t * 10.0)
        sc = (0.5 + 0.5 * scale_in) * pulse

        rt.fill_rect(52, 180, 616, 244, (14, 6, 28), int(232 * scale_in))
        rt.draw_rect(52, 180, 616, 244, cel["color"], 255, 4)
        rt.draw_rect(60, 188, 600, 228, cel["accent"], 220, 2)

        self.f_big.draw(cel["title"], 360, 204, cel["color"], align="center", scale=min(1.0, sc), shadow=True)
        self.f_med.draw(cel["sub"], 360, 286, (255, 248, 225), align="center", shadow=True)
        if cel["amount"] > 0:
            shown = int(round(cel["amount"] * min(1.0, t / 1.1)))
            self.f_title.draw(f"+${fmt_num(shown)}", 360, 342, (120, 255, 155), align="center", shadow=True)

    def _draw_paytable_modal(self):
        rt = self.rt
        rt.fill_rect(26, 26, 668, 668, (14, 10, 30), 248)
        rt.draw_rect(26, 26, 668, 668, (245, 198, 72), 255, 3)

        self.f_title.draw("TABLA DE PAGOS 2027", 360, 42, (255, 225, 95), align="center", shadow=True)
        self.f_small.draw("MULTIPLICADORES POR APUESTA DE LÍNEA (20 LÍNEAS)", 360, 92, (185, 175, 225), align="center")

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
                    self.f_small.draw("5× = GRAND JACKPOT 2027!", bx + 94, by + 38, (255, 110, 110), scale=0.82)
                    self.f_small.draw(f"4×: {pt[4]}   3×: {pt[3]}", bx + 94, by + 60, (235, 230, 255), scale=0.88)
                elif sym == "WILD":
                    self.f_small.draw("SUSTITUYE TODOS (EX. BONUS)", bx + 94, by + 38, (240, 195, 255), scale=0.72)
                    self.f_small.draw(f"5×:{pt[5]}  4×:{pt[4]}  3×:{pt[3]}", bx + 94, by + 60, (235, 230, 255), scale=0.86)
                elif sym == "CHERRY":
                    self.f_small.draw(f"5×:{pt[5]}  4×:{pt[4]}  3×:{pt[3]}  2×:{pt[2]}", bx + 94, by + 46, (235, 230, 255), scale=0.84)
                else:
                    self.f_small.draw(f"5×: {pt[5]}   4×: {pt[4]}   3×: {pt[3]}", bx + 94, by + 46, (235, 230, 255), scale=0.88)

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
        """
        Ultra-clear Phone Connection screen — works WITHOUT ANY QR APK!
        Displays big readable Wi-Fi credentials & browser URL + optional QR shortcuts.
        """
        rt = self.rt
        ni = self.engine.network_info
        self._rebuild_qrs()

        rt.fill_rect(22, 22, 676, 676, (10, 8, 26), 252)
        rt.draw_rect(22, 22, 676, 676, (95, 235, 255), 255, 3)

        self.f_title.draw("CONTROL POR TELÉFONO", 360, 36, (115, 240, 255), align="center", shadow=True)
        self.f_ui.draw("SIN INSTALAR NINGUNA APK · USA CHROME O SAFARI", 360, 84, (255, 228, 105), align="center", scale=0.84)

        # Big prominent manual connection banner (no QR needed!)
        rt.fill_rect(42, 118, 636, 134, (22, 16, 48), 245)
        rt.draw_rect(42, 118, 636, 134, (250, 205, 78), 240, 2)
        if ni.get("mode") == "hotspot":
            self.f_ui.draw(f"1. WI-FI DEL TELÉFONO:  {ni.get('ssid', 'R36-SLOTS')}   |   CLAVE:  {ni.get('password', '77777777')}", 360, 134, (130, 255, 195), align="center", scale=0.84)
        else:
            self.f_ui.draw(f"1. CONECTA TU TELÉFONO AL MISMO WI-FI ({ni.get('status', '')})", 360, 134, (130, 255, 195), align="center", scale=0.84)
        self.f_small.draw("2. ABRE TU NAVEGADOR (CHROME / SAFARI) Y ESCRIBE ESTA DIRECCIÓN:", 360, 168, (220, 215, 245), align="center", scale=0.9)
        self.f_title.draw(ni.get("url", "http://10.42.0.1:8080"), 360, 196, (255, 236, 110), align="center", scale=0.92, shadow=True)

        # Optional QR shortcuts below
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

        # Credits / Master Panel tip box
        rt.fill_rect(42, 546, 636, 84, (20, 15, 40), 235)
        rt.draw_rect(42, 546, 636, 84, (130, 108, 190), 180, 1)
        self.f_small.draw("• EN EL TELÉFONO PUEDES VACIAR ($0) O AUMENTAR CRÉDITOS CON 1 TOQUE", 360, 560, (255, 232, 130), align="center", scale=0.78)
        self.f_small.draw("• EN 'MAESTRO': FORZAR JACKPOT 2027, FUEGOS ARTIFICIALES Y CONTROL RTP", 360, 585, (225, 222, 245), align="center", scale=0.78)
        self.f_small.draw("• SI EL TELÉFONO DICE 'SIN INTERNET', ELIGE 'MANTENER CONEXIÓN'", 360, 608, (150, 245, 195), align="center", scale=0.78)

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

        # 1. Idle 3D 2027 cabinet + subtle background firework
        self.elapsed = 1.4
        self.spawn_firework(115, 52, foreground=False)
        self.spawn_firework(605, 52, foreground=False)
        self.update(0.12)
        snap("01_idle_3d_2027.png")

        # 2. Mid-spin 3D drum rotation showing curved cylinder foreshortening!
        self.reels[0].scroll_frac = 0.0
        self.reels[1].scroll_frac = 0.38
        self.reels[2].scroll_frac = 0.72
        self.reels[3].scroll_frac = 0.25
        self.reels[4].scroll_frac = -0.15
        self.spin_btn_press_t = 0.2
        snap("02_spinning_3d_drums.png")
        for r in self.reels:
            r.scroll_frac = 0.0
        self.spin_btn_press_t = 0.0

        # 3. Forced Grand Jackpot 2027 celebration + 3D coins + fireworks
        self.engine.queue_outcome("jackpot", replace_next=True)
        pkg = self.engine.prepare_spin("phone")
        for c in range(5):
            self.reels[c].visible = pkg["grid"][c]
            self.reels[c].state = "idle"
        self.active_spin = pkg
        self._on_spin_finished()
        self.update(0.32)
        snap("03_jackpot_2027_fireworks.png")

        # 4. No-APK Connection & Optional QR Modal
        self.celebration = None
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
        snap("04_connection_no_apk.png")

        self.shutdown()

    def shutdown(self):
        self.engine.save_state()
        self.web_server.stop()
        self.rt.close()


def main():
    parser = argparse.ArgumentParser(description="Royal Ultra 2027 3D Slots for R36 Ultra")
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
