#!/usr/bin/env python3
"""The station's surfaces, as sheets that repeat: build/magnetar/baked/NAME_c.png
(colour, roughness) and NAME_n.png (slope x y, hollows, bare metal).
Shapes are drawn as heights; scans of real metal (fetch.py) give the wear."""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as nd

B = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../build/magnetar")
A = B + "/assets"
os.makedirs(B + "/baked", exist_ok=True)


def scan(name, n, turn=0, grey=True):
    a = Image.open("%s/tex/%s.jpg" % (A, name)).convert("L" if grey else "RGB").resize((min(n, 1024),) * 2, Image.LANCZOS)
    a = np.asarray(a).astype(np.float32) / 255
    k = n // a.shape[0]
    if k > 1:
        a = np.tile(a, (k, k) + ((1,) if a.ndim == 3 else ()))
    return np.rot90(a, turn).copy()


def noise(n, s, seed):
    q = nd.gaussian_filter(np.random.default_rng(seed).standard_normal((n, n)).astype(np.float32), s, mode="wrap")
    return q / q.std()


def fbm(n, s, seed):
    return sum(noise(n, max(s / 2 ** i, .7), seed + i) * .55 ** i for i in range(5))


class Sheet:
    """n pixels are `m` metres; heights in metres, y down."""
    def __init__(self, n, m, seed=1):
        self.n, self.m, self.k = n, m, n / m
        self.h = np.zeros((n, n), np.float32)
        self.id = np.zeros((n, n), np.float32)          # which panel: each a little different
        self.paint = np.ones((n, n, 3), np.float32)     # stencils: factor on the colour
        self.bare = np.zeros((n, n), np.float32)        # unpainted
        self.r = np.random.default_rng(seed)

    def win(self, x0, y0, x1, y1, pad):
        k = self.k
        a, b, c, d = int(np.floor((x0 - pad) * k)), int(np.floor((y0 - pad) * k)), int(np.ceil((x1 + pad) * k)), int(np.ceil((y1 + pad) * k))
        ix, iy = np.arange(a, c), np.arange(b, d)
        X, Y = np.meshgrid((ix + .5) / k, (iy + .5) / k)
        return np.ix_(iy % self.n, ix % self.n), X.astype(np.float32), Y.astype(np.float32)

    def rect(self, x0, y0, x1, y1, r=.01, cut=0.):
        """distance inside (+) a rounded or cut-cornered rectangle"""
        w, X, Y = self.win(x0, y0, x1, y1, .03)
        cx, cy, hx, hy = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
        px, py = np.abs(X - cx), np.abs(Y - cy)
        qx, qy = px - hx + r, py - hy + r
        d = np.minimum(np.maximum(qx, qy), 0) + np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) - r
        if cut:
            d = np.maximum(d, (px - hx + py - hy + cut) * .7071)
        return w, -d

    def panel(self, x0, y0, x1, y1, h, bevel=.006, r=.012, cut=0., gap=.004, bare=0.):
        w, d = self.rect(x0 + gap, y0 + gap, x1 - gap, y1 - gap, r, cut)
        t = np.clip(d / bevel, 0, 1)
        t = t * t * (3 - 2 * t)
        self.h[w] = self.h[w] * (1 - t) + h * t
        self.id[w] = np.where(d > 0, self.r.uniform(-1, 1), self.id[w])
        self.bare[w] = np.where(d > 0, bare, self.bare[w])

    def dent(self, x0, y0, x1, y1, h, bevel=.004, r=.008):          # adds
        w, d = self.rect(x0, y0, x1, y1, r)
        self.h[w] += h * np.clip(d / bevel, 0, 1)

    def screw(self, x, y, r=.008, h=.0022):
        w, X, Y = self.win(x - r, y - r, x + r, y + r, .008)
        d = np.hypot(X - x, Y - y)
        a = self.r.uniform(0, 3.14)
        s = np.abs((X - x) * np.cos(a) + (Y - y) * np.sin(a)) < r * .16
        self.h[w] += np.where(d < r, h * np.sqrt(np.clip(1 - (d / r) ** 2 * .7, 0, 1)) - s * h * .9, -.0016 * np.clip(1 - (d - r) / .005, 0, 1))
        self.bare[w] = np.where(d < r, 1, self.bare[w])

    def screws(self, x0, y0, x1, y1, step=.25, inset=.03, **k):
        nx, ny = max(1, round((x1 - x0 - 2 * inset) / step)), max(1, round((y1 - y0 - 2 * inset) / step))
        for i in range(nx + 1):
            for y in (y0 + inset, y1 - inset):
                self.screw(x0 + inset + (x1 - x0 - 2 * inset) * i / nx, y, **k)
        for j in range(1, ny):
            for x in (x0 + inset, x1 - inset):
                self.screw(x, y0 + inset + (y1 - y0 - 2 * inset) * j / ny, **k)

    def vent(self, x0, y0, x1, y1, step=.035, h=-.02):
        y = y0 + step * .5
        while y < y1 - step * .3:
            w, d = self.rect(x0, y - step * .27, x1, y + step * .27, step * .25)
            Y = np.linspace(0, 1, d.shape[0])[:, None]
            self.h[w] += np.clip(d / .003, 0, 1) * h * (.35 + .65 * Y)
            y += step

    def text(self, x, y, s, size, col, turn=0, alpha=.9):
        f = ImageFont.truetype(A + "/Rajdhani-Bold.ttf", int(size * self.k * 1.4))
        b = f.getbbox(s)
        im = Image.new("L", (b[2] - b[0] + 4, b[3] - b[1] + 4), 0)
        ImageDraw.Draw(im).text((2 - b[0], 2 - b[1]), s, font=f, fill=255)
        if turn:
            im = im.rotate(90 * turn, expand=True)
        self.stencil(x, y, np.asarray(im).astype(np.float32) / 255, col, alpha)

    def stencil(self, x, y, a, col, alpha=.9):
        ix, iy = (np.arange(a.shape[1]) + int(x * self.k)) % self.n, (np.arange(a.shape[0]) + int(y * self.k)) % self.n
        w = np.ix_(iy, ix)
        a = (a * alpha)[..., None]
        self.paint[w] = self.paint[w] * (1 - a) + np.float32(col) * a

    def stripes(self, x0, y0, x1, y1, a=(1, .62, .05), b=(.05, .05, .055), step=.12):
        w, X, Y = self.win(x0, y0, x1, y1, 0)
        s = (np.mod((X + Y) / step, 2) < 1)[..., None]
        self.paint[w] = np.where(s, np.float32(a), np.float32(b))


