"""
Royal Ultra Slots — Modern 5-Reel x 3-Row, 20-Payline Casino Slot Engine
Includes full Master Control (Panel Maestro): queued outcomes, live RTP tuning,
credits/jackpot management, button locking, custom banners, stats & persistence.
"""
import json
import os
import random
import threading
import time
from collections import deque

SYMBOLS = [
    "777",       # 0 - Grand Jackpot
    "WILD",      # 1 - Substitutes all except SCATTER
    "SCATTER",   # 2 - Free Spins Bonus anywhere
    "DIAMOND",   # 3 - High
    "CROWN",     # 4 - High
    "BELL",      # 5 - Mid
    "BAR",       # 6 - Mid
    "HORSESHOE", # 7 - Mid-Low
    "CLOVER",    # 8 - Low
    "CHERRY",    # 9 - Low (pays from 2x)
]

SYMBOL_LABELS = {
    "777": "Jackpot 2027",
    "WILD": "Fuegos Wild",
    "SCATTER": "Reloj 12:00",
    "DIAMOND": "Champaña",
    "CROWN": "Corona 2027",
    "BELL": "Campanadas",
    "BAR": "VIP 26→27",
    "HORSESHOE": "12 Uvas",
    "CLOVER": "Trébol 2027",
    "CHERRY": "Gorro Fiesta",
}

SYMBOL_EMOJI = {
    "777": "🎆",
    "WILD": "✨",
    "SCATTER": "🕛",
    "DIAMOND": "🥂",
    "CROWN": "👑",
    "BELL": "🔔",
    "BAR": "🎫",
    "HORSESHOE": "🍇",
    "CLOVER": "🍀",
    "CHERRY": "🥳",
}

# Payout multipliers per line bet: {symbol: {count: multiplier}}
PAYTABLE = {
    "777":       {3: 50, 4: 250, 5: 1500},
    "WILD":      {3: 40, 4: 180, 5: 800},
    "DIAMOND":   {3: 25, 4: 100, 5: 400},
    "CROWN":     {3: 20, 4: 80,  5: 300},
    "BELL":      {3: 15, 4: 55,  5: 200},
    "BAR":       {3: 12, 4: 45,  5: 160},
    "HORSESHOE": {3: 10, 4: 35,  5: 120},
    "CLOVER":    {3: 6,  4: 22,  5: 80},
    "CHERRY":    {2: 2,  3: 5,   4: 18,  5: 60},
}

# 20 Modern Casino Paylines (row index 0=top, 1=mid, 2=bot for reels 0..4)
PAYLINES = [
    (1, 1, 1, 1, 1),  # 1
    (0, 0, 0, 0, 0),  # 2
    (2, 2, 2, 2, 2),  # 3
    (0, 1, 2, 1, 0),  # 4
    (2, 1, 0, 1, 2),  # 5
    (0, 0, 1, 2, 2),  # 6
    (2, 2, 1, 0, 0),  # 7
    (1, 0, 0, 0, 1),  # 8
    (1, 2, 2, 2, 1),  # 9
    (0, 1, 1, 1, 0),  # 10
    (2, 1, 1, 1, 2),  # 11
    (1, 0, 1, 2, 1),  # 12
    (1, 2, 1, 0, 1),  # 13
    (0, 1, 0, 1, 0),  # 14
    (2, 1, 2, 1, 2),  # 15
    (1, 1, 0, 1, 1),  # 16
    (1, 1, 2, 1, 1),  # 17
    (0, 2, 0, 2, 0),  # 18
    (2, 0, 2, 0, 2),  # 19
    (0, 2, 2, 2, 0),  # 20
]

PAYLINE_COLORS = [
    (255, 65, 85),   (65, 225, 255),  (255, 215, 50),  (95, 255, 115),  (255, 105, 235),
    (255, 155, 45),  (125, 165, 255), (255, 245, 120), (80, 255, 215),  (255, 95, 145),
    (185, 125, 255), (125, 255, 65),  (255, 185, 85),  (65, 195, 255),  (255, 75, 185),
    (215, 255, 85),  (95, 235, 185),  (255, 125, 85),  (155, 145, 255), (255, 210, 130),
]

