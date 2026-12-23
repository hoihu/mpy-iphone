# PRISM BREAK: a neon breakout for the arcade page (games.py).
#
# Slide the paddle with your finger, tap to launch. The paddle is elastic: it
# hangs on a spring from the finger (it lags, overshoots and wobbles) and its
# band dents where the ball lands. Move it as the ball hits and the ball takes
# spin: it curves in the air and kicks off the walls. Six hand-made levels
# (then they loop, faster): plain bricks, tough bricks that crack, steel that
# never breaks, bombs that blow up their neighbours (and chain), and rainbow
# prisms that always drop a capsule. Capsules: M multi-ball, W wide paddle,
# L lasers, F fireball (pierces), S slow motion, + extra life.
import math

import fbdev
from array import array
import gamekit
from gamekit import (W, H, Particles, Sparks, Floaters, SINT, clamp, hsv, mix, rnd, scale,
                     text_center, uniform, neon_text)

NAME = "PRISM BREAK"
TAG = "Neon breakout"
ACCENT = 0xFF2B8A
MUSIC = "prism"      # the arcade plays this track (music.py) with it
SCALE = (0, 2, 4, 7, 9, 12, 14, 16, 19, 21, 24)     # semitones: D major pentatonic, the music's key

COLS = 10
BW, BH = 64, 30
GAP = 6
LEFT = (W - (COLS * BW + (COLS - 1) * GAP)) // 2
TOP = 236
ROW = BH + 8
WALL_L, WALL_R, WALL_T = 18, W - 18, 150
PAD_Y = 1150
BALL_R = 12
# the elastic paddle: a spring from the finger (about 6 Hz, a little overshoot),
# and a band on it that dents where the ball lands and rings out
PAD_K, PAD_DAMP = 1500.0, 34.0
BAND_K, BAND_DAMP = 1900.0, 10.0
# spin, in radians a second that the ball's path turns (a curve ball)
SPIN_MAX = 1.3
SPIN_PAD = 0.0011       # per px/s that the paddle slides under the ball
SPIN_DECAY = 0.6        # a second, as the air slows it
SPIN_GRIP = 140.0       # px/s of kick off a wall per radian a second of spin
FLING = 0.22            # of the paddle's speed that it gives the ball
MIN_RISE = 0.36         # the ball never flies flatter than about 21 degrees
AUR_W, AUR_H, AUR_Y = W // 4 + 1, 112, WALL_T    # the aurora's buffer, and where it goes

PAL = {
    "a": 0xFF2B8A, "b": 0xFF7A1A, "c": 0xFFD23F, "d": 0x2BFF88,
    "e": 0x22E1FF, "f": 0x4A6BFF, "g": 0xB04BFF,
}

LEVELS = (
    ("SPECTRUM", (
        "..........",
        "gggggggggg",
        "ffffffffff",
        "eeeePPeeee",
        "dddddddddd",
        "cccccccccc",
        "bbbbbbbbbb",
        "aaaaaaaaaa",
    )),
    ("INVADER", (
        "..d....d..",
        "...d..d...",
        "..dddddd..",
        ".ddBddBdd.",
        "dddddddddd",
        "d.dddddd.d",
        "d.d....d.d",
        "...dd.dd..",
        "..........",
        "eeeeeeeeee",
    )),
    ("HEART", (
        ".aa....aa.",
        "aaaa..aaaa",
        "aaaaaaaaaa",
        "aaaaPaaaaa",
        ".aaaaaaaa.",
        "..aaaaaa..",
        "...aaaa...",
        "....aa....",
    )),
    ("FORTRESS", (
        "S.S.S.S.S.",
        "TTTTTTTTTT",
        "UgggBBgggU",
        "UffffffffU",
        "UeeePPeeeU",
        "SSSS..SSSS",
        "dddddddddd",
        "cccccccccc",
    )),
    ("DIAMOND", (
        "....PP....",
        "...feef...",
        "..fedde.f.",
        ".fedccdef.",
        "fedcBBcdef",
        ".fedccdef.",
        "..fedde.f.",
        "...feef...",
        "....ff....",
        "B........B",
    )),
    ("REACTOR", (
        "a.b.c.d.e.",
        ".a.b.c.d.e",
        "f.g.a.b.c.",
        ".f.g.a.b.c",
        "BBBBPBBBBB",
        "TTTTTTTTTT",
        "UUUUUUUUUU",
        "S.S.S.S.S.",
    )),
)

CAPS = {
    "M": (0x22E1FF, "MULTI"),
    "W": (0x2BFF88, "WIDE"),
    "L": (0xFF2B5A, "LASER"),
    "F": (0xFF7A1A, "FIRE"),
    "S": (0xB04BFF, "SLOW"),
    "+": (0xFFD23F, "1UP"),
}

_bg = {}
_sprites = {}
# each level has its own hue: the backdrop, lattice and lights take it on
LEVEL_HUE = (0.83, 0.36, 0.96, 0.62, 0.52, 0.08)


