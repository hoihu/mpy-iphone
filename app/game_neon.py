# NEON DRIVE: a synthwave pseudo-3D racer for the arcade page (games.py).
#
# Hold a finger on the screen to drive: where your finger is across the
# screen is where the car heads for across the road (middle = middle of the
# road, edges = road edges). It accelerates while you touch and coasts when
# you let go. Fast through a curve the tyres lose grip: the car slides wide
# and smokes, so ease off. Race the clock
# down a looping highway of curves and hills, weave through traffic and pass
# checkpoint gates for more time. Off the road you slow down; hitting a car or
# a palm costs speed.
#
# The road is the classic segment projection: the track is a list of short
# segments with a curve and a height, projected front to back each frame
# with hidden-surface clipping by hills, then roadside sprites and traffic
# drawn back to front, clipped to the hill in front of them.
import math

import fbdev
from gamekit import (W, H, Particles, Floaters, clamp, mix, rnd, scale,
                     text_center, uniform, neon_text)

NAME = "NEON DRIVE"
TAG = "Synthwave racer"
ACCENT = 0xFF8A3D

SEG = 200            # segment length (world units)
RW = 1100            # road half width
CAM_H = 1000         # camera height
DEPTH = 0.84         # camera depth (field of view ~100 degrees)
DRAW = 150           # segments drawn
RUMBLE = 3           # segments per rumble strip
HY = 560             # horizon line on screen
PS = 620             # projection scale (pixels per unit at depth 1)
MAXV = SEG * 60      # top speed: 60 segments a second
PLAYER_Z = CAM_H * DEPTH
GATE = 360           # segments between checkpoints

SKY = (0x090322, 0x2A0A55, 0x8A1A7A, 0xFF4D8D)
HAZE = 0x3A0E4E
GRASS = (0x0D0422, 0x12062C)
ROAD = (0x2A2052, 0x30265C)
RUMB = (0xFF2A6D, 0x2A0E3A)
LANE = 0x05D9E8
GRID = 0xC0208A

FOG = 16


def _fog_table(c):
    return [mix(c, HAZE, (i / (FOG - 1)) ** 1.6) for i in range(FOG)]


T_GRASS = [_fog_table(c) for c in GRASS]
T_ROAD = [_fog_table(c) for c in ROAD]
T_RUMB = [_fog_table(c) for c in RUMB]
T_LANE = _fog_table(LANE)
T_GRID = _fog_table(GRID)

_art = None


def art():
    """Sky with sun, mountains, cars and roadside sprites, made once."""
    global _art
    if _art is not None:
        return _art
    a = {}
    # sky with the striped sun
    sky = fbdev.FB(None, W, HY + 4)
    n = len(SKY) - 1
    seg_h = (HY + 4) // n
    for i in range(n):
        sky.gradient(0, i * seg_h, W, seg_h + 1 if i < n - 1 else HY + 4 - i * seg_h, SKY[i], SKY[i + 1])
    for i in range(90):
        y = int(uniform(0, HY * 0.55))
        b = int(uniform(60, 200))
        sky.rect(int(uniform(0, W)), y, 2 if b > 170 else 1, 2 if b > 170 else 1, (b << 16) | (b << 8) | 255)
    cx, cy, r = W // 2, HY - 150, 165
    sky.glow(cx, cy, 380, 0x80204A, 190)
    sky.glow(cx, cy, 230, 0xA0305A, 200)
    for yy in range(cy - r, HY + 4):
        dy = yy + 0.5 - cy
        if dy * dy >= r * r:
            continue
        f = (yy - (cy - r)) / (2.0 * r)
        # horizontal gaps that widen toward the bottom
        if f > 0.45:
            k = (f - 0.45) / 0.55
            band = int((yy - (cy - r)) / 4)
            gap = int(1 + k * 5)
            if (yy - int(cy - r * 0.1)) % 22 < gap:
                continue
        hw = math.sqrt(r * r - dy * dy)
        col = mix(0xFFF07A, 0xFF2E88, f ** 1.2)
        sky.rect(int(cx - hw), yy, int(2 * hw), 1, col)
    a["sky"] = sky

    # mountains, two layers, tileable horizontally (mode 1: black = clear)
    mw, mh = W * 2, 230
    mt = fbdev.FB(None, mw, mh)
    for layer, (col, rim, base, amp, n) in enumerate(((0x2A0E4E, 0x7A2A9A, 95, 70, 9), (0x150628, 0xFF2A9A, 35, 85, 7))):
        pts = []
        for i in range(n):
            pts.append((i * mw / n, mh - base - uniform(0.2, 1.0) * amp))
        pts.append((mw, pts[0][1]))
        for i in range(n):
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            xm, ym = (x0 + x1) / 2, max(y0, y1) + uniform(10, 50)
            for (ax, ay, bx, by) in ((x0, y0, xm, ym), (xm, ym, x1, y1)):
                mt.quad(ax, ay, bx, by, bx, mh, ax, mh, col)
                mt.line(ax, ay, bx, by, rim, 2)
    a["mount"] = mt

    a["cars"] = [_car_sprite(c) for c in (0x2BD9FF, 0xFFD23F, 0x9A4BFF, 0x2BFF88)]
    a["palm"] = _palm_sprite()
    a["lamp"] = _lamp_sprite()
    a["board"] = _board_sprite()
    a["gate"] = _gate_sprite()
    _art = a
    return a


