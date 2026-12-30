# The Graphics app: an interactive framebuffer showcase at 30 fps.
# Three real-time modes rendered through fbdev's C rect/frame/text primitives:
#   0: 3D Neon Starfield + Rotating Tesseract/Cube
#   1: Aurora Plasma Matrix (real-time interference LED wall)
#   2: Gravity Fireworks (tap anywhere to spawn bursts!)
# The volume buttons step through the modes.
APP = {"title": "Graphics", "color": 0x3DDC84}
ICON = """
tile 4BE695 0A7A62
poly FFFFFF 50 18 78 34 50 50 22 34
poly C9F3DE 22 34 50 50 50 82 22 66
poly 86D9B4 78 34 78 66 50 82 50 50
"""

import math
import time

import appkit

W, H = 750, 1334
BG = 0x07090F
CARD = 0x131824
LINE = 0x263044
FG = 0xE8ECF2
DIM = 0x7A869B
ACCENT = 0x4FB3FF

# Viewport for the live canvas (between header pills and bottom page dots)
CX0, CY0, CW, CH = 24, 168, 702, 1044
CX1, CY1 = CX0 + CW, CY0 + CH

MODES = ("3D CUBE", "PLASMA", "SPARKS")

# Precomputed 256-entry sin table and 256-entry neon rainbow palette
_SIN = [math.sin(i * 2.0 * math.pi / 256.0) for i in range(256)]


def _hsv_rgb(h, s, v):
    i = int(h * 6.0)
    f = h * 6.0 - i
    p = int(255 * v * (1.0 - s))
    q = int(255 * v * (1.0 - f * s))
    t = int(255 * v * (1.0 - (1.0 - f) * s))
    vv = int(255 * v)
    m = i % 6
    if m == 0:
        r, g, b = vv, t, p
    elif m == 1:
        r, g, b = q, vv, p
    elif m == 2:
        r, g, b = p, vv, t
    elif m == 3:
        r, g, b = p, q, vv
    elif m == 4:
        r, g, b = t, p, vv
    else:
        r, g, b = vv, p, q
    return (r << 16) | (g << 8) | b


_PAL = [_hsv_rgb(i / 256.0, 0.88, 0.96) for i in range(256)]

# Simple fast PRNG (xorshift32) so we don't depend on random module
_rng = 0x2468ACE1


def _rand():
    global _rng
    x = _rng
    x ^= (x << 13) & 0xFFFFFFFF
    x ^= (x >> 17)
    x ^= (x << 5) & 0xFFFFFFFF
    _rng = x
    return x


def _randf():
    return (_rand() & 0xFFFF) / 65536.0


