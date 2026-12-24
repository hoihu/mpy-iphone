# Shared pieces for the arcade games (games.py): input state, particles,
# viper sparks (vfx.py), floating text, screen shake, non-blocking haptics,
# best scores, and a few drawing helpers on top of fbdev's shapes
# (tri/quad/line/disc/ring/glow).
import json
import math
import random
import time
from array import array

try:
    import vfx              # viper effects; a MicroPython without them draws less
except Exception:
    vfx = None

W, H = 750, 1334

SCORES = ("/data/var/games.json", "/run/games.json")

rnd = random.random


def uniform(a, b):
    return a + (b - a) * rnd()


def lerp(a, b, t):
    return a + (b - a) * t


def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def mix(c0, c1, t):
    """Blend two 0xRRGGBB colours, t = 0..1."""
    t = clamp(t, 0.0, 1.0)
    r = int(((c0 >> 16) & 255) * (1 - t) + ((c1 >> 16) & 255) * t)
    g = int(((c0 >> 8) & 255) * (1 - t) + ((c1 >> 8) & 255) * t)
    b = int((c0 & 255) * (1 - t) + (c1 & 255) * t)
    return (r << 16) | (g << 8) | b


def scale(c, k):
    """Colour times k (0..1+), clipped."""
    r = min(255, int(((c >> 16) & 255) * k))
    g = min(255, int(((c >> 8) & 255) * k))
    b = min(255, int((c & 255) * k))
    return (r << 16) | (g << 8) | b


def hsv(h, s=1.0, v=1.0):
    h = (h % 1.0) * 6.0
    i = int(h)
    f = h - i
    p, q, t = v * (1 - s), v * (1 - s * f), v * (1 - s * (1 - f))
    r, g, b = ((v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q))[i % 6]
    return (int(r * 255) << 16) | (int(g * 255) << 8) | int(b * 255)


class Touch:
    """Finger state for a frame: down, x, y, and press/release edges."""

    def __init__(self):
        self.down = False
        self.x = W // 2
        self.y = H - 300
        self.pressed = False
        self.released = False
        self._was = False
        self._act = None        # follow(): the slot of the finger that plays,
        self._ref = {}          # where each finger was when last looked at,
        self._moved = 0         # and when the playing one last moved
        self.landed = []        # follow(): [x, y, ticks_ms] of every finger that
                                # landed, whichever plays; the game empties it

    def follow(self, points):
        """Take the finger that plays out of all on the glass ({slot: [x,
        y]}): a thumb may rest on the edge, hands change over. It is the
        one that landed or moved last; one that only rests does not count,
        and none takes over from a finger on the move."""
        ref = self._ref
        act = self._act
        now = time.ticks_ms()
        for s in list(ref):
            if s not in points:
                del ref[s]
        if act not in points:
            act = None
        if act is not None:
            p = points[act]
            q = ref[act]
            if abs(p[0] - q[0]) + abs(p[1] - q[1]) >= 4:
                self._moved = now
                q[0], q[1] = p[0], p[1]
        idle = act is None or time.ticks_diff(now, self._moved) > 150
        for s, p in points.items():
            if s == act:
                continue
            q = ref.get(s)
            if q is None:
                ref[s] = q = [p[0], p[1]]
                new = True
                if len(self.landed) < 8:
                    self.landed.append([p[0], p[1], now])
            else:
                new = abs(p[0] - q[0]) + abs(p[1] - q[1]) >= 16
            if new and idle:
                act = s
                idle = False
                self._moved = now
                q[0], q[1] = p[0], p[1]
        self._act = act
        if act is None:
            self.down = False
        else:
            self.update(True, points[act][0], points[act][1])

    def update(self, down, x, y):
        self.down = bool(down)
        if x is not None:
            self.x = x
        if y is not None:
            self.y = y

    def frame(self):
        """Call once per frame, before the game reads the edges."""
        self.pressed = self.down and not self._was
        self.released = self._was and not self.down
        self._was = self.down


