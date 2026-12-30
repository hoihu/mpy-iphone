"""The painter's tools for paint.py: noise, washes, ridges, trees, grass, water,
paper. A picture is a float array H x W x 3 (0..1), twice as large as on the
phone, so that every edge is soft after it is made small."""
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

K = 2
W, H = 750 * K, 1334 * K
YY, XX = np.mgrid[0:H, 0:W].astype(np.float32)


def rgb(h):
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255


def mix(a, b, t):
    return a + (b - a) * t


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def grid(rng, gw, gh, w=W, h=H):
    """Soft noise, -1..1: gw x gh knots over the picture."""
    g = rng.uniform(-1, 1, (max(2, int(gh)) + 3, max(2, int(gw)) + 3)).astype(np.float32)
    im = Image.fromarray(g).resize((int(w * 1.0), int(h * 1.0)), Image.BICUBIC,
                                   box=(1, 1, g.shape[1] - 1, g.shape[0] - 1))
    return np.asarray(im)


def fbm(rng, gw, gh, octaves=5, fall=0.5, w=W, h=H):
    out, amp, total = 0, 1.0, 0.0
    for i in range(octaves):
        out = out + grid(rng, min(gw * 2 ** i, w / 2), min(gh * 2 ** i, h / 2), w, h) * amp
        total += amp
        amp *= fall
    return out / total


def line(rng, knots, octaves=6, fall=0.5, ridged=False, n=W):
    """A noise curve over the width, about -1..1."""
    out, amp = np.zeros(n, np.float32), 1.0
    for i in range(octaves):
        k = int(knots * 2 ** i) + 4
        g = rng.uniform(-1, 1, k).astype(np.float32)
        v = np.asarray(Image.fromarray(g[None]).resize((n, 1), Image.BICUBIC, box=(1, 0, k - 1, 1)))[0]
        if ridged:
            v = 1 - 2 * np.abs(v)
        out += v * amp
        amp *= fall
    return out / 1.8


def blur(mask, r):
    im = Image.fromarray((np.clip(mask, 0, 1) * 255).astype(np.uint8))
    return np.asarray(im.filter(ImageFilter.GaussianBlur(r * K)), np.float32) / 255


def box(a, r):
    """The mean of the (2r+1) x (2r+1) around each place."""
    for axis in (0, 1):
        pad = [(r + 1, r) if i == axis else (0, 0) for i in range(2)]
        c = np.cumsum(np.pad(a, pad, "edge"), axis, dtype=np.float64)
        n = c.shape[axis]
        a = (np.take(c, range(2 * r + 1, n), axis) - np.take(c, range(0, n - 2 * r - 1), axis)) / (2 * r + 1)
    return a


def ramp(stops, t):
    """Colours over t (0..1): stops are (place, colour)."""
    p = [s[0] for s in stops]
    c = np.stack([rgb(s[1]) if isinstance(s[1], str) else s[1] for s in stops])
    return np.stack([np.interp(t, p, c[:, i]) for i in range(3)], -1).astype(np.float32)


def lay(pic, mask, color):
    """Paint: color (one, or a picture of its own) through the mask."""
    m = mask[..., None]
    pic *= 1 - m
    pic += color * m


def sky(rng, stops, streak=0.035):
    """A wash from top to bottom, pulled sideways by a broad brush."""
    y = YY / H
    y = y + fbm(rng, 2, 14, 4) * streak + fbm(rng, 3, 90, 3) * streak * 0.25
    return ramp(stops, y)


def disc(pic, x, y, r, color, halo=None, strength=0.5, reach=5):
    x, y, r = x * K, y * K, r * K
    d = np.sqrt((XX - x) ** 2 + (YY - y) ** 2)
    if halo is not None:
        g = np.exp(-((d / (r * reach)) ** 1.1) * 2.2) * strength
        pic += (halo - pic) * g[..., None]
    lay(pic, smooth(r + 1.2, r - 1.2, d), color)


def ridge(pic, rng, top, color, foot=None, fade=260, texture=0.05, edge=0.05):
    """A hill below the curve top (phone pixels over the width): color at its
    crest, washing into foot over fade pixels."""
    t = top * K
    m = smooth(-0.8, 0.8, YY - t[None, :])
    depth = np.clip((YY - t[None, :]) / (fade * K), 0, 1)
    c = color[None, None] if foot is None else color + (foot - color) * (depth ** 0.9)[..., None]
    n = fbm(rng, 10, 30, 4)
    n2 = fbm(rng, 34, 70, 3)
    c = c * (1 + (n * texture + n2 * texture * 0.7)[..., None])
    # pigment gathers at the edge
    c = c * (1 - (np.exp(-np.abs(YY - t[None, :]) / (5 * K)) * edge)[..., None])
    lay(pic, m, c)
    return m


