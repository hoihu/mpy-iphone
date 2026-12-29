# BRAMBLE DEEP: from the wood down through an old mine and what lies under it,
# eight levels in one unbroken world.
#
# The mine's eight canaries flew off into the dark, and Wren, who feeds them,
# goes after them: runs and jumps, takes ladders, swims, rides the old mine
# carts, hangs on to floating seed pods, is thrown about by round caps and
# carried by the wind. At the very bottom something is glowing.
#
# There are no lives. Whoever comes to grief is carried back to the last
# lantern, and the further that is, the more points it costs. The way so far is kept (SAVE), also over a restart.
#
# The left thumb steers wherever it lands on the left half, the right one
# jumps. levels.py is the map, play.py what moves and how, art.py the looks.
import json
import math

from gamekit import (W, H, Floaters, Particles, Sparks, clamp, mix, neon_text, rnd, scale, text_center, uniform)

from . import art
from .art import T, VW, VH, PAL
from .levels import (LW, LH, N, NAMES, BIRDS, World, AIR, ROCK, LAVA, WATER, SPRING)
from .play import (STEP, STAND, AIRBORNE, ONLADDER, SWIMMING, FLOATING, RIDING, HANGING, HANG, TALL, Wren, foe_at,
                   lift_at, pod_at)

SAVES = ("/data/var/bramble.sav", "/run/bramble.sav")
ACC = 0xF0B04A
STICK, BUTTON = (190, 1178), (590, 1178)
P_GEM, P_RELIC, P_BIRD, P_BEACON, P_FALL, P_HEART = 100, 1000, 5000, 250, 10, 10000      # (a fall: for each tile of the way back)


def load():
    for p in SAVES:
        try:
            with open(p) as f:
                s = json.load(f)
            if s["v"] == 1:
                return s
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return None


def store(s):
    for p in SAVES:
        try:
            with open(p, "w") as f:
                json.dump(s, f)
            return
        except OSError:
            pass


def panel():
    """The part below the window, where the thumbs are."""
    import fbdev
    fb = fbdev.FB(None, W, H - VH)
    fb.gradient(0, 0, W, H - VH, 0x3A2616, 0x180F08)
    fb.rect(0, 0, W, 3, scale(ACC, 0.7))
    fb.rect(0, 3, W, 2, 0x5A3E22)
    for k in range(1, 6):                   # boards
        fb.rect(0, k * 54, W, 2, 0x120A05)
        fb.rect(0, k * 54 + 2, W, 1, 0x4A321C)
    x, y = BUTTON[0], BUTTON[1] - VH
    fb.disc(x, y, 112, 0x1C1008)
    fb.ring(x, y, 112, 4, scale(ACC, 0.45))
    x, y = STICK[0], STICK[1] - VH
    fb.disc(x, y, 122, 0x1C1008)
    fb.ring(x, y, 122, 4, scale(ACC, 0.45))
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        fb.tri(x + dx * 108, y + dy * 108, x + dx * 88 + dy * 13, y + dy * 88 + dx * 13,
               x + dx * 88 - dy * 13, y + dy * 88 - dx * 13, scale(ACC, 0.6))
    return fb


