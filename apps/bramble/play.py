# BRAMBLE DEEP without a picture: how Wren moves, and where the lifts and the
# creatures are. All of them are functions of the time alone, so a game can be
# played again from the same touches. No fbdev here: test/solve.py runs this
# file on the computer.
#
# Pixels; y grows downwards; (x, y) is where Wren's feet are.
import math

from .levels import (LW, World, AIR, ROCK, LADDER, PLAT, WATER, LAVA, SPIKES, CRUMB, SPRING, DRAFT,
                     ROLLER, PUFFER, RAY, DRIP, SAW, LEAPER, WISP, LURKER)

T = 50                          # a tile
HALF, TALL = 15, 76             # Wren: half as wide, and how high
RUN, CLIMB, SWIM = 285.0, 200.0, 215.0
GRAV, JUMP, FALL = 2250.0, 790.0, 900.0
BOUNCE = 1230.0
STEP = 1 / 60

ROLL = 560.0                    # a mine cart
HANG, HANGS = 118, 9.0          # hands this high above the feet; a pod carries this long

STAND, AIRBORNE, ONLADDER, SWIMMING, FLOATING, RIDING, HANGING = range(7)


def swing(u):
    """0 to 1 and back as u goes from 0 to 1, slow at both ends."""
    return 0.5 - 0.5 * math.cos(u * 6.283185)


def lift_at(l, t):
    """Where a lift's top left corner is."""
    k = swing(((t + l[6]) / l[5]) % 1.0)
    return (l[0] + (l[2] - l[0]) * k) * T, (l[1] + (l[3] - l[1]) * k) * T


def foe_at(f, t):
    """A creature now: (x, y, radius, u). Radius 0: harmless at the moment;
    u is for whoever draws it."""
    kind, x, y, a, b, ph = f
    cx, cy = x * T + 25, y * T + 25
    t += ph
    if kind == ROLLER:
        u = (t / b) % 1.0
        k = 1 - abs(2 * u - 1)
        return cx + (a - x) * T * k, cy + 4, 19, u
    if kind == PUFFER:
        u = (t / a) % 1.0       # small for the first half, then it swells and sheds
        r = 0 if u < 0.55 else 40 * min(1.0, (u - 0.55) * 8)
        return cx, cy + 6, r, u
    if kind == RAY:
        u = (t / b) % 1.0
        return cx + (a - x) * T * swing(u), cy + 26 * math.sin(t * 2.2), 20, u
    if kind == DRIP:
        u = (t / b) % 1.0       # it gathers, then falls
        if u < 0.45:
            return cx, cy - 18, 0, u
        s = (u - 0.45) * b
        yy = cy - 18 + 900 * s * s
        return cx, yy, 11 if yy < a * T + 40 else 0, u
    if kind == SAW:
        u = (t / b) % 1.0
        return cx + (a - x) * T * swing(u), cy + 4, 20, u
    if kind == LEAPER:
        u = (t / b) % 1.0
        if u > 0.5:
            return cx, cy + 30, 0, u
        k = u * 2
        return cx, cy + 20 - a * T * 4 * k * (1 - k), 15, u
    if kind == WISP:
        u = (t / b) % 1.0
        return cx + a * T * math.cos(u * 6.283185), cy + a * T * math.sin(u * 6.283185), 16, u
    u = (t / b) % 1.0           # LURKER: waits, darts, waits, comes back slowly
    k = 0.0 if u < 0.4 else ((u - 0.4) / 0.12 if u < 0.52 else (1.0 if u < 0.62 else 1 - (u - 0.62) / 0.38))
    return cx + (a - x) * T * k, cy, 20, u


def pod_at(p, t):
    return p[0] * T + 25 + 6 * math.sin(t * 1.1 + p[0]), p[1] * T + 25 + 10 * math.sin(t * 1.7 + p[1])


