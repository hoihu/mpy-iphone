# The Light app: the lamp at the back, a True Tone dual LED
# (TI LM3564 @ 0x63) with Dual White, Cool, Warm, and SOS
# Morse-code strobe modes, plus the TI DRV2604 LRA haptic vibrator.
#
# The LED stays on when the app is left and when the display goes off, unless
# its user has said otherwise on the home screen; lit, it keeps the phone from
# suspending and the app from being closed. The volume buttons set its brightness.
APP = {"title": "Light", "color": 0xFFB020, "cpu": "low"}
ICON = """
tile FFCB3D F07A00
line 5 FFF3C4 50 30 50 17
line 5 FFF3C4 33 32 25 21
line 5 FFF3C4 67 32 75 21
box 30 39 40 9 3 FFFFFF
poly FFFFFF 31 46 69 46 60 58 40 58
box 40 55 20 30 5 FFFFFF
box 46.5 62 7 11 3.5 F58A10
"""

import time

import appkit
import haptic
import torch

W, H = 750, 1334
MARGIN = 32
BG_TOP = 0x060A14
BG_BOT = 0x0E182B
CARD = 0x131B2B
CARD_HI = 0x22304A
FG = 0xF0F4FA
DIM = 0x7E8CA4
ACCENT = 0x4FB3FF
WARN = 0xFFB020

MODES = (
    ("DUAL", "dual", 0xFFFFFF),
    ("COOL", "cool", 0x7DD3FC),
    ("WARM", "warm", 0xFBBF24),
    ("SOS",  "sos",  0xFF5A5F),
)

# Morse SOS pattern: (on_bool, duration_ms)
_SOS = (
    (True, 160), (False, 140), (True, 160), (False, 140), (True, 160), (False, 360),
    (True, 450), (False, 140), (True, 450), (False, 140), (True, 450), (False, 360),
    (True, 160), (False, 140), (True, 160), (False, 140), (True, 160), (False, 900),
)


