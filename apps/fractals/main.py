# The Fractals app: flights into the Mandelbrot set, over the whole display.
#
# It flies by itself: from the whole set down to one of its places, slower where
# there is something to see, whose name then appears, and on to where the
# whole set is there again, tiny and complete. Then all the way back out in some
# seconds, and the next flight, in other colours, which drift slowly all
# the time.
#
#   A tap            the next flight
#   One finger       takes over: it moves the picture; held still, it dives in
#                    there, and follows the finger to wherever it goes next
#   Two fingers      zoom and turn it; held still, they back out
#   Nothing          for a while, and the flights go on
#
# A touch that begins on the picture is the picture's. Swipes to other panes
# start at a side of the glass, or at its top or bottom.
#
# What is heard with it is in src/sound.c (and sound.py); the volume buttons and the mute switch
# are for that.
#
# The picture is not made here: src/ is a program in C that does it, on both
# CPUs (see there), with the words on top. This file asks it for a frame and
# knows where in the plane the picture is: exactly, however deep. The middle
# is a pair of whole numbers in units of 2**-FRAC, and an offset from it is a
# plain float times the scale.
import cmath
import math
import os
import select
import struct
import time

import appkit
import fbdev

from .sound import OWN, Sound

W, H = 750, 1334
FG = 0xF2F6FC
DIM = 0xA9B6CC

HERE = __file__.rsplit("/", 1)[0]
ENGINE = (HERE + "/bin/fractal", "/out/fractals/fractal")    # (the second: tools/sim.sh)
RUN = "/run/fractals"
ASK = "<8I7d2i144s144s2i"
SAY = "<4I4f"
MAGIC = 0x54435246
FRAME, LABEL, PALETTE, PAUSE, END = 0, 1, 2, 3, 4

FRAC = 1088                             # bits after the point
K_MIN = 1e-285                          # plane units per pixel: as deep as those bits go
K_MAX = 8 / H
C_MAX = 2.6                             # how far the middle may leave the origin
HOME, HOME_H = -0.7, 4.25               # the whole set: the middle, and the display's height in plane units
SIG = -1.0                              # the set stands upright: which way down the display is then

BUDGET = 9.0                            # ms the engine may take for a moving picture
HOLD_MS = 380                           # a finger held still this long dives in
HOLD2_MS = 600                          # and two back out
SLOP = 12                               # a finger within this many pixels is still
TWIST = 0.22                            # two fingers turn the picture once turned this far (radians)
DIVE = 0.55                             # rate of a dive: twice as deep every 1.3 s
DIVE_EASE = 1.2                         # seconds until it goes that fast
TAP_MS = 320                            # a touch shorter than this is a tap
EDGE_X, EDGE_TOP, EDGE_BOTTOM = 26, 60, 46      # touches from there on are the shell's
CYCLE_S = 150                           # seconds for the colours to go once round

FLY = 0.6                               # rate of a flight
FLY_EASE = 3.0
NEAR = 0.45                             # it slows down this near a sight (in powers of e)
SLOWER = 0.72                           # by this much
LONG = math.log(1e-15)                  # below this it does not get as slow as it might: it is a long way
TO_MIDDLE = 4.0                         # and has its goal in the middle after this many
WHOLE_S = 5.0                           # the whole set stays this long before a flight
STAY_S = 7.0                            # and what is at its end
BACK_S, BACK = 3.0, 8                   # the way back out takes so long, and a second more for so many powers of e
ALONE_S = 25                            # the flights go on this long after the last touch
DOTS_MS = 4000                          # the shell's page dots go after this

LABEL_H = 160                           # the caption: its height and place
LABEL_Y = 1132
LABEL_S = 1.1                           # seconds to come or go


# --- numbers -------------------------------------------------------------------

def fix(d):
    """A float in units of 2**-FRAC, exactly."""
    m, e = math.frexp(d)
    n = int(m * 9007199254740992.0)
    e += FRAC - 53
    if e >= 0:
        return n << e
    return n >> -e if n >= 0 else -(-n >> -e)


def dec(s):
    """A number written out, "-0.7436...", in units of 2**-FRAC."""
    neg = s[0] == "-"
    a, b = s.lstrip("-").split(".")
    n = (int(a + b) << FRAC) // 10 ** len(b)
    return -n if neg else n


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


# --- the places --------------------------------------------------------------------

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
OCEAN, EMBER, ULTRA, NEON, AURORA, DUSK, INK = range(7)

