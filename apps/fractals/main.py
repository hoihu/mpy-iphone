# The Fractals app: flights into the Mandelbrot set, over the whole display.
#
# It flies by itself: from the whole set down to one of its places, slower where
# there is something to see, whose name then appears, and on to where the
# whole set is there again, tiny and complete. Once around that, all the way
# back out in some seconds, and the next flight, in other colours, which drift
# slowly all the time. How far it is zoomed in stands small at the top right.
#
#   A tap            the next flight
#   One finger       takes over: it moves the picture; held still, it dives in
#                    there, and follows the finger to wherever it goes next
#   Two fingers      zoom and turn it; held still, they back out
#   Nothing          for a while, and it begins to back out by itself, hardly to be
#                    noticed at first, then faster and faster; at the whole set
#                    the flights go on. A touch on the way stops it there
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

from .sound import END as LAST, OWN, Sound

W, H = 750, 1334
FG = 0xF2F6FC
DIM = 0xA9B6CC

HERE = __file__.rsplit("/", 1)[0]
ENGINE = (HERE + "/bin/fractal", "/out/fractals/fractal")    # (the second: tools/sim.sh)
RUN = "/run/fractals"
ASK = "<8I7d2i144s144s2i"
SAY = "<4I4f"
MAGIC = 0x54435246
FRAME, LABEL, PALETTE, PAUSE, END, FILM, NEXT = 0, 1, 2, 3, 4, 5, 6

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
STAY_S = 4.0                            # and what is at its end, before
TURN_S = 18.0                           # it goes once around in this time.
SIDE_S = 15                             # What that takes may take so long
BACK_S, BACK = 3.0, 8                   # the way back out takes so long, and a second more for so many powers of e
ALONE_S = 25                            # it backs out by itself this long after the last touch;
AHEAD_S = 10                            # so long before that it begins to make the pictures for it,
AHEAD = 6                               # so many ahead,
WAIT_S = 10                             # and waits for the first of them, but not longer than this.
NUDGE, NUDGE_S = 0.1, 2.0               # Then at this rate, reached after so many seconds,
FASTER_S = 4.0                          # and e times as fast after every so many more,
FASTEST = 7.0                           # up to this
COLOURS_S = 5                           # Before all that, the colours run back to where they were on the way in
SHOTS = 192                             # so many pictures the engine keeps (FILMED there),
SHOTS_FULL = 5                          # the first ones at full size
SHOT_S = 0.6                            # not one after the other faster than this where a finger pans
FAR = 40                                # pictures further apart than this are not enough to play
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

    shift = 0.0             # (one that is kept: where the colours were,
    good = False            # and whether it was made at leisure)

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

    def holds(self, v):
        """Is all of the picture v in this one?"""
        w, r = self.where(v.x, v.y), v.u / self.u * (v.k / self.k)
        a, b = abs(r.real), abs(r.imag)
        return (abs(w.real) + (a * W + b * H) / 2 < W / 2 + 6
                and abs(w.imag) + (b * W + a * H) / 2 < H / 2 + 6)

    def between(self, a, b, k):
        """On the way from a out to b, which holds it, where the scale is k:
        a picture that b holds as well."""
        f = (k - a.k) / (b.k - a.k)
        self.x = a.x + fix(flt(b.x - a.x) * f)
        self.y = a.y + fix(flt(b.y - a.y) * f)
        g = math.log(k / a.k) / math.log(b.k / a.k)
        self.u = a.u * cmath.rect(1, cmath.phase(b.u / a.u) * g)
        self.k = k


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
# (that height, its name[, a second line]); then what its end is called. Without a name the zoom is the first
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
     ((0.13, "Seahorse Valley"), (6e-3, "Seahorse Tail"), (1e-9, "Double Hook"), (2.7e-13, "Maelstrom")),
     "Inside the Maelstrom"),
    ("Elephant Valley",
     "0.290543476130021940", "0.014062394170608713", 1e-9, AURORA,
     ((0.05, "Elephant Valley"), (7e-3, "An Elephant"), (1.4e-8, "Spiral Star")),
     "In the Heart of the Star"),
    ("Triple Spiral Valley",
     "-0.08640464975985293576", "0.65006207450526175395", 2e-12, EMBER,
     ((0.04, "Triple Spiral Valley"), (2.2e-3, "The Eye"), (2.1e-9, "Embedded Julia Set")),
     "At the Bottom of the Eye"),
    ("Lightning",
     "-0.170337571971472377420430678785221470879093", "-1.065060555391518123972264054539814232480797", 2e-11, ULTRA,
     ((0.02, "Lightning"),),
     "Where the Lightning Began"),
    ("Scepter Valley",
     "-1.2517385932543618030", "0.0293608849438009255", 3e-11, DUSK,
     ((0.02, "Scepter Valley"), (1.5e-3, "A Scepter"), (5.8e-10, "Pinwheel")),
     "At the Hub of the Pinwheel"),
    ("Double Spiral",
     "-0.76122910836898373474", "-0.08478880049602419955", 1.5e-12, ULTRA,
     ((1e-3, "Double Spiral"), (4.5e-11, "Whirlpool")),
     "At the Bottom of the Whirlpool"),
    ("Quad Spiral Valley",
     "0.2874947397954773", "0.4833896727178446", 5e-8, OCEAN,
     ((0.03, "Quad Spiral Valley"),),
     "Where Four Spirals Meet"),
    ("the smallest things there are",
     "-0.74364388703713216450515030547441364286", "0.13182590420533889613878775636196747683", 7e-30, INK,
     tuple((HOME_H / 0.058 * m, None, "what you see would now be as small as " + what) for m, what in (
         (7e-5, "a hair is thin"), (1e-7, "a virus"), (2.5e-9, "a strand of DNA"), (1e-10, "an atom"),
         (1.7e-15, "a proton"), (1e-19, "the smallest distance ever measured")))
     + ((HOME_H / 0.058 * 1e-28, None, "a billion times smaller than anything ever measured"),),
     "The Bottom of Everything"),
)


