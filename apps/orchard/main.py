# FRUIT MUNCH: an orchard goes past, for the arcade (arcade.py).
#
# Trees and bushes come up from below and leave at the top. Tap a fruit and
# it drops into the hungry mouth at the bottom. A round is the whole orchard
# going past once; in the next round the same trees come again:
#   - a fruit left on its tree is rotten the next round, and has flies;
#   - eaten, a rotten fruit makes the mouth hawk and spit: a gob of spittle
#     knocks a good fruit off its tree (lost), more of it hits the glass and
#     runs down (wipe it off), and some sticks to the tree and drips;
#   - a rotten fruit left once more is mouldy: it bursts in a cloud of
#     spores as it comes into view, and takes a heart with it.
# The trees grow with every round: wild shoots, longer and more of them.
# Grown too wild they bear no fruit. Shears hang in one of the trees: tap
# them, and the next round is for pruning, the shoots cut with a swipe.
# And then: a crow that steals fruit (tap it, and it drops what it has),
# golden fruit (five times the points), a chilli (the mouth breathes fire,
# which burns what is rotten and mouldy), a burp after ten good ones in a
# row. Three hearts; a round with nothing left on the trees gives one back,
# and so does an orchard pruned into shape. Every round a tree is planted
# and the orchard goes past a little faster.
import math
import time

import fbdev
from gamekit import (W, H, Particles, Sparks, Floaters, clamp, mix, rnd, scale, text_center,
                     uniform, neon_text)

NAME = "FRUIT MUNCH"
TAG = "Pick fruit, feed the mouth"
ACCENT = 0x7CD84A
MUSIC = "orchard"    # the arcade plays this track (music.py) with it

GRASS, GRASS2 = 0xA6D86A, 0x9CD062     # the meadow's mown stripes
SHADOW = 0x7DAE4E
GT = 1320                               # the meadow's tile: twelve stripes, it repeats
ENTRY = H + 40                          # a tree's foot on the screen at distance 0
PICK_Y = 1150                           # fruit below this is behind the mouth's head
MX, MY = W // 2, 1268                   # the middle of the mouth
BODY_CY, BODY_R = 2380, 1215            # the head: the top of a big disc
EYES = ((205, 1160), (545, 1160))
EYE_R = 42
GRAV = 1900
BODY = 0x8E5BD8
BODY_OUT = 0x3A1E66
YUCK = 0x9CC83E
ROT = 0x6B4A22
MOLD = 0x8E9C7E
HEARTS, MAX_HEARTS = 3, 5
SLIME, SLIME_D, SLIME_L = 0xBCD43E, 0x748C1C, 0xE6F49A     # spittle: body, edge, shine
GOLD = 0xFFC830
WILD = 3            # wild shoots (in pairs) from which a tree bears no fruit
SHOOTS = 12         # at most
FIRE_T = 1.6        # seconds of fire after a chilli

# name: (radius, colour, points, semitones of its plop)
FRUITS = {
    "apple": (34, 0xE8352B, 10, 0),
    "pear": (34, 0xCBD84A, 15, -2),
    "cherry": (31, 0xC8142E, 10, 5),
    "orange": (35, 0xFF9A1C, 20, -3),
    "plum": (31, 0x7A3296, 15, 2),
    "lemon": (32, 0xFFE03A, 20, 3),
    "blueberry": (32, 0x3F5BD0, 10, 7),
    "raspberry": (30, 0xE8336E, 10, 6),
    "strawberry": (31, 0xF0283C, 15, 4),
}

# In the order they are planted: (name, fruit, shape, crown radius, leaves, fruit, seed)
TYPES = (
    ("APPLE TREE", "apple", "tree", 150, 0x4FAF3C, 9, 11),
    ("BLUEBERRY BUSH", "blueberry", "bush", 118, 0x3B8C4E, 6, 23),
    ("PEAR TREE", "pear", "tall", 132, 0x5DB548, 8, 37),
    ("CHERRY TREE", "cherry", "wide", 138, 0x48A53A, 11, 41),
    ("ORANGE TREE", "orange", "tree", 146, 0x2E8A3C, 8, 53),
    ("RASPBERRY BUSH", "raspberry", "bush", 124, 0x4C9E36, 7, 67),
    ("PLUM TREE", "plum", "tree", 150, 0x5A9A38, 8, 71),
    ("STRAWBERRY PATCH", "strawberry", "patch", 100, 0x5CB848, 5, 83),
    ("LEMON TREE", "lemon", "tall", 122, 0x6FC24A, 7, 97),
)
# shape: (stretch across, stretch up, lobes, crown centre to foot / radius, trunk)
SHAPES = {
    "tree": (1.0, 1.0, 7, 2.45, True),
    "tall": (0.85, 1.3, 8, 2.6, True),
    "wide": (1.35, 0.8, 9, 2.2, True),
    "bush": (1.45, 0.72, 8, 0.85, False),
    "patch": (1.9, 0.55, 10, 0.6, False),
}
MAX_TREES = 12
BARK = {"apple": 0xD07A2C, "pear": 0xB8743A, "cherry": 0xA0503E, "orange": 0xA8783E, "plum": 0x8E5E3E,
        "lemon": 0xC49A54}

_art = {}       # sprites, made once: the meadow, the trees, the fruit


class Rng:
    """A little random generator of its own: every tree comes out the same."""

    def __init__(self, seed):
        self.s = (seed * 2654435761) & 0x7FFFFFFF or 1

    def __call__(self):
        self.s = (self.s * 1103515245 + 12345) & 0x7FFFFFFF
        return self.s / 2147483648.0

    def u(self, a, b):
        return a + (b - a) * self()


def oval(fb, cx, cy, rx, top, bot, col, n=28, alpha=255):
    """A filled oval, its upper half `top` high and its lower `bot`: a fan of
    triangles from the middle."""
    px = cx + rx
    py = cy
    for i in range(1, n + 1):
        a = i * 6.2832 / n
        s = math.sin(a)
        x = cx + math.cos(a) * rx
        y = cy + s * (bot if s > 0 else top)
        fb.tri(cx, cy, px, py, x, y, col, alpha)
        px, py = x, y


def leaf(fb, x, y, ang, ln, wd, col, out):
    """A pointed leaf from (x, y) along `ang`, outlined."""
    ca, sa = math.cos(ang), math.sin(ang)
    for k, c in ((1.25, out), (1.0, col)):
        l2 = ln * (1 + (k - 1) * 0.35)
        w2 = wd * k
        bx, by = x - ca * (k - 1) * 6, y - sa * (k - 1) * 6
        mx, my = bx + ca * l2 * 0.45, by + sa * l2 * 0.45
        fb.quad(bx, by, mx - sa * w2, my + ca * w2, bx + ca * l2, by + sa * l2, mx + sa * w2, my - ca * w2, c)
    fb.line(x, y, x + ca * ln * 0.8, y + sa * ln * 0.8, scale(col, 0.7), 1.5)


def heart(fb, x, y, r, col, out=None):
    if out is not None:
        heart(fb, x, y + 1, r + 3, out)
    fb.disc(x - r * 0.48, y - r * 0.22, r * 0.56, col)
    fb.disc(x + r * 0.48, y - r * 0.22, r * 0.56, col)
    fb.tri(x - r * 1.0, y - r * 0.02, x + r * 1.0, y - r * 0.02, x, y + r * 0.98, col)


# ------------------------------------------------------------------ the art

