# NEON DRIVE: a pseudo-3D racer for the arcade page (games.py).
#
# Hold a finger on the screen to drive: where your finger is across the
# screen is where the car heads for across the road (middle = middle of the
# road, edges = road edges). It accelerates while you touch and coasts when
# you let go. Fast through a curve the tyres lose grip: the car slides wide,
# out of the bend, and smokes, so ease off. Toward the screen edges the
# target runs off the road: the verge slows you down, and hitting a palm, a
# tree or a building wrecks the car (it spins out and is put back on the
# road). Bumping into traffic slows you down and knocks you sideways.
#
# A lap runs through four zones, each with its own sky, horizon, ground and
# roadside: Sunset Beach, Neon City, Crystal Desert and Emerald Hills. The
# arch at each zone and a checkpoint halfway through it add time.
#
# The road is the classic segment projection: the track is a list of short
# segments with a curve and a height, projected front to back each frame
# with hidden-surface clipping by hills, then roadside sprites and traffic
# drawn back to front, clipped to the hill in front of them. The artwork is
# in neon_art.py.
import math

from gamekit import (W, H, Particles, Floaters, clamp, mix, rnd, scale,
                     text_center, uniform, neon_text)
import neon_art
from neon_art import ZONES, TRAFFIC, LIGHTS, PROP_SIZE, PROP_OFFSET, HY, PLAYER_SC, PLAYER_YAWS

NAME = "NEON DRIVE"
TAG = "Synthwave racer"
ACCENT = 0xFF8A3D

SEG = 200            # segment length (world units)
RW = 1100            # road half width
CAM_H = 1000         # camera height
DEPTH = 0.84         # camera depth (field of view ~100 degrees)
DRAW = 130           # segments drawn
RUMBLE = 3           # segments per rumble strip
PS = 620             # projection scale (pixels per unit at depth 1)
MAXV = SEG * 60      # top speed: 60 segments a second
PLAYER_Z = CAM_H * DEPTH
CAR_WORLD = 451      # traffic sprite width in world units

FOG = 16

# How far each roadside thing reaches across, in road half widths (trunks
# and posts, not canopies); flowers and umbrellas you can drive through
HIT_W = {"palm": 0.12, "tree": 0.16, "tower": 0.55, "hut": 0.45, "mill": 0.12, "lamp": 0.06,
         "cactus": 0.14, "crystal": 0.2, "board": 0.12, "pyramid": 1.4}


def _fog(c, haze):
    return [mix(c, haze, (i / (FOG - 1)) ** 1.5) for i in range(FOG)]


# FOGT[zone of the segment][zone whose haze we see] = colour tables
FOGT = []
for _z in ZONES:
    row = []
    for _h in ZONES:
        hz = _h["haze"]
        # (ground, road, rumble) by stripe, then lane and grid colours
        row.append(([_fog(c, hz) for c in _z["ground"]], [_fog(c, hz) for c in _z["road"]],
                    [_fog(c, hz) for c in _z["rumble"]], _fog(_z["lane"], hz),
                    _fog(_z["grid"], hz) if _z["grid"] else None))
    FOGT.append(row)


def ease_in(a, b, p):
    return a + (b - a) * p * p


def ease_io(a, b, p):
    return a + (b - a) * (-math.cos(p * math.pi) / 2 + 0.5)