# 3D cube vertices & edges (inner + outer nested hypercube feel)
_CUBE_V = (
    (-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
    (-1, -1,  1), (1, -1,  1), (1, 1,  1), (-1, 1,  1),
)
_CUBE_E = (
    (0, 1), (1, 2), (2, 3), (3, 0),
    (4, 5), (5, 6), (6, 7), (7, 4),
    (0, 4), (1, 5), (2, 6), (3, 7),
)


class Main(appkit.App):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.mode = 0
        self.frame = 0
        self.fps = 0
        self._fps_t0 = time.ticks_ms()
        self._fps_n = 0
        self._init_stars()
        self._init_particles()

    def _init_stars(self):
        self.stars = []
        for _ in range(90):
            self.stars.append([(_randf() - 0.5) * 2.0, (_randf() - 0.5) * 2.0, 0.1 + _randf() * 1.9])

    def _init_particles(self):
        self.particles = []
        self._spawn_burst(CX0 + CW // 2, CY0 + CH // 2, 48)

    def _spawn_burst(self, x, y, n=36):
        base_hue = (_rand() & 0xFF)
        for _ in range(n):
            ang = _randf() * 6.28318
            spd = 3.0 + _randf() * 14.0
            vx = math.cos(ang) * spd
            vy = math.sin(ang) * spd - 5.0
            col = _PAL[(base_hue + (_rand() & 0x3F)) & 0xFF]
            life = 28 + (_rand() & 31)
            self.particles.append([float(x), float(y), vx, vy, col, life, 6 + (_rand() & 7)])
        if len(self.particles) > 220:
            self.particles = self.particles[-220:]

    def open(self):
        self.draw_chrome()

    def wait_ms(self):
        return 33

    def on_button(self, name, kind):
        if kind == "press" and name in ("vol_up", "vol_down"):
            self.next_mode(1 if name == "vol_up" else -1)
            return True
        return False

    def draw_chrome(self):
        fb = self.fb
        fb.gradient(0, 0, W, H, 0x060A14, 0x0D1628)
        fb.text("Graphics Demo", 32, 28, FG, 1, None, "sans_lg")
        self._draw_pills()
        fb.rrect(CX0 - 3, CY0 - 3, CW + 6, CH + 6, 20, LINE)
        fb.rrect(CX0, CY0, CW, CH, 18, 0x04060B)

    def _draw_pills(self):
        fb = self.fb
        pw = 220
        gap = 14
        x0 = 32
        y0 = 96
        for i, name in enumerate(MODES):
            x = x0 + i * (pw + gap)
            active = (i == self.mode)
            bg = 0x1E3A5F if active else CARD
            fg = FG if active else DIM
            fb.rrect(x, y0, pw, 52, 16, ACCENT if active else LINE)
            fb.rrect(x + 2, y0 + 2, pw - 4, 48, 14, bg)
            tw, th = fb.measure(name, "sans")
            fb.text(name, x + (pw - tw) // 2, y0 + (52 - th) // 2, fg, 1, None, "sans")

    def set_mode(self, m):
        self.mode = m % len(MODES)
        self._draw_pills()
        self.fb.rect(CX0, CY0, CW, CH, 0x04060B)
        if self.mode == 2 and len(self.particles) < 20:
            self._spawn_burst(CX0 + CW // 2, CY0 + CH // 2, 48)

    def next_mode(self, delta=1):
        self.set_mode(self.mode + delta)

    def on_tap(self, x, y):
        if x is None or y is None:
            return
        # Check top mode pills (y in 88..156)
        if 84 <= y <= 160:
            pw, gap, x0 = 220, 14, 32
            for i in range(len(MODES)):
                px = x0 + i * (pw + gap)
                if px <= x <= px + pw:
                    self.set_mode(i)
                    return
        # Tap inside canvas: interactive action!
        if self.mode == 2:
            self._spawn_burst(max(CX0 + 20, min(CX1 - 20, x)), max(CY0 + 20, min(CY1 - 20, y)), 42)
        else:
            self.next_mode(1)

    def _draw_line(self, x0, y0, x1, y1, color, size=5):
        fb = self.fb
        dx = x1 - x0
        dy = y1 - y0
        steps = max(abs(dx), abs(dy)) // max(1, size - 1)
        if steps < 1:
            steps = 1
        elif steps > 48:
            steps = 48
        for i in range(steps + 1):
            px = x0 + (dx * i) // steps
            py = y0 + (dy * i) // steps
            if CX0 <= px <= CX1 - size and CY0 <= py <= CY1 - size:
                fb.rect(px, py, size, size, color)

    def _tick_cube(self):
        fb = self.fb
        fb.rect(CX0, CY0, CW, CH, 0x04060B)
        mx = CX0 + CW // 2
        my = CY0 + CH // 2

        # 1. Warp starfield
        for s in self.stars:
            s[2] -= 0.045
            if s[2] <= 0.08:
                s[0] = (_randf() - 0.5) * 2.0
                s[1] = (_randf() - 0.5) * 2.0
                s[2] = 1.95
            inv = 1.0 / s[2]
            px = int(mx + s[0] * 340 * inv)
            py = int(my + s[1] * 340 * inv)
            if CX0 <= px < CX1 - 8 and CY0 <= py < CY1 - 8:
                sz = 2 if s[2] > 1.2 else (4 if s[2] > 0.6 else 7)
                c = 0x354B6E if s[2] > 1.2 else (0x7EC8FF if s[2] > 0.6 else 0xFFFFFF)
                fb.rect(px, py, sz, sz, c)

        # 2. Rotating nested 3D cubes
        t = self.frame * 0.045
        ca, sa = math.cos(t), math.sin(t)
        cb, sb = math.cos(t * 0.7), math.sin(t * 0.7)
        hue_outer = (self.frame * 2) & 0xFF
        hue_inner = (hue_outer + 110) & 0xFF

        for scale, hue, thick in ((1.0, hue_outer, 6), (0.52, hue_inner, 4)):
            pts = []
            for vx, vy, vz in _CUBE_V:
                x = vx * scale
                y = vy * scale
                z = vz * scale
                # rotate Y
                x1 = x * ca - z * sa
                z1 = x * sa + z * ca
                # rotate X
                y2 = y * cb - z1 * sb
                z2 = y * sb + z1 * cb
                d = 3.6 + z2
                f = 420.0 / d
                pts.append((int(mx + x1 * f), int(my + y2 * f), z2))
            col = _PAL[hue]
            for a, b in _CUBE_E:
                x0, y0, _ = pts[a]
                x1, y1, _ = pts[b]
                self._draw_line(x0, y0, x1, y1, col, thick)
            vcol = 0xFFFFFF if scale > 0.7 else _PAL[(hue + 40) & 0xFF]
            vsz = 12 if scale > 0.7 else 8
            for px, py, _ in pts:
                if CX0 <= px - vsz // 2 and px + vsz // 2 < CX1 and CY0 <= py - vsz // 2 and py + vsz // 2 < CY1:
                    fb.rect(px - vsz // 2, py - vsz // 2, vsz, vsz, vcol)

    def _tick_plasma(self):
        fb = self.fb
        cols, rows = 26, 38
        cell = 27
        ox = CX0 + (CW - cols * cell) // 2
        oy = CY0 + (CH - rows * cell) // 2
        t1 = (self.frame * 3) & 0xFF
        t2 = (self.frame * 5) & 0xFF
        sin = _SIN
        pal = _PAL
        # Precompute x-terms per frame
        xs = [sin[(x * 9 + t1) & 0xFF] for x in range(cols)]
        for r in range(rows):
            py = oy + r * cell
            s_y = sin[(r * 7 - t2) & 0xFF]
            r_shift = (r * 5 + t1) & 0xFF
            for c in range(cols):
                v = xs[c] + s_y + sin[(c * 6 + r_shift) & 0xFF]
                idx = int((v + 3.0) * 42.5 + t1) & 0xFF
                fb.rect(ox + c * cell, py, cell - 3, cell - 3, pal[idx])

    def _tick_sparks(self):
        fb = self.fb
        fb.rect(CX0, CY0, CW, CH, 0x04060B)
        if self.frame % 32 == 0:
            rx = CX0 + 80 + (_rand() % (CW - 160))
            ry = CY0 + 120 + (_rand() % (CH // 2))
            self._spawn_burst(rx, ry, 34)
        alive = []
        for p in self.particles:
            p[0] += p[2]
            p[1] += p[3]
            p[3] += 0.42  # gravity
            p[2] *= 0.992
            p[5] -= 1
            if p[0] < CX0 + 4:
                p[0] = CX0 + 4
                p[2] = -p[2] * 0.75
            elif p[0] > CX1 - 12:
                p[0] = CX1 - 12
                p[2] = -p[2] * 0.75
            if p[1] > CY1 - 14:
                p[1] = CY1 - 14
                p[3] = -abs(p[3]) * 0.68
                p[2] *= 0.85
            if p[5] > 0:
                alive.append(p)
                sz = max(3, (p[6] * p[5]) // 48)
                px, py = int(p[0]), int(p[1])
                if CX0 <= px < CX1 - sz and CY0 <= py < CY1 - sz:
                    fb.rect(px, py, sz, sz, p[4])
                    # short velocity trail
                    tx, ty = int(px - p[2] * 1.4), int(py - p[3] * 1.4)
                    if CX0 <= tx < CX1 - sz and CY0 <= ty < CY1 - sz:
                        fb.rect(tx, ty, max(2, sz - 2), max(2, sz - 2), (p[4] >> 1) & 0x7F7F7F)
        self.particles = alive
        tw, _ = fb.measure("Tap anywhere for sparks", "sans")
        fb.text("Tap anywhere for sparks", CX0 + (CW - tw) // 2, CY1 - 46, DIM, 1, 0x04060B, "sans")

    def tick(self):
        self.frame += 1
        if self.mode == 0:
            self._tick_cube()
        elif self.mode == 1:
            self._tick_plasma()
        else:
            self._tick_sparks()
        self._fps_n += 1
        now_ms = time.ticks_ms()
        dt = time.ticks_diff(now_ms, self._fps_t0)
        if dt >= 1000:
            self.fps = (self._fps_n * 1000) // dt
            self._fps_n = 0
            self._fps_t0 = now_ms
            lbl = "%2d fps" % self.fps
            tw, _ = self.fb.measure(lbl, "mono")
            self.fb.rrect(W - 32 - tw - 24, 32, tw + 24, 38, 12, CARD)
            self.fb.text(lbl, W - 32 - tw - 12, 37, ACCENT, 1, None, "mono")
        return True
