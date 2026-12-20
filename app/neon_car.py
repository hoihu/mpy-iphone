# The player's car in NEON DRIVE (game_neon.py): a low-poly convertible
# drawn in 3D every frame by fbdev's mesh(), seen from a chase camera.
#
# The body sits on springs over its wheels: it rolls out of a turn, squats
# when it pulls away, dives under braking, bounces over the verge and
# compresses on landing. The front wheels steer, all four roll, and in the
# air they hang down on their springs. The whole car can turn any way at
# all, so spins and tumbles show the car's sides, front and underside.
#
# Model units: the car is 300 wide and 630 long; x right, y up from the
# road, z forward from the rear bumper.
import math
from array import array

F = 1300.0           # focal length (pixels)
CAM_H = 520.0        # chase camera height above the road
CAM_D = 1040.0       # distance from the camera to the rear bumper
PIVOT = (0.0, 60.0, 310.0)   # what the car turns about
WHEEL_R = 46.0
MOUNTS = ((-152.0, 46.0, 110.0), (152.0, 46.0, 110.0), (-152.0, 46.0, 520.0), (152.0, 46.0, 520.0))
LIGHT = array("f", [-0.3, 0.6, -0.74, 0.42])       # toward the light, ambient
BODY = 0xE0203C

# hull cross-sections: z, then half width and height at the sill, the
# shoulder and the top edge
STATIONS = ((0, 148, 32, 154, 80, 140, 106), (200, 150, 30, 156, 80, 142, 108),
            (430, 150, 30, 156, 80, 142, 106), (590, 144, 32, 150, 76, 134, 88),
            (630, 132, 38, 136, 66, 120, 74))


def rx(a):
    c, s = math.cos(a), math.sin(a)
    return (1.0, 0.0, 0.0, 0.0, c, -s, 0.0, s, c)


def ry(a):
    c, s = math.cos(a), math.sin(a)
    return (c, 0.0, s, 0.0, 1.0, 0.0, -s, 0.0, c)


def rz(a):
    c, s = math.cos(a), math.sin(a)
    return (c, s, 0.0, -s, c, 0.0, 0.0, 0.0, 1.0)


def mul(a, b):
    return (a[0] * b[0] + a[1] * b[3] + a[2] * b[6], a[0] * b[1] + a[1] * b[4] + a[2] * b[7],
            a[0] * b[2] + a[1] * b[5] + a[2] * b[8],
            a[3] * b[0] + a[4] * b[3] + a[5] * b[6], a[3] * b[1] + a[4] * b[4] + a[5] * b[7],
            a[3] * b[2] + a[4] * b[5] + a[5] * b[8],
            a[6] * b[0] + a[7] * b[3] + a[8] * b[6], a[6] * b[1] + a[7] * b[4] + a[8] * b[7],
            a[6] * b[2] + a[7] * b[5] + a[8] * b[8])


def app(m, x, y, z):
    return (m[0] * x + m[1] * y + m[2] * z, m[3] * x + m[4] * y + m[5] * z, m[6] * x + m[7] * y + m[8] * z)


class Model:
    """Vertices, faces and named anchors, built once."""

    def __init__(self):
        self.v = []
        self.g = []
        self.f = []
        self.c = []
        self.fl = []
        self.anchors = {}

    def vert(self, x, y, z, g=0):
        self.v += [x, y, z]
        self.g.append(g)
        return len(self.g) - 1

    def poly(self, pts, col, out, g=0, flags=0, alpha=0):
        """A face through 3 or 4 points (x, y, z), wound so that its normal
        points along `out`. Returns the face's index."""
        a, b, c = pts[0], pts[1], pts[2]
        u = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        w = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
        n = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
        if n[0] * out[0] + n[1] * out[1] + n[2] * out[2] < 0:
            pts = list(reversed(pts))
        idx = [self.vert(p[0], p[1], p[2], g) for p in pts]
        if len(idx) == 3:
            idx.append(idx[2])
        self.f += idx
        self.c.append((alpha << 24) | col)
        self.fl.append(flags)
        return len(self.c) - 1

    def box(self, x0, x1, y0, y1, z0, z1, col, g=0, skip=(), flags=0):
        """An axis-aligned box; skip names sides to leave out
        ('l', 'r', 'b', 't', 'k' back, 'f' front)."""
        if "l" not in skip:
            self.poly(((x0, y0, z0), (x0, y1, z0), (x0, y1, z1), (x0, y0, z1)), col, (-1, 0, 0), g, flags)
        if "r" not in skip:
            self.poly(((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)), col, (1, 0, 0), g, flags)
        if "b" not in skip:
            self.poly(((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)), col, (0, -1, 0), g, flags)
        if "t" not in skip:
            self.poly(((x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)), col, (0, 1, 0), g, flags)
        if "k" not in skip:
            self.poly(((x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)), col, (0, 0, -1), g, flags)
        if "f" not in skip:
            self.poly(((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)), col, (0, 0, 1), g, flags)

    def anchor(self, name, x, y, z, g=0):
        self.anchors[name] = self.vert(x, y, z, g)