class Game:
    def __init__(self, fb, kit):
        self.fb = fb
        self.kit = kit
        self.art = neon_art.art()
        self.build_track()
        self.reset()

    # ---------------------------------------------------------------- track
    def build_track(self):
        segs = []          # [curve, y1, y2, sprites, zone]

        def last_y():
            return segs[-1][2] if segs else 0.0

        def add(enter, hold, leave, curve, hill):
            y0 = last_y()
            y1 = y0 + hill * SEG
            total = enter + hold + leave
            for i in range(enter):
                segs.append([ease_in(0, curve, i / enter), 0, 0, [], 0])
            for i in range(hold):
                segs.append([curve, 0, 0, [], 0])
            for i in range(leave):
                segs.append([ease_io(curve, 0, i / leave), 0, 0, [], 0])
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
        N = self.N = len(segs)
        self.track_len = N * SEG
        nz = len(ZONES)
        self.zone_start = [z * N // nz for z in range(nz)]
        for i, s in enumerate(segs):
            s[4] = min(nz - 1, i * nz // N)
        # gates: a welcome arch at each zone, a checkpoint half way through
        self.gates = []
        for z in range(nz):
            a = self.zone_start[z] + (6 if z == 0 else 0)
            b = self.zone_start[z] + N // (2 * nz)
            segs[a][3].append(["gate", 0.0, z])
            segs[b][3].append(["check", 0.0, z])
            self.gates += [a, b]
        # roadside props, in each zone's style
        for z in range(nz):
            props = ZONES[z]["props"]
            lo = self.zone_start[z] + 10
            hi = (self.zone_start[z + 1] if z + 1 < nz else N) - 4
            k = 0
            for i in range(lo, hi, 5):
                if any(g - 2 <= i <= g + 3 for g in self.gates):
                    continue
                kind = props[k % len(props)]
                k += 1
                side = 1 if k % 2 else -1
                if kind == "pyramid" and k % 3:
                    kind = "cactus"
                a, b = PROP_OFFSET[kind]
                segs[i][3].append([kind, side * uniform(a, b), z])
                if rnd() < 0.5:
                    other = props[(k + 1) % len(props)]
                    a, b = PROP_OFFSET[other]
                    segs[i][3].append([other, -side * uniform(a, b), z])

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
        self.cf = 0.0
        self.target = 0.0
        self.slide = 0.0
        self.bump = 0.0
        self.hit_cd = 0.0
        self.wreck = 0.0
        self.wreck_from = 0.0
        self.spin_dir = 1
        self.gate_flash = 0.0
        self.zone = 0
        self.zone_banner = 2.5
        self.parts = Particles(300)
        self.parts.drag = 2.5
        self.text = Floaters()
        self.cars = []
        for i in range(22):
            z = (i + 1) * self.track_len / 23
            lane = (-0.66, 0.0, 0.66)[int(rnd() * 3)]
            v = MAXV * uniform(0.25, 0.55)
            self.cars.append([z, lane, v, int(rnd() * len(TRAFFIC)), rnd()])

    def seg_at(self, z):
        return int(z // SEG) % self.N

    # ---------------------------------------------------------------- update
    def step(self, dt, touch):
        self.t += dt
        self.parts.tick(dt)
        self.text.tick(dt)
        self.gate_flash = max(0.0, self.gate_flash - dt)
        self.zone_banner = max(0.0, self.zone_banner - dt)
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
        self.hit_cd = max(0.0, self.hit_cd - dt)
        if self.wreck > 0:
            self.step_wreck(dt, tl)
            return
        if touch.down:
            # absolute: the finger's place across the screen is the place
            # across the road the car heads for; the outer fifth of the
            # screen on either side reaches out over the verge
            u = clamp((touch.x - W / 2) / (W / 2), -1.0, 1.0)
            au = abs(u)
            tgt = au * 1.15 if au < 0.8 else 0.92 + (au - 0.8) * 6.5
            self.target = tgt if u >= 0 else -tgt
            # strong pull from a standstill, tapering toward top speed
            self.speed += MAXV * (0.26 - 0.19 * sp) * dt
            want = clamp((self.target - self.x) * 5.0, -2.4, 2.4) * (0.35 + 0.65 * sp)
        else:
            self.speed -= MAXV / 4.5 * dt
            want = 0.0
        # lateral motion with grip: less grip the faster you go. A curve
        # (positive = to the right) pushes the car outward, to its left,
        # with the square of the speed.
        grip = 9.0 - 5.0 * sp * sp
        self.vx += (want - self.vx) * min(1.0, dt * grip)
        cf = sp * sp * seg[0] * 0.42
        self.cf = cf
        self.x += (self.vx - cf) * dt
        # the nose points into the bend, the tail slides out of it
        yaw = clamp(self.vx * 0.3 + seg[0] * sp * 0.13, -1.0, 1.0)
        self.lean += (yaw - self.lean) * min(1.0, dt * 7)
        self.slide = abs(cf) * 1.2 + abs(want - self.vx) * 0.5
        if self.slide > 1.25 and sp > 0.45:
            self.smoke(min(1.0, (self.slide - 1.25) * 1.5))

        off = abs(self.x) > 1.0
        if off and self.speed > MAXV * 0.35:
            self.speed -= MAXV * 0.6 * dt
            if rnd() < 0.8:
                g = ZONES[seg[4]]["ground"][0]
                self.parts.add(W / 2 + uniform(-150, 150), H - 110, uniform(-150, 150), uniform(-260, -80),
                               0.5, scale(g, 0.8), 6, 1)
            self.kit.shake.kick(3)
        self.x = clamp(self.x, -2.6, 2.6)
        self.speed = clamp(self.speed, 0.0, MAXV)

        pz_old = (self.pos + PLAYER_Z) % tl
        self.pos = (self.pos + self.speed * dt) % tl
        pz = (self.pos + PLAYER_Z) % tl

        # roadside objects: check every segment passed this frame, so
        # nothing is skipped at speed
        if off:
            a = int(pz_old // SEG)
            b = int(pz // SEG)
            if b < a:
                b += self.N
            for i in range(a, b + 1):
                for spr in self.segs[i % self.N][3]:
                    hw = HIT_W.get(spr[0])
                    if hw and abs(self.x - spr[1]) < hw + 0.18:
                        self.start_wreck(spr[1])
                        return
        # traffic: a car whose gap ahead wraps to "far behind" was just passed
        for c in self.cars:
            before = (c[0] - pz_old) % tl
            c[0] = (c[0] + c[2] * dt) % tl
            gap = (c[0] - pz) % tl
            if before < tl / 4 and gap > tl * 3 / 4:
                self.passed += 1
                self.score += 100
                self.text.add(W / 2, H - 440, "OVERTAKE", 0x05D9E8, 3, 0.7)
            elif gap < SEG * 1.2 and abs(self.x - c[1]) < 0.5 and self.speed > c[2] and self.hit_cd <= 0:
                self.bump_car(c)
        self.dist += self.speed * dt
        self.score += int(self.speed * dt / 40)
        self.sky_x += seg[0] * sp * dt * 60
        self.time_left -= dt

        # zones and gates
        cur = self.seg_at(self.pos + PLAYER_Z)
        z = self.segs[cur][4]
        if z != self.zone:
            self.zone = z
            self.zone_banner = 2.5
        gate = self.gates[self.gate_i]
        if gate <= cur < gate + 40:
            self.gate_i = (self.gate_i + 1) % len(self.gates)
            bonus = max(8.0, 18.0 - self.dist / (tl * 1.5))
            self.time_left += bonus
            self.gate_flash = 1.2
            self.score += 1000
            self.text.add(W / 2, 700, "+%ds" % int(bonus), 0xFFD23F, 6, 1.4)
            self.kit.buzz.pulse(40, 0.7)
        if self.time_left <= 0:
            self.time_left = 0
            self.ending = 2.2
            self.kit.buzz.pulse(150, 1.0)

    def smoke(self, k):
        """Tyre smoke from both rear wheels while the car slides."""
        if rnd() > 0.35 + 0.6 * k:
            return
        out = -1 if self.cf > 0 else 1      # the tail swings out of the bend
        x = self.car_x()
        for side in (-1, 1):
            self.parts.add(x + side * 175 + uniform(-14, 14), H - 112, out * uniform(80, 260) + side * 30,
                           uniform(-150, -40), uniform(0.5, 0.9), 0x6A6070, uniform(32, 54) * (0.6 + k), 3)
        if rnd() < 0.08:
            self.kit.buzz.pulse(15, 0.35)

    def bump_car(self, c):
        """Contact with traffic: no teleport. A glancing touch knocks the car
        sideways and costs a little speed; running into the back of one
        drops you to its pace and gives it a shove."""
        side = 1 if self.x >= c[1] else -1
        glancing = abs(self.x - c[1]) > 0.28
        cx = self.car_x()
        if glancing:
            self.vx = side * 2.4
            self.speed *= 0.88
            self.kit.shake.kick(6)
            self.kit.buzz.pulse(30, 0.6)
            sx = cx - side * 170
            self.parts.burst(sx, H - 170, 0xFFD23F, 14, 520, 0.4, 3, 0, 1.4, 3.1416 if side > 0 else 0.0)
        else:
            self.speed = min(self.speed, c[2] * 0.9)
            c[2] = min(MAXV * 0.75, c[2] * 1.15)
            self.vx = side * 1.2
            self.bump = 0.25
            self.kit.shake.kick(11)
            self.kit.buzz.pulse(50, 0.8)
            self.parts.burst(cx, H - 250, 0xFFD23F, 18, 560, 0.45, 3, 0, 1.8, -1.5708)
        self.hit_cd = 0.6
        self.text.add(cx, H - 470, "BUMP!", 0xFFD23F, 3, 0.5)

    def start_wreck(self, ox):
        """Hit a roadside object: the car spins to a stop, then is put back
        on the road. It costs time, not the game."""
        self.wreck = 1.8
        self.wreck_from = self.x
        self.spin_dir = -1 if self.x < ox else 1
        self.speed = min(self.speed, MAXV * 0.45)
        self.vx = 0.0
        self.kit.shake.kick(26)
        self.kit.buzz.pulse(140, 1.0)
        cx = self.car_x()
        p = self.parts
        p.burst(cx, H - 200, 0xFFD23F, 30, 760, 0.7, 4, 0, 2.6, -1.5708)
        p.burst(cx, H - 200, 0xE0203C, 14, 560, 1.1, 10, 2, 2.6, -1.5708)
        p.add(cx, H - 180, 0, 0, 0.4, 0xFFF0C0, 160, 3)
        self.text.add(cx, H - 470, "CRASH!", 0xFF3050, 5, 1.0)

    def step_wreck(self, dt, tl):
        self.wreck -= dt
        self.speed *= math.exp(-dt * 3.0)
        self.pos = (self.pos + self.speed * dt) % tl
        self.dist += self.speed * dt
        self.time_left -= dt
        # spin (the car frames swing back and forth fast), then settle
        k = max(0.0, self.wreck - 0.6) / 1.2
        self.lean = math.sin(self.t * 22) * k * self.spin_dir
        if rnd() < 0.5 * k + 0.1:
            self.smoke(0.8)
        # in the last 0.6 s the car is lifted back onto the road
        if self.wreck < 0.6:
            dest = clamp(self.wreck_from, -0.6, 0.6)
            self.x += (dest - self.x) * min(1.0, dt * 6)
        if self.wreck <= 0:
            self.wreck = 0.0
            self.lean = 0.0
            self.vx = 0.0
            self.hit_cd = 1.0
        if self.time_left <= 0:
            self.time_left = 0
            self.wreck = 0.0
            self.ending = 2.2

    # ---------------------------------------------------------------- draw
    def draw(self):
        fb = self.fb
        a = self.art
        z = self.zone
        zd = ZONES[z]
        segs = self.segs
        N = self.N
        base = int(self.pos // SEG)
        pct = (self.pos % SEG) / SEG
        bseg = segs[base % N]

        # sky, the sun (it pans as you turn and dips over crests), horizon
        fb.blit(a.sky[z], 0, 0)
        sun_x = W / 2 - 250 * math.sin(self.sky_x / 900.0)
        slope = (bseg[2] - bseg[1]) / SEG
        sun_y = HY - 150 + clamp(slope * 90, -60, 60)
        fb.glow(sun_x, sun_y, 230, scale(zd["haze"], 0.5), 170)
        fb.blit(a.sun[z], int(sun_x) - 170, int(sun_y) - 170, 1)
        mx = -int(self.sky_x) % (W * 2)
        fb.blit(a.back[z], mx - W * 2, HY - 228, 1)
        fb.blit(a.back[z], mx, HY - 228, 1)
        if z == 0:
            # the sun's reflection glittering on the sea
            for i in range(9):
                gy = HY - 40 + i * 4
                gw = int((26 + 9 * i) * (0.6 + 0.4 * math.sin(self.t * 7 + i * 1.7)))
                fb.rect(int(sun_x) - gw // 2, gy, gw, 2, 0xFFE0B0)
        fb.rect(0, HY, W, H - HY, zd["haze"])
        fb.blend(0, HY - 4, W, 4, 0xFFFFFF, 60)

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
            # a positive curve bends the road to the right
            x1 = W / 2 + s1 * (x - cam_x) * PS
            y1 = HY - s1 * (s[1] - cam_y) * PS
            w1 = s1 * RW * PS
            x2 = W / 2 + s2 * (x + dx - cam_x) * PS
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
            g_pal, r_pal, rb_pal, l_pal, gr_pal = FOGT[s[4]][z]
            # rows whose pixel centres lie in [y2, y1): the same rule the
            # quads use, so bands and road meet without overdrawing
            yt = int(math.ceil(y2 - 0.5))
            yb = int(math.ceil(y1 - 0.5))
            if yb > yt:
                fb.rect(0, yt, W, yb - yt, g_pal[alt][f])
                if gr_pal and alt and (i // RUMBLE) % 4 == 1:
                    fb.rect(0, yt, W, min(2, yb - yt), gr_pal[f])
            r1, r2 = w1 * 0.14, w2 * 0.14
            rc = rb_pal[alt][f]
            fb.quad(x1 - w1 - r1, y1, x1 - w1, y1, x2 - w2, y2, x2 - w2 - r2, y2, rc)
            fb.quad(x1 + w1, y1, x1 + w1 + r1, y1, x2 + w2 + r2, y2, x2 + w2, y2, rc)
            fb.quad(x1 - w1, y1, x1 + w1, y1, x2 + w2, y2, x2 - w2, y2, r_pal[alt][f])
            if alt:
                l1, l2 = w1 * lane_w, w2 * lane_w
                lc = l_pal[f]
                for k in (-0.333, 0.333):
                    c1, c2 = x1 + w1 * 2 * k, x2 + w2 * 2 * k
                    fb.quad(c1 - l1, y1, c1 + l1, y1, c2 + l2, y2, c2 - l2, y2, lc)
            # neon grid lines beside the road (the city), every few segments
            if gr_pal and i % 4 == 0:
                gx = [x1 + w1 * k for k in (-5.0, -2.8, 2.8, 5.0)]
                if prev_grid is not None:
                    pgx, py = prev_grid
                    gc = gr_pal[f]
                    for k in range(4):
                        fb.line(pgx[k], py, gx[k], y1, gc, max(1.0, 3.5 * s1 * 900))
                prev_grid = (gx, y1)
            elif not gr_pal:
                prev_grid = None
            maxy = y2

        # sprites and traffic, far to near
        by_seg = {}
        tl = self.track_len
        for c in self.cars:
            d = (c[0] - self.pos) % tl
            n = int(d // SEG)
            if n < DRAW:
                by_seg.setdefault(n, []).append(c)
        for n in range(len(proj) - 1, 0, -1):
            s1, sx, sy, clip = proj[n]
            s = segs[(base + n) % N]
            for spr in s[3]:
                self.draw_sprite(fb, spr, s1, sx + s1 * spr[1] * RW * PS, sy, clip)
            for c in by_seg.get(n, ()):
                self.draw_traffic(fb, c, s1, sx, sy, clip)

        self.draw_speedlines(fb)
        self.draw_player(fb)
        self.parts.draw(fb)
        self.text.draw(fb)
        if self.gate_flash > 0:
            fb.blend(0, 0, W, H, 0xFFD23F, int(70 * min(1.0, self.gate_flash)))
        self.draw_hud(fb)

    def draw_sprite(self, fb, spr, s1, x, y, clip):
        a = self.art
        kind = spr[0]
        if kind == "gate" or kind == "check":
            img = a.gates[spr[2]] if kind == "gate" else a.check
        else:
            img = a.props[kind]
        w = s1 * PROP_SIZE[kind] * PS
        if w < 3:
            return
        h = w * img.height / img.width
        if y - h >= clip:
            return
        anchor = 0.55 if kind == "palm" else 0.5
        fb.sblit(img, int(x - w * anchor), int(y - h), int(w), int(h), 1, int(clip))
        if kind == "lamp":
            gy = y - h * 0.92
            if gy < clip:
                fb.glow(x + w * 0.35, gy, int(max(6, w * 1.4)), 0xFFB060, 170)
        elif kind in ("gate", "check") and w > 40:
            fb.glow(x, y - h * 0.9, int(w * 0.3), 0x806010, 140)

    def draw_traffic(self, fb, c, s1, sx, sy, clip):
        idx = c[3]
        img = self.art.cars[idx]
        cw = s1 * CAR_WORLD * PS
        if cw < 4:
            return
        ch = cw * img.height / img.width
        cx = sx + s1 * c[1] * RW * PS
        top = sy - ch
        if top >= clip:
            return
        fb.sblit(img, int(cx - cw / 2), int(top), int(cw), int(ch), 1, int(clip))
        if cw > 36:
            style = TRAFFIC[idx][0]
            for fx, fy in LIGHTS[style]:
                lx = cx - cw / 2 + (30 + fx * 320) / 380 * cw
                ly = top + (10 + fy * 210) / 224 * ch
                if ly < clip:
                    fb.glow(lx, ly, int(cw * 0.16), 0xFF2040, 150)
            if style == "police":
                on = int(self.t * 6 + c[4] * 6) % 2
                ly = top + 8 / 224 * ch
                if ly < clip:
                    fb.glow(cx - cw * 0.08, ly, int(cw * 0.22), 0xFF2030 if on else 0x2040FF, 230)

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
                    cx + math.cos(a) * r1, cy + math.sin(a) * r1, 0xFFFFFF, 2, int(120 * k))

    def car_x(self):
        # in a slide the car drifts toward the outside of the bend
        return W / 2 - clamp(self.cf * 26, -32, 32)

    def draw_player(self, fb):
        """The pre-rendered convertible for the current yaw, with live hair,
        lights, exhaust, rolling tyres and a little suspension bounce."""
        t = self.t
        sp = self.speed / MAXV
        bounce = math.sin(t * 31) * 2.0 * sp
        if self.bump > 0:
            bounce += math.sin(t * 70) * 8
        if abs(self.x) > 1.0 and sp > 0.1:
            bounce += math.sin(t * 47) * 5
        k = int(round((self.lean + 1) / 2 * (PLAYER_YAWS - 1)))
        k = 0 if k < 0 else (PLAYER_YAWS - 1 if k >= PLAYER_YAWS else k)
        yaw = -1.0 + 2.0 * k / (PLAYER_YAWS - 1)
        img = self.art.player[k]
        sc = PLAYER_SC
        cx = self.car_x()
        ground = H - 104 + bounce
        ox = cx - (30 + 160) * sc
        oy = ground - (10 + 204) * sc
        K = 46.0 * yaw

        def P(x, y):
            return ox + (30 + x + K * (204 - y) / 204.0) * sc, oy + (10 + y) * sc

        fb.blit(img, int(ox), int(oy), 1)
        # tyre tread rolling under the bumper line
        roll = int(self.pos * 0.08) % 10
        for tx in (14, 248):
            for j in range(3):
                yy = 186 + (j * 6 + roll) % 18
                p0 = P(tx + 4, yy)
                fb.rect(int(p0[0]), int(p0[1]), int(50 * sc), 2, 0x2A2A34)
        # tail lights, brighter when braking or sliding
        brake = 1.0 if self.speed < MAXV * 0.3 or self.slide > 1.25 else 0.5
        for lx in (74, 246):
            p = P(lx, 124)
            fb.glow(p[0], p[1], int(70 + 30 * brake), 0xFF1030, int(210 * brake))
        # the passenger's hair, streaming in the wind away from the turn
        hx, hy = P(210, 46)
        flow = -1 if yaw > 0.15 else 1
        for i in range(6):
            wave = math.sin(t * 18 + i * 1.3) * (6 + 10 * sp)
            ln = 22 + 30 * sp + i * 5
            fb.tri(hx - 8, hy - 16 + i * 6, hx + 8, hy - 8 + i * 6,
                   hx + flow * ln, hy + 4 + i * 9 + wave, 0xF2C84A if i % 2 else 0xE0A830)
        fb.disc(hx, hy - 4, 20, 0xF2C84A)
        fb.disc(hx - 6, hy - 10, 9, 0xFFE08A)
        # exhaust flames at top speed
        if sp > 0.85 and int(t * 30) % 3:
            for ex in (128, 192):
                p = P(ex, 178)
                fb.glow(p[0], p[1] + 6, 26, 0x3080FF, 220)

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
        fb.blend(W - 186, H - 160, 176, 100, 0x000000, 90)
        fb.text("%3d" % kmh, W - 176, H - 150, 0xFFFFFF, 5)
        fb.text("KM/H", W - 120, H - 106, 0x05D9E8, 2)
        bw = int(150 * self.speed / MAXV)
        fb.rect(W - 176, H - 78, 150, 8, 0x2A0E3A)
        fb.gradient(W - 176, H - 78, max(1, bw), 8, 0x05D9E8, 0xFF2A6D)
        fb.text("%.1f KM" % (self.dist / 100000.0), 28, H - 60, 0xFFFFFF, 2)
        if self.zone_banner > 0 and self.count <= 0:
            a = min(1.0, self.zone_banner * 2, (2.5 - self.zone_banner) * 4)
            neon_text(fb, ZONES[self.zone]["name"], 170, scale(0xFFFFFF, a), 5, glow=a > 0.5)
        if self.count > 0:
            c = int(math.ceil(self.count - 0.2))
            label = str(c) if c > 0 else "GO!"
            k = self.count % 1.0
            neon_text(fb, label, 640, scale(0xFF2A9A if c > 0 else 0x2BFF88, 0.4 + 0.6 * k), 16)
            text_center(fb, "HOLD TO DRIVE, STEER WITH YOUR FINGER", 820, 0xFFFFFF, 2)
        if self.ending > 0:
            neon_text(fb, "TIME UP", 640, 0xFF3050, 10)


def preview(fb, x, y, w, h, t):
    hy = y + int(h * 0.45)
    fb.gradient(x, y, w, hy - y, 0x3A1A8A, 0xFFB07A)
    cx, r = x + w // 2 + int(math.sin(t * 0.7) * 40), int(h * 0.26)
    for yy in range(hy - r, hy):
        dy = yy + 0.5 - hy
        hw = math.sqrt(max(0.0, r * r - dy * dy))
        if (yy - hy) % 9 < 2 and yy > hy - r * 0.6:
            continue
        fb.rect(int(cx - hw), yy, int(2 * hw), 1, mix(0xFFF07A, 0xFF2E88, (yy - hy + r) / r))
    fb.gradient(x, hy - 10, w, 10, 0x6A4AB0, 0x3A3A8A)
    fb.rect(x, hy, w, y + h - hy, 0xF0A070)
    vx = x + w // 2
    for i in range(9):
        gy = hy + int(((i + (t * 2) % 1.0) / 9.0) ** 2 * (y + h - hy))
        fb.rect(x, gy, w, 2 + i // 3, 0xE08A5A)
    fb.quad(vx - 4, hy, vx + 4, hy, x + w * 0.82, y + h, x + w * 0.18, y + h, 0x544462)
    fb.line(vx - 3, hy, x + w * 0.14, y + h, 0xFF3A5A, 3)
    fb.line(vx + 3, hy, x + w * 0.86, y + h, 0xFF3A5A, 3)
    for i in range(6):
        k = ((i + t * 3) % 6) / 6.0
        yy = hy + (k ** 2) * (y + h - hy)
        fb.rect(vx - 1 - int(k * 4), int(yy), 2 + int(k * 8), 2 + int(k * 14), 0xFFFFFF)
    px = vx + int(math.sin(t * 1.5) * 30)
    py = y + h - 26
    fb.quad(px - 52, py - 24, px + 52, py - 24, px + 56, py, px - 56, py, 0xE0203C)
    fb.quad(px - 40, py - 40, px + 40, py - 40, px + 50, py - 24, px - 50, py - 24, 0xF04A60)
    fb.disc(px - 16, py - 44, 8, 0x3A2418)
    fb.disc(px + 16, py - 44, 8, 0xF2C84A)
    fb.rect(px - 50, py - 20, 100, 8, 0x200810)
    fb.glow(px - 34, py - 16, 18, 0xFF1030, 220)
    fb.glow(px + 34, py - 16, 18, 0xFF1030, 220)