BET_STEPS = [1, 2, 5, 10, 20, 50, 100]
LINE_STEPS = [1, 5, 10, 15, 20]

BASE_WEIGHTS = {
    "777": 3,
    "WILD": 4,
    "SCATTER": 4,
    "DIAMOND": 7,
    "CROWN": 8,
    "BELL": 11,
    "BAR": 13,
    "HORSESHOE": 15,
    "CLOVER": 18,
    "CHERRY": 20,
}

OUTCOME_LABELS = {
    "loss": "Perder (0 premio)",
    "small_win": "Premio Chico",
    "big_win": "Big Win",
    "mega_win": "Mega Win",
    "jackpot": "GRAND JACKPOT (777)",
    "free_spins": "Giros Gratis (3× Bonus)",
    "near_miss": "Casi-Jackpot (Susto)",
}


def evaluate_grid(grid, active_lines: int, bet_per_line: int, jackpot_pool: int, multiplier: int = 1):
    """
    Evaluate a 5x3 grid (grid[col][row], col 0..4, row 0..2).
    Returns dict: {total_win, line_wins, scatter_count, scatter_positions,
                   free_spins_awarded, is_jackpot, tier}
    """
    line_wins = []
    total_win = 0
    is_jackpot = False

    for line_idx in range(active_lines):
        pattern = PAYLINES[line_idx]
        syms = [grid[c][pattern[c]] for c in range(5)]

        # Determine target symbol (first non-WILD symbol along left-to-right run)
        target = None
        for s in syms:
            if s == "SCATTER":
                break
            if s != "WILD":
                target = s
                break

        if target is None:
            # All wilds (or wilds followed by scatter)
            wild_run = 0
            for s in syms:
                if s == "WILD":
                    wild_run += 1
                else:
                    break
            if wild_run >= 3:
                mult = PAYTABLE["WILD"][wild_run]
                payout = mult * bet_per_line * multiplier
                line_wins.append({
                    "line": line_idx + 1,
                    "symbol": "WILD",
                    "count": wild_run,
                    "payout": payout,
                    "cells": [(c, pattern[c]) for c in range(wild_run)],
                })
                total_win += payout
            continue

        # Count matching run (target or WILD)
        count = 0
        for s in syms:
            if s == target or s == "WILD":
                count += 1
            else:
                break

        # Also check pure-WILD prefix in case pure wild pays MORE than target
        wild_run = 0
        for s in syms:
            if s == "WILD":
                wild_run += 1
            else:
                break

        best_sym = None
        best_count = 0
        best_payout = 0

        if target in PAYTABLE and count in PAYTABLE[target]:
            p = PAYTABLE[target][count] * bet_per_line * multiplier
            if target == "777" and count == 5:
                p = max(p, jackpot_pool)
                is_jackpot = True
            best_sym, best_count, best_payout = target, count, p

        if wild_run in PAYTABLE["WILD"]:
            wp = PAYTABLE["WILD"][wild_run] * bet_per_line * multiplier
            if wp > best_payout:
                best_sym, best_count, best_payout = "WILD", wild_run, wp
                is_jackpot = False

        if best_payout > 0:
            line_wins.append({
                "line": line_idx + 1,
                "symbol": best_sym,
                "count": best_count,
                "payout": best_payout,
                "cells": [(c, pattern[c]) for c in range(best_count)],
            })
            total_win += best_payout

    # Scatter evaluation anywhere on grid
    scatter_pos = []
    for c in range(5):
        for r in range(3):
            if grid[c][r] == "SCATTER":
                scatter_pos.append((c, r))
    sc = len(scatter_pos)
    total_bet = active_lines * bet_per_line
    free_spins_awarded = 0
    scatter_payout = 0
    if sc >= 3:
        if sc == 3:
            scatter_payout = total_bet * 2 * multiplier
            free_spins_awarded = 10
        elif sc == 4:
            scatter_payout = total_bet * 10 * multiplier
            free_spins_awarded = 15
        else:
            scatter_payout = total_bet * 40 * multiplier
            free_spins_awarded = 20
        total_win += scatter_payout

    # Classify win tier
    ratio = total_win / max(1, total_bet)
    if is_jackpot:
        tier = "jackpot"
    elif ratio >= 22:
        tier = "mega"
    elif ratio >= 7:
        tier = "big"
    elif total_win > 0:
        tier = "small"
    else:
        tier = "none"

    return {
        "total_win": total_win,
        "line_wins": line_wins,
        "scatter_count": sc,
        "scatter_positions": scatter_pos,
        "scatter_payout": scatter_payout,
        "free_spins_awarded": free_spins_awarded,
        "is_jackpot": is_jackpot,
        "tier": tier,
    }


