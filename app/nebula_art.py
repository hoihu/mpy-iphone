# NEBULA STRIKE's ships (game_nebula.py): low-poly models, drawn in 3D every
# frame by fbdev's mesh() and lit from the upper left, so that a fighter
# shows its flank when it banks, a saucer its rim when it tilts, and rocks
# and mines tumble.
#
#   import nebula_art as art
#   ship = art.get("fighter")                 # built once, then kept
#   ship.put(0, art.rot(0.0, 0.1, bank))      # where its (first) part points
#   ship.draw(fb, x, y)                       # its origin at a point of the screen
#   ship.draw(fb, x, y, True)                 # ... white: it was just hit
#   sx, sy, k = ship.at("engine")             # where an anchor came to lie
#
# The camera looks straight down from D above the model's origin, with a
# focal length of D: one model unit is one pixel there, and what rises
# toward the camera grows a little. Model space is the camera's: x right, y
# up the screen (a ship's nose), z away from the viewer. The builders below
# take heights h toward the viewer instead and turn them round (P).
import math
from array import array

from gamekit import mix, scale
from neon_car import Model          # the racer's builder of meshes: faces and anchors

D = 900.0
CAM = array("f", [D, 0.0, 0.0, 10.0])               # focal length, centre x and y, near plane
LIGHT = array("f", [-0.42, 0.52, -0.74, 0.36])      # toward the light, and the ambient share
WHITE = 0xF4F8FF

_made = {}


def rot(yaw=0.0, pitch=0.0, roll=0.0):
    """A turn as nine numbers, row by row: rolled about the nose (y), then
    pitched about x (nose toward the viewer), then turned in the screen's
    plane (counter-clockwise)."""
    cy, sy = math.cos(yaw), math.sin(yaw)
    if pitch == 0.0 and roll == 0.0:
        return (cy, -sy, 0.0, sy, cy, 0.0, 0.0, 0.0, 1.0)
    cp, sp = math.cos(pitch), math.sin(pitch)
    cr, sr = math.cos(roll), math.sin(roll)
    a, b, c = sp * sr, cp, -sp * cr
    return (cy * cr - sy * a, -sy * b, cy * sr - sy * c,
            sy * cr + cy * a, cy * b, sy * sr + cy * c,
            -cp * sr, sp, cp * cr)


def spin(a, pitch=0.0):
    """Turned by a about its own axis (the one toward the viewer), then
    pitched: a saucer spinning, a gun turning on a tilted deck."""
    c, s = math.cos(a), math.sin(a)
    cp, sp = math.cos(pitch), math.sin(pitch)
    return (c, -s, 0.0, cp * s, cp * c, -sp, sp * s, sp * c, cp)


def heading(vx, vy):
    """The yaw of something flying along (vx, vy) on the screen (y down)."""
    return math.atan2(-vx, -vy)


class Mesh:
    """A model ready to draw: fbdev.mesh()'s arrays, one matrix per part."""

    def __init__(self, m, parts=1):
        self.verts = array("f", m.v)
        self.groups = bytes(m.g)
        self.faces = array("H", m.f)
        self.colors = array("I", m.c)
        self.white = array("I", [mix(c & 0xFFFFFF, WHITE, 0.8) for c in m.c])
        self.flags = bytes(m.fl)
        self.mats = array("f", [0.0] * (12 * parts))
        self.out = array("f", [0.0] * (3 * len(m.g)))
        self.a = m.anchors
        for g in range(parts):
            self.put(g, (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0))

    def put(self, g, R, s=1.0, tx=0.0, ty=0.0, th=0.0):
        """Part g: turned by R (rot), s times its size, moved by tx, ty on
        the screen's axes (y up) and th toward the viewer."""
        M = self.mats
        o = 12 * g
        M[o], M[o + 1], M[o + 2], M[o + 3] = R[0] * s, R[1] * s, R[2] * s, tx
        M[o + 4], M[o + 5], M[o + 6], M[o + 7] = R[3] * s, R[4] * s, R[5] * s, ty
        M[o + 8], M[o + 9], M[o + 10], M[o + 11] = R[6] * s, R[7] * s, R[8] * s, D - th

    def draw(self, fb, x, y, flash=False):
        CAM[1] = x
        CAM[2] = y
        fb.mesh(self.verts, self.groups, self.mats, self.faces, self.white if flash else self.colors,
                self.flags, LIGHT, CAM, self.out)

    def at(self, name):
        """Screen x and y of an anchor, after draw()."""
        i = self.a[name] * 3
        return self.out[i], self.out[i + 1]


