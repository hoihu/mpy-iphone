# Interactive Sound / Synth Demo (Page 3 of mpy-iphone) using the `alsa` C module.
# Features a live oscilloscope visualizer, 8 tappable pentatonic synth pads,
# CHORD / MELODY buttons, and hardware Volume Up / Down control.
import math
import os
import time

try:
    import alsa
except ImportError:
    alsa = None

W, H = 750, 1334
MARGIN = 32
BG_TOP = 0x060A14
BG_BOT = 0x0E182B
CARD = 0x131B2B
CARD_HI = 0x22304A
LINE = 0x222D42
FG = 0xF0F4FA
DIM = 0x7E8CA4
ACCENT = 0x4FB3FF
GOOD = 0x3DDC84
WARN = 0xFFB020

PADS = (
    ("C4", 261.63, 0xFF5A5F),
    ("D4", 293.66, 0xFF8A3D),
    ("E4", 329.63, 0xFFB020),
    ("G4", 392.00, 0x3DDC84),
    ("A4", 440.00, 0x2DD4BF),
    ("C5", 523.25, 0x4FB3FF),
    ("D5", 587.33, 0x818CF8),
    ("E5", 659.25, 0xE879F9),
)


class SoundScreen:
    def __init__(self, fb):
        self.fb = fb
        self.pcm = None
        self.status = "tap a pad"
        self.vol = 0.25
        self.active_pad = -1
        self.active_until = 0
        self.wave_freq = 440.0
        self.wave_amp = 0.0
        self.phase = 0.0
        self._pad_rects = []
        self._btn_rects = []
        # The PCM is opened by the first note and closed by close(): holding
        # it open keeps the speaker amp and audio clocks powered.

    def _open_pcm(self):
        if alsa is None:
            self.status = "no alsa module"
            return
        try:
            os.stat("/dev/snd/pcmC0D0p")
        except OSError:
            self.status = "no /dev/snd"
            return
        try:
            self.pcm = alsa.PCM("/dev/snd/pcmC0D0p", rate=48000, channels=2)
            self.status = "ALSA ready"
        except OSError as e:
            self.pcm = None
            self.status = "err %s" % e

    def draw_chrome(self):
        fb = self.fb
        fb.gradient(0, 0, W, H, BG_TOP, BG_BOT)
        fb.rect(0, 0, W, 3, 0xE879F9)
        fb.text("Sound Synth", MARGIN, 28, FG, 1, None, "sans_lg")
        self._draw_status()
        # Oscilloscope card
        fb.rrect(MARGIN, 102, W - 2 * MARGIN, 210, 24, CARD_HI)
        fb.rrect(MARGIN + 1, 103, W - 2 * MARGIN - 2, 208, 23, 0x090E1A)
        self._draw_wave()
        # 2x4 synth pads
        self._pad_rects = []
        pw = (W - 2 * MARGIN - 20) // 2
        ph = 152
        y0 = 336
        for i, (label, freq, col) in enumerate(PADS):
            r, c = divmod(i, 2)
            x = MARGIN + c * (pw + 20)
            y = y0 + r * (ph + 18)
            self._pad_rects.append((x, y, pw, ph))
            self._draw_pad(i)
        # Bottom action buttons (CHORD / MELODY / VOL)
        by = y0 + 4 * (ph + 18) + 14
        bw = (W - 2 * MARGIN - 20) // 2
        self._btn_rects = [
            ("CHORD", MARGIN, by, bw, 76, ACCENT),
            ("MELODY", MARGIN + bw + 20, by, bw, 76, GOOD),
        ]
        for name, x, y, w, h, col in self._btn_rects:
            fb.rrect(x, y, w, h, 20, col)
            fb.rrect(x + 2, y + 2, w - 4, h - 4, 18, CARD)
            tw, th = fb.measure(name, "sans")
            fb.text(name, x + (w - tw) // 2, y + (h - th) // 2, FG, 1, None, "sans")
        self._draw_vol()

    def _draw_status(self):
        fb = self.fb
        col = GOOD if self.pcm else WARN
        tw, _ = fb.measure(self.status, "mono")
        bw = tw + 24
        fb.rect(W - MARGIN - 260, 30, 260, 40, BG_TOP)
        fb.rrect(W - MARGIN - bw, 30, bw, 38, 12, CARD)
        fb.text(self.status, W - MARGIN - bw + 12, 35, col, 1, None, "mono")

    def _draw_vol(self):
        fb = self.fb
        txt = "Volume: %d%%  (Vol +/- buttons)" % int(round(self.vol * 100))
        tw, _ = fb.measure(txt, "sans")
        fb.rect(MARGIN, H - 104, W - 2 * MARGIN, 38, BG_BOT)
        fb.text(txt, (W - tw) // 2, H - 100, DIM, 1, None, "sans")

    def _draw_pad(self, idx):
        fb = self.fb
        label, freq, col = PADS[idx]
        x, y, w, h = self._pad_rects[idx]
        lit = (idx == self.active_pad)
        fb.rrect(x, y, w, h, 22, col if lit else CARD_HI)
        fb.rrect(x + 3, y + 3, w - 6, h - 6, 19, col if lit else CARD)
        fg = BG_TOP if lit else FG
        sub = BG_TOP if lit else DIM
        tw, _ = fb.measure(label, "sans_lg")
        fb.text(label, x + (w - tw) // 2, y + 30, fg, 1, None, "sans_lg")
        ftxt = "%d Hz" % int(round(freq))
        fw, _ = fb.measure(ftxt, "mono")
        fb.text(ftxt, x + (w - fw) // 2, y + 92, sub, 1, None, "mono")

    def _draw_wave(self):
        fb = self.fb
        x0, y0, w, h = MARGIN + 14, 118, W - 2 * MARGIN - 28, 178
        fb.rect(x0, y0, w, h, 0x090E1A)
        mid = y0 + h // 2
        fb.rect(x0, mid, w, 1, LINE)
        col = PADS[self.active_pad][2] if self.active_pad >= 0 else ACCENT
        amp = self.wave_amp * (h * 0.38)
        cycles = 1.5 + (self.wave_freq - 220.0) / 140.0
        for px in range(0, w, 6):
            y = int(mid - math.sin(self.phase + px * cycles * 0.025) * amp)
            fb.rect(x0 + px, y - 3, 5, 6, col)

    def close(self):
        """Release the speaker (leaving the page, display off)."""
        if self.pcm:
            try:
                self.pcm.close()
            except OSError:
                pass
            self.pcm = None
            self.status = "tap a pad"
            self._draw_status()

    def adjust_volume(self, delta):
        self.vol = min(0.8, max(0.05, self.vol + delta))
        self._draw_vol()

    def _play_note(self, idx, ms=180, drain=True):
        if self.pcm is None:
            self._open_pcm()
            self._draw_status()
        old = self.active_pad
        self.active_pad = idx
        self.active_until = time.ticks_add(time.ticks_ms(), ms + 120)
        self.wave_freq = PADS[idx][1]
        self.wave_amp = 1.0
        if old >= 0 and old != idx:
            self._draw_pad(old)
        self._draw_pad(idx)
        self._draw_wave()
        if self.pcm:
            try:
                self.pcm.tone(PADS[idx][1], ms, self.vol, drain)
            except OSError as e:
                self.status = "err %s" % e
                self._draw_status()

    def on_tap(self, x, y):
        if x is None or y is None:
            return
        for i, (px, py, pw, ph) in enumerate(self._pad_rects):
            if px <= x <= px + pw and py <= y <= py + ph:
                self._play_note(i, 200, True)
                return
        for name, bx, by, bw, bh, _ in self._btn_rects:
            if bx <= x <= bx + bw and by <= y <= by + bh:
                if name == "CHORD":
                    notes = (0, 2, 3, 5)
                    for k, idx in enumerate(notes):
                        self._play_note(idx, 140, k == len(notes) - 1)
                elif name == "MELODY":
                    seq = ((0, 140), (2, 140), (3, 140), (5, 200), (4, 140), (5, 260))
                    for k, (idx, dur) in enumerate(seq):
                        self._play_note(idx, dur, k == len(seq) - 1)
                return

    def tick(self):
        self.phase += 0.35
        if self.wave_amp > 0.04:
            self.wave_amp *= 0.88
        else:
            self.wave_amp = 0.04
        if self.active_pad >= 0 and time.ticks_diff(time.ticks_ms(), self.active_until) >= 0:
            old = self.active_pad
            self.active_pad = -1
            self._draw_pad(old)
        self._draw_wave()
