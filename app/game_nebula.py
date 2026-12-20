# NEBULA STRIKE: a vertical sci-fi shooter for the arcade page (games.py).
#
# Your fighter flies just above your finger and fires on its own; tap the
# bomb button (bottom left) for a screen-clearing nova. The war runs through
# three sectors of space, each with its own nebula and planets, and a warp
# jump after every boss:
#
#   enemies   saucer swarms, diving darts, turrets, laser sentries that
#             charge a beam, space mines that blow up in chains, and
#             asteroids that split when shot
#   bosses    every fifth wave, in turn: LEVIATHAN (spinning arms, spirals),
#             HYDRA (a serpent whose armoured body shields its head) and
#             OVERMIND (a core behind six orbiting crystal shields); each
#             comes back stronger and in new colours
#   drops     S spread, R rapid, H shield, M homing missiles, D wing drones,
#             B an extra bomb
import math

import fbdev
from array import array
import gamekit
from gamekit import (W, H, Particles, Sparks, Floaters, clamp, hsv, mix, rnd, scale,
                     text_center, uniform, neon_text)

NAME = "NEBULA STRIKE"
TAG = "Sci-fi shooter"
ACCENT = 0x22E1FF
MUSIC = "nebula"     # the arcade plays this track (music.py), see Game.music

CYAN = 0x22E1FF
PINK = 0xFF2BD6
ORANGE = 0xFF7A1A
GREEN = 0x2BFF88
GOLD = 0xFFD23F
RED = 0xFF2040
WHITE = 0xF4F8FF

POWER = {
    "S": (CYAN, "SPREAD"),
    "R": (GOLD, "RAPID"),
    "H": (GREEN, "SHIELD"),
    "M": (ORANGE, "MISSILES"),
    "D": (0x9A7BFF, "DRONES"),
    "B": (PINK, "+1 BOMB"),
}

BOMB_BTN = (78, H - 92, 54)     # centre and radius of the bomb button

# The three sectors: name, nebula colours, background gradient, planet look
SECTORS = (
    ("VIOLET EXPANSE", (0x5A1890, 0x16207A, 0x007C8A, 0x9C1060, 0x2A2E9A, 0x3C0A60),
     (0x03030C, 0x0A0520), (0xC08AFF, 0x3A1470, 0xFFB0F0)),
    ("EMERALD DRIFT", (0x0A6A50, 0x0A3A6A, 0x2A8A3A, 0x066A7A, 0x103050, 0x3A6A10),
     (0x020A0A, 0x041A18), (0x7AF0C0, 0x0A4A3A, 0xC0FFE0)),
    ("CRIMSON VOID", (0x8A1A10, 0x6A0A3A, 0xA04A0A, 0x4A0A2A, 0x7A2A0A, 0x3A0A0A),
     (0x0A0204, 0x1A0408), (0xFFB070, 0x6A1A0A, 0xFFE0A0)),
)

BOSSES = ("LEVIATHAN", "HYDRA", "OVERMIND")
# per comeback, the bosses change colour: (main, glow, accent)
BOSS_TINTS = ((0xFF2BA0, 0x400828, CYAN), (0x22E1FF, 0x083048, GOLD), (0xFFD23F, 0x403008, PINK))

_neb = {}
_planets = {}