def mist(pic, rng, y, thick, color, strength=0.8, knots=3):
    n = fbm(rng, knots, 10, 4)
    d = (YY / K - y + n * thick * 0.8) / thick
    lay(pic, np.exp(-d * d) * strength * (0.75 + 0.25 * fbm(rng, 2, 4, 3)), color)


class Ink:
    """A mask to draw into with PIL, as large as the picture."""

    def __init__(self):
        self.im = Image.new("L", (W, H), 0)
        self.d = ImageDraw.Draw(self.im)

    def poly(self, pts, v=255):
        self.d.polygon([(x * K, y * K) for x, y in pts], fill=v)

    def dot(self, x, y, r, v=255):
        self.d.ellipse([(x - r) * K, (y - r) * K, (x + r) * K, (y + r) * K], fill=v)

    def stroke(self, pts, w0, w1, v=255):
        """A brush stroke that goes from width w0 to w1."""
        p = np.array(pts, np.float32)
        t = np.gradient(p, axis=0)
        n = np.stack([-t[:, 1], t[:, 0]], -1)
        n /= np.maximum(np.linalg.norm(n, axis=1), 1e-6)[:, None]
        w = np.linspace(w0, w1, len(p))[:, None] / 2
        self.poly(np.concatenate([p + n * w, (p - n * w)[::-1]]).tolist(), v)

    def mask(self, soft=0.0):
        im = self.im.filter(ImageFilter.GaussianBlur(soft * K)) if soft else self.im
        return np.asarray(im, np.float32) / 255


def fir(ink, rng, x, y, h, lean=0.0, full=1.0):
    """A fir, its foot at x, y: boughs in uneven tiers, as a flat brush sets them."""
    ink.stroke([(x, y), (x + lean * h, y - h)], max(1.2, h * 0.022), 0.5)
    tiers = int(7 + h / 16)
    for i in range(tiers):
        t = i / tiers
        cy = y - h * (0.10 + 0.88 * t)
        cx = x + lean * h * (0.10 + 0.88 * t)
        half = h * 0.19 * full * (1 - t) ** 0.85 + 1.0
        for side in (-1, 1):
            r = half * rng.uniform(0.62, 1.12)
            drop = r * rng.uniform(0.30, 0.52)
            up = h / tiers * rng.uniform(0.9, 1.5)
            n = 4
            tip = [(cx + side * r, cy + drop)]
            under = [(cx + side * r * (1 - (j + 1) / n), cy + drop * (1 - (j + 1) / n) * 0.75
                      + rng.uniform(0, up * 0.35)) for j in range(n)]
            ink.poly([(cx, cy - up)] + tip + under)


def bird(ink, x, y, s, tilt=0.0):
    for side in (-1, 1):
        p = [(x + side * s * t, y - s * (0.42 * np.sin(t * 2.4) - 0.10 * t) + tilt * side * s * t)
             for t in np.linspace(0, 1, 9)]
        ink.stroke(p, s * 0.13, 0.5)


def water(pic, rng, y0, tint, amount=0.35, wave=1.0, squeeze=1.0, light=None):
    """What stands above y0 (phone pixels) again below it, upside down, broken
    by ripples that grow towards us."""
    y0 = int(y0 * K)
    rows = np.arange(y0, H)
    d = (rows - y0).astype(np.float32)
    near = d / (H - y0)
    src = np.clip(y0 - d * squeeze, 0, y0 - 1)
    n = fbm(rng, 5, 150, 3)[y0:]
    n2 = fbm(rng, 14, 420, 2)[y0:]
    sy = np.clip(src[:, None] + n * (5 + 60 * near[:, None]) * wave * K, 0, y0 - 1).astype(int)
    sx = np.clip(XX[y0:] + (n2 * (2 + 22 * near[:, None]) * wave * K), 0, W - 1).astype(int)
    r = pic[sy, sx]
    r = r + (tint - r) * (amount * (0.55 + 0.45 * near[:, None]))[..., None]
    r = r * (1 + (n2 * 0.05)[..., None])
    if light is not None:
        glint = smooth(0.34, 0.60, n2 + 0.35 * n) * (1 - 0.6 * near[:, None])
        r = r + (light - r) * (glint * 0.45)[..., None]
    pic[y0:] = r
    # the shore: a thin light line
    lay(pic, np.exp(-((YY - y0) / (1.6 * K)) ** 2) * 0.35, tint * 0.5 + 0.5)


