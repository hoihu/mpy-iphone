# The Fractals app: an explorer for six fractals, computed pixel by pixel in
# @micropython.viper machine code (fractal_kernels.py).
#
#   On the picture   one finger moves it, two zoom and turn it, a finger held
#                    still dives in, a double tap zooms in; a tap on the
#                    readout puts it away
#   The dot          marks c on a fractal's map (where c is the pixel); the
#                    inset shows the Julia set of that c. Drag the dot, or tap
#                    the map to put it elsewhere
#   JULIA            swaps the two: the Julia set large, the map in the inset,
#                    where a finger still moves the dot
#   MORPH            the dot circles on its own (Newton: the method's step
#                    factor a does)
#   COLORS, CYCLE    another palette; the colours run through it
#   HOME             back to the whole picture
#   Volume buttons   the next and the previous fractal
#
# A touch that begins on the picture is the picture's (on_touch keeps it):
# swipes to other panes start above or below it.
#
# While something moves, the picture is drawn in blocks of 2 to 8 pixels,
# whatever fits a frame; left alone it sharpens in bands, first to blocks of
# 2 and then to every pixel of the screen.
APP = {"title": "Fractals", "color": 0x3DDC84}

import array
import cmath
import math
import time

import appkit
import fbdev

try:
    import fractal_kernels as fk
except SyntaxError:  # a MicroPython build without the native emitter
    fk = None

W, H = 750, 1334
FG = 0xE8ECF2
DIM = 0x7A869B
BG = 0x070F0D
CARD = 0x131824
LINE = 0x263044
ACCENT = 0x3DDC84  # viper green
INK = 0x04060B

# The picture: the full width of the screen.
CY0, CW, CH = 212, 750, 1000
# The row of fractals to choose from, and the buttons.
TS, TGAP, TX0, TY0 = 112, 10, 14, 90
BUTTONS = ("JULIA", "MORPH", "COLORS", "CYCLE", "HOME")
BW, BH, BGAP, BX0, BY0 = 136, 56, 10, 15, 1224
# The inset, in the picture's bottom right corner.
IN = 220
IX, IY = CW - IN - 14, CY0 + CH - IN - 14

Q = 1 << 28           # the kernels' fixed point
A_MIN = 16 / Q        # plane units per pixel: as deep as Q28 shows cleanly
A_MAX = 8 / CH
C_MAX = 2.6           # how far the middle of the picture may leave the origin
C_DOT = 2.5           # and the dot: beyond, the Julia sets are dust (and Q28 too small)

LEVELS = (2, 3, 4, 6, 8)   # block sizes of a moving picture
FRAME_US = 36000      # the time a moving picture may take
BAND_US = 22000       # and a band of a sharpening one
PX_US = 0.12          # first guess of the time per pixel

HOLD_MS = 380         # a finger held still this long dives in
SLOP = 12             # a finger within this many pixels is still
TWIST = 0.22          # two fingers turn the picture once turned this far (radians)
DIVE = 1.15           # zoom rate of a dive: twice as deep every 0.6 s
SPIN = 0.3            # radians per second of the morphing dot
EDGE_N = 96           # directions the set's edge is measured in
EDGE_R = 2.6          # as far out as that looks
CYCLE = 140           # palette entries per second
TAP_MS = 350          # two taps within this are a double tap
DOT = 46              # a touch this near the dot takes hold of it


class Family:
    """A fractal: its map (the parameter plane) and its Julia sets."""

    def __init__(self, name, formula, kernel, centre, height, turn, mirror, julia_height, orbit, angle, out=0.02):
        self.name = name
        self.formula = formula
        self.kernel = kernel
        # A view is its middle C and A, the plane's step per pixel to the
        # right; a pixel down is A turned a quarter (mirror: which way). The
        # canvas's height spans `height` plane units, turned by `turn` degrees.
        self.C = centre
        self.A = cmath.rect(height / CH, math.radians(turn))
        self.sig = mirror
        self.JA = cmath.rect(julia_height / CH, math.radians(turn))
        # The morphing dot goes around `orbit`, a point inside the set, `out`
        # outside the set's edge, starting in direction `angle`.
        self.orbit = orbit
        self.angle = angle
        self.out = out
        # f(-z) = f(z): the Julia sets look the same turned half around
        self.even = kernel not in ("cubic", "newton")
        self.edge = None