# --- building ----------------------------------------------------------------

def P(x, y, h):
    return (x, y, -h)


def _mid(pts):
    n = len(pts)
    return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n, sum(p[2] for p in pts) / n)


def face(m, pts, col, inside=(0.0, 0.0, 0.0), g=0, flags=0, alpha=0):
    """A face of 3 or 4 points, turned away from `inside`."""
    c = _mid(pts)
    m.poly(pts, col, (c[0] - inside[0], c[1] - inside[1], c[2] - inside[2]), g, flags, alpha)


def fan(m, ring, col, inside, g=0, flags=0):
    """A ring of points closed by a face, or by a fan about its middle."""
    if len(ring) <= 4:
        face(m, ring, col, inside, g, flags)
        return
    c = _mid(ring)
    for k in range(len(ring)):
        face(m, (c, ring[k], ring[(k + 1) % len(ring)]), col, inside, g, flags)


def loft(m, rings, col, g=0, flags=0, caps=3, within=None):
    """A skin over a row of rings of equally many points. col: a colour, or
    f(i, k) for the face between rings i and i + 1 at side k. caps: 1 closes
    the first ring, 2 the last. within: a point inside (by default between
    each two rings)."""
    for i in range(len(rings) - 1):
        a, b = rings[i], rings[i + 1]
        ca, cb = _mid(a), _mid(b)
        inside = within or ((ca[0] + cb[0]) / 2, (ca[1] + cb[1]) / 2, (ca[2] + cb[2]) / 2)
        n = len(a)
        for k in range(n):
            k2 = (k + 1) % n
            c = col(i, k) if callable(col) else col
            if c is None:
                continue
            pts = [a[k], a[k2], b[k2], b[k]]
            if a[k] == a[k2]:
                pts = [a[k], b[k2], b[k]]
            elif b[k] == b[k2]:
                pts = [a[k], a[k2], b[k]]
            face(m, pts, c, inside, g, flags)
    c = col(0, 0) if callable(col) else col
    if caps & 1:
        fan(m, rings[0], c, _mid(rings[1]), g, flags)
    if caps & 2:
        fan(m, rings[-1], c, _mid(rings[-2]), g, flags)


def lathe(m, profile, n, col, g=0, flags=0, sx=1.0, sy=1.0, turn=0.0, at=(0.0, 0.0, 0.0), mid=None):
    """A body of revolution about the line of sight: profile is (radius,
    height) from one end to the other; radius 0 closes it to a point. mid:
    a height inside it (by default the middle of the profile's)."""
    rings = []
    for r, h in profile:
        ring = []
        for k in range(n):
            a = turn + k * 6.2832 / n
            ring.append((at[0] + math.cos(a) * r * sx, at[1] + math.sin(a) * r * sy, at[2] - h))
        rings.append(ring)
    if mid is None:
        mid = sum(h for _, h in profile) / len(profile)
    loft(m, rings, col, g, flags, 0, (at[0], at[1], at[2] - mid))


def box(m, x0, x1, y0, y1, h0, h1, col, g=0, flags=0, top=None):
    """A box; top: another colour for its side toward the viewer."""
    a = [(x0, y0, -h0), (x1, y0, -h0), (x1, y1, -h0), (x0, y1, -h0)]
    b = [(x0, y0, -h1), (x1, y0, -h1), (x1, y1, -h1), (x0, y1, -h1)]
    loft(m, [a, b], col, g, flags, 1)
    face(m, b, col if top is None else top, _mid(a), g, flags)


