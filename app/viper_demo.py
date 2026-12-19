# The Viper page (Page 5): per-pixel effects that plain Python is far too slow
# for, rendered by @micropython.viper machine code (viper_kernels.py) into a
# half-resolution off-screen buffer that fbdev scales 2x onto the canvas.
#   JULIA    a morphing Julia set in 64-bit fixed point (tap: another shape)
#   FIRE     a rising fire (tap: throw in heat)
#   PLASMA   interfering sine fields
# The readout shows how long the viper kernel takes per frame.
import array
import math
import time

import fbdev

try:
    import viper_kernels as vk
except SyntaxError:  # a MicroPython build without the native emitter
    vk = None

W, H = 750, 1334
FG = 0xE8ECF2
DIM = 0x7A869B
CARD = 0x131824
LINE = 0x263044
ACCENT = 0x3DDC84  # viper green
INK = 0x04060B

# The canvas, and the half-resolution buffer the kernels draw into.
CX0, CY0, CW, CH = 24, 168, 702, 1044
RW, RH = CW // 2, CH // 2

MODES = ("JULIA", "FIRE", "PLASMA")
PILL_W, PILL_GAP, PILL_X, PILL_Y = 220, 14, 32, 96

# The Julia set's c circles the origin at radius RADIUS, just outside the
# Mandelbrot set's edge, where the shapes are intricate but cheap to compute.
Q = 1 << 28           # fixed point
RE_SPAN = 3.9         # the real axis down the canvas
STEP = RE_SPAN / RH   # per buffer pixel
RADIUS = 0.7885
SPIN = 0.3            # radians of c per second
MAXIT = 64


def _ramp(stops):
    """A 256-entry 0xRRGGBB palette through evenly spaced colour stops."""
    pal = array.array("I", bytes(1024))
    n = len(stops) - 1
    for i in range(256):
        f = i * n / 256
        k = int(f)
        u = f - k
        a, b = stops[k], stops[min(k + 1, n)]
        c = 0
        for sh in (16, 8, 0):
            ca, cb = (a >> sh) & 255, (b >> sh) & 255
            c |= int(ca + (cb - ca) * u) << sh
        pal[i] = c
    return pal


