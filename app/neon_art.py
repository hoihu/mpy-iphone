# Artwork for NEON DRIVE (game_neon.py), rendered once into sprites:
# the four zones' skies, backdrops and roadside props, the sun, and the cars.
#
# Sprites use black as "transparent" (fbdev blit/sblit mode 1), so nothing
# opaque in them may be pure 0x000000.
import math

import fbdev
from gamekit import W, mix, scale, uniform, rnd

HY = 560             # horizon line on screen (shared with game_neon)

# Each zone of the lap: its name, sky gradient (top to horizon), haze (the
# fog colour toward the horizon), ground and road stripes, rumble strips,
# lane marks, an optional ground grid colour, and its roadside props.
ZONES = (
    {"name": "SUNSET BEACH",
     "sky": (0x241860, 0x7A3AA0, 0xFF6A8A, 0xFFC27A), "haze": 0xFFB894,
     "ground": (0xF4B07C, 0xEAA06C), "road": (0x544462, 0x5E4E6E),
     "rumble": (0xFF3A5A, 0xFFF4F0), "lane": 0xFFFFFF, "grid": None,
     "props": ("palm", "palm", "umbrella", "hut")},
    {"name": "NEON CITY",
     "sky": (0x070320, 0x1A0A4A, 0x4A1A8A, 0xD0388A), "haze": 0x7A3A9A,
     "ground": (0x3A1E70, 0x44247E), "road": (0x2C2448, 0x342C54),
     "rumble": (0x05D9E8, 0xFF2A9A), "lane": 0x05D9E8, "grid": 0x40F0FF,
     "props": ("tower", "tower", "lamp", "board")},
    {"name": "CRYSTAL DESERT",
     "sky": (0x3A0A40, 0xA02A5A, 0xFF6A3A, 0xFFD27A), "haze": 0xFFAE6A,
     "ground": (0xF09048, 0xE4803C), "road": (0x56384A, 0x604254),
     "rumble": (0xFFFFFF, 0xFF4A2A), "lane": 0xFFE070, "grid": None,
     "props": ("cactus", "cactus", "crystal", "pyramid")},
    {"name": "EMERALD HILLS",
     "sky": (0x1A5AC8, 0x3A8AE8, 0x7AC8F4, 0xD0F2FF), "haze": 0xC0EAF8,
     "ground": (0x52CC76, 0x46BE6A), "road": (0x5A5A6C, 0x64647A),
     "rumble": (0xFF2A3A, 0xFFFFFF), "lane": 0xFFFFFF, "grid": None,
     "props": ("tree", "tree", "flowers", "mill")},
)

# Car styles for traffic, with their colours
TRAFFIC = (("coupe", 0xE01E3A), ("coupe", 0xF2F2F6), ("truck", 0x2A6AD0), ("van", 0xF0C020),
           ("convertible", 0x22C07A), ("police", 0x14141C), ("coupe", 0x8A3AF0), ("coupe", 0x05C8E0))

# Where each style's tail lights sit, as fractions of the sprite (x, y)
LIGHTS = {
    "coupe": ((0.24, 0.585), (0.76, 0.585)),
    "convertible": ((0.24, 0.585), (0.76, 0.585)),
    "police": ((0.24, 0.585), (0.76, 0.585)),
    "player": ((0.24, 0.585), (0.76, 0.585)),
    "truck": ((0.08, 0.45), (0.92, 0.45)),
    "van": ((0.08, 0.5), (0.92, 0.5)),
}

CAR_W, CAR_H = 320, 210     # car design space; ground at y = 204