def spike(m, base, r, tip, col, g=0, n=3):
    """A cone of n sides from a ring of radius r about `base` to `tip`."""
    ax = (tip[0] - base[0], tip[1] - base[1], tip[2] - base[2])
    # two directions across the axis
    u = (ax[1], -ax[0], 0.0) if abs(ax[2]) < abs(ax[0]) + abs(ax[1]) else (1.0, 0.0, 0.0)
    ul = math.sqrt(u[0] * u[0] + u[1] * u[1] + u[2] * u[2])
    u = (u[0] / ul, u[1] / ul, u[2] / ul)
    w = (ax[1] * u[2] - ax[2] * u[1], ax[2] * u[0] - ax[0] * u[2], ax[0] * u[1] - ax[1] * u[0])
    wl = math.sqrt(w[0] * w[0] + w[1] * w[1] + w[2] * w[2])
    w = (w[0] / wl, w[1] / wl, w[2] / wl)
    ring = []
    for k in range(n):
        a = k * 6.2832 / n
        ca, sa = math.cos(a) * r, math.sin(a) * r
        ring.append((base[0] + u[0] * ca + w[0] * sa, base[1] + u[1] * ca + w[1] * sa,
                     base[2] + u[2] * ca + w[2] * sa))
    for k in range(n):
        face(m, (ring[k], ring[(k + 1) % n], tip), col(k) if callable(col) else col, base, g)


def panels(col, k0=0.82, k1=1.0):
    """A colour for loft(): plates of two shades in turn."""
    c0, c1 = scale(col, k0), scale(col, k1)
    return lambda i, k: c1 if (i + k) % 2 else c0


# --- the models --------------------------------------------------------------

def _fighter():
    """The player's interceptor: nose up the screen."""
    m = Model()
    hull = 0xC8D4F0

    def ring(y, w, ht, hb):
        return [P(-w, y, 0), P(-w * 0.5, y, ht), P(w * 0.5, y, ht), P(w, y, 0), P(0, y, -hb)]

    body = [ring(-42, 11, 9, 6), ring(-14, 17, 14, 8), ring(18, 13, 13, 7), ring(46, 7, 7, 4), ring(64, 0.5, 1, 0.5)]
    loft(m, body, lambda i, k: (0x8E9CC4, hull, 0xAEBCE0, 0x59658A, 0x59658A)[k], caps=1)
    # the canopy
    can = [[P(-6, 6, 13), P(6, 6, 13), P(0, 6, 14)], [P(-7, 22, 13), P(7, 22, 13), P(0, 20, 21)],
           [P(-4, 40, 8), P(4, 40, 8), P(0, 40, 10)]]
    loft(m, can, 0x16C8F0, flags=1)
    # wings: swept back, a neon edge in front
    for s in (-1, 1):
        top = [P(s * 12, 12, 5), P(s * 62, -24, 1), P(s * 58, -40, 1), P(s * 12, -34, 5)]
        bot = [P(s * 12, 12, -2), P(s * 62, -24, -1), P(s * 58, -40, -1), P(s * 12, -34, -2)]
        face(m, top, 0x2C4494 if s < 0 else 0x263A80, (s * 30, -20, 0))
        face(m, bot, 0x141E48, (s * 30, -20, 0))
        face(m, (top[0], top[1], bot[1], bot[0]), 0x22E1FF, (s * 30, -30, 0), flags=1)
        face(m, (top[1], top[2], bot[2], bot[1]), 0x1A2C6A, (s * 30, -20, 0))
        face(m, (top[2], top[3], bot[3], bot[2]), 0x1A2C6A, (s * 30, -10, 0))
        # a fin, standing up
        face(m, (P(s * 15, -40, 6), P(s * 19, -18, 6), P(s * 22, -44, 26)), 0x3A58B8, (0, -30, 10), flags=2)
        # an engine, open to the back
        box(m, s * 9 - 6, s * 9 + 6, -52, -34, -3, 8, 0x4A5884)
        face(m, (P(s * 9 - 5, -52.5, -2), P(s * 9 + 5, -52.5, -2), P(s * 9 + 5, -52.5, 7), P(s * 9 - 5, -52.5, 7)),
             0xBFE8FF, (s * 9, -40, 2), flags=1)
        m.anchor("tip" + ("L" if s < 0 else "R"), s * 60, -32, -1)
    m.anchor("engine", 0, -58, -2)
    m.anchor("nose", 0, 64, 0)
    return Mesh(m)


