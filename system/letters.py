# Lettering for the home screen and the panes in its style: text of any size
# on any ground, umlauts included. (fbdev's own fonts have ASCII only and four
# sizes; the panes laid out with ui.py use those.)
#
#   letters.draw(fb, "date", "Wednesday", x, y, 0xFFFFFF)   # y: the baseline
#   letters.width("date", "Wednesday")
#   letters.fit("text", "A very long title", 300)           # with an ellipsis
#   letters.up("digits")        # how high the capitals and digits are
#
# The letters are drawn beforehand by tools/letters/make.py, into fonts/*.fnt,
# and read when they are first wanted. Names: small label text date list title,
# and for clocks (digits only) digits thin serif tall, and words (a to z).
import json

import micropython

_fonts = {}


class _Font:
    def __init__(self, name):
        here = __file__.rsplit("/", 1)[0] if "/" in __file__ else "."
        with open("%s/fonts/%s.fnt" % (here, name), "rb") as f:
            head = json.loads(f.readline())
            self.ink = f.read()
        self.up, self.down, self.size = head["up"], head["down"], head["size"]
        self.glyphs = head["glyphs"]


def font(name):
    f = _fonts.get(name)
    if f is None:
        f = _fonts[name] = _Font(name)
    return f


def spare(names):
    """Let go of fonts that can be read again."""
    for n in names:
        _fonts.pop(n, None)


@micropython.viper
def _ink(dst, at: int, stride: int, src, src_at: int, src_w: int, size: int, color: int, alpha: int):
    """w x h pixels (size: h << 16 | w) of ink from src (rows of src_w) onto
    dst, at that byte."""
    w = size & 0xFFFF
    h = size >> 16
    d = ptr32(int(ptr8(dst)) + at)
    s = ptr8(int(ptr8(src)) + src_at)
    crb = color & 0xFF00FF
    cg = color & 0x00FF00
    step = (stride >> 2) - w
    skip = src_w - w
    y = h
    while y > 0:
        x = w
        while x > 0:
            a = s[0]
            if a:
                a = (a * alpha) >> 8
                if a == 255:
                    d[0] = color
                else:
                    a += a >> 7
                    b = 256 - a
                    v = int(d[0])
                    d[0] = ((((v & 0xFF00FF) * b + crb * a) >> 8) & 0xFF00FF) | ((((v & 0x00FF00) * b + cg * a) >> 8) & 0x00FF00)
            s = ptr8(int(s) + 1)
            d = ptr32(int(d) + 4)
            x -= 1
        s = ptr8(int(s) + skip)
        d = ptr32(int(d) + (step << 2))
        y -= 1


def _glyph(f, c):
    return f.glyphs.get(c) or f.glyphs.get("?") or (0, 0, 0, 0, 0, 0)


def width(name, text):
    f = font(name)
    return sum([_glyph(f, c)[0] for c in text])


def up(name):
    return font(name).up


def fit(name, text, room):
    """The text, shortened with an ellipsis if it is wider than room."""
    if width(name, text) <= room:
        return text
    while text and width(name, text + "…") > room:
        text = text[:-1]
    return text.rstrip() + "…"


def draw(fb, name, text, x, y, color, align="left", track=0, alpha=256):
    """Draw text with its baseline at y; x is its left end, its middle or its
    right end (align). track: pixels more between two letters; alpha: up to 256.
    Returns where it ends."""
    f = font(name)
    if align != "left":
        w = width(name, text) + track * (len(text) - 1)
        x -= w if align == "right" else w // 2
    W, H, stride = fb.width, fb.height, fb.stride
    for c in text:
        adv, left, top, w, h, at = _glyph(f, c)
        if w:
            gx, gy, sx, sy, gw, gh = x + left, y + top, 0, 0, w, h
            if gx < 0:
                sx = -gx
                gw += gx
                gx = 0
            if gy < 0:
                sy = -gy
                gh += gy
                gy = 0
            gw = min(gw, W - gx)
            gh = min(gh, H - gy)
            if gw > 0 and gh > 0:
                _ink(fb, gy * stride + gx * 4, stride, f.ink, at + sy * w + sx, w, gh << 16 | gw, color, alpha)
        x += adv + track
    return x


def on_picture(fb, name, text, x, y, color, align="left"):
    """The same for small text on a painting or a photo: if it is light, a
    soft shadow lifts it off."""
    if color & 0xFF > 128:
        for dx, dy in ((0, 3), (-1, 1), (1, 1)):
            draw(fb, name, text, x + dx, y + dy, 0x0A1020, align, 0, 74)
    return draw(fb, name, text, x, y, color, align)