def strokes(pic, rng, sizes=((30, 1.0, .030), (15, 1.0, .040), (7.5, 1.1, .055), (3.8, 1.2, .060), (2.0, 1.25, .085)), flow=0.35):
    """The whole picture once more, laid in with a flat brush: broad strokes
    first, then finer ones where they missed something. They follow the forms
    (across the change of light) and lie level where there is none."""
    ref = Image.fromarray((np.clip(pic, 0, 1) * 255).astype(np.uint8))
    canvas = ref.filter(ImageFilter.GaussianBlur(26 * K))
    relief = Image.new("L", (W, H), 128)
    for r, dense, need in sizes:
        soft = ref.filter(ImageFilter.GaussianBlur(r * .45 * K))
        a = np.asarray(soft, np.float32) / 255
        small = soft.convert("L").resize((W // 4, H // 4), Image.BOX).filter(ImageFilter.GaussianBlur(max(1, r * .22)))
        gy, gx = np.gradient(np.asarray(small, np.float32) / 255)
        j = [box(v, 3) for v in (gx * gx, gy * gy, gx * gy)]
        ang = 0.5 * np.arctan2(2 * j[2], j[0] - j[1]) + np.pi / 2
        firm = np.clip((j[0] + j[1]) * 9000, 0, 1)
        level = fbm(rng, 3, 5, 3, w=W // 4, h=H // 4) * flow
        # turn the shorter way from level to the form's direction
        d = (ang - level + np.pi / 2) % np.pi - np.pi / 2
        ang = level + d * firm
        off = np.abs(a - np.asarray(canvas, np.float32) / 255).max(-1)
        off = box(np.asarray(Image.fromarray(off).resize((W // 4, H // 4), Image.BOX)), 1)
        step = r * .62 * K / dense
        ys, xs = np.mgrid[0:H:step, 0:W:step]
        pts = np.stack([xs.ravel(), ys.ravel()], -1) + rng.uniform(-.6, .6, (xs.size, 2)) * step
        rng.shuffle(pts)
        ix = np.clip(pts.astype(int), 0, [W - 1, H - 1])
        keep = off[np.minimum(ix[:, 1] // 4, H // 4 - 1), np.minimum(ix[:, 0] // 4, W // 4 - 1)] > (0 if r >= 30 else need)
        draw, hi = ImageDraw.Draw(canvas), ImageDraw.Draw(relief)
        for (x, y), (cx, cy) in zip(pts[keep], ix[keep]):
            t = ang[min(cy // 4, H // 4 - 1), min(cx // 4, W // 4 - 1)] + rng.normal(0, .10)
            c = a[cy, cx] * (1 + rng.normal(0, .016)) + rng.normal(0, .006, 3)
            c = tuple(int(v) for v in np.clip(c, 0, 1) * 255)
            l, w = r * K * rng.uniform(1.1, 2.3), r * K * rng.uniform(.30, .44)
            ca, sa = np.cos(t), np.sin(t)
            tail = rng.uniform(.45, .9)
            shape = [(-l, -w * .55), (-l * .86, -w), (l * .55, -w * .96), (l, -w * tail * .5), (l * .93, w * tail * .4),
                     (l * .6, w), (-l * .8, w * .94), (-l * 1.03, w * .3)]
            q = [(x + u * ca - v * sa, y + u * sa + v * ca) for u, v in shape]
            draw.polygon(q, fill=c)
            hi.polygon(q, fill=int(128 + rng.normal(0, 26)))
            if r > 5:                       # the bristles
                for _ in range(3):
                    v = rng.uniform(-.8, .8) * w
                    u0, u1 = sorted(rng.uniform(-.9, .95, 2) * l)
                    hi.line([(x + u0 * ca - v * sa, y + u0 * sa + v * ca), (x + u1 * ca - v * sa, y + u1 * sa + v * ca)],
                            fill=int(128 + rng.normal(0, 34)), width=max(1, int(w * .10)))
    out = np.asarray(canvas, np.float32) / 255
    h = np.asarray(relief.filter(ImageFilter.GaussianBlur(.8 * K)), np.float32) / 255
    lit = (h - np.roll(np.roll(h, 2 * K, 0), 2 * K, 1))
    return out * (1 + np.clip(lit, -.2, .2) * .16)[..., None]


def paper(pic, rng, grain=0.018, tooth=0.022):
    """The sheet it is painted on, and the picture on the phone's size."""
    pic = pic * (1 + (fbm(rng, 6, 10, 4) * tooth)[..., None])
    im = Image.fromarray((np.clip(pic, 0, 1) * 255 + 0.5).astype(np.uint8)).resize((W // K, H // K), Image.LANCZOS)
    a = np.asarray(im, np.float32) / 255
    g = rng.normal(0, 1, a.shape[:2]).astype(np.float32)
    fibre = (g + np.roll(g, 1, 1) + np.roll(g, 2, 1) + np.roll(g, 1, 0)) / 2
    a = a * (1 + fibre[..., None] * grain * 0.6) + g[..., None] * grain * 0.25
    return Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8))