def _wingman():
    """A drone at the fighter's side: a small dart of its own."""
    m = Model()
    loft(m, [[P(-9, -14, 0), P(0, -14, 7), P(9, -14, 0), P(0, -14, -4)],
             [P(-1, 20, 0), P(0, 20, 1), P(1, 20, 0), P(0, 20, -1)]],
         lambda i, k: (0xB0A0FF, 0x8A78E0, 0x4A3A90, 0x4A3A90)[k], caps=1)
    for s in (-1, 1):
        face(m, (P(s * 5, 2, 2), P(s * 20, -14, 0), P(s * 5, -12, 2)), 0x6A58C8, (0, -6, -8), flags=2)
    face(m, (P(-4, -14.5, 0), P(4, -14.5, 0), P(0, -14.5, 5)), 0xE0D8FF, (0, 0, -2), flags=1)
    return Mesh(m)


def _saucer(hull=0x4A2478, dome=0xFF60F0, lamp=0x22E1FF):
    m = Model()
    n = 10
    c0, c1 = scale(hull, 0.8), scale(hull, 1.15)

    def col(i, k):
        if i == 0 or i == 1:
            return mix(dome, WHITE, 0.25) if i == 0 else dome
        if i == 3:
            return lamp if k % 2 else scale(hull, 0.5)      # the rim: every other plate a lamp
        return c1 if (i + k) % 2 else c0

    lathe(m, ((0, 15), (10, 13), (17, 6), (30, 3), (35, -2), (22, -9), (0, -11)), n, col)
    for f in range(len(m.c)):
        if (m.c[f] & 0xFFFFFF) in (lamp, mix(dome, WHITE, 0.25)):
            m.fl[f] = 1
    return Mesh(m)


def _dart():
    m = Model()
    nose, tl, tr = P(0, 38, 0), P(-27, -22, 0), P(27, -22, 0)
    top, bot, back = P(0, -8, 13), P(0, -8, -6), P(0, -14, 2)
    mid = (0, 0, 0)
    face(m, (nose, tl, top), 0xFF5A22, mid)
    face(m, (nose, top, tr), 0xD83C10, mid)
    face(m, (nose, bot, tl), 0x7A1C04, mid)
    face(m, (nose, tr, bot), 0x7A1C04, mid)
    face(m, (tl, back, top), 0x8A2408, mid)
    face(m, (tr, top, back), 0x8A2408, mid)
    face(m, (tl, bot, back), 0x5A1404, mid)
    face(m, (tr, back, bot), 0x5A1404, mid)
    face(m, (P(-4, 4, 9), P(4, 4, 9), P(0, 20, 5)), 0xFFD23F, (0, 8, 0), flags=1)
    face(m, (P(-8, -17, 1), P(8, -17, 1), P(0, -14, 8)), 0xFFE0A0, (0, 0, 2), flags=1)
    return Mesh(m)


def _turret():
    """A gun platform; part 1 is the gun, which turns."""
    m = Model()
    lathe(m, ((54, -8), (54, 4), (44, 12), (0, 12)), 6, panels(0x1C6A50, 0.75, 1.0))
    lathe(m, ((54, -8), (0, -8)), 6, 0x0A2A20, mid=0)
    for k in range(6):
        a = k * 1.0472
        x, y = math.cos(a) * 46, math.sin(a) * 46
        face(m, (P(x - 5, y - 5, 12.5), P(x + 5, y - 5, 12.5), P(x + 5, y + 5, 12.5), P(x - 5, y + 5, 12.5)),
             0x2BFF88, (x, y, -20), flags=1)
    lathe(m, ((24, 12), (22, 22), (12, 30), (0, 31)), 8, panels(0x2A8A68, 0.8, 1.05), g=1)
    for s in (-1, 1):
        box(m, s * 9 - 4, s * 9 + 4, 14, 58, 17, 25, 0x8AC8B0, g=1)
        face(m, (P(s * 9 - 3, 58.5, 18), P(s * 9 + 3, 58.5, 18), P(s * 9 + 3, 58.5, 24), P(s * 9 - 3, 58.5, 24)),
             0xD0FFE8, (s * 9, 40, 21), g=1, flags=1)
    return Mesh(m, 2)