class Main(appkit.App):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.level = 0.5
        self.on = False
        self.mode = 0
        self.sos_idx = 0
        self.sos_next = 0
        self.sos_lit = False
        self._mode_rects = []
        self._haptic_rects = []
        self._toggle_rect = (MARGIN + 80, 180, W - 2 * (MARGIN + 80), 380)

    works = True

    @property
    def doing(self):
        return "Light on" if self.on else None

    @property
    def keep(self):
        return self.on

    def rest(self):
        self.shutdown()

    def open(self):
        self.draw_chrome()

    def enter(self):
        if self.args.get("on"):     # from the status shade
            self.set_on(True)
        self.dirty = True

    def close(self):
        self.shutdown()

    def on_button(self, name, kind):
        if kind == "press" and name in ("vol_up", "vol_down"):
            self.adjust_brightness(0.1 if name == "vol_up" else -0.1)
            return True
        return False

    def draw_chrome(self):
        fb = self.fb
        fb.gradient(0, 0, W, H, BG_TOP, BG_BOT)
        fb.text("Light", MARGIN, 28, FG, 1, None, "sans_lg")
        self._draw_level_badge()
        self._draw_toggle()

        # 2x2 rear LED mode pills
        self._mode_rects = []
        pw = (W - 2 * MARGIN - 20) // 2
        ph = 92
        y0 = 610
        for i, (name, _, col) in enumerate(MODES):
            r, c = divmod(i, 2)
            x = MARGIN + c * (pw + 20)
            y = y0 + r * (ph + 20)
            self._mode_rects.append((x, y, pw, ph))
            active = (i == self.mode)
            fb.rrect(x, y, pw, ph, 22, col if active else CARD_HI)
            fb.rrect(x + 2, y + 2, pw - 4, ph - 4, 20, 0x1B263B if active else CARD)
            fb.rrect(x + 22, y + (ph - 26) // 2, 26, 26, 13, col)
            tw2, th2 = fb.measure(name, "sans")
            fb.text(name, x + 64, y + (ph - th2) // 2, FG if active else DIM, 1, None, "sans")

        # Haptic motor controls (DRV2604 @ i2c-1 0x5a)
        hy = 870
        fb.text("VIBRATION", MARGIN + 6, hy, DIM, 1, None, "sans")
        hy += 44
        self._haptic_rects = [
            ("CLICK", MARGIN, hy, pw, 92, ACCENT),
            ("BUZZ", MARGIN + pw + 20, hy, pw, 92, 0xE879F9),
        ]
        for name, x, y, w, h, col in self._haptic_rects:
            fb.rrect(x, y, w, h, 22, col)
            fb.rrect(x + 2, y + 2, w - 4, h - 4, 20, CARD)
            tw2, th2 = fb.measure(name, "sans")
            fb.text(name, x + (w - tw2) // 2, y + (h - th2) // 2, FG, 1, None, "sans")

        hint = "The volume buttons set the brightness"
        hw, _ = fb.measure(hint, "sans")
        fb.text(hint, (W - hw) // 2, H - 104, DIM, 1, None, "sans")

    def _draw_toggle(self):
        fb = self.fb
        tx, ty, tw, th = self._toggle_rect
        name, _, accent = MODES[self.mode]
        lit = self.on and (name != "SOS" or self.sos_lit)
        fb.rrect(tx, ty, tw, th, 44, accent if lit else CARD_HI)
        fb.rrect(tx + 3, ty + 3, tw - 6, th - 6, 41, accent if lit else CARD)
        fg = BG_TOP if lit else FG
        sub_c = BG_TOP if lit else DIM
        # Glowing indicator circle
        fb.rrect(tx + tw // 2 - 44, ty + 76, 88, 88, 44, BG_TOP if lit else accent)
        fb.rrect(tx + tw // 2 - 26, ty + 94, 52, 52, 26, accent if lit else BG_TOP)
        lbl = "ON" if self.on else "OFF"
        lw, _ = fb.measure(lbl, "sans_lg")
        fb.text(lbl, tx + (tw - lw) // 2, ty + 208, fg, 1, None, "sans_lg")
        sub = "Mode: %s  (%d%%)" % (name, int(round(self.level * 100)))
        sw, _ = fb.measure(sub, "sans")
        fb.text(sub, tx + (tw - sw) // 2, ty + 280, sub_c, 1, None, "sans")

    def _draw_level_badge(self):
        fb = self.fb
        txt = "%d%%" % int(round(self.level * 100))
        tw, _ = fb.measure(txt, "mono")
        bw = tw + 24
        fb.rect(W - MARGIN - 140, 30, 140, 40, BG_TOP)
        fb.rrect(W - MARGIN - bw, 30, bw, 38, 12, CARD)
        fb.text(txt, W - MARGIN - bw + 12, 35, WARN, 1, None, "mono")

    def _apply_hw(self):
        if not self.on:
            torch.off()
            return
        name, key, _ = MODES[self.mode]
        if key == "sos":
            if self.sos_lit:
                torch.on(self.level, "dual")
            else:
                torch.off()
        else:
            torch.on(self.level, key)

    def set_on(self, enable):
        if enable == self.on:
            return
        self.on = enable
        if enable and MODES[self.mode][1] == "sos":
            self.sos_idx = 0
            self.sos_lit = True
            self.sos_next = time.ticks_add(time.ticks_ms(), _SOS[0][1])
        self._apply_hw()
        self._draw_toggle()
        self.ctx.stay_awake(enable)

    def shutdown(self):
        if self.on:
            self.set_on(False)

    def adjust_brightness(self, delta):
        self.level = min(1.0, max(0.15, self.level + delta))
        self._draw_level_badge()
        self._draw_toggle()
        if self.on:
            self._apply_hw()

    def on_tap(self, x, y):
        if x is None or y is None:
            return
        tx, ty, tw, th = self._toggle_rect
        if tx <= x <= tx + tw and ty <= y <= ty + th:
            haptic.click()
            self.set_on(not self.on)
            return
        for i, (px, py, pw, ph) in enumerate(self._mode_rects):
            if px <= x <= px + pw and py <= y <= py + ph:
                self.mode = i
                haptic.click()
                if self.on:
                    if MODES[self.mode][1] == "sos":
                        self.sos_idx = 0
                        self.sos_lit = True
                        self.sos_next = time.ticks_add(time.ticks_ms(), _SOS[0][1])
                    self._apply_hw()
                self.draw_chrome()
                return
        for name, hx, hy, hw, hh, _ in self._haptic_rects:
            if hx <= x <= hx + hw and hy <= y <= hy + hh:
                if name == "CLICK":
                    haptic.double_click()
                else:
                    haptic.buzz(220, 0.85)
                return

    def wait_ms(self):
        """How long tick() has nothing to do: until the next SOS step, or a
        second when the LED is steady or off."""
        if not self.on or MODES[self.mode][1] != "sos":
            return 1000
        return min(1000, max(1, time.ticks_diff(self.sos_next, time.ticks_ms())))

    def tick(self):
        """Run the SOS pattern. Returns True when it redrew the page."""
        if not self.on or MODES[self.mode][1] != "sos":
            return False
        now = time.ticks_ms()
        if time.ticks_diff(now, self.sos_next) >= 0:
            self.sos_idx = (self.sos_idx + 1) % len(_SOS)
            self.sos_lit, dur = _SOS[self.sos_idx]
            self.sos_next = time.ticks_add(now, dur)
            self._apply_hw()
            self._draw_toggle()
            return True
        return False
