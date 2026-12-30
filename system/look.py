# How the home screen looks: its picture, the colours that go with it, and the
# few ways to paint on a picture (rounded glass, rounded cards, small copies).
#
# The pictures are pictures/PLACE-LIGHT.jpg, painted by tools/backgrounds:
# each place in four lights. With the setting home.light on "auto" the light
# is that of the hour: the sun's times are reckoned from the date, for the
# middle of Europe (no position is asked for). A photo of the album can be the
# picture too; it has one light.
#
#   p = look.picture()          # as the settings say: a Picture
#   p.fb                        # the pixels, W x H
#   p.ink, p.band, p.sheet, p.tint     # text on it, glass, panels, calm icons
import math
import os
import time

import micropython

import fbdev
from ui import W, H, mix

LIGHTS = ("dawn", "day", "dusk", "night")
PLACES = (("lake", "Lake"), ("mountain", "Mountain"), ("coast", "Coast"), ("meadow", "Meadow"), ("forest", "Forest"))
CLOCKS = (("digits", "Digits"), ("thin", "Thin"), ("serif", "Serif"), ("tall", "Tall"), ("hands", "Hands"), ("words", "Words"))
SPOTS = (("left", "Left"), ("center", "Center"), ("low", "Low"))

# place: for each light: the glass, the panels, the calm icons
COLORS = {
    "lake": ((0xF3E3DF, 0xE9DCDD, 0x4A5D78), (0xE4F1EC, 0xDDECE8, 0x2B6470), (0x2B2142, 0x3A2A4C, 0x7A4663), (0x7F9CC8, 0x152443, 0x35558A)),
    "mountain": ((0xF6E4E0, 0xECDEE1, 0x57587C), (0xE8F3F0, 0xDFECEC, 0x2C6374), (0x2C2145, 0x3B2A4E, 0x7D4767), (0x7F9CC8, 0x142342, 0x35558A)),
    "coast": ((0xF4E4DF, 0xEADEDE, 0x4C657A), (0xE2F2EF, 0xDAEDEB, 0x1F6C7E), (0x2C2045, 0x3B294E, 0x7E4768), (0x7F9CC8, 0x142342, 0x34568C)),
    "meadow": ((0xF4E9D9, 0xEBE3D6, 0x5B6B54), (0xEDF4DF, 0xE6EFDC, 0x3B7446), (0x2F1F3C, 0x3E2944, 0x86485F), (0x7F9CC0, 0x14243E, 0x33567F)),
    "forest": ((0xF2EADC, 0xE8E3D8, 0x4C6665), (0xE6F1E8, 0xDEECE3, 0x2A675B), (0x2F2140, 0x3E2B4A, 0x80486A), (0x7F9CC0, 0x122238, 0x32557C)),
}
DARK, LIGHT = 0x1B2233, 0xFFFFFF


def sun(t=None):
    """Sunrise and sunset, in hours of the phone's clock."""
    t = t or time.localtime()
    decl = -0.4093 * math.cos(2 * math.pi * (t[7] + 10) / 365)
    c = max(-1.0, min(1.0, -math.tan(0.855) * math.tan(decl) - 0.018))      # 49 degrees north
    half = math.acos(c) * 12 / math.pi
    noon = 12.3
    try:
        if time.localtime(time.mktime((t[0], t[1], t[2], 12, 0, 0, 0, 0, -1)))[8] > 0:
            noon += 1                   # summer time
    except (IndexError, OverflowError, ValueError):
        if 86 < t[7] < 299:
            noon += 1
    return noon - half, noon + half


def hour_light(t=None):
    """The light there is outside now."""
    t = t or time.localtime()
    if t[0] < 2025:
        return "day"                    # the clock is not set yet
    h = t[3] + t[4] / 60
    rise, down = sun(t)
    if rise - 0.7 <= h < rise + 1.2:
        return "dawn"
    if down - 1.2 <= h < down + 0.7:
        return "dusk"
    return "day" if rise < h < down else "night"


def wanted(t=None):
    """(what, light) the settings ask for: a place or a photo's name."""
    import settings             # (which knows this module's lists)
    what = settings.get("home.picture")
    if what.endswith(".jpg"):
        return what, None
    light = settings.get("home.light")
    return what, hour_light(t) if light == "auto" else light


def here():
    return __file__.rsplit("/", 1)[0] if "/" in __file__ else "."