class ViperScreen:
    def __init__(self, fb):
        self.fb = fb
        self.mode = 0
        self.frame = 0
        self.kernel_us = 0
        self.fps = 0
        self._fps_t0 = time.ticks_ms()
        self._fps_n = 0
        self._stat_t = 0
        self.rb = fbdev.FB(None, RW, RH)
        self.pal_fractal = _ramp((0x02040A, 0x0A1A40, 0x1560B0, 0x3DDCC4, 0xF2FFF0, 0xFFC94D, 0xFF6A2B))
        self.pal_fire = _ramp((0x000000, 0x5A0A00, 0xC8300A, 0xFF7A14, 0xFFB830, 0xFFE878, 0xFFFFF0))
        self.pal_plasma = _ramp((0x10002A, 0x00A6FF, 0x3DDC84, 0xFFE14D, 0xFF3D7F, 0x6A00FF, 0x10002A))
        self.sint = bytearray(int(127.5 + 127.5 * math.sin(i * 2 * math.pi / 256)) for i in range(256))
        self.heat = bytearray(RW * (RH + 3))
        self.seed = 0x2468ACE1
        self.radius = RADIUS
        self.angle = 2.6  # c = -0.68 + 0.41i: a connected, curly set
        self._last_t = time.ticks_ms()

    # --- chrome -------------------------------------------------------------

    def draw_chrome(self):
        fb = self.fb
        fb.gradient(0, 0, W, H, 0x050B0A, 0x0B1A16)
        x = fb.text("Viper", 32, 28, FG, 1, None, "sans_lg")
        fb.text("@micropython.viper on aarch64", x + 20, 44, DIM, 1, None, "sans")
        self._draw_pills()
        fb.rect(CX0 - 2, CY0 - 2, CW + 4, CH + 4, LINE)
        fb.rect(CX0, CY0, CW, CH, INK)
        if vk is None:
            msg = "This MicroPython has no native emitter"
            tw, _ = fb.measure(msg, "sans")
            fb.text(msg, CX0 + (CW - tw) // 2, CY0 + CH // 2 - 12, DIM, 1, None, "sans")

    def _draw_pills(self):
        fb = self.fb
        for i, name in enumerate(MODES):
            x = PILL_X + i * (PILL_W + PILL_GAP)
            active = i == self.mode
            fb.rrect(x, PILL_Y, PILL_W, 52, 16, ACCENT if active else LINE)
            fb.rrect(x + 2, PILL_Y + 2, PILL_W - 4, 48, 14, 0x123A2A if active else CARD)
            tw, th = fb.measure(name, "sans")
            fb.text(name, x + (PILL_W - tw) // 2, PILL_Y + (52 - th) // 2, FG if active else DIM, 1, None, "sans")

    def _draw_stats(self):
        fb = self.fb
        y = CY0 + CH + 14
        fb.rect(0, y, W, 44, 0x0B1A16)
        left = "%s kernel  %.1f ms  (%d x %d px)" % (MODES[self.mode].lower(), self.kernel_us / 1000, RW, RH)
        fb.text(left, CX0, y + 8, DIM, 1, None, "mono")
        right = "%d fps" % self.fps
        tw, _ = fb.measure(right, "mono")
        fb.text(right, CX0 + CW - tw, y + 8, ACCENT, 1, None, "mono")

    # --- input --------------------------------------------------------------

    def set_mode(self, m):
        self.mode = m % len(MODES)
        self._draw_pills()
        if self.mode == 1:
            self.heat[:] = bytes(len(self.heat))

    def next_mode(self, delta=1):
        self.set_mode(self.mode + delta)

    def on_tap(self, x, y):
        if x is None or y is None:
            return
        if PILL_Y - 8 <= y <= PILL_Y + 60:
            for i in range(len(MODES)):
                px = PILL_X + i * (PILL_W + PILL_GAP)
                if px <= x <= px + PILL_W:
                    self.set_mode(i)
                    return
            return
        if not (CX0 <= x < CX0 + CW and CY0 <= y < CY0 + CH) or vk is None:
            return
        rx, ry = (x - CX0) // 2, (y - CY0) // 2
        if self.mode == 0:
            # the tap's direction from the centre picks c's angle, its
            # distance the radius: near the centre fat shapes, out far dust
            dx, dy = rx - RW / 2, ry - RH / 2
            self.angle = math.atan2(dx, dy)
            d = math.sqrt(dx * dx + dy * dy) / (RH / 2)
            self.radius = 0.62 + 0.3 * min(1.0, d)
        elif self.mode == 1:
            vk.heat_disc(self.heat, RW, RH, rx, ry, 18)

    def leave(self):
        pass

    # --- frames -------------------------------------------------------------

    def _julia(self):
        now = time.ticks_ms()
        # c moves with time, not frames, so a slow frame doesn't slow it
        self.angle += SPIN * min(200, time.ticks_diff(now, self._last_t)) / 1000
        self._last_t = now
        cr = int(self.radius * math.cos(self.angle) * Q)
        ci = int(self.radius * math.sin(self.angle) * Q)
        re0 = int(-RH / 2 * STEP * Q)
        im0 = int(-RW / 2 * STEP * Q)
        vk.julia(self.rb, RW, RH, re0, im0, int(STEP * Q), cr, ci, MAXIT, self.pal_fractal, 0)

    def tick(self):
        if vk is None:
            return
        self.frame += 1
        t0 = time.ticks_us()
        if self.mode == 0:
            self._julia()
        elif self.mode == 1:
            self.seed = vk.fire(self.rb, self.heat, RW, RH, self.pal_fire, self.seed)
        else:
            vk.plasma(self.rb, RW, RH, self.sint, self.pal_plasma, self.frame)
        self.kernel_us = time.ticks_diff(time.ticks_us(), t0)
        self.fb.sblit(self.rb, CX0, CY0, CW, CH, 0)
        self._fps_n += 1
        now = time.ticks_ms()
        dt = time.ticks_diff(now, self._fps_t0)
        if dt >= 1000:
            self.fps = self._fps_n * 1000 // dt
            self._fps_n = 0
            self._fps_t0 = now
        if time.ticks_diff(now, self._stat_t) >= 250:
            self._stat_t = now
            self._draw_stats()
