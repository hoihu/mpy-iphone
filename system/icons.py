# App icons. An app brings its own as a few lines of text, a shape a line, on
# a square of 100 x 100 (x to the right, y down, fractions allowed): ICON
# below the APP line of a module in apps/, icon.txt in a package. So it can be
# drawn without loading the app, and is sharp at every size.
#
#   tile TOP [BOTTOM]                 the ground, one colour or a gradient
#   disc X Y R COLOR
#   ring X Y R WIDTH COLOR            R is the outer radius
#   arc X Y R WIDTH FROM TO COLOR     degrees, 0 is to the right, 90 down
#   line WIDTH COLOR X Y X Y ...      round ends and corners
#   box X Y W H R COLOR               R rounds its corners
#   poly COLOR X Y X Y X Y ...        convex
#   glow X Y R COLOR                  soft light, added
#   day X Y H COLOR GROUND            today's day of the month, 1 to 31, H high,
#                                     centred on X, on a ground of one colour
#   weekday X Y H COLOR GROUND        the same: MON to SUN
#
# Colours are six hex digits, # starts a comment. The tile's own corners are
# rounded here. An app without an icon, or with one that cannot be read, gets
# a tile in its colour with its initial.
import math
import time

import fbdev

SMALL, MID, LARGE = 76, 104, 132    # in the launcher: on the strip, in the dock, in the grid
DIMMED = 0x0A1020
_done = {}          # (icon, colour, size, dim, the day if it shows it): FB
_bad = set()        # icons that cannot be read