FAMILIES = (
    Family("Mandelbrot", "z^2 + c", "mandelbrot", complex(-0.75, 0), 3.3, 90, -1, 3.7, 0j, 2.6),
    Family("Burning Ship", "(|x| + i|y|)^2 + c", "ship", complex(-0.45, -0.55), 4.9, 0, 1, 4.6, complex(-0.6, -0.5), 0.5, 0.12),
    Family("Tricorn", "conj(z)^2 + c", "tricorn", complex(-0.25, 0), 4.4, 90, -1, 4.2, 0j, 2.2),
    Family("Celtic", "|Re z^2| + i Im z^2 + c", "celtic", complex(-0.7, 0), 3.8, 90, -1, 4.0, complex(-0.5, 0), 3.14, 0.12),
    Family("Cubic", "z^3 + c", "cubic", 0j, 3.2, 0, -1, 3.4, 0j, 1.0),
    # Newton has no map: its dot is the step factor a, circling 1
    Family("Newton", "z - a (z^3 - 1) / 3z^2", "newton", 0j, 4.2, 90, -1, 0, complex(1, 0), 0.0),
)
NEWTON_R = 0.45

# The first colours are what lies far from the set: kept dark.
PALETTES = (
    ("Ocean", (0x02040A, 0x0A1A40, 0x1560B0, 0x3DDCC4, 0xF2FFF0, 0xFFC94D, 0xFF6A2B, 0x5A1030)),
    ("Ember", (0x050002, 0x2A0500, 0x7A1400, 0xD8400A, 0xFF9A1E, 0xFFE070, 0xFFFFF0, 0x6A3A50)),
    ("Ultra", (0x000210, 0x000764, 0x206BCB, 0xEDFFFF, 0xFFAA00, 0x301000)),
    ("Neon", (0x06000C, 0x1E0040, 0x5A00C8, 0xFF2BD6, 0xFFD0F0, 0x00E5FF, 0x004060, 0x100820)),
    ("Aurora", (0x01060A, 0x052A2E, 0x0B6A5A, 0x3DDC84, 0xE8FFB0, 0xFFE14D, 0x7A4DFF, 0x1A0B3A)),
    ("Ink", (0x000000, 0x14161A, 0x30343C, 0xFFFFFF, 0xB0B8C8, 0x50586A, 0x101216)),
)


def _ramp(stops):
    """A palette of fk.PAL colours through evenly spaced stops and back to the first."""
    n = len(stops)
    size = fk.PAL
    pal = array.array("I", bytes(4 * size))
    for i in range(size):
        f = i * n / size
        k = int(f)
        u = f - k
        u = u * u * (3 - 2 * u)
        a, b = stops[k], stops[(k + 1) % n]
        c = 0
        for sh in (16, 8, 0):
            ca, cb = (a >> sh) & 255, (b >> sh) & 255
            c |= int(ca + (cb - ca) * u) << sh
        pal[i] = c
    return pal


def _zoom_text(z):
    if z < 10:
        return "x%.2f" % z
    if z < 1000:
        return "x%d" % z
    return "x%.1fk" % (z / 1000)