# A flight: the goal (a tiny copy of the whole set), how much of the plane is
# on the display's height there, the colours, and the sights on the way:
# (that height, its name[, a second line]). Without a name the zoom is the first
# line; the second then says how small that is: if the whole set is something as
# wide as the display (0.058 m), one sees a piece of it of that many metres.
#
# Seahorse, Elephant, Triple Spiral, Scepter and Quad Spiral Valley, the
# Seahorse Tail, the Double Hook, the Double Spiral, embedded Julia sets and the
# Feigenbaum Point are known by these names (R. Munafo's Mu-Ency, Wikipedia);
# Lightning is Paul Bourke's. The others are ours.
FLIGHTS = (
    ("Seahorse Valley",
     "-0.743643887037158870778064543493642575047610", "0.131825904205312292821097354874767265262989", 6e-15, OCEAN,
     ((0.13, "Seahorse Valley"), (6e-3, "Seahorse Tail"), (1e-9, "Double Hook"), (2.7e-13, "Maelstrom"))),
    ("Elephant Valley",
     "0.290543476130021940", "0.014062394170608713", 1e-9, AURORA,
     ((0.05, "Elephant Valley"), (7e-3, "An Elephant"), (1.4e-8, "Spiral Star"))),
    ("Triple Spiral Valley",
     "-0.08640464975985293576", "0.65006207450526175395", 2e-12, EMBER,
     ((0.04, "Triple Spiral Valley"), (2.2e-3, "The Eye"), (2.1e-9, "Embedded Julia Set"))),
    ("Lightning",
     "-0.170337571971472377420430678785221470879093", "-1.065060555391518123972264054539814232480797", 2e-11, ULTRA,
     ((0.02, "Lightning"),)),
    ("Scepter Valley",
     "-1.2517385932543618030", "0.0293608849438009255", 3e-11, DUSK,
     ((0.02, "Scepter Valley"), (1.5e-3, "A Scepter"), (5.8e-10, "Pinwheel"))),
    ("Double Spiral",
     "-0.76122910836898373474", "-0.08478880049602419955", 1.5e-12, ULTRA,
     ((1e-3, "Double Spiral"), (4.5e-11, "Whirlpool"))),
    ("Quad Spiral Valley",
     "0.2874947397954773", "0.4833896727178446", 5e-8, OCEAN,
     ((0.03, "Quad Spiral Valley"),)),
    ("the smallest things there are",
     "-0.74364388703713216450515030547441364286", "0.13182590420533889613878775636196747683", 7e-30, INK,
     tuple((HOME_H / 0.058 * m, None, "what you see would now be as small as " + what) for m, what in (
         (7e-5, "a hair is thin"), (1e-7, "a virus"), (2.5e-9, "a strand of DNA"), (1e-10, "an atom"),
         (1.7e-15, "a proton"), (1e-19, "the smallest distance ever measured")))
     + ((HOME_H / 0.058 * 1e-28, None, "a billion times smaller than anything ever measured"),)),
)


