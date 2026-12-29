# The Fractals app: six fractals and their Julia sets over the whole display,
# to fly into.
#
#   One finger       moves the picture; held still, it dives in there, and
#                    follows the finger to wherever it goes next
#   Two fingers      zoom and turn it; held still, they back out
#   A double tap     zooms in
#   A tap            shows the controls, or puts them away (they go by
#                    themselves after a while)
#   The dot          marks c on a fractal's map (where c is the pixel); the
#                    inset shows the Julia set of that c. Drag the dot
#   Julia / Map      swaps the two: the Julia set large, the map in the inset,
#                    where a finger still moves the dot
#   Morph            the dot circles on its own (Newton: the method's step
#                    factor a does)
#   Colours, Cycle   another palette; the colours drift through it, slowly
#   Whole            back to the whole picture
#   Volume buttons   the next and the previous fractal
#
# A touch that begins on the picture is the picture's. Swipes to other panes
# start at a side of the glass, at its top or bottom, or on the controls.
#
# The picture is not made here: src/ is a program in C that does it, on both
# CPUs (see there). This file asks it for a frame, puts the controls on top
# and knows where in the plane the picture is: exactly, however deep. The
# middle is a pair of whole numbers in units of 2**-FRAC, and an offset from
# it is a plain float times the scale.
import cmath
import math
import os
import select
import struct
import time

import appkit
import fbdev

W, H = 750, 1334
FG = 0xF2F6FC
DIM = 0xA9B6CC
OFF = 0x5F6C84
ACCENT = 0x3DDC84
RED = 0xFF5A5F

HERE = __file__.rsplit("/", 1)[0]
ENGINE = (HERE + "/bin/fractal", "/out/fractals/fractal")    # (the second: tools/sim.sh)
RUN = "/run/fractals"
ASK = "<8I7d2i144s144s24h"
SAY = "<4I4f"
MAGIC = 0x54435246
FRAME, SMALL, PALETTE, PAUSE, END = 0, 1, 2, 3, 4
SLOT = 256 * 256 * 4                    # bytes of a small picture's place

FRAC = 1088                             # bits after the point
K_MIN = 1e-285                          # plane units per pixel: as deep as those bits go
K_MIN_NEWTON = 4e-14                    # Newton's stays with plain doubles
K_MAX = 8 / H
C_MAX = 2.6                             # how far the middle may leave the origin
C_DOT = 2.5                             # and the dot: beyond, Julia sets are dust

BUDGET = 9.0                            # ms the engine may take for a moving picture
HOLD_MS = 380                           # a finger held still this long dives in
HOLD2_MS = 600                          # and two back out
SLOP = 12                               # a finger within this many pixels is still
TWIST = 0.22                            # two fingers turn the picture once turned this far (radians)
DIVE = 0.55                             # rate of a dive: twice as deep every 1.3 s
DIVE_EASE = 1.2                         # seconds until it goes that fast
SPIN = 0.3                              # radians per second of the morphing dot
CYCLE_S = 150                           # seconds for the colours to go once round
CYCLE_EASE = 2.5                        # seconds to get going, and to come to rest
TAP_MS = 320                            # two taps within this are a double tap
DOT = 48                                # a touch this near the dot takes hold of it
UI_MS = 6000                            # the controls stay this long after the last touch on them
EDGE_X, EDGE_TOP, EDGE_BOTTOM = 26, 60, 46      # touches from there on are the shell's

# The controls
BAR = (24, 34, 702, 104, 30)            # the readout: x, y, w, h, corner
DOCK = (24, 1022, 702, 244, 34)
TS, TX0, TGAP, TY0 = 98, 44, 14, 1040   # the row of fractals
BUTTONS = ("Julia", "Morph", "Colours", "Cycle", "Whole")
BX0, BW, BY0, BH = 34, 136, 1154, 104
IN = 208                                # the inset
IX, IY = W - 24 - IN, 1022 - 20 - IN


# --- numbers -------------------------------------------------------------------

def fix(d):
    """A float in units of 2**-FRAC, exactly."""
    m, e = math.frexp(d)
    n = int(m * 9007199254740992.0)
    e += FRAC - 53
    if e >= 0:
        return n << e
    return n >> -e if n >= 0 else -(-n >> -e)


def flt(n):
    """And back, rounded; for tiny ones as well."""
    neg = n < 0
    if neg:
        n = -n
    e = -FRAC
    for s in (512, 256, 128, 64, 32):
        if n >> (s + 64):
            n >>= s
            e += s
    d = math.ldexp(float(n), e)
    return -d if neg else d


class View:
    """Where a picture is: its middle (x, y), its scale k (plane units per
    pixel) and u, the direction of the picture's right in the plane."""

    def __init__(self, c, k, u):
        self.x, self.y, self.k, self.u = fix(c.real), fix(c.imag), k, u

    def copy(self):
        v = View(0j, self.k, self.u)
        v.x, v.y = self.x, self.y
        return v

    def point(self, w):
        """The plane's point at w, a complex pixel offset from the middle."""
        d = self.u * w
        return self.x + fix(d.real * self.k), self.y + fix(d.imag * self.k)

    def hold(self, p, w):
        """Move so that the plane's point p is at w."""
        d = self.u * w
        self.x = p[0] - fix(d.real * self.k)
        self.y = p[1] - fix(d.imag * self.k)

    def where(self, x, y):
        """The pixel offset of a point; far away it is just large."""
        d = complex(flt(x - self.x), flt(y - self.y))
        if abs(d.real) + abs(d.imag) > 1e6 * self.k:
            return 1e6 + 0j
        return complex(d.real / self.k, d.imag / self.k) / self.u

    def centre(self):
        return complex(flt(self.x), flt(self.y))