def finish(name, s, base, rough, metalbase, wear=1., dirt=.5, scratch=1., blot="metal_plate_02_rough", edge=(.62, .62, .64), varc=.10, relief=1., brush=0.):
    """heights and paint to maps. metalbase: 1 bare metal all over, 0 painted"""
    n, h = s.n, s.h.copy()
    # small dents and the roll of real sheet metal
    h += fbm(n, n / 24, 5) * .00022 * relief + noise(n, 2.2, 9) * .000012
    gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * .5 * s.k
    gy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * .5 * s.k
    l = 1 / np.sqrt(gx * gx + gy * gy + 1)
    nx, ny = -gx * l, gy * l                              # y up
    # hollows gather shadow and dirt, edges lose their paint
    ao = np.ones_like(h)
    for r in (.004, .012, .035):
        ao -= np.clip((nd.gaussian_filter(h, r * s.k, mode="wrap") - h) / r, 0, 1) * .62
    ao = np.clip(ao, .12, 1)
    conv = np.clip((h - nd.gaussian_filter(h, .0035 * s.k, mode="wrap")) / .0011, 0, 1)
    b1 = scan(blot, n)
    b1 = (b1 - b1.mean()) / b1.std()
    b2 = scan("blue_metal_plate_rough", n, 1)
    b2 = (b2 - b2.mean()) / b2.std()
    f = fbm(n, n / 14, 21)
    mask = np.clip(conv * 1.5 + b1 * .22 + f * .24 - .62, 0, 1) * wear          # paint gone at edges
    chips = np.clip((b1 * .6 + noise(n, 1.6, 31) * .35 + noise(n, 7, 32) * .5 - 2.35 + .55 * np.clip(f, 0, 2)) * 3, 0, 1) * wear
    # scratches: thin lines, most of them nearly level
    im = Image.new("L", (n, n), 0)
    d = ImageDraw.Draw(im)
    r = np.random.default_rng(77)
    for _ in range(int(170 * scratch * s.m)):
        x, y, a, q = r.uniform(0, n), r.uniform(0, n), r.normal(0, .5) + (1.57 if r.random() < .3 else 0), r.uniform(.02, .22) * s.k
        for ox in (-n, 0, n):
            d.line([(x + ox, y), (x + ox + np.cos(a) * q, y + np.sin(a) * q)], fill=int(r.uniform(40, 170)), width=1)
    scr = np.asarray(im).astype(np.float32) / 255
    bare = np.clip(np.maximum(np.maximum(s.bare, mask), np.maximum(chips, scr * .7)), 0, 1)
    metal = np.clip(np.maximum(bare, metalbase), 0, 1)
    steel = np.float32(edge)[None, None] * (1 + .06 * b2 + .05 * f)[..., None]
    paint = np.float32(base)[None, None] * s.paint * (1 + varc * s.id + .035 * b1 + .04 * f)[..., None]
    if metalbase:
        steel = paint
        bright = np.clip(mask + scr * .5, 0, 1)[..., None]
        steel = steel * (1 - bright) + np.float32(edge) * bright
    c = paint * (1 - bare[..., None]) + steel * bare[..., None]
    # dirt runs down from edges and sits in the hollows
    drip = nd.gaussian_filter(np.clip(1 - ao, 0, 1) * np.clip(noise(n, (30, 1.6), 41) + .4, 0, 2), (22, .8), mode="wrap")
    dm = np.clip((1 - ao) * .9 + drip * 1.6 + np.clip(f * .16 + b1 * .10 - .05, 0, 1), 0, 1) * dirt
    c = c * (1 - dm[..., None]) + np.float32([.055, .048, .042]) * dm[..., None]
    metal *= 1 - dm * .85
    ro = rough + .055 * b1 + .05 * b2 + .03 * f + .05 * s.id
    ro = ro * (1 - bare) + (.33 + .05 * b2) * bare if not metalbase else ro - mask * .10 + scr * .12
    if brush:
        q = nd.gaussian_filter(np.random.default_rng(3).standard_normal((n, n)).astype(np.float32), (.6, 60), mode="wrap")
        q /= q.std()
        ro += q * brush
        c *= (1 + q * brush * .55)[..., None]
        ny = ny + q * brush * .12
    ro = np.clip(ro + dm * .35, .10, 1)
    c = np.clip(c, 0, 1) ** (1 / 2.2)
    q8 = lambda a: (np.clip(a, 0, 1) * 255 + .5).astype(np.uint8)
    Image.fromarray(q8(np.dstack([c, ro]))).save("%s/baked/%s_c.png" % (B, name))
    Image.fromarray(q8(np.dstack([nx * .5 + .5, ny * .5 + .5, ao, metal]))).save("%s/baked/%s_n.png" % (B, name))
    print(name, n, "metal %.2f rough %.2f" % (metal.mean(), ro.mean()), flush=True)