@micropython.viper
def _shrink(dst, dst_stride: int, src, src_stride: int, w: int, h: int, k: int):
    """dst (w x h pixels) from src, k times as large: each pixel the mean of
    k x k."""
    d0 = ptr8(dst)
    s0 = ptr8(src)
    n = k * k
    y = 0
    while y < h:
        d = ptr32(int(d0) + y * dst_stride)
        x = 0
        while x < w:
            rb = 0
            g = 0
            j = 0
            while j < k:
                s = ptr32(int(s0) + (y * k + j) * src_stride + x * k * 4)
                i = 0
                while i < k:
                    v = int(s[i])
                    rb += v & 0xFF00FF
                    g += v & 0x00FF00
                    i += 1
                j += 1
            d[x] = (((rb >> 16) // n) << 16) | (((g >> 8) // n) << 8) | ((rb & 0xFFFF) // n)
            x += 1
        y += 1


def shrink(src, k):
    """A picture as a new FB, k times smaller."""
    out = fbdev.FB(None, src.width // k, src.height // k)
    _shrink(out, out.stride, src, src.stride, out.width, out.height, k)
    return out


def _mix(c0, c1, t):
    out = 0
    for s in (16, 8, 0):
        a = (c0 >> s) & 255
        out |= int(a + (((c1 >> s) & 255) - a) * t) << s
    return out


def _line(fb, u, w, color, p):
    w = max(1, int(w * u))
    for i in range(0, len(p), 2):
        if i:
            fb.line(int(p[i - 2] * u), int(p[i - 1] * u), int(p[i] * u), int(p[i + 1] * u), color, w)
        fb.disc(int(p[i] * u), int(p[i + 1] * u), w // 2, color)


DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
_INK = {"clock": (39, 98), "sans_lg": (11, 28)}     # where the capitals and digits are: from the top, and how high


def _date(fb, u, what, x, y, h, color, ground):
    """Today, in an icon. The letters are scaled to the height wanted."""
    t = time.localtime()
    if t[0] < 2025:
        return                          # the clock is not set yet: better none than a wrong one
    text, font = ("%d" % t[2], "clock") if what == "day" else (DAYS[t[6]], "sans_lg")
    top, ink = _INK[font]
    w = fb.measure(text, font)[0]
    pic = fbdev.FB(None, w, ink)
    pic.fill(ground)
    pic.text(text, 0, -top, color, 1, None, font)
    k = h * u / ink
    fb.sblit(pic, int(x * u - w * k / 2), int(y * u), int(w * k), int(h * u), 0)
    pic.close()


def changes(info):
    """Whether an app's icon is another one tomorrow."""
    return any(line.startswith(("day ", "weekday ")) for line in (info.get("icon") or "").split("\n"))


def _shape(fb, u, what, a):
    """One line of an icon; u pixels are one of its hundred units."""
    def n(i):
        return int(float(a[i]) * u)

    def color(i):
        return int(a[i], 16)

    if what == "tile":
        fb.gradient(0, 0, fb.width, fb.height, color(0), color(-1))
    elif what == "disc":
        fb.disc(n(0), n(1), n(2), color(3))
    elif what == "ring":
        fb.ring(n(0), n(1), n(2), n(3), color(4))
    elif what == "arc":
        x, y, r, w, a0, a1 = [float(v) for v in a[:6]]
        r -= w / 2
        steps = max(2, int(abs(a1 - a0) / 6))
        p = []
        for i in range(steps + 1):
            t = math.radians(a0 + (a1 - a0) * i / steps)
            p += (x + r * math.cos(t), y + r * math.sin(t))
        _line(fb, u, w, color(6), p)
    elif what == "line":
        _line(fb, u, float(a[0]), color(1), [float(v) for v in a[2:]])
    elif what == "box":
        fb.rrect(n(0), n(1), n(2), n(3), n(4), color(5))
    elif what == "poly":
        p = [n(i) for i in range(1, len(a))]
        for i in range(2, len(p) - 2, 2):
            fb.tri(p[0], p[1], p[i], p[i + 1], p[i + 2], p[i + 3], color(0))
    elif what == "glow":
        fb.glow(n(0), n(1), n(2), color(3))
    elif what in ("day", "weekday"):
        _date(fb, u, what, float(a[0]), float(a[1]), float(a[2]), color(3), color(4))
    else:
        raise ValueError(what)


def _render(icon, color, size, dim):
    """The tile as an FB, black outside its round corners."""
    k = 4 if size < 100 else 3
    big = size * k
    fb = fbdev.FB(None, big, big)
    fb.gradient(0, 0, big, big, _mix(color, 0xFFFFFF, 0.08), _mix(color, 0, 0.45))
    for line in (icon or "").split("\n"):
        a = line.split("#")[0].split()
        if a:
            _shape(fb, big / 100, a[0], a[1:])
    if dim:
        fb.blend(0, 0, big, big, DIMMED, 190)
    r = radius(size) * k
    for y in range(r):
        d = r - y - 0.5
        x = int(r - math.sqrt(r * r - d * d) + 0.5)
        for yy in (y, big - 1 - y):
            fb.rect(0, yy, x, 1, 0)
            fb.rect(big - x, yy, x, 1, 0)
    out = shrink(fb, k)
    fb.close()
    return out


def radius(size):
    return size * 9 // 40


def tile(info, size, dim=False):
    """The icon of an app (its manifest: title, color, icon), made once."""
    icon = info.get("icon")
    if icon in _bad:
        icon = None
    key = (icon, info["color"], size, dim, time.localtime()[:3] if icon and changes(info) else None)
    if key not in _done:
        try:
            made = _render(icon, info["color"], size, dim)
        except (ValueError, IndexError, TypeError) as e:
            print("the icon of", info["title"], "cannot be read:", repr(e))
            _bad.add(icon)
            return tile(info, size, dim)
        if len(_done) >= 100:
            _done.clear()
        _done[key] = made
    return _done[key]


def draw(fb, x, y, size, info, dim=False):
    made = tile(info, size, dim)
    # What is behind shows through the corners' soft edge: a hole, and the
    # tile's light added to it.
    fb.rrect(x, y, size, size, radius(size), 0)
    fb.blit(made, x, y, 2)
    if not info.get("icon") or info["icon"] in _bad:
        letter = info["title"][:1].upper()
        font = "sans_lg" if size >= 96 else "sans"
        tw, th = fb.measure(letter, font)
        fb.text(letter, x + (size - tw) // 2, y + (size - th) // 2, 0x4A5A78 if dim else 0xFFFFFF, 1, None, font)