class Buzz:
    """Haptic pulses that never block a frame: start now, stop in a later tick."""

    def __init__(self):
        self.h = None
        self.until = 0
        try:
            import haptic
            self.h = haptic._get()
            if not self.h.ok:
                self.h = None
        except Exception:
            self.h = None

    def pulse(self, ms=30, strength=0.8):
        if self.h is None:
            return
        try:
            val = max(0x88, min(0xFF, 0x80 + int(strength * 0x7F)))
            self.h.en.value(1)
            self.h.bus.writeto_mem(self.h.addr, 0x01, b"\x05")
            self.h.bus.writeto_mem(self.h.addr, 0x02, bytes([val]))
            self.until = time.ticks_add(time.ticks_ms(), ms)
        except Exception:
            self.h = None

    def tick(self):
        if self.until and time.ticks_diff(time.ticks_ms(), self.until) >= 0:
            self.stop()

    def stop(self):
        if self.h is None or not self.until:
            return
        self.until = 0
        try:
            self.h.bus.writeto_mem(self.h.addr, 0x02, b"\x80")
            self.h.bus.writeto_mem(self.h.addr, 0x01, b"\x40")
            self.h.en.value(0)
        except Exception:
            self.h = None


class Shake:
    def __init__(self):
        self.amp = 0.0
        self.x = 0
        self.y = 0

    def kick(self, amp):
        self.amp = max(self.amp, amp)

    def tick(self, dt):
        if self.amp < 0.5:
            self.amp = 0.0
            self.x = self.y = 0
            return
        self.x = int(uniform(-self.amp, self.amp))
        self.y = int(uniform(-self.amp, self.amp))
        self.amp *= math.exp(-dt * 9.0)


class Particles:
    """Sparks (streaks), dots, shards (spinning triangles), soft glows,
    rings and puffs (dust or smoke: a translucent disc that swells and
    fades). Each particle: [x, y, vx, vy, life, max_life, color, size, kind,
    angle, spin]."""

    SPARK, DOT, SHARD, GLOW, RING, PUFF = 0, 1, 2, 3, 4, 5

    def __init__(self, limit=420):
        self.p = []
        self.limit = limit
        self.gravity = 0.0
        self.drag = 1.5

    def add(self, x, y, vx, vy, life, color, size=4, kind=0, spin=0.0):
        if len(self.p) >= self.limit:
            self.p.pop(0)
        self.p.append([x, y, vx, vy, life, life, color, size, kind, rnd() * 6.28, spin])

    def burst(self, x, y, color, n=24, speed=520, life=0.7, size=4, kind=0, spread=6.2832, angle=0.0):
        for _ in range(n):
            a = angle + (rnd() - 0.5) * spread
            v = speed * (0.25 + 0.75 * rnd())
            self.add(x, y, math.cos(a) * v, math.sin(a) * v, life * (0.5 + 0.5 * rnd()),
                     color, size * (0.6 + 0.8 * rnd()), kind, uniform(-14, 14))

    def ring(self, x, y, color, radius=120, life=0.45, thick=6):
        # a shockwave: radius grows to `radius` over its life
        self.add(x, y, 0, 0, life, color, radius, self.RING, thick)

    def tick(self, dt):
        g = self.gravity * dt
        d = math.exp(-self.drag * dt)
        keep = []
        for q in self.p:
            q[4] -= dt
            if q[4] <= 0:
                continue
            q[2] *= d
            q[3] = q[3] * d + g
            q[0] += q[2] * dt
            q[1] += q[3] * dt
            q[9] += q[10] * dt
            keep.append(q)
        self.p = keep

    def draw(self, fb, ox=0, oy=0):
        cos, sin = math.cos, math.sin
        for q in self.p:
            x, y, vx, vy, life, ml, col, size, kind, ang, spin = q
            f = life / ml
            x += ox
            y += oy
            if kind == 0:     # spark: a streak along the velocity, fading
                c = scale(col, 0.35 + 0.65 * f)
                fb.line(x, y, x - vx * 0.035, y - vy * 0.035, c, max(1.5, size * f))
            elif kind == 1:   # dot
                fb.disc(x, y, max(1.0, size * f), scale(col, 0.4 + 0.6 * f))
            elif kind == 2:   # shard: a spinning triangle
                s = size
                c = scale(col, 0.45 + 0.55 * f)
                fb.tri(x + cos(ang) * s, y + sin(ang) * s,
                       x + cos(ang + 2.4) * s * 0.7, y + sin(ang + 2.4) * s * 0.7,
                       x + cos(ang + 4.0) * s * 0.9, y + sin(ang + 4.0) * s * 0.9, c)
            elif kind == 3:   # glow
                fb.glow(x, y, size * (0.6 + 0.4 * f), col, int(255 * f))
            elif kind == 5:   # puff
                fb.disc(x, y, size * (1.6 - 0.6 * f), col, int(150 * f))
            else:             # ring
                r = size * (1.0 - f * f)
                if r > spin:
                    fb.ring(x, y, r, spin * f + 1, col, int(230 * f))