ORANGE, INK, PALE = (1.6, .55, .10), (.10, .10, .11), (1.5, 1.5, 1.5)


def wall():
    s = Sheet(2048, 4, 2)
    s.h[:] = -.022
    cols = [(0, 1), (1, 2), (2, 3), (3, 4)]
    for i, (x0, x1) in enumerate(cols):
        x0 += .03; x1 -= .03
        kind = (0, 1, 2, 1)[i]
        s.panel(x0, .04, x1, .62, 0, cut=.05); s.screws(x0, .04, x1, .62)
        if kind == 0:
            s.panel(x0, .68, x1, 2.55, 0, cut=.07); s.screws(x0, .68, x1, 2.55, .31)
            s.panel(x0 + .14, .86, x1 - .14, 1.75, -.013, r=.03, gap=0)
            s.panel(x0 + .19, .91, x1 - .19, 1.70, -.002, r=.02, gap=0); s.screws(x0 + .19, .91, x1 - .19, 1.70, .2, .022, r=.006)
            s.vent(x0 + .2, 1.95, x1 - .2, 2.38)
        elif kind == 1:
            s.panel(x0, .68, x1, 1.55, 0, cut=.07); s.screws(x0, .68, x1, 1.55, .28)
            s.panel(x0, 1.61, x1, 2.55, 0, cut=.07); s.screws(x0, 1.61, x1, 2.55, .28)
            s.dent(x0 + .12, .80, x0 + .38, 1.42, -.006); s.dent(x0 + .46, .80, x1 - .12, .92, -.006)
            if i == 3:
                s.vent(x0 + .48, 1.02, x1 - .13, 1.42, .05, -.025)
                s.panel(x0 + .2, 1.8, x1 - .2, 2.36, .008, r=.04, bevel=.012, gap=0); s.screws(x0 + .2, 1.8, x1 - .2, 2.36, .18, .035)
        else:
            s.panel(x0, .68, x1, 2.55, -.004, cut=.03)
            for k in range(5):
                xx = x0 + .11 + k * .18
                s.panel(xx, .74, xx + .10, 2.49, .010, bevel=.022, r=.03, gap=0)
        s.panel(x0, 2.61, x1, 3.18, 0, cut=.05); s.screws(x0, 2.61, x1, 3.18)
        s.panel(x0, 3.24, x1, 3.96, -.003, cut=.08); s.screws(x0, 3.24, x1, 3.96, .3)
        if i in (0, 2):
            s.vent(x0 + .16, 3.38, x1 - .16, 3.82, .045)
        else:
            s.dent(x0 + .1, 3.36, x1 - .1, 3.42, -.007); s.dent(x0 + .1, 3.78, x1 - .1, 3.84, -.007)
    # stencils
    w, X, Y = s.win(0, 2.72, 4, 2.80, 0)
    s.paint[w] = np.float32(ORANGE)
    s.text(1.10, 1.70, "HX-04", .15, INK); s.text(1.12, 1.90, "HALCYON STATION", .05, INK)
    s.text(3.08, .74, "MAG FIELD", .05, ORANGE); s.text(.22, 1.10, "07", .30, INK, alpha=.8)
    s.text(1.55, 2.86, "SECTOR", .07, INK); s.text(3.10, 2.88, "PRESSURE DOOR", .055, INK)
    finish("wall", s, (.40, .42, .45), .46, 0, wear=1, dirt=.55, varc=.10)