class Main(appkit.App):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.fi = 0
        self.fam = FAMILIES[0]
        self.julia = True
        self.morph = True
        self.cycle = False
        self.nf = 0            # fingers on the glass
        self.grab = None       # what the touch holds: "view", "dot" or None
        if fk is None:
            return
        self.cv = fbdev.FB(None, CW, CH)       # the picture, every pixel
        self.idx = bytearray(CW * CH * 2)      # and its palette positions
        self.lo = {}                           # block size -> (FB, w, h)
        self.lo_idx = bytearray((CW // 2 + 1) * (CH // 2 + 1) * 2)
        self.ins = fbdev.FB(None, IN, IN)
        self.ins_lo = fbdev.FB(None, IN // 2, IN // 2)
        self.ins_idx = bytearray(IN * IN * 2)
        self.thumbs = [fbdev.FB(None, TS, TS) for _ in FAMILIES]
        self.kernels = {}
        # the palette position of each smooth iteration count: steep at
        # first, so the far field has colour, and flatter the deeper it gets
        self.lut = array.array("I", [int(110 * math.sqrt(max(0, i - 3))) for i in range(fk.LUT)])
        self.pi = 0
        self.pal = _ramp(PALETTES[0][1])
        self.shift = 0.0
        self.hud = True
        self.toast = None
        self.toast_until = 0
        self.hint = True       # the first frames shown explain the fingers
        self.anim = None
        self.diving = False
        self.moved = False
        self.multi = False
        self.quick = False
        self.tap_t = -10000
        self.tap_xy = (0, 0)
        self.t_down = 0
        self.down_xy = (0, 0)
        self.cur_w = 0j
        self.a_P = (0j, 0j)
        self.a_A = 0j
        self.turning = False
        self.redraw = False
        self.status = ""
        self.ticks = 0
        self._t = time.ticks_ms()
        self._enter(0, True)
        self.morph = True

    # --- the fractal shown ----------------------------------------------------

    def _kernel(self):
        name = self.fam.kernel
        k = self.kernels.get(name)
        if k is None:
            k = self.kernels[name] = fk.kernel(name)
        return k

    def _enter(self, fi, julia):
        """Show a fractal's map or its Julia set (or Newton) from home."""
        self.fi = fi % len(FAMILIES)
        f = self.fam = FAMILIES[self.fi]
        self.newton = f.kernel == "newton"
        self.julia = julia and not self.newton
        self.morph = False
        self.ang = f.angle
        self.out = 0.0   # the dot's distance beyond its path
        # the dot (Newton: the step factor a)
        self.c = self._c_home()
        # the view not shown: (C, A) of the map or of the Julia set
        self.other = (f.C, f.A) if self.julia else (0j, f.JA)
        self.C, self.A = (0j, f.JA) if self.julia else (f.C, f.A)
        self.cost = PX_US
        self.anim = None
        self.diving = False
        self.toast = None
        self._changed()
        self.ins_dirty = True
        self.ins_ok = False

    def _c_home(self):
        f = self.fam
        return f.orbit if self.newton else f.orbit + cmath.rect(self._path(f.angle), f.angle)

    def _path(self, ang):
        """How far from fam.orbit the morphing dot goes in direction ang: just
        past the first point outside the set."""
        f = self.fam
        e = f.edge
        if e is None:
            if self.newton:
                e = [NEWTON_R]
            else:
                # the kernel draws EDGE_N rays from orbit as one-row pictures
                fn, sm = self._kernel()
                M = 256
                ray = fbdev.FB(None, M, 1)
                idx = self.ins_idx
                raw = []
                for k in range(EDGE_N):
                    d = cmath.rect(EDGE_R / M, 2 * math.pi * k / EDGE_N)
                    fn(0, 0, 0, ray, idx, self.lut, sm, self.pal,
                       [0, 0, M, 1, round(f.orbit.real * Q), round(f.orbit.imag * Q),
                        round(d.real * Q), round(d.imag * Q), 0, 0, 0, 0, 0, 80, 0, 0])
                    i = 1
                    while i < 2 * M and idx[i] == 0xFF:
                        i += 2
                    raw.append((i // 2) * EDGE_R / M + f.out)
                ray.close()
                self.ins_dirty = True
                # round off the steps between one bulb and the next
                e = [(raw[k - 2] + 2 * raw[k - 1] + 3 * raw[k] + 2 * raw[(k + 1) % EDGE_N] + raw[(k + 2) % EDGE_N]) / 9
                     for k in range(EDGE_N)]
            f.edge = e
        t = (ang / (2 * math.pi)) % 1.0 * len(e)
        k = int(t)
        return e[k % len(e)] + (e[(k + 1) % len(e)] - e[k % len(e)]) * (t - k)

    def _home_A(self):
        return self.fam.JA if self.julia else self.fam.A

    def _changed(self):
        """The picture is no longer what is on the screen: draw it again."""
        self.dirty = True
        self.todo = []
        self.complete = False

    def _c_changed(self):
        """The dot moved: the Julia set is another one, wherever it is shown."""
        if self.julia or self.newton:
            self._changed()
        else:
            self.ins_dirty = True

    def _set_c(self, c):
        if not self.newton and abs(c) > C_DOT:
            c *= C_DOT / abs(c)
        if c != self.c:
            f = self.fam
            self.c = c
            self.ang = cmath.phase(c - f.orbit)
            self.out = abs(c - f.orbit) - self._path(self.ang)
            self._c_changed()

    def _maxit(self):
        if self.newton:
            return 56
        z = abs(self._home_A()) / abs(self.A)
        return min(fk.MAXIT, int((72 if self.julia else 100) + 55 * math.log(max(1.0, z), 2)))

    def set_julia(self, on):
        if self.newton or on == self.julia:
            return
        self.julia = on
        self.other, (self.C, self.A) = (self.C, self.A), self.other
        self.anim = None
        self.cost = PX_US
        self._changed()
        self.ins_dirty = True
        self._say("move the dot in the map to reshape" if on else "drag the dot, or tap to place it", 4000)
        self._draw_buttons()

    def set_family(self, fi):
        morph = self.morph
        self._enter(fi, self.julia)   # the same kind of picture of the other fractal
        self.morph = morph
        self._draw_header()
        self._draw_thumbs()
        self._draw_buttons()

    def next_mode(self, delta=1):
        if fk is not None:
            self.set_family(self.fi + delta)

    def set_palette(self, pi):
        self.pi = pi % len(PALETTES)
        self.pal = _ramp(PALETTES[self.pi][1])
        self._render_thumbs()
        self._draw_thumbs()
        self._changed()
        self.ins_dirty = True
        self._say(PALETTES[self.pi][0], 1500)

    def _say(self, text, ms):
        self.toast = text
        self.toast_until = time.ticks_add(time.ticks_ms(), ms)
        self.redraw = True

    # --- rendering ------------------------------------------------------------

    def _draw(self, dst, idx, w, h, B, y0, C, A, fw, fh, julia, c, maxit, shift=None):
        """Rows y0 .. y0 + h of the fw x fh pixel picture with C in its middle
        and A per pixel, in blocks of B pixels (w to a row), into dst and idx.
        Returns the iterations done and the microseconds taken."""
        fn, sm = self._kernel()
        sig = self.fam.sig
        dxr = round(A.real * Q)
        dxi = round(A.imag * Q)
        dyr = -sig * dxi
        dyi = sig * dxr
        o = C + A * complex(B / 2 - fw / 2, sig * (B / 2 - fh / 2))
        stride = dst.stride // 4
        g = [y0 * stride, stride - w, w, h,
             round(o.real * Q) + y0 * B * dyr, round(o.imag * Q) + y0 * B * dyi,
             B * dxr, B * dxi, B * dyr, B * dyi,
             1 if julia else 0, round(c.real * Q), round(c.imag * Q),
             maxit, int(self.shift) if shift is None else shift, y0 * w]
        t0 = time.ticks_us()
        n = fn(0, 0, 0, dst, idx, self.lut, sm, self.pal, g)
        return n, max(1, time.ticks_diff(time.ticks_us(), t0))

    def _lo(self, B):
        lo = self.lo.get(B)
        if lo is None:
            w, h = -(-CW // B), -(-CH // B)
            lo = self.lo[B] = (fbdev.FB(None, w, h), w, h)
        return lo

    def _half(self):
        """True if the picture is its own half-turn: a Julia set of an even
        formula around the origin. Then half of it is computed, half copied."""
        return self.julia and self.fam.even and self.C == 0j

    def _preview(self):
        """The whole picture in one go, in blocks small enough for a frame."""
        B = LEVELS[-1]
        for b in LEVELS:
            if -(-CW // b) * -(-CH // b) * self.cost <= FRAME_US:
                B = b
                break
        fbB, w, h = self._lo(B)
        rows = (h + 1) // 2 if self._half() else h
        t0 = time.ticks_us()
        n, us = self._draw(fbB, self.lo_idx, w, rows, B, 0, self.C, self.A, CW, CH, self.julia, self.c, self._maxit())
        if rows < h:
            fk.mirror32(0, w * h, w * (h // 2), fbB)
            us = time.ticks_diff(time.ticks_us(), t0)
        self.cv.sblit(fbB, 0, 0, w * B, h * B, 0)
        self.cost = us / (w * h)
        self.band_cost = us / (w * rows)
        self.todo = [2, 1] if B > 2 else [1]
        self.shown = fbB
        self.row = 0
        self.rows = 4
        self.complete = False
        self.status = "%d x %d  %d ms  %d Mit/s" % (w, h, (us + 500) // 1000, n // us)

    def _refine(self):
        """One more band of the sharper picture."""
        B = self.todo[0]
        if B == 1:
            dst, idx, w, h = self.cv, self.idx, CW, CH
        else:
            dst, w, h = self._lo(B)
            idx = self.lo_idx
        if self.row == 0:
            self.acc_us = 0
            self.acc_n = 0
            if B > 1:
                dst.sblit(self.shown, 0, 0, w, h, 0)   # what is not sharper yet
        end = (h + 1) // 2 if self._half() else h
        # as many rows as the last band's pace allows, but no sudden leaps: a
        # band that runs into the set's inside costs many times the one before
        rows = int(BAND_US / (w * self.band_cost))
        rows = max(2, min(rows, self.rows * 2, end - self.row))
        t0 = time.ticks_us()
        n, us = self._draw(dst, idx, w, rows, B, self.row, self.C, self.A, CW, CH, self.julia, self.c, self._maxit())
        self.band_cost = us / (w * rows)
        if end < h:
            a = self.row * w
            k = (min(self.row + rows, h // 2) - self.row) * w
            fk.mirror32(a, w * h - a, k, dst)
            if B == 1:
                fk.mirror16(a, w * h - a, k, idx)
            us = time.ticks_diff(time.ticks_us(), t0)
        self.rows = rows
        self.row += rows
        self.acc_us += us
        self.acc_n += n
        if B > 1:
            self.cv.sblit(dst, 0, 0, w * B, h * B, 0)
        if self.row < end:
            self.status = "%d x %d  %d%%" % (w, h, self.row * 100 // end)
            return
        self.status = "%d x %d  %.2f s  %d Mit/s" % (w, h, self.acc_us / 1e6, self.acc_n // self.acc_us)
        self.todo.pop(0)
        self.row = 0
        self.rows = 4
        if not self.todo:
            self.complete = True

    def _map_A(self):
        return self.fam.A * (CH * 0.86 / IN)

    def _inset(self, fast):
        """The inset: the map beside a Julia set, the dot's Julia set beside
        the map (fast: in blocks of 2)."""
        f = self.fam
        self.ins_dirty = False
        if self.newton:
            return
        if self.julia:
            C, A, c = f.C, self._map_A(), 0j
        else:
            C, A, c = 0j, f.JA * (CH / IN), self.c
        B = 2 if fast else 1
        dst = self.ins_lo if fast else self.ins
        n = IN // B
        if self.julia or not f.even:
            self._draw(dst, self.ins_idx, n, n, B, 0, C, A, IN, IN, not self.julia, c, 64)
        else:
            # a Julia set around the origin: half of it, and that turned around
            self._draw(dst, self.ins_idx, n, n // 2, B, 0, C, A, IN, IN, True, c, 64)
            fk.mirror32(0, n * n, n * n // 2, dst)
            fk.mirror16(0, n * n, n * n // 2, self.ins_idx)
        if fast:
            self.ins.sblit(dst, 0, 0, IN, IN, 0)
        self.ins_ok = not fast

    def _render_thumbs(self):
        fam = self.fam
        for i, f in enumerate(FAMILIES):
            self.fam = f
            self._draw(self.thumbs[i], self.lo_idx, TS, TS, 1, 0, f.C, f.A * (CH * 0.8 / TS), TS, TS, False, f.orbit, 56, 0)
        self.fam = fam

    # --- the shell ------------------------------------------------------------

    def open(self):
        self.draw_chrome()

    def close(self):
        """Unloaded: the buffers go back at once."""
        if fk is None:
            return
        bufs = [self.cv, self.ins, self.ins_lo] + self.thumbs + [lo[0] for lo in self.lo.values()]
        self.lo = {}
        for b in bufs:
            b.close()

    def on_touch(self, touch):
        return self.set_touch(touch.points)

    def on_button(self, name, kind):
        if kind == "press" and name in ("vol_up", "vol_down"):
            self.next_mode(1 if name == "vol_up" else -1)
            return True
        return False

    # --- chrome ---------------------------------------------------------------

    def draw_chrome(self):
        fb = self.fb
        fb.fill(BG)
        fb.rect(0, CY0, CW, CH, INK)
        if fk is None:
            fb.text("Fractals", 24, 18, FG, 1, None, "sans_lg")
            msg = "This MicroPython has no native emitter"
            tw, _ = fb.measure(msg, "sans")
            fb.text(msg, (W - tw) // 2, CY0 + CH // 2 - 12, DIM, 1, None, "sans")
            return
        self._render_thumbs()
        self._draw_header()
        self._draw_thumbs()
        self._draw_buttons()

    def _draw_header(self):
        fb = self.fb
        fb.rect(0, 0, W, TY0 - 6, BG)
        x = fb.text(self.fam.name, 24, 18, FG, 1, None, "sans_lg")
        fb.text(self.fam.formula, x + 22, 33, DIM, 1, None, "sans")

    def _draw_thumbs(self):
        fb = self.fb
        fb.rect(0, TY0 - 6, W, TS + 12, BG)
        for i in range(len(FAMILIES)):
            x = TX0 + i * (TS + TGAP)
            if i == self.fi:
                fb.rrect(x - 4, TY0 - 4, TS + 8, TS + 8, 8, ACCENT)
                fb.blit(self.thumbs[i], x, TY0)
            else:
                fb.rrect(x - 2, TY0 - 2, TS + 4, TS + 4, 6, LINE)
                fb.blit(self.thumbs[i], x, TY0)
                fb.blend(x, TY0, TS, TS, BG, 110)

    def _draw_buttons(self):
        fb = self.fb
        fb.rect(0, BY0 - 4, W, BH + 8, BG)
        lit = (self.julia, self.morph, False, self.cycle, False)
        for i, name in enumerate(BUTTONS):
            x = BX0 + i * (BW + BGAP)
            on = lit[i]
            off = i == 0 and self.newton   # Newton has no Julia sets
            fb.rrect(x, BY0, BW, BH, 16, ACCENT if on else LINE)
            fb.rrect(x + 2, BY0 + 2, BW - 4, BH - 4, 14, 0x123A2A if on else CARD)
            tw, th = fb.measure(name, "sans")
            fb.text(name, x + (BW - tw) // 2, BY0 + (BH - th) // 2, LINE if off else FG if on else DIM, 1, None, "sans")

    def _pill(self, lines, x, y, font="mono"):
        """Lines of text on a dark translucent plate; (x, y) its top left."""
        fb = self.fb
        tw = 0
        for s in lines:
            w, th = fb.measure(s, font)
            tw = max(tw, w)
        fb.blend(x, y, tw + 24, len(lines) * (th + 4) + 12, INK, 170)
        for i, s in enumerate(lines):
            fb.text(s, x + 12, y + 8 + i * (th + 4), FG if i == 0 else DIM, 1, None, font)

    def _dot_xy(self):
        """Where the dot is on the screen: on the map, large or inset."""
        f = self.fam
        if self.julia:
            w = (self.c - f.C) / self._map_A()
            return IX + IN // 2 + int(w.real), IY + IN // 2 + int(f.sig * w.imag)
        w = (self.c - self.C) / self.A
        if abs(w) > 4 * CH:
            return -100, -100
        return CW // 2 + int(w.real), CY0 + CH // 2 + int(f.sig * w.imag)

    def _compose(self):
        """The pane's picture area: the fractal and what lies on top of it."""
        fb = self.fb
        fb.blit(self.cv, 0, CY0)
        if not self.newton:
            held = self.grab == "dot"
            x, y = self._dot_xy()
            if not self.julia and CY0 + 16 <= y < CY0 + CH - 16 and 16 <= x < CW - 16:
                fb.ring(x, y, 17, 7, INK, 140)
                fb.ring(x, y, 15, 3, ACCENT if held else 0xFFFFFF)
            fb.rect(IX - 3, IY - 3, IN + 6, IN + 6, INK)
            fb.blit(self.ins, IX, IY)
            fb.frame(IX - 3, IY - 3, IN + 6, IN + 6, ACCENT if held and self.julia else FG, 2)
            if self.julia and IX + 8 <= x < IX + IN - 8 and IY + 8 <= y < IY + IN - 8:
                fb.ring(x, y, 9, 4, INK)
                fb.ring(x, y, 8, 2, ACCENT if held else 0xFFFFFF)
        if self.hud:
            z = abs(self._home_A()) / abs(self.A)
            lines = ["%s  %d it" % (_zoom_text(z), self._maxit()), self.status]
            lines.append("%s %+.4f %+.4fi" % ("a" if self.newton else "c", self.c.real, self.c.imag))
            self._pill(lines, 12, CY0 + 12)
        if self.toast:
            self._pill([self.toast], 12, CY0 + CH - 62, "sans")

    # --- touch ----------------------------------------------------------------

    def _w(self, p):
        """A screen point as the view's complex pixel offset from its middle."""
        return complex(p[0] - CW / 2, self.fam.sig * (p[1] - CY0 - CH / 2))

    def _in_inset(self, x, y):
        return not self.newton and IX - 10 <= x < IX + IN + 10 and IY - 10 <= y < IY + IN + 10

    def _anchor(self, pts):
        """Take hold of the plane's points now under the (first two) fingers."""
        w = [self._w(p) for p in pts[:2]]
        self.a_P = [self.C + self.A * v for v in w]
        self.a_A = self.A
        self.turning = False
        self.cur_w = w[0]

    def _limit(self, A):
        """Set the view's step per pixel, kept within what can be shown."""
        k = abs(A)
        if k < A_MIN:
            A *= A_MIN / k
            if not self.toast:
                self._say("as deep as 64-bit fixed point goes", 1500)
        elif k > A_MAX:
            A *= A_MAX / k
        self.A = A
        return A

    def _keep_near(self):
        k = abs(self.C)
        if k > C_MAX:
            self.C *= C_MAX / k

    def _drag(self, pts):
        if len(pts) == 1:
            w = self._w(pts[0])
            self.cur_w = w
            if not self.moved:
                dx, dy = pts[0][0] - self.down_xy[0], pts[0][1] - self.down_xy[1]
                if dx * dx + dy * dy < SLOP * SLOP:
                    return
                self.moved = True
                if not self.diving:
                    self._anchor(pts)   # from here on, without a jump
                    return
            self.C = self.a_P[0] - self.A * w
        else:
            w1, w2 = self._w(pts[0]), self._w(pts[1])
            d = w1 - w2
            if abs(d) < 24:
                return
            self.moved = True
            # the view that keeps both points under their fingers
            A = (self.a_P[0] - self.a_P[1]) / d
            if not self.turning:
                # until the fingers have clearly turned, they only zoom
                if abs(cmath.phase(A / self.a_A)) > TWIST:
                    self._anchor(pts)
                    self.turning = True
                    return
                A = self.a_A * (abs(A) / abs(self.a_A))
            A = self._limit(A)
            self.C = (self.a_P[0] + self.a_P[1]) / 2 - A * (w1 + w2) / 2
        self._keep_near()
        self._changed()

    def _drag_dot(self, p):
        """The dot goes where the finger is: on the large map, or the inset's."""
        f = self.fam
        if self.julia:
            x = min(max(p[0], IX), IX + IN - 1) - IX - IN // 2
            y = min(max(p[1], IY), IY + IN - 1) - IY - IN // 2
            self._set_c(f.C + self._map_A() * complex(x, f.sig * y))
        else:
            self._set_c(self.C + self.A * self._w((p[0], min(max(p[1], CY0), CY0 + CH - 1))))
        self.redraw = True

    def set_touch(self, points):
        """The fingers now on the glass, {slot: [x, y]}. Returns True while
        the touch belongs to the picture: it began there, and so do the
        gestures the shell reads from it."""
        if fk is None:
            return False
        was = self.grab is not None
        pts = [(points[k][0], points[k][1]) for k in sorted(points)]
        n = len(pts)
        now = time.ticks_ms()
        if n and not self.nf:
            x, y = pts[0]
            self.grab = None
            if x is not None and y is not None and CY0 <= y < CY0 + CH:
                self.grab = "view"
                if self.julia:
                    if self._in_inset(x, y):
                        self.grab = "dot"
                elif not self.newton and not self._in_inset(x, y):
                    dx, dy = self._dot_xy()
                    if (x - dx) * (x - dx) + (y - dy) * (y - dy) < DOT * DOT:
                        self.grab = "dot"
                self.anim = None
            self.t_down = now
            self.down_xy = (x, y)
            self.moved = False
            self.multi = False
            self.diving = False
            self.redraw = True
        if n and self.grab == "view":
            if n != self.nf:
                self._anchor(pts)
                if n > 1:
                    self.multi = True
                    self.diving = False
            else:
                self._drag(pts)
        elif n and self.grab == "dot":
            dx, dy = pts[0][0] - self.down_xy[0], pts[0][1] - self.down_xy[1]
            if self.julia or self.moved or dx * dx + dy * dy >= SLOP * SLOP:
                self.moved = True
                self._drag_dot(pts[0])
        elif not n:
            self.quick = was and not self.moved and not self.multi and time.ticks_diff(now, self.t_down) < TAP_MS
            if self.grab == "dot" and not self.julia:
                self.ins_dirty = True   # its Julia set once more, sharp
            self.grab = None
            self.diving = False
            self.redraw = True
        self.nf = n
        return was or self.grab is not None

    def on_tap(self, x, y):
        if x is None or y is None or fk is None:
            return
        if CY0 <= y < CY0 + CH:
            if not self.quick:
                return   # the end of a drag, a dive or two fingers
            self.quick = False
            if self._in_inset(x, y):
                self.set_julia(not self.julia)
                return
            now = time.ticks_ms()
            dx, dy = x - self.tap_xy[0], y - self.tap_xy[1]
            if time.ticks_diff(now, self.tap_t) < TAP_MS and dx * dx + dy * dy < 80 * 80:
                # a double tap: three times closer, around the point tapped
                self.tap_t = now - 10000
                w = self._w((x, y))
                self._animate(self.C + self.A * w, self.A / 3, w, 350)
                return
            self.tap_t = now
            self.tap_xy = (x, y)
            if x < 440 and y < CY0 + 130:
                self.hud = not self.hud     # a tap on the readout puts it away
            elif not self.julia and not self.newton:
                self._set_c(self.C + self.A * self._w((x, y)))
            self.redraw = True
            return
        if TY0 - 8 <= y < TY0 + TS + 8:
            i = (x - TX0 + TGAP // 2) // (TS + TGAP)
            if 0 <= i < len(FAMILIES) and i != self.fi:
                self.set_family(i)
            return
        if BY0 - 10 <= y < BY0 + BH + 10:
            i = (x - BX0 + BGAP // 2) // (BW + BGAP)
            if i == 0:
                self.set_julia(not self.julia)
            elif i == 1:
                self.morph = not self.morph
                if not self.morph and not self.julia:
                    self.ins_dirty = True   # the last one once more, sharp
            elif i == 2:
                self.set_palette(self.pi + 1)
            elif i == 3:
                self.cycle = not self.cycle
            elif i == 4:
                self.go_home()
            if 0 <= i < len(BUTTONS):
                self._draw_buttons()
                self.redraw = True

    def go_home(self):
        f = self.fam
        C, A = (0j, f.JA) if self.julia else (f.C, f.A)
        if abs(self.A - A) < 1e-9 * abs(A) and abs(self.C - C) < 1e-9:
            # already there: the dot goes home as well
            self._set_c(self._c_home())
            return
        d = self.A - A
        if abs(d) > 1e-3 * abs(self.A):
            # the screen point both views agree on: zoom and turn around it
            w = (C - self.C) / d
            turns = abs(math.log(abs(A) / abs(self.A), 2))
            self._animate(self.C + self.A * w, A, w, int(450 + 70 * turns))
        else:
            self.anim = (time.ticks_ms(), 400, self.C, C, None, None)

    def _animate(self, P, A, w, ms):
        """Glide to the view with A per pixel that has plane point P at w."""
        self.anim = (time.ticks_ms(), ms, self.A, A, P, w)

    def leave(self):
        self.nf = 0
        self.grab = None
        if fk is not None:
            self.diving = False

    # --- frames ---------------------------------------------------------------

    def _resting(self):
        """True while a finger on the picture keeps it from sharpening."""
        return self.nf and self.grab == "view"

    def busy(self):
        """True while the next frame should follow at once."""
        if fk is None:
            return False
        if self.dirty or self.ins_dirty or self.anim or self.diving or self.redraw or self.morph:
            return True
        if self.cycle and self.complete:
            return True
        return bool(self.todo) and not self._resting()

    def wait_ms(self):
        """How long the shell may sleep, counted from this frame's start."""
        if self.busy():
            return 16      # the next frame at once, 60 a second at most
        if self._resting():
            return 30      # to notice a finger held still
        if fk is not None and self.toast:
            return max(1, min(1000, time.ticks_diff(self.toast_until, time.ticks_ms())))
        return 1000

    def tick(self):
        """Advance and draw; True if the pane changed."""
        if fk is None:
            return False
        now = time.ticks_ms()
        dt = min(100, time.ticks_diff(now, self._t)) / 1000
        self._t = now
        self.ticks += 1
        if self.hint and self.ticks == 2:
            # shown for the first time (the frame before was the app starting)
            self.hint = False
            self._say("drag, pinch and twist - hold to dive in", 6000)
        if self.toast and time.ticks_diff(now, self.toast_until) >= 0:
            self.toast = None
            self.redraw = True
        if self.anim:
            t0, ms, a, b, P, w = self.anim
            u = min(1.0, time.ticks_diff(now, t0) / ms)
            e = u * u * (3 - 2 * u)
            if P is None:
                self.C = a + (b - a) * e
            else:
                self.A = a * cmath.exp(cmath.log(b / a) * e)
                self.C = P - self.A * w
            if u >= 1.0:
                self.anim = None
                self._keep_near()
            self._changed()
        if (self.grab == "view" and self.nf == 1 and not self.moved and not self.diving
                and time.ticks_diff(now, self.t_down) >= HOLD_MS):
            self.diving = True
        if self.diving:
            A = self._limit(self.A * math.exp(-DIVE * dt))
            self.C = self.a_P[0] - A * self.cur_w
            self._keep_near()
            self._changed()
        if self.morph and self.grab != "dot":
            # the dot goes around, and finds back to its path
            self.ang += SPIN * dt
            self.out -= self.out * min(1.0, dt / 2.5)
            self.c = self.fam.orbit + cmath.rect(self._path(self.ang) + self.out, self.ang)
            self._c_changed()
        shifted = self.cycle and (self.dirty or self.complete)
        if shifted:
            self.shift = (self.shift + CYCLE * dt) % fk.PAL
        drawn = self.redraw
        self.redraw = False
        if self.dirty:
            self.dirty = False
            self._preview()
            drawn = True
        elif self.todo and not self._resting():
            self._refine()
            drawn = True
        elif self.cycle and self.complete:
            fk.recolor(0, 0, 0, self.cv, self.idx, self.pal, 0, CW, CH, int(self.shift))
            drawn = True
        if self.ins_dirty:
            # a moving dot's Julia set in blocks while the map takes its time
            self._inset(not self.julia and not self.complete and (self.morph or self.grab == "dot"))
            drawn = True
        elif shifted and self.ins_ok:
            fk.recolor(0, 0, 0, self.ins, self.ins_idx, self.pal, 0, IN, IN, int(self.shift))
        if drawn:
            self._compose()
        return drawn