def jpeg(path, fb, scale=1):
    """A picture over all of fb, cut to fit. scale: 2, 4 or 8 reads it that
    much smaller, and faster. False if it cannot be read."""
    import camera
    try:
        pic = camera.v4l2.Jpeg(path, scale)
        if pic.width > 2 * W:
            pic.close()
            pic = camera.v4l2.Jpeg(path, 2)
    except (OSError, AttributeError, MemoryError, ValueError) as e:
        print("look: %s: %r" % (path, e))
        return False
    k = max(fb.width / pic.width, fb.height / pic.height)
    w, h = max(fb.width, int(pic.width * k + 0.5)), max(fb.height, int(pic.height * k + 0.5))
    if (w, h) == (fb.width, fb.height):
        pic.draw(fb, 0, 0, w, h)
    else:
        all_ = fbdev.FB(None, w, h)
        pic.draw(all_, 0, 0, w, h)
        fb.blit(all_, 0, 0, 0, (w - fb.width) // 2, (h - fb.height) // 2, fb.width, fb.height)
        all_.close()
    pic.close()
    return True


@micropython.viper
def _bright(src, at: int, stride: int, w: int, h: int) -> int:
    """The mean brightness (0..255) of every fourth pixel."""
    n = 0
    total = 0
    y = 0
    while y < h:
        s = ptr32(int(ptr8(src)) + at + y * stride)
        x = 0
        while x < w:
            v = int(s[x])
            total += ((v >> 16) & 255) * 77 + ((v >> 8) & 255) * 151 + (v & 255) * 28
            n += 1
            x += 4
        y += 4
    return (total // n) >> 8


class Picture:
    def __init__(self, what, light):
        self.what, self.light = what, light
        self.fb = fb = fbdev.FB(None, W, H)
        self.photo = light is None
        if self.photo:
            import album
            ok = jpeg(album.DIR + "/" + what, fb)
            import settings
            low = settings.get("home.clock_at") == "low"
            dark = _bright(fb, (780 if low else 70) * fb.stride, fb.stride, W, 330) < 150
            if ok:                      # the text has to be read on it, whatever it shows:
                veil = 0 if dark else 0xFFFFFF          # a veil, thicker where the clock is
                for y in range(0, H, 6):
                    d = max(0, 700 - y if low else y - 330) / 230
                    fb.blend(0, y, W, min(6, H - y), veil, int(125 - 75 * min(1, d)))
            self.ink = LIGHT if dark else DARK
            self.band, self.sheet, self.tint = (0x10141E, 0x1C2230, 0x3B4458) if dark else (0xF4F5F7, 0xECEEF2, 0x4B566C)
        else:
            ok = jpeg("%s/pictures/%s-%s.jpg" % (here(), what, light), fb)
            i = LIGHTS.index(light)
            self.band, self.sheet, self.tint = COLORS[what][i]
            self.ink = DARK if i < 2 else LIGHT
        self.dark = self.ink == LIGHT       # a dark picture
        if not ok:
            fb.gradient(0, 0, W, H, mix(self.sheet, self.tint, 0.5), self.sheet)
        self.soft = mix(self.sheet, self.ink, 0.62)     # small print on a panel
        self.line = mix(self.sheet, self.ink, 0.13)     # fields and edges on it

    def ink_at(self, x, y, w, h):
        """The colour for text on this part of the picture."""
        x, y = max(0, min(W - 8, x)), max(0, min(H - 8, y))
        w, h = min(w, W - x), min(h, H - y)
        return LIGHT if _bright(self.fb, y * self.fb.stride + x * 4, self.fb.stride, w, h) < 150 else DARK

    def close(self):
        self.fb.close()


_now = None


def picture(t=None):
    """The Picture there is to be now: the same object as long as it is the
    same picture."""
    global _now
    what, light = wanted(t)
    if _now is None or (_now.what, _now.light) != (what, light):
        if _now is not None:
            _now.close()
        _now = Picture(what, light)
    return _now


def tint():
    """The colour of calm icons, or None: they have their own."""
    import settings
    return picture().tint if settings.get("home.icons") == "calm" else None


# --- painting on it ---------------------------------------------------------------

_arcs = {}


def _arc(r):
    """A quarter circle's edge: for each of its r rows how many pixels are
    outside, and how much (0..255) of the next one is inside."""
    a = _arcs.get(r)
    if a is None:
        a = bytearray(2 * r)
        for i in range(r):
            d = r - i - 0.5
            x = r - math.sqrt(r * r - d * d)
            a[2 * i] = int(x)
            a[2 * i + 1] = int((1 - (x - int(x))) * 255)
        _arcs[r] = a
    return a


def glass(fb, x, y, w, h, r, color, alpha):
    """A translucent rounded panel."""
    a = _arc(r)
    fb.blend(x, y + r, w, h - 2 * r, color, alpha)
    for i in range(r):
        n = a[2 * i]
        edge = a[2 * i + 1] * alpha // 255
        for yy in (y + i, y + h - 1 - i):
            fb.blend(x + n + 1, yy, w - 2 * n - 2, 1, color, alpha)
            fb.blend(x + n, yy, 1, 1, color, edge)
            fb.blend(x + w - 1 - n, yy, 1, 1, color, edge)


@micropython.viper
def _corners(p, dst, under, arc):
    """Give the corners of a rectangle on dst back to what is under it."""
    q = ptr32(p)
    x0 = int(q[0])
    y0 = int(q[1])
    w = int(q[2])
    h = int(q[3])
    r = int(q[4])
    width = int(q[5])
    height = int(q[6])
    ds = int(q[7])
    us = int(q[8])
    a = ptr8(arc)
    # (ptr32 reads unsigned: the places were sent 4096 larger)
    x0 -= 4096
    y0 -= 4096
    i = 0
    while i < r:
        n = a[2 * i]
        cover = a[2 * i + 1]
        cover += cover >> 7
        k = 0
        while k < 2:
            y = y0 + i
            if k:
                y = y0 + h - 1 - i
            if y >= 0 and y < height:
                d = ptr32(int(ptr8(dst)) + y * ds)
                u = ptr32(int(ptr8(under)) + y * us)
                j = 0
                while j <= n:
                    c = 0
                    if j == n:
                        c = cover
                    xl = x0 + j
                    xr = x0 + w - 1 - j
                    m = 0
                    while m < 2:
                        x = xl
                        if m:
                            x = xr
                        if x >= 0 and x < width:
                            v = int(u[x])
                            if c:
                                o = int(d[x])
                                b = 256 - c
                                v = ((((v & 0xFF00FF) * b + (o & 0xFF00FF) * c) >> 8) & 0xFF00FF) | ((((v & 0x00FF00) * b + (o & 0x00FF00) * c) >> 8) & 0x00FF00)
                            d[x] = v
                        m += 1
                    j += 1
            k += 1
        i += 1


_p = None


def _numbers(*v):
    global _p
    if _p is None:
        import array
        _p = array.array("I", bytes(36))
    for i, n in enumerate(v):
        _p[i] = n + 4096 if i < 2 else n        # (see _corners)
    return _p


def corners(fb, under, x, y, w, h, r):
    """Round the corners of what was just drawn on fb at x, y, w x h: what is
    outside comes from under, a buffer as large as fb."""
    r = min(r, w // 2, h // 2)
    if r > 0:
        _corners(_numbers(x, y, w, h, r, fb.width, fb.height, fb.stride, under.stride), fb, under, _arc(r))


@micropython.viper
def _third(dst, ds: int, src, ss: int, w: int, h: int):
    """dst from src, three times as large: each pixel the mean of nine."""
    y = 0
    while y < h:
        d = ptr32(int(ptr8(dst)) + y * ds)
        a = ptr32(int(ptr8(src)) + 3 * y * ss)
        b = ptr32(int(a) + ss)
        c = ptr32(int(b) + ss)
        x = w
        while x > 0:
            p0 = int(a[0])
            p1 = int(a[1])
            p2 = int(a[2])
            p3 = int(b[0])
            p4 = int(b[1])
            p5 = int(b[2])
            p6 = int(c[0])
            p7 = int(c[1])
            p8 = int(c[2])
            m = 0xFF00FF
            rb = (p0 & m) + (p1 & m) + (p2 & m) + (p3 & m) + (p4 & m) + (p5 & m) + (p6 & m) + (p7 & m) + (p8 & m)
            m = 0x00FF00
            g = (p0 & m) + (p1 & m) + (p2 & m) + (p3 & m) + (p4 & m) + (p5 & m) + (p6 & m) + (p7 & m) + (p8 & m)
            # 7282 / 65536 is a ninth
            r = ((rb >> 16) * 7282) >> 16
            l = ((rb & 0xFFFF) * 7282) >> 16
            g = ((g >> 8) * 7282) >> 16
            d[0] = (r << 16) | (g << 8) | l
            d = ptr32(int(d) + 4)
            a = ptr32(int(a) + 12)
            b = ptr32(int(b) + 12)
            c = ptr32(int(c) + 12)
            x -= 1
        y += 1


CARD_W, CARD_H = W // 3, H // 3


def small(fb, out=None):
    """A pane a third as large, as a new FB (or into out)."""
    out = out or fbdev.FB(None, CARD_W, CARD_H)
    _third(out, out.stride, fb, fb.stride, CARD_W, CARD_H)
    return out


@micropython.viper
def _shadow(dst, at: int, stride: int, mask, mask_at: int, mask_w: int, w: int, h: int):
    y = 0
    while y < h:
        d = ptr32(int(ptr8(dst)) + at + y * stride)
        s = ptr8(int(ptr8(mask)) + mask_at + y * mask_w)
        x = 0
        while x < w:
            a = s[x]
            if a:
                b = 256 - a
                v = int(d[x])
                d[x] = ((((v & 0xFF00FF) * b) >> 8) & 0xFF00FF) | ((((v & 0x00FF00) * b) >> 8) & 0x00FF00)
            x += 1
        y += 1


SOFT = 26           # how far a card's shadow reaches
_mask = None


def _shade_mask():
    """The shadow of a card: a rounded rectangle's soft edge, nothing where
    the card itself will be."""
    global _mask
    if _mask is None:
        w, h, r = CARD_W + 2 * SOFT, CARD_H + 2 * SOFT, 30
        m = _mask = bytearray(w * h)
        fall = []
        for i in range(SOFT + r + 2):
            fall.append(int(95 * max(0.0, 1 - i / SOFT) ** 2.2))
        for y in range(h):
            dy = max(SOFT + r - y, y - (h - 1 - SOFT - r), 0)
            row = y * w
            for x in range(SOFT + r):
                dx = SOFT + r - x
                d = (math.sqrt(dx * dx + dy * dy) if dy else dx) - r
                a = fall[max(0, int(d))] if d < SOFT else 0
                m[row + x] = m[row + w - 1 - x] = a
            if dy > 0:
                a = fall[min(len(fall) - 1, max(0, dy - r))]
                for x in range(SOFT + r, w - SOFT - r):
                    m[row + x] = a
    return _mask


def shadow(fb, x, y):
    """The shadow of a card at x, y; it falls a little downwards."""
    m = _shade_mask()
    w, h = CARD_W + 2 * SOFT, CARD_H + 2 * SOFT
    y += 8
    # four strips around the card, clipped
    for sx, sy, sw, sh in ((0, 0, w, SOFT + 22), (0, h - SOFT - 30, w, SOFT + 30),
                           (0, SOFT + 22, SOFT, h - 2 * SOFT - 52), (w - SOFT, SOFT + 22, SOFT, h - 2 * SOFT - 52)):
        dx, dy = x - SOFT + sx, y - SOFT + sy
        if dx < 0:
            sx -= dx
            sw += dx
            dx = 0
        if dy < 0:
            sy -= dy
            sh += dy
            dy = 0
        sw = min(sw, fb.width - dx)
        sh = min(sh, fb.height - dy)
        if sw > 0 and sh > 0:
            _shadow(fb, dy * fb.stride + dx * 4, fb.stride, m, sy * w + sx, w, sw, sh)


_rim = {}


def card(fb, pic, x, y, r):
    """A picture on fb with its corners round: around them stays what is there."""
    w, h = pic.width, pic.height
    rim = _rim.get((w, r))
    if rim is None:
        rim = _rim[w, r] = fbdev.FB(None, w, 2 * r)
    rim.blit(fb, 0, 0, 0, x, y, w, r)
    rim.blit(fb, 0, r, 0, x, y + h - r, w, r)
    fb.blit(pic, x, y)
    _rims(fb, rim, _numbers(x, y, w, h, r, fb.width, fb.height, fb.stride, rim.stride), _arc(r))


@micropython.viper
def _rims(dst, rim, p, arc):
    q = ptr32(p)
    x0 = int(q[0]) - 4096
    y0 = int(q[1]) - 4096
    w = int(q[2])
    h = int(q[3])
    r = int(q[4])
    width = int(q[5])
    height = int(q[6])
    ds = int(q[7])
    us = int(q[8])
    a = ptr8(arc)
    i = 0
    while i < r:
        n = a[2 * i]
        cover = a[2 * i + 1]
        cover += cover >> 7
        k = 0
        while k < 2:
            y = y0 + i
            row = i
            if k:
                y = y0 + h - 1 - i
                row = 2 * r - 1 - i
            if y >= 0 and y < height:
                d = ptr32(int(ptr8(dst)) + y * ds)
                u = ptr32(int(ptr8(rim)) + row * us)
                j = 0
                while j <= n:
                    c = 0
                    if j == n:
                        c = cover
                    m = 0
                    while m < 2:
                        i2 = j
                        if m:
                            i2 = w - 1 - j
                        x = x0 + i2
                        if x >= 0 and x < width:
                            v = int(u[i2])
                            if c:
                                o = int(d[x])
                                b = 256 - c
                                v = ((((v & 0xFF00FF) * b + (o & 0xFF00FF) * c) >> 8) & 0xFF00FF) | ((((v & 0x00FF00) * b + (o & 0x00FF00) * c) >> 8) & 0x00FF00)
                            d[x] = v
                        m += 1
                    j += 1
            k += 1
        i += 1