def _mine():
    m = Model()
    lathe(m, ((0, 21), (15, 15), (21, 0), (15, -15), (0, -21)), 6, panels(0x5A5468, 0.7, 1.0))
    k = 0.7071
    dirs = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1),
            (k, k, 0), (-k, k, 0), (k, -k, 0), (-k, -k, 0), (k, 0, k), (-k, 0, k), (0, k, -k), (0, -k, -k))
    for dx, dy, dz in dirs:
        spike(m, (dx * 17, dy * 17, dz * 17), 5.5, (dx * 40, dy * 40, dz * 40),
              lambda i: (0xB8B8C8, 0x8A8A9A, 0x6A6A7A)[i])
    return Mesh(m)


def _rock(seed):
    """A boulder of radius 1 (drawn at its size): an icosahedron, dented."""
    m = Model()
    t = 1.618
    vs = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
          (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    out = []
    for i, (x, y, z) in enumerate(vs):
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        k = (0.74 + 0.36 * ((seed >> 8) % 1000) / 1000.0) / 1.902
        out.append((x * k, y * k * 0.9, z * k))
    fs = ((0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2),
          (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11),
          (6, 2, 10), (8, 6, 7), (9, 8, 1))
    for i, (a, b, c) in enumerate(fs):
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        face(m, (out[a], out[b], out[c]), mix(0x6E6488, 0x9A8E7A, ((seed >> 8) % 100) / 100.0))
    return Mesh(m)


def _sentry():
    """A beam cannon: the emitter at its nose."""
    m = Model()

    def ring(y, w, ht):
        return [P(-w, y, 0), P(-w * 0.6, y, ht), P(w * 0.6, y, ht), P(w, y, 0), P(0, y, -ht * 0.6)]

    loft(m, [ring(-20, 30, 8), ring(-6, 46, 13), ring(14, 30, 11), ring(24, 12, 6)],
         lambda i, k: (0x8A6A20, 0xC89A30, 0xA07A24, 0x4A3810, 0x4A3810)[k], caps=1)
    # the emitter: a barrel, its mouth alight
    lathe(m, ((13, 0), (10, 22), (0, 22)), 6, panels(0x6A5020, 0.8, 1.1), sx=1.0, sy=1.0)
    box(m, -9, 9, 20, 40, -5, 7, 0x7A6028)
    face(m, (P(-7, 40.5, -3), P(7, 40.5, -3), P(7, 40.5, 5), P(-7, 40.5, 5)), 0xFFE9A0, (0, 30, 1), flags=1)
    for s in (-1, 1):
        box(m, s * 44 - 7, s * 44 + 7, -18, 16, -4, 8, 0x5A4418, top=0x8A6A20)
        face(m, (P(s * 44 - 4, 16.5, -2), P(s * 44 + 4, 16.5, -2), P(s * 44 + 4, 16.5, 6), P(s * 44 - 4, 16.5, 6)),
             0xFF2040, (s * 44, 0, 2), flags=1)
    m.anchor("muzzle", 0, 42, 1)
    return Mesh(m)


def _carrier():
    """A carrier: long, with a lit hangar mouth at the nose."""
    m = Model()

    def ring(y, w, ht, hb):
        return [P(-w, y, 0), P(-w * 0.75, y, ht), P(w * 0.75, y, ht), P(w, y, 0), P(w * 0.6, y, -hb),
                P(-w * 0.6, y, -hb)]

    loft(m, [ring(-70, 40, 14, 8), ring(-40, 62, 20, 10), ring(30, 66, 18, 10), ring(70, 44, 12, 8)],
         lambda i, k: (0x3A4A6A, 0x5A6E9A if (i + k) % 2 else 0x4E608A, 0x46587E, 0x1E2840, 0x18203A, 0x1E2840)[k],
         caps=1)
    # the hangar's mouth, and the deck's lights
    face(m, (P(-34, 70.5, -5), P(34, 70.5, -5), P(34, 70.5, 9), P(-34, 70.5, 9)), 0xFF9A30, (0, 40, 2), flags=1)
    box(m, -14, 14, -46, -8, 18, 34, 0x6A80B0, top=0x8AA0D0)
    face(m, (P(-10, -7.5, 24), P(10, -7.5, 24), P(10, -7.5, 31), P(-10, -7.5, 31)), 0x22E1FF, (0, -20, 28), flags=1)
    for y in (-30, 0, 30):
        for s in (-1, 1):
            face(m, (P(s * 50 - 4, y - 4, 19), P(s * 50 + 4, y - 4, 19), P(s * 50 + 4, y + 4, 19),
                     P(s * 50 - 4, y + 4, 19)), 0xFF2B8A, (s * 50, y, 0), flags=1)
    for s in (-1, 1):
        box(m, s * 30 - 12, s * 30 + 12, -86, -66, -6, 12, 0x2A344E)
        face(m, (P(s * 30 - 9, -86.5, -4), P(s * 30 + 9, -86.5, -4), P(s * 30 + 9, -86.5, 10),
                 P(s * 30 - 9, -86.5, 10)), 0xFFB060, (s * 30, -70, 3), flags=1)
    m.anchor("mouth", 0, 74, 2)
    return Mesh(m)


def _pod():
    """An escape pod: a capsule with a lamp."""
    m = Model()
    lathe(m, ((0, 13), (10, 10), (14, 0), (10, -8), (0, -10)), 8, panels(0xE8ECF4, 0.78, 1.0), sy=1.5)
    face(m, (P(-6, 6, 12.6), P(6, 6, 12.6), P(4, 16, 9.5), P(-4, 16, 9.5)), 0x22E1FF, (0, 8, 0), flags=1)
    box(m, -17, -11, -12, 6, -2, 3, 0xFF7A1A)
    box(m, 11, 17, -12, 6, -2, 3, 0xFF7A1A)
    return Mesh(m)


def _crystal(col):
    """A shield crystal: two pyramids, base to base."""
    m = Model()
    lathe(m, ((0, 30), (19, 0), (0, -30)), 4,
          lambda i, k: mix(col, WHITE, (0.6, 0.2, 0.0, 0.35)[k]) if i == 0 else scale(col, (0.8, 0.5, 0.4, 0.65)[k]))
    return Mesh(m)


def _leviathan(arms, c0, c1):
    """A disc with a dome and an eye; part 1 is its wheel of arms."""
    m = Model()
    lathe(m, ((0, 40), (34, 36), (60, 26), (100, 14), (114, 0), (92, -14), (0, -18)), 12,
          lambda i, k: (0x1C0A2E if i >= 5 else c0 if i == 0 else scale(0x4A2478, 0.8 + 0.25 * ((i + k) % 2))))
    for f in range(12):
        m.fl[f] = 1                 # the eye glows
    for k in range(12):
        a = k * 0.5236 + 0.26
        x, y = math.cos(a) * 88, math.sin(a) * 88
        face(m, (P(x - 6, y - 6, 20), P(x + 6, y - 6, 20), P(x + 6, y + 6, 20), P(x - 6, y + 6, 20)),
             c1 if k % 2 else c0, (x, y, -40), flags=1)
    for i in range(arms):
        a = i * 6.2832 / arms
        ca, sa = math.cos(a), math.sin(a)

        def at(r, w, h):
            return (ca * r - sa * w, sa * r + ca * w, -h)

        rings = [[at(70, -24, -6), at(70, 24, -6), at(70, 16, 12), at(70, -16, 12)],
                 [at(176, -11, -4), at(176, 11, -4), at(176, 7, 8), at(176, -7, 8)]]
        loft(m, rings, lambda i2, k: (0x180828, 0x3A1458, 0x5A2488, 0x2A0F3E)[k], g=1, caps=2)
        lathe(m, ((0, 20), (16, 14), (23, 0), (16, -12), (0, -14)), 6,
              lambda i2, k: c0 if i2 == 0 else scale(0x5A2488, 0.8 + 0.3 * (k % 2)), g=1,
              at=(ca * 186, sa * 186, 0))
        m.anchor("pod%d" % i, ca * 186, sa * 186, 0, 1)
    for f in range(len(m.c)):
        if (m.c[f] & 0xFFFFFF) == c0:
            m.fl[f] = 1
    return Mesh(m, 2)


def _hydra_head(c0, c1):
    """A serpent's head, snout along the nose; part 1 is the lower jaw."""
    m = Model()

    def ring(y, w, ht, hb):
        return [P(-w, y, 0), P(-w * 0.6, y, ht), P(w * 0.6, y, ht), P(w, y, 0), P(0, y, -hb)]

    skull = [ring(-40, 40, 20, 12), ring(-12, 60, 30, 14), ring(24, 44, 22, 8), ring(62, 22, 10, 4)]
    loft(m, skull, lambda i, k: (scale(c0, 0.5), 0x1C4450, 0x143640, scale(c0, 0.35), 0x0A2028)[k], caps=3)
    for s in (-1, 1):
        # horns sweeping back, a brow and an eye under it
        spike(m, P(s * 38, -30, 14), 11, P(s * 78, -92, 30), lambda i: (c1, scale(c1, 0.7), scale(c1, 0.5))[i], n=3)
        spike(m, P(s * 20, -36, 22), 8, P(s * 30, -80, 44), lambda i: (c1, scale(c1, 0.7), scale(c1, 0.5))[i], n=3)
        face(m, (P(s * 16, 14, 27), P(s * 38, 4, 24), P(s * 30, 22, 22)), 0xFFF0A0, (s * 26, 10, 0), flags=1)
        m.anchor("eye" + ("L" if s < 0 else "R"), s * 28, 14, 26)
        # fangs on the jaw
        spike(m, P(s * 14, 52, -6), 5, P(s * 14, 62, -26), 0xF0F0E0, g=1, n=3)
    jaw = [[P(-34, -10, -8), P(34, -10, -8), P(0, -10, -20)], [P(-18, 60, -6), P(18, 60, -6), P(0, 60, -12)]]
    loft(m, jaw, lambda i, k: (scale(c0, 0.6), 0x0E2A32, 0x0E2A32)[k], g=1, caps=3)
    m.anchor("mouth", 0, 60, -4)
    return Mesh(m, 2)


def _hydra_seg(c0, c1):
    """A segment of the body, radius 1: an armoured ball with a crest and fins."""
    m = Model()
    lathe(m, ((0, 0.8), (0.75, 0.55), (1.0, 0), (0.7, -0.5), (0, -0.7)), 8,
          lambda i, k: scale(c0, 0.75) if i == 1 and k % 2 else scale(0x1C3A48, 0.8 + 0.3 * ((i + k) % 2)))
    face(m, (P(-0.16, -0.5, 0.7), P(0.16, -0.5, 0.7), P(0, 0.1, 1.45)), c1, (0, 0, 0), flags=2)
    for s in (-1, 1):
        face(m, (P(s * 0.9, 0.3, 0.1), P(s * 1.7, -0.5, 0.3), P(s * 0.8, -0.4, 0.1)), scale(c1, 0.75), (0, 0, -3),
             flags=2)
    return Mesh(m)


def _overmind(c0, c1):
    """A core with an eye; parts 1 and 2 are the rings that turn about it."""
    m = Model()
    lathe(m, ((0, 50), (34, 38), (52, 0), (34, -38), (0, -50)), 10,
          lambda i, k: c0 if i == 0 else scale(0x2A2050, 0.75 + 0.35 * ((i + k) % 2)))
    for f in range(10):
        m.fl[f] = 1
    for g, r, col in ((1, 96, 0x3A2A6A), (2, 70, scale(c0, 0.55))):
        for k in range(6):
            a0, a1 = k * 1.0472, (k + 1) * 1.0472
            ring = []
            for a in (a0, a1):
                ca, sa = math.cos(a), math.sin(a)
                ring.append([(ca * (r - 9), sa * (r - 9), 7), (ca * (r + 9), sa * (r + 9), 7),
                             (ca * (r + 9), sa * (r + 9), -7), (ca * (r - 9), sa * (r - 9), -7)])
            loft(m, ring, lambda i, k2: (scale(col, 0.6), scale(col, 0.9), scale(col, 1.3), scale(col, 0.9))[k2],
                 g=g, caps=0)
            ca, sa = math.cos(a0 + 0.52), math.sin(a0 + 0.52)
            face(m, [(ca * r - 5, sa * r - 5, -7.5), (ca * r + 5, sa * r - 5, -7.5), (ca * r + 5, sa * r + 5, -7.5),
                     (ca * r - 5, sa * r + 5, -7.5)], c1, (ca * r, sa * r, 20), g=g, flags=3)
    return Mesh(m, 3)


def _aurora(c0, c1):
    """The lost flagship: a dreadnought, bow down the screen (its nose).
    Part 1 is the reactor that opens in its back."""
    m = Model()

    def ring(y, w, ht, hb):
        return [P(-w, y, 2), P(-w * 0.8, y, ht * 0.7), P(-w * 0.3, y, ht), P(w * 0.3, y, ht), P(w * 0.8, y, ht * 0.7),
                P(w, y, 2), P(0, y, -hb)]

    hull = [ring(-190, 84, 30, 16), ring(-120, 128, 40, 20), ring(-10, 112, 36, 18), ring(90, 70, 26, 12),
            ring(170, 30, 14, 6), ring(214, 2, 3, 1)]
    plate = (0x2A3550, 0x4A5C86, 0x6076A8, 0x52668E, 0x3A4868, 0x141C30, 0x141C30)
    loft(m, hull, lambda i, k: scale(plate[k], 0.85 + 0.2 * ((i + k) % 2)), caps=1)
    # the bridge tower, and the spine's lights
    box(m, -22, 22, -100, -40, 36, 60, 0x566A98, top=0x7088BC)
    face(m, (P(-18, -39.5, 46), P(18, -39.5, 46), P(18, -39.5, 56), P(-18, -39.5, 56)), c1, (0, -70, 50), flags=1)
    for y in range(-150, 180, 36):
        w = 4
        face(m, (P(-w, y - w, 41), P(w, y - w, 41), P(w, y + w, 41), P(-w, y + w, 41)), c0, (0, y, 0), flags=1)
    # engines at the stern
    for x in (-60, -20, 20, 60):
        box(m, x - 15, x + 15, -214, -188, -8, 22, 0x1E2840)
        face(m, (P(x - 12, -214.5, -5), P(x + 12, -214.5, -5), P(x + 12, -214.5, 19), P(x - 12, -214.5, 19)),
             0xFFB060, (x, -200, 6), flags=1)
    # wings with gun mounts
    for s in (-1, 1):
        top = [P(s * 100, -60, 14), P(s * 232, -130, 6), P(s * 236, -176, 6), P(s * 96, -150, 14)]
        bot = [(p[0], p[1], 6.0) for p in top]
        inside = (s * 150, -130, -4)
        face(m, top, 0x3E4E74, inside)
        face(m, bot, 0x10182A, inside)
        for k in range(4):
            face(m, (top[k], top[(k + 1) % 4], bot[(k + 1) % 4], bot[k]), c0 if k == 0 else 0x26324E, inside,
                 flags=1 if k == 0 else 0)
        m.anchor("gun" + ("L" if s < 0 else "R"), s * 180, -118, 10)
        m.anchor("bay" + ("L" if s < 0 else "R"), s * 70, 60, 20)
    # the reactor: a dome that glows
    lathe(m, ((0, 64), (22, 58), (34, 44), (36, 36)), 8, lambda i, k: c1 if i == 0 else scale(c1, 0.6), g=1,
          at=(0, 30, 0))
    for f in range(len(m.c)):
        if (m.c[f] & 0xFFFFFF) == c1:
            m.fl[f] = 1
    m.anchor("core", 0, 30, 50)
    m.anchor("bow", 0, 214, 0)
    return Mesh(m, 2)


_BUILD = {"fighter": _fighter, "wingman": _wingman, "saucer": _saucer, "dart": _dart, "turret": _turret,
          "mine": _mine, "sentry": _sentry, "carrier": _carrier, "pod": _pod, "crystal": _crystal,
          "rock": _rock, "leviathan": _leviathan, "hydra_head": _hydra_head, "hydra_seg": _hydra_seg,
          "overmind": _overmind, "aurora": _aurora}


def get(name, *args):
    """A model by name (and what distinguishes it: colours, a count), built once."""
    key = (name,) + args
    m = _made.get(key)
    if m is None:
        m = _made[key] = _BUILD[name](*args)
    return m


def forget(name):
    """Drop the models of a name (a boss that is gone)."""
    for key in list(_made):
        if key[0] == name:
            del _made[key]