def nebula(sector):
    """A tileable nebula for a sector (top and bottom match), made once."""
    fb = _neb.get(sector)
    if fb is not None:
        return fb
    _, cols, (g0, g1), _ = SECTORS[sector]
    fb = fbdev.FB(None, W, H)
    fb.gradient(0, 0, W, H // 2, g0, g1)
    fb.gradient(0, H // 2, W, H - H // 2, g1, g0)
    for i in range(46):
        x = uniform(-100, W + 100)
        y = uniform(0, H)
        r = int(uniform(110, 330))
        c = cols[i % len(cols)]
        st = int(uniform(45, 95))
        for dy in (-H, 0, H):
            if -r < y + dy < H + r:
                fb.glow(x, y + dy, r, c, st)
    # dark dust lanes: soft, winding bands that cut through the glow
    for i in range(4):
        x, y = uniform(-200, 0), uniform(0, H)
        ang = uniform(-0.6, 0.6)
        for j in range(48):
            px = x + j * 22 * math.cos(ang)
            py = y + j * 22 * math.sin(ang) + math.sin(j * 0.25 + i) * 70
            for dy in (-H, 0, H):
                if -120 < py + dy < H + 120:
                    fb.disc(px, py + dy, 46 + 20 * math.sin(j * 0.4), g0, 14)
    for i in range(30):
        x, y = uniform(0, W), uniform(0, H)
        for dy in (-H, 0, H):
            if -60 < y + dy < H + 60:
                fb.glow(x, y + dy, int(uniform(20, 60)), 0x8080C0, 40)
    for i in range(420):
        b = int(uniform(40, 150))
        fb.rect(int(uniform(0, W)), int(uniform(0, H)), 1, 1, (b << 16) | (b << 8) | min(255, b + 40))
    _neb[sector] = fb
    return fb


def planet(sector):
    """A ringed planet sprite for a sector (black is transparent)."""
    fb = _planets.get(sector)
    if fb is not None:
        return fb
    light, dark, band = SECTORS[sector][3]
    S, r = 440, 150
    cx = cy = S // 2
    fb = fbdev.FB(None, S, S)
    tilt = -0.35

    def ring(front):
        # the ring is an ellipse; draw its back (upper) or front (lower) half
        for k in range(48):
            a0 = k * 6.2832 / 48
            a1 = a0 + 6.2832 / 48
            if (math.sin(a0) > 0) != front:
                continue
            for rr, c, wd in ((205, scale(band, 0.55), 10), (180, scale(band, 0.8), 14), (160, scale(band, 0.4), 6)):
                x0, y0 = math.cos(a0) * rr, math.sin(a0) * rr * 0.28
                x1, y1 = math.cos(a1) * rr, math.sin(a1) * rr * 0.28
                ca, sa = math.cos(tilt), math.sin(tilt)
                fb.line(cx + x0 * ca - y0 * sa, cy + x0 * sa + y0 * ca,
                        cx + x1 * ca - y1 * sa, cy + x1 * sa + y1 * ca, c, wd)

    ring(False)
    # sphere: concentric discs drifting toward the light (upper left)
    for k in range(32):
        f = k / 31.0
        rr = r * (1 - 0.92 * f)
        fb.disc(cx - 48 * f, cy - 48 * f, rr, mix(scale(dark, 0.6), light, f ** 1.4))
    # cloud bands, clipped to the disc row by row
    for b in range(7):
        y0 = cy - r + 20 + b * 40 + int(uniform(-6, 6))
        hgt = int(uniform(8, 18))
        for yy in range(y0, y0 + hgt):
            dy = yy + 0.5 - cy
            if dy * dy >= r * r:
                continue
            hw = math.sqrt(r * r - dy * dy)
            fb.blend(int(cx - hw), yy, int(2 * hw), 1, band if b % 2 else dark, 55)
    # terminator shadow on the lower right
    for k in range(10):
        f = k / 9.0
        fb.disc(cx + 70 + 40 * f, cy + 70 + 40 * f, r * (0.9 - 0.4 * f), 0x000000, 26)
    ring(True)
    _planets[sector] = fb
    return fb


class Enemy:
    def __init__(self, kind, x, y, hp, score):
        self.kind = kind
        self.x = x
        self.y = y
        self.hp = hp
        self.max_hp = hp
        self.score = score
        self.t = 0.0
        self.r = 30
        self.hit = 0.0      # white flash time
        self.vx = 0.0
        self.vy = 0.0
        self.x0 = x
        self.y0 = y
        self.ph = rnd() * 6.28
        self.state = 0
        self.fire = uniform(0.8, 2.5)
        self.dead = False
        self.spin = 0.0


class Game:
    def __init__(self, fb, kit):
        self.fb = fb
        self.kit = kit
        for s in range(len(SECTORS)):
            nebula(s)
            planet(s)
        self.reset()

    # ---------------------------------------------------------------- setup
    def reset(self):
        self.px, self.py = W / 2, H - 300.0
        self.pvx = 0.0
        self.bank = 0.0
        self.lives = 3
        self.bombs = 2
        self.bomb_touch = False
        self.shield = False
        self.invul = 1.5
        self.spread = 0
        self.rapid = 0.0
        self.missiles = 0.0
        self.drones = 0.0
        self.fire_cd = 0.0
        self.pew_t = 0.0        # when the guns were last heard
        self.tick_t = 0.0       # ... and a shot landing
        self.missile_cd = 0.0
        self.drone_cd = 0.0
        self.score = 0
        self.kills = 0
        self.mult = 1
        self.wave = 0
        self.wave_t = 0.0
        self.banner = 0.0
        self.queue = []         # [time, kind, args]
        self.enemies = []
        self.newborn = []       # enemies spawned mid-update (asteroid halves)
        self.shots = []         # [x, y, vx, vy, damage]
        self.homing = []        # [x, y, vx, vy, life]
        self.bullets = []       # [x, y, vx, vy, r, color]
        self.drops = []         # [x, y, kind, t]
        self.parts = Particles(520)
        self.sparks = Sparks(700)
        self.sparks.drag = 1.6
        self.parts.drag = 1.8
        self.text = Floaters()
        self.flash = 0.0
        self.flash_col = WHITE
        self.scroll = 0.0
        self.t = 0.0
        self.over = False
        self.dying = 0.0
        self.boss = None
        self.bosses = 0         # bosses met so far
        self.sector = 0
        self.warp = 0.0         # seconds of warp jump left
        self.planet_y = -460.0
        self.planet_x = W * 0.72
        self.planet_wait = 6.0
        self.stars = []
        self.vstars = None
        self.star_dt = 0.0
        self.star_boost = 1.0
        if gamekit.vfx:
            # viper moves and draws them (vfx.stars_step): so there can be
            # many more, in three layers of depth
            layers = ((170, 50, 1, 90), (110, 110, 1, 150), (60, 200, 2, 190), (20, 420, 3, 235))
            n = sum(k[0] for k in layers)
            st = array("i", [0] * (n * 4))
            i = 0
            for cnt, spd, size, b in layers:
                for _ in range(cnt):
                    st[i] = int(uniform(0, W - 2)) << 8
                    st[i + 1] = int(uniform(0, H - 1)) << 8
                    st[i + 2] = int(spd * uniform(0.8, 1.2) * 256)
                    st[i + 3] = (size << 8) | int(b * uniform(0.75, 1.0))
                    i += 4
            self.vstars = st
            self.nstars = n
            self.star_rng = array("I", [0x2545F491])
        else:
            for n, spd, size, b in ((70, 60, 1, 110), (40, 160, 2, 170), (18, 420, 3, 235)):
                for _ in range(n):
                    self.stars.append([uniform(0, W), uniform(0, H), spd * uniform(0.8, 1.2), size, b])
        self.dust = [[uniform(0, W), uniform(0, H), uniform(900, 1400), uniform(30, 70)] for _ in range(5)]
        self.next_wave()

    def music(self):
        """The track to play: the bosses have their own, from the warning
        until they blow up."""
        if self.boss is not None or (self.wave % 5 == 0 and self.queue):
            return "boss"
        return MUSIC

    # ---------------------------------------------------------------- waves
    def next_wave(self):
        self.wave += 1
        self.wave_t = 0.0
        self.banner = 2.2
        n = self.wave
        q = self.queue
        if n % 5 == 0:
            q.append([1.6, "boss", ()])
            self.kit.fx("alarm", 0.4)
            return
        d = 1 + 0.12 * n
        pat = n % 5
        if pat == 1:
            # two weaving saucer snakes, mines drifting between them
            for i in range(8 + n):
                q.append([0.5 + i * 0.32, "drone", (150, -40, 110, 1.6, 230 * min(1.6, d))])
                q.append([0.66 + i * 0.32, "drone", (W - 150, -40, 110, 1.6, 230 * min(1.6, d))])
            for i in range(2 + n // 4):
                q.append([1.5 + i * 1.7, "mine", (uniform(200, W - 200),)])
        elif pat == 2:
            # saucer grid that hovers and fires, then a dart strike
            cols = 5
            for r in range(2 + n // 4):
                for c in range(cols):
                    q.append([0.4 + r * 0.5 + c * 0.08, "grid", (110 + c * (W - 220) / (cols - 1), 170 + r * 110)])
            for i in range(3 + n // 2):
                q.append([4.5 + i * 0.45, "dart", (uniform(90, W - 90),)])
        elif pat == 3:
            # an asteroid field with darts hiding in it
            for i in range(4 + n // 2):
                q.append([0.3 + i * 0.9, "rock", (uniform(80, W - 80), 3)])
            for i in range(4 + n // 3):
                q.append([2.0 + i * 0.8, "dart", (uniform(90, W - 90),)])
        elif pat == 4:
            # laser sentries, turrets and a minefield
            for i in range(1 + n // 5):
                q.append([0.6 + i * 2.2, "sentry", (i % 2,)])
            for i in range(1 + n // 6):
                q.append([1.2 + i * 1.6, "turret", (uniform(140, W - 140),)])
            for i in range(4 + n // 3):
                q.append([1.0 + i * 0.7, "mine", (uniform(80, W - 80),)])
        else:
            # a big zig-zag swarm from both sides, and a turret
            for i in range(14 + n):
                side = i % 2
                q.append([0.4 + i * 0.22, "drone", (90 if side else W - 90, -40, 260, 0.9, 260 * min(1.7, d))])
            q.append([3.0, "turret", (W / 2,)])
            q.append([4.0, "sentry", (0,)])

    def spawn(self, kind, args):
        n = self.wave
        if kind == "drone":
            x, y, amp, w, vy = args
            e = Enemy("drone", x, y, 2 + n // 6, 100)
            e.vy = vy
            e.amp = amp
            e.w = w
        elif kind == "grid":
            x, y = args
            e = Enemy("drone", x, -40, 3 + n // 6, 120)
            e.state = 1        # flying to its slot
            e.tx, e.ty = x, y
        elif kind == "dart":
            (x,) = args
            e = Enemy("dart", x, -50, 2 + n // 8, 150)
            e.ty = uniform(180, 420)
            e.r = 28
        elif kind == "turret":
            (x,) = args
            e = Enemy("turret", x, -70, 10 + n, 400)
            e.ty = uniform(230, 400)
            e.r = 48
            e.fire = 1.2
        elif kind == "mine":
            (x,) = args
            e = Enemy("mine", x, -50, 3, 200)
            e.vy = uniform(70, 120)
            e.r = 26
        elif kind == "rock":
            x, size = args
            e = self.make_rock(x, -80, size, uniform(-60, 60), uniform(110, 190))
        elif kind == "sentry":
            (side,) = args
            e = Enemy("sentry", -60 if side == 0 else W + 60, uniform(240, 380), 7 + n // 3, 350)
            e.r = 36
            e.fire = 1.4
        else:
            btype = self.bosses % 3
            tier = self.bosses // 3
            hp = 170 + 45 * self.bosses
            e = Enemy("boss", W / 2, -260, hp, 5000 * (1 + self.bosses))
            e.btype = btype
            e.tint = BOSS_TINTS[(btype + tier) % 3]
            e.tier = tier
            e.ang = 0.0
            e.fire = 1.0
            e.fire2 = 2.0
            e.r = 120 if btype == 0 else (64 if btype == 1 else 80)
            if btype == 1:
                e.trail = [(W / 2, -260 - i * 4) for i in range(240)]
                e.body = []
                e.breath = 0.0
            elif btype == 2:
                e.shields = [[i * 1.0472, 14 + 4 * tier] for i in range(6)]
            self.bosses += 1
            self.boss = e
        self.enemies.append(e)

    def make_rock(self, x, y, size, vx, vy):
        r = (22, 38, 62)[size - 1]
        e = Enemy("rock", x, y, (1, 3, 7)[size - 1], (60, 90, 140)[size - 1])
        e.size = size
        e.r = r
        e.vx, e.vy = vx, vy
        e.spin = uniform(-2.5, 2.5)
        e.shape = [r * uniform(0.72, 1.08) for _ in range(9)]
        return e

    # ---------------------------------------------------------------- update
    def step(self, dt, touch):
        self.t += dt
        warp = self.warp
        if warp > 0:
            self.warp = max(0.0, warp - dt)
            # switch sectors in the white flash at the middle of the jump
            if warp > 1.6 >= self.warp:
                self.sector = (self.sector + 1) % len(SECTORS)
                self.flash = 1.0
                self.flash_col = WHITE
                self.planet_y = -460.0
                self.planet_wait = 2.0
                self.banner = 2.2
        boost = 1.0 + 14.0 * min(1.0, self.warp, 3.2 - self.warp) if self.warp > 0 else 1.0
        self.scroll = (self.scroll + 70 * boost * dt) % H
        self.star_dt += dt
        self.star_boost = boost
        for s in self.stars:
            s[1] += s[2] * boost * dt
            if s[1] > H:
                s[1] -= H
                s[0] = uniform(0, W)
        for d in self.dust:
            d[1] += d[2] * dt
            if d[1] > H + 100:
                d[1] = -100
                d[0] = uniform(0, W)
        if self.planet_wait > 0:
            self.planet_wait -= dt
        else:
            self.planet_y += 26 * boost * dt
            if self.planet_y > H + 460:
                self.planet_y = -460.0
                self.planet_x = uniform(0.15, 0.85) * W
                self.planet_wait = 20.0
        self.parts.tick(dt)
        self.sparks.tick(dt)
        self.text.tick(dt)
        self.flash = max(0.0, self.flash - dt * 2.5)
        self.banner = max(0.0, self.banner - dt)

        if self.dying > 0:
            self.dying -= dt
            if self.dying <= 0:
                self.over = True
            self._move_world(dt)
            return

        # the bomb button; a touch that starts on it does not move the ship
        bx, by, br = BOMB_BTN
        if touch.pressed and (touch.x - bx) ** 2 + (touch.y - by) ** 2 <= (br + 20) ** 2:
            self.bomb_touch = True
            if self.bombs > 0:
                self.bombs -= 1
                self.nova()
        if not touch.down:
            self.bomb_touch = False

        # the ship flies above the finger, eased
        if touch.down and not self.bomb_touch:
            tx, ty = touch.x, touch.y - 170
        else:
            tx, ty = self.px, self.py
        k = min(1.0, dt * 16)
        nx = self.px + (clamp(tx, 40, W - 40) - self.px) * k
        ny = self.py + (clamp(ty, 160, H - 90) - self.py) * k
        self.pvx = (nx - self.px) / max(dt, 1e-3)
        self.px, self.py = nx, ny
        self.bank += (clamp(self.pvx / 900, -1, 1) - self.bank) * min(1.0, dt * 10)
        self.invul = max(0.0, self.invul - dt)
        self.rapid = max(0.0, self.rapid - dt)
        self.missiles = max(0.0, self.missiles - dt)
        self.drones = max(0.0, self.drones - dt)

        if self.warp <= 0:
            self._guns(dt)

        # spawn queue and wave progress
        self.wave_t += dt
        due = [q for q in self.queue if q[0] <= self.wave_t]
        if due:
            self.queue = [q for q in self.queue if q[0] > self.wave_t]
            for q in due:
                self.spawn(q[1], q[2])
        if not self.queue and not self.enemies and self.wave_t > 1.0 and self.warp <= 0:
            self.next_wave()

        self._move_world(dt)
        self._collide()
        if self.newborn:
            self.enemies += self.newborn
            self.newborn = []

    def _guns(self, dt):
        self.fire_cd -= dt
        if self.fire_cd <= 0:
            self.fire_cd += 0.075 if self.rapid > 0 else 0.13
            self.fire_cd = max(self.fire_cd, 0.02)
            if self.t - self.pew_t >= 0.11:
                self.pew_t = self.t
                self.kit.fx("pew", 0.1, (3 if self.rapid > 0 else 0) + uniform(-0.7, 0.7))
            y = self.py - 56
            self.shots.append([self.px, y, 0.0, -1500.0, 1])
            if self.spread >= 1:
                self.shots.append([self.px - 22, y + 18, -190.0, -1450.0, 1])
                self.shots.append([self.px + 22, y + 18, 190.0, -1450.0, 1])
            if self.spread >= 2:
                self.shots.append([self.px - 34, y + 30, -420.0, -1350.0, 1])
                self.shots.append([self.px + 34, y + 30, 420.0, -1350.0, 1])
        if self.missiles > 0:
            self.missile_cd -= dt
            if self.missile_cd <= 0:
                self.missile_cd = 0.45
                self.kit.fx("missile", 0.3)
                for side in (-1, 1):
                    self.homing.append([self.px + side * 46, self.py + 10, side * 260.0, -260.0, 3.0])
        if self.drones > 0:
            self.drone_cd -= dt
            if self.drone_cd <= 0:
                self.drone_cd = 0.16
                for dx, dy in self.drone_pos():
                    self.shots.append([dx, dy - 20, 0.0, -1400.0, 1])

    def drone_pos(self):
        a = self.t * 3.2
        return [(self.px + math.cos(a + k) * 74, self.py + 10 + math.sin(a + k) * 26) for k in (0.0, math.pi)]

    def _move_world(self, dt):
        # player shots
        keep = []
        for s in self.shots:
            s[0] += s[2] * dt
            s[1] += s[3] * dt
            if -40 < s[1] and -20 < s[0] < W + 20:
                keep.append(s)
        self.shots = keep
        # homing missiles turn toward the nearest enemy
        keep = []
        for m in self.homing:
            m[4] -= dt
            best, bd = None, 1e12
            for e in self.enemies:
                d = (e.x - m[0]) ** 2 + (e.y - m[1]) ** 2
                if d < bd:
                    best, bd = e, d
            sp = math.sqrt(m[2] * m[2] + m[3] * m[3]) or 1.0
            if best is not None:
                ax, ay = best.x - m[0], best.y - m[1]
                al = math.sqrt(ax * ax + ay * ay) or 1.0
                turn = min(1.0, dt * 6)
                m[2] += (ax / al * sp - m[2]) * turn
                m[3] += (ay / al * sp - m[3]) * turn
            sp2 = min(1100.0, sp + 1400 * dt)
            v = math.sqrt(m[2] * m[2] + m[3] * m[3]) or 1.0
            m[2] *= sp2 / v
            m[3] *= sp2 / v
            m[0] += m[2] * dt
            m[1] += m[3] * dt
            if rnd() < 0.8:
                self.parts.add(m[0], m[1], uniform(-40, 40), uniform(-40, 40), 0.35, 0x8A8A9A, 4, 1)
            if m[4] > 0 and -60 < m[0] < W + 60 and -60 < m[1] < H + 60:
                keep.append(m)
        self.homing = keep
        # enemy bullets
        keep = []
        for b in self.bullets:
            b[0] += b[2] * dt
            b[1] += b[3] * dt
            if -40 < b[0] < W + 40 and -40 < b[1] < H + 40:
                keep.append(b)
        self.bullets = keep
        # drops drift down, and are pulled in when close
        keep = []
        for d in self.drops:
            d[3] += dt
            dx, dy = self.px - d[0], self.py - d[1]
            dist2 = dx * dx + dy * dy
            if dist2 < 220 * 220 and self.dying <= 0:
                k = 900 * dt / max(1.0, math.sqrt(dist2))
                d[0] += dx * k
                d[1] += dy * k
            else:
                d[1] += 150 * dt
            if d[1] < H + 40:
                keep.append(d)
        self.drops = keep
        # enemies
        px, py = self.px, self.py
        keep = []
        for e in self.enemies:
            e.t += dt
            e.hit = max(0.0, e.hit - dt)
            k = e.kind
            if k == "drone":
                if e.state == 1:    # grid drone flying to its slot
                    e.x += (e.tx - e.x) * min(1.0, dt * 3)
                    e.y += (e.ty - e.y) * min(1.0, dt * 3)
                    if abs(e.ty - e.y) < 4:
                        e.state = 2
                        e.t = 0
                elif e.state == 2:  # hovering, swaying, firing
                    e.x = e.tx + math.sin(self.t * 1.3 + e.ty * 0.02) * 50
                    e.y = e.ty + math.sin(self.t * 2.1 + e.tx * 0.01) * 12
                    e.fire -= dt
                    if e.fire <= 0:
                        e.fire = uniform(1.6, 3.4) / (1 + 0.06 * self.wave)
                        self.aimed(e.x, e.y + 20, 330 + 12 * self.wave, PINK)
                    if e.t > 13:
                        e.state = 3
                else:
                    if e.state == 3:  # leaving
                        e.y += 260 * dt
                    else:
                        e.y += e.vy * dt
                        e.x = e.x0 + math.sin(e.t * e.w * 2 + e.ph * 0.2) * e.amp
            elif k == "dart":
                if e.state == 0:
                    e.y += (e.ty - e.y) * min(1.0, dt * 4)
                    if e.t > 0.9:
                        e.state = 1
                        ang = math.atan2(py - e.y, px - e.x)
                        e.vx = math.cos(ang) * 80
                        e.vy = math.sin(ang) * 80
                else:
                    sp = math.sqrt(e.vx * e.vx + e.vy * e.vy)
                    acc = 1900 * dt
                    e.vx += e.vx / sp * acc
                    e.vy += e.vy / sp * acc
                    e.x += e.vx * dt
                    e.y += e.vy * dt
                    if rnd() < 0.7:
                        self.parts.add(e.x - e.vx * 0.03, e.y - e.vy * 0.03, -e.vx * 0.2 + uniform(-60, 60),
                                       -e.vy * 0.2 + uniform(-60, 60), 0.35, ORANGE, 3, 1)
            elif k == "turret":
                if e.y < e.ty and e.t < 12:
                    e.y += (e.ty - e.y) * min(1.0, dt * 2) + 20 * dt
                elif e.t > 12:
                    e.y += 160 * dt
                e.fire -= dt
                if e.fire <= 0 and e.y > 60:
                    e.fire = max(0.8, 1.9 - 0.05 * self.wave)
                    for i in (-1, 0, 1):
                        self.aimed(e.x, e.y, 360 + 10 * self.wave, GREEN, i * 0.16)
            elif k == "mine":
                e.y += e.vy * dt
                e.x += math.sin(e.t * 1.7 + e.ph) * 40 * dt
                e.spin += dt * (2 + 8 * e.state)
                if e.state == 0 and (e.x - px) ** 2 + (e.y - py) ** 2 < 170 * 170:
                    e.state = 1      # armed: it goes off shortly
                    e.fire = 0.7
                if e.state == 1:
                    e.fire -= dt
                    if e.fire <= 0:
                        e.hp = 0
                        self.kill(e)
                        continue
            elif k == "rock":
                e.x += e.vx * dt
                e.y += e.vy * dt
                e.spin += dt
                if e.x < e.r and e.vx < 0 or e.x > W - e.r and e.vx > 0:
                    e.vx = -e.vx
            elif k == "sentry":
                self._sentry(e, dt)
            else:
                self._boss(e, dt)
            if e.y > H + 120 or e.x < -220 or e.x > W + 220:
                if e.kind == "boss":
                    keep.append(e)
                continue
            keep.append(e)
        self.enemies = keep

    def _sentry(self, e, dt):
        # glide in, then hunt the player's column, charge a beam and fire it
        tx = clamp(self.px, 60, W - 60) if e.state in (0, 1) else e.x
        if e.state == 0:
            e.x += (tx - e.x) * min(1.0, dt * 2.5)
            if e.t > 1.4:
                e.state = 1
                e.fire = 0.0
        elif e.state == 1:          # tracking, slowly
            e.x += (tx - e.x) * min(1.0, dt * 1.2)
            e.fire += dt
            if e.fire > 1.6:
                e.state = 2
                e.fire = 0.0
        elif e.state == 2:          # charging: the beam is telegraphed
            e.fire += dt
            if e.fire > 0.9:
                e.state = 3
                e.fire = 0.0
                self.kit.shake.kick(6)
                self.kit.fx("pew", 0.5, -14)
        else:                       # firing
            e.fire += dt
            if e.fire > 0.75:
                e.state = 1
                e.fire = 0.0
        if e.t > 16:
            e.y -= 200 * dt
            if e.y < -80:
                e.y = H + 999       # gone

    def _boss(self, e, dt):
        if e.state == 0:
            e.y += (230 - e.y) * min(1.0, dt * 1.2)
            if e.btype == 1:
                e.trail.insert(0, (e.x, e.y))
                e.trail.pop()
                self._hydra_body(e)
            if e.y > 220:
                e.state = 1
            return
        if e.btype == 0:
            self._leviathan(e, dt)
        elif e.btype == 1:
            self._hydra(e, dt)
        else:
            self._overmind(e, dt)

    def _leviathan(self, e, dt):
        e.x = W / 2 + math.sin(e.t * 0.55) * 200
        e.y = 230 + math.sin(e.t * 0.9) * 30
        e.ang += dt * (1.2 if e.hp > e.max_hp * 0.4 else 2.0)
        e.fire -= dt
        spd = 300 + 10 * self.wave
        c0, _, c1 = e.tint
        if e.fire <= 0:
            phase = int(e.t / 6) % 3
            if e.hp < e.max_hp * 0.4:
                phase = 2 + int(e.t / 4) % 2
            if phase == 0:      # double spiral
                e.fire = 0.085
                for k in (0, math.pi):
                    a = e.ang * 2.2 + k
                    self.bullets.append([e.x + math.cos(a) * 60, e.y + math.sin(a) * 60,
                                         math.cos(a) * spd, math.sin(a) * spd, 10, c0])
            elif phase == 1:    # aimed fans
                e.fire = 0.8
                for i in range(-3, 4):
                    self.aimed(e.x, e.y + 60, spd + 40, GOLD, i * 0.13)
            elif phase == 2:    # rings
                e.fire = 1.3
                n = 22
                off = rnd()
                for i in range(n):
                    a = (i + off) * 6.2832 / n
                    self.bullets.append([e.x, e.y, math.cos(a) * spd * 0.8, math.sin(a) * spd * 0.8, 11, c1])
            else:               # spiral + aimed
                e.fire = 0.12
                a = e.ang * 3.1
                for k in (0, 2.094, 4.189):
                    self.bullets.append([e.x, e.y, math.cos(a + k) * spd, math.sin(a + k) * spd, 10, c0])
                if rnd() < 0.15:
                    self.aimed(e.x, e.y + 60, spd + 120, GOLD)

    def _hydra_body(self, e):
        # the body follows the head's path: every 18th recorded position
        e.body = [e.trail[k] for k in range(18, len(e.trail), 18)][:12]

    def _hydra(self, e, dt):
        # the head swims a figure eight; the body follows its trail
        e.x = W / 2 + math.sin(e.t * 0.7) * 250
        e.y = 330 + math.sin(e.t * 1.4) * 150
        e.trail.insert(0, (e.x, e.y))
        e.trail.pop()
        self._hydra_body(e)
        spd = 320 + 10 * self.wave
        c0, _, c1 = e.tint
        e.fire -= dt
        if e.fire <= 0 and e.body:
            # a random body segment spits an aimed shot
            e.fire = max(0.35, 0.9 - 0.04 * self.wave)
            bx, by = e.body[int(rnd() * len(e.body))]
            self.aimed(bx, by, spd * 0.9, c1)
        e.fire2 -= dt
        if e.breath > 0:
            # fire breath: a stream that sweeps across the screen
            e.breath -= dt
            e.ang += dt
            if int(e.breath * 20) != int((e.breath + dt) * 20):
                a = 1.5708 + math.sin(e.ang * 1.8) * 1.0
                self.bullets.append([e.x, e.y + 30, math.cos(a) * spd * 1.2, math.sin(a) * spd * 1.2, 12, ORANGE])
        elif e.fire2 <= 0:
            if e.hp < e.max_hp * 0.55 and rnd() < 0.5:
                e.breath = 2.4
                e.ang = 0.0
                e.fire2 = 4.0
            else:
                e.fire2 = 1.5
                for i in range(-2, 3):
                    self.aimed(e.x, e.y + 40, spd + 60, c0, i * 0.2)

    def shield_pos(self, e):
        out = []
        for s in e.shields:
            a = s[0] + e.ang
            out.append((e.x + math.cos(a) * 170, e.y + math.sin(a) * 110))
        return out

    def _overmind(self, e, dt):
        e.x = W / 2 + math.sin(e.t * 0.4) * 140
        e.y = 300 + math.sin(e.t * 0.8) * 40
        bare = not e.shields
        e.ang += dt * (2.2 if bare else 0.9)
        spd = 300 + 10 * self.wave
        c0, _, c1 = e.tint
        e.fire -= dt
        if e.fire <= 0:
            if bare:
                # exposed: a three-armed spiral and aimed bursts
                e.fire = 0.07
                a = e.ang * 2.6
                for k in (0, 2.094, 4.189):
                    self.bullets.append([e.x, e.y, math.cos(a + k) * spd, math.sin(a + k) * spd, 10, c0])
            else:
                e.fire = 1.7
                n = 16
                off = e.ang
                for i in range(n):
                    a = off + i * 6.2832 / n
                    self.bullets.append([e.x, e.y, math.cos(a) * spd * 0.75, math.sin(a) * spd * 0.75, 11, c0])
        e.fire2 -= dt
        if e.fire2 <= 0:
            e.fire2 = 0.9 if bare else 1.3
            if bare:
                for i in (-1, 0, 1):
                    self.aimed(e.x, e.y, spd + 140, c1, i * 0.1)
            else:
                for sx, sy in self.shield_pos(e):
                    if rnd() < 0.5:
                        self.aimed(sx, sy, spd, c1)

    def aimed(self, x, y, speed, color, off=0.0):
        a = math.atan2(self.py - y, self.px - x) + off
        self.bullets.append([x, y, math.cos(a) * speed, math.sin(a) * speed, 10, color])

    # ------------------------------------------------------------ collisions
    def _absorbed(self, x, y, dmg):
        """Shots stopped by boss armour (Hydra's body, Overmind's shields)."""
        b = self.boss
        if b is None or b.state == 0:
            return False
        if b.btype == 1:
            for bx, by in b.body:
                if (x - bx) ** 2 + (y - by) ** 2 < 34 * 34:
                    self.parts.add(x, y, uniform(-160, 160), uniform(40, 200), 0.2, b.tint[2], 2, 0)
                    return True
        elif b.btype == 2:
            for i, (sx, sy) in enumerate(self.shield_pos(b)):
                if (x - sx) ** 2 + (y - sy) ** 2 < 40 * 40:
                    s = b.shields[i]
                    s[1] -= dmg
                    if s[1] <= 0:
                        b.shields.pop(i)
                        col = b.tint[2]
                        self.parts.burst(sx, sy, col, 14, 520, 1.0, 10, 2)
                        self.parts.ring(sx, sy, col, 120, 0.4, 6)
                        self.parts.add(sx, sy, 0, 0, 0.3, col, 90, 3)
                        self.kit.shake.kick(9)
                        self.kit.buzz.pulse(40, 0.8)
                        self.kit.fx("pop", 0.5, -4)
                        self.score += 500
                        self.text.add(sx, sy, "500", col, 2, 0.8)
                    else:
                        self.parts.add(x, y, uniform(-160, 160), uniform(40, 200), 0.2, WHITE, 2, 0)
                        if self.t - self.tick_t >= 0.07:
                            self.tick_t = self.t
                            self.kit.fx("tink", 0.2)
                    return True
        return False

    def _collide(self):
        # shots and missiles vs enemies
        for name in ("shots", "homing"):
            group = getattr(self, name)
            keep = []
            missile = name == "homing"
            for s in group:
                dmg = 3 if missile else s[4]
                if self._absorbed(s[0], s[1], dmg):
                    if missile:
                        self.parts.ring(s[0], s[1], ORANGE, 60, 0.3, 4)
                    continue
                hit = None
                for e in self.enemies:
                    dx, dy = s[0] - e.x, s[1] - e.y
                    if dx * dx + dy * dy < (e.r + 8) * (e.r + 8):
                        hit = e
                        break
                if hit is None:
                    keep.append(s)
                    continue
                hit.hp -= dmg
                hit.hit = 0.06
                if self.t - self.tick_t >= 0.07:
                    self.tick_t = self.t
                    self.kit.fx("hit", 0.22, 6 if missile else 0)
                if missile:
                    self.parts.ring(s[0], s[1], ORANGE, 70, 0.3, 4)
                    self.parts.add(s[0], s[1], 0, 0, 0.25, ORANGE, 50, 3)
                else:
                    self.parts.add(s[0], s[1], uniform(-200, 200), uniform(80, 260), 0.25, WHITE, 2, 0)
                if hit.hp <= 0 and not hit.dead:
                    self.kill(hit)
            setattr(self, name, keep)
        self.enemies = [e for e in self.enemies if not e.dead]
        if self.invul > 0:
            return
        px, py = self.px, self.py
        # bullets
        for b in self.bullets:
            dx, dy = b[0] - px, b[1] - py
            if dx * dx + dy * dy < (b[4] + 12) ** 2:
                self.bullets.remove(b)
                self.hurt()
                return
        for e in self.enemies:
            # sentry beams
            if e.kind == "sentry" and e.state == 3 and py > e.y and abs(px - e.x) < 34:
                self.hurt()
                return
            dx, dy = e.x - px, e.y - py
            if dx * dx + dy * dy < (e.r + 18) ** 2:
                if e.kind != "boss":
                    e.hp = 0
                    self.kill(e)
                    self.enemies = [q for q in self.enemies if not q.dead]
                self.hurt()
                return
        b = self.boss
        if b is not None and b.btype == 1:
            for bx, by in b.body:
                if (bx - px) ** 2 + (by - py) ** 2 < 44 * 44:
                    self.hurt()
                    return
        for d in self.drops:
            dx, dy = d[0] - px, d[1] - py
            if dx * dx + dy * dy < 60 * 60:
                self.drops.remove(d)
                self.pickup(d[2])
                return

    def kill(self, e):
        if e.dead:
            return
        e.dead = True
        self.kills += 1
        self.mult = 1 + min(7, self.kills // 10)
        pts = e.score * self.mult
        self.score += pts
        k = e.kind
        big = k in ("turret", "boss", "sentry") or (k == "rock" and e.size == 3)
        col = {"drone": PINK, "dart": ORANGE, "turret": GREEN, "boss": PINK, "mine": RED,
               "rock": 0xB0A0C8, "sentry": GOLD}[k]
        if k == "boss":
            col = e.tint[0]
        p = self.parts
        if k == "rock":
            self.sparks.burst(e.x, e.y, 0xC8B8E0, 20 + 15 * e.size, 420, 0.7)
            p.burst(e.x, e.y, 0x8A7FA0, 8 + 4 * e.size, 380, 1.0, 6 + 3 * e.size, 2)
            p.burst(e.x, e.y, 0xD0C8E8, 10, 300, 0.5, 2, 1)
            if e.size > 1:
                for side in (-1, 1):
                    self.newborn.append(self.make_rock(e.x + side * e.r * 0.4, e.y, e.size - 1,
                                                       e.vx + side * uniform(80, 160), e.vy * uniform(0.9, 1.2)))
            self.kit.buzz.pulse(12, 0.4)
            self.kit.fx("pop", 0.3 + 0.1 * e.size, 4 - 4 * e.size)
        else:
            self.sparks.burst(e.x, e.y, mix(col, WHITE, 0.3), 160 if big else 70, 900 if big else 650, 0.9)
            p.burst(e.x, e.y, col, 20 if big else 10, 700 if big else 520, 0.8, 4, 0)
            p.burst(e.x, e.y, WHITE, 10, 300, 0.4, 3, 1)
            p.burst(e.x, e.y, scale(col, 0.7), 10 if big else 5, 380, 1.0, 12 if big else 8, 2)
            p.add(e.x, e.y, 0, 0, 0.35, col, 110 if big else 70, 3)
            p.ring(e.x, e.y, col, 160 if big else 90, 0.45, 8 if big else 5)
            self.kit.shake.kick(14 if big else 5)
            self.kit.buzz.pulse(45 if big else 18, 0.9 if big else 0.6)
            if k == "boss":
                self.kit.fx("kaboom", 1.0)
            elif k == "mine":
                self.kit.fx("boom", 0.7)
            elif big:
                self.kit.fx("blast", 0.7)
            else:
                self.kit.fx("pop", 0.45, uniform(-2, 2))
        self.text.add(e.x, e.y - 30, str(pts), mix(col, WHITE, 0.4), 3 if big else 2, 0.8)
        if k == "mine":
            # the blast hurts everything near it, chains into other mines,
            # and throws out a ring of shrapnel
            p.ring(e.x, e.y, RED, 200, 0.5, 12)
            p.add(e.x, e.y, 0, 0, 0.4, 0xFF6030, 170, 3)
            self.kit.shake.kick(16)
            for o in self.enemies:
                if not o.dead and o.kind != "boss" and (o.x - e.x) ** 2 + (o.y - e.y) ** 2 < 190 * 190:
                    o.hp -= 6
                    o.hit = 0.1
                    if o.hp <= 0:
                        self.kill(o)
            for i in range(10):
                a = i * 0.6283 + rnd() * 0.3
                self.bullets.append([e.x, e.y, math.cos(a) * 240, math.sin(a) * 240, 9, 0xFF6040])
            if self.invul <= 0 and (self.px - e.x) ** 2 + (self.py - e.y) ** 2 < 150 * 150:
                self.hurt()
        if k == "boss":
            self.boss = None
            self.flash = 1.0
            self.flash_col = col
            for i in range(8):
                a = i * 0.785
                x, y = e.x + math.cos(a) * 110, e.y + math.sin(a) * 80
                self.sparks.burst(x, y, hsv(i / 8.0), 90, 800, 1.3)
                p.burst(x, y, hsv(i / 8.0), 12, 620, 1.1, 5, 0)
                p.ring(x, y, hsv(i / 8.0), 220, 0.7, 8)
            if e.btype == 1:
                for bx, by in e.body:
                    p.burst(bx, by, e.tint[2], 10, 400, 0.9, 8, 2)
            self.bullets = []
            self.kit.shake.kick(30)
            for k2 in "SRMDHB":
                self.drops.append([e.x + uniform(-120, 120), e.y + uniform(-40, 40), k2, 0.0])
            self.text.add(W / 2, H / 2, "SECTOR CLEAR", GOLD, 5, 2.4)
            self.warp = 3.2
            self.kit.fx("warp", 0.5)
        elif k != "rock" and rnd() < (0.35 if k in ("turret", "sentry") else 0.07):
            kk = "SRHMDB"[int(rnd() * 6)]
            self.drops.append([e.x, e.y, kk, 0.0])

    def nova(self):
        """The bomb: wipes enemy fire and hits everything on screen hard."""
        self.flash = 0.9
        self.flash_col = PINK
        for b in self.bullets:
            self.parts.add(b[0], b[1], 0, 0, 0.3, b[5], 24, 3)
        self.bullets = []
        self.parts.ring(self.px, self.py, PINK, 900, 0.8, 18)
        self.parts.ring(self.px, self.py, CYAN, 600, 0.6, 10)
        for e in list(self.enemies):
            e.hp -= 12 if e.kind != "boss" else e.max_hp * 0.08
            e.hit = 0.1
            if e.hp <= 0:
                self.kill(e)
        self.enemies = [e for e in self.enemies if not e.dead]
        self.kit.shake.kick(18)
        self.kit.buzz.pulse(80, 1.0)
        self.kit.fx("nova", 0.9)
        self.invul = max(self.invul, 0.6)

    def pickup(self, k):
        col, label = POWER[k]
        self.kit.buzz.pulse(25, 0.5)
        self.kit.fx("power", 0.45)
        self.parts.ring(self.px, self.py, col, 120, 0.4, 5)
        self.text.add(self.px, self.py - 80, label, col, 3, 1.0)
        self.score += 250
        if k == "S":
            self.spread = min(2, self.spread + 1)
        elif k == "R":
            self.rapid = 9.0
        elif k == "H":
            self.shield = True
        elif k == "M":
            self.missiles = 12.0
        elif k == "D":
            self.drones = 15.0
        else:
            self.bombs = min(5, self.bombs + 1)

    def hurt(self):
        p = self.parts
        if self.shield:
            self.shield = False
            self.invul = 1.0
            p.ring(self.px, self.py, GREEN, 140, 0.5, 8)
            self.kit.buzz.pulse(40, 0.7)
            self.kit.fx("tink", 0.6, -9)
            self.kit.shake.kick(8)
            return
        self.lives -= 1
        self.kills = 0
        self.mult = 1
        self.spread = max(0, self.spread - 1)
        self.drones = 0.0
        self.sparks.burst(self.px, self.py, 0x80F0FF, 220, 900, 1.2)
        p.burst(self.px, self.py, CYAN, 20, 700, 1.0, 4, 0)
        p.burst(self.px, self.py, WHITE, 16, 400, 0.6, 9, 2)
        p.ring(self.px, self.py, CYAN, 220, 0.6, 10)
        p.add(self.px, self.py, 0, 0, 0.5, CYAN, 140, 3)
        self.kit.shake.kick(22)
        self.kit.buzz.pulse(120, 1.0)
        self.kit.fx("hurt", 0.8)
        self.flash = 0.7
        self.flash_col = 0xFF2040
        # clear the air around the wreck
        self.bullets = [b for b in self.bullets if (b[0] - self.px) ** 2 + (b[1] - self.py) ** 2 > 300 * 300]
        if self.lives <= 0:
            self.dying = 1.6
            self.kit.fx("lost", 0.6)
            self.invul = 99
        else:
            self.invul = 2.2

    # ---------------------------------------------------------------- draw
    def draw(self):
        fb = self.fb
        off = int(self.scroll)
        neb = nebula(self.sector)
        fb.blit(neb, 0, off - H)
        fb.blit(neb, 0, off)
        self.draw_planet(fb)
        streak = 0
        if self.warp > 0:
            streak = int(220 * min(1.0, self.warp, 3.2 - self.warp))
        if self.vstars:
            gamekit.vfx.stars_step(self.nstars, 0, 0, self.vstars, fb, W, H, int(self.star_dt * 1000),
                                   int(self.star_boost * 256), streak * 2, self.star_rng)
            self.star_dt = 0.0
        for x, y, spd, size, b in self.stars:
            c = (b << 16) | (b << 8) | min(255, b + 30)
            if streak:
                ln = int(streak * spd / 420) + 4
                fb.rect(int(x), int(y) - ln, max(1, size - 1), ln, c)
            elif size >= 3:
                fb.rect(int(x), int(y), 2, 14, c)
            else:
                fb.rect(int(x), int(y), size, size, c)

        t = self.t
        for e in self.enemies:
            self.draw_enemy(fb, e, t)
        for d in self.drops:
            self.draw_drop(fb, d)
        for s in self.shots:
            x, y = s[0], s[1]
            fb.glow(x, y, 20, 0x0090C0, 170)
            fb.rect(int(x) - 2, int(y) - 14, 5, 28, WHITE)
        for m in self.homing:
            a = math.atan2(m[3], m[2])
            ca, sa = math.cos(a), math.sin(a)
            fb.glow(m[0] - ca * 12, m[1] - sa * 12, 22, 0xC05000, 220)
            fb.tri(m[0] + ca * 14, m[1] + sa * 14, m[0] - ca * 10 - sa * 6, m[1] - sa * 10 + ca * 6,
                   m[0] - ca * 10 + sa * 6, m[1] - sa * 10 - ca * 6, 0xFFE0C0)
        if self.dying <= 0 and not (self.invul > 0 and int(self.t * 14) % 2):
            self.draw_ship(fb, self.px, self.py, self.bank, t)
            if self.drones > 0:
                for dx, dy in self.drone_pos():
                    fb.glow(dx, dy, 26, 0x5A3AFF, 200)
                    fb.quad(dx, dy - 14, dx + 10, dy, dx, dy + 12, dx - 10, dy, 0xC0B0FF)
        self.parts.draw(fb)
        self.sparks.draw(fb)
        for b in self.bullets:
            fb.glow(b[0], b[1], b[4] * 2 + 6, b[5], 200)
            fb.disc(b[0], b[1], b[4] * 0.7, mix(b[5], WHITE, 0.75))
        # fast foreground dust for depth
        for x, y, spd, r in self.dust:
            fb.glow(x, y, int(r), 0x303050, 70)
        self.text.draw(fb)
        if self.flash > 0:
            fb.blend(0, 0, W, H, self.flash_col, int(120 * self.flash))
        self.draw_hud(fb)

    def draw_planet(self, fb):
        if self.planet_wait > 0:
            return
        sp = planet(self.sector)
        x = int(self.planet_x) - sp.width // 2
        y = int(self.planet_y) - sp.height // 2
        light = SECTORS[self.sector][3][0]
        fb.glow(self.planet_x - 20, self.planet_y - 20, 200, scale(light, 0.35), 150)
        fb.blit(sp, x, y, 1)

    def draw_ship(self, fb, x, y, bank, t):
        fl = 0.6 + 0.4 * math.sin(t * 40) * math.sin(t * 23)
        fb.glow(x, y + 52, int(44 + 14 * fl), 0x2050FF, 230)
        fb.tri(x - 9, y + 34, x + 9, y + 34, x, y + 60 + 26 * fl, 0xA8E4FF)
        fb.tri(x - 5, y + 34, x + 5, y + 34, x, y + 50 + 14 * fl, WHITE)
        wl = 60 * (1 - 0.45 * max(0.0, -bank))
        wr = 60 * (1 - 0.45 * max(0.0, bank))
        # wings, with neon leading edges
        fb.quad(x - 8, y - 8, x - wl, y + 24, x - wl + 10, y + 38, x - 8, y + 30, 0x223A86)
        fb.quad(x + 8, y - 8, x + wr, y + 24, x + wr - 10, y + 38, x + 8, y + 30, 0x1A2C6A)
        fb.line(x - 8, y - 8, x - wl, y + 24, CYAN, 3)
        fb.line(x + 8, y - 8, x + wr, y + 24, CYAN, 3)
        if self.missiles > 0:
            for side in (-1, 1):
                fb.rect(int(x + side * 40) - 4, int(y + 4), 8, 20, ORANGE)
        # fuselage, lit from the left
        fb.quad(x, y - 62, x + 16, y + 8, x, y + 40, x - 16, y + 8, 0xD8E4FF)
        fb.tri(x, y - 62, x + 16, y + 8, x, y + 40, 0x8FA3D6)
        fb.tri(x, y - 34, x + 7, y - 6, x - 7, y - 6, 0x06B6E0)
        fb.glow(x, y - 18, 16, CYAN, 150)
        # wingtip lights
        blink = int(t * 3) % 2
        fb.glow(x - wl + 4, y + 28, 14, 0xFF2050 if blink else 0x601020, 200)
        fb.glow(x + wr - 4, y + 28, 14, 0x20FF80 if not blink else 0x106030, 200)
        if self.shield:
            r = 62 + 3 * math.sin(t * 6)
            fb.ring(x, y, r, 4, GREEN, 170)
            fb.glow(x, y, int(r + 20), 0x0A5A2A, 120)

    def draw_enemy(self, fb, e, t):
        x, y = e.x, e.y
        hit = e.hit > 0
        k = e.kind
        if k == "drone":
            fb.glow(x, y, 50, 0x5A00C0, 130)
            fb.disc(x, y, 26, 0xFFFFFF if hit else 0x2A0E4A)
            fb.ring(x, y, 30, 5, 0xFFFFFF if hit else 0xD54BFF)
            pul = 0.5 + 0.5 * math.sin(t * 8 + e.ph)
            fb.disc(x, y, 9 + 3 * pul, mix(0xFF60F0, WHITE, pul))
            for i in range(3):
                a = t * 4 + e.ph + i * 2.094
                fb.disc(x + math.cos(a) * 20, y + math.sin(a) * 8, 3, CYAN)
        elif k == "dart":
            if e.state == 1:
                a = math.atan2(e.vy, e.vx)
            else:
                a = 1.5708
            ca, sa = math.cos(a), math.sin(a)
            nx, ny = x + ca * 34, y + sa * 34
            lx, ly = x - ca * 22 - sa * 26, y - sa * 22 + ca * 26
            rx, ry = x - ca * 22 + sa * 26, y - sa * 22 - ca * 26
            fb.glow(x - ca * 20, y - sa * 20, 26, 0xC04000, 200)
            fb.tri(nx, ny, lx, ly, rx, ry, 0xFFFFFF if hit else 0xFF4A1A)
            fb.tri(nx, ny, x - ca * 10, y - sa * 10, lx, ly, 0xFFFFFF if hit else 0xA82000)
            fb.disc(x + ca * 6, y + sa * 6, 5, GOLD)
        elif k == "turret":
            fb.glow(x, y, 80, 0x00602A, 150)
            body = 0xFFFFFF if hit else 0x0B3A2C
            for i in range(6):
                a0 = i * 1.0472 + t * 0.4
                a1 = a0 + 1.0472
                fb.tri(x, y, x + math.cos(a0) * 50, y + math.sin(a0) * 50,
                       x + math.cos(a1) * 50, y + math.sin(a1) * 50, body)
            fb.ring(x, y, 52, 4, GREEN)
            a = math.atan2(self.py - y, self.px - x)
            fb.line(x, y, x + math.cos(a) * 54, y + math.sin(a) * 54, 0x9AFFC8, 10)
            fb.disc(x, y, 18, 0x061E16)
            fb.glow(x, y, 26, GREEN, 120 + int(100 * (0.5 + 0.5 * math.sin(t * 6))))
            self.hp_bar(fb, e, GREEN)
        elif k == "mine":
            armed = e.state == 1
            blink = armed and int(t * 16) % 2
            fb.glow(x, y, 46 if armed else 34, RED, 230 if blink else 120)
            for i in range(8):
                a = e.spin + i * 0.785
                ca, sa = math.cos(a), math.sin(a)
                fb.tri(x + ca * 38, y + sa * 38, x - sa * 7 + ca * 18, y + ca * 7 + sa * 18,
                       x + sa * 7 + ca * 18, y - ca * 7 + sa * 18, 0x8A8A9A)
            fb.disc(x, y, 22, 0xFFFFFF if hit else 0x3A3440)
            fb.ring(x, y, 22, 3, 0x6A6070)
            fb.disc(x, y, 8, WHITE if blink else RED)
        elif k == "rock":
            body = 0xFFFFFF if hit else 0x4A4258
            pts = []
            n = len(e.shape)
            for i in range(n):
                a = e.spin + i * 6.2832 / n
                pts.append((x + math.cos(a) * e.shape[i], y + math.sin(a) * e.shape[i]))
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                lit = 0.6 + 0.4 * math.cos(e.spin + i * 6.2832 / n + 2.4)
                fb.tri(x, y, x0, y0, x1, y1, body if hit else scale(0x6A6080, lit))
                fb.line(x0, y0, x1, y1, 0x9A90B8, 2)
            fb.disc(x + e.r * 0.25, y - e.r * 0.2, e.r * 0.18, 0x2A2436)
        elif k == "sentry":
            if e.state in (2, 3):
                if e.state == 2:
                    k2 = e.fire / 0.9
                    if int(t * 20) % 2:
                        fb.line(x, y + 30, x, H, RED, 2, int(120 + 120 * k2))
                    fb.glow(x, y + 34, int(20 + 30 * k2), RED, 255)
                else:
                    fb.blend(int(x) - 26, int(y) + 30, 52, H, 0xFF3040, 120)
                    fb.rect(int(x) - 9, int(y) + 30, 18, H, 0xFFE0E8)
                    fb.glow(x, y + 40, 70, RED, 255)
                    if int(t * 30) % 2:
                        fb.glow(x, min(self.py + 40, H - 10), 50, 0xFF6040, 200)
            fb.glow(x, y, 60, 0x604000, 150)
            body = 0xFFFFFF if hit else 0x3A2A0A
            fb.quad(x - 44, y - 16, x + 44, y - 16, x + 26, y + 22, x - 26, y + 22, body)
            fb.quad(x - 14, y + 16, x + 14, y + 16, x + 9, y + 36, x - 9, y + 36, 0x6A5020)
            fb.line(x - 44, y - 16, x + 44, y - 16, GOLD, 3)
            fb.disc(x, y, 9, GOLD)
            self.hp_bar(fb, e, GOLD)
        else:
            self.draw_boss(fb, e, t, hit)

    def hp_bar(self, fb, e, col):
        if e.hp < e.max_hp:
            w = int(80 * max(0, e.hp) / e.max_hp)
            fb.rect(int(e.x) - 40, int(e.y) - e.r - 22, 80, 6, 0x10241C)
            fb.rect(int(e.x) - 40, int(e.y) - e.r - 22, w, 6, col)

    def draw_boss(self, fb, e, t, hit):
        if e.btype == 0:
            self.draw_leviathan(fb, e, t, hit)
        elif e.btype == 1:
            self.draw_hydra(fb, e, t, hit)
        else:
            self.draw_overmind(fb, e, t, hit)

    def draw_leviathan(self, fb, e, t, hit):
        x, y = e.x, e.y
        c0, glow, c1 = e.tint
        fb.glow(x, y, 240, glow, 200)
        for i in range(4 + e.tier):
            a = e.ang + i * 6.2832 / (4 + e.tier)
            ca, sa = math.cos(a), math.sin(a)
            fb.quad(x + ca * 40 - sa * 26, y + sa * 40 + ca * 26,
                    x + ca * 175 - sa * 12, y + sa * 175 + ca * 12,
                    x + ca * 175 + sa * 12, y + sa * 175 - ca * 12,
                    x + ca * 40 + sa * 26, y + sa * 40 - ca * 26, 0x2A0F3E)
            px, py = x + ca * 180, y + sa * 180
            fb.disc(px, py, 22, 0x3D1255)
            fb.glow(px, py, 34, c0, 200)
        fb.disc(x, y, 112, 0xFFFFFF if hit else 0x1C0A2E)
        fb.ring(x, y, 116, 6, c0)
        fb.ring(x, y, 84, 3, 0x7A2BFF)
        for i in range(12):
            a = -e.ang * 0.7 + i * 0.5236
            fb.disc(x + math.cos(a) * 98, y + math.sin(a) * 98, 5, c1 if i % 2 else c0)
        pul = 0.5 + 0.5 * math.sin(t * 5)
        fb.glow(x, y, int(70 + 20 * pul), mix(c0, 0xFF1040, 0.5), 255)
        fb.disc(x, y, 30 + 6 * pul, c0)
        fb.disc(x, y, 12, WHITE)

    def draw_hydra(self, fb, e, t, hit):
        c0, glow, c1 = e.tint
        body = e.body
        n = len(body)
        # tail to head, each segment smaller toward the tail
        for i in range(n - 1, -1, -1):
            bx, by = body[i]
            r = 34 - i * 1.6
            fb.glow(bx, by, int(r * 2.2), glow, 160)
            fb.disc(bx, by, r, 0x14202A)
            fb.ring(bx, by, r, 4, scale(c0, 0.8))
            for k in (-1, 1):
                a = t * 2 + i * 0.6
                fb.tri(bx + k * r * 0.9, by, bx + k * (r + 18), by - 10 + math.sin(a) * 6, bx + k * r * 0.6, by - r * 0.6,
                       scale(c1, 0.7))
            fb.disc(bx, by, r * 0.35, c1)
        x, y = e.x, e.y
        fb.glow(x, y, 130, glow, 220)
        jaw = 0.25 + (0.35 if e.breath > 0 else 0.1 * math.sin(t * 4))
        col = 0xFFFFFF if hit else 0x10303A
        fb.quad(x - 62, y - 30, x + 62, y - 30, x + 30, y + 46, x - 30, y + 46, col)
        fb.tri(x - 62, y - 30, x - 10, y + 40 + 40 * jaw, x - 40, y + 20, scale(c0, 0.6))
        fb.tri(x + 62, y - 30, x + 10, y + 40 + 40 * jaw, x + 40, y + 20, scale(c0, 0.6))
        fb.line(x - 62, y - 30, x + 62, y - 30, c0, 4)
        for k in (-1, 1):
            fb.tri(x + k * 30, y - 30, x + k * 70, y - 80, x + k * 50, y - 26, c1)
            fb.glow(x + k * 26, y - 6, 24, RED, 255)
            fb.disc(x + k * 26, y - 6, 7, 0xFFF0A0)
        if e.breath > 0:
            fb.glow(x, y + 50, 70, ORANGE, 255)

    def draw_overmind(self, fb, e, t, hit):
        c0, glow, c1 = e.tint
        x, y = e.x, e.y
        fb.glow(x, y, 260, glow, 200)
        sp = self.shield_pos(e)
        for (sx, sy), s in zip(sp, e.shields):
            fb.line(x, y, sx, sy, c1, 3, 90)
        # core: two counter-rotating hexagons and an eye
        for layer, (rr, col, rot) in enumerate(((92, 0x1A1430, e.ang), (66, scale(c0, 0.45), -e.ang * 1.4))):
            for i in range(6):
                a0 = rot + i * 1.0472
                a1 = a0 + 1.0472
                fb.tri(x, y, x + math.cos(a0) * rr, y + math.sin(a0) * rr,
                       x + math.cos(a1) * rr, y + math.sin(a1) * rr, 0xFFFFFF if hit else col)
            fb.ring(x, y, rr, 3, c0)
        bare = not e.shields
        pul = 0.5 + 0.5 * math.sin(t * (9 if bare else 4))
        fb.glow(x, y, int(60 + 30 * pul), c0, 255)
        fb.disc(x, y, 24 + 8 * pul, WHITE if bare else c0)
        a = math.atan2(self.py - y, self.px - x)
        fb.disc(x + math.cos(a) * 10, y + math.sin(a) * 10, 9, 0x100010)
        # crystal shields, dimmer as they crack
        for (sx, sy), s in zip(sp, e.shields):
            hp = s[1] / (14 + 4 * e.tier)
            ang = t * 1.5 + s[0]
            ca, sa = math.cos(ang), math.sin(ang)
            col = mix(scale(c1, 0.35), c1, hp)
            fb.glow(sx, sy, 50, scale(c1, 0.5), int(100 + 120 * hp))
            fb.quad(sx + ca * 34, sy + sa * 34 * 0.6, sx - sa * 16, sy + ca * 26,
                    sx - ca * 34, sy - sa * 34 * 0.6, sx + sa * 16, sy - ca * 26, col)
            fb.line(sx + ca * 34, sy + sa * 34 * 0.6, sx - ca * 34, sy - sa * 34 * 0.6, WHITE, 2, 160)

    def draw_drop(self, fb, d):
        x, y, k, t = d
        col, _ = POWER[k]
        a = t * 3
        r = 26
        pts = []
        for i in range(4):
            pts.append(x + math.cos(a + i * 1.5708) * r)
            pts.append(y + math.sin(a + i * 1.5708) * r)
        fb.glow(x, y, 46, col, 170)
        fb.quad(pts[0], pts[1], pts[2], pts[3], pts[4], pts[5], pts[6], pts[7], scale(col, 0.35))
        fb.ring(x, y, 30, 3, col)
        fb.text(k, int(x) - 8, int(y) - 8, WHITE, 2)

    def draw_hud(self, fb):
        fb.blend(0, 0, W, 118, 0x000000, 110)
        fb.text("%07d" % self.score, 28, 28, WHITE, 4)
        if self.mult > 1:
            fb.text("x%d" % self.mult, 28 + 7 * 32 + 16, 36, GOLD, 3)
        fb.text("WAVE %d" % self.wave, 30, 76, scale(CYAN, 0.8), 2)
        for i in range(min(self.lives, 5)):
            cx, cy = 236 + i * 34, 84
            fb.tri(cx, cy - 12, cx + 11, cy + 9, cx - 11, cy + 9, CYAN)
        x = 360
        for label, left, col in (("RAPID", self.rapid, GOLD), ("MSL", self.missiles, ORANGE), ("DRN", self.drones, 0x9A7BFF)):
            if left > 0 and x < W - 200:
                fb.text(label, x, 76, col, 2)
                x += len(label) * 16 + 16
        # bomb button
        bx, by, br = BOMB_BTN
        ready = self.bombs > 0
        fb.disc(bx, by, br, 0x000000, 140)
        fb.ring(bx, by, br, 4, PINK if ready else 0x5A4060)
        if ready:
            fb.glow(bx, by, br + 20, 0x600A40, int(120 + 80 * math.sin(self.t * 4)))
        fb.disc(bx, by + 6, 20, 0xE0D0F0 if ready else 0x5A4A6A)
        fb.rect(bx - 5, by - 24, 10, 12, 0xE0D0F0 if ready else 0x5A4A6A)
        fb.glow(bx + 6, by - 28, 12, GOLD, 220 if ready else 60)
        fb.text("x%d" % self.bombs, bx + br - 6, by + br - 26, PINK if ready else 0x7A6080, 3)
        if self.boss is not None:
            b = self.boss
            name = BOSSES[b.btype] + (" MK %d" % (b.tier + 1) if b.tier else "")
            fb.rect(60, 132, W - 120, 12, 0x2A0A1E)
            fb.rect(60, 132, int((W - 120) * max(0, b.hp) / b.max_hp), 12, b.tint[0])
            text_center(fb, name, 150, mix(b.tint[0], WHITE, 0.5), 2)
        if self.banner > 0:
            a = min(1.0, self.banner * 2, (2.2 - self.banner) * 4)
            if self.warp > 0:
                name = SECTORS[self.sector][0]
                neon_text(fb, "SECTOR %d" % (self.sector + 1), H // 2 - 120, scale(GOLD, a), 7, glow=a > 0.5)
                text_center(fb, name, H // 2 - 20, scale(WHITE, a), 3)
            else:
                boss = self.wave % 5 == 0
                col = scale(PINK if boss else CYAN, a)
                label = "WARNING" if boss else "WAVE %d" % self.wave
                neon_text(fb, label, H // 2 - 120, col, 8, glow=a > 0.5)
                if boss:
                    text_center(fb, BOSSES[self.bosses % 3] + " APPROACHING", H // 2, scale(WHITE, a), 3)


def preview(fb, x, y, w, h, t):
    """Small animated preview for the arcade menu card."""
    fb.gradient(x, y, w, h, 0x05041A, 0x1A0634)
    for i in range(26):
        sx = x + (i * 97) % w
        sy = y + int((i * 53 + t * (40 + i % 3 * 60)) % h)
        fb.rect(sx, sy, 2, 2 + (i % 3) * 3, 0x8080C0)
    fb.glow(x + w * 0.3, y + h * 0.4, int(h * 0.7), 0x5A1890, 120)
    # a planet on the right
    fb.disc(x + w - 70, y + 60, 46, 0x3A1470)
    fb.disc(x + w - 82, y + 48, 30, 0x8A5ACA)
    fb.line(x + w - 140, y + 76, x + w - 2, y + 44, 0xFFB0F0, 4, 160)
    cx = x + w // 2 + int(math.sin(t * 1.4) * w * 0.25)
    cy = y + h - 70
    fb.glow(cx, cy + 34, 30, 0x2050FF, 230)
    fb.quad(cx - 6, cy - 6, cx - 40, cy + 16, cx - 34, cy + 26, cx - 6, cy + 20, 0x223A86)
    fb.quad(cx + 6, cy - 6, cx + 40, cy + 16, cx + 34, cy + 26, cx + 6, cy + 20, 0x1A2C6A)
    fb.quad(cx, cy - 42, cx + 11, cy + 6, cx, cy + 26, cx - 11, cy + 6, 0xD8E4FF)
    for i in range(4):
        sy = cy - 60 - ((t * 600 + i * 70) % (h - 90))
        if sy > y + 4:
            fb.glow(cx, sy, 12, 0x0090C0, 170)
            fb.rect(cx - 1, int(sy) - 8, 3, 16, WHITE)
    for i in range(3):
        ex = x + 60 + i * (w - 120) // 2
        ey = y + 60 + int(math.sin(t * 2 + i) * 14)
        fb.glow(ex, ey, 34, 0x5A00C0, 140)
        fb.disc(ex, ey, 16, 0x2A0E4A)
        fb.ring(ex, ey, 19, 3, 0xD54BFF)
        fb.disc(ex, ey, 6, 0xFF80F0)