def build(col=BODY):
    m = Model()
    dark = 0x2A1418
    lower = (((col >> 16) & 255) * 3 // 4 << 16) | (((col >> 8) & 255) * 3 // 4 << 8) | (col & 255) * 3 // 4
    # the hull, section by section; the cockpit has no top
    rings = []
    for z, hb, yb, hs, ys, ht, yt in STATIONS:
        rings.append(((-hb, yb, z), (-hs, ys, z), (-ht, yt, z), (ht, yt, z), (hs, ys, z), (hb, yb, z)))
    outs = ((-1, -0.2, 0), (-0.6, 1, 0), (0, 1, 0), (0.6, 1, 0), (1, -0.2, 0), (0, -1, 0))
    for i in range(len(rings) - 1):
        a, b = rings[i], rings[i + 1]
        for k in range(6):
            if k == 2 and i == 1:
                continue            # the cockpit
            k2 = (k + 1) % 6
            c = 0x18141A if k == 5 else (lower if k in (0, 4) else col)
            m.poly((a[k], a[k2], b[k2], b[k]), c, outs[k])
    r = rings[0]
    m.poly((r[0], r[5], r[4], r[1]), col, (0, 0, -1))
    m.poly((r[1], r[4], r[3], r[2]), col, (0, 0, -1))
    r = rings[-1]
    m.poly((r[0], r[5], r[4], r[1]), col, (0, 0, 1))
    m.poly((r[1], r[4], r[3], r[2]), col, (0, 0, 1))
    # the cockpit: floor, walls, dashboard, seats, the people's bodies
    m.poly(((-140, 58, 200), (140, 58, 200), (140, 58, 430), (-140, 58, 430)), dark, (0, 1, 0))
    m.poly(((-140, 58, 200), (-140, 108, 200), (-140, 108, 430), (-140, 58, 430)), 0x3A1018, (1, 0, 0))
    m.poly(((140, 58, 200), (140, 108, 200), (140, 108, 430), (140, 58, 430)), 0x3A1018, (-1, 0, 0))
    m.poly(((-140, 58, 430), (140, 58, 430), (140, 106, 430), (-140, 106, 430)), 0x22161E, (0, 0, -1))
    m.poly(((-140, 58, 200), (140, 58, 200), (140, 108, 200), (-140, 108, 200)), 0x3A1018, (0, 0, 1))
    for sx, shirt in ((-68, 0x2A4AA8), (68, 0xFF4F9A)):
        m.box(sx - 28, sx + 28, 80, 146, 268, 300, shirt, skip="b")
        m.box(sx - 42, sx + 42, 62, 152, 244, 262, 0x5A1822, skip="b")
        m.box(sx - 22, sx + 22, 152, 174, 248, 258, 0x4A1A22, skip="b")
    # windscreen: chrome frame, tinted glass
    chrome = 0xD4DAE6
    m.poly(((-140, 172, 404), (140, 172, 404), (140, 180, 402), (-140, 180, 402)), chrome, (0, 0.2, -1), flags=2)
    for sx in (-1, 1):
        m.poly(((sx * 142, 106, 440), (sx * 134, 106, 440), (sx * 132, 178, 403), (sx * 140, 178, 403)), chrome,
               (0, 0.4, -1), flags=2)
        m.box(sx * 158 - 10, sx * 158 + 10, 108, 124, 418, 430, col)     # mirrors
    m.poly(((-134, 108, 438), (134, 108, 438), (132, 172, 405), (-132, 172, 405)), 0x8AAAE8, (0, 0.4, -1),
           flags=3, alpha=70)
    # the tail: light bar, plate, bumper, diffuser, exhausts
    m.tail = []
    for x0, x1 in ((-144, -48), (48, 144)):
        m.tail.append(m.poly(((x0, 84, -1.5), (x1, 84, -1.5), (x1, 100, -1.5), (x0, 100, -1.5)), 0xC0102A,
                             (0, 0, -1), flags=1))
    m.poly(((-46, 84, -1.5), (46, 84, -1.5), (46, 100, -1.5), (-46, 100, -1.5)), 0x2A0A10, (0, 0, -1), flags=1)
    for y in (88, 93, 97):          # louvres across the lights
        m.poly(((-144, y, -2), (144, y, -2), (144, y + 1.5, -2), (-144, y + 1.5, -2)), 0x1A0408, (0, 0, -1), flags=1)
    m.poly(((-150, 106, -0.5), (150, 106, -0.5), (150, 103, -0.5), (-150, 103, -0.5)), 0xFFFFFF, (0, 0, -1),
           alpha=90)                # a highlight along the top of the tail
    m.poly(((-34, 52, -1.5), (34, 52, -1.5), (34, 70, -1.5), (-34, 70, -1.5)), 0xEAEAF2, (0, 0, -1))
    m.poly(((-132, 30, -2), (132, 30, -2), (132, 40, -2), (-132, 40, -2)), 0x16161C, (0, 0, -1))
    nb = len(m.g)
    m.box(-154, 154, 40, 50, -9, 0, chrome, skip="fb")
    m.bumper = [i for i in range(nb, len(m.g)) if m.v[i * 3] > 100]      # its right end, to hang
    for ex in (-60, 60):
        m.box(ex - 11, ex + 11, 31, 41, -12, 0, 0x6A6A76, skip="fb")
    # the nose: headlights, grille
    for sx in (-1, 1):
        m.poly(((sx * 70, 54, 631), (sx * 118, 54, 631), (sx * 118, 64, 631), (sx * 70, 64, 631)), 0xFFF4C0,
               (0, 0, 1), flags=1)
    m.poly(((-56, 44, 631), (56, 44, 631), (56, 60, 631), (-56, 60, 631)), 0x101014, (0, 0, 1))
    # wheels (groups 1-4): an octagon around the axle (x)
    for w, (mx, my, mz) in enumerate(MOUNTS):
        g = w + 1
        side = -1 if mx < 0 else 1
        ring = [(math.cos(k * 0.7854 + 0.3927) * WHEEL_R, math.sin(k * 0.7854 + 0.3927) * WHEEL_R)
                for k in range(8)]
        for k in range(8):
            (y0, z0), (y1, z1) = ring[k], ring[(k + 1) % 8]
            ym, zm = (y0 + y1) / 2, (z0 + z1) / 2
            m.poly(((-22, y0, z0), (22, y0, z0), (22, y1, z1), (-22, y1, z1)),
                   0x1A1A20 if k % 2 else 0x2C2C34, (0, ym, zm), g)
        ox = side * 22
        p = [(ox, y, z) for y, z in ring]
        m.poly((p[0], p[1], p[2], p[3]), 0x1A1A20, (side, 0, 0), g)
        m.poly((p[4], p[5], p[6], p[7]), 0x1A1A20, (side, 0, 0), g)
        m.poly((p[0], p[3], p[4], p[7]), 0xA8ACB8, (side, 0, 0), g)
    # anchors for what is drawn on top: people, lights, smoke, snow
    m.anchor("head_d", -68, 178, 282)
    m.anchor("head_p", 68, 178, 282)
    m.anchor("shoulder_l", 44, 140, 284)
    m.anchor("shoulder_r", 92, 140, 284)
    m.anchor("hand_l", 34, 250, 290)
    m.anchor("hand_r", 102, 250, 290)
    m.anchor("stars", -68, 214, 282)
    m.anchor("tail_l", -96, 92, -3)
    m.anchor("tail_r", 96, 92, -3)
    m.anchor("exh_l", -60, 36, -14)
    m.anchor("exh_r", 60, 36, -14)
    m.anchor("plate", 0, 61, -3)
    m.anchor("hood", 0, 100, 560)
    m.anchor("top", 0, 200, 300)
    for i, x in enumerate((-120, -70, -20, 30, 80, 125)):
        m.anchor("snow%d" % i, x, 108, 40 + (i % 3) * 50)
    return m


class Car3D:
    def __init__(self, col=BODY):
        m = build(col)
        self.m = m
        self.verts = array("f", m.v)
        self.groups = bytes(m.g)
        self.faces = array("H", m.f)
        self.colors = array("I", m.c)
        self.tail_cols = [m.c[i] for i in m.tail]
        self.flags = bytes(m.fl)
        self.mats = array("f", [0.0] * (12 * 5))
        self.out = array("f", [0.0] * (len(m.g) * 3))
        self.cam = array("f", [F, 375.0, 560.0, 40.0])
        self.a = m.anchors
        self.bumper_y = [m.v[i * 3 + 1] for i in m.bumper]
        # springs: body pitch, roll and height over the wheels
        self.p = self.pv = 0.0
        self.r = self.rv = 0.0
        self.b = self.bv = 0.0
        self.spin = 0.0
        self.steer = 0.0
        self.R = None

    def kick(self, pitch=0.0, roll=0.0, bounce=0.0):
        self.pv += pitch
        self.rv += roll
        self.bv += bounce

    def step(self, dt, pitch, roll, speed, steer):
        """Move the springs toward the pitch and roll the driving asks for;
        roll the wheels (speed in model units a second), steer the front."""
        k, c = 90.0, 9.0
        self.pv += ((pitch - self.p) * k - self.pv * c) * dt
        self.rv += ((roll - self.r) * k - self.rv * c) * dt
        self.bv += (-self.b * 140.0 - self.bv * 10.0) * dt
        self.p += self.pv * dt
        self.r += self.rv * dt
        self.b += self.bv * dt
        self.p = max(-0.25, min(0.25, self.p))
        self.r = max(-0.2, min(0.2, self.r))
        self.b = max(-30.0, min(30.0, self.b))
        self.spin = (self.spin + speed * dt / WHEEL_R) % 6.2832
        self.steer += (steer - self.steer) * min(1.0, dt * 12)

    def set_damage(self, dmg, t):
        """A dead tail light, a bumper hanging off one end."""
        dead = dmg > 55 and int(t * 13) % 9
        self.colors[self.m.tail[1]] = 0x300810 if dead else self.tail_cols[1]
        drop = 0.0 if dmg <= 75 else 26.0
        for k, i in enumerate(self.m.bumper):
            self.verts[i * 3 + 1] = self.bumper_y[k] - drop

    def place(self, sx, lift, yaw, pitch, roll, droop=0.0, cy=560.0):
        """Set the matrices: the car at screen x sx, lift pixels in the air,
        turned by yaw, pitch and roll (the ground's; the springs add theirs)."""
        zp = CAM_D + PIVOT[2]
        px = (sx - 375.0) * zp / F
        py = PIVOT[1] - CAM_H + lift * zp / F
        pz = zp
        Rg = mul(mul(ry(yaw), rx(-pitch)), rz(roll))
        # turned over or tipped, the car rests on whatever corner is lowest
        low = 0.0
        for x in (-156.0, 156.0):
            for y in (0.0, 182.0):
                for z in (0.0, 632.0):
                    h = Rg[3] * (x - PIVOT[0]) + Rg[4] * (y - PIVOT[1]) + Rg[5] * (z - PIVOT[2]) + PIVOT[1]
                    if h < low:
                        low = h
        py -= low
        Rb = mul(Rg, mul(rx(-self.p), rz(self.r)))
        self.R = Rb
        bx, by, bz = app(Rg, 0.0, self.b, 0.0)
        tx = px + bx - (Rb[0] * PIVOT[0] + Rb[1] * PIVOT[1] + Rb[2] * PIVOT[2])
        ty = py + by - (Rb[3] * PIVOT[0] + Rb[4] * PIVOT[1] + Rb[5] * PIVOT[2])
        tz = pz + bz - (Rb[6] * PIVOT[0] + Rb[7] * PIVOT[1] + Rb[8] * PIVOT[2])
        M = self.mats
        M[0], M[1], M[2], M[3] = Rb[0], Rb[1], Rb[2], tx
        M[4], M[5], M[6], M[7] = Rb[3], Rb[4], Rb[5], ty
        M[8], M[9], M[10], M[11] = Rb[6], Rb[7], Rb[8], tz
        spin = rx(self.spin)
        steered = mul(ry(self.steer), spin)
        for w, (mx, my, mz) in enumerate(MOUNTS):
            R = mul(Rg, steered if w >= 2 else spin)
            ox, oy, oz = app(Rg, mx - PIVOT[0], my - PIVOT[1] - droop, mz - PIVOT[2])
            o = 12 * (w + 1)
            M[o], M[o + 1], M[o + 2], M[o + 3] = R[0], R[1], R[2], px + ox
            M[o + 4], M[o + 5], M[o + 6], M[o + 7] = R[3], R[4], R[5], py + oy
            M[o + 8], M[o + 9], M[o + 10], M[o + 11] = R[6], R[7], R[8], pz + oz
        self.cam[2] = cy
        # the shadow: the car's footprint on the road, without the lift
        sh = []
        Ry = ry(yaw)
        for x, z in ((-175, -20), (175, -20), (175, 650), (-175, 650)):
            X, Y, Z = app(Ry, x - PIVOT[0], 0.0, z - PIVOT[2])
            X += px
            Z += pz
            Y = -CAM_H
            sh.append((375.0 + X * F / Z, cy - Y * F / Z))
        self.shadow = sh

    def draw(self, fb):
        s = self.shadow
        fb.quad(s[0][0], s[0][1], s[1][0], s[1][1], s[2][0], s[2][1], s[3][0], s[3][1], 0x000000, 110)
        fb.mesh(self.verts, self.groups, self.mats, self.faces, self.colors, self.flags, LIGHT, self.cam,
                self.out)

    def at(self, name):
        """Screen x, y and pixels per unit of an anchor, after draw()."""
        i = self.a[name] * 3
        o = self.out
        return o[i], o[i + 1], o[i + 2]

    def upright(self):
        """How much the car's roof points up (1 upright, -1 on its back)."""
        return self.R[4] if self.R else 1.0

    def rear_shows(self):
        """How squarely the tail faces the camera (1 straight on)."""
        return self.R[8] if self.R else 1.0