def floor():
    s = Sheet(2048, 4, 3)
    s.h[:] = -.016
    for j in range(4):
        for i in range(4):
            x0, y0 = i, j
            if (i + j) % 4 == 1:
                for q in range(2):
                    s.panel(x0, y0 + q * .5, x0 + 1, y0 + q * .5 + .5, 0, .005, .01); s.screws(x0, y0 + q * .5, x0 + 1, y0 + q * .5 + .5, .4, .045, r=.011)
            elif (i * 2 + j) % 5 == 2:
                s.panel(x0, y0, x0 + 1, y0 + 1, 0, .005, .01, cut=.06); s.screws(x0, y0, x0 + 1, y0 + 1, .45, .05, r=.011)
                s.panel(x0 + .16, y0 + .16, x0 + .84, y0 + .84, -.007, .008, .05, gap=0)
                s.panel(x0 + .20, y0 + .20, x0 + .80, y0 + .80, 0, .006, .04, gap=0)
            else:
                s.panel(x0, y0, x0 + 1, y0 + 1, 0, .005, .01, cut=.05); s.screws(x0, y0, x0 + 1, y0 + 1, .9, .06, r=.013)
    # raised studs against slipping, on some plates
    k = s.k
    yy, xx = np.mgrid[0:s.n, 0:s.n].astype(np.float32) / k
    for i, j in ((0, 0), (2, 1), (1, 2), (3, 3), (3, 0), (0, 3)):
        m = (xx > i + .1) & (xx < i + .9) & (yy > j + .1) & (yy < j + .9)
        u, v = np.mod(xx, .08) - .04, np.mod(yy + (np.floor(xx / .08) % 2) * .04, .08) - .04
        a = np.where((np.floor(xx / .08) + np.floor((yy + (np.floor(xx / .08) % 2) * .04) / .08)) % 2 == 0, .7854, -.7854)
        p, q = u * np.cos(a) + v * np.sin(a), -u * np.sin(a) + v * np.cos(a)
        d = 1 - np.hypot(p / .026, q / .0085)
        s.h += m * np.clip(d * 1.6, 0, 1) * .0022
    finish("floor", s, (.165, .17, .18), .34, 1, wear=.7, dirt=.42, varc=.22, scratch=1.7, edge=(.42, .42, .43), blot="garage_floor_rough", relief=1.4)