def _car_sprite(body):
    s = fbdev.FB(None, 240, 150)
    dark = scale(body, 0.35)
    s.quad(30, 60, 210, 60, 232, 138, 8, 138, dark)          # lower body
    s.quad(26, 64, 214, 64, 226, 118, 14, 118, scale(body, 0.75))
    s.quad(58, 14, 182, 14, 206, 62, 34, 62, scale(body, 0.55))   # cabin
    s.quad(66, 22, 174, 22, 192, 58, 48, 58, 0x101828)            # rear window
    s.line(70, 26, 120, 26, 0x5A7AA0, 3)
    s.rect(20, 82, 200, 18, 0x200810)                             # tail light bar
    s.rect(24, 85, 64, 12, 0xFF2A40)
    s.rect(152, 85, 64, 12, 0xFF2A40)
    s.rect(96, 88, 48, 6, 0x701020)
    s.rect(14, 134, 50, 16, 0x050508)                             # tyres
    s.rect(176, 134, 50, 16, 0x050508)
    s.rect(84, 106, 72, 14, 0xE0E0F0)                             # plate
    s.text("MPY", 96, 109, 0x101020, 1)
    return s


def _palm_sprite():
    s = fbdev.FB(None, 260, 440)
    # trunk: a bending stack of ringed segments with a neon rim
    x, w = 150.0, 30.0
    for i in range(12):
        y0 = 440 - i * 28
        y1 = y0 - 30
        x1 = x - 1.6 * i * 0.7
        s.quad(x - w / 2, y0, x + w / 2, y0, x1 + w * 0.44, y1, x1 - w * 0.44, y1, 0x24102E)
        s.rect(int(x1 - w * 0.44), int(y1), int(w * 0.88), 3, 0x3A1A4A)
        s.line(x + w / 2, y0, x1 + w * 0.44, y1, 0xFF2A9A, 2)
        x, w = x1, w * 0.95
    tx, ty = x, 440 - 12 * 28
    # fronds: drooping leaves with a thickness, dark with a hot rim
    for i in range(11):
        a = -math.pi * 1.05 + i * math.pi * 1.1 / 10
        ln = uniform(110, 135)
        droop = 0.55 + 0.35 * abs(math.cos(a))
        mx, my = tx + math.cos(a) * ln * 0.5, ty + math.sin(a) * ln * 0.35 - 14
        ex, ey = tx + math.cos(a) * ln, ty + math.sin(a) * ln * 0.3 + ln * droop * 0.45
        nx, ny = -math.sin(a) * 9, math.cos(a) * 4
        s.quad(tx, ty, mx + nx, my - ny - 6, ex, ey, mx - nx, my + ny + 6, 0x1C0A26)
        s.line(tx, ty, mx + nx, my - ny - 6, 0xFF2A9A, 2)
        s.line(mx + nx, my - ny - 6, ex, ey, 0xFF2A9A, 2)
    s.disc(tx, ty, 9, 0x2A1236)
    return s


def _lamp_sprite():
    s = fbdev.FB(None, 90, 480)
    s.rect(40, 40, 10, 440, 0x2A2440)
    s.rect(44, 40, 3, 440, 0x5A4A80)
    s.quad(45, 40, 88, 26, 88, 36, 45, 50, 0x2A2440)
    s.rect(64, 34, 26, 10, 0xFFE8C0)
    return s


def _board_sprite():
    s = fbdev.FB(None, 380, 240)
    s.rect(60, 150, 14, 90, 0x2A2440)
    s.rect(306, 150, 14, 90, 0x2A2440)
    s.rect(4, 4, 372, 150, 0x0C0820)
    s.frame(4, 4, 372, 150, 0x05D9E8, 5)
    s.frame(14, 14, 352, 130, 0xFF2A9A, 2)
    s.text("MICRO", 46, 30, 0xFF2A9A, 5)
    s.text("PYTHON", 30, 82, 0x05D9E8, 5)
    return s


