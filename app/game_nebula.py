# NEBULA STRIKE: a vertical sci-fi shooter for the arcade page (games.py).
#
# Your fighter flies just above your finger and fires on its own. Saucer
# swarms weave down the screen, darts lock on and dive at you, armoured
# turrets park and spit aimed bursts, and every fifth wave the Leviathan
# mothership fills the sky with spiral bullet patterns. Shot-down enemies
# drop power-ups: S spread shot, R rapid fire, H shield, B nova bomb.
import math

import fbdev
from gamekit import (W, H, Particles, Floaters, clamp, hsv, mix, rnd, scale,
                     text_center, uniform, neon_text)

NAME = "NEBULA STRIKE"
TAG = "Sci-fi shooter"
ACCENT = 0x22E1FF

CYAN = 0x22E1FF
PINK = 0xFF2BD6
ORANGE = 0xFF7A1A
GREEN = 0x2BFF88
GOLD = 0xFFD23F
WHITE = 0xF4F8FF

POWER = {
    "S": (CYAN, "SPREAD"),
    "R": (GOLD, "RAPID"),
    "H": (GREEN, "SHIELD"),
    "B": (PINK, "NOVA"),
}

_nebula = None


def nebula():
    """A tileable nebula (top and bottom match), rendered once."""
    global _nebula
    if _nebula is not None:
        return _nebula
    fb = fbdev.FB(None, W, H)
    fb.gradient(0, 0, W, H // 2, 0x03030C, 0x0A0520)
    fb.gradient(0, H // 2, W, H - H // 2, 0x0A0520, 0x03030C)
    cols = (0x5A1890, 0x16207A, 0x007C8A, 0x9C1060, 0x2A2E9A, 0x3C0A60)
    for i in range(46):
        x = uniform(-100, W + 100)
        y = uniform(0, H)
        r = int(uniform(110, 330))
        c = cols[i % len(cols)]
        st = int(uniform(45, 95))
        for dy in (-H, 0, H):
            if -r < y + dy < H + r:
                fb.glow(x, y + dy, r, c, st)
    # dust lanes and star clusters
    for i in range(30):
        x, y = uniform(0, W), uniform(0, H)
        for dy in (-H, 0, H):
            if -60 < y + dy < H + 60:
                fb.glow(x, y + dy, int(uniform(20, 60)), 0x8080C0, 40)
    for i in range(420):
        b = int(uniform(40, 150))
        fb.rect(int(uniform(0, W)), int(uniform(0, H)), 1, 1, (b << 16) | (b << 8) | min(255, b + 40))
    _nebula = fb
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


class Game:
    def __init__(self, fb, kit):
        self.fb = fb
        self.kit = kit
        self.neb = nebula()
        self.reset()

    # ---------------------------------------------------------------- setup
    def reset(self):
        self.px, self.py = W / 2, H - 300.0
        self.pvx = 0.0
        self.bank = 0.0
        self.lives = 3
        self.shield = False
        self.invul = 1.5
        self.spread = 0
        self.rapid = 0.0
        self.fire_cd = 0.0
        self.score = 0
        self.kills = 0
        self.mult = 1
        self.wave = 0
        self.wave_t = 0.0
        self.banner = 0.0
        self.queue = []         # [time, kind, args]
        self.enemies = []
        self.shots = []         # [x, y, vx, vy]
        self.bullets = []       # [x, y, vx, vy, r, color]
        self.drops = []         # [x, y, kind, t]
        self.parts = Particles(480)
        self.parts.drag = 1.8
        self.text = Floaters()
        self.flash = 0.0
        self.flash_col = WHITE
        self.scroll = 0.0
        self.t = 0.0
        self.over = False
        self.dying = 0.0
        self.boss = None
        self.stars = []
        for layer, (n, spd, size, b) in enumerate(((70, 60, 1, 110), (40, 160, 2, 170), (18, 420, 3, 235))):
            for _ in range(n):
                self.stars.append([uniform(0, W), uniform(0, H), spd * uniform(0.8, 1.2), size, b])
        self.next_wave()

    # ---------------------------------------------------------------- waves
    def next_wave(self):
        self.wave += 1
        self.wave_t = 0.0
        self.banner = 2.2
        n = self.wave
        q = self.queue
        if n % 5 == 0:
            q.append([1.6, "boss", ()])
            return
        d = 1 + 0.12 * n
        pat = n % 4
        if pat == 1:
            # two weaving saucer snakes
            for i in range(8 + n):
                q.append([0.5 + i * 0.32, "drone", (150, -40, 110, 1.6, 230 * min(1.6, d))])
                q.append([0.66 + i * 0.32, "drone", (W - 150, -40, 110, 1.6, 230 * min(1.6, d))])
        elif pat == 2:
            # saucer grid that hovers and fires, then a dart strike
            cols = 5
            for r in range(2 + n // 4):
                for c in range(cols):
                    q.append([0.4 + r * 0.5 + c * 0.08, "grid", (110 + c * (W - 220) / (cols - 1), 170 + r * 110)])
            for i in range(3 + n // 2):
                q.append([4.5 + i * 0.45, "dart", (uniform(90, W - 90),)])
        elif pat == 3:
            # turrets with escort darts
            for i in range(2 + n // 6):
                q.append([0.6 + i * 1.6, "turret", (uniform(140, W - 140),)])
            for i in range(6 + n // 2):
                q.append([1.5 + i * 0.55, "dart", (uniform(90, W - 90),)])
        else:
            # a big zig-zag swarm from both sides
            for i in range(14 + n):
                side = i % 2
                q.append([0.4 + i * 0.22, "drone", (90 if side else W - 90, -40, 260, 0.9, 260 * min(1.7, d))])
            q.append([3.0, "turret", (W / 2,)])

    def spawn(self, kind, args):
        n = self.wave
        if kind == "drone":
            x, y, amp, w, vy = args
            e = Enemy("drone", x, y, 2 + n // 6, 100)
            e.vy = vy
            e.amp = amp
            e.w = w
            e.r = 30
        elif kind == "grid":
            x, y = args
            e = Enemy("drone", x, -40, 3 + n // 6, 120)
            e.state = 1        # flying to its slot
            e.tx, e.ty = x, y
            e.r = 30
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
        else:
            e = Enemy("boss", W / 2, -260, 160 + 40 * (n // 5), 5000)
            e.r = 120
            e.fire = 1.0
            e.ang = 0.0
            self.boss = e
        self.enemies.append(e)

    # ---------------------------------------------------------------- update
    def step(self, dt, touch):
        self.t += dt
        self.scroll = (self.scroll + 70 * dt) % H
        for s in self.stars:
            s[1] += s[2] * dt
            if s[1] > H:
                s[1] -= H
                s[0] = uniform(0, W)
        self.parts.tick(dt)
        self.text.tick(dt)
        self.flash = max(0.0, self.flash - dt * 2.5)
        self.banner = max(0.0, self.banner - dt)

        if self.dying > 0:
            self.dying -= dt
            if self.dying <= 0:
                self.over = True
            self._move_world(dt)
            return

        # the ship flies above the finger, eased
        if touch.down:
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

        # guns
        self.fire_cd -= dt
        if self.fire_cd <= 0:
            self.fire_cd += 0.075 if self.rapid > 0 else 0.13
            self.fire_cd = max(self.fire_cd, 0.02)
            y = self.py - 56
            self.shots.append([self.px, y, 0.0, -1500.0])
            if self.spread >= 1:
                self.shots.append([self.px - 22, y + 18, -190.0, -1450.0])
                self.shots.append([self.px + 22, y + 18, 190.0, -1450.0])
            if self.spread >= 2:
                self.shots.append([self.px - 34, y + 30, -420.0, -1350.0])
                self.shots.append([self.px + 34, y + 30, 420.0, -1350.0])

        # spawn queue and wave progress
        self.wave_t += dt
        due = [q for q in self.queue if q[0] <= self.wave_t]
        if due:
            self.queue = [q for q in self.queue if q[0] > self.wave_t]
            for q in due:
                self.spawn(q[1], q[2])
        if not self.queue and not self.enemies and self.wave_t > 1.0:
            self.next_wave()

        self._move_world(dt)
        self._collide()

    def _move_world(self, dt):
        # player shots
        keep = []
        for s in self.shots:
            s[0] += s[2] * dt
            s[1] += s[3] * dt
            if -40 < s[1] and -20 < s[0] < W + 20:
                keep.append(s)
        self.shots = keep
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
            else:
                self._boss(e, dt)
            if e.y > H + 120 or e.x < -200 or e.x > W + 200:
                if e.kind == "boss":
                    keep.append(e)
                continue
            keep.append(e)
        self.enemies = keep

    def _boss(self, e, dt):
        if e.state == 0:
            e.y += (230 - e.y) * min(1.0, dt * 1.2)
            if e.y > 220:
                e.state = 1
            return
        e.x = W / 2 + math.sin(e.t * 0.55) * 200
        e.y = 230 + math.sin(e.t * 0.9) * 30
        e.ang += dt * (1.2 if e.hp > e.max_hp * 0.4 else 2.0)
        e.fire -= dt
        spd = 300 + 10 * self.wave
        if e.fire <= 0:
            phase = int(e.t / 6) % 3
            if e.hp < e.max_hp * 0.4:
                phase = 2 + int(e.t / 4) % 2
            if phase == 0:      # double spiral
                e.fire = 0.085
                for k in (0, math.pi):
                    a = e.ang * 2.2 + k
                    self.bullets.append([e.x + math.cos(a) * 60, e.y + math.sin(a) * 60,
                                         math.cos(a) * spd, math.sin(a) * spd, 10, PINK])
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
                    self.bullets.append([e.x, e.y, math.cos(a) * spd * 0.8, math.sin(a) * spd * 0.8, 11, CYAN])
            else:               # spiral + aimed
                e.fire = 0.12
                a = e.ang * 3.1
                for k in (0, 2.094, 4.189):
                    self.bullets.append([e.x, e.y, math.cos(a + k) * spd, math.sin(a + k) * spd, 10, PINK])
                if rnd() < 0.15:
                    self.aimed(e.x, e.y + 60, spd + 120, GOLD)

    def aimed(self, x, y, speed, color, off=0.0):
        a = math.atan2(self.py - y, self.px - x) + off
        self.bullets.append([x, y, math.cos(a) * speed, math.sin(a) * speed, 10, color])

    def _collide(self):
        # shots vs enemies
        keep = []
        for s in self.shots:
            hit = None
            for e in self.enemies:
                dx, dy = s[0] - e.x, s[1] - e.y
                if dx * dx + dy * dy < (e.r + 8) * (e.r + 8):
                    hit = e
                    break
            if hit is None:
                keep.append(s)
                continue
            hit.hp -= 1
            hit.hit = 0.06
            self.parts.add(s[0], s[1], uniform(-200, 200), uniform(80, 260), 0.25, WHITE, 2, 0)
            if hit.hp <= 0 and not hit.dead:
                self.kill(hit)
        self.shots = keep
        self.enemies = [e for e in self.enemies if not e.dead]
        if self.invul > 0:
            return
        # bullets and bodies vs the player (a small hitbox: the cockpit)
        px, py = self.px, self.py
        for b in self.bullets:
            dx, dy = b[0] - px, b[1] - py
            if dx * dx + dy * dy < (b[4] + 12) ** 2:
                self.bullets.remove(b)
                self.hurt()
                return
        for e in self.enemies:
            dx, dy = e.x - px, e.y - py
            if dx * dx + dy * dy < (e.r + 18) ** 2:
                if e.kind != "boss":
                    e.hp = 0
                    self.kill(e)
                    self.enemies = [q for q in self.enemies if not q.dead]
                self.hurt()
                return
        for d in self.drops:
            dx, dy = d[0] - px, d[1] - py
            if dx * dx + dy * dy < 60 * 60:
                self.drops.remove(d)
                self.pickup(d[2])
                return

    def kill(self, e):
        e.dead = True
        self.kills += 1
        self.mult = 1 + min(7, self.kills // 10)
        pts = e.score * self.mult
        self.score += pts
        big = e.kind in ("turret", "boss")
        col = {"drone": PINK, "dart": ORANGE, "turret": GREEN, "boss": PINK}[e.kind]
        p = self.parts
        p.burst(e.x, e.y, col, 40 if big else 22, 700 if big else 520, 0.8, 4, 0)
        p.burst(e.x, e.y, WHITE, 10, 300, 0.4, 3, 1)
        p.burst(e.x, e.y, scale(col, 0.7), 10 if big else 5, 380, 1.0, 12 if big else 8, 2)
        p.add(e.x, e.y, 0, 0, 0.35, col, 110 if big else 70, 3)
        p.ring(e.x, e.y, col, 160 if big else 90, 0.45, 8 if big else 5)
        self.text.add(e.x, e.y - 30, str(pts), mix(col, WHITE, 0.4), 3 if big else 2, 0.8)
        self.kit.shake.kick(14 if big else 5)
        self.kit.buzz.pulse(45 if big else 18, 0.9 if big else 0.6)
        if e.kind == "boss":
            self.boss = None
            self.flash = 1.0
            self.flash_col = PINK
            for i in range(6):
                a = i * 1.047
                x, y = e.x + math.cos(a) * 90, e.y + math.sin(a) * 60
                p.burst(x, y, hsv(i / 6), 26, 620, 1.1, 5, 0)
                p.ring(x, y, hsv(i / 6), 200, 0.7, 8)
            self.bullets = []
            self.kit.shake.kick(30)
            for k in "SRH":
                self.drops.append([e.x + uniform(-80, 80), e.y, k, 0.0])
        elif rnd() < (0.35 if e.kind == "turret" else 0.07):
            k = "SRHB"[int(rnd() * 4)]
            self.drops.append([e.x, e.y, k, 0.0])

    def pickup(self, k):
        col, label = POWER[k]
        self.kit.buzz.pulse(25, 0.5)
        self.parts.ring(self.px, self.py, col, 120, 0.4, 5)
        self.text.add(self.px, self.py - 80, label, col, 3, 1.0)
        self.score += 250
        if k == "S":
            self.spread = min(2, self.spread + 1)
        elif k == "R":
            self.rapid = 9.0
        elif k == "H":
            self.shield = True
        else:
            self.flash = 0.9
            self.flash_col = PINK
            for b in self.bullets:
                self.parts.add(b[0], b[1], 0, 0, 0.3, b[5], 24, 3)
            self.bullets = []
            self.parts.ring(self.px, self.py, PINK, 900, 0.8, 18)
            for e in self.enemies:
                e.hp -= 12
                e.hit = 0.1
                if e.hp <= 0:
                    self.kill(e)
            self.enemies = [e for e in self.enemies if not e.dead]
            self.kit.shake.kick(18)

    def hurt(self):
        p = self.parts
        if self.shield:
            self.shield = False
            self.invul = 1.0
            p.ring(self.px, self.py, GREEN, 140, 0.5, 8)
            self.kit.buzz.pulse(40, 0.7)
            self.kit.shake.kick(8)
            return
        self.lives -= 1
        self.kills = 0
        self.mult = 1
        self.spread = max(0, self.spread - 1)
        p.burst(self.px, self.py, CYAN, 50, 700, 1.0, 4, 0)
        p.burst(self.px, self.py, WHITE, 16, 400, 0.6, 9, 2)
        p.ring(self.px, self.py, CYAN, 220, 0.6, 10)
        p.add(self.px, self.py, 0, 0, 0.5, CYAN, 140, 3)
        self.kit.shake.kick(22)
        self.kit.buzz.pulse(120, 1.0)
        self.flash = 0.7
        self.flash_col = 0xFF2040
        # clear the air around the wreck
        self.bullets = [b for b in self.bullets if (b[0] - self.px) ** 2 + (b[1] - self.py) ** 2 > 300 * 300]
        if self.lives <= 0:
            self.dying = 1.6
            self.invul = 99
        else:
            self.invul = 2.2

    # ---------------------------------------------------------------- draw
    def draw(self):
        fb = self.fb
        off = int(self.scroll)
        fb.blit(self.neb, 0, off - H)
        fb.blit(self.neb, 0, off)
        for x, y, spd, size, b in self.stars:
            c = (b << 16) | (b << 8) | min(255, b + 30)
            if size >= 3:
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
        if self.dying <= 0 and not (self.invul > 0 and int(self.t * 14) % 2):
            self.draw_ship(fb, self.px, self.py, self.bank, t)
        self.parts.draw(fb)
        for b in self.bullets:
            fb.glow(b[0], b[1], b[4] * 2 + 6, b[5], 200)
            fb.disc(b[0], b[1], b[4] * 0.7, mix(b[5], WHITE, 0.75))
        self.text.draw(fb)
        if self.flash > 0:
            fb.blend(0, 0, W, H, self.flash_col, int(120 * self.flash))
        self.draw_hud(fb)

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
            # nose along a, wings behind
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
            if e.hp < e.max_hp:
                w = int(80 * e.hp / e.max_hp)
                fb.rect(int(x) - 40, int(y) - 70, 80, 6, 0x10241C)
                fb.rect(int(x) - 40, int(y) - 70, w, 6, GREEN)
        else:
            self.draw_boss(fb, e, t, hit)

    def draw_boss(self, fb, e, t, hit):
        x, y = e.x, e.y
        fb.glow(x, y, 240, 0x400828, 200)
        # four rotating arms with pods
        for i in range(4):
            a = e.ang + i * 1.5708
            ca, sa = math.cos(a), math.sin(a)
            fb.quad(x + ca * 40 - sa * 26, y + sa * 40 + ca * 26,
                    x + ca * 175 - sa * 12, y + sa * 175 + ca * 12,
                    x + ca * 175 + sa * 12, y + sa * 175 - ca * 12,
                    x + ca * 40 + sa * 26, y + sa * 40 - ca * 26, 0x2A0F3E)
            px, py = x + ca * 180, y + sa * 180
            fb.disc(px, py, 22, 0x3D1255)
            fb.glow(px, py, 34, PINK, 200)
        fb.disc(x, y, 112, 0xFFFFFF if hit else 0x1C0A2E)
        fb.ring(x, y, 116, 6, 0xFF2BA0)
        fb.ring(x, y, 84, 3, 0x7A2BFF)
        for i in range(12):
            a = -e.ang * 0.7 + i * 0.5236
            fb.disc(x + math.cos(a) * 98, y + math.sin(a) * 98, 5, CYAN if i % 2 else PINK)
        pul = 0.5 + 0.5 * math.sin(t * 5)
        fb.glow(x, y, int(70 + 20 * pul), 0xFF1040, 255)
        fb.disc(x, y, 30 + 6 * pul, 0xFF3060)
        fb.disc(x, y, 12, WHITE)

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
        # lives as small ships
        for i in range(self.lives):
            cx, cy = 236 + i * 34, 84
            fb.tri(cx, cy - 12, cx + 11, cy + 9, cx - 11, cy + 9, CYAN)
        if self.rapid > 0:
            fb.text("RAPID", 360, 76, GOLD, 2)
        if self.boss is not None:
            b = self.boss
            fb.rect(60, 132, W - 120, 12, 0x2A0A1E)
            fb.rect(60, 132, int((W - 120) * max(0, b.hp) / b.max_hp), 12, 0xFF2B7A)
            fb.text("LEVIATHAN", W // 2 - 72, 150, 0xFF8AC0, 2)
        if self.banner > 0:
            a = min(1.0, self.banner * 2, (2.2 - self.banner) * 4)
            col = scale(PINK if self.wave % 5 == 0 else CYAN, a)
            label = "WARNING" if self.wave % 5 == 0 else "WAVE %d" % self.wave
            neon_text(fb, label, H // 2 - 120, col, 8, glow=a > 0.5)
            if self.wave % 5 == 0:
                text_center(fb, "LEVIATHAN APPROACHING", H // 2, scale(WHITE, a), 3)


def preview(fb, x, y, w, h, t):
    """Small animated preview for the arcade menu card."""
    fb.gradient(x, y, w, h, 0x05041A, 0x1A0634)
    for i in range(26):
        sx = x + (i * 97) % w
        sy = y + int((i * 53 + t * (40 + i % 3 * 60)) % h)
        fb.rect(sx, sy, 2, 2 + (i % 3) * 3, 0x8080C0)
    fb.glow(x + w * 0.3, y + h * 0.4, int(h * 0.7), 0x5A1890, 120)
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