# 256 sines in Q14, for the viper effects
SINT = array("h", [int(16383 * math.sin(i * 6.2832 / 256)) for i in range(256)])


class Sparks:
    """Hundreds of glowing sparks: a head and a streak each, added onto the
    picture, slowed by drag and pulled by gravity, fading as they die.
    Moved and drawn by viper machine code (vfx.py) in one call a frame; on
    a MicroPython without it, a few Particles stand in for them."""

    def __init__(self, cap=700):
        self.cap = cap
        self.n = 0
        self.gravity = 0.0      # px/s², down
        self.drag = 1.2         # speed lost a second (exponential)
        self.dt = 0.0
        if vfx is None:
            self.p = Particles(160)
            return
        self.p = None
        self.st = array("i", [0] * (cap * 6))
        self.col = array("I", [0] * cap)
        self.rng = array("I", [0x9E3779B9 ^ int(rnd() * 0xFFFF)])

    def burst(self, x, y, color, n=40, speed=600, life=0.8, spread=6.2832, angle=0.0):
        if self.p is not None:
            self.p.gravity = self.gravity
            self.p.burst(x, y, color, max(1, n // 4), speed, life, 3, 0, spread, angle)
            return
        self.n = vfx.sparks_burst(self.n, self.cap, int(n), self.st, self.col, self.rng, SINT, int(x), int(y),
                                  int(speed), int(life * 1000), int(spread * 40.743) & 511,
                                  int(angle * 40.743) & 255, color)

    def tick(self, dt):
        if self.p is not None:
            self.p.tick(dt)
        else:
            self.dt += dt

    def draw(self, fb, ox=0, oy=0):
        """Moves them by the time ticked since the last draw, then draws."""
        if self.p is not None:
            self.p.draw(fb, ox, oy)
            return
        ms = int(self.dt * 1000)
        self.dt = 0.0
        drag = int(256 * math.exp(-self.drag * ms / 1000.0))
        self.n = vfx.sparks_step(self.n, 0, 0, self.st, self.col, fb, fb.stride // 4, fb.height, ms,
                                 int(self.gravity * 256), drag)

    def clear(self):
        self.n = 0
        if self.p is not None:
            self.p.p = []


class Floaters:
    """Rising text: score popups and combo callouts."""

    def __init__(self):
        self.t = []

    def add(self, x, y, text, color, scale_=3, life=0.9):
        self.t.append([x, y, text, color, scale_, life, life])

    def tick(self, dt):
        keep = []
        for q in self.t:
            q[5] -= dt
            q[1] -= 90 * dt
            if q[5] > 0:
                keep.append(q)
        self.t = keep

    def draw(self, fb, ox=0, oy=0):
        for x, y, text, col, sc, life, ml in self.t:
            f = life / ml
            w = len(text) * 8 * sc
            c = scale(col, 0.3 + 0.7 * min(1.0, f * 2))
            fb.text(text, int(x - w / 2) + ox, int(y) + oy, c, sc)


def text_center(fb, s, y, color, sc=4, x=W // 2):
    w = len(s) * 8 * sc
    fb.text(s, x - w // 2, y, color, sc)


def neon_text(fb, s, y, color, sc=6, x=W // 2, glow=True):
    """Arcade title: pixel font with a soft glow behind it and a dark drop."""
    w = len(s) * 8 * sc
    x0 = x - w // 2
    if glow:
        for i in range(0, len(s), 2):
            fb.glow(x0 + i * 8 * sc + 4 * sc, y + 4 * sc, 7 * sc, scale(color, 0.55), 110)
    fb.text(s, x0 + sc // 2, y + sc // 2, scale(color, 0.25), sc)
    fb.text(s, x0, y, color, sc)


def text_center_font(fb, s, y, color, font="sans", x=W // 2):
    w, _ = fb.measure(s, font)
    fb.text(s, x - w // 2, y, color, 1, None, font)


class Best:
    """Best scores per game, kept on /data when it is mounted."""

    def __init__(self):
        self.s = {}
        for p in SCORES:
            try:
                with open(p) as f:
                    self.s = json.load(f)
                break
            except (OSError, ValueError):
                pass

    def get(self, name):
        return self.s.get(name, 0)

    def submit(self, name, score):
        if score <= self.get(name):
            return False
        self.s[name] = score
        for p in SCORES:
            try:
                with open(p, "w") as f:
                    json.dump(self.s, f)
                break
            except OSError:
                pass
        return True