def _gate_sprite():
    s = fbdev.FB(None, 600, 260)
    s.rect(0, 30, 26, 230, 0x2A2440)
    s.rect(574, 30, 26, 230, 0x2A2440)
    s.rect(0, 0, 600, 62, 0x0C0820)
    s.frame(0, 0, 600, 62, 0xFFD23F, 5)
    s.text("CHECKPOINT", 60, 15, 0xFFD23F, 4)
    s.rect(4, 30, 18, 230, 0x5A4A80)
    s.rect(578, 30, 18, 230, 0x5A4A80)
    return s


def ease_in(a, b, p):
    return a + (b - a) * p * p


def ease_io(a, b, p):
    return a + (b - a) * (-math.cos(p * math.pi) / 2 + 0.5)


class Game:
    def __init__(self, fb, kit):
        self.fb = fb
        self.kit = kit
        self.art = art()
        self.build_track()
        self.reset()

    # ---------------------------------------------------------------- track
    def build_track(self):
        segs = []          # [curve, y1, y2, sprites]

        def last_y():
            return segs[-1][2] if segs else 0.0

        def add(enter, hold, leave, curve, hill):
            y0 = last_y()
            y1 = y0 + hill * SEG
            total = enter + hold + leave
            n = 0
            for i in range(enter):
                segs.append([ease_in(0, curve, i / enter), 0, 0, []])
            for i in range(hold):
                segs.append([curve, 0, 0, []])
            for i in range(leave):
                segs.append([ease_io(curve, 0, i / leave), 0, 0, []])
            start = len(segs) - total
            for k in range(total):
                s = segs[start + k]
                s[1] = ease_io(y0, y1, k / total)
                s[2] = ease_io(y0, y1, (k + 1) / total)

        add(30, 40, 30, 0, 0)
        add(25, 60, 25, 2.2, 10)
        add(25, 40, 25, 0, -10)
        add(30, 50, 30, -3.4, 0)
        add(20, 20, 20, 0, 16)
        add(20, 20, 20, 0, -16)
        add(20, 30, 20, 3.0, 6)
        add(20, 30, 20, -3.0, -6)
        add(30, 70, 30, 1.6, 22)
        add(40, 40, 40, 0, -22)
        add(25, 45, 25, -4.0, 8)
        add(25, 45, 25, 4.0, -8)
        add(30, 80, 30, 0, 12)
        add(30, 50, 30, -2.0, -12)
        add(30, 40, 60, 0, 0)
        self.segs = segs
        self.N = len(segs)
        self.track_len = self.N * SEG
        # roadside: palms and lamps in rhythm, billboards now and then
        for i in range(10, self.N, 6):
            if i % GATE < 8:
                continue
            side = 1 if (i // 6) % 2 else -1
            kind = "lamp" if (i // 6) % 4 == 0 else "palm"
            segs[i][3].append([kind, side * uniform(1.35, 1.6)])
            if rnd() < 0.5:
                segs[i][3].append(["palm", -side * uniform(1.5, 2.3)])
            if i % 120 == 64:
                segs[i][3].append(["board", side * -2.2])
        self.gates = list(range(GATE, self.N - 20, GATE))
        for i in self.gates:
            segs[i][3].append(["gate", 0.0])

    # ---------------------------------------------------------------- state
    def reset(self):
        self.pos = 0.0
        self.x = 0.0
        self.speed = 0.0
        self.t = 0.0
        self.time_left = 45.0
        self.count = 3.2           # countdown before the start
        self.score = 0
        self.dist = 0.0
        self.passed = 0
        self.gate_i = 0
        self.over = False
        self.ending = 0.0
        self.sky_x = 0.0
        self.lean = 0.0
        self.vx = 0.0
        self.target = 0.0
        self.slide = 0.0
        self.bump = 0.0
        self.gate_flash = 0.0
        self.parts = Particles(260)
        self.parts.drag = 2.5
        self.text = Floaters()
        self.cars = []
        for i in range(22):
            z = (i + 1) * self.track_len / 23
            lane = (-0.66, 0.0, 0.66)[int(rnd() * 3)]
            v = MAXV * uniform(0.25, 0.55)
            self.cars.append([z, lane, v, int(rnd() * 4), 0])

    def seg_at(self, z):
        return int(z // SEG) % self.N

    # ---------------------------------------------------------------- update
    def step(self, dt, touch):
        self.t += dt
        self.parts.tick(dt)
        self.text.tick(dt)
        self.gate_flash = max(0.0, self.gate_flash - dt)
        self.bump = max(0.0, self.bump - dt)
        tl = self.track_len
        if self.count > 0:
            prev = int(self.count)
            self.count -= dt
            if int(self.count) != prev and self.count > 0:
                self.kit.buzz.pulse(20, 0.4)
            if self.count > 0.2:
                return

        if self.ending > 0:
            self.ending -= dt
            self.speed = max(0.0, self.speed - MAXV * dt * 0.8)
            self.pos = (self.pos + self.speed * dt) % tl
            if self.ending <= 0:
                self.over = True
            return

        sp = self.speed / MAXV
        seg = self.segs[self.seg_at(self.pos + PLAYER_Z)]
        if touch.down:
            # absolute: the finger's place across the screen is the place
            # across the road the car heads for
            self.target = clamp((touch.x - W / 2) / (W / 2) * 1.15, -1.35, 1.35)
            self.speed += MAXV / 4.2 * dt
            want = clamp((self.target - self.x) * 5.0, -2.4, 2.4) * (0.35 + 0.65 * sp)
        else:
            self.speed -= MAXV / 3.0 * dt
            want = 0.0
        # lateral motion with grip: less grip the faster you go, and the
        # curve pushes the car outward with the square of the speed
        grip = 9.0 - 5.0 * sp * sp
        self.vx += (want - self.vx) * min(1.0, dt * grip)
        cf = sp * sp * seg[0] * 0.42
        self.x += (self.vx - cf) * dt
        # the car points into the turn and its tail slides out
        yaw = clamp(self.vx * 0.32 + seg[0] * sp * 0.11, -1.0, 1.0)
        self.lean += (yaw - self.lean) * min(1.0, dt * 7)
        self.slide = abs(cf) * 1.2 + abs(want - self.vx) * 0.5
        if self.slide > 1.25 and sp > 0.45:
            self.smoke(min(1.0, (self.slide - 1.25) * 1.5))

        off = abs(self.x) > 1.0
        if off and self.speed > MAXV / 4:
            self.speed -= MAXV * 0.9 * dt
            if rnd() < 0.8:
                self.parts.add(W / 2 + uniform(-110, 110), H - 120, uniform(-150, 150), uniform(-260, -80),
                               0.5, 0x6A3A8A, 6, 1)
            self.kit.shake.kick(3)
        self.x = clamp(self.x, -2.6, 2.6)
        self.speed = clamp(self.speed, 0.0, MAXV)

        # roadside collisions when off the road
        if off:
            ps = self.seg_at(self.pos + PLAYER_Z)
            for kind, ox in self.segs[ps][3]:
                if kind in ("palm", "lamp") and abs(self.x - ox) < 0.32:
                    self.crash(0.15)
                    self.pos = (self.pos - SEG * 2) % tl
                    break

        pz_old = (self.pos + PLAYER_Z) % tl
        self.pos = (self.pos + self.speed * dt) % tl
        pz = (self.pos + PLAYER_Z) % tl
        # traffic: a car whose gap ahead wraps to "far behind" was just passed
        for c in self.cars:
            before = (c[0] - pz_old) % tl
            c[0] = (c[0] + c[2] * dt) % tl
            gap = (c[0] - pz) % tl
            if before < tl / 4 and gap > tl * 3 / 4:
                self.passed += 1
                self.score += 100
                self.text.add(W / 2, H - 420, "OVERTAKE", 0x05D9E8, 3, 0.7)
            elif gap < SEG * 1.2 and abs(self.x - c[1]) < 0.55 and self.speed > c[2]:
                self.crash(c[2] / MAXV * 0.85)
                self.pos = (c[0] - PLAYER_Z - SEG * 1.3) % tl
                break
        self.dist += self.speed * dt
        self.score += int(self.speed * dt / 40)
        self.sky_x += seg[0] * sp * dt * 60
        self.time_left -= dt

        # checkpoints
        cur = self.seg_at(self.pos + PLAYER_Z)
        gate = self.gates[self.gate_i]
        if gate <= cur < gate + 40:
            self.gate_i = (self.gate_i + 1) % len(self.gates)
            bonus = max(9.0, 22.0 - self.dist / (tl * 1.5))
            self.time_left += bonus
            self.gate_flash = 1.2
            self.score += 1000
            self.text.add(W / 2, 660, "+%ds" % int(bonus), 0xFFD23F, 6, 1.4)
            self.kit.buzz.pulse(40, 0.7)
        if self.time_left <= 0:
            self.time_left = 0
            self.ending = 2.2
            self.kit.buzz.pulse(150, 1.0)

    def smoke(self, k):
        """Tyre smoke from both rear wheels while the car slides."""
        if rnd() > 0.35 + 0.6 * k:
            return
        drift = -1 if self.lean > 0 else 1
        for side in (-1, 1):
            self.parts.add(W / 2 + side * 146 + uniform(-14, 14), H - 116, drift * uniform(60, 220) + side * 40,
                           uniform(-150, -40), uniform(0.5, 0.9), 0x5A5068, uniform(30, 50) * (0.6 + k), 3)
        if rnd() < 0.08:
            self.kit.buzz.pulse(15, 0.35)

    def crash(self, keep):
        self.speed = MAXV * keep
        self.bump = 0.4
        self.kit.shake.kick(20)
        self.kit.buzz.pulse(90, 1.0)
        self.parts.burst(W / 2, H - 200, 0xFFD23F, 26, 700, 0.6, 4, 0, 2.2, -1.5708)
        self.parts.burst(W / 2, H - 200, 0xFF2A6D, 10, 500, 0.8, 8, 2, 2.2, -1.5708)

    # ---------------------------------------------------------------- draw
    def draw(self):
        fb = self.fb
        a = self.art
        fb.blit(a["sky"], 0, 0)
        mx = -int(self.sky_x) % (W * 2)
        fb.blit(a["mount"], mx - W * 2, HY - 228, 1)
        fb.blit(a["mount"], mx, HY - 228, 1)
        fb.rect(0, HY, W, H - HY, HAZE)
        fb.blend(0, HY - 6, W, 6, 0xFF4D8D, 120)

        segs = self.segs
        N = self.N
        base = int(self.pos // SEG)
        pct = (self.pos % SEG) / SEG
        bseg = segs[base % N]
        cam_y = CAM_H + bseg[1] + (bseg[2] - bseg[1]) * pct
        cam_x = self.x * RW
        x = 0.0
        dx = -(bseg[0] * pct)
        maxy = H
        proj = []
        prev_grid = None
        lane_w = 0.028
        for n in range(DRAW):
            i = base + n
            s = segs[i % N]
            # i runs past the end of the lap: world z continues, so the
            # distance from the camera is simply i * SEG - pos
            z1 = i * SEG - self.pos
            z2 = z1 + SEG
            if z1 <= 1:
                z1 = 1
            s1 = DEPTH / z1
            s2 = DEPTH / z2
            x1 = W / 2 + s1 * (-cam_x - x) * PS
            y1 = HY - s1 * (s[1] - cam_y) * PS
            w1 = s1 * RW * PS
            x2 = W / 2 + s2 * (-cam_x - x - dx) * PS
            y2 = HY - s2 * (s[2] - cam_y) * PS
            w2 = s2 * RW * PS
            x += dx
            dx += s[0]
            proj.append((s1, x1, y1, maxy))
            if y2 >= maxy or y1 <= y2:
                prev_grid = None    # hidden: grid lines must not bridge it
                continue
            # The part of this segment nearer than the hill in front (below
            # maxy) is hidden: cut its near edge back to maxy, so nothing is
            # drawn over the crest.
            if y1 > maxy:
                k = (maxy - y2) / (y1 - y2)
                x1 = x2 + (x1 - x2) * k
                w1 = w2 + (w1 - w2) * k
                y1 = maxy
            f = n * FOG // DRAW
            alt = (i // RUMBLE) % 2
            # rows whose pixel centres lie in [y2, y1): the same rule the
            # quads use, so bands and road meet without overdrawing
            yt = int(math.ceil(y2 - 0.5))
            yb = int(math.ceil(y1 - 0.5))
            if yb > yt:
                fb.rect(0, yt, W, yb - yt, T_GRASS[alt][f])
                if alt and (i // RUMBLE) % 4 == 1:
                    fb.rect(0, yt, W, min(2, yb - yt), T_GRID[f])
            r1, r2 = w1 * 0.14, w2 * 0.14
            rc = T_RUMB[alt][f]
            fb.quad(x1 - w1 - r1, y1, x1 - w1, y1, x2 - w2, y2, x2 - w2 - r2, y2, rc)
            fb.quad(x1 + w1, y1, x1 + w1 + r1, y1, x2 + w2 + r2, y2, x2 + w2, y2, rc)
            fb.quad(x1 - w1, y1, x1 + w1, y1, x2 + w2, y2, x2 - w2, y2, T_ROAD[alt][f])
            if alt:
                l1, l2 = w1 * lane_w, w2 * lane_w
                lc = T_LANE[f]
                for k in (-0.333, 0.333):
                    c1, c2 = x1 + w1 * 2 * k, x2 + w2 * 2 * k
                    fb.quad(c1 - l1, y1, c1 + l1, y1, c2 + l2, y2, c2 - l2, y2, lc)
            # neon grid lines beside the road, every few segments
            if i % 3 == 0:
                gx = [x1 + w1 * k for k in (-6.5, -4.5, -2.8, 2.8, 4.5, 6.5)]
                if prev_grid is not None:
                    pgx, py = prev_grid
                    gc = T_GRID[f]
                    for k in range(6):
                        fb.line(pgx[k], py, gx[k], y1, gc, max(1.0, 3.5 * s1 * 900))
                prev_grid = (gx, y1)
            maxy = y2

        # sprites and traffic, far to near
        by_seg = {}
        tl = self.track_len
        for c in self.cars:
            d = (c[0] - self.pos) % tl
            n = int(d // SEG)
            if n < DRAW:
                by_seg.setdefault(n, []).append(c)
        cars = a["cars"]
        for n in range(len(proj) - 1, 0, -1):
            s1, sx, sy, clip = proj[n]
            s = segs[(base + n) % N]
            for kind, ox in s[3]:
                self.draw_sprite(fb, kind, s1, sx + s1 * ox * RW * PS, sy, clip)
            for c in by_seg.get(n, ()):
                cw = s1 * 380 * PS
                ch = cw * 150 / 240
                cx = sx + s1 * c[1] * RW * PS
                if cw > 4:
                    fb.sblit(cars[c[3]], int(cx - cw / 2), int(sy - ch), int(cw), int(ch), 1, int(clip))
                    if cw > 40 and sy - ch * 0.4 < clip:
                        fb.glow(cx - cw * 0.3, sy - ch * 0.4, int(cw * 0.18), 0xFF2040, 160)
                        fb.glow(cx + cw * 0.3, sy - ch * 0.4, int(cw * 0.18), 0xFF2040, 160)

        self.draw_speedlines(fb)
        self.draw_player(fb)
        self.parts.draw(fb)
        self.text.draw(fb)
        if self.gate_flash > 0:
            fb.blend(0, 0, W, H, 0xFFD23F, int(70 * min(1.0, self.gate_flash)))
        self.draw_hud(fb)

    def draw_sprite(self, fb, kind, s1, x, y, clip):
        a = self.art
        if kind == "palm":
            w = s1 * 640 * PS
            h = w * 440 / 260
            if w > 3:
                fb.sblit(a["palm"], int(x - w * 0.55), int(y - h), int(w), int(h), 1, int(clip))
        elif kind == "lamp":
            w = s1 * 150 * PS
            h = w * 480 / 90
            if w > 2:
                fb.sblit(a["lamp"], int(x - w / 2), int(y - h), int(w), int(h), 1, int(clip))
                gy = y - h * 0.92
                if gy < clip:
                    fb.glow(x + w * 0.35, gy, int(max(6, w * 1.4)), 0xFFB060, 170)
        elif kind == "board":
            w = s1 * 1500 * PS
            h = w * 240 / 380
            if w > 6:
                fb.sblit(a["board"], int(x - w / 2), int(y - h), int(w), int(h), 1, int(clip))
                if w > 60 and y - h * 0.6 < clip:
                    fb.glow(x, y - h * 0.65, int(w * 0.5), 0x400A50, 140)
        elif kind == "gate":
            w = s1 * RW * 2.6 * PS
            h = w * 260 / 600
            if w > 8:
                fb.sblit(a["gate"], int(x - w / 2), int(y - h), int(w), int(h), 1, int(clip))
                if w > 40 and y - h < clip:
                    fb.glow(x, y - h * 0.9, int(w * 0.35), 0x806010, 160)

    def draw_speedlines(self, fb):
        sp = self.speed / MAXV
        if sp < 0.6:
            return
        k = (sp - 0.6) / 0.4
        cx, cy = W / 2, HY
        t = self.t
        for i in range(10):
            a = (i * 2.399 + int(t * 20) * 0.37) % 6.2832
            if -0.4 < math.sin(a) < 0.15:
                continue
            r0 = 520 + ((t * 2600 + i * 173) % 700)
            r1 = r0 + 140 * k
            fb.line(cx + math.cos(a) * r0, cy + math.sin(a) * r0,
                    cx + math.cos(a) * r1, cy + math.sin(a) * r1, 0xE0D0FF, 2, int(120 * k))

    def draw_player(self, fb):
        """An open-top sports car from behind, driver and passenger aboard."""
        t = self.t
        sp = self.speed / MAXV
        yaw = self.lean
        bounce = math.sin(t * 31) * 2.5 * sp
        if self.bump > 0:
            bounce += math.sin(t * 70) * 8
        if abs(self.x) > 1.0 and sp > 0.1:
            bounce += math.sin(t * 47) * 5
        x = W / 2 - clamp(self.slide * (1 if yaw < 0 else -1) * 10, -26, 26)
        y = H - 112 + bounce
        sk = yaw * 34          # upper parts shift into the turn
        roll = yaw * 7         # the body leans out of it

        # shadow and neon underglow
        fb.glow(x, y + 10, 220, 0x6010A0, 200)
        fb.blend(int(x - 190), int(y - 4), 380, 26, 0x000000, 150)

        # windshield frame and glass, the farthest part
        wy = y - 210
        fb.quad(x - 132 + sk, wy, x + 132 + sk, wy, x + 150 + sk * 0.8, y - 150, x - 150 + sk * 0.8, y - 150,
                0x5A80C0, 45)
        fb.line(x - 132 + sk, wy, x + 132 + sk, wy, 0xC8D0E8, 5)
        fb.line(x - 132 + sk, wy, x - 150 + sk * 0.8, y - 150, 0xC8D0E8, 5)
        fb.line(x + 132 + sk, wy, x + 150 + sk * 0.8, y - 150, 0xC8D0E8, 5)

        # passenger (right): long blond hair streaming in the wind
        hx, hy = x + 60 + sk * 0.9, y - 172
        fb.rrect(int(hx - 34), int(hy + 14), 68, 30, 12, 0xFF4F9A)
        flow = -1 if yaw > 0.15 else 1
        for i in range(5):
            wave = math.sin(t * 18 + i * 1.3) * (6 + 10 * sp)
            ln = 30 + 40 * sp + i * 6
            fb.tri(hx - 6, hy - 14 + i * 6, hx + 6, hy - 6 + i * 6,
                   hx + flow * ln, hy + 6 + i * 9 + wave, 0xF2C84A if i % 2 else 0xE0A830)
        fb.disc(hx, hy, 22, 0xF2C84A)
        fb.disc(hx - 6, hy - 6, 10, 0xFFE08A)

        # driver (left): dark hair, arms up on the wheel
        dx_, dy_ = x - 60 + sk * 0.9, y - 172
        fb.rrect(int(dx_ - 36), int(dy_ + 14), 72, 30, 12, 0x2A4AA8)
        wheel_x = dx_ + 2 + yaw * 6
        fb.ring(wheel_x, dy_ - 10, 26, 6, 0x1A1A22)
        for side in (-1, 1):
            ax = dx_ + side * 30
            hx2 = wheel_x + side * 22 + yaw * 8 * side
            fb.line(ax, dy_ + 22, hx2, dy_ - 14, 0x2A4AA8, 10)
            fb.disc(hx2, dy_ - 14, 7, 0xE8B090)
        fb.disc(dx_, dy_, 21, 0x3A2418)
        fb.disc(dx_ + 5, dy_ - 7, 8, 0x5A3A24)

        # seats behind the occupants' shoulders
        for side in (-1, 1):
            sx = x + side * 60 + sk * 0.75
            fb.rrect(int(sx - 40), int(y - 148), 80, 44, 14, 0x3A1018)

        # rear deck (red), with a side panel showing as the car turns
        side_w = abs(yaw) * 34
        if yaw > 0.05:
            fb.quad(x - 168 + sk * 0.3, y - 118 - roll, x - 176, y - 64, x - 176 - side_w, y - 60, x - 168 - side_w,
                    y - 112 - roll, 0x8A0E22)
        elif yaw < -0.05:
            fb.quad(x + 168 + sk * 0.3, y - 118 + roll, x + 176, y - 64, x + 176 + side_w, y - 60, x + 168 + side_w,
                    y - 112 + roll, 0x8A0E22)
        fb.quad(x - 168 + sk * 0.3, y - 118 - roll, x + 168 + sk * 0.3, y - 118 + roll, x + 178, y - 64, x - 178, y - 64,
                0xE0203C)
        fb.line(x - 166 + sk * 0.3, y - 116 - roll, x + 166 + sk * 0.3, y - 116 + roll, 0xFF8094, 3)
        fb.quad(x - 120 + sk * 0.35, y - 112, x + 120 + sk * 0.35, y - 112, x + 110 + sk * 0.3, y - 98,
                x - 110 + sk * 0.3, y - 98, 0x2A0810)

        # tail with lights and plate
        fb.quad(x - 178, y - 64, x + 178, y - 64, x + 170, y - 12, x - 170, y - 12, 0xA8122A)
        brake = 1.0 if self.speed < MAXV * 0.3 or self.slide > 1.25 else 0.55
        for side in (-1, 1):
            lx = x + side * 116
            fb.rect(int(lx - 46), int(y - 54), 92, 18, 0xFF2040)
            fb.rect(int(lx - 46), int(y - 54), 92, 4, 0xFFA0A8)
            fb.glow(lx, y - 45, int(60 + 34 * brake), 0xFF1030, int(200 * brake))
        fb.rect(int(x - 44), int(y - 50), 88, 22, 0x14080C)
        fb.rect(int(x - 34), int(y - 46), 68, 14, 0xE8E8F0)
        fb.text("MPY", int(x - 23), int(y - 45), 0x101030, 2)
        fb.rect(int(x - 174), int(y - 14), 348, 10, 0xC8D0E0)

        # tyres, tread rolling with the speed
        roll_off = int(self.pos * 0.08) % 10
        for side in (-1, 1):
            tx = int(x + side * 147) - 30
            fb.rect(tx, int(y - 30), 60, 44, 0x0A0A10)
            for k in range(5):
                ty = int(y - 30) + (k * 10 + roll_off) % 44
                fb.rect(tx + 4, ty, 52, 2, 0x24242E)
        # exhausts, with blue flames at top speed
        for side in (-1, 1):
            ex = x + side * 46
            fb.disc(ex, y - 6, 8, 0x303038)
            if sp > 0.85 and int(t * 30) % 3:
                fb.glow(ex, y - 2, 24, 0x3080FF, 220)

    def draw_hud(self, fb):
        fb.blend(0, 0, W, 112, 0x000000, 120)
        tl = int(math.ceil(self.time_left))
        col = 0xFF3050 if self.time_left < 10 and int(self.t * 4) % 2 else 0xFFD23F
        fb.text("TIME", 28, 22, scale(col, 0.7), 2)
        fb.text("%2d" % min(tl, 99), 28, 44, col, 6)
        fb.text("SCORE", 190, 22, 0xFF8AC0, 2)
        fb.text("%07d" % self.score, 190, 50, 0xFFFFFF, 4)
        # speedometer right of the car
        kmh = int(self.speed / MAXV * 296)
        fb.text("%3d" % kmh, W - 176, H - 150, 0xFFFFFF, 5)
        fb.text("KM/H", W - 120, H - 106, 0x05D9E8, 2)
        bw = int(150 * self.speed / MAXV)
        fb.rect(W - 176, H - 78, 150, 8, 0x2A0E3A)
        fb.gradient(W - 176, H - 78, max(1, bw), 8, 0x05D9E8, 0xFF2A6D)
        fb.text("%.1f KM" % (self.dist / 100000.0), 28, H - 96, 0x9A8AC0, 2)
        if self.count > 0:
            c = int(math.ceil(self.count - 0.2))
            label = str(c) if c > 0 else "GO!"
            k = self.count % 1.0
            neon_text(fb, label, 640, scale(0xFF2A9A if c > 0 else 0x2BFF88, 0.4 + 0.6 * k), 16)
            text_center(fb, "HOLD TO DRIVE, STEER WITH YOUR FINGER", 820, 0xE0D0FF, 2)
        if self.ending > 0:
            neon_text(fb, "TIME UP", 640, 0xFF3050, 10)


def preview(fb, x, y, w, h, t):
    hy = y + int(h * 0.45)
    fb.gradient(x, y, w, hy - y, 0x1A0640, 0xFF4D8D)
    cx, r = x + w // 2, int(h * 0.26)
    for yy in range(hy - r, hy):
        dy = yy + 0.5 - hy
        hw = math.sqrt(max(0.0, r * r - dy * dy))
        if (yy - hy) % 9 < 2 and yy > hy - r * 0.6:
            continue
        fb.rect(int(cx - hw), yy, int(2 * hw), 1, mix(0xFFF07A, 0xFF2E88, (yy - hy + r) / r))
    fb.rect(x, hy, w, y + h - hy, 0x14062C)
    for i in range(9):
        gy = hy + int(((i + (t * 2) % 1.0) / 9.0) ** 2 * (y + h - hy))
        fb.rect(x, gy, w, 1, 0x80207A)
    fb.quad(cx - 4, hy, cx + 4, hy, x + w * 0.82, y + h, x + w * 0.18, y + h, 0x231842)
    fb.line(cx - 3, hy, x + w * 0.14, y + h, 0xFF2A6D, 3)
    fb.line(cx + 3, hy, x + w * 0.86, y + h, 0xFF2A6D, 3)
    for i in range(6):
        k = ((i + t * 3) % 6) / 6.0
        yy = hy + (k ** 2) * (y + h - hy)
        fb.rect(cx - 1 - int(k * 4), int(yy), 2 + int(k * 8), 2 + int(k * 14), 0x05D9E8)
    px = cx + int(math.sin(t * 1.5) * 30)
    py = y + h - 30
    fb.glow(px, py, 60, 0x6010A0, 200)
    fb.quad(px - 46, py - 22, px + 46, py - 22, px + 50, py, px - 50, py, 0xC0185A)
    fb.quad(px - 30, py - 44, px + 30, py - 44, px + 40, py - 22, px - 40, py - 22, 0x12081E)
    fb.glow(px - 32, py - 14, 18, 0xFF1030, 220)
    fb.glow(px + 32, py - 14, 18, 0xFF1030, 220)
