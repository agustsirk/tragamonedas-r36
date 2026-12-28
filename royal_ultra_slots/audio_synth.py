"""
Procedural Casino Sound Synthesizer (100% Python stdlib -> 16-bit PCM @ 22050Hz).
Pre-synthesizes crisp, authentic modern slot machine sounds at startup into
memory buffers for instant zero-latency SDL2 playback on the R36 Ultra.
"""
import array
import math
import random

SAMPLE_RATE = 22050


def _clamp16(v: float) -> int:
    iv = int(v * 32767.0)
    if iv > 32767:
        return 32767
    if iv < -32768:
        return -32768
    return iv


def _synth_tone(freq_start, freq_end, dur, vol=0.45, wave="sine", attack=0.006, decay=0.05):
    n = int(SAMPLE_RATE * dur)
    out = [0.0] * n
    phase = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        frac = i / max(1, n - 1)
        freq = freq_start + (freq_end - freq_start) * frac
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        if wave == "sine":
            s = math.sin(phase)
        elif wave == "tri":
            s = (2.0 / math.pi) * math.asin(math.sin(phase))
        elif wave == "square":
            s = 1.0 if math.sin(phase) >= 0 else -1.0
        elif wave == "saw":
            s = 2.0 * ((phase / (2.0 * math.pi)) % 1.0) - 1.0
        elif wave == "bell":
            s = (0.65 * math.sin(phase)
                 + 0.25 * math.sin(phase * 2.01)
                 + 0.12 * math.sin(phase * 3.03))
        elif wave == "noise":
            s = random.uniform(-1.0, 1.0)
        else:
            s = math.sin(phase)

        env = 1.0
        if attack > 0 and t < attack:
            env = t / attack
        elif decay > 0 and (dur - t) < decay:
            env = max(0.0, (dur - t) / decay)
        out[i] = s * vol * env
    return out


def _mix_tracks(tracks, total_dur):
    n = int(SAMPLE_RATE * total_dur)
    buf = [0.0] * n
    for start_s, samples in tracks:
        offset = int(start_s * SAMPLE_RATE)
        for i, val in enumerate(samples):
            idx = offset + i
            if 0 <= idx < n:
                buf[idx] += val
    # Soft clip & convert to S16LE bytes
    arr = array.array("h", (_clamp16(math.tanh(v)) for v in buf))
    return arr.tobytes()


