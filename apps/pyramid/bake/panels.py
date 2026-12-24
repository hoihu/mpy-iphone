#!/usr/bin/env python3
"""The tomb's surfaces: walls, carved and painted, floors, ceilings.

Plain walls and floors are scans of real ones (Poly Haven), 2.4 m a tile. The
reliefs and the paint are made here, from real hieroglyphs (Noto Sans Egyptian
Hieroglyphs, OFL), on top of the same scans: a panel covers one face of the
maze, 2.4 x 3.0 m, 1024 x 1280 pixels, and joins the plain wall beside it.

Each surface becomes two pictures:
  NAME_c.png  colour, and in alpha the roughness
  NAME_n.png  normal x, y; cavity (AO); alpha: walls the mask of the paint that
              takes the quarter's colour, floors the height (sand fills it)
and relief.json holds how far each plain wall stands out, 16 x 16 heights in
metres over its tile, for the geometry.
"""
import glob, json, os, sys, unicodedata
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as nd

HERE = os.path.dirname(os.path.abspath(__file__))
A = HERE + "/../../../build/pyramid/assets"
OUT = HERE + "/../../../build/pyramid/baked"
FONT = "/System/Library/Fonts/Supplemental/NotoSansEgyptianHieroglyphs-Regular.ttf"
W, H = 1024, 1280
PPM = W / 2.4                    # pixels a metre
os.makedirs(OUT, exist_ok=True)


def load(name, size, gray=False):
    im = Image.open("%s/tex/%s" % (A, name))
    if gray:
        a = np.asarray(im).astype(np.float32)
        a = a[..., 0] if a.ndim == 3 else a
        a = (a - a.mean()) / a.std()
        return np.asarray(Image.fromarray(a).resize((size, size), Image.LANCZOS))
    a = np.asarray(im.convert("RGB").resize((size, size), Image.LANCZOS)).astype(np.float32) / 255
    return a ** 2.2                                   # linear