def times(z):
    """How far it is zoomed in, in words."""
    if z < 10:
        return "%.1f times" % z
    if z >= 1e36:
        return "%.1fe%d times" % _parts(z)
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


def _parts(z):
    n = int(math.log10(z) + 1e-9)
    return z / 10 ** n, n


UNITS = "", "k", " mio", " mia", " bio", " bia", " trio", " tria", " quadrio", " quadria", " quintio", " quintia"


def short(z):
    """The same for the corner: 2.4k, 13 mio, 1.7 bio (each 1000 times the last)."""
    i = _parts(z * 1.0005)[1] // 3          # (999.6 is 1.0k)
    if i >= len(UNITS):
        return "%.1fe%d" % _parts(z)
    m = z / 1000 ** i
    return ("%.1f" % m if m < 9.95 else "%d" % (m + 0.5)) + UNITS[i]


def ease(u):
    return u * u * (3 - 2 * u)


def _turn(a, b, u):
    """u of the way from one place of the colours to another, the short way round."""
    return (a + ((b - a + 32768) % 65536 - 32768) * u) % 65536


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

    def film(self, stay, out=None, add=0, at=0):
        """The pictures kept on the way in: only the first `stay` stay, number
        `out` goes, and what is shown now, or was made as `next`, goes in at
        `at` (add: 1 at half the size, 2 whole). Returns how many there are."""
        s = self.ask(FILM, size=stay, shift=0 if out is None else out + 1, dissolve=add, label=at)
        return s[2] if s else 0

    def next(self, view):
        """While the film is shown: make this picture, unseen."""
        self.ask(NEXT, view=view, zoom=HOME_H / H / view.k)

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
        self.trail = []         # the pictures the engine keeps, as Views, each in the one before
        self.t_trail = 0        # when one of them went, or came, last
        self.playing = False    # the way back out is made of them
        self.shift0 = None      # where the colours were when they began to run back
        self.drift = None       # the user has let go of it: seconds since it backs out by itself
        self.caught = False     # this touch stopped that
        self.todo = []          # pictures to make for the turn at a flight's end,
        self.side = None        # the one of them that lies on its side,
        self.turn = None        # how long it has been turning,
        self.part = 1           # and how much of such a picture is enough
        self.next = None        # the picture that is being made for it: (View, number, whether that one goes)
        self._t = time.ticks_ms()
        self.fly_to(0)
        self.cut = False        # (nothing to dissolve yet)
        self.soft = False       # the next frame dissolves, in the same colours

    # --- the flights ------------------------------------------------------------------

    def fly_to(self, n):
        """Flight n, from the whole set."""
        self.n = n % len(FLIGHTS)
        _, x, y, end, self.pi, self.sights, self.last = FLIGHTS[self.n]
        self.goal = dec(x), dec(y)
        self.view = View(complex(HOME, 0), HOME_H / H, 1j)
        self.goal_w = self.view.where(*self.goal)       # where on the display it is at first
        self.lz0 = self.lz = math.log(HOME_H)           # the display's height in the plane, its logarithm
        self.lz1 = math.log(end)
        self.stage = 0          # 0 the whole set, 1 on the way, 2 there, 3 once around it, 4 on the way back
        self.stage_s = 0.0
        self.own = False        # the user flies
        self.drift = self.shift0 = None
        self._forget(0)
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
        busy = self._moving() and not self.playing or self.next is not None     # (the way back is no work)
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

    # --- the way in, kept -------------------------------------------------------------

    def _forget(self, n):
        """Only the first n pictures of the way in stay."""
        self.playing = False
        self.next = None
        if self.trail[n:]:
            del self.trail[n:]
            if self.engine:
                self.engine.film(n)

    def _keep(self):
        """After a frame: what is shown becomes the next picture of the way in,
        if it is half as wide as the last. Those that do not hold it have to go:
        it was backed out of them, or moved."""
        v, trail, now = self.view, self.trail, time.ticks_ms()
        if self.own:
            n = len(trail)
            while n and (trail[n - 1].k < v.k * 0.999 or not trail[n - 1].holds(v)):
                n -= 1
            if n < len(trail):
                self._forget(n)
                self.t_trail = now
            if time.ticks_diff(now, self.t_trail) < SHOT_S * 1000 or not (self.more or self._moving()):
                return
        elif not self.stage and self.more:
            return
        if not trail or v.k <= trail[-1].k * 0.5:
            self._add(1 if len(trail) >= SHOTS_FULL else 2)
            self.t_trail = now

    def _add(self, size):
        """What is shown, as the last of them. Returns whether it is there: not
        if a part of it is still to come, or there is no room."""
        trail = self.trail
        out = None
        if len(trail) >= SHOTS:         # the one goes that leaves the smallest gap
            out = min(range(SHOTS_FULL, len(trail) - 1), key=lambda i: trail[i - 1].k / trail[i + 1].k)
        n = len(trail)
        there = self.engine.film(n, out, size, n - (out is not None))
        if out is not None:
            del trail[out]
        if there <= len(trail):
            return False
        trail.append(self.view.copy())
        trail[-1].shift = self.shift
        return True

    # --- back out by itself -------------------------------------------------------------

    # All of it is made of pictures: those kept on the way in, and, for the slow
    # beginning, new ones of the same places that were made at leisure.

    def _holder(self):
        """The number of the last of them that shows more than is shown now."""
        n = len(self.trail)
        while n and self.trail[n - 1].k <= self.view.k * 1.001:
            n -= 1
        return n - 1

    def _run_back(self, s):
        """The colours, s seconds after they began to run back."""
        if self.shift0 is None:
            self.shift0 = self.shift
        i = self._holder()
        if i >= 0:
            self.shift = _turn(self.shift0, self.trail[i].shift, ease(min(1.0, s / COLOURS_S)))

    def _ready(self):
        """What is shown becomes the first picture of the way out."""
        v, n = self.view, self._holder() + 1
        self._forget(n)
        self.out = n - 1                # the next one that holds it
        home = View(complex(HOME, 0), HOME_H / H, 1j)
        if n == 0 and (home.k < v.k * 1.3 or not home.holds(v)):
            return                      # (nothing to play: _over)
        if self._add(2):
            self.here = self.trail[-1]
            self.here.good = True
            self.playing = True

    def _let_go(self):
        if not self.playing:
            self._ready()
        self.drift = 0.0
        self.waited = 0.0
        self.pace = 0.0
        if not self.playing:
            self.here = self.view.copy()
        self.want = None

    def _catch(self):
        """A touch: from here on it is the user's."""
        if self.playing:
            self.soft = True            # from the film to a picture of its own
        if self.playing or self.drift is not None:
            self._forget(self._holder() + 1)
        self.drift = None

    def _aim(self):
        """The next picture to make: the first on the way that was not made at
        leisure yet, or one in between if that is too far. But a gap so wide
        that the way would stop there comes first, once the next one is there."""
        trail, v = self.trail, self.view
        home = View(complex(HOME, 0), HOME_H / H, 1j)
        far = self.pace * (1.5 * self._cost() + 0.3) if self.drift is not None else 0
        k = v.k * math.exp(far)         # one before that would come too late
        a, i, ahead = self.here, self.out, 0
        while i >= 0 and trail[i].k <= a.k * FAR and (
                trail[i].k < max(k, a.k * 1.3) or trail[i].good and trail[i].k <= max(k, a.k) * 2.7):
            a = trail[i]
            i -= 1
            ahead += a.good
        c, j = a, i
        while j >= 0 and trail[j].k <= c.k * FAR:
            c = trail[j]
            j -= 1
        d = trail[j] if j >= 0 else home
        gap = d.k > c.k * FAR and (j >= 0 or home.holds(c))
        out = False
        if gap and (ahead or (self.drift or 0) > 5):
            a, b, i = c, d, j
            k = min(math.sqrt(a.k * b.k), a.k * 0.9 * FAR)
        else:
            b = trail[i] if i >= 0 else home
            if ahead >= AHEAD or far > 1.2 or a.k > home.k * 0.8 or i < 0 and not home.holds(a):
                return                  # (when it is fast, what was kept will do)
            k = max(k, a.k * 1.3)
            if b.k <= k * 2.7:
                out = i >= 0
                k = b.k
            else:
                k = max(k, a.k * 2)
        if k == b.k:
            p = b.copy()
        else:
            p = View(0j, 1.0, 1j)
            p.between(a, b, k)
        p.shift = a.shift if i < 0 else b.shift if out else \
            _turn(a.shift, b.shift, math.log(p.k / a.k) / math.log(b.k / a.k))
        p.good = True
        self.next = p, i if out else i + 1, out
        self.engine.next(p)

    def _make(self, said):
        """After a frame of the film: is the picture that is being made there?"""
        trail, v = self.trail, self.view
        if self.next:
            p, i, out = self.next
            late = self.drift is not None and math.log(p.k / v.k) < 0.8 * self.pace + 0.02
            if said[4] >= 1 and (late or not said[1] & 2):
                n = self.engine.film(len(trail), i if out else None, 2, i)
                if n == len(trail) + (not out):
                    if out:
                        trail[i] = p
                    else:
                        trail.insert(i, p)
                        self.out += 1
                elif out and n == len(trail) - 1:
                    del trail[i]        # (no room for the new one)
                    self.out -= 1
                self.next = None
            elif p.k <= v.k * 1.05:
                self.next = None        # too late
        if not self.next:
            self._aim()

    def _reach(self, far):
        """How far out there are pictures, none more than `far` times the one
        before (0: only those made at leisure), as a power of e from here."""
        a, i = self.here, self.out
        while i >= 0 and self.trail[i].k <= a.k * (far or 2.7) and (far or self.trail[i].good):
            a = self.trail[i]
            i -= 1
        return math.log(a.k / self.view.k)

    def _back_out(self, dt):
        if not self.playing:
            return self._over(dt)
        v, trail = self.view, self.trail
        good = self._reach(0)
        wait = self.next is not None and self.waited <= WAIT_S      # (if there is one to wait for)
        if self.drift or good > 0.3 or not wait:
            self.drift += dt
        self.waited += dt
        t = self.drift - NUDGE_S
        want = min(FASTEST, NUDGE * math.exp(t / FASTER_S)) if t > 0 else NUDGE * ease(self.drift / NUDGE_S)
        if t <= 5:
            want = min(want, max(good, 0 if wait else 0.3))
        reach, top = self._reach(FAR), trail[0]
        end = reach >= math.log(top.k / v.k) - 1e-9 and (top.k > 0.8 * HOME_H / H or not View(complex(HOME, 0), HOME_H / H, 1j).holds(top))
        want = min(want, 1.2 * reach + 0.05 * end)
        left = math.log(HOME_H / H / v.k)
        self.pace += (want - self.pace) * min(1.0, dt / 0.4)
        go = min(self.pace, left + 0.12) * dt
        k = v.k * math.exp(go if end else min(go, 0.999 * reach))
        n = self.out
        while self.out >= 0 and k >= trail[self.out].k:
            self.here = trail[self.out]
            self.out -= 1
        if n != self.out:               # what lies behind it is done with
            del trail[self.out + 2:]
            self.engine.film(len(trail))
        if k >= HOME_H / H * 0.999:
            self.fly_to(self.n + 1)
        elif self.out >= 0:
            a, b = self.here, trail[self.out]
            v.between(a, b, k)
            self.shift = _turn(a.shift, b.shift, math.log(k / a.k) / math.log(b.k / a.k))
        else:                           # the last bit, or it is beside the whole set
            self._forget(0)
            self.soft = True
            self.here = v.copy()
            self.pace = 0.0

    def _over(self, dt):
        """From near the whole set, or beside it, over to it."""
        v, a = self.view, self.here
        home = View(complex(HOME, 0), HOME_H / H, 1j)
        far = math.log(home.k / a.k)
        self.drift += dt
        self.pace = min(1.0, self.pace + dt / (5 + abs(far) / 2))
        g = ease(self.pace)
        v.k = a.k * math.exp(far * g)
        w = g if abs(far) < 0.1 else (v.k - a.k) / (home.k - a.k)
        v.x, v.y = a.x + fix(flt(home.x - a.x) * w), a.y + fix(flt(home.y - a.y) * w)
        v.u = a.u * cmath.rect(1, cmath.phase(home.u / a.u) * g)
        if self.pace >= 1:
            self.fly_to(self.n + 1)

    def _around(self):
        """What it takes to turn the picture at the end, all of it made before:
        one that lies on its side, and one that is wide enough for the corners.
        What was kept on the way in is coarse there."""
        v = self.view
        wide, side = v.copy(), v.copy()
        # (every second point of every second row, where all would take too long;
        # and there the first one reaches into the corners by itself)
        self.part = 1 if self._cost() < 3 else 0.27
        wide.k *= 2.1
        side.k *= 1.004 if self.part == 1 else 2.0
        side.u *= 1j
        wide.shift = side.shift = self.shift
        self.todo = [side, wide]
        self.side = None
        self.turn = None

    def _around_make(self, said):
        trail = self.trail
        if self.next and said[4] >= self.part and (self.part < 1 or not said[1] & 2):
            p = self.next[0]
            self.next = None
            i = len(trail) - 1
            if self.side is None:
                self.side = p
            else:
                i -= self.side in trail
                while trail[i - 1].k < p.k * 0.95:      # it is better than those
                    i -= 1
                    del trail[i]
                    self.engine.film(len(trail) + 1, i)
            if self.engine.film(len(trail), None, 2, i) > len(trail):
                trail.insert(i, p)
        if not self.next and self.todo:
            p = self.todo.pop(0)
            self.next = p, 0, False
            self.engine.next(p)

    def _around_done(self):
        self.next = None
        self.todo = []
        if self.side in self.trail:
            i = self.trail.index(self.side)
            del self.trail[i]
            self.engine.film(len(self.trail) + 1, i)

    def _fly(self, dt):
        self.stage_s += dt
        name = FLIGHTS[self.n][0]
        if self.stage == 0:
            if self.stage_s > 1.0 and not self.want:
                self.want = ("The Mandelbrot Set", "tap: next place     hold: fly yourself" if self.hint else "on the way to " + name)
            if self.stage_s > WHOLE_S:
                self.stage = 1
                self.hint = False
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
                want = self.last, "zoomed in " + times(HOME_H / math.exp(self.lz1))
            self.want = want
            self.pace = min(1.0, self.pace + dt / FLY_EASE)
            lz = self.lz - min(rate * self._slow() * ease(self.pace), 0.35 * left + 0.02) * dt
            if lz <= self.lz1:
                lz = self.lz1
                self.stage = 2
                self.stage_s = 0.0
            self._at(lz)
        elif self.stage == 2:
            # (not before the picture is finished, or, where that takes long, half finished)
            if self.stage_s > STAY_S and (not self.more or self.stage_s > 3 * STAY_S and not self.said[1] & 4):
                if self.want and self.trail and self.trail[0].k > 0.99 * HOME_H / H and self._add(2):
                    self.playing = True
                    self.stage = 3
                    self.stage_s = 0.0
                    self._around()
                else:
                    self.want = None
                    if self.lab <= 0:
                        self.fly_to(self.n + 1)
        elif self.stage == 3:
            v = self.view
            if not self.playing:
                self.fly_to(self.n + 1)
            elif self.turn is None:
                if self.side or self.stage_s > SIDE_S:
                    self.turn = 0.0
                    v.k *= 1.0002       # (between the two that were made for it)
            else:
                self.turn += dt
                u = min(1.0, self.turn / TURN_S)
                v.u = cmath.rect(1, math.pi * (0.5 + 2 * ease(u)))
                v.hold(self.goal, 0j)
                if u > 0.65:
                    self.want = None
                if u >= 1:
                    v.u = 1j
                    self._around_done()
                    self.stage = 4
                    self.stage_s = 0.0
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
        self.trail.clear()      # it has none of them
        self.playing = False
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
        if self.own:
            self._catch()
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
            name = LAST if self.want[0] == self.last else self.want[0]
        self.sound.frame(self.n, OWN if self.own else 2 if self.stage == 3 else self.stage, math.log(self.view.k * H), name)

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
            self.caught = self.drift is not None
        if n and self.grab:
            if self.playing or self.drift is not None:
                self._catch()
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
            self.quick = was and not self.moved and not self.multi and not self.caught and time.ticks_diff(now, self.t_down) < TAP_MS
            if was and not self.quick:
                self.t_up = now
                self.want = "Zoomed in " + times(HOME_H / H / self.view.k), ""
            self.grab = False
            self.diving = 0
        self.nf = n
        self.shift0 = None
        return was or self.grab

    # --- frames ---------------------------------------------------------------------------------

    def _moving(self):
        return self.stage in (1, 3, 4) if not self.own else bool(self.diving or self.grab or self.drift is not None)

    def wait_ms(self):
        """How long the shell may sleep, counted from this frame's start."""
        if not self.engine or not self.engine.ok:
            return 1000
        return 16 if self.diving or self.drift is not None or 0 < self.lab < 1 or self.stage in (1, 3, 4) and not self.own else 33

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
            back = alone / 1000 - (ALONE_S - AHEAD_S - COLOURS_S)
            if back > 0 and not self.playing and self.drift is None:
                self._run_back(back)
            if self.drift is not None:
                self._back_out(dt)
            elif alone > ALONE_S * 1000:
                self._let_go()
            elif alone > (ALONE_S - AHEAD_S) * 1000 and not self.more and not self.playing:
                self._ready()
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
        if self.shift0 is None and not (self.playing and self.own):
            self.shift = (self.shift + 65536 / CYCLE_S * dt) % 65536
        cut, self.cut = self.cut, False
        if cut:
            self.shift = 0.0
            self.engine.palette(PALETTES[self.pi][1])
        soft, self.soft = cut or self.soft, False
        label = self._caption(dt)
        s = self.engine.ask(FRAME, self._moving(), int(self.next[0].shift if self.next else self.shift), soft, 2 if self.playing else 0, view=self.view, zoom=HOME_H / H / self.view.k, label=label)
        if s is None:
            self.redraw = True
            return self._broken()
        self.said = s
        if not self.playing and self.drift is None:
            self._keep()
        elif self.playing and self.own:
            self._make(s)
        elif self.playing and self.stage == 3:
            self._around_make(s)
        self._hear()
        self._pace()
        self.more = bool(s[1] & 2)
        if not (s[1] & 1 or self.redraw):
            return False
        self.redraw = False
        self.engine.picture(self.fb)
        self._meter()
        return True

    def _meter(self):
        """How far it is zoomed in, in the corner."""
        z = HOME_H / H / self.view.k
        if z < 1.5:
            return
        fb, t = self.fb, short(z)
        x, y = W - 28 - fb.measure(t, "sans")[0], 22
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 2), (1, 1)):
            fb.text(t, x + dx, y + dy, 0x101418, 1, None, "sans")
        fb.text(t, x, y, 0xD8DDE6, 1, None, "sans")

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