class SlotEngine:
    def __init__(self, state_path: str):
        self.state_path = state_path
        self.lock = threading.RLock()
        self.version = 1
        self.event_cond = threading.Condition()

        # Player & machine state
        self.credits = 1000
        self.bet_idx = 2          # 5 per line -> 100 total bet on 20 lines
        self.lines_idx = 4        # 20 lines
        self.jackpot_pool = 25000
        self.jackpot_base = 25000
        self.free_spins = 0
        self.free_spin_mult = 2
        self.auto_spin = False
        self.last_win = 0
        self.last_result = None
        self.is_spinning = False

        # Current 5x3 visible grid (5 cols x 3 rows)
        self.grid = [
            ["CHERRY", "777", "DIAMOND"],
            ["CROWN", "WILD", "BELL"],
            ["CLOVER", "777", "BAR"],
            ["HORSESHOE", "SCATTER", "CROWN"],
            ["DIAMOND", "777", "CHERRY"],
        ]

        # Master Control (Panel Maestro)
        self.rtp_target = 96              # 10..180%
        self.forced_queue = []            # list of outcome keys
        self.buttons_locked = False       # lock physical handheld controls
        self.one_button_mode = True       # Solo con 1 botón (A) en consola por defecto
        self.custom_banner = ""           # custom message shown on R36 Ultra
        self.custom_banner_until = 0.0
        self.master_pin = ""              # optional 4-digit PIN (empty = no PIN)
        self.muted = False
        self.volume = 0.85
        self.show_qr_overlay = False
        self.network_info = {
            "mode": "hotspot",
            "ssid": "R36-SLOTS",
            "password": "77777777",
            "ip": "10.42.0.1",
            "port": 8080,
            "url": "http://10.42.0.1:8080",
            "status": "Iniciando...",
        }

        # Telemetry & spin history
        self.total_spins = 0
        self.total_wagered = 0
        self.total_paid = 0
        self.history = deque(maxlen=40)

        # Pending commands for the main loop to execute (spin, celebrate, switch_net, etc.)
        self.command_queue = deque()

        self._load_state()

    @property
    def bet_per_line(self) -> int:
        return BET_STEPS[self.bet_idx]

    @property
    def active_lines(self) -> int:
        return LINE_STEPS[self.lines_idx]

    @property
    def total_bet(self) -> int:
        return self.bet_per_line * self.active_lines

    def _notify(self):
        with self.event_cond:
            self.version += 1
            self.event_cond.notify_all()

    def _load_state(self):
        if not os.path.exists(self.state_path):
            return
        try:
            with open(self.state_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.credits = max(0, int(data.get("credits", self.credits)))
            self.bet_idx = max(0, min(len(BET_STEPS) - 1, int(data.get("bet_idx", self.bet_idx))))
            self.lines_idx = max(0, min(len(LINE_STEPS) - 1, int(data.get("lines_idx", self.lines_idx))))
            self.jackpot_pool = max(1000, int(data.get("jackpot_pool", self.jackpot_pool)))
            self.rtp_target = max(10, min(180, int(data.get("rtp_target", self.rtp_target))))
            self.free_spins = max(0, int(data.get("free_spins", 0)))
            self.master_pin = str(data.get("master_pin", ""))
            self.total_spins = int(data.get("total_spins", 0))
            self.total_wagered = int(data.get("total_wagered", 0))
            self.total_paid = int(data.get("total_paid", 0))
            self.muted = bool(data.get("muted", False))
            self.volume = float(data.get("volume", 0.85))
            self.one_button_mode = bool(data.get("one_button_mode", True))
        except Exception:
            pass

    def save_state(self):
        with self.lock:
            payload = {
                "credits": self.credits,
                "bet_idx": self.bet_idx,
                "lines_idx": self.lines_idx,
                "jackpot_pool": self.jackpot_pool,
                "rtp_target": self.rtp_target,
                "free_spins": self.free_spins,
                "master_pin": self.master_pin,
                "total_spins": self.total_spins,
                "total_wagered": self.total_wagered,
                "total_paid": self.total_paid,
                "muted": self.muted,
                "volume": self.volume,
                "one_button_mode": self.one_button_mode,
            }
        try:
            tmp = self.state_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            os.replace(tmp, self.state_path)
        except Exception:
            pass

    def _random_grid(self, rtp_bias: float = 1.0):
        """Generate a random 5x3 grid with weights adjusted by rtp_bias."""
        syms = list(BASE_WEIGHTS.keys())
        weights = []
        for s in syms:
            w = BASE_WEIGHTS[s]
            if s in ("777", "WILD", "SCATTER", "DIAMOND", "CROWN"):
                w = max(1.0, w * (0.55 + 0.55 * rtp_bias))
            weights.append(w)
        grid = []
        for c in range(5):
            col = []
            # Max 1 scatter per reel like real modern slots
            has_scatter = False
            for r in range(3):
                pick = random.choices(syms, weights=weights, k=1)[0]
                if pick == "SCATTER":
                    if has_scatter:
                        pick = random.choice(["CHERRY", "CLOVER", "HORSESHOE", "BAR"])
                    else:
                        has_scatter = True
                col.append(pick)
            grid.append(col)
        return grid

    def _craft_forced_grid(self, mode: str, active_lines: int, bet_per_line: int, mult: int):
        """Construct an authentic-looking 5x3 grid matching the requested Master Control outcome."""
        total_bet = active_lines * bet_per_line

        if mode == "loss":
            for _ in range(120):
                g = self._random_grid(0.6)
                ev = evaluate_grid(g, active_lines, bet_per_line, self.jackpot_pool, mult)
                if ev["total_win"] == 0 and ev["scatter_count"] < 3:
                    return g
            # Deterministic fallback losing grid (distinct non-cherry symbols on col 0 vs col 1)
            return [
                ["CLOVER", "BELL", "DIAMOND"],
                ["BAR", "HORSESHOE", "CROWN"],
                ["CROWN", "CLOVER", "BELL"],
                ["DIAMOND", "BAR", "HORSESHOE"],
                ["BELL", "CROWN", "CLOVER"],
            ]

        if mode == "near_miss":
            # Thrilling near-miss: 2x 777 on reels 1-2 + 2x SCATTER on reels 1 & 3 (triggers tension!)
            # + 777 visible off-center on reels 4-5, verified zero win across all 20 paylines!
            g = [
                ["SCATTER", "777", "BAR"],
                ["BELL", "777", "CLOVER"],
                ["CROWN", "HORSESHOE", "SCATTER"],
                ["DIAMOND", "BELL", "777"],
                ["777", "BAR", "DIAMOND"],
            ]
            return g

        if mode == "jackpot":
            # 5x 777 right across center payline 1!
            g = self._random_grid(0.8)
            for c in range(5):
                g[c][1] = "777"
                # Avoid accidental 3rd scatter distracting from jackpot
                if g[c][0] == "SCATTER":
                    g[c][0] = "DIAMOND"
                if g[c][2] == "SCATTER":
                    g[c][2] = "CROWN"
            return g

        if mode == "free_spins":
            # 3x SCATTER on reels 0, 2, 4 (triggers anticipation on reel 5!)
            g = self._random_grid(0.85)
            for c in range(5):
                for r in range(3):
                    if g[c][r] == "SCATTER":
                        g[c][r] = random.choice(["CLOVER", "BAR", "BELL"])
            g[0][random.randint(0, 2)] = "SCATTER"
            g[2][random.randint(0, 2)] = "SCATTER"
            g[4][random.randint(0, 2)] = "SCATTER"
            return g

        if mode == "small_win":
            # Try to land a nice small win (1.2x - 4x total bet)
            g = self._craft_forced_grid("loss", active_lines, bet_per_line, mult)
            line_idx = random.randint(0, min(active_lines - 1, 4))
            pat = PAYLINES[line_idx]
            sym = random.choice(["BAR", "BELL", "HORSESHOE", "CROWN"])
            count = 3 if active_lines <= 10 else 4
            for c in range(count):
                g[c][pat[c]] = sym
            return g

        if mode == "big_win":
            # Target ~8x - 18x total bet
            g = self._craft_forced_grid("loss", active_lines, bet_per_line, mult)
            sym = random.choice(["DIAMOND", "CROWN", "777"])
            pat1 = PAYLINES[0]
            for c in range(4):
                g[c][pat1[c]] = sym if c != 2 else "WILD"
            if active_lines >= 5:
                pat2 = PAYLINES[3]
                for c in range(4):
                    g[c][pat2[c]] = "WILD" if c == 1 else sym
            return g

        if mode == "mega_win":
            # Target ~25x - 65x total bet (5 of a kind DIAMOND/CROWN/WILD on multiple lines)
            g = self._craft_forced_grid("loss", active_lines, bet_per_line, mult)
            sym = random.choice(["DIAMOND", "CROWN"])
            for c in range(5):
                g[c][1] = "WILD" if c in (1, 3) else sym
            if active_lines >= 5:
                for c in range(5):
                    g[c][0] = "WILD" if c in (1, 2) else "BELL"
            return g

        return self._random_grid(1.0)

    def _generate_natural_grid(self, active_lines: int, bet_per_line: int, mult: int):
        """Generate a natural random grid modulated by rtp_target (10..180%)."""
        rtp = self.rtp_target
        bias = rtp / 96.0
        # Target win probability scales smoothly with RTP
        # At 96% RTP ~34% hit frequency; at 20% ~10%; at 170% ~65%
        hit_prob = max(0.06, min(0.78, 0.34 * (rtp / 96.0)))
        want_win = random.random() < hit_prob

        best_g = None
        for _ in range(18):
            g = self._random_grid(bias)
            ev = evaluate_grid(g, active_lines, bet_per_line, self.jackpot_pool, mult)
            if want_win:
                if ev["total_win"] > 0:
                    # At very low RTP, cap runaway natural big wins slightly
                    if rtp < 55 and ev["tier"] in ("mega", "jackpot") and random.random() < 0.7:
                        continue
                    return g
                best_g = g
            else:
                if ev["total_win"] == 0:
                    return g
                best_g = g

        # If high RTP wanted a win and random draws didn't hit, nudge a natural win
        if want_win and rtp >= 115:
            roll = random.random()
            if rtp >= 150 and roll < 0.12:
                return self._craft_forced_grid("big_win", active_lines, bet_per_line, mult)
            if roll < 0.08:
                return self._craft_forced_grid("free_spins", active_lines, bet_per_line, mult)
            return self._craft_forced_grid("small_win", active_lines, bet_per_line, mult)
        if not want_win and rtp <= 60:
            return self._craft_forced_grid("loss", active_lines, bet_per_line, mult)
        return best_g or self._random_grid(bias)

    def prepare_spin(self, source: str = "console"):
        """
        Deduct bet (or consume free spin), generate the target 5x3 grid and evaluation,
        and return spin payload for the visual animator. Returns None if insufficient credits.
        """
        with self.lock:
            if self.is_spinning:
                return None

            is_free = self.free_spins > 0
            cost = 0 if is_free else self.total_bet
            if not is_free and self.credits < cost:
                return {"error": "Sin créditos suficientes"}

            if is_free:
                self.free_spins -= 1
                mult = self.free_spin_mult
            else:
                self.credits -= cost
                self.total_wagered += cost
                # Progressive jackpot grows by 2% of every paid spin
                self.jackpot_pool += max(1, int(cost * 0.02))
                mult = 1

            forced_mode = None
            if self.forced_queue:
                forced_mode = self.forced_queue.pop(0)
                new_grid = self._craft_forced_grid(forced_mode, self.active_lines, self.bet_per_line, mult)
            else:
                new_grid = self._generate_natural_grid(self.active_lines, self.bet_per_line, mult)

            ev = evaluate_grid(new_grid, self.active_lines, self.bet_per_line, self.jackpot_pool, mult)
            self.is_spinning = True
            self.last_win = 0
            self.total_spins += 1

            # Determine if reel 4 or 5 should have dramatic anticipation (2+ scatters or 3+ 777s early)
            early_scatters = sum(1 for c in range(3) for r in range(3) if new_grid[c][r] == "SCATTER")
            early_777 = all(new_grid[c][1] in ("777", "WILD") for c in range(3))
            near_777 = (new_grid[0][1] == "777" and new_grid[1][1] == "777")
            anticipation_from = None
            if early_scatters >= 2 or early_777:
                anticipation_from = 3
            elif near_777 and forced_mode in ("near_miss", "jackpot"):
                anticipation_from = 2

            spin_pkg = {
                "grid": new_grid,
                "eval": ev,
                "cost": cost,
                "is_free": is_free,
                "multiplier": mult,
                "forced_mode": forced_mode,
                "source": source,
                "anticipation_from": anticipation_from,
                "active_lines": self.active_lines,
                "bet_per_line": self.bet_per_line,
            }
            self._notify()
            return spin_pkg

    def finalize_spin(self, spin_pkg: dict):
        """Credit winnings after reels finish stopping and record spin history."""
        with self.lock:
            ev = spin_pkg["eval"]
            self.grid = spin_pkg["grid"]
            self.last_result = ev
            self.last_win = ev["total_win"]
            self.credits += ev["total_win"]
            self.total_paid += ev["total_win"]

            if ev["is_jackpot"]:
                self.jackpot_pool = self.jackpot_base

            if ev["free_spins_awarded"] > 0:
                self.free_spins += ev["free_spins_awarded"]
                if ev["scatter_count"] >= 5:
                    self.free_spin_mult = 3
                else:
                    self.free_spin_mult = max(self.free_spin_mult, 2)

            self.is_spinning = False

            entry = {
                "id": self.total_spins,
                "ts": time.strftime("%H:%M:%S"),
                "bet": spin_pkg["cost"],
                "win": ev["total_win"],
                "tier": ev["tier"],
                "free": spin_pkg["is_free"],
                "forced": spin_pkg["forced_mode"],
                "source": spin_pkg["source"],
                "lines_hit": len(ev["line_wins"]),
                "scatters": ev["scatter_count"],
            }
            self.history.appendleft(entry)
            self._notify()
        self.save_state()

    # --- Controls & Master Actions ---
    def enqueue_command(self, cmd: str, payload=None):
        with self.lock:
            self.command_queue.append((cmd, payload or {}))
            self._notify()

    def pop_commands(self):
        with self.lock:
            cmds = list(self.command_queue)
            self.command_queue.clear()
            return cmds

    def adjust_bet(self, delta: int):
        with self.lock:
            if self.is_spinning:
                return
            self.bet_idx = max(0, min(len(BET_STEPS) - 1, self.bet_idx + delta))
            self._notify()

    def set_bet_index(self, idx: int):
        with self.lock:
            if self.is_spinning:
                return
            self.bet_idx = max(0, min(len(BET_STEPS) - 1, int(idx)))
            self._notify()

    def adjust_lines(self, delta: int):
        with self.lock:
            if self.is_spinning:
                return
            self.lines_idx = max(0, min(len(LINE_STEPS) - 1, self.lines_idx + delta))
            self._notify()

    def set_lines_value(self, lines_val: int):
        with self.lock:
            if self.is_spinning:
                return
            if lines_val in LINE_STEPS:
                self.lines_idx = LINE_STEPS.index(lines_val)
                self._notify()

    def set_max_bet(self):
        with self.lock:
            if self.is_spinning:
                return
            self.lines_idx = len(LINE_STEPS) - 1
            # Pick highest bet step affordable (or highest step if broke)
            self.bet_idx = len(BET_STEPS) - 1
            for i in range(len(BET_STEPS) - 1, -1, -1):
                if BET_STEPS[i] * LINE_STEPS[self.lines_idx] <= self.credits:
                    self.bet_idx = i
                    break
            self._notify()

    def add_credits(self, amount: int):
        with self.lock:
            self.credits = max(0, self.credits + int(amount))
            self._notify()
        self.save_state()

    def set_credits(self, amount: int):
        with self.lock:
            self.credits = max(0, int(amount))
            self._notify()
        self.save_state()

    def set_jackpot(self, amount: int):
        with self.lock:
            self.jackpot_pool = max(1000, int(amount))
            self._notify()
        self.save_state()

    def queue_outcome(self, mode: str, replace_next: bool = False):
        if mode not in OUTCOME_LABELS:
            return False
        with self.lock:
            if replace_next:
                self.forced_queue = [mode]
            else:
                if len(self.forced_queue) < 12:
                    self.forced_queue.append(mode)
            self._notify()
        return True

    def clear_queue(self):
        with self.lock:
            self.forced_queue.clear()
            self._notify()

    def remove_queue_item(self, idx: int):
        with self.lock:
            if 0 <= idx < len(self.forced_queue):
                self.forced_queue.pop(idx)
                self._notify()

    def set_rtp(self, val: int):
        with self.lock:
            self.rtp_target = max(10, min(180, int(val)))
            self._notify()
        self.save_state()

    def set_buttons_locked(self, locked: bool):
        with self.lock:
            self.buttons_locked = bool(locked)
            self._notify()

    def set_one_button_mode(self, enabled: bool):
        with self.lock:
            self.one_button_mode = bool(enabled)
            self._notify()
        self.save_state()

    def set_custom_banner(self, text: str, duration: float = 8.0):
        with self.lock:
            self.custom_banner = str(text).strip()[:48]
            self.custom_banner_until = time.time() + max(2.0, min(60.0, float(duration))) if self.custom_banner else 0.0
            self._notify()

    def set_audio(self, muted=None, volume=None):
        with self.lock:
            if muted is not None:
                self.muted = bool(muted)
            if volume is not None:
                self.volume = max(0.0, min(1.0, float(volume)))
            self._notify()
        self.save_state()

    def reset_machine(self):
        with self.lock:
            self.credits = 1000
            self.bet_idx = 2
            self.lines_idx = 4
            self.jackpot_pool = self.jackpot_base
            self.free_spins = 0
            self.auto_spin = False
            self.last_win = 0
            self.last_result = None
            self.forced_queue.clear()
            self.total_spins = 0
            self.total_wagered = 0
            self.total_paid = 0
            self.history.clear()
            self.custom_banner = ""
            self.custom_banner_until = 0.0
            self._notify()
        self.save_state()

    def snapshot(self) -> dict:
        with self.lock:
            real_rtp = round((self.total_paid / self.total_wagered) * 100, 1) if self.total_wagered > 0 else 0.0
            return {
                "version": self.version,
                "credits": self.credits,
                "bet_per_line": self.bet_per_line,
                "bet_idx": self.bet_idx,
                "bet_steps": BET_STEPS,
                "active_lines": self.active_lines,
                "line_steps": LINE_STEPS,
                "total_bet": self.total_bet,
                "jackpot_pool": self.jackpot_pool,
                "free_spins": self.free_spins,
                "free_spin_mult": self.free_spin_mult,
                "auto_spin": self.auto_spin,
                "is_spinning": self.is_spinning,
                "last_win": self.last_win,
                "last_tier": self.last_result["tier"] if self.last_result else "none",
                "grid": [col[:] for col in self.grid],
                "rtp_target": self.rtp_target,
                "forced_queue": list(self.forced_queue),
                "buttons_locked": self.buttons_locked,
                "one_button_mode": self.one_button_mode,
                "custom_banner": self.custom_banner if time.time() < self.custom_banner_until else "",
                "muted": self.muted,
                "volume": round(self.volume, 2),
                "show_qr_overlay": self.show_qr_overlay,
                "pin_enabled": bool(self.master_pin),
                "network": dict(self.network_info),
                "stats": {
                    "total_spins": self.total_spins,
                    "total_wagered": self.total_wagered,
                    "total_paid": self.total_paid,
                    "real_rtp": real_rtp,
                },
                "history": list(self.history)[:20],
            }