class Game:
    def __init__(self, fb, kit):
        import fbdev
        self.fb, self.kit = fb, kit
        self.w = World()
        self.look_over()
        self.sprung = (0, 0, -9)        # the cap that threw Wren last, and when
        self.tiles = art.Tiles(self.w)
        self.sky = art.sky()
        self.trees = art.trees()
        d = art.Dice(9)                 # where they stand: (x, which)
        self.wood = [(int(330 + k * 205 + d(-50, 50)), int(d(0, 2.99))) for k in range(17)]
        self.wood = [q for q in self.wood if not 2420 < q[0] < 2830]    # not in the tower's way
        self.panel = panel()
        self.backs = [fbdev.FB(None, art.BW, art.BH) for _ in range(2)]
        self.back = -1                  # the level whose cave is in backs[0]
        self.next = -1                  # ... and in backs[1], ready or in the making
        self.making = None
        self.parts = Particles(140)
        self.parts.gravity = 500.0
        self.sparks = Sparks(400)
        self.floats = Floaters()
        self.over = False
        self.saved = load()
        self.t = 0.0                    # the picture's time
        self.n = 0                      # the world's, in sixtieths of a second
        self.late = 0.0
        self.base = None                # where the steering thumb landed, and its slot
        self.dx = self.dy = 0
        self.jump = False
        self.knob = (0.0, 0.0)
        self.state = "title"
        self.fresh()
        if self.saved:
            self.resume(self.saved)
        self.camera(True)
        self.back_to(self.level)

    def close(self):
        self.tiles.close()
        for f in [self.sky, self.panel] + self.trees + self.backs:
            f.close()

    # ------------------------------------------------------------ the journey
    def fresh(self):
        self.score = 0
        self.falls = 0
        self.secs = 0.0
        self.gems = set()
        self.relics = set()
        self.birds = set()
        self.lit = 0
        self.joy = 0.0                  # the music is glad until then
        self.seen = set()               # levels whose name was shown
        self.begin()

    def resume(self, s):
        self.score, self.falls, self.secs = s["score"], s["falls"], s["secs"]
        self.gems, self.relics, self.birds = set(s["gems"]), set(s["relics"]), set(s["birds"])
        self.lit = min(s["lit"], len(self.w.beacons) - 1)
        self.begin()

    def keep(self):
        store({"v": 1, "score": self.score, "falls": self.falls, "secs": int(self.secs), "gems": sorted(self.gems),
               "relics": sorted(self.relics), "birds": sorted(self.birds), "lit": self.lit})

    def begin(self):
        """Wren at the last beacon."""
        x, y = self.w.beacons[self.lit]
        self.hero = Wren(self.w, x * T + 25, y * T + T)
        self.hero.mode = STAND
        self.hero.near_carts()
        self.hero.t = self.n * STEP
        self.pose = "stand"
        self.ph = 0.0
        self.swept = -1
        self.near = []
        self.level = y // LH
        self.banner = 0.0
        self.mend = {}                  # crumbled tiles, and when they are whole again

    # -------------------------------------------------------------- controls
    def steer(self):
        pts = self.kit.points
        if self.base is not None and self.base[2] not in pts:
            self.base = None
        jump = False
        for s, p in pts.items():
            x, y = p[0], p[1]
            if x < 390 and y > 420:
                if self.base is None:
                    # near the drawn stick its middle counts, elsewhere the finger's own place
                    near = (x - STICK[0]) ** 2 + (y - STICK[1]) ** 2 < 130 ** 2
                    self.base = [STICK[0], STICK[1], s] if near else [x, y, s]
            elif y > 420:
                jump = jump or not (self.base and self.base[2] == s)
        dx = dy = 0
        if self.base is not None:
            b = self.base
            p = pts[b[2]]
            vx, vy = p[0] - b[0], p[1] - b[1]
            far = math.sqrt(vx * vx + vy * vy)
            if far > 105:               # the stick comes along with the thumb
                k = (far - 105) / far
                b[0] += vx * k
                b[1] += vy * k
                vx, vy = p[0] - b[0], p[1] - b[1]
            self.knob = (vx, vy)
            if abs(vx) > 24 and abs(vx) > abs(vy) * .5:
                dx = 1 if vx > 0 else -1
            if abs(vy) > 34 and abs(vy) > abs(vx) * .6:
                dy = 1 if vy > 0 else -1
            if self.hero.mode == ONLADDER and dx and dy:
                if abs(vx) > abs(vy):
                    dy = 0
                else:
                    dx = 0
        else:
            self.knob = (self.knob[0] * .6, self.knob[1] * .6)
        self.dx, self.dy, self.jump = dx, dy, jump

    # ------------------------------------------------------------------ step
    def step(self, dt, touch):
        self.t += dt
        self.parts.tick(dt)
        self.sparks.tick(dt)
        self.floats.tick(dt)
        self.banner = max(0.0, self.banner - dt)
        st = self.state
        if st == "play":
            self.steer()
            self.secs += dt
            self.late = min(self.late + dt, 0.05)
            while self.late >= STEP * .6 and self.state == "play":
                self.late -= STEP
                self.move(self.dx, self.dy, self.jump)
        else:
            self.n += int(dt * 60 + .5)
            if st == "fallen":
                self.wait = max(0.0, self.wait - dt)
                u = 1 - self.wait / self.whole      # the points run away on the way back
                self.score = self.due[0] - int(self.due[1] * u)
                if self.wait <= 0:
                    self.begin()
                    self.state = "play"
                    self.back_to(self.level)
                    self.sparks.burst(self.hero.x - self.cx, self.hero.y - 40 - self.cy, 0x7CFFC8, 40, 420, .6)
            elif st == "won":
                self.wait += dt
                if self.wait > 9 or (self.wait > 4 and touch.pressed):
                    self.over = True
        self.camera()
        self.paint_ahead()

    def move(self, dx, dy, jump):
        """A sixtieth of a second of play. test/replay.py calls this too."""
        self.n += 1
        t = self.n * STEP
        h = self.hero
        h.step(dx, dy, jump, t)
        self.happened(h, t)
        if self.n - self.swept >= 12 or self.swept < 0:
            self.swept = self.n
            self.near = [f for f in self.w.foes if abs(f[2] * T - h.y) < 900 and
                         min(f[1], f[3] if f[0] in (0, 2, 4, 7) else f[1]) * T - 700 < h.x <
                         max(f[1], f[3] if f[0] in (0, 2, 4, 7) else f[1]) * T + 700]
        foes = [foe_at(f, t) for f in self.near]
        if h.pricked(t, foes):
            h.did = "pop"
            self.happened(h, t)
        end = h.hurt(t, foes)
        if end:
            self.fall(end)
            return
        self.collect(h)
        lv = clamp(int(h.y - 10) // (LH * T), 0, N - 1)
        if lv != self.level:
            self.level = lv
            self.back_to(lv)
        if lv not in self.seen:
            self.seen.add(lv)
            self.banner = 3.2
        for k, at in list(self.mend.items()):
            if t > at:
                del self.mend[k]
                self.tiles.tile(k % LW, k // LW)
        v = abs(h.vx)
        if h.mode == RIDING:
            self.pose = "ride"
            self.kit.loop(1, "wheels", .4 if h.coyote > 0 else .12, v / 90 - 4)
        elif h.mode == HANGING:
            self.pose = "hang"
            self.ph += .06
        elif h.mode == ONLADDER:
            self.pose = "climb"
            self.ph += dy * -.17
        elif h.mode == SWIMMING:
            self.pose = "swim"
            self.ph += .09 + (.09 if dx or dy else 0)
        elif h.mode == STAND:
            if v > 40:
                old = int(self.ph / 3.1416)
                self.pose = "run"
                self.ph += v * .00092 * 1.0
                if int(self.ph / 3.1416) != old:
                    self.kit.fx("step", .16, uniform(-2, 2))
            else:
                self.pose = "stand"
                self.ph += .1
        else:
            self.pose = "air"

    def happened(self, h, t):
        d = h.did
        if d is None:
            return
        fx, P = self.kit.fx, self.parts
        x, y = h.x - self.cx, h.y - self.cy
        if d == "jump" or d == "hop":
            fx("jump", .3 if d == "jump" else .35, 0 if d == "jump" else -4)
        elif d == "land":
            fx("step", .4, -5)
            for k in range(6):
                P.add(x + uniform(-12, 12), y, uniform(-90, 90), uniform(-50, -10), .35, scale(PAL[self.level][5], .6), 6, P.PUFF)
        elif d == "spring":
            fx("boing", .5)
            self.kit.buzz.pulse(18, .5)
            P.ring(x, y, PAL[self.level][6], 60, .3, 5)
            self.sprung = (int(h.x // T), int(h.y // T), t)
        elif d == "splash":
            fx("splash", .45, uniform(-1, 1))
            P.burst(x, y - 40, 0xBFEFFF, 12, 320, .5, 5, P.DOT, 2.4, -1.57)
        elif d == "stroke":
            fx("splash", .16, 5)
            for k in range(4):
                P.add(x + uniform(-10, 10), y - 30, uniform(-20, 20), -60, .7, 0xBFEFFF, uniform(3, 6), P.RING, 2)
        elif d == "crumb":
            fx("crumble", .4)
            for k in h.gone:
                if h.gone[k] > t:
                    self.mend[k] = h.gone[k] + 3.0
        elif d == "board":
            fx("clank", .5)
        elif d == "arrive":
            fx("clank", .4, -3)
            self.kit.loop(1, "wheels", 0, 0)
        elif d == "grab":
            fx("pluck", .5)
            self.kit.buzz.pulse(14, .4)
        elif d == "pop":
            fx("pluck", .4, -9)
            P.burst(x, y - HANG, 0xFF9A4A, 16, 260, .5, 5, P.SHARD)

    def collect(self, h):
        hx, hy = h.x, h.y - 38
        tx, ty = int(hx // T), int(hy // T)
        w = self.w
        fx = self.kit.fx
        for i, (x, y) in enumerate(w.gems):
            if -2 < y - ty < 2 and -2 < x - tx < 2 and i not in self.gems and abs(x * T + 25 - hx) < 40 and \
                    abs(y * T + 25 - hy) < 55:
                self.gems.add(i)
                self.score += P_GEM
                fx("coin", .35, (len(self.gems) % 5) * 2)
                self.sparks.burst(x * T + 25 - self.cx, y * T + 25 - self.cy, PAL[self.level][6], 18, 300, .5)
        if self.n % 3:
            return
        for i, (x, y) in enumerate(w.relics):
            if abs(y - ty) < 2 and i not in self.relics and abs(x * T + 25 - hx) < 42 and abs(y * T + 25 - hy) < 58:
                self.relics.add(i)
                self.gain(P_RELIC, x, y, "RELIC +1000", 0xFFD23F, "gems")
        for i, (x, y) in enumerate(w.birds):
            if abs(y - ty) < 2 and i not in self.birds and abs(x * T + 25 - hx) < 46 and abs(y * T + 25 - hy) < 58:
                self.birds.add(i)
                self.gain(P_BIRD, x, y, BIRDS[i] + " FOUND!", art.BIRD[i], "found")
        for i, (x, y) in enumerate(w.beacons):
            if i != self.lit and abs(y - ty) < 2 and abs(x * T + 25 - hx) < 44 and abs(y * T + 25 - hy) < 58 and \
                    h.mode in (STAND, SWIMMING):
                if i > self.lit:
                    self.score += P_BEACON
                self.lit = i
                fx("beacon", .45)
                self.sparks.burst(x * T + 25 - self.cx, y * T - 24 - self.cy, 0x7CFFC8, 50, 420, .8)
                self.keep()
        x, y = w.heart
        if abs(x * T + 25 - hx) < 70 and abs(y * T + 25 - hy) < 80:
            self.win()

    def gain(self, points, x, y, text, color, sound):
        self.score += points
        self.joy = self.t + (24 if points == P_BIRD else 12)
        x, y = x * T + 25 - self.cx, y * T + 25 - self.cy
        self.floats.add(clamp(x, 150, W - 150), y - 60, text, color, 3, 1.6)
        self.sparks.burst(x, y, color, 90, 560, .9)
        self.parts.ring(x, y, color, 130, .5, 7)
        self.kit.fx(sound, .5)
        self.kit.buzz.pulse(35, .7)
        self.keep()

    def fall(self, why):
        h = self.hero
        x, y = h.x - self.cx, h.y - 40 - self.cy
        self.falls += 1
        self.joy = 0.0
        bx, by = self.w.beacons[self.lit]
        self.way = (h.x, h.y, bx * T + 25.0, by * T + T + 0.0)
        far = math.sqrt((h.x - self.way[2]) ** 2 + (h.y - self.way[3]) ** 2) / T
        lost = min(max(50, int(far) * P_FALL), self.score)
        self.due = (self.score, lost)
        self.floats.add(clamp(x, 100, W - 100), y - 50, "-%d" % lost, 0xFF6A6A, 3, 1.0)
        self.sparks.burst(x, y, 0xFF9A5A if why == "lava" else 0xBFEFFF, 120, 620, .8)
        self.parts.burst(x, y, art.CORAL, 16, 380, .7, 9, self.parts.SHARD)
        self.kit.fx("fall", .45)
        self.kit.loop(1, "wheels", 0, 0)
        self.kit.buzz.pulse(70, .9)
        self.kit.shake.kick(11)
        self.state = "fallen"
        self.wait = self.whole = clamp(.9 + far * .03, .9, 2.4)
        for k in list(self.mend):
            self.tiles.tile(k % LW, k // LW)

    def win(self):
        self.state, self.wait = "won", 0.0
        self.quick = max(0, 10000 - int(self.secs) * 4)
        self.score += P_HEART + self.quick
        self.kit.fx("found", .6)
        self.kit.buzz.pulse(120, .8)
        self.sparks.burst(self.w.heart[0] * T + 25 - self.cx, self.w.heart[1] * T + 25 - self.cy, 0xFFE08A, 380, 900, 1.6)
        for p in SAVES:                 # the journey is over; the next begins above
            try:
                import os
                os.remove(p)
            except OSError:
                pass

    def music(self):
        return "deep%d%s" % (self.level + 1, ".up" if self.t < self.joy or self.state == "won" else "")

    def tap(self, x, y):
        if self.state != "title":
            return
        if self.saved and 730 < y < 856:
            self.start()
        elif self.saved and 866 < y < 970:
            self.saved = None
            self.fresh()
            self.camera(True)
            self.back_to(self.level)
            self.start()
        elif not self.saved and y > 500:
            self.start()

    def start(self):
        self.state = "play"
        self.seen = {self.level}
        self.banner = 3.2
        self.kit.fx("beacon", .4)

    def pause(self):
        self.base = None
        self.kit.loop(1, "wheels", 0, 0)

    # ---------------------------------------------------------------- camera
    def camera(self, now=False):
        h = self.hero
        if self.state == "fallen":      # along with the light that carries Wren back
            tx, ty = self.carried()
            k = .3
        else:
            tx, ty = h.x + h.face * 50 * (2.2 if h.mode == RIDING else 1), h.y
            k = .1
        tx = clamp(tx - VW / 2, 0, LW * T - VW)
        ty = clamp(ty - 610 + (90 if h.mode == ONLADDER and self.dy > 0 else 0), -art.SKY, LH * N * T - VH)
        if now:
            self.fx, self.fy = float(tx), float(ty)
        else:
            self.fx += (tx - self.fx) * k
            self.fy += (ty - self.fy) * (k if h.mode != AIRBORNE or h.vy > 500 or self.state != "play" else .06)
            low = h.y - 860             # never lose sight of the feet
            if self.state == "play" and self.fy < low:
                self.fy = float(min(low, LH * N * T - VH))
        x, y = int(self.fx), int(self.fy)
        if not now:                     # what flies about stays where it is in the world
            ox, oy = self.cx - x, self.cy - y
            if ox or oy:
                for q in self.parts.p:
                    q[0] += ox
                    q[1] += oy
                for q in self.floats.t:
                    q[0] += ox
                    q[1] += oy
        self.cx, self.cy = x, y
        self.tiles.move(x, y)
        t = self.n * STEP
        for k in self.mend:             # a tile that came into view again while it was gone
            if t > self.mend[k] - 3.0:
                self.tiles.tile(k % LW, k // LW, True)

    def carried(self):
        """Where Wren is on the way back to the lantern."""
        u = clamp((1 - self.wait / self.whole) * 1.35 - .35, 0, 1)
        u = u * u * (3 - 2 * u)
        a, b, c, d = self.way
        return a + (c - a) * u, b + (d - b) * u

    def back_to(self, lv):
        """The cave behind is that of level lv from now on."""
        if self.back == lv:
            return
        if self.next != lv:
            self.next = lv
            self.making = art.cave(self.backs[1], lv)
        if self.making:
            for _ in self.making:
                pass
            self.making = None
        self.backs.reverse()
        self.back, self.next = lv, self.back
        self.veil = 1.0

    def paint_ahead(self):
        """A little of the next level's cave each frame, once it comes near."""
        row = self.hero.y / T - self.level * LH
        want = self.level + 1 if row > 24 else self.level - 1 if row < 9 else -1
        if self.making is None and 0 <= want < N and self.next != want:
            self.next = want
            self.making = art.cave(self.backs[1], want)
        if self.making is not None:
            try:
                next(self.making)
            except StopIteration:
                self.making = None

    # ------------------------------------------------------------------ draw
    def draw(self):
        fb = self.fb
        cx, cy = self.cx, self.cy
        t = self.n * STEP
        w = self.w
        h = self.hero
        lv = self.level
        pal = PAL[lv]
        art.wrap(fb, self.backs[0], cx * 2 // 5, cy * 2 // 5, 0)
        if self.veil > 0:
            fb.blend(0, 0, VW, VH, 0, int(230 * self.veil))
            self.veil -= .05
        if cy < 8 * T:
            g = 8 * T - cy              # the ground, in the window
            fb.blit(self.sky, -(cx * 260 // (LW * T - VW)), -cy - art.SKY, 0)
            for x, k in self.wood:
                if -160 < x - cx < VW + 160:
                    fb.blit(self.trees[k], x - cx - art.TREE_W // 2, g - art.TREE_H + 4, 1)
            if cx < 420:
                art.cabin(fb, 190 - cx, g, self.t)
            if 2350 < cx + VW and cx < 2950:
                art.tower(fb, 53 * T - cx, g, self.t)

        def seen(x, y, m=70):
            return -m < x - cx < VW + m and -m < y - cy < VH + m

        for x, y, ww, hh in w.drafts:   # the wind
            x0, y0 = x * T - cx, y * T - cy
            if x0 < VW and x0 + ww * T > 0 and y0 < VH and y0 + hh * T > 0:
                for k in range(16):
                    yy = y0 + hh * T - ((t * (420 + k * 13) + k * 397) % (hh * T))
                    xx = x0 + 12 + (k * 83) % (ww * T - 24)
                    if -80 < yy < VH:
                        fb.line(xx + 5 * math.sin(yy * .02), yy, xx, yy + 46, pal[5], 3, 70)
        for i, f in enumerate(w.lifts):     # what the lifts hang on
            x, y = lift_at(f, t)
            if f[0] == f[2] and -200 < x - cx < VW + 50:
                xx = int(x + f[4] * 25 - cx)
                top = max(0, (min(f[1], f[3]) - 2) * T - cy)
                end = min(VH, int(y) - cy)
                if end > top:
                    fb.rect(xx - 2, int(top), 4, int(end - top), scale(pal[5], .4))
        for f in w.foes:
            if f[0] == 4 and abs(f[2] * T - cy - VH / 2) < VH:      # a saw's rail
                a, b = min(f[1], f[3]) * T + 25 - cx, max(f[1], f[3]) * T + 25 - cx
                if b > 0 and a < VW:
                    fb.line(a, f[2] * T + 29 - cy, b, f[2] * T + 29 - cy, 0x5A5048, 4)
        self.tiles.draw(fb, cx, cy)

        self.live_tiles(fb, cx, cy, t, pal)
        for i, (x, y) in enumerate(w.beacons):
            if seen(x * T, y * T, 100):
                art.beacon(fb, x * T + 25 - cx, y * T + T - cy, self.t, i == self.lit)
        for i, (x, y) in enumerate(w.gems):
            if i not in self.gems and seen(x * T, y * T, 30):
                art.gem(fb, x * T + 25 - cx, y * T + 27 - cy, self.t, pal[6])
        for i, (x, y) in enumerate(w.relics):
            if i not in self.relics and seen(x * T, y * T):
                art.relic(fb, x * T + 25 - cx, y * T + 22 - cy, self.t + i, i)
        for i, (x, y) in enumerate(w.birds):
            if i not in self.birds and seen(x * T, y * T):
                art.bird(fb, x * T + 25 - cx, y * T + 25 - cy, self.t, i, abs(x * T - h.x) + abs(y * T - h.y) < 420)
        x, y = w.heart
        if seen(x * T, y * T, 340):
            k = 1.0 + (min(self.wait, 3) * .5 if self.state == "won" else 0)
            art.heart(fb, x * T + 25 - cx, y * T + 25 - cy, self.t, k)
        for f in w.lifts:
            x, y = lift_at(f, t)
            if seen(x, y, 160):
                art.lift(fb, x - cx, y - cy, f[4] * T, t)
        for i, p in enumerate(w.pods):
            if i != h.pod and seen(p[0] * T, p[1] * T):
                since = t - h.used.get(i, -9)
                if since > 3:
                    x, y = pod_at(p, t)
                    art.pod(fb, x - cx, y - cy, self.t, min(1.0, .3 + (since - 3) * 1.5))
        for f in w.foes:
            if abs(f[2] * T - cy - VH / 2) < VH and min(f[1], f[3]) * T - 340 < cx + VW and max(f[1], f[3]) * T + 340 > cx:
                x, y, r, u = foe_at(f, t)
                if seen(x, y, 80):
                    art.foe(fb, f[0], x - cx, y - cy, r, u, self.t, min(f[2] // LH, 7), f)
        for i, c in enumerate(w.carts):
            if i != h.cart and seen(h.carts[i], c[2] * T, 60):
                art.cart(fb, h.carts[i] - cx, (c[2] + 1) * T - 8 - cy, 0)

        if self.state == "fallen":
            x, y = self.carried()
            x, y = x - cx, y - 40 - cy + 6 * math.sin(self.t * 9)
            fb.glow(x, y, 90, 0xA07020, 220)
            fb.disc(x, y, 13, 0xFFE9A0)
            fb.disc(x, y, 7, 0xFFFFFF)
            self.sparks.burst(x, y, 0xFFD070, 3, 120, .6)
        else:
            self.draw_wren(fb, h.x - cx, h.y - cy, t)
        for x, y, ww, hh in w.waters:   # the water, over all that is in it
            x0, y0, x1, y1 = x * T - cx, y * T - cy, (x + ww) * T - cx, (y + hh) * T - cy
            a, b, c, d = max(0, x0), max(0, y0), min(VW, x1), min(VH, y1)
            if c > a and d > b:
                fb.blend(a, b, c - a, d - b, 0x1C6CB0, 84)
                if y0 >= 0 and w.at(x, y - 1) != WATER:
                    for k in range(a // 25, c // 25 + 1):       # its skin
                        xx = k * 25
                        if a <= xx < c and w.at((xx + cx) // T, y) == WATER and w.at((xx + cx) // T, y - 1) == AIR:
                            yy = y0 + int(3 * math.sin(self.t * 2.4 + (xx + cx) * .03))
                            fb.rect(xx, yy, min(25, c - xx), 4, 0xBFF4FF)
                            fb.rect(xx, yy + 4, min(25, c - xx), 3, 0x59B8E0)
                for k in range(7):
                    yy = y1 - ((t * (50 + k * 9) + k * 211) % (hh * T))
                    xx = x0 + (k * 331 + int(t / 9) * 57) % (ww * T)
                    if 0 < yy < VH and 0 < xx < VW and w.at(int((xx + cx) // T), int((yy + cy) // T)) == WATER:
                        fb.ring(xx + 4 * math.sin(yy * .05), yy, 4 + k % 3 * 2, 2, 0xBFF4FF, 150)
        self.parts.draw(fb)
        self.sparks.draw(fb)
        self.floats.draw(fb)
        fb.blit(self.panel, 0, VH)
        self.draw_panel(fb, t)
        if self.state == "title":
            self.draw_title(fb)
        elif self.state == "won":
            self.draw_won(fb)
        else:
            self.draw_head(fb)

    def look_over(self):
        """The lava and the caps on the map: they are drawn alive."""
        g = self.w.g
        self.pools, self.caps = [], []
        for ty in range(LH * N):
            k = ty * LW
            end = k + LW
            while k < end:
                v = g[k]
                if v == LAVA:
                    a = k
                    while k < end and g[k] == LAVA:
                        k += 1
                    self.pools.append((a - ty * LW, ty, k - a, g[a - LW] != LAVA))
                    continue
                if v == SPRING:
                    self.caps.append((k - ty * LW, ty))
                k += 1

    def live_tiles(self, fb, cx, cy, t, pal):
        """Tiles that move: lava, caps, and what is about to crumble."""
        sin = math.sin
        for tx, ty, n, top in self.pools:
            x, y, wd = tx * T - cx, ty * T - cy, n * T
            if y > VH or y < -T or x > VW or x + wd < 0:
                continue
            sap = 2 * LH <= ty < 3 * LH               # up there it is glowing sap
            c0, c1 = (0xB8FF6A, 0x2A7A3A) if sap else (0xFFB03A, 0xC82A0A)
            if not top:
                fb.gradient(x, y, wd, T, c1, scale(c1, .45))
                continue
            fb.gradient(x, y + 8, wd, T - 8, c0, c1)
            for j in range(n):
                xx = x + j * T
                if -T < xx < VW:
                    for e in (0, 25):
                        fb.rect(xx + e, y + 5 + int(5 * sin(self.t * 2.2 + (xx + e + cx) * .045)), 25, 9,
                                0xF4FFC0 if sap else 0xFFF0A0)
                    if j % 3 == 1:
                        fb.glow(xx, y + 6, 90, 0x2A6020 if sap else 0x8A3010, 150)
        for tx, ty in self.caps:
            x, y = tx * T + 25 - cx, ty * T - cy
            if -60 < x < VW + 60 and -60 < y < VH + 60:
                q = 0.0
                s = self.sprung
                if s[0] == tx and abs(s[1] - ty) < 2 and 0 <= t - s[2] < 2:
                    q = math.exp(-(t - s[2]) * 7) * math.cos((t - s[2]) * 26)
                art.cap(fb, x, y, q, pal[6])
        for k, m in self.mend.items():
            if t < m - 3.0:
                x, y = (k % LW) * T - cx, (k // LW) * T - cy
                fb.rect(x + int(uniform(-2, 3)), y + int(uniform(0, 5)), T, 5, 0xFFE0B0)
                if rnd() < .3:
                    self.parts.add(x + uniform(0, T), y + 14, 0, 40, .5, 0xB08860, 5, 2)

    def draw_wren(self, fb, x, y, t):
        h = self.hero
        if h.mode == HANGING:
            art.pod(fb, x, y - HANG - 6, self.t, 1.0 if t - h.since < 7 or self.t * 6 % 1 < .6 else .8)
        if self.pose == "ride":
            art.wren(fb, x, y - 14, h.face, "air" if h.coyote <= 0 else "stand", self.ph)
            art.cart(fb, x, y - 8, h.x * .1)
            if h.coyote > 0 and rnd() < .5:
                self.parts.add(x - h.face * 24, y - 4, -h.face * uniform(60, 240), uniform(-160, -20), .3, 0xFFD88A, 4)
        else:
            art.wren(fb, x, y, h.face, self.pose, self.ph, self.dy if self.pose == "stand" else 0)

    def draw_head(self, fb):
        for d, c0, c1 in ((3, 0x140C06, 0x140C06), (0, 0xFFFFFF, mix(PAL[self.level][5], 0xFFFFFF, .3))):
            fb.text("%06d" % self.score, 26 + d, 26 + d, c0, 4)
            fb.text("LEVEL %d" % (self.level + 1), 28 + (d > 0) * 2, 66 + (d > 0) * 2, c1, 2)
        if 0 < self.banner < 3.15:
            a = min(1.0, self.banner * 1.5, (3.2 - self.banner) * 3)
            name, line = NAMES[self.level]
            fb.blend(0, 210, W, 150, 0x05030F, int(150 * a))
            sc = 5 if len(name) < 17 else 4
            text_center(fb, "LEVEL %d" % (self.level + 1), 226, scale(PAL[self.level][6], a), 2)
            neon_text(fb, name, 258, scale(PAL[self.level][5], a), sc, glow=a > .6)
            text_center(fb, line, 322, scale(0xFFFFFF, .75 * a), 2)

    def draw_panel(self, fb, t):
        bx, by = (self.base[0], self.base[1]) if self.base else STICK
        kx, ky = self.knob
        if self.base and by < VH + 40:
            fb.ring(bx, by, 105, 3, ACC, 110)
        fb.disc(bx + kx, by + ky, 50, scale(ACC, .55 if self.base else .35), 235)
        fb.ring(bx + kx, by + ky, 50, 4, ACC)
        x, y = BUTTON
        fb.disc(x, y, 90 if self.jump else 96, scale(ACC, .75 if self.jump else .35))
        fb.ring(x, y, 90 if self.jump else 96, 4, ACC)
        fb.tri(x - 32, y + 14, x + 32, y + 14, x, y - 34, 0xFFFFFF)
        # between the thumbs: who has been found, and which way to go
        for i in range(8):
            xx, yy = 348 + (i % 4) * 26, 1052 + (i // 4) * 26
            if i in self.birds:
                fb.disc(xx, yy, 9, art.BIRD[i])
            else:
                fb.ring(xx, yy, 9, 2, 0x8A6A48)
        fb.text("%d" % len(self.relics), 384, 1106, 0xFFD23F, 2)
        fb.text("/%d" % len(self.w.relics), 384 + 16 * len(str(len(self.relics))), 1106, 0xA88A68, 2)
        fb.disc(364, 1113, 8, 0xF0B840)
        lv = self.level
        i = lv
        if i < len(self.w.birds) and i not in self.birds:
            gx, gy = self.w.birds[i]
            c, name = art.BIRD[i], BIRDS[i]
        elif lv == N - 1:
            gx, gy = self.w.heart
            c, name = 0xFFD88A, "HEART"
        else:
            gx, gy = next(b for b in self.w.beacons if b[1] >= (lv + 1) * LH)
            c, name = 0x7CFFC8, "DOWN"
        a = math.atan2(gy * T - self.hero.y, gx * T - self.hero.x)
        x, y = 388, 1194
        fb.ring(x, y, 40, 2, 0x6A4A2C)
        ca, sa = math.cos(a), math.sin(a)
        fb.tri(x + 34 * ca, y + 34 * sa, x - 18 * ca - 17 * sa, y - 18 * sa + 17 * ca, x - 18 * ca + 17 * sa,
               y - 18 * sa - 17 * ca, c)
        text_center(fb, name, 1250, c, 2, x)

    def draw_title(self, fb):
        x = W // 2
        for y, hh in ((150, 150), (470, 520)) if self.saved else ((150, 150), (560, 330)):     # signs, on boards
            fb.rrect(46, y, W - 92, hh, 16, 0x3A2412)
            fb.rrect(52, y + 5, W - 104, hh - 12, 13, 0x7A5230)
            for k in range(1, hh // 50):
                fb.rect(54, y + k * 50, W - 108, 3, 0x5A3A20)
            for sx in (70, W - 82):
                for sy in (y + 18, y + hh - 32):
                    fb.disc(sx + 6, sy + 6, 6, 0xB8C0CC)
        neon_text(fb, "BRAMBLE", 168, 0xFFE9A8, 8, glow=False)
        neon_text(fb, "DEEP", 238, ACC, 6, glow=False)
        y = 490 if self.saved else 582
        for k, (q, c) in enumerate((("THE MINE'S EIGHT CANARIES", 0xFFF4D8), ("FLEW OFF INTO THE DARK.", 0xFFF4D8),
                                    ("BRING THEM HOME.", 0xFFF4D8), ("", 0),
                                    ("LEFT THUMB: WALK, CLIMB, SWIM", 0xFFD98A), ("RIGHT THUMB: JUMP, LET GO", 0xFFD98A))):
            text_center(fb, q, y + k * 28, c, 2)
        if self.saved:
            text_center(fb, "LEVEL %d  %d POINTS  %d OF 8 BIRDS" % (self.level + 1, self.score, len(self.birds)), 696, 0xFFFFFF, 2)
            for y, h, c, q in ((738, 112, 0x5AA03A, "CONTINUE"), (872, 92, 0xA88A68, "NEW JOURNEY")):
                fb.rrect(145, y, 460, h, h // 2, c)
                fb.rrect(149, y + 4, 452, h - 8, h // 2 - 4, mix(c, 0, .55))
                text_center(fb, q, y + h // 2 - 16, 0xFFFFFF, 4)
        else:
            text_center(fb, "TAP TO SET OUT", 810, scale(0xFFE05A, .7 + .3 * math.sin(self.t * 4)), 4)

    def draw_won(self, fb):
        k = self.wait
        x, y = self.w.heart[0] * T + 25 - self.cx, self.w.heart[1] * T + 25 - self.cy
        for j, i in enumerate(sorted(self.birds)):     # they came along
            a = k * .7 + j * 6.2832 / max(1, len(self.birds))
            r = 230 * min(1.0, k)
            art.bird(fb, x + r * math.cos(a), y + r * .62 * math.sin(a), self.t, i, True)
        if k > 1.2:
            a = min(1.0, k - 1.2)
            fb.blend(0, 90, W, 300, 0x05030F, int(170 * a))
            neon_text(fb, "ALL THAT LIGHT", 112, scale(0xFFE08A, a), 6)
            m = int(self.secs)
            for j, (s, c) in enumerate((("CANARIES  %d OF 8" % len(self.birds), 0x7CFFC8),
                                        ("RELICS  %d OF %d" % (len(self.relics), len(self.w.relics)), 0xFFD23F),
                                        ("CRYSTALS  %d OF %d" % (len(self.gems), len(self.w.gems)), 0x9FE8FF),
                                        ("TIME  %d:%02d   FALLS  %d" % (m // 60, m % 60, self.falls), 0xFFFFFF),
                                        ("SCORE  %d" % self.score, 0xFFFFFF))):
                if k > 1.6 + j * .35:
                    text_center(fb, s, 190 + j * 38, c, 3)


def preview(fb, x, y, w, h, t):
    """Wren walks out of the wood, and takes a pod over the gap."""
    fb.gradient(x, y, w, h, 0x6AB4E0, 0xE6F4D8)
    fb.disc(x + w * .8, y + 38, 20, 0xFFF6CC)
    for k in range(3):
        xx = x + (k * 230 + t * 9) % (w + 160) - 80
        for j in (-1, 0, 1):
            fb.disc(xx + j * 20, y + 34 + (k * 17) % 26 + abs(j) * 5, 17 - abs(j) * 5, 0xFFFFFF, 220)
    for k in range(-1, 13):
        xx = x + k * 62 - t * 5 % 62
        fb.tri(xx - 34, y + h - 24, xx + 34, y + h - 24, xx, y + h - 112 - (k * 37) % 5, 0x7AB08A)
    for k, xx in enumerate((.07, .2, .33, .93)):
        xx = x + xx * w
        if k & 1:
            for j in range(3):
                fb.tri(xx - 40 + j * 9, y + h - 44 - j * 28, xx + 40 - j * 9, y + h - 44 - j * 28, xx, y + h - 92 - j * 26, mix(0x2E7040, 0x5AA858, j / 2))
            fb.rect(int(xx - 5), y + h - 46, 10, 24, 0x6A4A30)
        else:
            fb.rect(int(xx - 6), y + h - 80, 12, 58, 0x7A5230)
            for j, (a, b, q) in enumerate(((-20, 0, 26), (20, 0, 26), (0, -22, 30), (-8, -14, 17))):
                fb.disc(xx + a, y + h - 92 + b, q, mix(0x3E8A38, 0x8CC850, j / 3))
    g = y + h - 24
    for a, b in ((0, .56), (.84, 1)):
        fb.rect(x + int(w * a), g, int(w * (b - a)) + 1, 24, 0x5A4028)
        fb.rect(x + int(w * a), g, int(w * (b - a)) + 1, 6, 0x7CC84A)
    fb.rect(x + int(w * .56), g, int(w * .28), 24, 0x241810)
    u = t * .16 % 1.0
    if u < .55:
        art.wren(fb, x + 40 + u / .55 * (w * .46), g, 1, "run", t * 11)
    else:
        k = (u - .55) / .45
        xx, yy = x + 40 + w * .46 + k * w * .32, g - 40 * math.sin(k * 3.14) + 4 * math.sin(t * 3) * k
        art.pod(fb, xx, yy - 104, t, .7)
        art.wren(fb, xx, yy, 1, "hang", t * 4)
    art.bird(fb, x + w - 40, g - 24, t, 0, True)