def meadow():
    """The grass under the orchard: mown stripes, tufts, flowers, pebbles,
    the odd mushroom. It repeats every GT pixels, seamlessly."""
    g = _art.get("meadow")
    if g is not None:
        return g
    g = fbdev.FB(None, W, GT)
    for i in range(GT // 110):
        g.rect(0, i * 110, W, 110, GRASS if i % 2 else GRASS2)
    rng = Rng(5)

    def at(y, fn, *a):
        for yy in (y - GT, y, y + GT):
            if -40 < yy < GT + 40:
                fn(yy, *a)

    def tuft(y, x):
        for dx, h in ((-6, 10), (0, 17), (6, 12)):
            g.line(x + dx * 0.5, y, x + dx * 1.6, y - h, 0x6FA840, 2)

    def flower(y, x, petal):
        for i in range(5):
            a = i * 1.2566
            g.disc(x + math.cos(a) * 6, y + math.sin(a) * 6, 4.5, petal)
        g.disc(x, y, 3.5, 0xFFC830)

    def clover(y, x):
        for a in (0.0, 2.1, 4.2):
            g.disc(x + math.cos(a) * 5, y + math.sin(a) * 5, 5, 0x7DBA4A)

    def pebble(y, x, r):
        g.disc(x, y, r + 1.5, 0x6E7468)
        g.disc(x, y, r, 0xB8BCB0)
        g.disc(x - r * 0.3, y - r * 0.3, r * 0.4, 0xE0E2DA)

    def mushroom(y, x):
        g.rect(x - 7, y - 6, 14, 18, 0x8A8070)
        g.rect(x - 5, y - 6, 10, 16, 0xF4EEDC)
        oval(g, x, y - 6, 18, 17, 4, 0x7A1810, 20)
        oval(g, x, y - 7, 15, 14, 3, 0xE0302A, 20)
        for dx, dy in ((-7, -12), (5, -16), (1, -9), (10, -9)):
            g.disc(x + dx, y + dy, 2.5, 0xFFFFFF)

    for _ in range(70):
        at(int(rng.u(0, GT)), tuft, int(rng.u(10, W - 10)))
    for _ in range(40):
        at(int(rng.u(0, GT)), clover, int(rng.u(10, W - 10)))
    for i in range(30):
        at(int(rng.u(0, GT)), flower, int(rng.u(14, W - 14)), (0xFFFFFF, 0xFFE860, 0xF4B8E8)[i % 3])
    for _ in range(9):
        at(int(rng.u(0, GT)), pebble, int(rng.u(14, W - 14)), rng.u(4, 8))
    for _ in range(3):
        at(int(rng.u(0, GT)), mushroom, int(rng.u(30, W - 30)))
    _art["meadow"] = g
    return g


class TreeType:
    """One kind of tree or bush: its sprite, where its foot is in it, and
    the places its fruit hang (from the foot)."""

    def __init__(self, i):
        name, fruit, shape, R, col, nfruit, seed = TYPES[i]
        sx, sy, nl, foot, trunk = SHAPES[shape]
        rng = Rng(seed)
        self.name = name
        self.fruit = fruit
        fr = FRUITS[fruit][0]
        fd = R * foot                   # crown centre to foot
        lobes = [(0.0, 0.0, R * 0.9)]
        for k in range(nl):
            a = k * 6.2832 / nl + rng.u(-0.25, 0.25)
            d = R * rng.u(0.55, 0.72)
            r = R * rng.u(0.5, 0.68)
            x = math.cos(a) * d * sx
            y = math.sin(a) * d * sy
            if not trunk:
                y = min(y, fd - r * 0.75)       # a bush sits on the ground
            lobes.append((x, y, r))
        for k in range(nl // 2):
            a = rng.u(0, 6.2832)
            lobes.append((math.cos(a) * R * 0.3 * sx, math.sin(a) * R * 0.3 * sy, R * 0.55))
        # the sprite: the crown with room around, the foot and its shadow
        x0 = min(x - r for x, y, r in lobes) - 12
        x1 = max(x + r for x, y, r in lobes) + 12
        y0 = min(y - r for x, y, r in lobes) - 12
        sw = int(x1 - x0) + 2
        sh = int(fd + 40 - y0)
        ox, oy = -x0, -y0               # the crown's centre in the sprite
        self.foot = (int(ox), int(oy + fd))
        self.top = int(fd - y0)         # foot to the top of the sprite
        self.crown = (fd - (min(y - r for x, y, r in lobes)), fd - max(y + r for x, y, r in lobes))
        self.half = max(-x0, x1)        # the crown's half width
        self.fd = fd                    # foot to the crown's centre
        self.rx = max(max(x + r for x, y, r in lobes), -min(x - r for x, y, r in lobes))
        self.ry0 = -min(y - r for x, y, r in lobes)     # up from the centre
        self.ry1 = max(y + r for x, y, r in lobes)      # down
        self.leaf = col
        fb = fbdev.FB(None, sw, sh)
        fb.fill(0)
        fx, fy = self.foot
        oval(fb, fx, fy, (x1 - x0) * 0.33 if trunk else (x1 - x0) * 0.45, 22, 22, SHADOW)
        if trunk:
            tb, tt = R * 0.24, R * 0.13         # the trunk's half widths, foot and top
            bark = BARK.get(fruit, 0xD07A2C)
            for k, c in ((7, 0x4A2410), (0, bark)):
                fb.quad(fx - tb - k, fy + k * 0.4, fx + tb + k, fy + k * 0.4, ox + tt + k, oy, ox - tt - k, oy, c)
            fb.quad(fx + tb * 0.2, fy, fx + tb, fy, ox + tt, oy, ox + tt * 0.2, oy, scale(bark, 0.78))
            for k, c in ((5, 0x4A2410), (0, bark)):
                fb.tri(fx - tb - 26 - k, fy + 4 + k * 0.3, fx - tb + 6, fy - 40 - k, fx - tb + 8, fy + 2 + k * 0.3, c)
                fb.tri(fx + tb + 24 + k, fy + 4 + k * 0.3, fx + tb - 6, fy - 36 - k, fx + tb - 8, fy + 2 + k * 0.3, c)
            for _ in range(9):
                bx = rng.u(-0.6, 0.6)
                by = rng.u(0.25, 0.95)
                x = fx + (ox - fx) * (1 - by) + bx * (tb * by + tt * (1 - by))
                y = fy + (oy - fy) * (1 - by)
                fb.line(x, y, x + rng.u(-3, 3), y - rng.u(16, 34), 0x8A4A1A, 2)
        else:
            for k in range(5):
                x = fx + (k - 2) * R * 0.35
                fb.line(x, fy + 4, ox + (k - 2) * R * 0.2, fy - R * 0.4, 0x3A6A20, 5)
        out = mix(scale(col, 0.4), 0x102808, 0.5)
        dark = scale(col, 0.82)
        light = mix(col, 0xFFFF90, 0.14)
        for x, y, r in sorted(lobes, key=lambda l: l[1]):
            x += ox
            y += oy
            fb.disc(x, y, r + 5, out)
            fb.disc(x, y, r, dark)
            fb.disc(x - r * 0.14, y - r * 0.18, r * 0.8, col)
            fb.disc(x - r * 0.3, y - r * 0.36, r * 0.36, light, 150)

        def inside(px, py):
            for x, y, r in lobes:
                if (px - x) ** 2 + (py - y) ** 2 < (r - 4) ** 2:
                    return True
            return False

        # crayon strokes across the leaves, as drawn by hand
        hatch = (mix(col, 0xFFFFFF, 0.28), scale(col, 0.66), mix(col, 0xE0FF60, 0.3))
        for k in range(int(len(lobes) * 30)):
            x, y, r = lobes[int(rng() * len(lobes))]
            a = rng.u(0, 6.2832)
            d = r * math.sqrt(rng()) * 0.9
            px, py = x + math.cos(a) * d, y + math.sin(a) * d
            ang = -0.55 + rng.u(-0.3, 0.3)
            ln = rng.u(14, 34)
            qx, qy = px + math.cos(ang) * ln, py + math.sin(ang) * ln
            if inside(px, py) and inside(qx, qy):
                fb.line(px + ox, py + oy, qx + ox, qy + oy, hatch[k % 3], rng.u(2, 3.5), int(rng.u(60, 110)))
        # where the fruit hang, from the foot
        slots = []
        tries = 0
        gap = 2 * fr + 18
        while len(slots) < nfruit and tries < 3000:
            tries += 1
            if tries % 1000 == 0:
                gap -= 6                # crowded: closer together
            x, y, r = lobes[int(rng() * len(lobes))]
            a = rng.u(0, 6.2832)
            d = (r - fr * 0.4) * math.sqrt(rng())
            px, py = x + math.cos(a) * d, y + math.sin(a) * d
            ok = True
            for qx, qy in slots:
                if (px - qx) ** 2 + (py - fd - qy) ** 2 < gap * gap:
                    ok = False
                    break
            if ok:
                slots.append((px, py - fd))
        self.slots = slots
        self.sprite = fb


def tree_type(i):
    key = ("type", i)
    t = _art.get(key)
    if t is None:
        t = _art[key] = TreeType(i)
    return t


# the bodies of the fruit: discs (x, y, r) in units of the radius
BLOBS = {
    "apple": ((-0.3, 0.06, 0.72), (0.3, 0.06, 0.72), (0.0, 0.2, 0.78)),
    "pear": ((0.0, 0.42, 0.66), (0.0, 0.12, 0.56), (0.02, -0.18, 0.42), (0.04, -0.44, 0.32)),
    "cherry": ((-0.42, 0.32, 0.52), (0.44, 0.4, 0.52)),
    "orange": ((0.0, 0.06, 0.9),),
    "plum": ((-0.12, 0.0, 0.8), (0.12, 0.08, 0.8)),
    "lemon": ((-0.86, 0.06, 0.26), (-0.44, 0.06, 0.6), (0.0, 0.06, 0.74), (0.44, 0.06, 0.6), (0.86, 0.06, 0.26)),
    "blueberry": ((-0.46, -0.2, 0.42), (0.44, -0.24, 0.42), (0.0, 0.08, 0.44), (-0.32, 0.5, 0.42), (0.36, 0.46, 0.42)),
    "raspberry": ((-0.38, -0.3, 0.28), (0.0, -0.36, 0.28), (0.38, -0.3, 0.28),
                  (-0.54, 0.02, 0.28), (-0.18, 0.0, 0.28), (0.18, 0.0, 0.28), (0.54, 0.02, 0.28),
                  (-0.38, 0.34, 0.28), (0.0, 0.36, 0.28), (0.38, 0.34, 0.28), (-0.16, 0.64, 0.26), (0.16, 0.64, 0.26)),
    "strawberry": ((-0.32, -0.3, 0.48), (0.32, -0.3, 0.48), (0.0, -0.08, 0.62), (0.0, 0.3, 0.5),
                   (0.0, 0.58, 0.32), (0.0, 0.78, 0.16)),
}


def fruit_sprite(kind, state):
    """A fruit, fresh (0), rotten (1), mouldy (2) or golden (3), on black:
    (sprite, half its size)."""
    key = (kind, state)
    s = _art.get(key)
    if s is not None:
        return s
    r, col, _, _ = FRUITS[kind]
    S = 2 * r + 34
    c = S // 2
    fb = fbdev.FB(None, S, S)
    fb.fill(0)
    rng = Rng(len(kind) * 31 + state)
    if state == 1:
        col = mix(col, ROT, 0.55)
    elif state == 2:
        col = mix(col, MOLD, 0.66)
    elif state == 3:
        col = mix(col, GOLD, 0.75)
    green = (0x3FA03A, 0x7A7A2A, 0x8A9A7A, 0xC8B030)[state]
    gout = scale(green, 0.4)
    stem = 0x6A3A14
    out = mix(scale(col, 0.35), 0x200808, 0.4)
    blobs = [(c + dx * r, c + dy * r, rr * r) for dx, dy, rr in BLOBS[kind]]
    # what is behind the body: stems
    if kind == "cherry":
        for x, y, rr in blobs:
            fb.line(x, y - rr * 0.8, c + 2, c - r * 0.95, 0x3A2410, 5)
            fb.line(x, y - rr * 0.8, c + 2, c - r * 0.95, 0x7A5A20, 3)
    for x, y, rr in blobs:
        fb.disc(x, y, rr + 3, out)
    dark = scale(col, 0.78)
    for x, y, rr in blobs:
        fb.disc(x, y, rr, dark)
    for x, y, rr in blobs:
        fb.disc(x - rr * 0.1, y - rr * 0.14, rr * 0.82, col)
    # the look of each fruit
    if kind == "orange":
        for _ in range(22):
            a = rng.u(0, 6.2832)
            d = r * 0.8 * math.sqrt(rng())
            fb.disc(c + math.cos(a) * d, c + 2 + math.sin(a) * d, 1.6, scale(col, 0.8))
    elif kind == "plum":
        fb.line(c + 2, c - r * 0.7, c - 4, c + r * 0.6, scale(col, 0.6), 2, 120)
        fb.disc(c + r * 0.25, c + r * 0.2, r * 0.45, 0xB0C0FF, 40)
    elif kind == "pear":
        fb.disc(c + r * 0.25, c + r * 0.45, r * 0.3, 0xFF8A40, 50 if state == 0 else 0)
    elif kind == "blueberry":
        for x, y, rr in blobs:
            fb.disc(x + rr * 0.1, y - rr * 0.4, rr * 0.28, scale(col, 0.45))
            fb.disc(x + rr * 0.1, y - rr * 0.4, rr * 0.14, scale(col, 0.75))
            fb.disc(x - rr * 0.38, y - rr * 0.2, rr * 0.2, 0xC8D8FF, 100)
    elif kind == "raspberry":
        for x, y, rr in blobs:
            fb.disc(x - rr * 0.3, y - rr * 0.3, rr * 0.28, 0xFFFFFF, 110 if state == 0 else 50)
    elif kind == "strawberry":
        for x, y, rr in blobs[2:5]:
            for k in range(3):
                a = k * 2.1 + rr
                fb.disc(x + math.cos(a) * rr * 0.6, y + math.sin(a) * rr * 0.5, 1.8, 0xFFE890)
    if kind not in ("blueberry", "raspberry"):
        # a shine, top left
        x, y, rr = blobs[0] if kind in ("lemon", "pear") else max(blobs, key=lambda b: b[2])
        if kind == "lemon":
            x, y, rr = blobs[2]
        fb.disc(x - rr * 0.38, y - rr * 0.36, rr * 0.22, 0xFFFFFF, 170 if state in (0, 3) else 70)
    # what is on top: stem, leaves, the calyx
    top = min(y - rr for x, y, rr in blobs)
    if kind in ("apple", "pear", "plum", "orange", "lemon"):
        tx, ty = c, top + 6
        fb.line(tx, ty, tx + 4, ty - r * 0.42, 0x2A1408, 6)
        fb.line(tx, ty, tx + 4, ty - r * 0.42, stem, 3.5)
        leaf(fb, tx + 4, ty - r * 0.3, -0.5, r * 0.62, r * 0.18, green, gout)
    elif kind == "cherry":
        leaf(fb, c + 2, c - r * 0.95, -0.4, r * 0.7, r * 0.2, green, gout)
    elif kind in ("raspberry", "strawberry"):
        for a in (-2.6, -1.9, -1.25, -0.55):
            leaf(fb, c, top + 6, a, r * 0.5, r * 0.15, green, gout)
    # rot and mould
    if state == 1:
        for _ in range(5):
            x, y, rr = blobs[int(rng() * len(blobs))]
            a = rng.u(0, 6.2832)
            d = rr * 0.6 * math.sqrt(rng())
            sr = r * rng.u(0.1, 0.22)
            fb.disc(x + math.cos(a) * d, y + math.sin(a) * d, sr, 0x3A2410)
            fb.disc(x + math.cos(a) * d - 1, y + math.sin(a) * d - 1, sr * 0.6, 0x5A3A18)
        if kind in ("apple", "pear", "plum", "orange"):
            # and a worm looks out
            x, y = c + r * 0.35, c + r * 0.1
            fb.disc(x, y, 6, 0x1A0E04)
            for k, (dx, dy) in enumerate(((4, -5), (9, -11), (12, -18))):
                fb.disc(x + dx, y + dy, 6.5, 0x7A3A40)
                fb.disc(x + dx, y + dy, 5, 0xF0A0A8)
            fb.disc(x + 13, y - 20, 1.5, 0x101010)
    elif state == 2:
        for _ in range(4):
            x, y, rr = blobs[int(rng() * len(blobs))]
            a = rng.u(0, 6.2832)
            d = rr * 0.5 * math.sqrt(rng())
            fb.disc(x + math.cos(a) * d, y + math.sin(a) * d, r * rng.u(0.18, 0.3), 0x5E8A6E, 180)
        for _ in range(70):
            x, y, rr = blobs[int(rng() * len(blobs))]
            a = rng.u(0, 6.2832)
            d = rr * rng.u(0.3, 1.08)
            fb.disc(x + math.cos(a) * d, y + math.sin(a) * d, rng.u(1.5, 4), 0xE8F2DC, int(rng.u(120, 230)))
    elif state == 3:
        for x, y, rr in blobs[:2]:
            fb.line(x - rr * 0.5, y, x + rr * 0.5, y, 0xFFFFE0, 2)
            fb.line(x, y - rr * 0.5, x, y + rr * 0.5, 0xFFFFE0, 2)
    s = (fb, c)
    _art[key] = s
    return s


def chilli_sprite():
    """A red chilli on its green cap, hanging."""
    s = _art.get("chilli")
    if s is not None:
        return s
    S, c = 96, 48
    fb = fbdev.FB(None, S, S)
    fb.fill(0)
    pts = [(c - 4 + 12 * math.sin(k * 0.45), c - 20 + k * 7, 15 - k * 1.5) for k in range(8)]
    for x, y, r in pts:
        fb.disc(x, y, r + 3, 0x3A0606)
    for x, y, r in pts:
        fb.disc(x, y, r, 0xD8201A)
    for x, y, r in pts:
        fb.disc(x - r * 0.35, y - r * 0.2, r * 0.4, 0xFF6A50)
    fb.line(c - 4, c - 26, c + 6, c - 44, 0x1E4A12, 9)
    fb.line(c - 4, c - 26, c + 6, c - 44, 0x4FA03A, 5)
    fb.disc(c - 4, c - 24, 13, 0x1E4A12)
    fb.disc(c - 4, c - 24, 10, 0x4FA03A)
    s = (fb, c)
    _art["chilli"] = s
    return s


def shears(fb, x, y, ang, op, size=60):
    """Garden shears: the pivot at (x, y), the blades along `ang`, open by `op`."""
    for s in (-1, 1):
        b = ang + s * op + math.pi
        hx, hy = x + math.cos(b) * size * 0.95, y + math.sin(b) * size * 0.95
        fb.line(x, y, hx, hy, 0x3A0808, size * 0.3)
        fb.line(x, y, hx, hy, 0xE03A30, size * 0.18)
        fb.disc(hx, hy, size * 0.16, 0x3A0808)
        fb.disc(hx, hy, size * 0.11, 0xFF6A50)
    for s in (-1, 1):
        a = ang + s * op
        ca, sa = math.cos(a), math.sin(a)
        px, py = -sa, ca
        tx, ty = x + ca * size, y + sa * size
        w = size * 0.16
        fb.quad(x + px * (w + 3) - ca * 3, y + py * (w + 3) - sa * 3, tx + px * 3 + ca * 4, ty + py * 3 + sa * 4,
                tx - px * 3 + ca * 4, ty - py * 3 + sa * 4, x - px * (w + 3) - ca * 3, y - py * (w + 3) - sa * 3,
                0x2A2A34)
        fb.quad(x + px * w, y + py * w, tx + px, ty + py, tx - px, ty - py, x - px * w, y - py * w, 0xC8D0DC)
        fb.line(x + ca * 8 + px * w * 0.4, y + sa * 8 + py * w * 0.4, tx - ca * 6, ty - sa * 6, 0xFFFFFF, 2)
    fb.disc(x, y, size * 0.13, 0x2A2A34)
    fb.disc(x, y, size * 0.09, 0xFFD040)


def splat_sprite(r, seed):
    """Spittle on the glass: a lumpy blob with splashes around it and bits
    of rotten fruit in it, on black: (sprite, its middle)."""
    c = int(r * 2.1) + 4
    fb = fbdev.FB(None, 2 * c, 2 * c)
    fb.fill(0)
    x = y0 = c
    lobes = []
    for k in range(6):
        ang = seed * 0.37 + k * 1.047 + ((seed >> k) & 3) * 0.2
        d = r * (0.45 + 0.12 * ((seed >> (k + 2)) & 3))
        lobes.append((x + math.cos(ang) * d, y0 + math.sin(ang) * d, r * (0.42 + 0.08 * (k % 3))))
    for k in range(7):
        # splashes: a streak out and a drop at its end
        ang = seed * 0.91 + k * 0.9
        d = r * (1.4 + 0.5 * ((seed >> k) & 1))
        ex, ey = x + math.cos(ang) * d, y0 + math.sin(ang) * d
        fb.line(x + math.cos(ang) * r * 0.6, y0 + math.sin(ang) * r * 0.6, ex, ey, SLIME, max(2, r * 0.1))
        fb.disc(ex, ey, r * (0.1 + 0.04 * (k % 3)), SLIME_D)
    for lx, ly, lr in lobes:
        fb.disc(lx, ly, lr + 3, SLIME_D)
    fb.disc(x, y0, r * 0.75 + 3, SLIME_D)
    for lx, ly, lr in lobes:
        fb.disc(lx, ly, lr, SLIME)
    fb.disc(x, y0, r * 0.75, SLIME)
    fb.disc(x + r * 0.3, y0 + r * 0.2, r * 0.17, ROT)
    fb.disc(x - r * 0.3, y0 + r * 0.3, r * 0.1, 0x4A3012)
    fb.disc(x + r * 0.05, y0 - r * 0.1, r * 0.08, ROT)
    fb.disc(x - r * 0.3, y0 - r * 0.3, r * 0.26, SLIME_L)
    fb.disc(x + r * 0.22, y0 - r * 0.38, r * 0.1, 0xFFFFFF)
    fb.disc(x - r * 0.05, y0 + r * 0.42, r * 0.12, SLIME_L, 200)
    return fb, c


def seg_dist(px, py, ax, ay, bx, by):
    """How far (px, py) is from the line from a to b."""
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    t = 0.0 if l2 == 0 else clamp(((px - ax) * dx + (py - ay) * dy) / l2, 0.0, 1.0)
    x, y = ax + dx * t - px, ay + dy * t - py
    return math.sqrt(x * x + y * y)


def crosses(ax, ay, bx, by, cx, cy, dx, dy):
    """Whether the lines a-b and c-d cross."""
    d1 = (dx - cx) * (ay - cy) - (dy - cy) * (ax - cx)
    d2 = (dx - cx) * (by - cy) - (dy - cy) * (bx - cx)
    d3 = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
    d4 = (bx - ax) * (dy - ay) - (by - ay) * (dx - ax)
    return (d1 > 0) != (d2 > 0) and (d3 > 0) != (d4 > 0)


# ------------------------------------------------------------------ the game

class Texts(Floaters):
    """Rising text with a dark edge, to be read on the grass."""

    def draw(self, fb, ox=0, oy=0):
        for x, y, text, col, sc, life, ml in self.t:
            f = min(1.0, life / ml * 2)
            w = len(text) * 8 * sc
            x0 = int(x - w / 2) + ox
            x0 = max(8, min(W - 8 - w, x0))
            y0 = int(y) + oy
            d = max(2, sc // 2 + 1)
            fb.text(text, x0 + d, y0 + d, scale(0x10300A, f), sc)
            fb.text(text, x0, y0, scale(col, 0.3 + 0.7 * f), sc)


class Tree:
    """A tree of the orchard: its kind, where it stands, its fruit (a state
    per place: -1 none, 0 fresh, 1 rotten, 2 mouldy, 3 golden, 4 a chilli),
    and how overgrown it is: g, two wild shoots a step, some maybe cut."""

    def __init__(self, ti, d, side):
        self.ti = ti
        self.kind = tree_type(ti)
        k = self.kind
        self.d = d                      # how far down the orchard it stands
        lo = min(x for x, y in k.slots)
        hi = max(x for x, y in k.slots)
        reach = min(170, W / 2 - k.half + 40)
        self.x = clamp(W / 2 + side * max(0, reach) + uniform(-20, 20), 52 - lo, W - 52 - hi)
        self.fruit = [-1] * len(k.slots)
        self.mold = [0.0] * len(k.slots)   # a mouldy one: seconds since it was seen, or 0
        self.shake = 0.0
        self.ph = rnd() * 6.28
        self.fresh = 0                  # fresh fruit eaten from it this round
        self.g = 0
        self.cut = [False] * SHOOTS
        rng = Rng(ti * 977 + int(d) + 5)
        # the shoots: around the top of the crown, (angle, length, bend)
        self.shoots = [(-1.5708 + (((j * 0.618034) % 1.0) - 0.5) * 3.3, rng.u(0.8, 1.25), rng.u(-0.6, 0.6))
                       for j in range(SHOOTS)]
        self.shears = False             # the shears hang in it
        self.slime = []                 # spittle stuck to it: [x, y, r, drip], from the foot

    def wild(self):
        """The shoots grown and not cut."""
        return [j for j in range(min(SHOOTS, 2 * self.g)) if not self.cut[j]]

    def level(self):
        return (len(self.wild()) + 1) // 2


class Game:
    def __init__(self, fb, kit):
        self.fb = fb
        self.kit = kit
        meadow()
        chilli_sprite()
        for i in range(len(TYPES)):
            tree_type(i)
            fr = TYPES[i][1]
            for st in (0, 1, 2, 3):
                fruit_sprite(fr, st)
        self.reset()

    def reset(self):
        self.score = 0
        self.over = False
        self.ending = 0.0           # hearts gone: the spores settle, then over
        self.hearts = HEARTS
        self.t = 0.0
        self.round = 0
        self.mode = "grow"          # "grow": a round for fruit, "prune": for cutting
        self.trees = []
        self.planted = 0
        self.ground = 0.0
        self.streak = 0
        self.falling = []           # picked: [x0, y0, tx, T, t, fruit, state, tree]
        self.flyers = []            # knocked off: [x, y, vx, vy, fruit, spin]
        self.gobs = []              # spittle in flight: [x, y, vx, vy, tree, slot, r, age, stop_y]
        self.splats = []            # spittle on the glass: [x, y, drip y, r, life, max, seed]
        self.debris = []            # cut shoots: [x, y, vx, vy, angle, spin, length, colour]
        self.crows = []             # [x, y, vx, vy, state, tree, slot, fruit, fruit state, age]
        self.crow_t = 10.0
        self.parts = Particles(360)
        self.parts.gravity = 900
        self.parts.drag = 1.4
        self.smoke = Particles(140)     # spores, stink, smoke, steam: they rise
        self.smoke.gravity = -90
        self.smoke.drag = 1.2
        self.flames = Particles(240)
        self.flames.gravity = -300
        self.flames.drag = 0.5
        self.sparks = Sparks(400)
        self.sparks.gravity = 600
        self.text = Texts()
        self.mood = None            # None, chew, yuck, hawk, spit, sad, fire, burp
        self.mood_t = 0.0
        self.mouth = 0.15           # how open, 0..1
        self.blink = 2.5
        self.drool = [20.0, 44.0]   # the drool at the corners of the mouth
        self.fire = 0.0
        self.burp = 0.0
        self.has_shears = False
        self.grabbed = None         # the shears on their way to the corner: [x, y, t]
        self.snip = 0.0
        self.finger = None          # where a finger is, for the shears in its hand
        self.prev = None
        self.seen = []              # recent landings: (x, y, ticks), against double taps
        self.taps = []
        self.start_round(True)

    # ------------------------------------------------------------ rounds
    def plant(self):
        if len(self.trees) >= MAX_TREES:
            return None
        if self.planted < len(TYPES):
            ti = self.planted
        else:
            ti = int(rnd() * len(TYPES))
        self.planted += 1
        side = 1 if len(self.trees) % 2 else -1
        if self.trees:
            last = self.trees[-1]
            k = tree_type(ti)
            # the next stands so far below that the crowns do not overlap
            d = last.d + max(300, k.crown[0] - last.kind.crown[1] + 40)
        else:
            d = 0
        t = Tree(ti, d, side)
        self.trees.append(t)
        return t

    def start_round(self, age):
        """A round for fruit. What was left ages (not after pruning), and
        fruit grows on the trees that are not too wild."""
        self.mode = "grow"
        self.round += 1
        new = None
        if self.round == 1:
            for _ in range(4):
                self.plant()
        else:
            new = self.plant()
        grow = min(0.92, 0.72 + 0.04 * (self.round - 1))
        gold = 0.05 if self.round > 1 else 0.0
        empty = []
        for tr in self.trees:
            f = tr.fruit
            tame = tr.level() < WILD
            for i in range(len(f)):
                st = f[i]
                if age and st in (0, 3):
                    f[i] = 1
                elif age and st == 1:
                    f[i] = 2
                    tr.mold[i] = 0.0
                elif age and st in (2, 4):
                    f[i] = -1
                elif st == -1 and tame:
                    if rnd() < grow or tr is new:
                        f[i] = 3 if rnd() < gold else 0
                    else:
                        empty.append((tr, i))
            tr.fresh = 0
            tr.slime = []
        if self.round >= 3 and empty and rnd() < 0.65:
            tr, i = empty[int(rnd() * len(empty))]
            tr.fruit[i] = 4
        # the shears hang in a tree once the trees grow wild, until taken
        if not self.has_shears and not any(t.shears for t in self.trees):
            grown = [t for t in self.trees if t.level() >= 2]
            if grown:
                max(grown, key=lambda t: t.level() + rnd()).shears = True
        self.speed = min(250.0, 105.0 + 14.0 * (self.round - 1))
        self.start_pass()
        self.banner_title = "ROUND %d" % self.round
        self.banner_sub = ("NEW: " + new.kind.name) if new else "%d TREES" % len(self.trees)
        self.hint = None
        if self.round == 1:
            self.hint = ("TAP THE FRUIT", "")
        elif any(t.level() >= WILD for t in self.trees):
            self.hint = ("WILD TREES GIVE NO FRUIT", "" if self.has_shears else "FIND THE SHEARS IN A TREE!")
        elif any(t.shears for t in self.trees):
            self.hint = ("THE TREES ARE GROWING WILD", "FIND THE SHEARS IN A TREE!")
        if self.round > 1:
            self.kit.fx("bip", 0.5, 7)

    def start_prune(self):
        self.mode = "prune"
        self.has_shears = False
        for tr in self.trees:
            tr.slime = []
        self.speed = min(200.0, 95.0 + 10.0 * (self.round - 1))
        self.start_pass()
        self.banner_title = "PRUNING"
        self.banner_sub = "SWIPE THROUGH THE WILD SHOOTS"
        self.hint = ("TREES IN SHAPE GIVE FRUIT", "")
        self.kit.fx("snip", 0.6)

    def start_pass(self):
        first = self.trees[0]
        self.s = -(first.kind.top - 40) - self.speed * 1.6
        self.end = self.trees[-1].d + ENTRY + 60
        self.banner = 2.8
        self.crow_t = uniform(7, 12)

    def end_round(self):
        if self.mode == "prune":
            wild = sum(1 for t in self.trees if t.level() > 0)
            if wild == 0:
                self.cheer("ALL IN SHAPE!", 300)
            else:
                self.text.add(W / 2, 300, "%d STILL WILD" % wild, 0xFFC080, 4, 2.4)
            self.start_round(False)
            return
        left = 0
        for tr in self.trees:
            for st in tr.fruit:
                if st >= 0:
                    left += 1
        if left == 0:
            self.cheer("PERFECT!", 500 * self.round)
        for tr in self.trees:
            tr.g = min(SHOOTS // 2, tr.g + 1)
        if self.has_shears:
            self.start_prune()
        else:
            self.start_round(True)

    def cheer(self, what, bonus):
        self.score += bonus
        self.text.add(W / 2, 260, what, 0xFFE040, 6 if len(what) < 10 else 5, 2.6)
        if self.hearts < MAX_HEARTS:
            self.hearts += 1
            self.text.add(W / 2, 350, "+1 HEART", 0xFF7090, 4, 2.6)
        self.kit.fx("clear", 0.6)
        for i in range(6):
            self.sparks.burst(uniform(120, W - 120), uniform(300, 800), (0xFFE040, 0xFF7090, 0x7CD84A)[i % 3],
                              60, 600, 1.2)

    # ------------------------------------------------------------ where things are
    def foot(self, tr):
        return ENTRY + tr.d - self.s

    def pos(self, tr, i):
        """Where a tree's fruit is on the screen."""
        sx, sy = tr.kind.slots[i]
        x = tr.x + sx + math.sin(self.t * 1.7 + i * 1.3 + tr.ph) * 3
        if tr.shake > 0:
            x += math.sin(tr.shake * 60) * tr.shake * 24
        return x, self.foot(tr) + sy

    def visible(self):
        out = []
        for tr in self.trees:
            fy = self.foot(tr)
            if fy - tr.kind.top - 140 < H and fy > -60:
                out.append(tr)
        return out

    def shoot(self, tr, j):
        """A wild shoot on the screen: its base, middle and tip."""
        k = tr.kind
        a, lf, bend = tr.shoots[j]
        ca, sa = math.cos(a), math.sin(a)
        fy = self.foot(tr)
        bx = tr.x + ca * k.rx * 0.78
        by = fy - k.fd + sa * (k.ry0 if sa < 0 else k.ry1) * 0.78
        L = (46 + 20 * tr.g) * lf
        mx = bx + ca * L * 0.5 - sa * bend * L * 0.25
        my = by + sa * L * 0.5 + ca * bend * L * 0.25
        return bx, by, mx, my, bx + ca * L, by + sa * L - L * 0.18

    def shears_at(self, tr):
        """The shears in a tree: where they hang from, and their pivot."""
        k = tr.kind
        side = 1 if tr.x < W / 2 else -1
        hx = tr.x + side * k.rx * 0.42
        hy = self.foot(tr) - k.fd + k.ry1 * 0.62
        sw = math.sin(self.t * 2.3 + tr.ph) * 0.35
        return hx, hy, hx + math.sin(sw) * 66, hy + math.cos(sw) * 66, sw

    # ------------------------------------------------------------ input
    def tap(self, x, y):
        """A tap the shell saw (a finger down and up again). The landing of
        the same finger may have counted already."""
        now = time.ticks_ms()
        for sx, sy, at in self.seen:
            if abs(sx - x) < 60 and abs(sy - y) < 60 and time.ticks_diff(now, at) < 900:
                return
        self.taps.append((x, y))

    def take_input(self, touch):
        now = time.ticks_ms()
        landed = touch.landed
        if landed:
            for x, y, at in landed:
                if time.ticks_diff(now, at) < 200:
                    self.taps.append((x, y))
                    self.seen.append((x, y, at))
            touch.landed = []
        if len(self.seen) > 6:
            self.seen = self.seen[-6:]
        if touch.down:
            x, y = touch.x, touch.y
            if self.prev is not None:
                px, py = self.prev
                if abs(x - px) + abs(y - py) > 5:
                    self.swipe(px, py, x, y)
            self.prev = (x, y)
            self.finger = (x, y)
        else:
            self.prev = None
            self.finger = None
        taps = self.taps
        self.taps = []
        for x, y in taps:
            self.pick(x, y)

    def swipe(self, x0, y0, x1, y1):
        """A finger on the move: it wipes spittle off the glass, and with the
        shears it cuts the shoots it crosses."""
        keep = []
        for q in self.splats:
            if seg_dist(q[0], q[1], x0, y0, x1, y1) < q[3] + 18:
                self.wipe(q, x1 - x0, y1 - y0)
            else:
                keep.append(q)
        self.splats = keep
        if self.mode != "prune":
            return
        for tr in self.visible():
            for j in tr.wild():
                bx, by, mx, my, tx, ty = self.shoot(tr, j)
                if (crosses(x0, y0, x1, y1, bx, by, mx, my) or crosses(x0, y0, x1, y1, mx, my, tx, ty)
                        or seg_dist(x1, y1, mx, my, tx, ty) < 22):
                    self.cut(tr, j)

    def pick(self, x, y):
        if x > W - 130 and y < 130:
            return
        for c in self.crows:
            if c[4] != 2 and (c[0] - x) ** 2 + (c[1] - y) ** 2 < 85 * 85:
                self.shoo(c)
                return
        vis = self.visible()
        for tr in vis:
            if tr.shears:
                hx, hy, sx, sy, sw = self.shears_at(tr)
                if (sx - x) ** 2 + (sy - y + 20) ** 2 < 90 * 90:
                    self.grab(tr, sx, sy)
                    return
        if y > PICK_Y + 30:
            return
        if self.mode == "prune":
            best = None
            bd = 46
            for tr in vis:
                for j in tr.wild():
                    bx, by, mx, my, tx, ty = self.shoot(tr, j)
                    d = min(seg_dist(x, y, bx, by, mx, my), seg_dist(x, y, mx, my, tx, ty))
                    if d < bd:
                        best, bd = (tr, j), d
            if best is not None:
                self.cut(*best)
                return
        best = None
        bd = 0
        for tr in vis:
            r = FRUITS[tr.kind.fruit][0] + 36
            for i, st in enumerate(tr.fruit):
                if st < 0:
                    continue
                fx, fy = self.pos(tr, i)
                if fy > PICK_Y:
                    continue
                d = (fx - x) ** 2 + (fy - y) ** 2
                if d < r * r and (best is None or d < bd):
                    best = (tr, i, fx, fy)
                    bd = d
        if best is None:
            # leaves rustle where the finger hit a crown
            for tr in vis:
                fy = self.foot(tr)
                if abs(x - tr.x) < tr.kind.half and fy - tr.kind.crown[0] < y < fy - tr.kind.crown[1]:
                    for _ in range(4):
                        self.parts.add(x, y, uniform(-160, 160), uniform(-220, 0), 0.9, tr.kind.leaf, 7,
                                       Particles.SHARD, uniform(-8, 8))
                    tr.shake = max(tr.shake, 0.12)
                    break
            return
        tr, i, fx, fy = best
        st = tr.fruit[i]
        if st == 2:
            self.text.add(fx, fy - 50, "EWW!", 0xC8D8B0, 3, 0.7)
            tr.shake = max(tr.shake, 0.15)
            return
        tr.fruit[i] = -1
        tr.shake = 0.22
        self.drop(fx, fy, tr.kind.fruit, st, tr, -260.0)
        self.kit.fx("plop", 0.55, FRUITS[tr.kind.fruit][3])
        self.kit.buzz.pulse(10, 0.35)
        for _ in range(3):
            self.parts.add(fx, fy - 20, uniform(-120, 120), uniform(-200, -40), 0.8, tr.kind.leaf, 6,
                           Particles.SHARD, uniform(-8, 8))

    def drop(self, x, y, fruit, st, tr, v0):
        """A fruit falls: a hop (v0 up), then down into the mouth."""
        tx = clamp(x, MX - 130, MX + 130)
        dy = MY - y
        T = (-v0 + math.sqrt(v0 * v0 + 2 * GRAV * max(1.0, dy))) / GRAV
        self.falling.append([x, y, tx, T, 0.0, fruit, st, tr, v0])

    def fall_at(self, f):
        ft = f[4]
        return f[0] + (f[2] - f[0]) * (ft / f[3]), f[1] + f[8] * ft + 0.5 * GRAV * ft * ft

    # ------------------------------------------------------------ the shears
    def grab(self, tr, x, y):
        tr.shears = False
        self.has_shears = True
        self.grabbed = [x, y, 0.0]
        self.score += 100
        self.text.add(x, y - 70, "SHEARS! +100", 0xFFE040, 4, 1.6)
        self.text.add(W / 2, 520, "NEXT ROUND: PRUNING", 0xFFFFFF, 3, 2.0)
        self.kit.fx("snip", 0.7)
        self.kit.fx("power", 0.5)
        self.kit.buzz.pulse(30, 0.6)
        self.sparks.burst(x, y, 0xFFE070, 60, 500, 0.9)

    def cut(self, tr, j):
        bx, by, mx, my, tx, ty = self.shoot(tr, j)
        tr.cut[j] = True
        tr.shake = 0.2
        L = math.sqrt((tx - bx) ** 2 + (ty - by) ** 2)
        self.debris.append([(bx + tx) / 2, (by + ty) / 2, uniform(-160, 160), uniform(-320, -120),
                            math.atan2(ty - by, tx - bx), uniform(-7, 7), L, tr.kind.leaf])
        for _ in range(7):
            self.parts.add(mx, my, uniform(-260, 260), uniform(-300, 60), 1.0, tr.kind.leaf, 8, Particles.SHARD,
                           uniform(-9, 9))
        self.snip = 0.16
        self.score += 10
        self.kit.fx("snip", 0.6, int(uniform(-2, 3)))
        self.kit.buzz.pulse(12, 0.4)
        if not tr.wild():
            tr.g = 0
            tr.cut = [False] * SHOOTS
            fy = self.foot(tr) - tr.kind.crown[0] * 0.55
            self.score += 100
            self.text.add(tr.x, fy, "IN SHAPE! +100", 0xFFE040, 3, 1.6)
            self.sparks.burst(tr.x, fy, 0x9CFF70, 80, 560, 1.0)
            self.kit.fx("power", 0.5)

    # ------------------------------------------------------------ the crow
    def spawn_crow(self):
        cands = []
        for tr in self.visible():
            for i, st in enumerate(tr.fruit):
                if st in (0, 3):
                    x, y = self.pos(tr, i)
                    if 260 < y < 860:
                        cands.append((tr, i, x))
        if not cands:
            self.crow_t = 2.0
            return
        tr, i, x = cands[int(rnd() * len(cands))]
        sx = -70 if x > W / 2 else W + 70          # from the far side: time to see it
        self.crows.append([sx, uniform(120, 360), 0.0, 0.0, 0, tr, i, None, 0, 0.0])
        self.kit.fx("caw", 0.6)
        self.text.add(60 if sx < 0 else W - 60, 300, "KRAA!", 0xFFFFFF, 3, 1.0)

    def shoo(self, c):
        if c[4] == 1 and c[7] is not None:
            # it lets go, and the fruit is the mouth's
            self.drop(c[0] + (30 if c[2] > 0 else -30), c[1] + 30, c[7], c[8], c[5], -100.0)
            self.text.add(c[0], c[1] - 60, "GOT IT BACK!", 0xFFFFFF, 3, 1.2)
        else:
            self.text.add(c[0], c[1] - 60, "SHOO! +25", 0xFFFFFF, 3, 1.0)
        c[7] = None
        c[4] = 2
        c[2] = 600 if c[0] > W / 2 else -600
        c[3] = -700
        self.score += 25
        self.kit.fx("caw", 0.7, 5)
        self.kit.buzz.pulse(20, 0.5)
        for _ in range(12):
            self.parts.add(c[0], c[1], uniform(-300, 300), uniform(-300, 200), 1.2, 0x202030, 9, Particles.SHARD,
                           uniform(-6, 6))

    def step_crows(self, dt):
        if self.mode == "grow" and self.round >= 2 and not self.crows and self.ending <= 0:
            self.crow_t -= dt
            if self.crow_t <= 0:
                self.crow_t = uniform(9, 15) - min(4.0, self.round * 0.4)
                self.spawn_crow()
        keep = []
        for c in self.crows:
            c[9] += dt
            if c[4] == 0:
                tr, i = c[5], c[6]
                if tr.fruit[i] not in (0, 3):
                    c[4] = 2
                    c[2] = 300 if c[0] > W / 2 else -300
                    c[3] = -300
                else:
                    tx, ty = self.pos(tr, i)
                    dx, dy = tx - c[0], ty - 16 - c[1]
                    dist = math.sqrt(dx * dx + dy * dy) or 1.0
                    if dist < 28:
                        c[7], c[8] = tr.kind.fruit, tr.fruit[i]
                        tr.fruit[i] = -1
                        tr.shake = 0.25
                        c[4] = 1
                        c[2] = 420 if c[2] >= 0 else -420
                        c[3] = -260
                        self.text.add(tx, ty - 60, "STOLEN!", 0xFF8080, 3, 1.0)
                        self.kit.fx("caw", 0.6, 2)
                    else:
                        v = 290.0 + min(90.0, self.round * 8.0)
                        k = min(1.0, dt * 4)
                        c[2] += (dx / dist * v - c[2]) * k
                        c[3] += (dy / dist * v - c[3]) * k
            else:
                c[3] -= 160 * dt
            c[0] += c[2] * dt
            c[1] += c[3] * dt
            if -160 < c[0] < W + 160 and c[1] > -160:
                keep.append(c)
        self.crows = keep

    # ------------------------------------------------------------ update
    def step(self, dt, touch):
        self.t += dt
        self.banner = max(0.0, self.banner - dt)
        self.take_input(touch)
        if self.ending > 0:
            self.ending -= dt
            if self.ending <= 0:
                self.over = True
        d = self.speed * dt
        self.s += d
        self.ground += d
        if self.s > self.end:
            self.end_round()

        for tr in self.trees:
            if tr.shake > 0:
                tr.shake = max(0.0, tr.shake - dt)
        for tr in self.visible():
            # mould: seen, it swells, then bursts
            for i, st in enumerate(tr.fruit):
                if st != 2:
                    continue
                x, y = self.pos(tr, i)
                if y < PICK_Y - 60 or tr.mold[i] > 0:
                    tr.mold[i] += dt
                    if tr.mold[i] > 1.1:
                        self.burst_mold(tr, i, x, y)
            # spittle on the tree drips
            for q in tr.slime:
                q[3] += 30 * dt
                if q[3] > 40 + q[2]:
                    self.parts.add(tr.x + q[0] + q[2] * 0.2, self.foot(tr) + q[1] + q[2] * 0.7 + q[3], 0, 60, 1.0,
                                   SLIME, 6, Particles.DOT)
                    q[3] = 6.0

        keep = []
        for f in self.falling:
            f[4] += dt
            if f[4] >= f[3]:
                self.eat(f)
            else:
                keep.append(f)
        self.falling = keep

        keep = []
        for f in self.flyers:
            f[2] *= math.exp(-0.4 * dt)
            f[3] += GRAV * 0.8 * dt
            f[0] += f[2] * dt
            f[1] += f[3] * dt
            if -120 < f[0] < W + 120 and f[1] < H + 100:
                keep.append(f)
        self.flyers = keep

        keep = []
        for b in self.debris:
            b[3] += GRAV * 0.7 * dt
            b[0] += b[2] * dt
            b[1] += b[3] * dt
            b[4] += b[5] * dt
            if b[3] > 0 and b[1] > MY - 50 and abs(b[0] - MX) < 240:
                self.munch_leaves(b)
            elif b[1] < H + 120:
                keep.append(b)
        self.debris = keep

        self.step_gobs(dt)
        self.step_crows(dt)

        keep = []
        for q in self.splats:
            q[4] -= dt
            q[2] += (14 + q[3] * 0.5) * dt
            if q[4] > 0:
                keep.append(q)
            else:
                # it lets go of the glass
                for _ in range(5):
                    self.parts.add(q[0] + uniform(-q[3], q[3]) * 0.6, q[1] + uniform(-q[3], q[3]) * 0.6,
                                   uniform(-40, 40), uniform(0, 120), 0.7, SLIME, uniform(5, 9), Particles.DOT)
        self.splats = keep

        if self.fire > 0:
            self.step_fire(dt)

        # the mouth: open for what falls, shut when it chews, and on to the next mood
        if self.mood is not None:
            self.mood_t -= dt
            if self.mood == "hawk":
                self.kit.shake.kick(3)
                if rnd() < 0.5:
                    self.parts.add(MX + uniform(-150, 150), MY - 6, uniform(-40, 40), uniform(-160, -60), 0.5,
                                   SLIME_L, uniform(4, 8), Particles.DOT)
            if self.mood_t <= 0:
                if self.mood == "yuck":
                    self.mood, self.mood_t = "hawk", 0.8
                    self.kit.fx("hawk", 0.8)
                    self.text.add(MX, MY - 220, "CHRRRR...", YUCK, 3, 0.8)
                elif self.mood == "hawk":
                    self.spit()
                    self.mood, self.mood_t = "spit", 0.45
                else:
                    self.mood = None
        if self.burp > 0 and self.mood is None:
            self.burp -= dt
            if self.burp <= 0:
                self.do_burp()
        want = 0.12 + 0.05 * math.sin(self.t * 2.2)
        for f in self.falling:
            if f[3] - f[4] < 0.45:
                want = 1.0
        for b in self.debris:
            if b[3] > 0 and b[1] > MY - 400:
                want = 1.0
        mood = self.mood
        if mood == "chew":
            want = 0.25 + 0.25 * math.sin(self.mood_t * 40)
        elif mood in ("yuck", "hawk"):
            want = 0.04
        elif mood in ("spit", "fire"):
            want = 1.0
        elif mood == "burp":
            want = 0.7
        self.mouth += (want - self.mouth) * min(1.0, dt * 16)
        # drool, more of it with the mouth open
        for k in range(2):
            self.drool[k] += (10 + 40 * self.mouth) * dt
            if self.drool[k] > 110:
                x = MX + (-1 if k == 0 else 1) * 200
                self.parts.add(x, MY + 30 + self.drool[k], 0, 120, 0.8, SLIME_L, 7, Particles.DOT)
                self.drool[k] = uniform(6, 14)
        self.blink -= dt
        if self.blink < -0.13:
            self.blink = uniform(2.0, 5.0)
        self.snip = max(0.0, self.snip - dt)
        if self.grabbed is not None:
            self.grabbed[2] += dt
            if self.grabbed[2] > 0.7:
                self.grabbed = None

        self.parts.tick(dt)
        self.smoke.tick(dt)
        self.flames.tick(dt)
        self.sparks.tick(dt)
        self.text.tick(dt)

    def eat(self, f):
        fruit, st, tr = f[5], f[6], f[7]
        if st in (0, 3):
            col = FRUITS[fruit][1] if st == 0 else GOLD
            self.streak += 1
            mult = self.mult()
            pts = FRUITS[fruit][2] * mult * (5 if st == 3 else 1)
            self.score += pts
            if st == 3:
                self.text.add(MX, MY - 170, "GOLD! +%d" % pts, GOLD, 5, 1.4)
                self.sparks.burst(MX, MY - 40, 0xFFE070, 120, 700, 1.2)
                self.kit.fx("power", 0.6)
            else:
                self.text.add(MX + uniform(-60, 60), MY - 120, "+%d" % pts, 0xFFFFFF, 3, 0.8)
            if self.streak % 5 == 0 and mult > 1:
                self.text.add(W / 2, MY - 230, "x%d" % mult, 0xFFE040, 5, 1.0)
            if self.streak % 10 == 0:
                self.burp = 0.35
            self.mood = "chew"
            self.mood_t = 0.45
            self.kit.fx("chomp", 0.6, int(uniform(-1, 2)))
            self.kit.buzz.pulse(18, 0.5)
            for _ in range(10):
                self.parts.add(MX + uniform(-50, 50), MY - 10, uniform(-260, 260), uniform(-520, -200), 0.7,
                               mix(col, 0xFFFFFF, 0.3), 6, Particles.DOT)
            for _ in range(4):
                self.parts.add(MX + uniform(-120, 120), MY, uniform(-200, 200), uniform(-400, -150), 0.8,
                               SLIME_L, 5, Particles.DOT)
            tr.fresh += 1
            if tr.fresh > 0 and all(s < 0 for s in tr.fruit):
                # the tree picked clean: a bonus
                bonus = 20 * len(tr.fruit)
                self.score += bonus
                fy = self.foot(tr) - tr.kind.crown[0] * 0.6
                if fy > 80:
                    self.text.add(tr.x, fy, "CLEAN TREE +%d" % bonus, 0xFFE040, 3, 1.6)
                    self.sparks.burst(tr.x, fy, 0xFFE070, 70, 520, 1.0)
                self.kit.fx("power", 0.5)
                tr.fresh = -1000
        elif st == 4:
            self.fire = FIRE_T
            self.mood = "fire"
            self.mood_t = FIRE_T
            self.text.add(MX, MY - 200, "HOT HOT HOT!", 0xFF7A30, 5, 1.6)
            self.kit.fx("fire", 0.8)
            self.kit.shake.kick(10)
            self.kit.buzz.pulse(80, 0.9)
        else:
            self.streak = 0
            self.mood = "yuck"
            self.mood_t = 0.35
            self.text.add(MX, MY - 150, "BLEAH!", YUCK, 5, 1.0)
            self.kit.fx("chomp", 0.5, -5)
            self.kit.buzz.pulse(40, 0.7)

    def mult(self):
        return 1 + min(4, self.streak // 5)

    def munch_leaves(self, b):
        """The mouth eats what was cut, and now and then coughs up leaves."""
        self.mood = "chew"
        self.mood_t = 0.4
        self.kit.fx("chomp", 0.5, -4)
        for _ in range(6):
            self.parts.add(MX + uniform(-60, 60), MY - 10, uniform(-300, 300), uniform(-500, -200), 0.9, b[7], 7,
                           Particles.SHARD, uniform(-8, 8))
        if rnd() < 0.35:
            self.text.add(MX, MY - 170, "PTUI!", YUCK, 4, 0.9)
            self.kit.fx("spit", 0.5, 3)
            for _ in range(24):
                self.parts.add(MX + uniform(-40, 40), MY - 30, uniform(-500, 500), uniform(-1100, -400), 1.0,
                               (b[7], SLIME, SLIME_L)[int(rnd() * 3)], uniform(5, 10),
                               Particles.SHARD if rnd() < 0.5 else Particles.DOT, uniform(-8, 8))
            self.splat_glass(uniform(150, W - 150), uniform(500, 950), uniform(24, 40))

    def do_burp(self):
        self.mood = "burp"
        self.mood_t = 0.9
        self.score += 50
        self.text.add(MX, MY - 280, "BUUURP! +50", 0xD8F080, 5, 1.6)
        self.kit.fx("burp", 0.6)
        self.kit.shake.kick(6)
        for _ in range(14):
            self.smoke.add(MX + uniform(-80, 80), MY - 30, uniform(-140, 140), uniform(-320, -120), 2.2,
                           (0xA8C060, 0xC0D070, 0x90A850)[int(rnd() * 3)], uniform(22, 40), Particles.PUFF)

    # ------------------------------------------------------------ spittle
    def spit(self):
        """A rotten fruit comes back out: a gob for the nearest good fruit,
        and more of it all over."""
        best = None
        by = -1e9
        for tr in self.visible():
            for i, st in enumerate(tr.fruit):
                if st not in (0, 3):
                    continue
                x, y = self.pos(tr, i)
                if 60 < y < PICK_Y and y > by:
                    best = (tr, i)
                    by = y
        tr, i = best if best else (None, 0)
        self.gobs.append([MX, MY - 40, uniform(-80, 80), -1400.0, tr, i, 28.0, 0.0, uniform(160, 600)])
        for _ in range(5):
            self.gobs.append([MX + uniform(-40, 40), MY - 40, uniform(-650, 650), uniform(-1500, -1050), None, 0,
                              uniform(12, 20), 0.0, uniform(140, 900)])
        self.kit.fx("spit", 0.8)
        self.kit.shake.kick(12)
        self.kit.buzz.pulse(60, 0.9)
        for _ in range(60):
            self.parts.add(MX + uniform(-70, 70), MY - 30, uniform(-600, 600), uniform(-1200, -250), 1.0,
                           (SLIME, SLIME_D, SLIME_L, 0xFFFFFF, ROT)[int(rnd() * 5)], uniform(4, 10), Particles.DOT)

    def step_gobs(self, dt):
        keep = []
        for b in self.gobs:
            b[7] += dt
            tr, i = b[4], b[5]
            if tr is not None and tr.fruit[i] in (0, 3):
                tx, ty = self.pos(tr, i)
                dx, dy = tx - b[0], ty - b[1]
                dist = math.sqrt(dx * dx + dy * dy) or 1.0
                if dist < 36:
                    self.knock(tr, i, tx, ty, b)
                    continue
                v = 1500.0
                k = min(1.0, dt * 10)
                b[2] += (dx / dist * v - b[2]) * k
                b[3] += (dy / dist * v - b[3]) * k
            else:
                b[4] = None
                b[3] += 1500 * dt           # it arcs, and where it turns, the glass stops it
                if b[3] > -150 or b[1] < b[8]:
                    self.splat_glass(b[0], b[1], b[6] * 2.4)
                    continue
            b[0] += b[2] * dt
            b[1] += b[3] * dt
            if rnd() < 0.8:
                self.parts.add(b[0], b[1], uniform(-50, 50), uniform(0, 80), 0.7, (SLIME, SLIME_D)[int(rnd() * 2)],
                               uniform(3, 7), Particles.DOT)
            if -60 < b[1] < H and -60 < b[0] < W + 60:
                keep.append(b)
        self.gobs = keep

    def splat_glass(self, x, y, r):
        if len(self.splats) >= 16:
            self.splats.pop(0)
        life = uniform(5.0, 7.0)
        seed = int(rnd() * 1000)
        self.splats.append([x, y, y, r, life, life, seed, splat_sprite(r, seed)])
        self.kit.fx("splat", 0.45, int(uniform(-3, 4)))
        for _ in range(10):
            self.parts.add(x, y, uniform(-260, 260), uniform(-260, 120), 0.5, SLIME, uniform(3, 6), Particles.DOT)

    def wipe(self, q, dx, dy):
        n = math.sqrt(dx * dx + dy * dy) or 1.0
        for _ in range(8):
            v = uniform(200, 600)
            self.parts.add(q[0], q[1], dx / n * v + uniform(-80, 80), dy / n * v + uniform(-80, 80), 0.5,
                           (SLIME, SLIME_L)[int(rnd() * 2)], uniform(4, 8), Particles.DOT)
        self.kit.fx("plop", 0.3, -9)

    def knock(self, tr, i, x, y, b):
        fruit, st = tr.kind.fruit, tr.fruit[i]
        tr.fruit[i] = -1
        tr.shake = 0.35
        away = 1 if x > W / 2 else -1
        self.flyers.append([x, y, away * uniform(500, 700), -520.0, fruit, st])
        tr.slime.append([x - tr.x, y - self.foot(tr), b[6] * 1.2, 6.0])
        self.kit.fx("splat", 0.8)
        self.kit.buzz.pulse(25, 0.6)
        self.text.add(x, y - 70, "SPLAT! OH NO!", 0xFF8080, 3, 1.2)
        self.parts.ring(x, y, SLIME_L, 110, 0.4, 7)
        for _ in range(30):
            self.parts.add(x, y, uniform(-480, 480), uniform(-480, 220), 0.8, (SLIME, SLIME_D, SLIME_L)[int(rnd() * 3)],
                           uniform(4, 10), Particles.DOT)
        for _ in range(3):
            self.splat_glass(clamp(x + uniform(-160, 160), 40, W - 40), clamp(y + uniform(-140, 100), 120, 1050),
                             uniform(24, 44))

    def burst_mold(self, tr, i, x, y):
        tr.fruit[i] = -1
        tr.mold[i] = 0.0
        tr.shake = 0.3
        for _ in range(14):
            self.smoke.add(x + uniform(-20, 20), y + uniform(-20, 20), uniform(-140, 140), uniform(-200, -20), 1.6,
                           (0xB8C8A0, 0x8EA080, 0xD8E4C8)[int(rnd() * 3)], uniform(14, 26), Particles.PUFF)
        for _ in range(20):
            self.parts.add(x, y, uniform(-300, 300), uniform(-360, 120), 0.9, 0xC8D8B0, 4, Particles.DOT)
        self.text.add(x, y - 60, "MOULDY!", 0xC8D8B0, 4, 1.4)
        self.kit.fx("whoosh", 0.5)
        if self.ending > 0 or self.over:
            return
        self.hearts -= 1
        self.streak = 0
        self.mood = "sad"
        self.mood_t = 1.4
        self.kit.fx("lost", 0.55)
        self.kit.shake.kick(10)
        self.kit.buzz.pulse(90, 0.9)
        if self.hearts <= 0:
            self.ending = 1.6

    # ------------------------------------------------------------ fire
    def step_fire(self, dt):
        """The chilli: a jet of fire sweeps across, from left to right, and
        burns what is rotten or mouldy, and spittle on the glass."""
        self.fire -= dt
        a = -2.45 + 1.7 * (1.0 - max(0.0, self.fire) / FIRE_T)
        ox, oy = MX, MY - 40
        for _ in range(3):
            b = a + uniform(-0.06, 0.06)
            v = uniform(1900, 2500)
            self.flames.add(ox, oy, math.cos(b) * v, math.sin(b) * v, uniform(0.4, 0.55),
                            (0xFF3A10, 0xFF8A20, 0xFFD040)[int(rnd() * 3)], uniform(26, 44), Particles.GLOW)
        self.sparks.burst(ox, oy, (0xFF8A20, 0xFFD040)[int(rnd() * 2)], 14, 2400, 0.5, 0.16, a)
        if rnd() < 0.5:
            self.smoke.add(ox + math.cos(a) * 600, oy + math.sin(a) * 600, uniform(-60, 60), -100, 1.2, 0x5A5048,
                           uniform(20, 34), Particles.PUFF)
        self.kit.shake.kick(4)

        def hit(x, y):
            return abs(math.atan2(y - oy, x - ox) - a) < 0.13

        for tr in self.visible():
            for i, st in enumerate(tr.fruit):
                if st in (1, 2):
                    x, y = self.pos(tr, i)
                    if y < PICK_Y and hit(x, y):
                        tr.fruit[i] = -1
                        self.score += 15
                        self.text.add(x, y - 50, "TOAST +15", 0xFFB060, 3, 0.9)
                        for _ in range(6):
                            self.smoke.add(x, y, uniform(-80, 80), uniform(-160, -40), 1.4, 0x3A3430, uniform(16, 26),
                                           Particles.PUFF)
                        self.parts.add(x, y, 0, 0, 0.35, 0xFF8A20, 70, Particles.GLOW)
            for q in tr.slime:
                if hit(tr.x + q[0], self.foot(tr) + q[1]):
                    q[2] = 0
            tr.slime = [q for q in tr.slime if q[2] > 0]
        keep = []
        for q in self.splats:
            if hit(q[0], q[1]):
                for _ in range(4):
                    self.smoke.add(q[0], q[1], uniform(-50, 50), uniform(-120, -40), 1.0, 0xE8F0E0, uniform(14, 24),
                                   Particles.PUFF)
            else:
                keep.append(q)
        self.splats = keep
        for c in self.crows:
            if c[4] != 2 and hit(c[0], c[1]):
                self.shoo(c)
        if self.fire <= 0:
            self.fire = 0.0

    # ------------------------------------------------------------ draw
    def draw(self):
        fb = self.fb
        t = self.t
        g = meadow()
        off = int(self.ground) % GT
        y = -off
        while y < H:
            fb.blit(g, 0, y)
            y += GT
        vis = self.visible()
        for tr in vis:
            k = tr.kind
            fy = self.foot(tr)
            dx = math.sin(tr.shake * 60) * tr.shake * 24 if tr.shake > 0 else 0
            fb.blit(k.sprite, int(tr.x - k.foot[0] + dx), int(fy - k.foot[1]), 1)
            for j in tr.wild():
                self.draw_shoot(fb, tr, j)
            for sx, sy, r, drip in tr.slime:
                self.draw_slime(fb, tr.x + sx + dx, fy + sy, r, drip)
        for tr in vis:
            fruit = tr.kind.fruit
            r = FRUITS[fruit][0]
            for i, st in enumerate(tr.fruit):
                if st < 0:
                    continue
                x, y = self.pos(tr, i)
                if y < -r - 40 or y > H:
                    continue
                if st == 2 and tr.mold[i] > 0:
                    # about to burst: it trembles and swells
                    m = tr.mold[i]
                    x += math.sin(m * 70) * m * 4
                    fb.glow(x, y, int(r * (1.2 + m * 0.5)), 0x405030, int(60 + 120 * m))
                elif st == 3:
                    fb.glow(x, y, int(r * 1.8), 0x806010, int(120 + 60 * math.sin(t * 5 + i)))
                elif st == 4:
                    fb.glow(x, y, int(r * 1.6), 0x802010, int(100 + 50 * math.sin(t * 7 + i)))
                self.blit_fruit(fb, fruit, st, x, y)
                if st == 1:
                    self.flies(fb, x, y, r, i + tr.ph)
                elif st == 2:
                    for k in range(3):
                        ph = (t * 0.6 + k / 3.0 + i * 0.37) % 1.0
                        fb.disc(x + math.sin(ph * 9 + k) * r * 0.8, y - r * 0.4 - ph * 70, 3, 0xD8E4C8,
                                int(200 * (1 - ph)))
                elif st == 3:
                    ph = (t * 1.3 + i * 0.37) % 1.0
                    gx = x + math.cos(i * 2.1) * r * 0.7
                    gy = y + math.sin(i * 2.1) * r * 0.7
                    s = 10 * math.sin(ph * 3.1416)
                    fb.line(gx - s, gy, gx + s, gy, 0xFFFFFF, 2)
                    fb.line(gx, gy - s, gx, gy + s, 0xFFFFFF, 2)
            if tr.shears:
                hx, hy, sx, sy, sw = self.shears_at(tr)
                fb.line(hx, hy, sx, sy, 0x5A3A1A, 3)
                fb.glow(sx, sy + 30, 90, 0x605010, int(100 + 80 * math.sin(t * 4)))
                shears(fb, sx, sy, 1.5708 + sw, 0.22, 70)
        for c in self.crows:
            self.draw_crow(fb, c)
        for x, y, vx, vy, fruit, st in self.flyers:
            self.blit_fruit(fb, fruit, st, x, y)
        for x, y, vx, vy, ang, spin, L, col in self.debris:
            ca, sa = math.cos(ang) * L / 2, math.sin(ang) * L / 2
            fb.line(x - ca, y - sa, x + ca, y + sa, 0x2A1A0A, 9)
            fb.line(x - ca, y - sa, x + ca, y + sa, 0x8A5A2A, 5)
            for k in (0.1, 0.55, 1.0):
                lx, ly = x - ca + 2 * ca * k, y - sa + 2 * sa * k
                fb.disc(lx, ly, 15, 0x1E3A12)
                fb.disc(lx, ly, 12, col)
        self.parts.draw(fb)
        self.smoke.draw(fb)
        self.draw_creature(fb)
        for f in self.falling:
            x, y = self.fall_at(f)
            self.blit_fruit(fb, f[5], f[6], x, y)
        for b in self.gobs:
            self.draw_gob(fb, b)
        self.flames.draw(fb)
        self.sparks.draw(fb)
        for q in self.splats:
            self.draw_splat(fb, q)
        self.text.draw(fb)
        self.draw_hud(fb)
        if self.mode == "prune" and self.finger is not None:
            x, y = self.finger
            shears(fb, x + 30, y - 30, -2.3, 0.05 if self.snip > 0 else 0.42, 80)

    def blit_fruit(self, fb, fruit, st, x, y):
        s, c = chilli_sprite() if st == 4 else fruit_sprite(fruit, st)
        fb.blit(s, int(x) - c, int(y) - c, 1)

    def draw_shoot(self, fb, tr, j):
        """A wild shoot: a bulge of leaves on the crown, a twig out of it with
        a side twig, leaves all along."""
        bx, by, mx, my, tx, ty = self.shoot(tr, j)
        col = tr.kind.leaf
        dark = scale(col, 0.8)
        light = mix(col, 0xFFFF90, 0.2)
        out = 0x1E3A12
        g = tr.g
        br = 26 + 5 * g
        fb.disc(bx, by, br + 5, out)
        fb.disc(bx, by, br, dark)
        fb.disc(bx - br * 0.15, by - br * 0.2, br * 0.75, col)
        nx, ny = (my - ty) * 0.35, (tx - mx) * 0.35
        sx, sy = mx + nx * 1.4 + (tx - mx) * 0.3, my + ny * 1.4 + (ty - my) * 0.3
        for (ax, ay, cx, cy, w) in ((bx, by, mx, my, 7), (mx, my, tx, ty, 5), (mx, my, sx, sy, 4)):
            fb.line(ax, ay, cx, cy, 0x2A1A0A, w + 5)
            fb.line(ax, ay, cx, cy, 0x8A5A2A, w)
        r0 = 13 + 1.5 * g
        leaves = ((mx - nx * 0.5, my - ny * 0.5, r0), (mx + nx * 0.4, my + ny * 0.4, r0 * 0.9),
                  ((mx + tx) / 2 - nx * 0.5, (my + ty) / 2 - ny * 0.5, r0 * 0.9),
                  ((mx + tx) / 2 + nx * 0.4, (my + ty) / 2 + ny * 0.4, r0 * 0.8),
                  (sx, sy, r0 * 0.95), (tx, ty, r0 * 1.15))
        for x, y, r in leaves:
            fb.disc(x, y, r + 3, out)
        for x, y, r in leaves:
            fb.disc(x, y, r, col)
            fb.disc(x - r * 0.3, y - r * 0.3, r * 0.45, light)

    def draw_slime(self, fb, x, y, r, drip):
        dx, dy = x + r * 0.2, y + r * 0.7
        fb.line(dx, dy, dx, dy + drip, SLIME_D, 8)
        fb.line(dx, dy, dx, dy + drip, SLIME, 5)
        fb.disc(dx, dy + drip, 6 + drip * 0.05, SLIME_D)
        fb.disc(dx, dy + drip, 4.5 + drip * 0.05, SLIME)
        fb.disc(x, y, r + 3, SLIME_D, 230)
        fb.disc(x, y, r, SLIME, 235)
        fb.disc(x + r * 0.35, y + r * 0.1, r * 0.22, ROT, 200)
        fb.disc(x - r * 0.3, y - r * 0.3, r * 0.28, SLIME_L)
        fb.disc(x + r * 0.1, y - r * 0.45, r * 0.12, 0xFFFFFF, 200)

    def draw_gob(self, fb, b):
        x, y, vx, vy, tr, i, r, age = b[:8]
        sp = math.sqrt(vx * vx + vy * vy) or 1.0
        ux, uy = vx / sp, vy / sp
        if age < 0.3 and r > 20:
            # a string of it still from the mouth
            fb.line(MX, MY - 30, x, y, SLIME_L, 7 * (1 - age / 0.3) + 1, 170)
        wob = math.sin(age * 34) * 0.18
        fb.disc(x - ux * r * 0.9, y - uy * r * 0.9, r * (0.6 + wob), SLIME_D, 220)
        fb.disc(x, y, r * (1 + wob * 0.5) + 3, SLIME_D, 230)
        fb.disc(x, y, r * (1 + wob * 0.5), SLIME, 235)
        fb.disc(x + r * 0.3, y + r * 0.25, r * 0.2, ROT, 210)
        fb.disc(x - r * 0.2, y + r * 0.35, r * 0.12, ROT, 180)
        fb.disc(x - r * 0.3, y - r * 0.35, r * 0.3, SLIME_L)
        fb.disc(x + r * 0.15, y - r * 0.15, r * 0.12, 0xFFFFFF, 200)

    def draw_splat(self, fb, q):
        """Spittle on the glass, running down: the blob drawn once (splat_sprite)."""
        x, y0, y1, r, life, ml, seed, spr = q
        w = max(5, int(r * 0.34))
        dx = x + r * 0.15
        if y1 > y0 + 2:
            fb.blend(int(dx - w / 2), int(y0), w, int(y1 - y0), SLIME_D, 130)
            fb.blend(int(dx - w / 4), int(y0), max(2, w // 2), int(y1 - y0), SLIME, 170)
            fb.disc(dx, y1, w * 0.8, SLIME_D)
            fb.disc(dx, y1, w * 0.6, SLIME)
        sp, c = spr
        fb.blit(sp, int(x) - c, int(y0) - c, 1)

    def draw_crow(self, fb, c):
        x, y = c[0], c[1]
        f = 1 if c[2] >= 0 else -1
        flap = math.sin(c[9] * 17)
        if c[7] is not None:
            self.blit_fruit(fb, c[7], c[8], x + f * 34, y + 30)
        fb.tri(x - 4 * f, y - 6, x + 16 * f, y - 4, x - 10 * f, y - 8 - 34 * flap, 0x0C0C14)
        fb.tri(x - 26 * f, y - 8, x - 26 * f, y + 8, x - 56 * f, y + 6, 0x0C0C14)
        oval(fb, x, y, 36, 20, 18, 0x1C1C28, 16)
        fb.disc(x + 30 * f, y - 12, 17, 0x1C1C28)
        fb.tri(x + 42 * f, y - 19, x + 42 * f, y - 5, x + 66 * f, y - 11, 0xF0A020)
        fb.disc(x + 34 * f, y - 17, 5.5, 0xFFFFFF)
        fb.disc(x + 35 * f, y - 17, 3, 0x000000)
        fb.tri(x - 14 * f, y - 2, x + 14 * f, y - 2, x - 6 * f, y - 4 - 44 * flap, 0x2C2C3C)
        if c[4] == 0:
            fb.line(x + 8 * f, y + 14, x + 14 * f, y + 30, 0xF0A020, 3)

    def flies(self, fb, x, y, r, ph):
        t = self.t
        for k in range(3):
            a = t * (5.0 + k * 1.7) + ph * 3 + k * 2.1
            fx = x + math.cos(a) * r * 1.3
            fy = y - r * 0.4 + math.sin(a * 1.6) * r * 0.75
            w = 3 if int(t * 30 + k) % 2 else 5
            fb.disc(fx - 3, fy - w, 4, 0xF0F8FF, 170)
            fb.disc(fx + 3, fy - w, 4, 0xF0F8FF, 170)
            fb.disc(fx, fy, 3.5, 0x202020)

    def look(self):
        """Where the eyes look: what falls, the spittle, a crow, or about."""
        if self.falling:
            return self.fall_at(max(self.falling, key=lambda f: f[4] / f[3]))
        if self.gobs:
            return self.gobs[0][0], self.gobs[0][1]
        if self.crows:
            return self.crows[0][0], self.crows[0][1]
        return MX + math.sin(self.t * 0.5) * 300, 700 + math.sin(self.t * 0.37) * 200

    def draw_creature(self, fb):
        t = self.t
        mood = self.mood
        body = BODY
        if mood in ("yuck", "spit", "hawk"):
            body = YUCK
        elif mood == "sad":
            body = mix(BODY, 0x6A6A9A, 0.4)
        elif mood == "fire":
            body = mix(0xFF5A2A, 0xFFA040, 0.5 + 0.5 * math.sin(t * 20))
        elif mood == "burp":
            body = mix(BODY, YUCK, 0.35)
        fb.disc(MX, BODY_CY, BODY_R + 7, BODY_OUT)
        fb.disc(MX, BODY_CY, BODY_R, body)
        # tufts of fur on top
        for dx in (-34, 0, 34):
            x = MX + dx
            y = BODY_CY - BODY_R + 6
            fb.tri(x - 16, y + 4, x + 16, y + 4, x + dx * 0.3, y - 30 + abs(dx) * 0.25, BODY_OUT)
            fb.tri(x - 11, y + 6, x + 11, y + 6, x + dx * 0.3, y - 23 + abs(dx) * 0.25, body)
        fb.glow(MX - 200, 1215, 120, mix(body, 0xFFFFFF, 0.3), 60)
        # the eyes
        lx, ly = self.look()
        for ex, ey in EYES:
            fb.disc(ex, ey, EYE_R + 6, BODY_OUT)
            if mood in ("chew", "fire", "burp"):
                fb.disc(ex, ey, EYE_R, body)
                fb.line(ex - 24, ey + 8, ex, ey - 12, 0x1A1030, 7)
                fb.line(ex, ey - 12, ex + 24, ey + 8, 0x1A1030, 7)
                continue
            if mood in ("yuck", "spit", "hawk"):
                fb.disc(ex, ey, EYE_R, body)
                s = 1 if ex < MX else -1
                fb.line(ex - 22 * s, ey - 16, ex + 18 * s, ey, 0x1A1030, 7)
                fb.line(ex + 18 * s, ey, ex - 22 * s, ey + 16, 0x1A1030, 7)
                continue
            if self.blink < 0:
                fb.disc(ex, ey, EYE_R, body)
                fb.line(ex - 26, ey + 4, ex + 26, ey + 4, 0x1A1030, 6)
                continue
            fb.disc(ex, ey, EYE_R, 0xFFFFFF)
            dx, dy = lx - ex, ly - ey
            dist = math.sqrt(dx * dx + dy * dy) or 1.0
            px, py = ex + dx / dist * 16, ey + dy / dist * 16
            if mood == "sad":
                px, py = ex, ey + 16
            fb.disc(px, py, 19, 0x1A1030)
            fb.disc(px - 6, py - 7, 6, 0xFFFFFF)
            if mood == "sad":
                s = 1 if ex < MX else -1
                fb.line(ex - 36 * s, ey - 30, ex + 26 * s, ey - 46, BODY_OUT, 7)
        # the cheeks: stuffed full while it hawks
        if mood == "hawk":
            for cx in (MX - 250, MX + 250):
                r = 56 + 6 * math.sin(t * 30)
                fb.disc(cx, MY - 4, r + 6, BODY_OUT)
                fb.disc(cx, MY - 4, r, mix(YUCK, 0x6A8A20, 0.25))
                fb.disc(cx - 16, MY - 22, r * 0.3, mix(YUCK, 0xFFFFFF, 0.4))
        else:
            puff = 1.0 + (0.25 if mood == "chew" else 0.0)
            for cx in (MX - 268, MX + 268):
                fb.glow(cx, MY + 4, int(44 * puff), 0xFF5A90, 150)
        # the mouth: lips, the inside, the tongue, two fangs
        o = self.mouth
        rx = 220.0
        if mood == "spit":
            rx = 120.0 + 40 * (1 - o)
        elif mood == "fire":
            rx = 150.0
        elif mood == "burp":
            rx = 110.0
        elif mood == "hawk":
            rx = 150.0 + 10 * math.sin(t * 40)
        top = 8 + 26 * o
        bot = 14 + 46 * o
        lip = 0xD8336A if mood not in ("yuck", "spit", "hawk") else mix(0xD8336A, YUCK, 0.5)
        oval(fb, MX, MY, rx + 12, top + 12, bot + 12, BODY_OUT, 32)
        oval(fb, MX, MY, rx + 8, top + 8, bot + 8, lip, 32)
        oval(fb, MX, MY, rx, top, bot, 0x4A0A1E, 32)
        if bot > 24:
            oval(fb, MX, MY + bot * 0.55, rx * 0.42, bot * 0.25, bot * 0.38, 0xF27A9A, 20)
        for fx in (MX - rx * 0.45, MX + rx * 0.45):
            y0 = MY - top + 1
            fb.tri(fx - 13, y0, fx + 13, y0, fx, y0 + 14 + 8 * o, 0xFFFFFF)
        if o > 0.3:
            # strings of spit from lip to lip
            for k, f in enumerate((-0.55, -0.1, 0.35, 0.7)):
                x = MX + f * rx
                yt = MY - top * 0.8
                yb = MY + bot * 0.75
                sag = 6 * math.sin(t * 3 + k)
                ym = (yt + yb) / 2
                fb.line(x, yt, x + sag, ym, SLIME_L, 4, 170)
                fb.line(x + sag, ym, x, yb, SLIME_L, 3, 170)
                fb.disc(x + sag, ym + 4, 4, SLIME_L, 170)
        if mood in ("yuck", "hawk"):
            for k in range(4):
                ph = (t * 2.5 + k * 0.25) % 1.0
                fb.disc(MX - 120 + k * 80, MY - 8 - ph * 26, 5 + ph * 7, SLIME_L, int(220 * (1 - ph)))
        # drool at the corners
        for k in range(2):
            x = MX + (-1 if k == 0 else 1) * (rx * 0.9)
            y = MY + bot * 0.35
            L = self.drool[k]
            sw = math.sin(t * 2 + k) * 6
            fb.line(x, y, x + sw, y + L, SLIME_D, 11, 210)
            fb.line(x, y, x + sw, y + L, SLIME_L, 6, 230)
            fb.disc(x + sw, y + L, 7 + L * 0.06, SLIME_D, 230)
            fb.disc(x + sw, y + L, 5 + L * 0.06, SLIME_L, 240)

    def draw_hud(self, fb):
        fb.text("%06d" % self.score, 30, 32, 0x10300A, 4)
        fb.text("%06d" % self.score, 28, 30, 0xFFFFFF, 4)
        mult = self.mult()
        if mult > 1:
            fb.text("x%d" % mult, 236, 34, 0xFFE040, 3)
        label = "PRUNING" if self.mode == "prune" else "ROUND %d" % self.round
        fb.text(label, 31, 81, 0x10300A, 2)
        fb.text(label, 30, 80, 0xFFFFFF, 2)
        for k in range(self.hearts):
            heart(fb, W - 136 - k * 44, 62, 16, 0xFF3A5A, 0x5A0A1A)
        if self.has_shears:
            shears(fb, W - 150, 122, 3.1416, 0.25, 30)
        if self.grabbed is not None:
            x, y, gt = self.grabbed
            k = gt / 0.7
            shears(fb, x + (W - 150 - x) * k, y + (122 - y) * k, 1.5708 + 1.57 * k, 0.25, 70 - 40 * k)
        if self.banner > 0:
            a = min(1.0, self.banner * 2, (2.8 - self.banner) * 4)
            neon_text(fb, self.banner_title, 470, scale(0xFFFFFF, a), 8, glow=False)
            text_center(fb, self.banner_sub, 560, scale(0x10300A, a), 3, W // 2 + 2)
            text_center(fb, self.banner_sub, 558, scale(0xFFF2A0, a), 3)
            if self.hint:
                for k, line in enumerate(self.hint):
                    sc = 3 if len(line) * 24 < W - 40 else 2
                    text_center(fb, line, 640 + k * 44, scale(0x10300A, a), sc, W // 2 + 2)
                    text_center(fb, line, 638 + k * 44, scale(0xFFFFFF, a), sc)


# ------------------------------------------------------------------ the card

_prev = {}


def preview(fb, x, y, w, h, t):
    """The menu card: a tree goes up, an apple falls into the mouth."""
    p = _prev.get((w, h))
    if p is None:
        p = _prev[(w, h)] = fbdev.FB(None, w, h)
    off = int(t * 50) % 40
    for k in range(-1, h // 20 + 2):
        p.rect(0, k * 20 - off, w, 20, GRASS if k % 2 else GRASS2)
    for k in range(2):
        span = h + 260
        ty = h + 150 - ((t * 50 + k * span / 2) % span)
        tx = w * (0.3 if k else 0.7)
        p.quad(tx - 14, ty, tx + 14, ty, tx + 7, ty - 70, tx - 7, ty - 70, 0xD07A2C)
        for dx, dy, r in ((0, -110, 52), (-48, -84, 38), (48, -84, 38), (-30, -140, 36), (32, -142, 36)):
            p.disc(tx + dx, ty + dy, r + 3, 0x1E4A1A)
        for dx, dy, r in ((0, -110, 52), (-48, -84, 38), (48, -84, 38), (-30, -140, 36), (32, -142, 36)):
            p.disc(tx + dx, ty + dy, r, 0x4FAF3C)
        for dx, dy in ((-40, -90), (20, -130), (36, -80), (-12, -150)):
            p.disc(tx + dx, ty + dy, 10, 0xE8352B)
            p.disc(tx + dx - 3, ty + dy - 3, 3, 0xFFFFFF)
    # an apple drops, over and over
    ph = (t * 0.8) % 1.0
    ay = 20 + ph * ph * (h - 40)
    p.disc(w // 2, ay, 13, 0x5A0A0A)
    p.disc(w // 2, ay, 11, 0xE8352B)
    p.disc(w // 2 + 2, ay - 14, 2, 0x6A3A14)
    # the head and its mouth
    p.disc(w // 2, h + 560, 600, BODY_OUT)
    p.disc(w // 2, h + 560, 596, BODY)
    o = 0.3 + 0.7 * ph
    oval(p, w // 2, h - 18, 70, 3 + 6 * o, 5 + 10 * o, 0xD8336A, 20)
    oval(p, w // 2, h - 18, 64, 1 + 5 * o, 3 + 8 * o, 0x4A0A1E, 20)
    for ex in (w // 2 - 120, w // 2 + 120):
        p.disc(ex, h - 44, 16, BODY_OUT)
        p.disc(ex, h - 44, 13, 0xFFFFFF)
        p.disc(ex, h - 44 - 5 + ph * 8, 6, 0x1A1030)
    fb.blit(p, x, y)
