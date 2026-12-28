"""
Royal Ultra 2027 — Modern 5-Reel x 3-Row, 20-Payline Slot Engine (MXN Peso Edition)
- Exact 30% default win probability (adjustable 0-100% from Phone Master Panel)
- Strict $1,000 MXN hard cap (credits & prizes NEVER exceed $1,000)
- Always-Auto betting loop toggled cleanly with 1 button [A]
- Full Master Control: forced outcome queue, Vaciar ($0) / Aumentar credits,
  button lock, custom banners, stats & console name for multi-console switching.
"""
import json
import os
import random
import threading
import time
from collections import deque

MAX_CREDITS = 1000  # Tope estricto: NUNCA más de $1,000 pesos

SYMBOLS = [
    "777",       # 0 - Jackpot 2027
    "WILD",      # 1 - Fuegos Wild (substitutes all except SCATTER)
    "SCATTER",   # 2 - Reloj 12:00 Bonus (Free Spins anywhere)
    "DIAMOND",   # 3 - Champaña
    "CROWN",     # 4 - Corona 2027
    "BELL",      # 5 - Campanadas
    "BAR",       # 6 - VIP 26->27
    "HORSESHOE", # 7 - 12 Uvas
    "CLOVER",    # 8 - Trébol 2027
    "CHERRY",    # 9 - Gorro Fiesta (pays from 2x)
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

# Payout multipliers per line bet (balanced for $1,000 MXN hard cap)
PAYTABLE = {
    "777":       {3: 30, 4: 120, 5: 1000},
    "WILD":      {3: 25, 4: 90,  5: 400},
    "DIAMOND":   {3: 18, 4: 60,  5: 250},
    "CROWN":     {3: 15, 4: 50,  5: 200},
    "BELL":      {3: 12, 4: 40,  5: 150},
    "BAR":       {3: 10, 4: 32,  5: 120},
    "HORSESHOE": {3: 8,  4: 25,  5: 90},
    "CLOVER":    {3: 5,  4: 16,  5: 60},
    "CHERRY":    {2: 2,  3: 4,   4: 12, 5: 45},
}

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

BET_STEPS = [1, 2, 5, 10, 20, 50]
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
    "loss": "Perder ($0)",
    "small_win": "Premio Chico",
    "big_win": "Big Win",
    "mega_win": "Mega Win",
    "jackpot": "JACKPOT $1,000 (2027)",
    "free_spins": "12 Campanadas (Gratis)",
    "near_miss": "Casi-Jackpot (Susto)",
}