def tile(a, h, w, dy=0, dx=0):
    a = np.roll(a, (dy, dx), (0, 1))
    return np.tile(a, (h // a.shape[0] + 1, w // a.shape[1] + 1) + (1,) * (a.ndim - 2))[:h, :w]


def blur(a, s, wrap=True):
    return nd.gaussian_filter(a, s if a.ndim == 2 else (s, s, 0), mode="wrap" if wrap else "nearest")


def noise(h, w, scale, seed, wrap=True):
    r = np.random.default_rng(seed).standard_normal((h, w)).astype(np.float32)
    n = blur(r, scale)
    return n / n.std()


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def lum(c):
    return c @ np.float32([0.3, 0.6, 0.1])


PIG = {  # Egyptian pigments, linear
    "blue": (0.030, 0.105, 0.300), "green": (0.045, 0.200, 0.120), "red": (0.330, 0.050, 0.022),
    "yellow": (0.640, 0.350, 0.055), "black": (0.020, 0.018, 0.017), "white": (0.660, 0.610, 0.500),
    "skin": (0.400, 0.130, 0.055), "turq": (0.050, 0.270, 0.280),
    "cream": (0.700, 0.590, 0.390), "cream2": (0.640, 0.400, 0.200), "brown": (0.260, 0.120, 0.055), "gold": (0.780, 0.480, 0.130),
}


def glyph(name, px, fill=False):
    """A hieroglyph by Gardiner's number, px high: its ink and its silhouette."""
    ch = unicodedata.lookup("EGYPTIAN HIEROGLYPH " + name)
    f = ImageFont.truetype(FONT, 1000 if px > 500 else 500)
    b = f.getbbox(ch)
    im = Image.new("L", (b[2] - b[0] + 40, b[3] - b[1] + 40), 0)
    ImageDraw.Draw(im).text((20 - b[0], 20 - b[1]), ch, font=f, fill=255)
    k = px / (b[3] - b[1])
    im = im.resize((max(4, int(im.width * k)), max(4, int(im.height * k))), Image.LANCZOS)
    ink = np.asarray(im).astype(np.float32) / 255
    sil = nd.binary_fill_holes(nd.binary_closing(np.pad(ink > 0.35, 4), iterations=2))[4:-4, 4:-4]
    return ink, sil


def put(dst, src, x, y, op=np.maximum):
    """src into dst with its lower left corner at pixel x, y (from the bottom)."""
    h, w = src.shape[:2]
    y0 = dst.shape[0] - y - h
    a0, a1 = max(0, y0), min(dst.shape[0], y0 + h)
    b0, b1 = max(0, x), min(dst.shape[1], x + w)
    if a1 > a0 and b1 > b0:
        s = src[a0 - y0:a1 - y0, b0 - x:b1 - x]
        dst[a0:a1, b0:b1] = op(dst[a0:a1, b0:b1], s)


class Art:
    """Reliefs and paint, before they go into the stone."""

    def __init__(self, h=H, w=W):
        self.ink = np.zeros((h, w), np.float32)        # grooves
        self.sil = np.zeros((h, w), np.float32)        # sunk figures
        self.paint = np.zeros((h, w, 3), np.float32)
        self.cover = np.zeros((h, w), np.float32)      # where paint is
        self.tint = np.zeros((h, w), np.float32)       # paint in the quarter's colour
        self.h, self.w = h, w

    def sign(self, name, px, cx, y, pal, rng, flip=False, groove=1.0, most=0):
        ink, sil = glyph(name, px)
        if most and ink.shape[1] > most:
            ink, sil = glyph(name, max(4, int(px * most / ink.shape[1])))
        if px > 250:                                   # big figures keep a fine outline
            ink = nd.minimum_filter(ink, max(1, int(ink.shape[0] / 120))) * 0.85
        if flip:
            ink, sil = ink[:, ::-1], sil[:, ::-1]
        x = int(cx - ink.shape[1] / 2)
        put(self.ink, ink * groove, x, int(y))
        put(self.sil, sil.astype(np.float32), x, int(y))
        # the closed parts of the drawing, by size: skin first, then the kilt, then hair and jewels
        lab, n = nd.label(sil & (ink < 0.45))
        col = np.zeros(sil.shape + (3,), np.float32)
        cov = np.zeros(sil.shape, np.float32)
        sizes = nd.sum(np.ones_like(lab), lab, range(1, n + 1)) if n else []
        for r_, i in enumerate(np.argsort(sizes)[::-1]):
            p = pal[r_] if r_ < len(pal) else pal[0] if len(pal) > 5 else pal[r_ % len(pal)]
            col[lab == i + 1] = PIG[p]
            cov[lab == i + 1] = 1
        solid = sil & (cov == 0)
        line = PIG["gold"] if "gold" in pal else np.float32(PIG["black"]) * 1.6 if px > 200 else np.float32(PIG[pal[0]]) * .55
        col[solid] = line
        cov[solid] = 1
        y0 = self.h - int(y) - ink.shape[0]
        for yy in range(ink.shape[0]):
            Y = y0 + yy
            if 0 <= Y < self.h:
                X0, X1 = max(0, x), min(self.w, x + ink.shape[1])
                if X1 > X0:
                    k = cov[yy, X0 - x:X1 - x] > 0
                    self.paint[Y, X0:X1][k] = col[yy, X0 - x:X1 - x][k]
                    self.cover[Y, X0:X1][k] = 1
                    self.tint[Y, X0:X1][k] = 0
        return ink.shape[1]

    def box(self, x0, y0, x1, y1, color=None, tint=False, groove=0):
        a, b = self.h - int(y1), self.h - int(y0)
        x0, x1 = int(x0), int(x1)
        if groove:
            g = np.zeros((self.h, self.w), np.float32)
            g[a:b, x0:x1] = 1
            g = g - nd.binary_erosion(g > 0, iterations=groove).astype(np.float32)
            self.ink = np.maximum(self.ink, g)
        if color:
            self.tint[a:b, x0:x1] = 0
            self.paint[a:b, x0:x1] = PIG[color]
            self.cover[a:b, x0:x1] = 1
        if tint:
            self.paint[a:b, x0:x1] = (0.45, 0.45, 0.45)
            self.cover[a:b, x0:x1] = 1
            self.tint[a:b, x0:x1] = 1



def scan(name, tint=(1, 1, 1), sat=1.0, size=1024, gain=1.0):
    """A scanned surface: colour (linear), normal xy, cavity, roughness, height in units of its spread."""
    T = A + "/tex/" + name
    c = load(name + "_diff.jpg", size)
    l = lum(c)[..., None]
    c = np.clip((l + (c - l) * sat) * np.float32(tint) * gain, 0, 1)
    rgb = lambda k: np.asarray(Image.open("%s_%s.jpg" % (T, k)).convert("RGB").resize((size, size), Image.LANCZOS)).astype(np.float32) / 255
    n = rgb("nor")[..., :2] * 2 - 1
    ro = rgb("rough")[..., 0]
    ao = rgb("ao")[..., 0] if os.path.exists(T + "_ao.jpg") else np.ones((size, size), np.float32)
    h = load(os.path.basename(glob.glob(T + "_disp.*")[0]), size, True)
    return dict(c=c, n=n, ao=ao, ro=ro, h=h)


def save(name, c, n, ao, ro, alpha):
    im = lambda a: Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA")
    im(np.dstack([np.clip(c, 0, 1) ** (1 / 2.2), ro])).save("%s/%s_c.png" % (OUT, name))
    im(np.dstack([n * 0.5 + 0.5, ao, alpha])).save("%s/%s_n.png" % (OUT, name))
    print(name, "albedo %.3f %.3f %.3f" % tuple(np.clip(c, 0, 1).reshape(-1, 3).mean(0)), flush=True)


RELIEF = {}


def plain(name, s, amp=0.0, floor=False):
    """A scan as it is. amp: how far it stands out, in metres either way."""
    z = np.clip(0.5 + s["h"] * 0.19, 0, 1) if floor else np.zeros_like(s["h"])
    ao = np.clip(s["ao"] * 1.08, 0, 1)
    save(name, s["c"] * (0.55 + 0.45 * ao[..., None]), s["n"], ao, s["ro"], z)
    if not floor:
        q = blur(s["h"], 22)[32::64, 32::64]
        RELIEF[name] = [round(float(v), 4) for v in (np.clip((q - q.mean()) / max(q.std(), 1e-6), -2, 2) * amp / 2).reshape(-1)]


def carve(name, s, art, seed, wear=0.5, depth=1.0, sunk=True, under=None, wet=0.0, paint=0.92, dust=1.0):
    """Art into a scanned wall. sunk: figures cut into the stone (else they
    stand out). under: what shows where the coat of plaster has come off."""
    h, w = H, W
    t = lambda a: np.concatenate([a, a[:h - a.shape[0]]], 0) if a.shape[0] < h else a
    c, n, ao, ro, hs = (t(s[k]).copy() for k in ("c", "n", "ao", "ro", "h"))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ym = (h - yy) / PPM
    a = art
    sil = blur(a.sil, 1.0, False)
    d = nd.distance_transform_edt(a.sil > 0.5).astype(np.float32)
    body = 1 - np.exp(-d / 8.0)
    ink = blur(a.ink, 0.8, False)
    if sunk:
        hh = -(6.0 * sil - 4.6 * body * (a.sil > .5)) - 2.6 * ink
    else:
        hh = 5.0 * blur(a.sil, 2.0, False) + 2.0 * body * (a.sil > .5) - 2.4 * ink
    hh *= depth
    # paint: thin, dusty; gone in patches, at edges and joints, where hands and sand rubbed
    grain = lum(c) / max(1e-4, lum(c).mean())
    big, fine = noise(h, w, 46, seed + 1), noise(h, w, 7, seed + 2) * .5 + noise(h, w, 2.2, seed + 3) * .35
    rub = big * .8 + fine * .55 + (1 - ao) * 3.0 + np.exp(-ym / .5) * .8 + (hs - blur(hs, 9)) * .22
    keep = 1 - smooth(1.55 - wear * 2.4, 1.95 - wear * 2.4, rub)
    cov = blur(a.cover, .7, False)
    p = blur(a.paint * a.cover[..., None], .7, False) / np.maximum(cov, .05)[..., None]
    # brushed on: streaks, thin places, a darker rim where the pigment pooled
    brush = nd.gaussian_filter(np.random.default_rng(seed + 4).standard_normal((h, w)).astype(np.float32), (2.2, 9), mode="wrap")
    brush /= brush.std()
    rim = np.clip(cov - blur(a.cover, 5, False), 0, 1)
    p = p * ((.62 + .38 * grain) * (1 + .055 * brush) * (1 - .22 * rim))[..., None]
    k = cov * (.12 + .88 * keep) * paint
    c = c * (1 - k[..., None]) + p * k[..., None]
    c *= (1 - .60 * np.clip(ink, 0, 1) * (.35 + .65 * keep))[..., None]
    ro = ro * (1 - .22 * k)
    n = n * (1 - .35 * k)[..., None]
    tint = blur(a.tint, .8, False) * k
    if under is not None:                                # flakes: the coat is gone, mud and straw under it
        u = {q: t(under[q]) for q in ("c", "n", "ao", "ro")}
        fl = noise(h, w, 60, seed + 11) * .85 + noise(h, w, 17, seed + 12) * .42 + noise(h, w, 4, seed + 13) * .13 + np.exp(-ym / .35) * .9
        th = 2.05 - wear * 1.1
        off = smooth(th, th + .035, fl)
        lip = np.clip(blur(off, 4, False) * (1 - off), 0, 1)
        m = off[..., None]
        c = c * (1 - m) + u["c"] * m
        n = n * (1 - m) + u["n"] * m
        ro = ro * (1 - off) + u["ro"] * off
        ao = ao * (1 - off) + u["ao"] * off * .9
        hh = hh * (1 - off) - 5.5 * off
        c *= (1 + .10 * lip - .35 * np.clip(blur(off, 3, False) - .5, 0, .5) * off * 2)[..., None]
        tint *= 1 - off
        # cracks run from the flakes
        cr = np.abs(noise(h, w, 38, seed + 14) + .22 * noise(h, w, 5, seed + 15))
        crack = (1 - smooth(0, .028, cr)) * smooth(.2, 1.1, fl) * (1 - off)
        hh -= 2.2 * crack
        c *= (1 - .45 * crack)[..., None]
    cav = hh - blur(hh, 6)
    occ = np.clip(1 + np.minimum(cav, 0) * .10, .35, 1)
    ao = ao * occ
    sand = np.float32([.46, .33, .20])
    lie = np.clip(-cav * .10, 0, .5) * dust              # dust lies in what is cut
    c = c * (.72 + .28 * occ[..., None]) * (1 - lie[..., None] * .5) + sand * lie[..., None] * .5
    foot = np.exp(-ym / .25) * .35 * dust * smooth(-1, 1.4, noise(h, w, 24, seed + 21))
    c = c * (1 - foot[..., None]) + sand * foot[..., None]
    c = c * (.55 + .45 * np.clip(s["ao"].mean() * 0 + t(s["ao"]) * 1.08, 0, 1)[..., None])
    mm = 1000 / PPM
    gx = (np.roll(hh, -1, 1) - np.roll(hh, 1, 1)) / (2 * mm)
    gy = -(np.roll(hh, -1, 0) - np.roll(hh, 1, 0)) / (2 * mm)
    gy[0] = gy[-1] = 0
    f = 1 / np.sqrt(1 + gx * gx + gy * gy)
    n = n + np.stack([-gx * f, -gy * f], -1)
    l = np.linalg.norm(n, axis=-1, keepdims=True)
    n = n / np.maximum(l / .96, 1)
    save(name, c, n, ao, np.clip(ro - wet, .15, 1), tint)


def band(a, rng, y0=2.56, y1=2.88):
    """The frieze: a stripe in the quarter's colour between lines, with stars."""
    a.box(0, y0 * PPM, W, y1 * PPM, tint=True)
    for y in (y0 - 0.035, y1):
        a.box(0, y * PPM, W, (y + 0.035) * PPM, color="yellow")
    for y in (y0 - 0.05, y0, y1, y1 + 0.035):
        a.box(-20, y * PPM - 1.5, W + 20, y * PPM + 1.5, groove=0, color="black")
    for i in range(8):
        a.sign("N014", int(0.2 * PPM), (i + 0.5) * W / 8, (y0 + 0.06) * PPM, ["yellow"], rng)


def kheker(a, rng):
    """As in the painted tombs: bundles in a row above, a chequered border, bands along the foot."""
    a.box(0, 2.50 * PPM, W, 2.93 * PPM, color="cream")
    for i in range(16):
        a.sign("AA030", int(.37 * PPM), (i + .5) * W / 16, 2.52 * PPM, [("blue", "green", "red")[i % 3], "yellow", "white"], rng)
    a.box(0, 2.40 * PPM, W, 2.50 * PPM, color="black")
    n = 16
    for i in range(n):                                    # the quarter's colour among the others
        x0, x1 = i * W / n + 4, (i + 1) * W / n - 4
        a.box(x0, 2.42 * PPM, x1, 2.48 * PPM, color=None if i % 4 == 0 else ("yellow", "white", "green")[i % 4 - 1], tint=i % 4 == 0)
    a.box(0, 0, W, .30 * PPM, color="black")
    a.box(0, .30 * PPM, W, .34 * PPM, color="yellow")
    a.box(0, .36 * PPM, W, .40 * PPM, color="red")
    a.box(0, .42 * PPM, W, .43 * PPM, color="black")


WORDS = ("M017 G017 N035 D021 X001 S034 Q003 I009 G043 D046 D058 V031A N005 L001 G005 G001 I010 R011 S040 D010 "
         "O001 F035 M023 L002 N037 O004 V028 W011 Z002 T014 E034 G014 U033 D036 G025 F012 M012 N025 V030 R008").split()
FLAT = "N035 D021 X001 N037 D036 D046 V031A Z002 N025 V030 O001 I009 Q003".split()


def columns(a, rng, x0, x1, y0, y1, n, pals, rule="blue"):
    """Columns of writing between rules."""
    cw = (x1 - x0) / n
    for i in range(n + 1):
        x = (x0 + i * cw) * PPM
        a.box(x - 2.5, y0 * PPM, x + 2.5, y1 * PPM, groove=2, color=rule)
    for i in range(n):
        y = y1 - 0.02
        cx = (x0 + (i + 0.5) * cw) * PPM
        while y > y0 + 0.07:
            s = WORDS[int(rng.integers(len(WORDS)))]
            pal = pals[int(rng.integers(len(pals)))]
            if s in FLAT:
                two = rng.random() < 0.5
                sh = 0.055 if s in ("N035", "D021", "N037", "D036", "Z002", "D046") else 0.09
                sh = min(sh, cw * .5)
                if y - sh < y0:
                    break
                y -= sh + 0.028
                if two:
                    t = FLAT[int(rng.integers(len(FLAT)))]
                    a.sign(s, int(sh * PPM), cx - cw * 0.22 * PPM, y * PPM, pal, rng, most=cw * .42 * PPM)
                    a.sign(t, int(sh * PPM), cx + cw * 0.22 * PPM, y * PPM, pal, rng, most=cw * .42 * PPM)
                else:
                    a.sign(s, int(sh * PPM), cx, y * PPM, pal, rng, most=cw * .84 * PPM)
            else:
                sh = min(0.21, cw * 0.62) * rng.uniform(0.85, 1.05)
                if y - sh < y0:
                    break
                y -= sh + 0.03
                a.sign(s, int(sh * PPM), cx, y * PPM, pal, rng, most=cw * .84 * PPM)


PALS = [["blue", "green", "white"], ["red", "yellow", "white"], ["green", "turq", "yellow"],
        ["yellow", "red", "black"], ["turq", "blue", "white"]]
MAN = ["skin", "white", "black", "skin", "skin", "skin", "yellow"]
LADY = ["cream2", "white", "black", "cream2", "cream2", "cream2", "turq"]
GOD = ["green", "white", "yellow", "red", "blue"]
BEAST = ["brown", "brown", "brown", "brown", "white", "black"]
BIRD = ["blue", "red", "white", "yellow", "green"]


def ground(a, y, color="black"):
    a.box(0, (y - .022) * PPM, W, y * PPM, color=color, groove=1)


def cartouche(a, rng, x0, x1, y0, y1, words, fill="blue", rim="yellow", pal=("yellow", "red", "white")):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    px, py = xx / PPM, (H - yy) / PPM
    cx, rad = (x0 + x1) / 2, (x1 - x0) / 2
    d = np.hypot(px - cx, py - np.clip(py, y0 + rad, y1 - rad)) - rad
    ring = (np.abs(d) < 0.026).astype(np.float32)
    a.sil = np.maximum(a.sil, ring)
    a.paint[ring > 0] = PIG[rim]
    a.cover = np.maximum(a.cover, ring)
    inner = d < -0.026
    if fill:
        a.paint[inner & (a.cover == 0)] = PIG[fill]
        a.cover = np.maximum(a.cover, inner.astype(np.float32))
    a.box((x0 - .03) * PPM, (y0 - .08) * PPM, (x1 + .03) * PPM, (y0 - .02) * PPM, color=rim, groove=2)
    y = y1 - rad * .9
    for s, k in words:
        a.sign(s, int(k * PPM), cx * PPM, (y - k + 0.06) * PPM, list(pal), rng, most=(x1 - x0) * .66 * PPM)
        y -= k + 0.035


def tomb0(a, r):
    band(a, r)
    columns(a, r, 0.12, 2.28, 0.56, 2.44, 6, PALS)


def tomb1(a, r):
    band(a, r)
    columns(a, r, 0.12, 0.84, 0.56, 2.44, 2, PALS)
    columns(a, r, 1.56, 2.28, 0.56, 2.44, 2, PALS)
    cartouche(a, r, .98, 1.42, .72, 2.3, (("N005", .15), ("L001", .3), ("D028", .2), ("S034", .3), ("I012", .24)))


def figures(figs, texts=(), lines=((.55, "red"), (2.44, "blue")), top=band):
    def f(a, r):
        top(a, r)
        for y, col in lines:
            ground(a, y, col)
        for s, cx, y, k, fl, pal in figs:
            a.sign(s, int(k * PPM), cx * PPM, y * PPM, pal, r, flip=fl)
        for (x0, x1, y0, y1, n) in texts:
            columns(a, r, x0, x1, y0, y1, n, PALS)
    return f


ART = {
    "gods0": figures([("C006", .55, .57, 1.42, False, GOD), ("C003", 1.85, .57, 1.42, True, GOD), ("S034", 1.2, .60, .62, False, ["yellow", "white"]),
                      ("N005", 1.2, 1.95, .36, False, ["red", "yellow"]), ("L001", 1.2, 1.36, .46, False, ["blue", "yellow", "green"])],
                     [(.12, .92, 2.06, 2.38, 3), (1.48, 2.28, 2.06, 2.38, 3)]),
    "gods1": figures([("G005", .62, .58, 1.28, False, BIRD), ("I012", 1.78, .58, 1.12, True, ["green", "yellow", "red"]), ("D010", 1.72, 1.80, .52, False, ["white", "blue", "black"])],
                     [(.14, 1.10, 1.94, 2.38, 4), (1.13, 1.33, .6, 1.7, 1)]),
    "gods2": figures([("P003", 1.2, .62, 1.05, False, ["yellow", "green", "red", "white", "blue"]), ("G009", .42, 1.72, .62, False, BIRD), ("G053", 1.98, 1.72, .62, True, BIRD),
                      ("N005", 1.2, 1.86, .44, False, ["red", "yellow"])]),
    # painted plaster: life in the open
    "mural0": figures([("A063", 1.72, .46, 1.50, False, MAN), ("A057", .40, .46, 1.18, True, MAN), ("W014", 1.02, .46, .52, False, ["red", "yellow", "blue"]), ("W014", 1.18, .46, .44, False, ["blue", "white"]),
                       ("M016", 1.10, 1.02, .42, False, ["green", "blue", "white"])], [(.72, 1.36, 1.62, 2.34, 4), (.10, .66, 1.80, 2.34, 3)], ((.45, "black"),), kheker),
    "mural1": figures([("A032", .34, 1.47, .84, True, MAN), ("A032A", .88, 1.47, .84, True, LADY), ("A032", 1.44, 1.47, .84, False, MAN), ("A028", 2.02, 1.47, .84, False, LADY),
                       ("B009", .36, .46, .88, True, LADY), ("A066", .92, .46, .88, True, MAN), ("M015", 1.36, .46, .72, False, ["green", "blue", "yellow"]), ("B009", 1.80, .46, .88, False, LADY), ("A066", 2.18, .46, .82, False, MAN)],
                      (), ((.45, "black"), (1.45, "red")), kheker),
    "mural2": figures([("M015", .26, 1.47, .82, False, ["green", "turq", "yellow"]), ("G038", .74, 1.50, .36, False, BIRD), ("G047", 1.18, 1.85, .44, False, BIRD), ("G038", 1.12, 1.50, .32, False, BIRD),
                       ("A012", 1.78, 1.47, .84, False, MAN), ("M016", 2.24, 1.47, .72, False, ["green", "blue", "yellow"]),
                       ("E001", .52, .46, .74, False, BEAST), ("A024", 1.12, .46, .88, False, MAN), ("E006", 1.80, .46, .90, False, BEAST)], (), ((.45, "black"), (1.45, "red")), kheker),
    "mural3": figures([("C009", .56, .46, 1.42, True, ["cream2", "red", "black", "yellow"]), ("C002", 1.84, .46, 1.42, False, GOD), ("S034", 1.2, .52, .66, False, ["yellow", "white"]), ("M013", 1.2, 1.26, .44, False, ["green", "blue"])],
                      [(.98, 1.42, 1.76, 2.34, 2), (.10, .60, 1.96, 2.34, 3), (1.80, 2.30, 1.96, 2.34, 3)], ((.45, "black"),), kheker),
}


def main(only):
    global W, H
    want = lambda *n: not only or any(k in only for k in n)
    ash = scan("sandstone_blocks_08", (1.10, 1.0, .92), 1.05, gain=1.12)
    lime = scan("marble_01", (1.04, 1.0, .95), .82, gain=1.12)
    old = scan("large_sandstone_blocks_01", (1.10, 1.0, .84), .80, gain=1.35)
    old["c"] = np.clip(old["c"] ** .72 * .82, 0, 1)       # less stained
    sea = scan("seaworn_sandstone_brick", (1.10, .96, .82), .95, gain=1.45)
    red = scan("red_sandstone_pavement", (1.32, .98, .82), 1.15, gain=1.9)
    wea = scan("sandstone_blocks_04", (.98, 1.0, 1.02), .82, gain=.98)
    rock = scan("worn_rock_natural_01", (1.10, 1.0, .88), .72, gain=1.10)
    rock["n"] = rock["n"] * 1.15
    clay = scan("mud_cracked_dry_03", (.70, .66, .62), .85, gain=.80)
    lin = scan("painted_plaster_wall", (1.0, .93, .74), .5, gain=1.75)
    lin["ro"] = lin["ro"] * .3 + .62
    gra = scan("granite_tile_03", (1, 1, 1), 1.0)
    g = lum(gra["c"]) / lum(gra["c"]).mean()              # rose granite of Aswan
    spk = smooth(.4, 1.5, noise(1024, 1024, 3.2, 71) * .6 + noise(1024, 1024, 1.4, 72) * .6)
    gra["c"] = np.clip((np.float32([.40, .165, .105]) * (1 - spk[..., None]) + np.float32([.20, .115, .095]) * spk[..., None]) * np.clip(.35 + .65 * g, 0, 2)[..., None] * .74, 0, 1)
    gra["ro"] = np.full((1024, 1024), .30, np.float32) + .10 * spk + .3 * (1 - gra["ao"])
    for nm, s, amp in (("ashlar", ash, .006), ("lime", lime, .004), ("old", old, .050), ("sea", sea, .020), ("red", red, .026), ("weather", wea, .014), ("rock", rock, .17), ("granite", gra, 0), ):
        plain(nm, s, amp) if want(nm) or not only else None
    # plaster without pictures: the foot and the frieze go through
    if want("plaster"):
        a = Art(); kheker(a, np.random.default_rng(5)); carve("plaster", lin, a, 301, wear=.50, depth=.25, under=clay)
    if want("text0"):
        a = Art(); tomb0(a, np.random.default_rng(61)); carve("text0", ash, a, 61, wear=.52)
    if want("text1"):
        a = Art(); tomb1(a, np.random.default_rng(67)); carve("text1", ash, a, 67, wear=.50)
    for i, nm in enumerate(("gods0", "gods1", "gods2")):
        if want(nm):
            a = Art(); ART[nm](a, np.random.default_rng(71 + i)); carve(nm, ash, a, 71 + i * 3, wear=.46)
    for i, nm in enumerate(("mural0", "mural1", "mural2", "mural3")):
        if want(nm):
            a = Art(); ART[nm](a, np.random.default_rng(171 + i)); carve(nm, lin, a, 171 + i * 5, wear=.42, depth=.28, under=clay, paint=.97)
    GOLD = [["gold", "gold"]]
    if want("gran0"):
        a = Art(); r = np.random.default_rng(81)
        a.box(0, 2.56 * PPM, W, 2.88 * PPM, tint=True, groove=3)
        for i in range(8): a.sign("N014", int(.2 * PPM), (i + .5) * W / 8, 2.62 * PPM, ["gold"], r)
        columns(a, r, .30, 2.10, .50, 2.40, 4, GOLD, "gold")
        carve("gran0", gra, a, 81, wear=.30, depth=1.25, dust=.4)
    if want("gran1"):
        a = Art(); r = np.random.default_rng(83)
        a.box(0, 2.56 * PPM, W, 2.88 * PPM, tint=True, groove=3)
        for i in range(8): a.sign("N014", int(.2 * PPM), (i + .5) * W / 8, 2.62 * PPM, ["gold"], r)
        a.sign("G005", int(1.15 * PPM), .52 * PPM, .62 * PPM, ["gold"], r)
        a.sign("G005", int(1.15 * PPM), 1.88 * PPM, .62 * PPM, ["gold"], r, flip=True)
        cartouche(a, r, .98, 1.42, .72, 2.25, (("N005", .15), ("G001", .26), ("M017", .26), ("S034", .3), ("L001", .24)), None, "gold", ("gold",))
        carve("gran1", gra, a, 83, wear=.30, depth=1.25, dust=.4)
    if want("relief0"):                                  # uncoloured, standing out of worn stone
        a = Art(); r = np.random.default_rng(91)
        for s, cx, y, k, fl in (("A021", .36, .52, 1.55, True), ("A026", 1.0, .52, 1.50, True), ("C019", 1.86, .52, 1.62, False), ("D010", 1.2, 2.20, .34, False)):
            a.sign(s, int(k * PPM), cx * PPM, y * PPM, ["white"], r, flip=fl)
        ground(a, .50); ground(a, 2.62)
        a.box(0, 2.66 * PPM, W, 2.86 * PPM, tint=True)
        a.cover *= .0; a.cover[a.tint > 0] = 1
        carve("relief0", wea, a, 91, wear=.74, sunk=False, dust=1.4)
    if want("relief1"):
        a = Art(); r = np.random.default_rng(95)
        for i, s in enumerate(("E001", "E009", "E023", "E020")):
            a.sign(s, int((.62, .52, .50, .66)[i] * PPM), (.45, 1.75, .55, 1.80)[i] * PPM, (.52, .52, 1.62, 1.62)[i] * PPM, ["white"], r, flip=i % 2 == 1)
        a.sign("A033", int(.86 * PPM), 1.12 * PPM, .52 * PPM, ["white"], r)
        a.sign("A011", int(.80 * PPM), 1.20 * PPM, 1.62 * PPM, ["white"], r)
        ground(a, .50); ground(a, 1.60); ground(a, 2.62)
        a.box(0, 2.66 * PPM, W, 2.86 * PPM, tint=True)
        a.cover *= .0; a.cover[a.tint > 0] = 1
        carve("relief1", wea, a, 95, wear=.74, sunk=False, dust=1.4)
    if RELIEF and not only:
        json.dump(RELIEF, open(OUT + "/relief.json", "w"))

    if want("floor"):
        plain("floor", scan("marble_01", (.93, .92, .90), .72, gain=.92), floor=True)
        plain("fcheck", scan("floor_tiles_06", (1.10, 1.0, .88), 1.1, gain=1.35), floor=True)
        plain("fred", scan("red_sandstone_tiles", (1.35, 1.0, .84), 1.2, gain=5.2), floor=True)
        plain("fold", scan("rock_tile_floor", (1.12, 1.0, .84), .8, gain=1.05), floor=True)
        plain("fmud", scan("mud_cracked_dry_03", (.88, .92, .96), .85, gain=.88), floor=True)
    if want("ceil"):
        s = scan("sandstone_blocks_08", (1.0, .97, .92), .9, gain=.86)
        plain("ceil", s, floor=True)
        # the night sky of the king's rooms: yellow stars on blue
        a = Art(1024, 1024)
        r = np.random.default_rng(2)
        a.box(0, 0, 1024, 1024, color="blue")
        for j in range(8):
            for i in range(8):
                a.sign("N014", 78, (i + .5 + .5 * (j % 2)) * 128 % 1024, j * 128 + 25, ["yellow"], r)
        keep = W, H
        W, H = 1024, 1024
        carve("stars", lin, a, 97, wear=.40, depth=.15, under=clay, dust=0)
        W, H = keep
        n = np.asarray(Image.open(OUT + "/stars_n.png")).copy(); n[..., 3] = 0
        Image.fromarray(n, "RGBA").save(OUT + "/stars_n.png")
    if want("stone"):
        plain("stone", wea, 0)                           # for lintels, steps, rims
    if want("detail"):
        WRH = load("worn_rock_natural_01_disp.png", 1024, True)
        SANDH = load("dense_sand_disp.png", 1024, True)
        # close up: grain that goes over everything, 0.6 m
        g = np.asarray(Image.fromarray(WRH).resize((512, 512), Image.LANCZOS))
        g = g - blur(g, 14)
        g /= g.std()
        gx = (np.roll(g, -1, 1) - np.roll(g, 1, 1)) * 0.36
        gy = -(np.roll(g, -1, 0) - np.roll(g, 1, 0)) * 0.36
        l = lum(np.asarray(Image.open(A + "/tex/worn_rock_natural_01_diff.jpg").convert("RGB").resize((512, 512), Image.LANCZOS)).astype(np.float32) / 255)
        l = l - blur(l, 20)
        l = 0.5 + np.clip(l * 1.7 + g * 0.045, -0.45, 0.45)
        # sand grains beside it, in alpha: a height that ripples
        s = np.asarray(Image.fromarray(SANDH).resize((512, 512), Image.LANCZOS))
        s = 0.5 + np.clip((s - blur(s, 24)) * 0.16, -.5, .5)
        im = np.dstack([0.5 - gx * 0.5, 0.5 - gy * 0.5, l, s])
        Image.fromarray((np.clip(im, 0, 1) * 255 + .5).astype(np.uint8), "RGBA").save(OUT + "/detail.png")
        print("detail")


main(sys.argv[1:])
