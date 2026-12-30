# Line icons on a grid of 24 by 24, the same as on the web page (src/page.html).
from math import cos, pi, sin

import fbdev


def arc(x, y, rx, ry, a, b):
    """Points of an ellipse's arc; degrees, clockwise from the right."""
    n = max(6, abs(b - a) // 15)
    return [(x + rx * cos((a + (b - a) * i / n) * pi / 180), y + ry * sin((a + (b - a) * i / n) * pi / 180)) for i in range(n + 1)]


MIC = [arc(12, 6, 3, 3, 180, 360) + arc(12, 11, 3, 3, 0, 180) + [(9, 6)], arc(12, 11.5, 6.5, 6.5, 0, 180), [(12, 18), (12, 21)]]
ICONS = {
    "mic": MIC,
    "mic off": MIC + [[(4, 4), (20, 20)]],
    "again": [arc(12, 12, 8.7, 8.7, 25, 336), [(20, 3.5), (20, 8.5), (15, 8.5)]],
    "camera": [[(3, 8.5), (3.6, 7.1), (5, 6.5), (7.5, 6.5), (9, 4.5), (15, 4.5), (16.5, 6.5), (19, 6.5), (20.4, 7.1), (21, 8.5), (21, 17),
                (20.4, 18.4), (19, 19), (5, 19), (3.6, 18.4), (3, 17), (3, 8.5)], arc(12, 12.5, 3.5, 3.5, 0, 360)],
    "code": [[(x, y), (x + 6, y), (x + 6, y + 6), (x, y + 6), (x, y)] for x, y in ((3.5, 3.5), (14.5, 3.5), (3.5, 14.5))]
        + [[(14.5, 14.5), (14.5, 17)], [(17.5, 14.5), (20.5, 14.5), (20.5, 17.5)], [(14.5, 20.5), (17.5, 20.5), (17.5, 18)], [(20.5, 20.5), (20.5, 20.6)]],
    "eye": [arc(12, 17, 11.5, 10, 207, 333) + arc(12, 7, 11.5, 10, 27, 153) + [(1.75, 12.46)], arc(12, 12, 3, 3, 0, 360)],
    "globe": [arc(12, 12, 9, 9, 0, 360), arc(12, 12, 4, 9, 0, 360), [(3, 12), (21, 12)]],
    "play": [arc(12, 12, 9, 9, 0, 360), [(10, 8.2), (16, 12), (10, 15.8), (10, 8.2)]],
}


made = {}


def cover(name, size):
    """How much of each pixel the lines cover, 0 to 255. Drawn four times as
    large and shrunk: lines have no soft edges by themselves."""
    big = fbdev.FB(None, size * 4, size * 4)
    big.fill(0)
    k = size / 6
    for line in ICONS[name]:
        for i, (x, y) in enumerate(line):
            x, y = x * k, y * k
            big.disc(x, y, 0.9 * k, 0xFFFFFF)       # round ends and corners
            if i:
                big.line(lx, ly, x, y, 0xFFFFFF, 1.8 * k)
            lx, ly = x, y
    px, row = memoryview(big), big.stride
    out = bytearray(size * size)
    for y in range(size):
        for x in range(size):
            at, n = y * 4 * row + x * 16 + 1, 0
            for _ in range(4):
                n += (px[at] & 1) + (px[at + 4] & 1) + (px[at + 8] & 1) + (px[at + 12] & 1)
                at += row
            out[y * size + x] = min(255, n * 16)
    return out


def draw(fb, name, x, y, size, color, back):
    """On a ground of the colour `back`. It is kept, so that it costs nothing
    to draw it again over every picture of the camera."""
    key = (name, size, color, back)
    p = made.get(key)
    if p is None:
        if len(made) > 40:
            made.clear()
        a = cover(name, size)
        p = made[key] = fbdev.FB(None, size, size)
        p.fill(back)
        for i in range(size * size):
            if a[i]:
                p.blend(i % size, i // size, 1, 1, color, a[i])
    fb.blit(p, x, y)