def evaluate_grid(grid, active_lines: int, bet_per_line: int, jackpot_pool: int, multiplier: int = 1):
    """Evaluate a 5x3 grid with hard $1,000 cap on prizes."""
    line_wins = []
    total_win = 0
    is_jackpot = False
    jp_cap = min(MAX_CREDITS, max(100, jackpot_pool))

    for line_idx in range(active_lines):
        pattern = PAYLINES[line_idx]
        syms = [grid[c][pattern[c]] for c in range(5)]

        target = None
        for s in syms:
            if s == "SCATTER":
                break
            if s != "WILD":
                target = s
                break

        if target is None:
            wild_run = 0
            for s in syms:
                if s == "WILD":
                    wild_run += 1
                else:
                    break
            if wild_run >= 3:
                payout = min(MAX_CREDITS, PAYTABLE["WILD"][wild_run] * bet_per_line * multiplier)
                line_wins.append({
                    "line": line_idx + 1,
                    "symbol": "WILD",
                    "count": wild_run,
                    "payout": payout,
                    "cells": [(c, pattern[c]) for c in range(wild_run)],
                })
                total_win += payout
            continue

        count = 0
        for s in syms:
            if s == target or s == "WILD":
                count += 1
            else:
                break

        wild_run = 0
        for s in syms:
            if s == "WILD":
                wild_run += 1
            else:
                break

        best_sym, best_count, best_payout = None, 0, 0
        if target in PAYTABLE and count in PAYTABLE[target]:
            p = PAYTABLE[target][count] * bet_per_line * multiplier
            if target == "777" and count == 5:
                p = jp_cap
                is_jackpot = True
            p = min(MAX_CREDITS, p)
            best_sym, best_count, best_payout = target, count, p

        if wild_run in PAYTABLE["WILD"]:
            wp = min(MAX_CREDITS, PAYTABLE["WILD"][wild_run] * bet_per_line * multiplier)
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

    # Scatter evaluation
    scatter_pos = [(c, r) for c in range(5) for r in range(3) if grid[c][r] == "SCATTER"]
    sc = len(scatter_pos)
    total_bet = active_lines * bet_per_line
    free_spins_awarded = 0
    scatter_payout = 0
    if sc >= 3:
        if sc == 3:
            scatter_payout = min(MAX_CREDITS, total_bet * 2 * multiplier)
            free_spins_awarded = 5
        elif sc == 4:
            scatter_payout = min(MAX_CREDITS, total_bet * 5 * multiplier)
            free_spins_awarded = 8
        else:
            scatter_payout = min(MAX_CREDITS, total_bet * 15 * multiplier)
            free_spins_awarded = 10
        total_win += scatter_payout

    # Strict $1,000 hard cap on single-spin win
    total_win = min(MAX_CREDITS, total_win)

    ratio = total_win / max(1, total_bet)
    if is_jackpot or total_win >= MAX_CREDITS:
        tier = "jackpot"
    elif ratio >= 18:
        tier = "mega"
    elif ratio >= 6:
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

        # Player & machine state (capped strictly at $1,000 MXN!)
        self.credits = 200
        self.bet_idx = 0          # $1 per line
        self.lines_idx = 2        # 10 lines -> $10 total bet per spin
        self.jackpot_pool = MAX_CREDITS
        self.jackpot_base = MAX_CREDITS
        self.free_spins = 0
        self.free_spin_mult = 2
        self.auto_spin = False    # Always-auto loop controlled by [A] (start/stop)
        self.last_win = 0
        self.last_result = None
        self.is_spinning = False

        self.grid = [
            ["CHERRY", "777", "DIAMOND"],
            ["CROWN", "WILD", "BELL"],
            ["CLOVER", "777", "BAR"],
            ["HORSESHOE", "SCATTER", "CROWN"],
            ["DIAMOND", "777", "CHERRY"],
        ]

        # Master Control (Panel Maestro)
        self.win_prob = 30                # EXACT 30% default win probability (0..100%)
        self.forced_queue = []
        self.buttons_locked = False
        self.one_button_mode = True       # Always 1-button auto mode by default
        self.console_name = ""            # Custom label (e.g. "R36 #1") for multi-console switcher
        self.custom_banner = ""
        self.custom_banner_until = 0.0
        self.master_pin = ""
        self.muted = False
        self.volume = 0.85
        self.show_qr_overlay = False
        self.network_info = {
            "mode": "wifi",
            "ssid": "",
            "password": "",
            "ip": "10.42.0.1",
            "port": 8080,
            "url": "http://10.42.0.1:8080",
            "status": "Iniciando...",
        }

        self.total_spins = 0
        self.total_wagered = 0
        self.total_paid = 0
        self.history = deque(maxlen=40)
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
            self.credits = max(0, min(MAX_CREDITS, int(data.get("credits", self.credits))))
            self.bet_idx = max(0, min(len(BET_STEPS) - 1, int(data.get("bet_idx", self.bet_idx))))
            self.lines_idx = max(0, min(len(LINE_STEPS) - 1, int(data.get("lines_idx", self.lines_idx))))
            self.jackpot_pool = MAX_CREDITS
            self.win_prob = max(0, min(100, int(data.get("win_prob", 30))))
            self.free_spins = max(0, int(data.get("free_spins", 0)))
            self.master_pin = str(data.get("master_pin", ""))
            self.console_name = str(data.get("console_name", ""))[:20]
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
                "jackpot_pool": MAX_CREDITS,
                "win_prob": self.win_prob,
                "free_spins": self.free_spins,
                "master_pin": self.master_pin,
                "console_name": self.console_name,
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

    def _random_grid(self, high_bias: float = 1.0):
        syms = list(BASE_WEIGHTS.keys())
        weights = []
        for s in syms:
            w = BASE_WEIGHTS[s]
            if s in ("777", "WILD", "SCATTER", "DIAMOND", "CROWN"):
                w = max(1.0, w * high_bias)
            weights.append(w)
        grid = []
        for _ in range(5):
            col = []
            has_scatter = False
            for _ in range(3):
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
        if mode == "loss":
            for _ in range(120):
                g = self._random_grid(0.75)
                ev = evaluate_grid(g, active_lines, bet_per_line, MAX_CREDITS, mult)
                if ev["total_win"] == 0 and ev["scatter_count"] < 3:
                    return g
            return [
                ["CLOVER", "BELL", "DIAMOND"],
                ["BAR", "HORSESHOE", "CROWN"],
                ["CROWN", "CLOVER", "BELL"],
                ["DIAMOND", "BAR", "HORSESHOE"],
                ["BELL", "CROWN", "CLOVER"],
            ]

        if mode == "near_miss":
            return [
                ["SCATTER", "777", "BAR"],
                ["BELL", "777", "CLOVER"],
                ["CROWN", "HORSESHOE", "SCATTER"],
                ["DIAMOND", "BELL", "777"],
                ["777", "BAR", "DIAMOND"],
            ]

        if mode == "jackpot":
            g = self._random_grid(0.8)
            for c in range(5):
                g[c][1] = "777"
                if g[c][0] == "SCATTER":
                    g[c][0] = "DIAMOND"
                if g[c][2] == "SCATTER":
                    g[c][2] = "CROWN"
            return g

        if mode == "free_spins":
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
            g = self._craft_forced_grid("loss", active_lines, bet_per_line, mult)
            line_idx = random.randint(0, min(active_lines - 1, 4))
            pat = PAYLINES[line_idx]
            sym = random.choice(["CHERRY", "CLOVER", "HORSESHOE", "BAR", "BELL"])
            count = 3
            for c in range(count):
                g[c][pat[c]] = sym
            return g

        if mode == "big_win":
            g = self._craft_forced_grid("loss", active_lines, bet_per_line, mult)
            sym = random.choice(["DIAMOND", "CROWN", "BELL"])
            pat1 = PAYLINES[0]
            for c in range(4):
                g[c][pat1[c]] = sym if c != 2 else "WILD"
            if active_lines >= 5:
                pat2 = PAYLINES[3]
                for c in range(4):
                    g[c][pat2[c]] = "WILD" if c == 1 else sym
            return g

        if mode == "mega_win":
            g = self._craft_forced_grid("loss", active_lines, bet_per_line, mult)
            sym = random.choice(["DIAMOND", "CROWN"])
            for c in range(5):
                g[c][1] = "WILD" if c in (1, 3) else sym
            return g

        return self._random_grid(1.0)

    def _generate_natural_grid(self, active_lines: int, bet_per_line: int, mult: int):
        """
        Exact win_prob% (default 30%) chance of winning on every natural spin!
        - If losing roll (70% default): guaranteed 0-win natural grid.
        - If winning roll (30% default): natural winning grid (mostly small/medium, rare big/bonus).
        """
        want_win = (random.random() * 100.0) < float(self.win_prob)
        if not want_win:
            return self._craft_forced_grid("loss", active_lines, bet_per_line, mult)

        # Try natural random draws for authentic variety
        for _ in range(28):
            g = self._random_grid(0.95)
            ev = evaluate_grid(g, active_lines, bet_per_line, MAX_CREDITS, mult)
            if ev["total_win"] > 0:
                return g

        # Guaranteed natural-feeling win fallback (weighted: 78% small, 16% big, 5% free_spins, 1% mega)
        r = random.random()
        if r < 0.78:
            return self._craft_forced_grid("small_win", active_lines, bet_per_line, mult)
        if r < 0.94:
            return self._craft_forced_grid("big_win", active_lines, bet_per_line, mult)
        if r < 0.99:
            return self._craft_forced_grid("free_spins", active_lines, bet_per_line, mult)
        return self._craft_forced_grid("mega_win", active_lines, bet_per_line, mult)

    def prepare_spin(self, source: str = "console"):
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
                mult = 1

            forced_mode = None
            if self.forced_queue:
                forced_mode = self.forced_queue.pop(0)
                new_grid = self._craft_forced_grid(forced_mode, self.active_lines, self.bet_per_line, mult)
            else:
                new_grid = self._generate_natural_grid(self.active_lines, self.bet_per_line, mult)

            ev = evaluate_grid(new_grid, self.active_lines, self.bet_per_line, MAX_CREDITS, mult)
            self.is_spinning = True
            self.last_win = 0
            self.total_spins += 1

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
        """Credit winnings strictly capped at MAX_CREDITS ($1,000 pesos, NEVER more!)."""
        with self.lock:
            ev = spin_pkg["eval"]
            self.grid = spin_pkg["grid"]

            # Strict $1,000 hard cap on balance AND credited payout
            room = max(0, MAX_CREDITS - self.credits)
            credited_win = min(ev["total_win"], room)
            hit_cap = (ev["total_win"] > room) or (self.credits + credited_win >= MAX_CREDITS)

            ev["credited_win"] = credited_win
            ev["hit_cap"] = hit_cap
            # Never show a win figure above $1,000
            ev["total_win"] = min(MAX_CREDITS, ev["total_win"])

            self.credits = min(MAX_CREDITS, self.credits + credited_win)
            self.last_result = ev
            self.last_win = credited_win
            self.total_paid += credited_win

            if ev["free_spins_awarded"] > 0 and self.credits < MAX_CREDITS:
                self.free_spins += ev["free_spins_awarded"]
                self.free_spin_mult = 3 if ev["scatter_count"] >= 5 else max(self.free_spin_mult, 2)

            # Stop auto-spin automatically if player hits the $1,000 max prize cap!
            if self.credits >= MAX_CREDITS:
                self.auto_spin = False

            self.is_spinning = False

            entry = {
                "id": self.total_spins,
                "ts": time.strftime("%H:%M:%S"),
                "bet": spin_pkg["cost"],
                "win": credited_win,
                "tier": ev["tier"],
                "free": spin_pkg["is_free"],
                "forced": spin_pkg["forced_mode"],
                "source": spin_pkg["source"],
                "lines_hit": len(ev["line_wins"]),
                "scatters": ev["scatter_count"],
                "hit_cap": hit_cap,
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
            self.bet_idx = 0
            for i in range(len(BET_STEPS) - 1, -1, -1):
                if BET_STEPS[i] * LINE_STEPS[self.lines_idx] <= self.credits:
                    self.bet_idx = i
                    break
            self._notify()

    def add_credits(self, amount: int):
        with self.lock:
            self.credits = max(0, min(MAX_CREDITS, self.credits + int(amount)))
            self._notify()
        self.save_state()

    def set_credits(self, amount: int):
        with self.lock:
            self.credits = max(0, min(MAX_CREDITS, int(amount)))
            self._notify()
        self.save_state()

    def set_jackpot(self, amount: int):
        with self.lock:
            self.jackpot_pool = max(100, min(MAX_CREDITS, int(amount)))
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

    def set_win_prob(self, val: int):
        with self.lock:
            self.win_prob = max(0, min(100, int(val)))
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

    def set_console_name(self, name: str):
        with self.lock:
            self.console_name = str(name).strip()[:20]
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
            self.credits = 200
            self.bet_idx = 0
            self.lines_idx = 2
            self.jackpot_pool = MAX_CREDITS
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

    def display_name(self) -> str:
        if self.console_name:
            return self.console_name
        ip = self.network_info.get("ip", "")
        if "." in ip:
            return f"R36-{ip.split('.')[-1]}"
        return "R36-Ultra"

    def snapshot(self) -> dict:
        with self.lock:
            real_rtp = round((self.total_paid / self.total_wagered) * 100, 1) if self.total_wagered > 0 else 0.0
            return {
                "version": self.version,
                "console_name": self.display_name(),
                "max_credits": MAX_CREDITS,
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
                "win_prob": self.win_prob,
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