# --- the fractals ----------------------------------------------------------------

class Family:
    """A fractal: its map (the parameter plane) and its Julia sets."""

    def __init__(self, name, formula, centre, height, turn, mirror, julia_height, orbit, angle, edge=None):
        self.name = name
        self.formula = formula
        self.c = centre
        # the display's height spans `height` plane units, turned by `turn` degrees
        self.k = height / H
        self.jk = julia_height / H
        self.u = cmath.rect(1, math.radians(turn))
        self.sig = mirror       # which way down the display is, a quarter turn from u
        # The morphing dot goes around `orbit`, a point inside the set, just
        # outside the set's edge, starting in direction `angle`. edge: how far
        # that is in 96 directions, in hundredths.
        self.orbit = orbit
        self.angle = angle
        self.edge = [int(edge[i:i + 2], 16) / 100 for i in range(0, len(edge), 2)] if edge else [0.45]

    def path(self, ang):
        """How far from orbit the morphing dot goes in direction ang."""
        e = self.edge
        t = (ang / (2 * math.pi)) % 1.0 * len(e)
        k = int(t) % len(e)
        return e[k] + (e[(k + 1) % len(e)] - e[k]) * (t - int(t))


FAMILIES = (
    Family("Mandelbrot", "z^2 + c", complex(-0.7, 0), 4.25, 90, -1, 3.9, 0j, 2.6,
           "1f20222527292c2e2f3133353636373a3c3e3e3e3f4142434346484b4a4948494a4b4d4e4d4d4d4e4f4f4f4f4f4e5862"
           "6d62584e4f4f4f4f4f4e4d4d4d4e4d4b4a4948494a4b4846434342413f3e3e3e3c3a3736363533312f2e2c2927252220"),
    Family("Burning Ship", "(|x| + i|y|)^2 + c", complex(-0.45, -0.55), 5.6, 0, 1, 5.4, complex(-0.6, -0.5), 0.5,
           "6b69676767686a6e7681898e8c8375675c544f4b4846454546464748494b4c4d4e505154575b61676b6b665d53494239"
           "3d373634322f2e2c2b2929272625242526272727272727272727282a2b2d3135393d4249546271808b92918a817a746f"),
    Family("Tricorn", "conj(z)^2 + c", complex(-0.25, 0), 5.2, 90, -1, 4.6, 0j, 2.2,
           "1b1c1c1c1d1e1e1f2122242629344c6b796b4c3429262422211f1e1e1d1c1c1c1b1c1c1c1d1e1e1f2122242629344c6b"
           "796b4c3429262422211f1e1e1d1c1c1c1b1c1c1c1d1e1e1f2122242629344c6b796b4c3429262422211f1e1e1d1c1c1c"),
    Family("Celtic", "|Re z^2| + i Im z^2 + c", complex(-0.7, 0), 4.4, 90, -1, 4.4, complex(-0.5, 0), 3.14,
           "5d5d5c5954504c49474544434343434445484b4f54595e646d767b786f61554b433d3733302e2c2b2b2a2f3a4c576164"
           "696461574c3a2f2a2b2b2c2e3033373d434b55616f787b766d645e59544f4b48454443434343444547494c5054595c5d"),
    Family("Cubic", "z^3 + c", 0j, 4.0, 0, -1, 4.2, 0j, 1.0,
           "2e3033373a3d4042444545484a4d4d4e4e505050505053565a565350505050504e4e4d4d4a4845454442403d3a373330"
           "2e3033373a3d4042444545484a4d4d4e4e505050505053565a565350505050504e4e4d4d4a4845454442403d3a373330"),
    # Newton has no map: its dot is the step factor a, circling 1
    Family("Newton", "z - a (z^3 - 1) / 3z^2", 0j, 5.2, 90, -1, 0, complex(1, 0), 0.0),
)
NEWTON = 5

# The first colours are what lies far from the set: kept dark.
PALETTES = (
    ("Ocean", (0x02040A, 0x0A1A40, 0x1560B0, 0x3DDCC4, 0xF2FFF0, 0xFFC94D, 0xFF6A2B, 0x5A1030)),
    ("Ember", (0x050002, 0x2A0500, 0x7A1400, 0xD8400A, 0xFF9A1E, 0xFFE070, 0xFFFFF0, 0x6A3A50)),
    ("Ultra", (0x000210, 0x000764, 0x206BCB, 0xEDFFFF, 0xFFAA00, 0x301000)),
    ("Neon", (0x06000C, 0x1E0040, 0x5A00C8, 0xFF2BD6, 0xFFD0F0, 0x00E5FF, 0x004060, 0x100820)),
    ("Aurora", (0x01060A, 0x052A2E, 0x0B6A5A, 0x3DDC84, 0xE8FFB0, 0xFFE14D, 0x7A4DFF, 0x1A0B3A)),
    ("Dusk", (0x05030C, 0x1C1238, 0x54306E, 0xB0568A, 0xF2A07E, 0xFFE6C0, 0x7FA6B8, 0x1C2C48)),
    ("Ink", (0x000000, 0x14161A, 0x30343C, 0xFFFFFF, 0xB0B8C8, 0x50586A, 0x101216)),
)