class Wren:
    """step() moves on by one sixtieth of a second and says what happened in
    self.did: "jump", "land", "spring", "splash", "stroke", "crumb", "board",
    "hop", "arrive", "grab", "pop", "crash"."""

    def __init__(self, world, x, y):
        self.w = world
        self.x, self.y = float(x), float(y)
        self.vx = self.vy = 0.0
        self.mode = AIRBORNE
        self.face = 1
        self.lift = -1
        self.coyote = 0.0       # may still jump, just off the edge
        self.want = 0.0         # jump was pressed a moment ago
        self.held = False
        self.rising = False     # in a jump that ends when the button is let go
        self.gone = {}          # crumbled tiles: when they give way
        self.did = None
        self.cart = self.pod = -1       # the one that carries Wren
        self.since = 0.0                # ... since when
        self.carts = tuple(c[0] * T + 25 for c in world.carts)
        self.used = {}                  # pods let go or burst: when
        self.crashed = False

    def near_carts(self):
        """Back at a beacon: every cart waits at the end that is nearer."""
        self.carts = tuple((c[0] if abs(c[0] * T - self.x) <= abs(c[1] * T - self.x) else c[1]) * T + 25
                           for c in self.w.carts)

    def ride(self, jump):
        """In a cart: it runs by itself, jump makes it hop."""
        dt = STEP
        c = self.w.carts[self.cart]
        end = (c[1] if self.face == (1 if c[1] > c[0] else -1) else c[0]) * T + 25
        self.vx += (self.face * ROLL - self.vx) * min(1.0, 3.0 * dt)
        x = self.x + self.vx * dt
        if self.blocked(x, self.y):
            self.crashed = True
            self.did = "crash"
            return
        self.x = x
        if self.want > 0 and self.coyote > 0:
            self.want = self.coyote = 0
            self.vy = -JUMP
            self.rising = True
            self.did = "hop"
        if self.rising and not jump and self.vy < -330:
            self.vy = -330.0
        if self.vy >= 0:
            self.rising = False
        self.coyote -= dt
        self.vy = min(FALL, self.vy + GRAV * dt)
        y = self.y + self.vy * dt
        if self.vy >= 0:
            f = self.footing(self.x, self.y - 1, y + 0.5)
            if f is not None:
                y = f
                self.vy = 0.0
                self.coyote = 0.09
        elif self.tile(self.x, y - TALL) == ROCK:
            y, self.vy = self.y, 0.0
        self.y = y
        if (self.x - end) * self.face >= 0 and self.coyote > 0:
            i = self.cart
            self.carts = self.carts[:i] + (end,) + self.carts[i + 1:]
            self.cart = -1
            self.mode = STAND
            self.vx = self.face * RUN
            self.did = "arrive"

    def hang(self, dx, dy, t):
        """Under a pod: up it goes, and the stick steers."""
        dt = STEP
        self.vx += (dx * 175.0 - self.vx) * min(1.0, 3.0 * dt)
        self.vy += ((-60.0 if dy > 0 else -140.0) - self.vy) * min(1.0, 3.0 * dt)
        x = self.x + self.vx * dt
        if self.blocked(x, self.y):
            self.vx = 0.0
        else:
            self.x = x
        self.y += self.vy * dt
        burst = self.tile(self.x, self.y - HANG - 34) == ROCK or t - self.since > HANGS
        if self.want > 0 or burst:
            self.want = 0
            self.used[self.pod] = t
            self.pod = -1
            self.mode = AIRBORNE
            self.vy = 0.0 if burst else -430.0
            self.rising = False
            self.did = "pop" if burst else "jump"

    def tile(self, x, y):
        tx, ty = int(x // T), int(y // T)
        v = self.w.at(tx, ty)
        if v == CRUMB:
            g = self.gone.get(ty * LW + tx)
            if g is not None and g < self.t < g + 3.0:
                return AIR
        return v

    def blocked(self, x, y):
        """Would rock be inside Wren at (x, y)?"""
        for yy in (y - 2, y - T, y - TALL):
            if self.tile(x - HALF, yy) == ROCK or self.tile(x + HALF - 0.01, yy) == ROCK:
                return True
        return False

    def footing(self, x, y0, y1):
        """The highest thing to stand on between y0 and y1 (feet going down)."""
        top = int(math.ceil(y0 / T - 0.02))
        row = top * T
        if row > y1:
            return None
        for xx in (x - HALF, x + HALF - 0.01):
            v = self.tile(xx, row + 1)
            if v in (ROCK, PLAT, CRUMB, SPRING):
                return row
            if v == LADDER and self.tile(xx, row - 1) != LADDER:
                return row
        return None

    def step(self, dx, dy, jump, t):
        self.t = t
        self.did = None
        dt = STEP
        w = self.w
        if jump and not self.held:
            self.want = 0.12
        self.held = jump
        self.want -= dt
        if dx:
            self.face = dx
        if self.mode == RIDING:
            return self.ride(jump)
        if self.mode == HANGING:
            return self.hang(dx, dy, t)
        if self.mode == STAND and dx:
            for i, c in enumerate(w.carts):
                e = self.carts[i]
                far = (c[1] if e == c[0] * T + 25 else c[0]) * T + 25
                if abs(self.x - e) < 14 and self.y == (c[2] + 1) * T and (far - e) * dx > 0:
                    self.mode = RIDING
                    self.cart = i
                    self.vy = 0.0
                    self.did = "board"
                    return
        elif self.mode == AIRBORNE:
            for i, p in enumerate(w.pods):
                if abs(p[1] * T - self.y) < 300 and t - self.used.get(i, -9) > 3:
                    px, py = pod_at(p, t)
                    if abs(px - self.x) < 40 and abs(py + 44 - (self.y - TALL)) < 34:
                        self.pod = i
                        self.since = t
                        self.mode = HANGING
                        self.vy *= 0.3
                        self.did = "grab"
                        return
        mid = self.tile(self.x, self.y - 40)
        wet = mid == WATER
        mode = self.mode

        # ladders
        if mode != ONLADDER and dy:
            up = self.tile(self.x, self.y - 30) == LADDER or self.tile(self.x, self.y - 6) == LADDER
            down = self.tile(self.x, self.y + 6) == LADDER
            if (dy < 0 and up) or (dy > 0 and down and (mode == STAND or up)):
                mode = ONLADDER
                self.vx = self.vy = 0.0
                self.lift = -1
        if mode == ONLADDER:
            cx = (self.x // T) * T + 25
            self.x += max(-4.0, min(4.0, cx - self.x))
            y = self.y + dy * CLIMB * dt
            if dy > 0:
                f = self.footing(self.x, self.y + 1, y)
                if f is not None and self.tile(self.x, f + 1) == ROCK:
                    self.y, self.mode = f, STAND
                    return
            if self.tile(self.x, y - TALL) == ROCK and dy < 0:
                y = self.y
            self.y = y
            if self.want > 0 and (dx or self.tile(self.x, y - 30) != LADDER):
                self.want = 0
                self.vx, self.vy = dx * RUN, -JUMP * 0.72
                self.mode = AIRBORNE
                self.rising = False
                self.did = "jump"
            elif self.tile(self.x, self.y - 2) != LADDER and self.tile(self.x, self.y + 2) != LADDER:
                self.mode = AIRBORNE
            elif dy < 0 and self.tile(self.x, self.y - 2) != LADDER:
                self.y = math.ceil(self.y / T - 0.2) * T
                self.vy = 0.0
                self.mode = STAND
            elif dx and not dy and self.want <= 0 and self.footing(self.x + dx * 20, self.y - 3, self.y + 3) is not None:
                self.mode = STAND
            else:
                self.mode = ONLADDER
            return

        # sideways
        speed = SWIM if wet else RUN
        grip = 14.0 if mode == STAND else (5.0 if wet else 9.0)
        self.vx += (dx * speed - self.vx) * min(1.0, grip * dt)
        push = py = 0.0
        if wet:
            tx, ty = self.x / T, (self.y - 40) / T
            for c in w.currents:
                if c[0] <= tx < c[2] + 1 and c[1] <= ty < c[3] + 1:
                    push, py = c[4], c[5]
        x = self.x + (self.vx + push) * dt
        if not self.blocked(x, self.y):
            self.x = x
        else:
            self.vx = 0.0

        # up and down
        if wet:
            if mode != SWIMMING:
                self.did = "splash"
                self.vy *= 0.35
            self.lift = -1
            self.vy += ((dy * SWIM if dy else 45.0) + py - self.vy) * min(1.0, 5.0 * dt)
            above = self.tile(self.x, self.y - TALL - 12)
            if self.want > 0:
                self.want = 0
                if above in (WATER, ROCK):
                    self.vy = -300.0
                    self.did = "stroke"
                else:
                    self.vy = -JUMP         # out of the water
                    self.rising = False
                    self.did = "splash"
            mode = SWIMMING
        elif mid == DRAFT:
            self.vy += ((-330.0 if dy <= 0 else 120.0) - self.vy) * min(1.0, 3.2 * dt)
            self.want = 0 if self.want > 0 else self.want
            mode = FLOATING
            self.lift = -1
        else:
            if mode == SWIMMING and self.vy < -80 and dy < 0 and self.vy > -JUMP * 0.6:
                self.vy = -80.0             # the head comes out; it takes a jump for the rest
            if mode == STAND:
                self.coyote = 0.09
            elif mode in (SWIMMING, FLOATING):
                mode = AIRBORNE
            self.coyote -= dt
            if self.want > 0 and self.coyote > 0:
                self.want = self.coyote = 0
                self.vy = -JUMP
                self.rising = True
                self.lift = -1
                mode = AIRBORNE
                self.did = "jump"
            if self.rising and not jump and self.vy < -330:
                self.vy = -330.0
            if self.vy >= 0:
                self.rising = False
            self.vy = min(FALL, self.vy + GRAV * dt)

        y = self.y + self.vy * dt
        if self.vy < 0:
            self.lift = -1
            if self.tile(self.x - HALF, y - TALL) == ROCK or self.tile(self.x + HALF - 0.01, y - TALL) == ROCK:
                y = self.y
                self.vy = 0.0
            self.y = y
            if mode == STAND:
                mode = AIRBORNE
        else:
            land = self.footing(self.x, self.y - 1, y + 0.5)
            on = -1
            for i, l in enumerate(w.lifts):
                if abs(l[0] * T - self.x) > 1200:
                    continue
                lx, ly = lift_at(l, t)
                if not lx - HALF < self.x < lx + l[4] * T + HALF:
                    continue
                px, py0 = lift_at(l, t - dt)
                if self.y <= py0 + 9 and y >= ly - (4 if self.lift == i else 0) and (land is None or ly < land):
                    if not self.blocked(self.x + lx - px, ly):
                        self.x += lx - px
                    land, on = ly, i
            if land is None or (wet and dy < 0):
                self.y = y
                if mode == STAND:
                    mode = AIRBORNE
                self.lift = -1
            else:
                self.y = land
                self.lift = on
                fell = self.vy
                self.vy = 0.0
                if wet:
                    self.mode = SWIMMING
                    return
                v0 = self.tile(self.x - HALF, land + 1)
                v1 = self.tile(self.x + HALF - 0.01, land + 1)
                if on < 0 and self.tile(self.x, land + 1) == SPRING:
                    self.vy = -BOUNCE
                    self.rising = False
                    self.mode = AIRBORNE
                    self.did = "spring"
                    return
                if on < 0:
                    for v, xx in ((v0, self.x - HALF), (v1, self.x + HALF - 0.01)):
                        if v == CRUMB:
                            k = int(land // T) * LW + int(xx // T)
                            g = self.gone.get(k)
                            if g is None or t > g + 3.0:
                                self.gone[k] = t + 0.55
                                self.did = "crumb"
                if mode != STAND and fell > 420:
                    self.did = "land"
                mode = STAND
        self.mode = mode

    def pricked(self, t, foes):
        """Does one of the creatures burst the pod that carries Wren?"""
        if self.mode != HANGING:
            return False
        for f in foes:
            if f[2] and (f[0] - self.x) ** 2 + (f[1] - self.y + HANG + 6) ** 2 < (f[2] + 24) ** 2:
                self.used[self.pod] = t
                self.pod = -1
                self.mode = AIRBORNE
                self.vy = 0.0
                self.rising = False
                return True
        return False

    def hurt(self, t, foes):
        """What ends it here, or None: a deadly tile, or one of `foes`
        (positions, as foe_at gives them)."""
        if self.crashed:
            return "crash"
        for xx in (self.x - 9, self.x + 9):
            v = self.tile(xx, self.y - 3)
            if v == LAVA:
                return "lava"
            if v == SPIKES and self.y % T > 18:
                return "spikes"
        x0, x1, y0, y1 = self.x - HALF, self.x + HALF, self.y - TALL + 4, self.y
        for f in foes:
            r = f[2]
            if r:
                dx = f[0] - max(x0, min(x1, f[0]))
                dy = f[1] - max(y0, min(y1, f[1]))
                if dx * dx + dy * dy < r * r:
                    return "foe"
        return None