def times(z):
    """How far it is zoomed in, in words."""
    if z < 10:
        return "%.1f times" % z
    unit = ""
    while z >= 0.9995e9:
        z /= 1e9
        unit += " billion"
    if z >= 0.9995e6:
        z /= 1e6
        unit = " million" + unit
    z = int(z + 0.5)
    if z >= 1000:
        z = z // 100 * 100          # nobody reads more digits than that
        return "%d,%03d%s times" % (z // 1000, z % 1000, unit)
    return "%d%s times" % (z, unit)


def ease(u):
    return u * u * (3 - 2 * u)


# --- the engine --------------------------------------------------------------------

class Engine:
    """The program that makes the pictures, and the talk with it."""

    def __init__(self):
        self.why = ""
        self.ask_f = self.say_f = self.pic = self.lab = None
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
        # It must not outlive the app: END, or `ask` without a writer, ends it.
        # So it starts before that is open here: it would inherit it, and be
        # the writer itself.
        os.system("%s --serve %s %d %d >%s/log 2>&1 </dev/null &" % (p, RUN, W, H, RUN))
        self.say_f = open(RUN + "/say", "r+b")
        self.ask_f = open(RUN + "/ask", "r+b")
        self.poll = select.poll()
        self.poll.register(self.say_f, select.POLLIN)

    @property
    def ok(self):
        return self.ask_f is not None

    def ask(self, cmd, moving=False, shift=0, dissolve=False, size=0, view=None, zoom=1.0, label=0, stops=None):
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
        self.ask_f.write(struct.pack(ASK, MAGIC, cmd, 0, 0, moving, shift, dissolve, size, a[0], a[1], SIG,
                                     0.0, 0.0, zoom, BUDGET, x < 0, y < 0, xs, abs(y).to_bytes(144, "little"),
                                     LABEL_Y, label))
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

    def words(self, fb):
        """What the caption says from now on: white where the words are."""
        if self.lab is None:
            self.lab = open(RUN + "/label", "r+b")
        self.lab.seek(0)
        self.lab.write(fb)
        self.ask(LABEL)

    def palette(self, stops, slowly=False):
        self.ask(PALETTE, moving=slowly, size=len(stops), stops=stops)

    def end(self):
        if self.ask_f:
            try:
                self.ask(END)
            except OSError:
                pass
        for f in (self.pic, self.lab, self.ask_f, self.say_f):
            if f:
                f.close()
        self.pic = self.lab = self.ask_f = self.say_f = None


# --- the app -------------------------------------------------------------------------

class Main(appkit.App):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.engine = None
        self.paper = fbdev.FB(None, W, LABEL_H)     # the caption is written here
        self.words = None       # what it says: (a line, a smaller one)
        self.want = None        # and what it is to say
        self.lab = 0.0          # how much of it is there, 0 to 1
        self.shift = 0.0        # where the colours are, of 65536
        self.nf = 0             # fingers on the glass
        self.grab = False       # the touch is the picture's
        self.diving = 0         # 1 in, -1 out
        self.moved = self.multi = self.quick = self.turning = False
        self.t_down = self.t_land = self.t_up = 0
        self.down_xy = (0, 0)
        self.held_w = []
        self.held_k = 0.0
        self.held_u = 1 + 0j
        self.cur_w = 0j
        self.hint = True        # the first time, a word about the fingers
        self.dots_until = 0     # ticks_ms, or 0
        self.redraw = True      # there is something to show, whatever the engine says
        self.more = True        # the engine is not done with the picture
        self.said = None
        self.pace = 0.0         # how far a dive or a flight has got to its full speed
        self.sound = Sound()
        self.level = None       # what was asked of the CPUs: None, or "high"
        self._t = time.ticks_ms()
        self.fly_to(0)
        self.cut = False        # (nothing to dissolve yet)
        self.soft = False       # the next frame dissolves, in the same colours

    # --- the flights ------------------------------------------------------------------

    def fly_to(self, n):
        """Flight n, from the whole set."""
        self.n = n % len(FLIGHTS)
        _, x, y, end, self.pi, self.sights = FLIGHTS[self.n]
        self.goal = dec(x), dec(y)
        self.view = View(complex(HOME, 0), HOME_H / H, 1j)
        self.goal_w = self.view.where(*self.goal)       # where on the display it is at first
        self.lz0 = self.lz = math.log(HOME_H)           # the display's height in the plane, its logarithm
        self.lz1 = math.log(end)
        self.stage = 0          # 0 the whole set, 1 on the way, 2 there, 3 about to go on, 4 on the way back
        self.stage_s = 0.0
        self.own = False        # the user flies
        self.filmed = False     # the engine has the way in
        self.diving = 0
        self.pace = 0.0
        self.cut = True         # the next frame dissolves into it
        self.want = None
        self.lab = 0.0

    def _cost(self):
        """Seconds a whole picture takes the engine here."""
        return max(0.1, self.said[7] * 1e-9 * W * H / 2) if self.said else 0.1

    def _slow(self):
        """Where pictures take long, all goes slower: there is more to see, too."""
        t = 0.6 / self._cost()
        if self.own:
            return min(1.0, max(0.55, t))
        return min(1.0, max(0.35 if self.lz > LONG else 0.6, math.sqrt(t)))

    def _pace(self):
        """And the CPUs run faster there: 840 MHz is right for all else, and
        as much as this phone can take for ever (system/heat.py)."""
        t = self._cost()
        busy = self._moving() and self._film() != 2     # (the way back is no work)
        if self.level != "high" and t > 1.5 and busy:
            self.level = "high"
            self.ctx.cpu("high")
        elif self.level == "high" and (t < 1.0 or not busy and not self.more):
            self.level = None
            self.ctx.cpu()

    def _at(self, lz):
        """The flight's picture where the display is so high."""
        self.lz = lz
        self.view.k = math.exp(lz) / H
        u = min(1.0, (self.lz0 - lz) / TO_MIDDLE)
        self.view.hold(self.goal, self.goal_w * (1 - ease(u)))

    def _film(self):
        """The engine keeps what it shows on the way in (1), and plays that
        backwards on the way out (2)."""
        return 0 if self.own or not self.filmed else (0, 1, 1, 1, 2)[self.stage]

    def _fly(self, dt):
        self.stage_s += dt
        name = FLIGHTS[self.n][0]
        if self.stage == 0:
            if self.stage_s > 1.0 and not self.want:
                self.want = ("The Mandelbrot Set", "tap: next place     hold: fly yourself" if self.hint else "on the way to " + name)
            if self.stage_s > WHOLE_S:
                self.stage = 1
                self.hint = False
                self.filmed = True
        elif self.stage == 1:
            left = self.lz - self.lz1
            rate = FLY
            want = self.want if self.lz > self.lz0 - 0.25 else None
            for s in self.sights:
                d = self.lz - math.log(s[0])
                if -3 < d < 3:
                    rate *= 1 - SLOWER * math.exp(-(d / NEAR) * (d / NEAR))
                    if -0.6 < d < 0.5:
                        z = "zoomed in " + times(HOME_H / s[0])
                        want = (s[1], z) if s[1] else (z[0].upper() + z[1:], s[2])
            if left < 0.6:
                want = "And the Whole Set Again", "zoomed in " + times(HOME_H / math.exp(self.lz1))
            self.want = want
            self.pace = min(1.0, self.pace + dt / FLY_EASE)
            lz = self.lz - min(rate * self._slow() * ease(self.pace), 0.35 * left + 0.02) * dt
            if lz <= self.lz1:
                lz = self.lz1
                self.stage = 2
                self.stage_s = 0.0
            self._at(lz)
        elif self.stage == 2:
            # (not before the picture is finished)
            if self.stage_s > STAY_S and (not self.more or self.stage_s > 4 * STAY_S):
                self.stage = 3
                self.want = None
        elif self.stage == 3:
            if self.lab <= 0:
                if self.filmed:
                    self.stage = 4
                    self.stage_s = 0.0
                else:
                    self.fly_to(self.n + 1)
        else:
            far = self.lz0 - self.lz1
            u = self.stage_s / (BACK_S + far / BACK)
            if u >= 1:
                self.fly_to(self.n + 1)
            else:
                self._at(self.lz1 + far * ease(u))

    # --- the shell --------------------------------------------------------------------

    @property
    def dots(self):
        return self.dots_until != 0

    def _start(self):
        self.engine = Engine()
        self.filmed = False     # it has no film of this flight
        self.words = None
        self.lab = 0.0
        if self.engine.ok:
            self.engine.palette(PALETTES[self.pi][1])

    def open(self):
        self.subscribe("volume", self.sound.set_volume)
        self.subscribe("mute", self.sound.set_mute)

    def enter(self):
        self.sound.start()
        self._t = self.t_up = time.ticks_ms()
        if self.engine and not self.engine.ok:
            self.engine = None      # another try
        self.redraw = self.more = True
        self.dots_until = time.ticks_add(self._t, DOTS_MS) or 1

    def leave(self):
        self.sound.stop()
        self.nf = 0
        self.grab = False
        self.diving = 0
        if self.engine:
            self.engine.ask(PAUSE)

    def close(self):
        """Unloaded: the buffers go back at once."""
        self.sound.stop()
        if self.engine:
            self.engine.end()
        self.paper.close()

    def on_touch(self, touch):
        return self.set_touch(touch.points)

    def on_tap(self, x, y):
        if self.quick and self.engine and self.engine.ok:
            self.quick = False
            self.hint = False
            self.fly_to(self.n + 1)

    # --- the caption --------------------------------------------------------------------

    def _caption(self, dt):
        """It comes and goes; and only while it is away do its words change."""
        there = self.want is not None and self.want == self.words
        if there and self.lab < 1:
            self.lab = min(1.0, self.lab + dt / LABEL_S)
        elif not there and self.lab > 0:
            self.lab = max(0.0, self.lab - dt / LABEL_S)
        elif self.want and not there:
            self.words = self.want
            fb = self.paper
            fb.fill(0)
            for t, y, col, font in ((self.words[0], 34, 0xFFFFFF, "sans_lg"), (self.words[1], 88, 0xD8D8D8, "sans")):
                tw, _ = fb.measure(t, font)
                fb.text(t, (W - tw) // 2, y, col, 1, None, font)
            self.engine.words(fb)
        return int(256 * ease(self.lab))

    def _hear(self):
        name = None
        if not self.own and self.want and self.stage and self.lz < self.lz0 - 0.25:
            name = self.want[0]
        self.sound.frame(self.n, OWN if self.own else self.stage, math.log(self.view.k * H), name)

    # --- touch ----------------------------------------------------------------------------

    def _w(self, p):
        """A display point as a complex pixel offset from the middle."""
        return complex(p[0] - W / 2, SIG * (p[1] - H / 2))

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
        if k < K_MIN:
            self.want = "As Deep as It Goes", ""
            return K_MIN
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

    def set_touch(self, points):
        """The fingers now on the glass, {slot: [x, y]}. Returns True while
        the touch belongs to the picture: it began there, and so do the
        gestures the shell reads from it."""
        if not self.engine or not self.engine.ok:
            return False
        was = self.grab
        pts = [(points[k][0], points[k][1]) for k in sorted(points) if points[k][0] is not None and points[k][1] is not None]
        n = len(pts)
        now = time.ticks_ms()
        if n and not self.nf:
            x, y = pts[0]
            self.grab = EDGE_X <= x < W - EDGE_X and EDGE_TOP <= y < H - EDGE_BOTTOM
            self.t_down = now
            self.down_xy = (x, y)
            self.moved = self.multi = False
            self.diving = 0
        if n and self.grab:
            if self._film() == 2:
                self.soft = True        # from the film to a picture of its own
            self.own = True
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
            if self.moved:
                self.want = None
        elif not n:
            self.quick = was and not self.moved and not self.multi and time.ticks_diff(now, self.t_down) < TAP_MS
            if was and not self.quick:
                self.t_up = now
                self.want = "Zoomed in " + times(HOME_H / H / self.view.k), ""
            self.grab = False
            self.diving = 0
        self.nf = n
        return was or self.grab

    # --- frames ---------------------------------------------------------------------------------

    def _moving(self):
        return self.stage in (1, 4) if not self.own else bool(self.diving or self.grab)

    def wait_ms(self):
        """How long the shell may sleep, counted from this frame's start."""
        if not self.engine or not self.engine.ok:
            return 1000
        return 16 if self.diving or 0 < self.lab < 1 or self.stage in (1, 4) and not self.own else 33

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
        if self.dots_until and time.ticks_diff(now, self.dots_until) >= 0:
            self.dots_until = 0
            self.redraw = True
        if not self.own:
            self._fly(dt)
        elif not self.nf:
            alone = time.ticks_diff(now, self.t_up)
            if alone > ALONE_S * 1000:
                self.fly_to(self.n + 1)
            elif alone > 5000:
                self.want = None
        if self.grab and self.nf and not self.moved and not self.diving \
                and time.ticks_diff(now, self.t_land) >= (HOLD_MS if self.nf == 1 else HOLD2_MS):
            self.diving = 1 if self.nf == 1 else -1
            self.pace = 0.0
            self.want = None
        if self.diving:
            v = self.view
            self.pace = min(1.0, self.pace + dt / DIVE_EASE)
            v.k = self._limit(v.k * math.exp(-DIVE * self._slow() * ease(self.pace) * dt * self.diving * (1 if self.diving > 0 else 1.5)))
            v.hold(self.mid_p, self.cur_w)
            self._keep_near()
        self.shift = (self.shift + 65536 / CYCLE_S * dt) % 65536
        cut, self.cut = self.cut, False
        if cut:
            self.shift = 0.0
            self.engine.palette(PALETTES[self.pi][1])
        soft, self.soft = cut or self.soft, False
        label = self._caption(dt)
        s = self.engine.ask(FRAME, self._moving(), int(self.shift), soft, self._film(), view=self.view, zoom=HOME_H / H / self.view.k, label=label)
        if s is None:
            self.redraw = True
            return self._broken()
        self.said = s
        self._hear()
        self._pace()
        self.more = bool(s[1] & 2)
        if not (s[1] & 1 or self.redraw):
            return False
        self.redraw = False
        self.engine.picture(self.fb)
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