def zoom_text(z):
    if z < 10:
        return "x%.1f" % z
    if z < 1e4:
        return "x%d" % z
    for unit, name in ((1e6, "k"), (1e9, "M")):
        if z < unit:
            z /= unit / 1000
            return ("x%.1f%s" if z < 100 else "x%d%s") % (z, name)
    e = int(math.log(z) / math.log(10) + 1e-9)
    m = z / math.pow(10, e)
    if m >= 9.95:
        m, e = 1.0, e + 1
    return "x%.1f E%d" % (m, e)


def ease(u):
    return u * u * (3 - 2 * u)


# --- the engine --------------------------------------------------------------------

class Engine:
    """The program that makes the pictures, and the talk with it."""

    def __init__(self):
        self.why = ""
        self.ask_f = self.say_f = self.pic = self.small = None
        self.buf = bytearray(struct.calcsize(SAY))
        for p in ENGINE:
            try:
                os.stat(p)
                break
            except OSError:
                pass
        else:
            self.why = "its engine is not installed"
            return
        # the FIFOs are opened both ways, so that neither side waits for the other here
        os.system("mkdir -p %s && rm -f %s/* && mkfifo -m 600 %s/ask %s/say" % (RUN, RUN, RUN, RUN))
        self.say_f = open(RUN + "/say", "r+b")
        self.ask_f = open(RUN + "/ask", "r+b")
        self.poll = select.poll()
        self.poll.register(self.say_f, select.POLLIN)
        # it must not outlive the app: END, or `ask` without a writer, ends it
        os.system("%s --serve %s %d %d >%s/log 2>&1 </dev/null &" % (p, RUN, W, H, RUN))

    @property
    def ok(self):
        return self.ask_f is not None

    def ask(self, cmd, fi=0, julia=False, moving=False, shift=0, slot=0, size=0, view=None, sig=1.0, c=0j, zoom=1.0,
            glass=(), stops=None):
        """Returns what it says (a tuple, SAY), or None."""
        if not self.ask_f:
            return None
        if view:
            x, y, a = view.x, view.y, (view.u.real * view.k, view.u.imag * view.k)
        else:
            x, y, a = 0, 0, (1.0, 0.0)
        if stops:
            xs = b"".join([struct.pack("<Q", s) for s in stops])
            xs += bytes(144 - len(xs))
        else:
            xs = abs(x).to_bytes(144, "little")
        g = [int(v) for r in glass for v in r]
        self.ask_f.write(struct.pack(ASK, MAGIC, cmd, fi, julia, moving, shift, slot, size, a[0], a[1], sig,
                                     c.real, c.imag, zoom, BUDGET, x < 0, y < 0, xs, abs(y).to_bytes(144, "little"),
                                     *(g + [0] * (24 - len(g)))))
        if cmd == END:
            return None
        if not self.poll.poll(5000):
            self.fail()
            return None
        self.say_f.readinto(self.buf)
        s = struct.unpack(SAY, self.buf)
        if s[0] != MAGIC:
            self.fail()
            return None
        return s

    def fail(self):
        self.why = "its engine stopped"
        try:
            with open(RUN + "/log") as f:
                print("fractals:", f.read()[-600:])
        except OSError:
            pass
        self.end()

    def picture(self, fb):
        if self.pic is None:
            self.pic = open(RUN + "/picture", "rb")
        self.pic.seek(0)
        self.pic.readinto(fb)

    def small_one(self, slot, fb):
        if self.small is None:
            self.small = open(RUN + "/small", "rb")
        self.small.seek(slot * SLOT)
        self.small.readinto(fb)

    def end(self):
        if self.ask_f:
            try:
                self.ask(END)
            except OSError:
                pass
        for f in (self.pic, self.small, self.ask_f, self.say_f):
            if f:
                f.close()
        self.pic = self.small = self.ask_f = self.say_f = None


# --- the app -------------------------------------------------------------------------

