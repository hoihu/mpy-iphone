# Left-side Flashlight & Torch page (Page 0 of mpy-iphone).
# Drives the panel backlight to 100% (2047/2047) with White, Warm, Red, or
# SOS Morse-code strobe modes, and restores normal backlight when turned off
# or when swiping back to the Status screen.
import time

import haptic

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
    ("WHITE", 0xFFFFFF, 0xE2E8F0),
    ("WARM",  0xFFE4B5, 0xFBBF24),
    ("RED",   0xFF1A1A, 0xFF5A5F),
    ("SOS",   0xFFFFFF, 0x4FB3FF),
)

# Morse SOS pattern: (on_bool, duration_ms)
_SOS = (
    (True, 160), (False, 140), (True, 160), (False, 140), (True, 160), (False, 360),
    (True, 450), (False, 140), (True, 450), (False, 140), (True, 450), (False, 360),
    (True, 160), (False, 140), (True, 160), (False, 140), (True, 160), (False, 900),
)


class FlashlightScreen:
    def __init__(self, fb, light=None):
        self.fb = fb
        self.light = light
        self.saved_level = light.level if light else 0.4
        self.torch_level = 1.0
        self.on = False
        self.mode = 0
        self.sos_idx = 0
        self.sos_next = 0
        self.sos_lit = False
        self._mode_rects = []
        self._haptic_rects = []
        self._toggle_rect = (MARGIN + 80, 180, W - 2 * (MARGIN + 80), 380)

    def draw_chrome(self):
        fb = self.fb
        if self.on:
            self._draw_lit()
            return
        fb.gradient(0, 0, W, H, BG_TOP, BG_BOT)
        fb.rect(0, 0, W, 3, WARN)
        fb.text("Flashlight", MARGIN, 28, FG, 1, None, "sans_lg")
        self._draw_level_badge()

        # Big central torch toggle button
        tx, ty, tw, th = self._toggle_rect
        _, _, accent = MODES[self.mode]
        fb.rrect(tx, ty, tw, th, 44, accent)
        fb.rrect(tx + 3, ty + 3, tw - 6, th - 6, 41, CARD)
        # Inner glowing icon bar
        fb.rrect(tx + tw // 2 - 44, ty + 110, 88, 88, 44, accent)
        fb.rrect(tx + tw // 2 - 26, ty + 128, 52, 52, 26, BG_TOP)
        lbl = "TAP TO LIGHT"
        lw, _ = fb.measure(lbl, "sans_lg")
        fb.text(lbl, tx + (tw - lw) // 2, ty + 246, FG, 1, None, "sans_lg")
        sub = "Mode: %s" % MODES[self.mode][0]
        sw, _ = fb.measure(sub, "sans")
        fb.text(sub, tx + (tw - sw) // 2, ty + 318, DIM, 1, None, "sans")

        # 2x2 mode pills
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
        fb.text("HAPTIC (DRV2604)", MARGIN + 6, hy, DIM, 1, None, "sans")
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

        hint = "Vol +/-: brightness   Swipe -> status"
        hw, _ = fb.measure(hint, "sans")
        fb.text(hint, (W - hw) // 2, H - 104, DIM, 1, None, "sans")

    def _draw_level_badge(self):
        fb = self.fb
        txt = "%d%%" % int(round(self.torch_level * 100))
        tw, _ = fb.measure(txt, "mono")
        bw = tw + 24
        fb.rect(W - MARGIN - 140, 30, 140, 40, BG_TOP)
        fb.rrect(W - MARGIN - bw, 30, bw, 38, 12, CARD)
        fb.text(txt, W - MARGIN - bw + 12, 35, WARN, 1, None, "mono")

    def _draw_lit(self):
        fb = self.fb
        name, color, _ = MODES[self.mode]
        if name == "SOS" and not self.sos_lit:
            fb.fill(0x000000)
        else:
            fb.fill(color)
        # Subtle bottom pill so user can always see how to turn off
        pill_bg = 0x1A1A1A
        fb.rrect(W // 2 - 150, H - 116, 300, 48, 24, pill_bg)
        txt = "Tap to turn off"
        tw, th = fb.measure(txt, "sans")
        fb.text(txt, (W - tw) // 2, H - 116 + (48 - th) // 2, FG, 1, None, "sans")

    def set_on(self, enable):
        if enable == self.on:
            return
        self.on = enable
        if enable:
            if self.light:
                self.saved_level = self.light.level
                self.light.set_level(self.torch_level)
            if MODES[self.mode][0] == "SOS":
                self.sos_idx = 0
                self.sos_lit = True
                self.sos_next = time.ticks_add(time.ticks_ms(), _SOS[0][1])
            self._draw_lit()
        else:
            if self.light:
                self.light.set_level(self.saved_level)
            self.draw_chrome()

    def leave(self):
        """Ensure normal backlight is restored when swiping away from Page 0."""
        if self.on:
            self.set_on(False)

    def adjust_brightness(self, delta):
        self.torch_level = min(1.0, max(0.2, self.torch_level + delta))
        if self.on and self.light:
            self.light.set_level(self.torch_level)
        elif not self.on:
            self._draw_level_badge()

    def on_tap(self, x, y):
        if self.on:
            self.set_on(False)
            return
        if x is None or y is None:
            return
        tx, ty, tw, th = self._toggle_rect
        if tx <= x <= tx + tw and ty <= y <= ty + th:
            self.set_on(True)
            return
        for i, (px, py, pw, ph) in enumerate(self._mode_rects):
            if px <= x <= px + pw and py <= y <= py + ph:
                self.mode = i
                haptic.click()
                self.draw_chrome()
                return
        for name, hx, hy, hw, hh, _ in self._haptic_rects:
            if hx <= x <= hx + hw and hy <= y <= hy + hh:
                if name == "CLICK":
                    haptic.double_click()
                else:
                    haptic.buzz(220, 0.85)
                return

    def tick(self):
        if not self.on or MODES[self.mode][0] != "SOS":
            return False
        now = time.ticks_ms()
        if time.ticks_diff(now, self.sos_next) >= 0:
            self.sos_idx = (self.sos_idx + 1) % len(_SOS)
            self.sos_lit, dur = _SOS[self.sos_idx]
            self.sos_next = time.ticks_add(now, dur)
            self._draw_lit()
            return True
        return False