class CasinoAudio:
    def __init__(self, runtime):
        self.rt = runtime
        self.muted = False
        self.volume = 0.85
        self.sounds = {}
        self._build_all()

    def _build_all(self):
        # Button click
        self.sounds["click"] = _mix_tracks([
            (0.0, _synth_tone(920, 620, 0.035, 0.28, "tri", 0.002, 0.025)),
        ], 0.045)

        # Bet up / down
        self.sounds["bet_up"] = _mix_tracks([
            (0.0, _synth_tone(523.25, 659.25, 0.07, 0.30, "bell", 0.003, 0.04)),
        ], 0.08)
        self.sounds["bet_down"] = _mix_tracks([
            (0.0, _synth_tone(523.25, 392.0, 0.07, 0.30, "bell", 0.003, 0.04)),
        ], 0.08)

        # Spin start swoop + mechanical click
        self.sounds["spin_start"] = _mix_tracks([
            (0.0, _synth_tone(220, 680, 0.14, 0.32, "tri", 0.005, 0.06)),
            (0.03, _synth_tone(440, 880, 0.10, 0.22, "bell", 0.004, 0.06)),
            (0.0, _synth_tone(120, 70, 0.05, 0.25, "noise", 0.002, 0.035)),
        ], 0.16)

        # Subtle reel spin tick
        self.sounds["tick"] = _mix_tracks([
            (0.0, _synth_tone(1400, 900, 0.014, 0.12, "tri", 0.001, 0.01)),
        ], 0.02)

        # Heavy weighted reel stop thud (5 slightly ascending pitches for reels 0..4)
        for i in range(5):
            base = 135 + i * 16
            self.sounds[f"stop_{i}"] = _mix_tracks([
                (0.0, _synth_tone(base * 1.4, base * 0.65, 0.09, 0.45, "sine", 0.002, 0.07)),
                (0.0, _synth_tone(700 + i * 90, 420 + i * 50, 0.035, 0.20, "tri", 0.002, 0.025)),
            ], 0.10)

        # Scatter / Bonus hit chime (magical ascending shimmer)
        self.sounds["scatter_hit"] = _mix_tracks([
            (0.0, _synth_tone(880, 880, 0.18, 0.35, "bell", 0.005, 0.14)),
            (0.06, _synth_tone(1174.66, 1174.66, 0.22, 0.38, "bell", 0.005, 0.18)),
            (0.12, _synth_tone(1567.98, 1567.98, 0.28, 0.40, "bell", 0.005, 0.22)),
        ], 0.42)

        # Tension / Anticipation pulse
        self.sounds["tension"] = _mix_tracks([
            (0.0, _synth_tone(330, 440, 0.12, 0.26, "saw", 0.01, 0.06)),
            (0.13, _synth_tone(440, 587, 0.12, 0.30, "saw", 0.01, 0.06)),
        ], 0.27)

        # Coin clink
        self.sounds["coin"] = _mix_tracks([
            (0.0, _synth_tone(2093, 2110, 0.06, 0.24, "bell", 0.002, 0.05)),
            (0.025, _synth_tone(2637, 2650, 0.08, 0.22, "bell", 0.002, 0.06)),
        ], 0.11)

        # Small win cheerful casino arpeggio
        notes_sm = [523.25, 659.25, 783.99, 1046.5]
        tr = []
        for idx, f in enumerate(notes_sm):
            tr.append((idx * 0.075, _synth_tone(f, f, 0.22, 0.34, "bell", 0.005, 0.16)))
        self.sounds["win_small"] = _mix_tracks(tr, 0.56)

        # Big Win celebratory brass/bell fanfare
        notes_big = [
            (0.00, 523.25, 0.14), (0.11, 659.25, 0.14), (0.22, 783.99, 0.14),
            (0.34, 1046.50, 0.28), (0.52, 987.77, 0.12), (0.64, 1046.50, 0.42),
        ]
        tr = []
        for t0, f, d in notes_big:
            tr.append((t0, _synth_tone(f, f, d, 0.36, "bell", 0.005, d * 0.6)))
            tr.append((t0, _synth_tone(f * 0.5, f * 0.5, d, 0.22, "tri", 0.008, d * 0.5)))
        self.sounds["win_big"] = _mix_tracks(tr, 1.15)

        # Free spins magical fanfare
        notes_fs = [587.33, 739.99, 880.0, 1174.66, 1479.98, 1760.0]
        tr = []
        for idx, f in enumerate(notes_fs):
            tr.append((idx * 0.08, _synth_tone(f, f * 1.01, 0.32, 0.34, "bell", 0.004, 0.24)))
        self.sounds["free_spins"] = _mix_tracks(tr, 0.90)

        # Grand Jackpot / Mega Win Vegas siren + royal chord cascade
        tr = []
        # Celebratory rising chimes + triumphant chord
        seq = [
            (0.00, 523.25, 0.12), (0.09, 659.25, 0.12), (0.18, 783.99, 0.12),
            (0.27, 1046.5, 0.14), (0.38, 1318.5, 0.14), (0.49, 1568.0, 0.16),
            (0.62, 2093.0, 0.45),
        ]
        for t0, f, d in seq:
            tr.append((t0, _synth_tone(f, f, d, 0.34, "bell", 0.004, d * 0.65)))
        # Lush final major chord
        for f in [523.25, 659.25, 783.99, 1046.5, 1318.5]:
            tr.append((0.62, _synth_tone(f, f, 0.85, 0.22, "bell", 0.02, 0.65)))
        # Coin shower clinks during chord
        for k in range(8):
            tr.append((0.68 + k * 0.09, _synth_tone(2200 + (k % 3) * 350, 2400, 0.06, 0.18, "bell", 0.002, 0.05)))
        self.sounds["jackpot"] = _mix_tracks(tr, 1.60)

        # Error / No credits buzzer
        self.sounds["error"] = _mix_tracks([
            (0.0, _synth_tone(220, 170, 0.14, 0.30, "saw", 0.004, 0.08)),
        ], 0.16)

        # Festive New Year firework whistle + sparkle pop
        self.sounds["firework"] = _mix_tracks([
            (0.00, _synth_tone(520, 1680, 0.24, 0.16, "sine", 0.01, 0.05)),
            (0.24, _synth_tone(180, 55, 0.22, 0.42, "noise", 0.003, 0.18)),
            (0.26, _synth_tone(1950, 2650, 0.09, 0.16, "bell", 0.003, 0.07)),
            (0.32, _synth_tone(2350, 2950, 0.10, 0.14, "bell", 0.003, 0.08)),
        ], 0.50)

    def _scale_pcm(self, data: bytes, vol: float) -> bytes:
        if vol >= 0.99:
            return data
        arr = array.array("h")
        arr.frombytes(data)
        for i in range(len(arr)):
            arr[i] = int(arr[i] * vol)
        return arr.tobytes()

    def play(self, name: str, interrupt: bool = False):
        if self.muted or self.volume <= 0.01:
            return
        pcm = self.sounds.get(name)
        if not pcm:
            return
        if self.volume < 0.99:
            pcm = self._scale_pcm(pcm, self.volume)
        self.rt.queue_pcm(pcm, clear_existing=interrupt)