def _sky(z):
    cols = z["sky"]
    sky = fbdev.FB(None, W, HY + 4)
    n = len(cols) - 1
    seg_h = (HY + 4) // n
    for i in range(n):
        h = seg_h + 1 if i < n - 1 else HY + 4 - i * seg_h
        sky.gradient(0, i * seg_h, W, h, cols[i], cols[i + 1])
    if z["name"] == "EMERALD HILLS":
        # fluffy clouds
        for i in range(7):
            cx, cy = uniform(0, W), uniform(60, HY * 0.6)
            for k in range(6):
                sky.disc(cx + uniform(-70, 70), cy + uniform(-14, 14), uniform(24, 46), 0xF4FAFF, 200)
    else:
        for i in range(90 if z["name"] == "NEON CITY" else 40):
            y = int(uniform(0, HY * 0.5))
            b = int(uniform(90, 230))
            sky.rect(int(uniform(0, W)), y, 2 if b > 190 else 1, 2 if b > 190 else 1, (b << 16) | (b << 8) | 255)
    return sky


def _backdrop(z):
    """Horizon scenery, tileable horizontally (twice the screen wide)."""
    mw, mh = W * 2, 230
    fb = fbdev.FB(None, mw, mh)
    name = z["name"]
    if name == "SUNSET BEACH":
        # an island or two, then the sea the sun sets into
        for cx, w, h in ((300, 260, 50), (980, 380, 70), (1300, 160, 34)):
            fb.tri(cx - w / 2, mh - 44, cx + w / 2, mh - 44, cx + w * 0.1, mh - 44 - h, 0x5A2A6A)
        fb.gradient(0, mh - 46, mw, 46, 0x6A4AB0, 0x3A3A8A)
        for i in range(160):
            y = int(uniform(mh - 44, mh))
            fb.rect(int(uniform(0, mw)), y, int(uniform(10, 40)), 2, mix(0xFFC0A0, 0x8A7AE0, rnd()))
    elif name == "NEON CITY":
        x = 0
        while x < mw:
            w = int(uniform(40, 110))
            h = int(uniform(60, 210))
            col = mix(0x1A0E3A, 0x2A1650, rnd())
            fb.rect(x, mh - h, w, h, col)
            for wy in range(mh - h + 8, mh - 6, 12):
                for wx in range(x + 6, x + w - 6, 10):
                    if rnd() < 0.35:
                        fb.rect(wx, wy, 4, 5, (0xFFD27A, 0x40F0FF, 0xFF6AD0)[int(rnd() * 3)])
            if rnd() < 0.4:
                fb.rect(x + w // 2, mh - h - 24, 3, 24, 0x2A1650)
                fb.disc(x + w // 2 + 1, mh - h - 26, 3, 0xFF3040)
            x += w + int(uniform(0, 8))
    elif name == "CRYSTAL DESERT":
        for layer, (col, base, amp) in enumerate(((0xC0503A, 70, 50), (0x9A3A3A, 30, 40))):
            prev = None
            for i in range(0, mw + 20, 20):
                y = mh - base - (math.sin(i * 0.006 * (layer + 1) + layer) * 0.5 + 0.5) * amp
                if prev is not None:
                    fb.quad(prev[0], prev[1], i, y, i, mh, prev[0], mh, col)
                prev = (i, y)
        for cx in (200, 700, 1200):
            w = uniform(140, 220)
            h = uniform(60, 100)
            fb.quad(cx - w / 2, mh - 40, cx - w / 2 + 30, mh - 40 - h, cx + w / 2 - 30, mh - 40 - h, cx + w / 2,
                    mh - 40, 0x7A2A3A)
            fb.rect(int(cx - w / 2 + 30), int(mh - 40 - h), int(w - 60), 4, 0xFF8A5A)
    else:
        for layer, (col, base, amp, n) in enumerate(((0x4A7AB0, 100, 110, 8), (0x2A8A5A, 30, 80, 7))):
            pts = [(i * mw / n, mh - base - uniform(0.3, 1.0) * amp) for i in range(n)]
            pts.append((mw, pts[0][1]))
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[i + 1]
                xm = (x0 + x1) / 2
                ym = max(y0, y1) + uniform(20, 50)
                for ax, ay, bx, by in ((x0, y0, xm, ym), (xm, ym, x1, y1)):
                    fb.quad(ax, ay, bx, by, bx, mh, ax, mh, col)
                if layer == 0:
                    # snow caps
                    fb.tri(x0 - 26, y0 + 30, x0 + 26, y0 + 30, x0, y0, 0xF4FAFF)
    return fb


def _clouds(dark, light):
    """A ceiling of cloud for rain or snow, tileable horizontally (twice the
    screen wide): billows hanging from the top of the sky, lit from below."""
    mw, mh = W * 2, 300
    fb = fbdev.FB(None, mw, mh)
    fb.rect(0, 0, mw, 90, dark)
    for i in range(46):
        x = i * mw / 46 + uniform(-20, 20)
        cy = uniform(70, 170)
        r = uniform(50, 95)
        for cx in (x - mw, x, x + mw):     # wrapped, so the tiles meet
            fb.disc(cx, cy, r, dark)
            fb.disc(cx, cy + r * 0.3, r * 0.7, mix(dark, light, 0.35))
            fb.disc(cx + r * 0.2, cy + r * 0.55, r * 0.45, mix(dark, light, 0.7))
    return fb


def _sun(top, bottom):
    S = 340
    r = 160
    fb = fbdev.FB(None, S, S)
    cx = cy = S // 2
    for yy in range(cy - r, cy + r):
        dy = yy + 0.5 - cy
        if dy * dy >= r * r:
            continue
        f = (yy - (cy - r)) / (2.0 * r)
        # horizontal gaps that widen toward the bottom
        if f > 0.42:
            k = (f - 0.42) / 0.58
            if (yy - cy) % 20 < int(1 + k * 7):
                continue
        hw = math.sqrt(r * r - dy * dy)
        fb.rect(int(cx - hw), yy, int(2 * hw), 1, mix(top, bottom, f ** 1.2))
    return fb


# ----------------------------------------------------------------- props
def _palm():
    s = fbdev.FB(None, 260, 440)
    x, w = 150.0, 30.0
    for i in range(12):
        y0 = 440 - i * 28
        y1 = y0 - 30
        x1 = x - 1.6 * i * 0.7
        s.quad(x - w / 2, y0, x + w / 2, y0, x1 + w * 0.44, y1, x1 - w * 0.44, y1, 0x8A5A3A)
        s.quad(x + w * 0.1, y0, x + w / 2, y0, x1 + w * 0.44, y1, x1 + w * 0.05, y1, 0x6A4028)
        s.rect(int(x1 - w * 0.44), int(y1), int(w * 0.88), 3, 0xB07A50)
        x, w = x1, w * 0.95
    tx, ty = x, 440 - 12 * 28
    for i in range(11):
        a = -math.pi * 1.05 + i * math.pi * 1.1 / 10
        ln = uniform(110, 135)
        droop = 0.55 + 0.35 * abs(math.cos(a))
        mx, my = tx + math.cos(a) * ln * 0.5, ty + math.sin(a) * ln * 0.35 - 14
        ex, ey = tx + math.cos(a) * ln, ty + math.sin(a) * ln * 0.3 + ln * droop * 0.45
        nx, ny = -math.sin(a) * 10, math.cos(a) * 4
        s.quad(tx, ty, mx + nx, my - ny - 7, ex, ey, mx - nx, my + ny + 7, 0x1E8A3E)
        s.tri(tx, ty, mx + nx, my - ny - 7, ex, ey, 0x3CC060)
        s.line(tx, ty, ex, ey, 0x0E5A26, 2)
    for k in range(3):
        s.disc(tx + (k - 1) * 9, ty + 8, 8, 0x6A3A1A)
    return s


def _umbrella():
    s = fbdev.FB(None, 300, 260)
    s.rect(146, 70, 8, 190, 0xE0E0E8)
    for i in range(8):
        a0 = math.pi + i * math.pi / 8
        a1 = a0 + math.pi / 8
        s.tri(150, 40, 150 + math.cos(a0) * 140, 90 + math.sin(a0) * 40 + 30,
              150 + math.cos(a1) * 140, 90 + math.sin(a1) * 40 + 30, 0xFF3A5A if i % 2 else 0xFFF4F0)
    s.quad(30, 230, 270, 230, 290, 258, 10, 258, 0x40B0E0)
    s.rect(30, 236, 240, 6, 0xFFFFFF)
    return s


def _hut():
    s = fbdev.FB(None, 360, 300)
    s.rect(60, 140, 240, 160, 0xC08A5A)
    for y in range(150, 300, 18):
        s.rect(60, y, 240, 3, 0x9A6A40)
    s.rect(150, 200, 60, 100, 0x5A3A2A)
    s.tri(20, 150, 340, 150, 180, 30, 0xE0B060)
    s.tri(40, 150, 320, 150, 180, 50, 0xF0C878)
    s.rect(80, 170, 50, 36, 0x40C0F0)
    s.rect(230, 170, 50, 36, 0x40C0F0)
    s.text("SURF", 132, 100, 0xFF3A5A, 3)
    return s


def _tower():
    s = fbdev.FB(None, 300, 760)
    s.rect(20, 60, 260, 700, 0x22164A)
    s.rect(20, 60, 60, 700, 0x2E1E5E)
    s.rect(270, 60, 10, 700, 0x16102E)
    for y in range(80, 750, 22):
        for x in range(34, 266, 22):
            if rnd() < 0.55:
                s.rect(x, y, 12, 12, (0xFFD27A, 0x40F0FF, 0xFF6AD0, 0x9AE0FF)[int(rnd() * 4)])
            else:
                s.rect(x, y, 12, 12, 0x2A1E56)
    s.rect(20, 52, 260, 10, 0xFF2A9A)
    s.rect(146, 0, 8, 56, 0x3A2A6A)
    s.disc(150, 4, 6, 0xFF3040)
    return s


def _lamp():
    s = fbdev.FB(None, 90, 480)
    s.rect(40, 40, 10, 440, 0x2A2440)
    s.rect(44, 40, 3, 440, 0x5A4A80)
    s.quad(45, 40, 88, 26, 88, 36, 45, 50, 0x2A2440)
    s.rect(64, 34, 26, 10, 0xFFE8C0)
    return s


def _board():
    s = fbdev.FB(None, 380, 240)
    s.rect(60, 150, 14, 90, 0x2A2440)
    s.rect(306, 150, 14, 90, 0x2A2440)
    s.rect(4, 4, 372, 150, 0x0C0820)
    s.frame(4, 4, 372, 150, 0x05D9E8, 5)
    s.frame(14, 14, 352, 130, 0xFF2A9A, 2)
    s.text("MICRO", 46, 30, 0xFF2A9A, 5)
    s.text("PYTHON", 30, 82, 0x05D9E8, 5)
    return s


def _cactus():
    s = fbdev.FB(None, 200, 320)
    g, gl, gd = 0x2A9A4A, 0x5ADA7A, 0x1A6A34
    s.rect(80, 40, 44, 280, g)
    s.disc(102, 40, 22, g)
    s.rect(84, 40, 10, 280, gl)
    s.rect(112, 40, 8, 280, gd)
    for side, y0, h in ((-1, 150, 70), (1, 110, 90)):
        x0 = 102 + side * 22
        x1 = 102 + side * 70
        s.rect(min(x0, x1), y0, abs(x1 - x0), 26, g)
        s.rect(x1 - 13, y0 - h, 26, h + 26, g)
        s.disc(x1, y0 - h, 13, g)
        s.rect(x1 - 9, y0 - h, 6, h + 20, gl)
    for i in range(14):
        s.rect(int(uniform(80, 124)), int(uniform(50, 300)), 3, 3, 0xF0F0C0)
    return s


def _pyramid():
    s = fbdev.FB(None, 600, 360)
    s.tri(0, 356, 300, 4, 300, 356, 0xF0B060)
    s.tri(300, 4, 600, 356, 300, 356, 0xB06A3A)
    for i in range(1, 12):
        y = 4 + i * 32
        hw = (y - 4) * 300 / 352
        s.line(300 - hw, y, 300 + hw, y, 0x9A5A30, 2)
    s.rect(280, 300, 40, 56, 0x5A2A1A)
    return s


def _crystal():
    s = fbdev.FB(None, 260, 340)
    for cx, w, h, col in ((130, 70, 320, 0x40E0FF), (70, 50, 200, 0x9A7AFF), (196, 54, 240, 0x40F0C0)):
        s.quad(cx, 340 - h, cx + w / 2, 340 - h * 0.8, cx + w / 2, 340, cx - w / 2, 340, col)
        s.quad(cx, 340 - h, cx - w / 2, 340 - h * 0.8, cx - w / 2, 340, cx, 340, scale(col, 0.6))
        s.line(cx, 340 - h, cx, 340, 0xFFFFFF, 2, 180)
    return s


def _tree():
    s = fbdev.FB(None, 300, 360)
    s.quad(136, 360, 164, 360, 158, 180, 142, 180, 0x7A4A2A)
    for cx, cy, r, col in ((150, 150, 110, 0x1E8A3E), (90, 190, 70, 0x1E8A3E), (210, 190, 70, 0x1E8A3E),
                           (130, 120, 70, 0x34B058), (180, 150, 60, 0x2AA04E), (120, 90, 40, 0x5AD87A)):
        s.disc(cx, cy, r, col)
    return s


def _flowers():
    s = fbdev.FB(None, 300, 120)
    s.disc(150, 100, 60, 0x2A9A4A)
    s.rect(60, 90, 180, 30, 0x2A9A4A)
    for i in range(30):
        s.disc(uniform(70, 230), uniform(60, 110), 7, (0xFF4A8A, 0xFFE040, 0xFFFFFF, 0xC060FF)[i % 4])
    return s


def _mill():
    s = fbdev.FB(None, 300, 460)
    s.quad(120, 460, 180, 460, 166, 120, 134, 120, 0xF0F0F4)
    s.quad(150, 460, 180, 460, 166, 120, 150, 120, 0xC8C8D4)
    s.rect(136, 360, 28, 50, 0x5A3A2A)
    s.disc(150, 120, 12, 0x3A3A44)
    for i in range(4):
        a = i * 1.5708 + 0.4
        s.line(150, 120, 150 + math.cos(a) * 140, 120 + math.sin(a) * 140, 0xFFFFFF, 14)
        s.line(150, 120, 150 + math.cos(a) * 140, 120 + math.sin(a) * 140, 0xFF3A3A, 4)
    return s


def _gate(text, col):
    s = fbdev.FB(None, 600, 260)
    s.rect(0, 30, 26, 230, 0x2A2440)
    s.rect(574, 30, 26, 230, 0x2A2440)
    s.rect(4, 30, 18, 230, 0x5A4A80)
    s.rect(578, 30, 18, 230, 0x5A4A80)
    s.rect(0, 0, 600, 62, 0x0C0820)
    s.frame(0, 0, 600, 62, col, 5)
    w = len(text) * 8 * 4
    sc = 4 if w <= 560 else 3
    w = len(text) * 8 * sc
    s.text(text, (600 - w) // 2, 31 - 4 * sc, col, sc)
    return s


PROP_MAKERS = {"palm": _palm, "umbrella": _umbrella, "hut": _hut, "tower": _tower, "lamp": _lamp,
               "board": _board, "cactus": _cactus, "pyramid": _pyramid, "crystal": _crystal,
               "tree": _tree, "flowers": _flowers, "mill": _mill}

# world width of each prop (sprite pixels scale to this), and how far from
# the road centre it stands (in road half-widths)
PROP_SIZE = {"palm": 640, "umbrella": 520, "hut": 1300, "tower": 1450, "lamp": 150, "board": 1500,
             "cactus": 460, "pyramid": 4200, "crystal": 560, "tree": 1000, "flowers": 560, "mill": 1100,
             "gate": 2860, "check": 2860}
PROP_OFFSET = {"palm": (1.35, 2.2), "umbrella": (1.6, 2.6), "hut": (2.2, 3.0), "tower": (2.0, 2.9),
               "lamp": (1.3, 1.45), "board": (2.0, 2.4), "cactus": (1.4, 2.6), "pyramid": (4.5, 7.0),
               "crystal": (1.5, 2.6), "tree": (1.5, 2.8), "flowers": (1.3, 2.0), "mill": (2.4, 3.6)}


# ------------------------------------------------------------------ cars
def draw_car(fb, ox, oy, sc, style, col, yaw=0.0):
    """A car seen from behind, in a 320 x 210 design space (ground at 204),
    drawn at (ox, oy) scaled by sc. yaw (-1..1) turns it: the higher parts
    shift sideways and one flank shows."""
    K = 46.0 * yaw

    def P(x, y):
        return ox + (x + K * (204 - y) / 204.0) * sc, oy + y * sc

    def quad(pts, c, a=255):
        q = [P(x, y) for x, y in pts]
        fb.quad(q[0][0], q[0][1], q[1][0], q[1][1], q[2][0], q[2][1], q[3][0], q[3][1], c, a)

    def rect(x, y, w, h, c, a=255):
        quad(((x, y), (x + w, y), (x + w, y + h), (x, y + h)), c, a)

    def grad(x, y, w, h, c0, c1, steps=10):
        for k in range(steps):
            rect(x, y + h * k / steps, w, h / steps + 0.8, mix(c0, c1, k / (steps - 1.0)))

    def line(x0, y0, x1, y1, c, wd, a=255):
        p0, p1 = P(x0, y0), P(x1, y1)
        fb.line(p0[0], p0[1], p1[0], p1[1], c, wd * sc, a)

    def disc(x, y, r, c, a=255):
        p = P(x, y)
        fb.disc(p[0], p[1], r * sc, c, a)

    hi = mix(col, 0xFFFFFF, 0.45)
    lo = scale(col, 0.42)
    dark = scale(col, 0.25) or 0x080808
    if col < 0x303030:          # black cars still need visible shading
        hi, lo, dark = 0x5A5A6A, 0x18181E, 0x0C0C10
    glass0, glass1 = 0x2A3450, 0x0C1020
    chrome = 0xD4DAE6

    # shadow and tyres
    quad(((4, 194), (316, 194), (326, 208), (-6, 208)), 0x08060C)
    for tx in (14, 248):
        rect(tx, 150, 58, 54, 0x101014)
        rect(tx + 4, 154, 50, 4, 0x26262E)
        rect(tx + 4, 196, 50, 4, 0x26262E)

    if style == "truck":
        # cab rear window above a tall tailgate
        quad(((70, 6), (250, 6), (258, 64), (62, 64)), dark)
        grad(84, 14, 152, 44, glass0, glass1, 6)
        quad(((110, 14), (134, 14), (114, 58), (90, 58)), 0xFFFFFF, 40)
        rect(10, 60, 300, 112, col)
        grad(16, 66, 288, 100, hi, lo, 12)
        rect(10, 60, 300, 6, mix(col, 0xFFFFFF, 0.65))
        for x in (14, 290):
            rect(x, 66, 16, 64, 0xD0102A)
            rect(x + 3, 70, 10, 8, 0xFF8A9A)
        rect(80, 100, 160, 34, scale(col, 0.7))
        fb_text(fb, P, sc, "MPY", 118, 106, mix(col, 0xFFFFFF, 0.7), 3)
        rect(130, 140, 60, 16, 0xEAEAF2)
        rect(12, 164, 296, 14, chrome)
        rect(12, 176, 296, 8, 0x30303A)
    elif style == "van":
        rect(8, 6, 304, 170, col)
        grad(14, 10, 292, 160, hi, lo, 14)
        rect(158, 10, 4, 160, scale(col, 0.5))
        for wx in (34, 178):
            grad(wx, 26, 108, 44, glass0, glass1, 6)
            quad(((wx + 20, 26), (wx + 40, 26), (wx + 24, 70), (wx + 4, 70)), 0xFFFFFF, 40)
        for x in (12, 292):
            rect(x, 84, 16, 62, 0xD0102A)
            rect(x + 3, 88, 10, 8, 0xFF8A9A)
        rect(132, 120, 56, 18, 0xEAEAF2)
        rect(10, 160, 300, 14, 0x30303A)
        rect(10, 158, 300, 4, chrome)
    else:
        open_top = style in ("convertible", "player")
        if open_top:
            # windshield frame and glass (the farthest part)
            quad(((62, 14), (258, 14), (286, 70), (34, 70)), 0x6A8AC8, 50)
            line(62, 14, 258, 14, chrome, 4)
            line(62, 14, 34, 70, chrome, 4)
            line(258, 14, 286, 70, chrome, 4)
            # seats and occupants
            for sx in (110, 210):
                rect(sx - 36, 50, 72, 44, 0x3A1018)
                rect(sx - 20, 40, 40, 16, 0x4A1A22)
            # driver: dark hair, arms up to the wheel
            rect(84, 62, 52, 30, 0x2A4AA8)
            line(88, 68, 96, 40, 0x2A4AA8, 9)
            line(132, 68, 126, 40, 0x2A4AA8, 9)
            disc(110, 36, 22, 0x1A1A22)
            disc(96, 40, 6, 0xE8B090)
            disc(126, 40, 6, 0xE8B090)
            disc(110, 46, 17, 0x3A2418)
            disc(114, 40, 7, 0x5A3A24)
            # passenger: pink top, blond hair (the streaming part is drawn live)
            rect(184, 62, 52, 30, 0xFF4F9A)
            disc(210, 46, 18, 0xF2C84A)
            disc(205, 41, 8, 0xFFE08A)
        else:
            # coupe cabin: roof, pillars and a rear window with a reflection
            quad(((66, 8), (254, 8), (292, 74), (28, 74)), scale(col, 0.8) if col > 0x303030 else 0x2A2A34)
            quad(((82, 18), (238, 18), (266, 70), (54, 70)), glass1)
            grad(78, 20, 164, 50, glass0, glass1, 8)
            quad(((112, 20), (140, 20), (116, 70), (88, 70)), 0xFFFFFF, 46)
            quad(((150, 20), (160, 20), (136, 70), (126, 70)), 0xFFFFFF, 30)
            line(66, 8, 254, 8, hi, 3)
            if style == "police":
                rect(100, -4, 120, 12, 0x20202A)
                rect(104, -2, 54, 8, 0x501018)
                rect(162, -2, 54, 8, 0x101850)
        # rear deck, a little lighter, with a highlight along its edge
        quad(((26, 72), (294, 72), (310, 98), (10, 98)), mix(col, 0xFFFFFF, 0.18) if col > 0x303030 else 0x2A2A34)
        line(28, 73, 292, 73, 0xFFFFFF, 2, 140)
        quad(((60, 80), (260, 80), (268, 90), (52, 90)), 0xFFFFFF, 26)
        if style == "coupe":
            # spoiler on stands
            rect(40, 84, 10, 14, dark)
            rect(270, 84, 10, 14, dark)
            quad(((4, 72), (316, 72), (316, 84), (4, 84)), dark)
            line(4, 72, 316, 72, hi, 2)
        # the main tail panel: a vertical gradient, darker toward the flanks
        rect(8, 96, 304, 78, col)
        grad(14, 98, 292, 72, hi, lo, 12)
        rect(8, 96, 18, 78, 0x000000, 70)
        rect(294, 96, 18, 78, 0x000000, 70)
        if style == "police":
            rect(8, 96, 304, 12, 0xF4F4F8)
        # louvred light bar across the tail, lights behind the slats
        rect(22, 106, 276, 36, 0x120608)
        rect(28, 110, 92, 28, 0xC0102A)
        rect(200, 110, 92, 28, 0xC0102A)
        rect(124, 112, 72, 24, 0x2A0A10)
        for y in range(108, 142, 6):
            rect(22, y, 276, 2, 0x0A0406)
        # bumper, plate, diffuser and exhausts
        rect(12, 156, 296, 8, chrome)
        rect(12, 156, 296, 2, 0xFFFFFF)
        rect(126, 140, 68, 16, 0xEAEAF2)
        rect(126, 140, 68, 2, 0x9A9AB0)
        rect(22, 164, 276, 20, 0x16161C)
        for x in (60, 100, 220, 260):
            rect(x, 166, 4, 16, 0x2A2A32)
        for x in (128, 192):
            disc(x, 176, 9, 0x6A6A76)
            disc(x, 176, 5, 0x0C0C10)
        fb_text(fb, P, sc, "MPY", 140, 142, 0x101030, 1.5)

    # the flank that shows when the car turns
    if yaw > 0.06:
        quad(((10, 98), (10, 176), (10 - 40 * yaw, 172), (10 - 34 * yaw, 102)), scale(col, 0.55) if col > 0x303030
             else 0x1C1C24)
        rect(10 - 40 * yaw, 150, 40 * yaw, 50, 0x101014)
    elif yaw < -0.06:
        quad(((310, 98), (310, 176), (310 - 40 * yaw, 172), (310 - 34 * yaw, 102)), scale(col, 0.55) if col > 0x303030
             else 0x1C1C24)
        rect(310, 150, -40 * yaw, 50, 0x101014)


def fb_text(fb, P, sc, s, x, y, col, size):
    px, py = P(x, y)
    k = max(1, int(round(size * sc)))
    fb.text(s, int(px), int(py), col, k)


def car_sprite(style, col, sc=1.0, yaw=0.0):
    w, h = int((CAR_W + 60) * sc), int((CAR_H + 14) * sc)
    s = fbdev.FB(None, w, h)
    draw_car(s, 30 * sc, 10 * sc, sc, style, col, yaw)
    return s


PLAYER_SC = 1.25
PLAYER_YAWS = 9          # frames from yaw -1 to +1


class Art:
    def __init__(self):
        self.sky = [_sky(z) for z in ZONES]
        self.back = [_backdrop(z) for z in ZONES]
        self.sun = [_sun(0xFFF6A0, 0xFF3E88), _sun(0xFFF0A0, 0xFF2E88), _sun(0xFFFFC8, 0xFF7A2A),
                    _sun(0xFFFFF0, 0xFFE070)]
        self.props = {k: f() for k, f in PROP_MAKERS.items()}
        self.gates = [_gate("WELCOME TO " + z["name"], (0xFF3A5A, 0x05D9E8, 0xFFD23F, 0x2AE06A)[i])
                      for i, z in enumerate(ZONES)]
        self.check = _gate("CHECKPOINT", 0xFFD23F)
        self.cars = [car_sprite(st, c) for st, c in TRAFFIC]
        self.player = [car_sprite("player", 0xE0203C, PLAYER_SC, -1.0 + 2.0 * i / (PLAYER_YAWS - 1))
                       for i in range(PLAYER_YAWS)]
        # the light around each zone's sun, added onto the sky (blit mode 2)
        self.sun_glow = []
        for z in ZONES:
            g = fbdev.FB(None, 460, 460)
            g.glow(230, 230, 230, scale(z["haze"], 0.5), 170)
            self.sun_glow.append(g)
        self.rain_clouds = _clouds(0x2A2E3C, 0x5A6276)
        self.snow_clouds = _clouds(0x9AA2B0, 0xDCE2EA)


_art = None


def art():
    global _art
    if _art is None:
        _art = Art()
    return _art