def ceil():
    s = Sheet(1024, 4, 4)
    s.h[:] = -.05
    for i in range(4):
        for j in range(2):
            s.panel(i + .02, j * 2 + .03, i + .98, j * 2 + 1.97, 0, .02, .02, cut=.10)
            if (i + j) % 2:
                s.vent(i + .15, j * 2 + .3, i + .85, j * 2 + 1.7, .10, -.05)
            else:
                s.dent(i + .15, j * 2 + .25, i + .85, j * 2 + 1.75, -.02, .02)
    finish("ceil", s, (.13, .135, .15), .52, 0, wear=.7, dirt=.6)


def trim():
    s = Sheet(1024, 1, 5)
    finish("trim", s, (.50, .505, .52), .30, 1, wear=0, dirt=.22, varc=0, scratch=1.0, edge=(.66, .66, .67), brush=.055, relief=.5)


def dark():
    s = Sheet(1024, 2, 6)
    s.h[:] = -.012
    for x0, y0, x1, y1 in ((0, 0, 1.2, .7), (1.2, 0, 2, .7), (0, .7, .6, 1.5), (.6, .7, 2, 1.2), (.6, 1.2, 1.4, 2), (1.4, 1.2, 2, 2), (0, 1.5, .6, 2)):
        s.panel(x0, y0, x1, y1, 0, .007, .015, cut=.04, gap=.007); s.screws(x0, y0, x1, y1, .3, .035)
    s.vent(.7, .82, 1.5, 1.08, .04); s.dent(.1, .1, 1.0, .16, -.006); s.dent(.1, .54, 1.0, .60, -.006); s.vent(1.5, 1.4, 1.9, 1.85, .05)
    finish("dark", s, (.085, .09, .10), .40, 0, wear=1.15, dirt=.35, edge=(.50, .50, .52))


def hull():
    s = Sheet(1024, 1, 7)
    s.h[:] = -.005
    for x0, y0, x1, y1 in ((0, 0, .62, .38), (.62, 0, 1, .60), (0, .38, .30, 1), (.30, .38, .62, .72), (.30, .72, 1, 1), (.62, .60, 1, .72)):
        s.panel(x0, y0, x1, y1, 0, .003, .006, cut=.02, gap=.003); s.screws(x0, y0, x1, y1, .22, .02, r=.0045, h=.0014)
    finish("hull", s, (.72, .72, .72), .34, 0, wear=1.1, dirt=.30, varc=.05, relief=.35)


def hazard():
    s = Sheet(1024, 2, 8)
    s.panel(0, 0, 2, 2, 0, gap=.003)
    s.stripes(0, 0, 2, 2, (1, .52, .03), (.04, .04, .045), .125 * 1.3333333)
    s.stripes(0, 0, 2, 2, (1, .52, .03), (.04, .04, .045), .125)
    finish("hazard", s, (1, 1, 1), .44, 0, wear=1.5, dirt=.5, varc=0)


if __name__ == "__main__":
    wall(); floor(); ceil(); trim(); dark(); hull(); hazard()
    # a look at them all
    im = Image.new("RGB", (7 * 300, 600))
    for i, n in enumerate("wall floor ceil trim dark hull hazard".split()):
        for j, k in enumerate("cn"):
            im.paste(Image.open("%s/baked/%s_%s.png" % (B, n, k)).convert("RGBA").convert("RGB").resize((300, 300), Image.LANCZOS), (i * 300, j * 300))
    im.save(B + "/sheets.png")