def background(level):
    """The level's backdrop: tinted gradient, soft lights and a lattice."""
    hue = LEVEL_HUE[level % len(LEVEL_HUE)]
    fb = _bg.get(hue)
    if fb is not None:
        return fb
    fb = fbdev.FB(None, W, H)
    top = hsv(hue, 0.7, 0.09)
    mid = hsv(hue + 0.08, 0.75, 0.16)
    fb.gradient(0, 0, W, H // 2, top, mid)
    fb.gradient(0, H // 2, W, H - H // 2, mid, hsv(hue, 0.6, 0.05))
    fb.glow(80, 240, 420, hsv(hue, 0.8, 0.28), 120)
    fb.glow(W - 60, H - 360, 460, hsv(hue + 0.5, 0.8, 0.22), 120)
    fb.glow(W // 2, H // 2, 300, hsv(hue + 0.1, 0.8, 0.18), 90)
    lat = hsv(hue, 0.5, 0.16)
    for i in range(-H, W + H, 90):
        fb.line(i, 0, i + H, H, lat, 1)
        fb.line(i, H, i + H, 0, lat, 1)
    # the floor under the paddle line, where the neon grid runs
    fb.gradient(0, PAD_Y + 40, W, H - PAD_Y - 40, hsv(hue, 0.7, 0.07), 0x020106)
    _bg[hue] = fb
    return fb


def brick_sprite(color, kind, hp):
    """A glossy brick, pre-rendered once per look."""
    key = (color, kind, hp)
    s = _sprites.get(key)
    if s is not None:
        return s
    s = fbdev.FB(None, BW, BH)
    if kind == "S":
        s.gradient(0, 0, BW, BH, 0xE4E8F4, 0x5A6274)
        s.line(10, BH, 26, 0, 0xFFFFFF, 6, 120)
        s.line(30, BH, 46, 0, 0xFFFFFF, 3, 90)
        s.frame(0, 0, BW, BH, 0x2A3040, 2)
        for x in (6, BW - 7):
            for y in (6, BH - 7):
                s.disc(x, y, 2.5, 0x2A3040)
    else:
        top = mix(color, 0xFFFFFF, 0.18)
        bot = scale(color, 0.6)
        if kind in "TU":
            top = scale(color, 0.7)
            bot = scale(color, 0.32)
        s.gradient(0, 0, BW, BH, top, bot)
        s.blend(3, 3, BW - 6, BH * 2 // 5, 0xFFFFFF, 38)
        s.rect(4, 3, BW - 8, 2, mix(color, 0xFFFFFF, 0.75))
        s.frame(0, 0, BW, BH, scale(color, 0.22), 2)
        s.frame(2, 2, BW - 4, BH - 4, mix(color, 0xFFFFFF, 0.1), 1)
        if kind in "TU":
            s.frame(4, 4, BW - 8, BH - 8, mix(color, 0xFFFFFF, 0.3), 2)
            dmg = (3 if kind == "U" else 2) - hp
            if dmg >= 1:
                s.line(12, 3, 24, 16, 0x080810, 2)
                s.line(24, 16, 20, 27, 0x080810, 2)
                s.line(24, 16, 40, 12, 0x080810, 2)
            if dmg >= 2:
                s.line(44, 3, 52, 18, 0x080810, 2)
                s.line(52, 18, 46, 27, 0x080810, 2)
        if kind == "B":
            s.gradient(0, 0, BW, BH, 0x501020, 0x200408)
            s.frame(0, 0, BW, BH, 0xFF3040, 2)
            for i in range(-BH, BW, 12):
                s.line(i, BH, i + BH, 0, 0x7A1A20, 3)
    _sprites[key] = s
    return s


class Game:
    def __init__(self, fb, kit):
        self.fb = fb
        self.kit = kit
        self.reset()

    def reset(self):
        self.level = 0
        self.loop = 0
        self.score = 0
        self.lives = 3
        self.over = False
        self.t = 0.0
        self.parts = Particles(520)
        self.parts.gravity = 1300
        self.parts.drag = 0.9
        self.sparks = Sparks(600)
        self.sparks.gravity = 1300
        self.sparks.drag = 1.0
        # the aurora behind the bricks: viper paints it at a quarter of the
        # resolution (vfx.aurora), every other frame, and it is scaled up
        # and added onto the backdrop
        self.aur = fbdev.FB(None, AUR_W, AUR_H) if gamekit.vfx else None
        self.aur_pal = array("I", [0] * 64)
        self.frame = 0
        self.text = Floaters()
        self.pad_x = W / 2
        self.pad_to = W / 2   # where the finger pulls it
        self.pad_v = 0.0
        self.pad_w = 170.0
        self.powers = {}      # name -> seconds left
        self.start_level()

    def start_level(self):
        name, rows = LEVELS[self.level % len(LEVELS)]
        self.level_name = name
        self.bg = background(self.level)
        self.hue = LEVEL_HUE[self.level % len(LEVEL_HUE)]
        c0 = hsv(self.hue, 0.85, 0.45)
        c1 = hsv(self.hue + 0.14, 0.55, 0.8)
        for i in range(64):
            f = i / 63.0
            self.aur_pal[i] = mix(0, c0, f * 2) if f < 0.5 else mix(c0, c1, (f - 0.5) * 2)
        self.bokeh = [[uniform(0, W), uniform(WALL_T, PAD_Y), uniform(12, 34), uniform(18, 60), rnd()]
                      for _ in range(16)]
        self.floor_pulse = 0.0
        self.grid = []
        self.left = 0
        for r, line in enumerate(rows):
            row = []
            for c, ch in enumerate(line):
                if ch == ".":
                    row.append(None)
                    continue
                if ch in PAL:
                    b = ["n", PAL[ch], 1]
                elif ch == "T":
                    b = ["T", hsv(r / 9.0, 0.7, 1.0), 2]
                elif ch == "U":
                    b = ["U", hsv(r / 9.0 + 0.5, 0.7, 1.0), 3]
                elif ch == "S":
                    b = ["S", 0xC0C8D8, 1]
                elif ch == "B":
                    b = ["B", 0xFF3040, 1]
                else:
                    b = ["P", 0xFFFFFF, 1]
                row.append(b)
                if b[0] != "S":
                    self.left += 1
            self.grid.append(row)
        self.balls = []
        self.caps = []
        self.lasers = []
        self.blasts = []      # [time, row, col]
        self.combo = 0
        self.held = True      # ball rides the paddle until a tap
        self.banner = 2.0
        self.clear_t = 0.0
        self.laser_cd = 0.0
        self.top_flash = 0.0
        self.flash_x = W / 2
        self.dent = 0.0       # the band's dent, px down, where the ball last landed
        self.dent_v = 0.0
        self.dent_x = 0.0
        self.powers = {}
        self.new_ball()

    def speed(self):
        s = 700 * (1 + 0.05 * (self.level % len(LEVELS)) + 0.15 * self.loop)
        if "S" in self.powers:
            s *= 0.62
        return min(s, 1150)

    def new_ball(self):
        # x, y, vx, vy, trail, spin (rad/s the path turns), the spin's angle (drawn)
        self.balls = [[self.pad_x, PAD_Y - BALL_R - 2, 0.0, 0.0, [], 0.0, 0.0]]
        self.held = True

    # ---------------------------------------------------------------- update
    def step(self, dt, touch):
        self.rung = 0           # bricks that rang this frame
        self.t += dt
        self.parts.tick(dt)
        self.sparks.tick(dt)
        self.text.tick(dt)
        self.banner = max(0.0, self.banner - dt)
        self.top_flash = max(0.0, self.top_flash - dt * 4)
        self.floor_pulse = max(0.0, self.floor_pulse - dt * 2.5)
        for b in self.bokeh:
            b[1] -= b[3] * dt
            b[0] += math.sin(self.t * 0.7 + b[4] * 6) * 8 * dt
            if b[1] < WALL_T - 40:
                b[1] = PAD_Y + 20
                b[0] = uniform(0, W)
        for k in list(self.powers):
            self.powers[k] -= dt
            if self.powers[k] <= 0:
                del self.powers[k]
        want_w = 260.0 if "W" in self.powers else 170.0
        self.pad_w += (want_w - self.pad_w) * min(1.0, dt * 8)

        lo, hi = WALL_L + self.pad_w / 2, WALL_R - self.pad_w / 2
        if touch.down:
            self.pad_to = touch.x
        self.pad_to = clamp(self.pad_to, lo, hi)
        self.spring(dt, lo, hi)
        if self.held:
            b = self.balls[0]
            b[0] = self.pad_x + 18
            b[1] = PAD_Y - BALL_R - 2
            if touch.released:
                self.held = False
                sp = self.speed()
                b[2], b[3] = sp * 0.34, -sp * 0.94
                # a flick as you let go sends it off spinning
                b[5] = clamp(-SPIN_PAD * self.pad_v, -SPIN_MAX, SPIN_MAX)
                self.kit.buzz.pulse(15, 0.5)
                self.kit.fx("wall", 0.4, 5)

        if self.clear_t > 0:
            self.clear_t -= dt
            if self.clear_t <= 0:
                self.level += 1
                if self.level % len(LEVELS) == 0:
                    self.loop += 1
                self.start_level()
            return

        # chained bomb blasts
        due = [q for q in self.blasts if q[0] <= self.t]
        if due:
            self.blasts = [q for q in self.blasts if q[0] > self.t]
            for _, r, c in due:
                self.explode(r, c)

        # lasers
        if "L" in self.powers:
            self.laser_cd -= dt
            if self.laser_cd <= 0:
                self.laser_cd = 0.22
                self.kit.fx("pip", 0.12)
                for dx in (-self.pad_w / 2 + 14, self.pad_w / 2 - 14):
                    self.lasers.append([self.pad_x + dx, PAD_Y - 10])
        keep = []
        for l in self.lasers:
            l[1] -= 1600 * dt
            r, c = self.cell(l[0], l[1])
            if r is not None and self.grid[r][c] is not None:
                self.hit(r, c, l[0], l[1])
                continue
            if l[1] > WALL_T:
                keep.append(l)
        self.lasers = keep

        if not self.held:
            fire = "F" in self.powers
            sp = self.speed()
            for b in self.balls:
                v = math.sqrt(b[2] * b[2] + b[3] * b[3]) or 1.0
                b[2] *= sp / v
                b[3] *= sp / v
                s = b[5]
                if s:
                    # the spin bends the path, and the air slowly takes it
                    ca, sa = math.cos(s * dt), math.sin(s * dt)
                    b[2], b[3] = b[2] * ca - b[3] * sa, b[2] * sa + b[3] * ca
                    b[5] = s * math.exp(-SPIN_DECAY * dt)
                    b[6] += s * 14 * dt
                self.keep_rising(b)
                n = int(sp * dt / 7) + 1
                for _ in range(n):
                    self.move(b, dt / n, fire)
                b[4].append((b[0], b[1]))
                if len(b[4]) > 9:
                    b[4].pop(0)
            lost = [b for b in self.balls if b[1] > H + 40]
            if lost:
                self.balls = [b for b in self.balls if b[1] <= H + 40]
                if not self.balls:
                    self.lose_life()

        # capsules
        keep = []
        hw = self.pad_w / 2
        for c in self.caps:
            c[1] += 330 * dt
            c[3] += dt
            if PAD_Y - 20 < c[1] < PAD_Y + 30 and abs(c[0] - self.pad_x) < hw + 30:
                self.catch(c[2])
                continue
            if c[1] < H + 40:
                keep.append(c)
        self.caps = keep

    def spring(self, dt, lo, hi):
        """The paddle on its spring from the finger, and the band's dent."""
        n = 4                   # small steps: a stiff spring and a long frame
        h = dt / n
        for _ in range(n):
            self.pad_v += (PAD_K * (self.pad_to - self.pad_x) - PAD_DAMP * self.pad_v) * h
            self.pad_x += self.pad_v * h
            self.dent_v -= (BAND_K * self.dent + BAND_DAMP * self.dent_v) * h
            self.dent += self.dent_v * h
        if self.pad_x < lo:
            self.pad_x = lo
            self.pad_v = abs(self.pad_v) * 0.3
        elif self.pad_x > hi:
            self.pad_x = hi
            self.pad_v = -abs(self.pad_v) * 0.3
        if abs(self.dent) < 0.3 and abs(self.dent_v) < 15:
            self.dent = self.dent_v = 0.0

    def keep_rising(self, b):
        """No ball flies (nearly) flat: it would cross the screen for ever."""
        sp = math.sqrt(b[2] * b[2] + b[3] * b[3]) or 1.0
        m = sp * MIN_RISE
        if abs(b[3]) < m:
            b[3] = m if b[3] > 0 else -m
            b[2] = math.sqrt(sp * sp - m * m) * (1 if b[2] >= 0 else -1)
            b[5] *= 0.5         # and the spin that turned it so gives up

    def grip(self, b, rx, ry, k=1.0):
        """A spinning ball that strikes a surface (towards rx, ry from its
        centre) grips it: it kicks off sideways along it, and loses spin."""
        s = b[5]
        if s:
            g = SPIN_GRIP * s * k
            b[2] += g * ry
            b[3] -= g * rx
            b[5] = s * (1 - 0.45 * k)
            self.keep_rising(b)

    def move(self, b, dt, fire):
        r = BALL_R
        # x axis
        b[0] += b[2] * dt
        if b[0] < WALL_L + r:
            b[0] = WALL_L + r
            b[2] = abs(b[2])
            self.grip(b, -1, 0)
            self.kit.fx("wall", 0.25)
        elif b[0] > WALL_R - r:
            b[0] = WALL_R - r
            b[2] = -abs(b[2])
            self.grip(b, 1, 0)
            self.kit.fx("wall", 0.25)
        hit = self.overlap(b[0], b[1])
        if hit is not None:
            rr, cc = hit
            if not fire or self.grid[rr][cc][0] == "S":
                b[0] -= b[2] * dt
                b[2] = -b[2]
                self.grip(b, -1 if b[2] > 0 else 1, 0, 0.6)
            self.hit(rr, cc, b[0], b[1], fire)
        # y axis
        b[1] += b[3] * dt
        if b[1] < WALL_T + r:
            b[1] = WALL_T + r
            b[3] = abs(b[3])
            self.grip(b, 0, -1)
            self.top_flash = 1.0
            self.flash_x = b[0]
            self.kit.fx("wall", 0.25, 2)
        hit = self.overlap(b[0], b[1])
        if hit is not None:
            rr, cc = hit
            if not fire or self.grid[rr][cc][0] == "S":
                b[1] -= b[3] * dt
                b[3] = -b[3]
                self.grip(b, 0, -1 if b[3] > 0 else 1, 0.6)
            self.hit(rr, cc, b[0], b[1], fire)
        # paddle
        hw = self.pad_w / 2
        if b[3] > 0 and PAD_Y - r <= b[1] <= PAD_Y + 14 and abs(b[0] - self.pad_x) <= hw + r:
            rel = clamp((b[0] - self.pad_x) / hw, -1.0, 1.0)
            ang = rel * 1.05
            sp = math.sqrt(b[2] * b[2] + b[3] * b[3])
            vx_in, vy_in = b[2], b[3]
            pv = self.pad_v
            # where it lands aims it; a paddle on the move flings it along
            b[2] = math.sin(ang) * sp + clamp(FLING * pv, -350.0, 350.0)
            b[3] = -math.cos(ang) * sp
            # the spin it brings grips the paddle, then the paddle sliding
            # under it (or it sliding over the paddle) spins it anew
            self.grip(b, 0, 1)
            spin = b[5] * 0.3 + SPIN_PAD * (0.5 * vx_in - pv)
            b[5] = clamp(spin, -SPIN_MAX, SPIN_MAX)
            v = math.sqrt(b[2] * b[2] + b[3] * b[3]) or 1.0
            b[2] *= sp / v
            b[3] *= sp / v
            self.keep_rising(b)
            b[1] = PAD_Y - r
            # the band gives under it, and rings
            self.dent_x = b[0] - self.pad_x
            self.dent_v += vy_in * 0.9
            if abs(b[5]) > 0.75:
                self.text.add(b[0], PAD_Y - 60, "CURVE", 0x22E1FF, 2, 0.6)
            if self.combo >= 4:
                self.text.add(self.pad_x, PAD_Y - 70, "COMBO x%d" % self.combo, 0xFFD23F, 3)
            self.combo = 0
            self.parts.burst(b[0], PAD_Y, 0x22E1FF, 8, 260, 0.35, 3, 0, 1.6, -1.5708)
            self.floor_pulse = 1.0
            self.kit.buzz.pulse(10, 0.4)
            self.kit.fx("pad", 0.6)

    def cell(self, x, y):
        c = int((x - LEFT) // (BW + GAP))
        r = int((y - TOP) // ROW)
        if 0 <= r < len(self.grid) and 0 <= c < COLS:
            cx = LEFT + c * (BW + GAP)
            cy = TOP + r * ROW
            if cx <= x <= cx + BW and cy <= y <= cy + BH:
                return r, c
        return None, None

    def overlap(self, x, y):
        r = BALL_R - 2
        g = self.grid
        c0 = int((x - r - LEFT) // (BW + GAP))
        c1 = int((x + r - LEFT) // (BW + GAP))
        r0 = int((y - r - TOP) // ROW)
        r1 = int((y + r - TOP) // ROW)
        for rr in range(max(0, r0), min(len(g), r1 + 1)):
            row = g[rr]
            by = TOP + rr * ROW
            if y + r < by or y - r > by + BH:
                continue
            for cc in range(max(0, c0), min(COLS, c1 + 1)):
                if row[cc] is None:
                    continue
                bx = LEFT + cc * (BW + GAP)
                if x + r >= bx and x - r <= bx + BW:
                    return rr, cc
        return None

    def hit(self, r, c, x, y, fire=False):
        b = self.grid[r][c]
        if b is None:
            return
        cx = LEFT + c * (BW + GAP) + BW / 2
        cy = TOP + r * ROW + BH / 2
        if b[0] == "S":
            self.parts.burst(x, y, 0xFFFFFF, 6, 300, 0.25, 2, 0)
            self.kit.buzz.pulse(8, 0.3)
            self.kit.fx("tink", 0.35)
            return
        b[2] -= 3 if fire else 1
        if b[2] > 0:
            self.parts.burst(cx, cy, b[1], 6, 220, 0.4, 7, 2)
            self.score += 10
            self.kit.fx("tink", 0.3, -6)
            return
        self.destroy(r, c)

    def destroy(self, r, c):
        b = self.grid[r][c]
        if b is None:
            return
        self.grid[r][c] = None
        self.left -= 1
        self.combo += 1
        cx = LEFT + c * (BW + GAP) + BW / 2
        cy = TOP + r * ROW + BH / 2
        col = b[1] if b[0] != "P" else hsv(self.t * 0.5)
        pts = (50 + 25 * min(self.combo, 12)) * (1 + self.loop)
        self.score += pts
        p = self.parts
        p.burst(cx, cy, col, 9, 420, 1.1, 9, 2)
        self.sparks.burst(cx, cy, mix(col, 0xFFFFFF, 0.5), 45, 560, 0.6)
        p.add(cx, cy, 0, 0, 0.3, col, 60, 3)
        p.ring(cx, cy, col, 90, 0.4, 3)
        if self.combo >= 3:
            self.text.add(cx, cy, str(pts), mix(col, 0xFFFFFF, 0.5), 2, 0.7)
        self.kit.buzz.pulse(12, 0.45)
        if self.rung < 3:
            # a bell, a step up the music's scale with every brick since the paddle
            self.kit.fx("chime", 0.5, SCALE[min(self.combo, len(SCALE)) - 1])
        self.rung += 1
        if b[0] == "B":
            self.blasts.append([self.t + 0.09, r, c])
        if b[0] == "P":
            self.drop(cx, cy, "MWLFS"[int(rnd() * 5)])
        elif rnd() < 0.09:
            self.drop(cx, cy, "MWLFS+"[min(5, int(rnd() * 5.3))])
        if self.left <= 0 and self.clear_t <= 0:
            self.level_clear()

    def explode(self, r, c):
        cx = LEFT + c * (BW + GAP) + BW / 2
        cy = TOP + r * ROW + BH / 2
        p = self.parts
        p.ring(cx, cy, 0xFF5030, 170, 0.45, 10)
        p.add(cx, cy, 0, 0, 0.4, 0xFF4020, 150, 3)
        self.sparks.burst(cx, cy, 0xFFB040, 150, 850, 0.8)
        self.kit.shake.kick(16)
        self.kit.buzz.pulse(60, 1.0)
        self.kit.fx("boom", 0.7)
        for rr in range(r - 1, r + 2):
            for cc in range(c - 1, c + 2):
                if 0 <= rr < len(self.grid) and 0 <= cc < COLS:
                    nb = self.grid[rr][cc]
                    if nb is not None and nb[0] != "S":
                        self.destroy(rr, cc)

    def drop(self, x, y, k):
        self.caps.append([x, y, k, 0.0])

    def catch(self, k):
        col, label = CAPS[k]
        self.text.add(self.pad_x, PAD_Y - 90, label, col, 3, 1.0)
        self.parts.ring(self.pad_x, PAD_Y, col, 160, 0.4, 6)
        self.kit.buzz.pulse(25, 0.6)
        self.kit.fx("power", 0.5)
        self.score += 100
        if k == "M":
            extra = []
            for b in self.balls[:3]:
                for a in (-0.5, 0.5):
                    ca, sa = math.cos(a), math.sin(a)
                    extra.append([b[0], b[1], b[2] * ca - b[3] * sa, b[2] * sa + b[3] * ca, [], b[5], b[6]])
            if self.held:
                self.held = False
                sp = self.speed()
                self.balls[0][2], self.balls[0][3] = sp * 0.34, -sp * 0.94
                extra = [[self.balls[0][0], self.balls[0][1], -sp * 0.5, -sp * 0.86, [], 0.0, 0.0],
                         [self.balls[0][0], self.balls[0][1], sp * 0.1, -sp * 0.99, [], 0.0, 0.0]]
            for b in extra:
                self.keep_rising(b)     # turned by half a radian, one could fly flat
            self.balls += extra
        elif k == "+":
            self.lives = min(6, self.lives + 1)
        else:
            self.powers[k] = 12.0 if k != "S" else 9.0

    def lose_life(self):
        self.lives -= 1
        self.combo = 0
        self.powers = {}
        self.kit.shake.kick(18)
        self.kit.buzz.pulse(120, 1.0)
        self.kit.fx("lost", 0.6)
        self.sparks.burst(self.pad_x, PAD_Y, 0xFF2B5A, 140, 750, 1.0, 2.6, -1.5708)
        if self.lives <= 0:
            self.over = True
        else:
            self.new_ball()

    def level_clear(self):
        self.clear_t = 2.4
        bonus = 1000 * (1 + self.level)
        self.score += bonus
        self.text.add(W / 2, H / 2 + 80, "+%d" % bonus, 0xFFD23F, 4, 2.0)
        self.kit.buzz.pulse(80, 0.8)
        self.kit.fx("clear", 0.6)
        for i in range(8):
            self.sparks.burst(uniform(80, W - 80), uniform(250, 700), hsv(i / 8.0), 70, 650, 1.3)

    # ---------------------------------------------------------------- draw
    def draw(self):
        fb = self.fb
        fb.blit(self.bg, 0, 0)
        t = self.t
        self.draw_backdrop(fb, t)
        # neon walls; the top one flashes where the ball strikes it
        fb.rect(WALL_L - 6, WALL_T, 6, PAD_Y + 80 - WALL_T, 0x3A1A6A)
        fb.rect(WALL_R, WALL_T, 6, PAD_Y + 80 - WALL_T, 0x3A1A6A)
        f = self.top_flash
        fb.rect(WALL_L - 6, WALL_T - 6, WALL_R - WALL_L + 12, 6, mix(0x3A1A6A, 0xFFFFFF, f))
        if f > 0:
            fb.glow(self.flash_x, WALL_T - 3, int(70 * f) + 20, 0x8A4BFF, int(255 * f))

        # bricks
        g = self.grid
        hue = t * 0.35
        for r in range(len(g)):
            row = g[r]
            y = TOP + r * ROW
            for c in range(COLS):
                b = row[c]
                if b is None:
                    continue
                x = LEFT + c * (BW + GAP)
                k = b[0]
                if k == "P":
                    c0 = hsv(hue + c * 0.07 + r * 0.05)
                    c1 = hsv(hue + c * 0.07 + r * 0.05 + 0.25)
                    fb.gradient(x, y, BW, BH, c0, c1)
                    fb.blend(x + 2, y + 2, BW - 4, BH // 2 - 2, 0xFFFFFF, 90)
                    fb.glow(x + BW // 2, y + BH // 2, 46, c0, 90)
                else:
                    kind = "n" if k == "n" else k
                    fb.blit(brick_sprite(b[1], kind, b[2]), x, y)
                    if k == "B":
                        pul = 0.5 + 0.5 * math.sin(t * 7 + c)
                        fb.glow(x + BW // 2, y + BH // 2, int(26 + 10 * pul), 0xFF3020, 200)
                        fb.disc(x + BW // 2, y + BH // 2, 6, 0xFFD0A0)

        # capsules
        for cx, cy, k, ct in self.caps:
            col, _ = CAPS[k]
            fb.glow(cx, cy, 44, col, 150)
            fb.rrect(int(cx) - 34, int(cy) - 16, 68, 32, 16, scale(col, 0.4))
            fb.rrect(int(cx) - 30, int(cy) - 13, 60, 12, 6, mix(col, 0xFFFFFF, 0.4))
            fb.text(k, int(cx) - 8, int(cy) - 8, 0xFFFFFF, 2)

        for lx, ly in self.lasers:
            fb.glow(lx, ly, 18, 0xFF2040, 200)
            fb.rect(int(lx) - 2, int(ly) - 16, 4, 32, 0xFFD0D8)

        self.parts.draw(fb)
        self.sparks.draw(fb)

        # paddle
        px, hw = self.pad_x, self.pad_w / 2
        fb.glow(px - hw + 10, PAD_Y + 12, 50, 0x0A70A0, 200)
        fb.glow(px + hw - 10, PAD_Y + 12, 50, 0x0A70A0, 200)
        if self.dent == 0.0:
            fb.rrect(int(px - hw), PAD_Y, int(self.pad_w), 26, 13, 0x1C2A6A)
            fb.rrect(int(px - hw) + 3, PAD_Y + 3, int(self.pad_w) - 6, 9, 5, 0x6A8CFF)
            fb.rect(int(px - hw) + 16, PAD_Y + 22, int(self.pad_w) - 32, 3, 0x22E1FF)
        else:
            self.draw_band(fb, px, hw)
        if "L" in self.powers:
            for dx in (-hw + 14, hw - 14):
                fb.rect(int(px + dx) - 5, PAD_Y - 14, 10, 18, 0xFF2B5A)
        # reflection
        fb.blend(int(px - hw) + 10, PAD_Y + 40, int(self.pad_w) - 20, 8, 0x22E1FF, 40)

        # balls with glowing trails
        fire = "F" in self.powers
        core = 0xFF8A3A if fire else 0x22E1FF
        for b in self.balls:
            tr = b[4]
            n = len(tr)
            for i in range(n):
                tx, ty = tr[i]
                f = (i + 1) / (n + 1)
                fb.glow(tx, ty, int(8 + 16 * f), core, int(40 + 120 * f))
            fb.glow(b[0], b[1], 40, core, 230)
            fb.disc(b[0], b[1], BALL_R, 0xFFFFFF)
            # its spin, seen: a stripe that turns, and sparks that whirl round
            ca, sa = math.cos(b[6]), math.sin(b[6])
            fb.line(b[0] - ca * 8, b[1] - sa * 8, b[0] + ca * 8, b[1] + sa * 8, core, 3)
            k = abs(b[5]) / SPIN_MAX
            if k > 0.15:
                for j in (0.0, 2.094, 4.189):
                    fb.glow(b[0] + math.cos(b[6] + j) * 21, b[1] + math.sin(b[6] + j) * 21,
                            9, core, int(220 * k))
            if fire:
                fb.glow(b[0], b[1] + 4, 26, 0xFF3000, 200)

        self.text.draw(fb)
        self.draw_hud(fb)

    def draw_band(self, fb, px, hw):
        """The paddle with its band dented: a bump where the ball landed,
        the ends held stiffer."""
        d, dx = self.dent, self.dent_x
        w = self.pad_w * 0.35
        x0, span = px - hw + 13, self.pad_w - 26
        pts = []
        for i in range(9):
            x = x0 + span * i / 8
            u = (x - px - dx) / w
            e = (x - px) / hw
            pts.append((x, PAD_Y + 13 + d * math.exp(-u * u) * (1 - 0.7 * e * e)))
        for width, col, dy in ((26, 0x1C2A6A, 0), (9, 0x6A8CFF, -5.5)):
            r = width / 2
            for i in range(9):
                x, y = pts[i]
                fb.disc(x, y + dy, r, col)
                if i:
                    fb.line(pts[i - 1][0], pts[i - 1][1] + dy, x, y + dy, col, width)
        for i in range(1, 7):
            fb.line(pts[i][0], pts[i][1] + 10.5, pts[i + 1][0], pts[i + 1][1] + 10.5, 0x22E1FF, 3)

    def draw_backdrop(self, fb, t):
        hue = self.hue
        if self.aur is not None:
            # curtains of light, swaying
            self.frame += 1
            if self.frame % 2:
                gamekit.vfx.aurora(0, 0, 0, self.aur, AUR_W, AUR_H, SINT, self.aur_pal, int(t * 40))
            fb.sblit(self.aur, 0, AUR_Y, AUR_W * 4, AUR_H * 4, 2)
        # slow aurora: three big soft lights wandering behind the bricks
        for i in range(0 if self.aur is not None else 3):
            ax = W / 2 + math.sin(t * (0.13 + i * 0.05) + i * 2.1) * 300
            ay = 420 + math.sin(t * (0.09 + i * 0.04) + i * 1.3) * 260
            fb.glow(ax, ay, 210, hsv(hue + i * 0.09, 0.8, 0.34), 115)
        # rising bokeh
        for x, y, r, v, ph in self.bokeh:
            a = 0.5 + 0.5 * math.sin(t * 1.5 + ph * 6)
            fb.glow(x, y, int(r), hsv(hue + ph * 0.3, 0.6, 0.5), int(30 + 50 * a))
        # neon grid floor under the paddle, scrolling toward you
        top, bot = PAD_Y + 44, H
        vx = W / 2
        pulse = self.floor_pulse
        gc = hsv(hue, 0.85, 0.45 + 0.45 * pulse)
        for i in range(-8, 9):
            fb.line(vx + i * 30, top, vx + i * 150, bot, gc, 1.5)
        ph = (t * 0.6) % 1.0
        for k in range(7):
            f = ((k + ph) / 7.0) ** 2
            y = top + f * (bot - top)
            fb.rect(0, int(y), W, 1 + int(f * 2), gc)
        fb.rect(0, top, W, 2, hsv(hue, 0.6, 0.6 + 0.4 * pulse))
        if pulse > 0:
            fb.glow(self.pad_x, top + 30, int(160 + 80 * pulse), hsv(hue, 0.8, 0.6), int(200 * pulse))

    def draw_hud(self, fb):
        fb.text("%07d" % self.score, 28, 30, 0xFFFFFF, 4)
        fb.text("LEVEL %d  %s" % (self.level + 1, self.level_name), 30, 78, 0xFF8AC0, 2)
        for i in range(self.lives):
            fb.disc(W - 140 - i * 30, 98, 9, 0x22E1FF)
        # active capsules, with how long they have left
        x = 300
        for k in sorted(self.powers):
            if x > W - 230:
                break
            col, label = CAPS[k]
            left = self.powers[k]
            fb.rrect(x, 26, 96, 30, 15, scale(col, 0.3))
            fb.rect(x + 10, 50, int(76 * min(1.0, left / 12.0)), 3, col)
            fb.text(label[:5], x + 9, 31, col, 2)
            x += 104
        if self.held and self.banner <= 0:
            a = 0.5 + 0.5 * math.sin(self.t * 5)
            text_center(fb, "LIFT TO LAUNCH", PAD_Y + 90, scale(0x22E1FF, 0.4 + 0.6 * a), 3)
            if self.level == 0 and self.loop == 0:
                text_center(fb, "SWING THE PADDLE AS IT HITS: THE BALL CURVES", PAD_Y + 140,
                            0x6A8CFF, 2)
        if self.banner > 0:
            a = min(1.0, self.banner * 2, (2.0 - self.banner) * 4)
            neon_text(fb, "LEVEL %d" % (self.level + 1), 820, scale(0xFF2B8A, a), 7, glow=a > 0.5)
            text_center(fb, self.level_name, 900, scale(0xFFFFFF, a), 4)
        if self.clear_t > 0:
            a = min(1.0, (2.4 - self.clear_t) * 3)
            neon_text(fb, "CLEAR!", 760, scale(0xFFD23F, a), 10)


def preview(fb, x, y, w, h, t):
    fb.gradient(x, y, w, h, 0x0A0618, 0x180A2C)
    bw = (w - 40) // 6
    for r in range(4):
        for c in range(6):
            col = hsv(r / 6.0 + c * 0.03 + t * 0.05, 0.75, 1.0)
            bx = x + 20 + c * bw
            by = y + 24 + r * 26
            if (r * 6 + c + int(t * 2)) % 9 == 0:
                continue
            fb.gradient(bx + 2, by, bw - 4, 20, mix(col, 0xFFFFFF, 0.4), scale(col, 0.45))
    bx = x + w / 2 + math.sin(t * 2.3) * (w / 2 - 40)
    by = y + h - 70 - abs(math.sin(t * 3.1)) * (h - 190)
    for i in range(5):
        fb.glow(bx - i * 6, by + i * 8, 14 - i, 0x22E1FF, 160 - i * 25)
    fb.glow(bx, by, 26, 0x22E1FF, 230)
    fb.disc(bx, by, 8, 0xFFFFFF)
    px = x + w / 2 + math.sin(t * 2.3 - 0.4) * (w / 2 - 70)
    fb.rrect(int(px) - 50, y + h - 40, 100, 14, 7, 0x6A8CFF)
    fb.glow(px, y + h - 30, 40, 0x0A70A0, 180)