class Main(appkit.App):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.engine = None
        self.ins = fbdev.FB(None, IN, IN)
        self.thumbs = [fbdev.FB(None, TS, TS) for _ in FAMILIES]
        self.fi = 0
        self.fam = FAMILIES[0]
        self.julia = False
        self.morph = False
        self.cycle = False
        self.flow = 0.0         # how fast the colours drift now, 0 to 1
        self.shift = 0.0        # and where they are, of 65536
        self.pi = 0
        self.fading = 0         # ticks_ms until which one palette becomes the next, or 0
        self.nf = 0             # fingers on the glass
        self.grab = None        # what the touch holds: "view", "dot" or None
        self.anim = None
        self.diving = 0         # 1 in, -1 out
        self.moved = self.multi = self.quick = self.turning = False
        self.t_down = self.t_land = 0
        self.down_xy = (0, 0)
        self.down_pts = []
        self.tap = None         # a tap that may become a double one: (ticks_ms, x, y)
        self.held_p = []
        self.held_k = 0.0
        self.held_u = 1 + 0j
        self.cur_w = 0j
        self.toast = None
        self.toast_until = 0
        self.ui = 1.0           # the controls: 0 away, 1 there
        self.ui_want = True
        self.ui_until = 0       # ticks_ms when they go, 0: not by themselves
        self.hint = True        # the first time, a word about the fingers
        self.redraw = True      # something on top of the picture changed
        self.more = True        # the engine is not done with it
        self.said = None
        self.pace = 0.0         # how far a dive has got to its full speed
        self._t = time.ticks_ms()
        self._family(0, False)

    # --- the fractal shown ----------------------------------------------------------

    def _home(self, julia):
        f = self.fam
        return View(0j, f.jk, f.u) if julia else View(f.c, f.k, f.u)

    def _family(self, fi, julia):
        """Show a fractal's map or its Julia set (or Newton) from home."""
        self.fi = fi % len(FAMILIES)
        f = self.fam = FAMILIES[self.fi]
        self.newton = self.fi == NEWTON
        self.julia = julia and not self.newton
        self.ang = f.angle
        self.out = 0.0          # the dot's distance beyond its path
        self.c = complex(1, 0) if self.newton else f.orbit + cmath.rect(f.path(f.angle), f.angle)
        self.view = self._home(self.julia)
        self.other = self._home(not self.julia)     # the view not shown
        self.anim = None
        self.diving = 0
        self.ins_dirty = True
        self.redraw = True

    def _zoom(self):
        f = self.fam
        return (f.jk if self.julia else f.k) / self.view.k

    def _set_c(self, c):
        if abs(c) > C_DOT and not self.newton:
            c *= C_DOT / abs(c)
        if c != self.c:
            f = self.fam
            self.c = c
            self.ang = cmath.phase(c - f.orbit)
            self.out = abs(c - f.orbit) - f.path(self.ang)
            self.redraw = True
            if not self.julia:
                self.ins_dirty = True       # (beside a Julia set it is the map, which stays)

    def set_family(self, fi):
        self._family(fi, self.julia)
        self._say(self.fam.name, 1200)

    def set_julia(self, on):
        if self.newton or on == self.julia:
            return
        if on:
            # the dot is out of sight on a map moved elsewhere: c is what one looks at
            x, y = self._dot_xy()
            if not (0 <= x < W and 0 <= y < H):
                self._set_c(self.view.centre())
        self.julia = on
        self.view, self.other = self.other, self.view
        self.anim = None
        self.ins_dirty = self.redraw = True

    def set_palette(self, pi):
        self.pi = pi % len(PALETTES)
        self.engine.ask(PALETTE, moving=True, size=len(PALETTES[self.pi][1]), stops=PALETTES[self.pi][1])
        self.fading = time.ticks_add(time.ticks_ms(), 800)
        self.more = True
        self._say(PALETTES[self.pi][0], 1500)

    def _say(self, text, ms):
        self.toast = text
        self.toast_until = time.ticks_add(time.ticks_ms(), ms)
        self.redraw = True

    def show_ui(self, on):
        self.ui_want = on
        self.ui_until = time.ticks_add(time.ticks_ms(), UI_MS) if on else 0
        self.redraw = True

    # --- the small pictures -------------------------------------------------------------

    def _map_k(self):
        return self.fam.k * (H * 0.86 / IN)

    def _inset(self):
        """The map beside a Julia set, the dot's Julia set beside the map."""
        self.ins_dirty = False
        if self.newton:
            return
        f = self.fam
        v = View(f.c, self._map_k(), f.u) if self.julia else View(0j, f.jk * (H * 0.86 / IN), f.u)
        self.engine.ask(SMALL, self.fi, not self.julia, shift=int(self.shift), slot=0, size=IN, view=v, sig=f.sig, c=self.c)
        self.engine.small_one(0, self.ins)

    def _thumbs(self):
        for i, f in enumerate(FAMILIES):
            v = View(f.c, f.k * (H * 0.72 / TS), f.u)
            self.engine.ask(SMALL, i, False, slot=1 + i, size=TS, view=v, sig=f.sig, c=1 + 0j)
            self.engine.small_one(1 + i, self.thumbs[i])

    # --- the shell --------------------------------------------------------------------

    @property
    def dots(self):
        return self.ui_want

    def _start(self):
        self.engine = Engine()
        if self.engine.ok:
            self.engine.ask(PALETTE, size=len(PALETTES[self.pi][1]), stops=PALETTES[self.pi][1])
            self._thumbs()
            self.ins_dirty = True

    def enter(self):
        self._t = time.ticks_ms()
        if self.engine and not self.engine.ok:
            self.engine = None      # another try
        self.redraw = self.more = True
        self.show_ui(True)
        if self.hint:
            self.hint = False
            self._say("hold to dive in  -  tap for the controls", 5000)

    def leave(self):
        self.nf = 0
        self.grab = None
        self.diving = 0
        self.tap = None
        if self.engine:
            self.engine.ask(PAUSE)

    def close(self):
        """Unloaded: the buffers go back at once."""
        if self.engine:
            self.engine.end()
        for b in [self.ins] + self.thumbs:
            b.close()

    def on_touch(self, touch):
        return self.set_touch(touch.points)

    def on_button(self, name, kind):
        if kind == "press" and name in ("vol_up", "vol_down"):
            self.set_family(self.fi + (1 if name == "vol_up" else -1))
            return True
        return False

    # --- on top of the picture ----------------------------------------------------------

    def _slide(self):
        """How far the bar and the dock are out of their places, in pixels."""
        e = 1 - ease(self.ui)
        return -int(e * 150), int(e * 330)

    def _glass(self):
        """The panes of frosted glass the engine puts under the controls."""
        up, down = self._slide()
        x, y, w, h, r = BAR
        out = [(x, y + up, w, h, r, 256)] if self.ui > 0 else []
        if self.ui > 0:
            x, y, w, h, r = DOCK
            out.append((x, y + down, w, h, r, 256))
        if self.toast:
            tw, th = self.fb.measure(self.toast, "sans")
            out.append(((W - tw) // 2 - 26, self._toast_y(), tw + 52, 58, 28, 256))
        return out

    def _toast_y(self):
        return 60 + int(100 * ease(self.ui))

    def _overlay(self):
        fb = self.fb
        if self.toast:
            tw, th = fb.measure(self.toast, "sans")
            fb.text(self.toast, (W - tw) // 2, self._toast_y() + (58 - th) // 2, FG, 1, None, "sans")
        held = self.grab == "dot"
        if self.ui <= 0:
            return
        up, down = self._slide()
        # the readout
        x, y, w, h, _ = BAR
        y += up
        f = self.fam
        fb.text(f.name, x + 28, y + 14, FG, 1, None, "sans_lg")
        what = f.formula if self.newton or not self.julia else "Julia set of %+.4f %+.4fi" % (self.c.real, self.c.imag)
        fb.text(what, x + 28, y + 60, DIM, 1, None, "sans")
        z = zoom_text(self._zoom())
        tw, _ = fb.measure(z, "sans_lg")
        fb.text(z, x + w - 28 - tw, y + 14, FG, 1, None, "sans_lg")
        s = self.said
        if s:
            t = "%d steps" % s[2]
            tw, _ = fb.measure(t, "sans")
            fb.text(t, x + w - 28 - tw, y + 60, DIM, 1, None, "sans")
            if s[4] < 1 and not self._moving():     # sharpening
                fb.rect(x + 28, y + h - 5, int((w - 56) * s[4]), 2, ACCENT)
        # the inset and the dot
        if not self.newton:
            dx, dy = self._dot_xy()
            if not self.julia and -20 < dx < W + 20 and 0 < dy < H:
                fb.ring(dx, dy, 19, 8, 0x04060B, 120)
                fb.ring(dx, dy, 17, 4, ACCENT if held else 0xFFFFFF)
            ix = IX + int((1 - ease(self.ui)) * (IN + 40))
            fb.rrect(ix - 4, IY - 4, IN + 8, IN + 8, 10, ACCENT if held and self.julia else 0xD5DDEA)
            if ix + IN <= W:
                fb.blit(self.ins, ix, IY)
            else:
                fb.blit(self.ins, ix, IY, 0, 0, 0, max(1, W - ix), IN)
            if self.julia and ix == IX and IX + 8 <= dx < IX + IN - 8 and IY + 8 <= dy < IY + IN - 8:
                fb.ring(dx, dy, 11, 5, 0x04060B, 160)
                fb.ring(dx, dy, 10, 3, ACCENT if held else 0xFFFFFF)
        # the dock
        if down > H - DOCK[1]:
            return
        for i in range(len(FAMILIES)):
            x, y = TX0 + i * (TS + TGAP), TY0 + down
            on = i == self.fi
            if on:
                fb.rrect(x - 5, y - 5, TS + 10, TS + 10, 10, ACCENT)
            if y < H:
                fb.blit(self.thumbs[i], x, y, 0, 0, 0, TS, min(TS, H - y))
            if not on:
                fb.blend(x, y, TS, TS, 0x0A0E18, 90)
        lit = (self.julia, self.morph, False, self.cycle, False)
        for i, name in enumerate(BUTTONS):
            cx, y = BX0 + i * BW + BW // 2, BY0 + down
            off = i == 0 and self.newton        # Newton has no Julia sets
            col = OFF if off else ACCENT if lit[i] else FG
            self._icon(i, cx, y + 34, col)
            if i == 0 and self.julia:
                name = "Map"
            tw, _ = fb.measure(name, "sans")
            fb.text(name, cx - tw // 2, y + 64, OFF if off else ACCENT if lit[i] else DIM, 1, None, "sans")

    def _icon(self, i, x, y, col):
        fb = self.fb
        if i == 0:              # one picture in another
            fb.ring(x, y, 20, 3, col)
            fb.disc(x + 6, y + 6, 8, col)
        elif i == 1:            # the dot on its way round
            fb.ring(x, y, 17, 2, col, 150)
            fb.disc(x + 12, y - 12, 7, col)
        elif i == 2:            # the palette's own colours
            stops = PALETTES[self.pi][1]
            for k, (dx, dy) in enumerate(((-9, 6), (9, 6), (0, -9))):
                fb.disc(x + dx, y + dy, 12, stops[2 + k], 235)
        elif i == 3:            # waves
            for k in range(3):
                a = [(x - 20 + 4 * n, y - 11 + 11 * k + 4 * math.sin(n * 0.7 + (self.shift / 1500 if self.cycle else 0))) for n in range(11)]
                for p, q in zip(a, a[1:]):
                    fb.line(int(p[0]), int(p[1]), int(q[0]), int(q[1]), col, 3)
        else:                   # the corners of a frame
            for sx in (-1, 1):
                for sy in (-1, 1):
                    fb.rect(x + 18 * sx - (12 if sx > 0 else 0), y + 16 * sy - (3 if sy > 0 else 0), 12, 3, col)
                    fb.rect(x + 18 * sx - (3 if sx > 0 else 0), y + 16 * sy - (12 if sy > 0 else 0), 3, 12, col)

    def _dot_xy(self):
        """Where the dot is on the display: on the map, large or inset."""
        f = self.fam
        if self.julia:
            w = (self.c - f.c) / self._map_k() / f.u
            return IX + IN // 2 + int(w.real), IY + IN // 2 + int(f.sig * w.imag)
        w = self.view.where(fix(self.c.real), fix(self.c.imag))
        return W // 2 + int(w.real), H // 2 + int(f.sig * w.imag)

    # --- touch ----------------------------------------------------------------------------

    def _w(self, p):
        """A display point as a complex pixel offset from the middle."""
        return complex(p[0] - W / 2, self.fam.sig * (p[1] - H / 2))

    def _in_inset(self, x, y):
        return self.ui_want and not self.newton and IX - 10 <= x < IX + IN + 10 and IY - 10 <= y < IY + IN + 10

    def _on_controls(self, x, y):
        return self.ui_want and (y < BAR[1] + BAR[3] + 6 or y >= DOCK[1] - 6)

    def _anchor(self, pts):
        """Take hold of the plane's points now under the (first two) fingers."""
        w = [self._w(p) for p in pts[:2]]
        self.held_p = [self.view.point(v) for v in w]
        self.held_w = w
        self.held_k = self.view.k
        self.held_u = self.view.u
        self.turning = False
        self.cur_w = w[0] if len(w) == 1 else (w[0] + w[1]) / 2
        self.mid_p = self.view.point(self.cur_w)

    def _limit(self, k):
        """A scale, kept within what can be shown."""
        low = K_MIN_NEWTON if self.newton else K_MIN
        if k < low:
            if not self.toast:
                self._say("as deep as it goes", 1500)
            return low
        return min(k, K_MAX)

    def _keep_near(self):
        v = self.view
        c = v.centre()
        if abs(c) > C_MAX:
            c *= C_MAX / abs(c)
            v.x, v.y = fix(c.real), fix(c.imag)

    def _drag(self, pts):
        v = self.view
        if len(pts) == 1:
            w = self._w(pts[0])
            self.cur_w = w
            if not self.moved:
                dx, dy = pts[0][0] - self.down_xy[0], pts[0][1] - self.down_xy[1]
                if dx * dx + dy * dy < SLOP * SLOP:
                    return
                self.moved = True
                if not self.diving:
                    self._anchor(pts)       # from here on, without a jump
                    return
            if self.diving:
                self.mid_p = v.point(w)     # a dive follows the finger to what it is on now
            else:
                v.hold(self.mid_p, w)
        else:
            w1, w2 = self._w(pts[0]), self._w(pts[1])
            if not self.moved:
                if max(abs(w1 - self.held_w[0]), abs(w2 - self.held_w[1])) < SLOP:
                    return
                self.moved = True
                self.diving = 0
                self._anchor(pts)
                return
            d, d0 = w1 - w2, self.held_w[0] - self.held_w[1]
            if abs(d) < 24 or abs(d0) < 1:
                return
            q = d0 / d                      # what the fingers did, undone
            if not self.turning:
                # until the fingers have clearly turned, they only zoom
                if abs(cmath.phase(q)) > TWIST:
                    self._anchor(pts)
                    self.turning = True
                    return
                q = complex(abs(q), 0)
            v.k = self._limit(self.held_k * abs(q))
            v.u = self.held_u * q / abs(q)
            v.u /= abs(v.u)
            v.hold(self.mid_p, (w1 + w2) / 2)
        self._keep_near()

    def _drag_dot(self, p):
        """The dot goes where the finger is: on the large map, or the inset's."""
        f = self.fam
        if self.julia:
            x = min(max(p[0], IX), IX + IN - 1) - IX - IN // 2
            y = min(max(p[1], IY), IY + IN - 1) - IY - IN // 2
            self._set_c(f.c + self._map_k() * f.u * complex(x, f.sig * y))
        else:
            x, y = self.view.point(self._w(p))
            self._set_c(complex(flt(x), flt(y)))
        self.show_ui(True)

    def set_touch(self, points):
        """The fingers now on the glass, {slot: [x, y]}. Returns True while
        the touch belongs to the picture: it began there, and so do the
        gestures the shell reads from it."""
        if not self.engine or not self.engine.ok:
            return False
        was = self.grab is not None
        pts = [(points[k][0], points[k][1]) for k in sorted(points) if points[k][0] is not None and points[k][1] is not None]
        n = len(pts)
        now = time.ticks_ms()
        if n and not self.nf:
            x, y = pts[0]
            self.grab = None
            if EDGE_X <= x < W - EDGE_X and EDGE_TOP <= y < H - EDGE_BOTTOM and not self._on_controls(x, y):
                self.grab = "view"
                if self._in_inset(x, y):
                    if self.julia:
                        self.grab = "dot"
                elif self.ui_want and not self.julia and not self.newton:
                    dx, dy = self._dot_xy()
                    if (x - dx) * (x - dx) + (y - dy) * (y - dy) < DOT * DOT:
                        self.grab = "dot"
                self.anim = None
            self.t_down = now
            self.down_xy = (x, y)
            self.moved = self.multi = False
            self.diving = 0
        if n and self.grab == "view":
            if n != self.nf:
                self.t_land = now
                self._anchor(pts)
                if n > 1:
                    self.multi = True
                    self.moved = False
                else:
                    self.moved = self.multi     # one of two was lifted: the other goes on
                self.diving = 0
            else:
                self._drag(pts)
                if self.moved and self.ui_want and not self.diving:
                    self.show_ui(False)         # out of the way
        elif n and self.grab == "dot":
            dx, dy = pts[0][0] - self.down_xy[0], pts[0][1] - self.down_xy[1]
            if self.moved or dx * dx + dy * dy >= SLOP * SLOP:
                self.moved = True
                self._drag_dot(pts[0])
        elif not n:
            self.quick = was and not self.moved and not self.multi and time.ticks_diff(now, self.t_down) < TAP_MS
            self.grab = None
            self.diving = 0
            self.redraw = True
        self.nf = n
        return was or self.grab is not None

    def on_tap(self, x, y):
        if x is None or y is None or not self.engine or not self.engine.ok:
            return
        now = time.ticks_ms()
        if self.ui_want and y >= DOCK[1] - 6 and not self.quick:
            self.show_ui(True)
            if TY0 - 14 <= y < TY0 + TS + 8:
                i = (x - TX0 + TGAP // 2) // (TS + TGAP)
                if 0 <= i < len(FAMILIES) and i != self.fi:
                    self.set_family(i)
            elif BY0 <= y < BY0 + BH + 20:
                self._press((x - BX0) // BW)
            return
        if not self.quick:
            return              # the end of a drag, a dive, two fingers; or not on the picture
        self.quick = False
        if self._in_inset(x, y):
            self.show_ui(True)
            self.set_julia(not self.julia)
            return
        if self.tap:
            dx, dy = x - self.tap[1], y - self.tap[2]
            if time.ticks_diff(now, self.tap[0]) < TAP_MS + 80 and dx * dx + dy * dy < 90 * 90:
                self.tap = None     # a double tap: three times closer, around it
                w = self._w((x, y))
                self._glide(self.view.point(w), w, self._limit(self.view.k / 3), self.view.u, 1100)
                return
        self.tap = (now, x, y)

    def _press(self, i):
        if i == 0:
            self.set_julia(not self.julia)
        elif i == 1:
            self.morph = not self.morph
        elif i == 2:
            self.set_palette(self.pi + 1)
        elif i == 3:
            self.cycle = not self.cycle
        elif i == 4:
            self.go_home()

    # --- gliding ------------------------------------------------------------------------------

    def _glide(self, p, w, k, u, ms, end=None):
        """To the view with scale k and direction u that has plane point p at w."""
        self.anim = (time.ticks_ms(), ms, p, w, self.view.k, k, self.view.u, cmath.phase(u / self.view.u), end)

    def go_home(self):
        v, h = self.view, self._home(self.julia)
        if v.x == h.x and v.y == h.y and v.k == h.k:
            f = self.fam                    # already there: the dot goes home as well
            self._set_c(complex(1, 0) if self.newton else f.orbit + cmath.rect(f.path(f.angle), f.angle))
            return
        a, b = v.k * v.u, h.k * h.u
        if abs(a - b) > 1e-3 * abs(b):
            # the point of the display both views agree on: zoom and turn around it
            w = complex(flt(h.x - v.x), flt(h.y - v.y)) / (a - b)
            if abs(w) < 1e5:
                turns = abs(math.log(h.k / v.k) / math.log(2))
                self._glide(v.point(w), w, h.k, h.u, int(min(7000, 900 + 110 * turns)), h)
                return
        self.anim = (time.ticks_ms(), 500, None, (v.x, v.y, h), v.k, h.k, v.u, cmath.phase(h.u / v.u), h)

    def _step_glide(self, now):
        t0, ms, p, w, k0, k1, u0, turn, end = self.anim
        e = ease(min(1.0, time.ticks_diff(now, t0) / ms))
        v = self.view
        if e >= 1.0 and end:
            self.view = end
            self.anim = None
            return
        v.k = k0 * math.exp(math.log(k1 / k0) * e)
        v.u = u0 * cmath.rect(1, turn * e)
        if p is None:
            f = int(e * 65536)
            v.x = w[0] + ((w[2].x - w[0]) * f >> 16)
            v.y = w[1] + ((w[2].y - w[1]) * f >> 16)
        else:
            v.hold(p, w)
        if e >= 1.0:
            self.anim = None
            self._keep_near()

    # --- frames ---------------------------------------------------------------------------------

    def _moving(self):
        return bool(self.anim or self.diving or self.morph or (self.nf and self.grab))

    def wait_ms(self):
        """How long the shell may sleep, counted from this frame's start."""
        if not self.engine or not self.engine.ok:
            return 1000
        if self.anim or self.diving or self.morph or self.redraw or self.ins_dirty or self.fading or 0 < self.ui < 1:
            return 16
        if self.more or self.cycle or self.flow or self.nf or self.tap:
            return 33
        ms = 1000
        now = time.ticks_ms()
        if self.toast:
            ms = min(ms, time.ticks_diff(self.toast_until, now))
        if self.ui_until:
            ms = min(ms, time.ticks_diff(self.ui_until, now))
        return max(16, ms)

    def preview(self):
        if not self.said:
            self.tick()

    def tick(self):
        """Advance and draw; True if the pane changed."""
        if self.engine is None:
            self._start()
        if not self.engine.ok:
            return self._broken()
        now = time.ticks_ms()
        dt = min(100, time.ticks_diff(now, self._t)) / 1000
        self._t = now
        # the controls come and go
        if self.ui_until and time.ticks_diff(now, self.ui_until) >= 0:
            if self.grab == "dot":
                self.show_ui(True)
            else:
                self.show_ui(False)
        want = 1.0 if self.ui_want else 0.0
        if self.ui != want:
            d = dt / 0.28
            self.ui = min(want, self.ui + d) if want > self.ui else max(want, self.ui - d)
            self.redraw = True
        if self.toast and time.ticks_diff(now, self.toast_until) >= 0:
            self.toast = None
            self.redraw = True
        if self.tap and time.ticks_diff(now, self.tap[0]) >= TAP_MS:
            self.tap = None
            self.show_ui(not self.ui_want)
        # the picture moves
        if self.anim:
            self._step_glide(now)
        if self.grab == "view" and self.nf and not self.moved and not self.diving \
                and time.ticks_diff(now, self.t_land) >= (HOLD_MS if self.nf == 1 else HOLD2_MS):
            self.diving = 1 if self.nf == 1 else -1
            self.pace = 0.0
            self.show_ui(False)
        if self.diving:
            v = self.view
            # where a picture takes the engine long, the dive is slower: there is more to see, too
            slow = min(1.0, max(0.55, 0.6 / max(0.1, self.said[7] * 1e-9 * W * H / 2))) if self.said else 1.0
            self.pace = min(1.0, self.pace + dt / DIVE_EASE)
            v.k = self._limit(v.k * math.exp(-DIVE * slow * ease(self.pace) * dt * self.diving * (1 if self.diving > 0 else 1.5)))
            v.hold(self.mid_p, self.cur_w)
            self._keep_near()
        if self.morph and self.grab != "dot":
            # the dot goes around, and finds back to its path
            f = self.fam
            self.ang += SPIN * dt
            self.out -= self.out * min(1.0, dt / 2.5)
            self.c = f.orbit + cmath.rect(f.path(self.ang) + self.out, self.ang)
            self.redraw = True
            self.ins_dirty = self.ins_dirty or not self.julia
        # the colours drift
        self.flow = min(1.0, self.flow + dt / CYCLE_EASE) if self.cycle else max(0.0, self.flow - dt / CYCLE_EASE)
        if self.flow:
            self.shift = (self.shift + ease(self.flow) * 65536 / CYCLE_S * dt) % 65536
        if self.fading and time.ticks_diff(now, self.fading) >= 0:
            self.fading = 0
            self._thumbs()
            self.ins_dirty = self.redraw = True
        if self.ins_dirty and self.ui > 0:
            self._inset()
            self.redraw = True
        f = self.fam
        s = self.engine.ask(FRAME, self.fi, self.julia, self._moving(), int(self.shift), view=self.view, sig=f.sig,
                            c=self.c if self.julia or self.newton else 0j, zoom=self._zoom(), glass=self._glass())
        if s is None:
            return self._broken()
        self.said = s
        self.more = bool(s[1] & 2)
        if not (s[1] & 1 or self.redraw):
            return False
        self.redraw = False
        self.engine.picture(self.fb)
        self._overlay()
        return True

    def _broken(self):
        if not self.redraw:
            return False
        self.redraw = False
        fb = self.fb
        fb.fill(0x070B14)
        for i, (t, col) in enumerate((("Fractals cannot start:", FG), (self.engine.why, DIM))):
            tw, _ = fb.measure(t, "sans")
            fb.text(t, (W - tw) // 2, H // 2 - 30 + i * 40, col, 1, None, "sans")
        return True
