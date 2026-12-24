#!/usr/bin/env python3
"""Everything the game reads, in one file: build/pyramid/pyramid.pak.

  "PYR1", number of entries; per entry 64 bytes: name[32], type, a, b, c,
  offset (u64), size (u64). Types: 0 data, 1 texture (a x b, c levels, RGBA8,
  colours with gamma 2), 2 mesh (a vertices of 40 bytes, b 32 bit indices).
"""
import glob, json, math, os, struct, sys, unicodedata
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as nd

HERE = os.path.dirname(os.path.abspath(__file__))
B = HERE + "/../../../build/pyramid"
HIERO = "/System/Library/Fonts/Supplemental/NotoSansEgyptianHieroglyphs-Regular.ttf"
entries = []


def data(name, b):
    entries.append((name, 0, len(b), 0, 0, b))


def half(a):
    h, w = a.shape[:2]
    if h > 1:
        a = (a[0::2] + a[1::2]) * .5
    if w > 1:
        a = (a[:, 0::2] + a[:, 1::2]) * .5
    return a


def tex(name, a, gamma=True, rough_from=None, mips=True, keep=0):
    """a: floats 0..1, h x w x 4. gamma: rgb is sRGB-like (2.2) and goes to 2.0.
    rough_from: the normal map whose lost detail makes the small levels rougher."""
    a = a.astype(np.float32)
    lin = a.copy()
    if gamma:
        lin[..., :3] = a[..., :3] ** 2.2
    n = None
    if rough_from is not None:
        xy = rough_from[..., :2] * 2 - 1
        n = np.dstack([xy, np.sqrt(np.clip(1 - (xy ** 2).sum(-1), 0, 1))])
    out, lv = [], 0
    while True:
        x = lin.copy()
        if gamma:
            x[..., :3] = np.sqrt(np.clip(x[..., :3], 0, 1))
        if n is not None:
            var = 1 - np.clip(np.linalg.norm(n, axis=-1), 0, 1)
            x[..., 3] = np.clip(np.sqrt(np.sqrt(x[..., 3] ** 4 + var * 1.2)), 0, 1)
        out.append((np.clip(x, 0, 1) * 255 + .5).astype(np.uint8).tobytes())
        lv += 1
        if not mips or min(lin.shape[:2]) <= 4 or (keep and lv >= keep):
            break
        lin = half(lin)
        if n is not None:
            n = half(n)
    entries.append((name, 1, a.shape[1], a.shape[0], lv, b"".join(out)))


def png(p):
    return np.asarray(Image.open(p).convert("RGBA")).astype(np.float32) / 255


def surfaces():
    for n in ("ashlar lime old sea red weather rock granite plaster text0 text1 gods0 gods1 gods2 mural0 mural1 mural2 mural3 "
              "gran0 gran1 relief0 relief1 floor fcheck fred fold fmud ceil stars stone").split():
        m = png("%s/baked/%s_n.png" % (B, n))
        tex(n + "_c", png("%s/baked/%s_c.png" % (B, n)), rough_from=m)
        # the phone has 1 GB for everything: shape at half the size, except where it is what one looks at
        tex(n + "_n", m if n in "ashlar old sea red weather gran0 gran1 relief0 relief1 floor fold".split() else half(m), gamma=False)
    tex("detail", png(B + "/baked/detail.png"), gamma=False)
    r = json.load(open(B + "/baked/relief.json"))
    # the picture's first row is at the top, the wall's at the foot
    data("relief", b"".join(np.float32(r[k]).reshape(16, 16)[::-1].tobytes() for k in "ashlar lime old sea red weather rock granite".split()))


def fire():
    """64 frames, 8 x 8, that go round: the end is faded into the beginning."""
    fs = [np.asarray(Image.open(p).convert("RGB")).astype(np.float32) / 255 for p in sorted(glob.glob(B + "/fire/f_*.png"))]
    W, H = 128, 256
    at = np.zeros((H * 8, W * 8, 4), np.float32)
    for i in range(64):
        a = fs[i]
        if i < 16:
            t = i / 16
            a = a * t + fs[i + 64] * (1 - t) if i + 64 < len(fs) else a
        a = nd.gaussian_filter(a, (.8, .8, 0))
        m = a.max(-1, keepdims=True)
        # keep off the frame's border
        yy, xx = np.mgrid[0:H, 0:W]
        e = np.clip(np.minimum(np.minimum(xx, W - 1 - xx) / 8, np.minimum(yy, H - 1 - yy) / 8), 0, 1)[..., None]
        al = np.clip(m * 1.35, 0, 1) * e
        at[i // 8 * H:(i // 8 + 1) * H, i % 8 * W:(i % 8 + 1) * W] = np.dstack([(a / np.maximum(m, 1e-3)) * (1 - al ** 2) + np.float32([1, .84, .58]) * al ** 2, al])
    tex("fire", at, keep=4)


def env():
    """What polished things mirror: a hall with fires, a shaft of sun, dark
    doorways. Octahedral, up in the middle; left sharp, right soft."""
    n = 512
    v, u = np.mgrid[0:n, 0:n].astype(np.float32)
    px, pz = ((u + .5) / n - .02) / .96 * 2 - 1, ((v + .5) / n - .02) / .96 * 2 - 1
    y = 1 - np.abs(px) - np.abs(pz)
    t = np.clip(-y, 0, 1)
    x = px + np.where(px >= 0, -t, t)
    z = pz + np.where(pz >= 0, -t, t)
    l = np.sqrt(x * x + y * y + z * z)
    d = np.stack([x / l, y / l, z / l], -1)
    az = np.arctan2(d[..., 0], -d[..., 2])
    el = np.arcsin(np.clip(d[..., 1], -1, 1))
    wall = np.exp(-((el - .1) / .55) ** 2)
    blocks = .75 + .25 * np.sin(az * 9 + np.floor(el * 9) * 2.1) * np.sin(el * 28)
    c = np.float32([.42, .25, .12]) * (wall * blocks)[..., None] * .9
    c += np.float32([.20, .13, .07]) * np.clip(-d[..., 1], 0, 1)[..., None] * 1.2
    for a in (.9, 2.6, -1.7):                          # doorways
        k = np.exp(-(np.angle(np.exp(1j * (az - a))) / .16) ** 4) * (el < .35) * (el > -.5)
        c *= (1 - .85 * k)[..., None]
    for a, e, s, p in ((.3, .22, .055, 9), (1.75, .3, .04, 8), (-.8, .26, .05, 9), (-2.4, .2, .06, 9), (2.9, .33, .035, 7), (-1.45, .4, .03, 6)):
        w = np.float32([math.sin(a) * math.cos(e), math.sin(e), -math.cos(a) * math.cos(e)])
        g = np.arccos(np.clip(d @ w, -1, 1))
        c += np.float32([1, .56, .2])[None, None] * (p * np.exp(-(g / s) ** 2) + .8 * np.exp(-g / .16))[..., None]
    sun = np.float32([.4, .86, -.32]); sun /= np.linalg.norm(sun)
    g = np.arccos(np.clip(d @ sun, -1, 1))
    c += np.float32([1, .95, .85])[None, None] * (12 * np.exp(-(g / .13) ** 4) + 1.2 * np.exp(-g / .3))[..., None]
    k = np.exp(-(np.angle(np.exp(1j * (az - 2.2))) / .10) ** 2) * np.clip(1 - np.abs(el - .2) / .7, 0, 1)
    c += np.float32([1, .9, .7])[None, None] * (2.2 * k)[..., None]
    soft = np.zeros_like(c)                            # blurred over the sphere, coarsely
    q = 64
    ds, cs = nd.zoom(d, (q / n, q / n, 1), order=1).reshape(-1, 3), c.reshape(q, n // q, q, n // q, 3).mean((1, 3)).reshape(-1, 3)
    w = np.exp((ds @ ds.T - 1) * 14)
    s = (w @ cs) / w.sum(1, keepdims=True)
    soft = nd.zoom(s.reshape(q, q, 3), (n / q, n / q, 1), order=1)
    e = np.concatenate([c, soft], 1)
    e = np.sqrt(np.clip(e / 12, 0, 1))
    a = np.dstack([e, np.ones(e.shape[:2], np.float32)])
    tex("env", a[::2, ::2], gamma=False, mips=False)


def papyrus():
    r = np.random.default_rng(4)
    n = 1024
    def fib(sy, sx, seed):
        q = np.random.default_rng(seed).standard_normal((n, n)).astype(np.float32)
        q = nd.gaussian_filter(q, (sy, sx), mode="wrap")
        return q / q.std()
    f = fib(1.0, 60, 1) * .5 + fib(1.0, 60, 2) * .2 + fib(60, 1.2, 3) * .42 + fib(7, 90, 5) * .5 + fib(90, 9, 6) * .4
    spots = fib(40, 40, 7)
    base = np.float32([.80, .64, .40])
    c = base * (1 + .055 * f + .05 * spots)[..., None]
    c[..., 2] *= 1 - .03 * spots
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32) / n
    e = np.minimum(np.minimum(xx, 1 - xx), np.minimum(yy, 1 - yy)) + .010 * fib(9, 9, 8) + .003 * fib(2, 2, 9)
    c *= (.52 + .48 * np.clip(e / .05, 0, 1))[..., None]
    a = np.clip((e - .008) * 260, 0, 1)
    im = np.dstack([np.clip(c, 0, 1), a]).astype(np.float32)
    im[..., :3] = im[..., :3]
    tex("papyrus", im, gamma=False, mips=False)


ICONS = {"ankh": "S034", "eye": "D010", "cat": "E013", "obelisk": "O025", "sarco": "A055", "pool": "N037", "treasure": "W014", "jackal": "E016",
         "column": "O029", "sun": "N005", "fire": "Q007", "scarab": "L001", "foot": "D056", "feather": "H006", "guard": "C006", "tree": "M001", "abyss": "N026", "forest": "O028"}


def ui():
    """Letters (Cinzel, OFL) in two sizes and the pictures, white for tinting."""
    n = 1024
    at = np.zeros((n, n, 4), np.float32)
    at[..., :3] = 1
    x = y = 2
    row = 0
    meta = b""
    count = 0

    def put(a, rgb=None):
        nonlocal x, y, row
        h, w = a.shape
        if x + w + 3 > n:
            x, y, row = 2, y + row + 3, 0
        at[y:y + h, x:x + w, 3] = a
        if rgb is not None:
            at[y:y + h, x:x + w, :3] = rgb
        r = (x, y, w, h)
        x += w + 3
        row = max(row, h)
        return r

    for size, wght in ((34, 700), (84, 800)):
        f = ImageFont.truetype(B + "/assets/Cinzel.ttf", size)
        f.set_variation_by_axes([wght])
        asc = f.getmetrics()[0]
        for c in range(32, 127):
            ch = chr(c)
            b = f.getbbox(ch)
            w, h = max(1, b[2] - b[0]), max(1, b[3] - b[1])
            im = Image.new("L", (w + 2, h + 2), 0)
            ImageDraw.Draw(im).text((1 - b[0], 1 - b[1]), ch, font=f, fill=255)
            q = put(np.asarray(im).astype(np.float32) / 255)
            meta += struct.pack("<4H3h2x", *q, b[0] - 1, b[1] - 1 - asc, int(round(f.getlength(ch))))
            count += 1
    names = b""
    for k, g in ICONS.items():
        f = ImageFont.truetype(HIERO, 600)
        ch = unicodedata.lookup("EGYPTIAN HIEROGLYPH " + g)
        b = f.getbbox(ch)
        im = Image.new("L", (b[2] - b[0] + 60, b[3] - b[1] + 60), 0)
        ImageDraw.Draw(im).text((30 - b[0], 30 - b[1]), ch, font=f, fill=255)
        ink = np.asarray(im).astype(np.float32) / 255
        sil = nd.binary_fill_holes(nd.binary_closing(ink > .4, iterations=4)).astype(np.float32)
        s = 104 / max(ink.shape)
        sz = (max(1, int(ink.shape[1] * s)), max(1, int(ink.shape[0] * s)))
        ink = np.asarray(Image.fromarray((ink * 255).astype(np.uint8)).resize(sz, Image.LANCZOS)).astype(np.float32) / 255
        sil = np.asarray(Image.fromarray((np.maximum(sil, ink[0, 0]) * 255).astype(np.uint8)).resize(sz, Image.LANCZOS)).astype(np.float32) / 255
        al = np.maximum(sil, ink)
        q = put(al, (1 - .86 * ink)[..., None] * np.ones(3))
        names += k.encode().ljust(12, b"\0") + struct.pack("<4H", *q)
    # shapes: a soft disc, a ring, a rounded square, an arrow, a diamond
    yy, xx = np.mgrid[0:128, 0:128].astype(np.float32) - 63.5
    d = np.hypot(xx, yy)
    dia = np.abs(xx) * .92 + np.where(yy < 0, np.maximum(-yy * 1.0, 0) * 0 + np.where(yy < -34, 999, 0), yy * .98)
    top = (yy >= -34) & (np.abs(xx) * .5 + np.abs(yy + 14) < 34 + 1e-3) if False else None
    pts = [(-30, -36), (30, -36), (54, -10), (0, 54), (-54, -10)]
    im = Image.new("L", (512, 512), 0)
    dr = ImageDraw.Draw(im)
    P = [((a + 64) * 4, (b + 64) * 4) for a, b in pts]
    dr.polygon(P, fill=255)
    al = np.asarray(im.resize((128, 128), Image.LANCZOS)).astype(np.float32) / 255
    im = Image.new("L", (512, 512), 255)
    dr = ImageDraw.Draw(im)
    dr.polygon(P, outline=60, width=16)
    for a, b in (((-54, -10), (54, -10)), ((-30, -36), (-18, -10)), ((30, -36), (18, -10)), ((-18, -10), (0, 54)), ((18, -10), (0, 54)), ((-18, -10), (0, -36)), ((18, -10), (0, -36))):
        dr.line([((a[0] + 64) * 4, (a[1] + 64) * 4), ((b[0] + 64) * 4, (b[1] + 64) * 4)], fill=110, width=10)
    sh = np.asarray(im.resize((128, 128), Image.LANCZOS)).astype(np.float32) / 255
    ar = Image.new("L", (512, 512), 0)
    ImageDraw.Draw(ar).polygon([(256, 40), (450, 250), (330, 250), (330, 470), (182, 470), (182, 250), (62, 250)], fill=255)
    ar = np.asarray(ar.resize((128, 128), Image.LANCZOS)).astype(np.float32) / 255
    mp = Image.new("L", (512, 512), 0)
    dm = ImageDraw.Draw(mp)
    dm.rounded_rectangle((70, 90, 442, 422), 26, fill=255)
    mpi = np.asarray(mp.resize((128, 128), Image.LANCZOS)).astype(np.float32) / 255
    ms = Image.new("L", (512, 512), 255)
    dm = ImageDraw.Draw(ms)
    for q in ([(120, 150), (300, 150), (300, 250), (390, 250)], [(120, 360), (120, 250), (210, 250), (210, 360), (390, 360)], [(390, 150), (390, 190)]):
        dm.line(q, fill=40, width=26, joint="curve")
    msh = np.asarray(ms.resize((128, 128), Image.LANCZOS)).astype(np.float32) / 255
    for k, a, c in (("disc", np.clip(62 - d, 0, 1), None), ("ring", np.clip(4 - np.abs(d - 57), 0, 1), None),
                    ("glow", np.clip(1 - d / 63, 0, 1) ** 2, None), ("arrow", ar, None), ("gem", al, sh[..., None] * np.ones(3)),
                    ("map", mpi, msh[..., None] * np.ones(3)), ("white", np.ones((16, 16), np.float32), None)):
        q = put(a.astype(np.float32), c)
        names += k.encode().ljust(12, b"\0") + struct.pack("<4H", *q)
    assert y + row < n, (y, row)
    tex("ui", at, gamma=False, mips=False)
    data("font", meta)
    data("icons", names)


def sprites():
    """Dust, light, webs, prints: 4 x 4 fields of 256."""
    n = 256
    yy, xx = (np.mgrid[0:n, 0:n].astype(np.float32) + .5) / n * 2 - 1
    d = np.hypot(xx, yy)
    F = []
    one = np.ones((n, n, 3), np.float32)
    F.append(np.dstack([one, np.clip(1 - d, 0, 1) ** 2 * (3 - 2 * np.clip(1 - d, 0, 1))]))                      # 0 soft dot
    F.append(np.dstack([one, np.exp(-d * 5.2) * np.clip((1 - d) * 3, 0, 1)]))                                  # 1 light round a flame
    r = np.random.default_rng(3)
    # 2 a corner web, 3 a hanging one, 4 a ceiling web
    def web(kind, seed):
        r = np.random.default_rng(seed)
        S = 4
        im = Image.new("L", (n * S, n * S), 0)
        dr = ImageDraw.Draw(im)
        c = {0: (0, 0), 1: (.5, 0), 2: (.5, .5)}[kind]
        spokes = {0: 9, 1: 11, 2: 17}[kind]
        a0, a1 = {0: (0, math.pi / 2), 1: (.12, math.pi - .12), 2: (0, 2 * math.pi)}[kind]
        A = [a0 + (a1 - a0) * (i + (r.uniform(-.28, .28) if 0 < i < spokes - 1 else 0)) / (spokes - (0 if kind == 2 else 1)) for i in range(spokes)]
        L = [r.uniform(.72, 1.0) * (.97 if kind != 2 else .48) for _ in A]
        def P(a, q):
            return ((c[0] + math.cos(a) * q) * n * S, (c[1] + math.sin(a) * q) * n * S)
        for a, q in zip(A, L):
            dr.line([P(a, 0), P(a, q)], fill=210, width=S)
        for k in range(24):
            q = (.05 + .95 * (k / 24) ** 1.15) * (1 if kind != 2 else .5)
            for i in range(spokes - (0 if kind == 2 else 1)):
                j = (i + 1) % spokes
                if r.random() < .13 or q > min(L[i], L[j]):
                    continue
                a, b = A[i], A[j] + (2 * math.pi if j < i else 0)
                pts = [P(a + (b - a) * t, q * (1 - .13 * math.sin(math.pi * t)) * r.uniform(.995, 1.005)) for t in np.linspace(0, 1, 7)]
                dr.line(pts, fill=int(r.uniform(110, 190)), width=max(1, S * 3 // 4))
        a = np.asarray(im.resize((n, n), Image.LANCZOS)).astype(np.float32) / 255
        dust = nd.gaussian_filter(r.standard_normal((n, n)).astype(np.float32), 6)
        fz = nd.gaussian_filter(a, 3) * np.clip(dust / dust.std() * .5 + .4, 0, 1.4)
        return np.dstack([one, np.clip(a * .8 + fz * .75, 0, 1)])
    F += [web(0, 5), web(1, 6), web(2, 7)]
    # 5, 6 footprints in sand, left and right: dark hollow, lit rim (grey: 0.5 leaves the ground as it is)
    for sgn in (1, -1):
        x, y = xx * sgn, yy
        sole = np.minimum(1 - np.hypot((x - .02 - .10 * (y + .35)) / .33, (y + .38) / .50), 1e9)
        heel = 1 - np.hypot((x + .03) / .25, (y - .60) / .30)
        waist = 1 - np.hypot((x - .03) / .20, (y - .22) / .42)
        s = np.clip(np.maximum(np.maximum(sole, heel), waist) * 5, 0, 1)
        tread = .75 + .25 * np.sin(y * 34)
        g = nd.gaussian_filter(s, 5)
        rim = np.clip(nd.gaussian_filter(s, 9) - s * .9, 0, 1)
        F.append(np.dstack([one * (.22 + .9 * rim * (1 - s))[..., None], np.clip(g * .62 * tread + rim * .35, 0, 1)]))
    # 8 (7): a puff of dust
    q = nd.gaussian_filter(r.standard_normal((n, n)).astype(np.float32), 13)
    q2 = nd.gaussian_filter(r.standard_normal((n, n)).astype(np.float32), 5)
    puff = np.clip(1.05 - d * 1.15 + q / q.std() * .17 + q2 / q2.std() * .07, 0, 1) * np.clip((1 - d) * 4, 0, 1)
    F.append(np.dstack([one, puff ** 1.3]))
    # 8 a spark: long and thin
    F.append(np.dstack([one, np.exp(-(xx * 9) ** 2) * np.clip(1 - yy ** 2, 0, 1)]))
    # 9 a star of light
    F.append(np.dstack([one, np.clip(np.exp(-np.abs(xx * 34)) * np.clip(1 - np.abs(yy), 0, 1) ** 3 + np.exp(-np.abs(yy * 34)) * np.clip(1 - np.abs(xx), 0, 1) ** 3
                                     + np.exp(-d * 13), 0, 1)]))
    # 10 the shadow under a thing
    F.append(np.dstack([one * 0, np.clip(1 - d, 0, 1) ** 1.5]))
    # 11 sand running down
    q = nd.gaussian_filter(r.standard_normal((n, n)).astype(np.float32), (26, 1.5), mode="wrap")
    F.append(np.dstack([one, np.clip(q / q.std() * .4 + .35, 0, 1) * np.clip(1 - xx ** 2, 0, 1) ** 1.5]))
    at = np.zeros((n * 4, n * 4, 4), np.float32)
    for i, f in enumerate(F):
        at[i // 4 * n:(i // 4 + 1) * n, i % 4 * n:(i % 4 + 1) * n] = f
    tex("sprites", at, gamma=False, keep=4)


def meshes():
    for p in sorted(glob.glob(B + "/baked/mesh_*.npz")):
        z = np.load(p)
        name = os.path.basename(p)[5:-4]
        n = len(z["p"])
        v = np.zeros((n, 40), np.uint8)
        v[:, 0:12] = z["p"].astype("<f4").view(np.uint8).reshape(n, 12)
        s8 = lambda a: np.clip(np.round(a * 127), -127, 127).astype(np.int8).view(np.uint8)
        v[:, 12:15] = s8(z["n"])
        v[:, 16:19] = s8(z["t"])
        if "bone" in z:
            v[:, 15] = z["bone"].astype(np.uint8)
        v[:, 20:28] = z["uv"].astype("<f4").view(np.uint8).reshape(n, 8)
        v[:, 28:36] = z["lm"].astype("<f4").view(np.uint8).reshape(n, 8)
        v[:, 36:40] = (np.clip(z["c"], 0, 1) * 255 + .5).astype(np.uint8)
        ix = z["i"].astype("<u4").reshape(-1)
        entries.append((name, 2, n, len(ix), 0, v.tobytes() + ix.tobytes()))
        print("mesh", name, n, len(ix) // 3)
    for p in sorted(glob.glob(B + "/baked/ptex_*_c.png")):
        n = os.path.basename(p)[5:-6]
        m = png(p[:-6] + "_n.png")
        tex(n + "_c", png(p), rough_from=m)
        tex(n + "_n", half(m) if len(m) > 700 else m, gamma=False)
    for p in sorted(glob.glob(B + "/baked/pic_*.png")):
        a = png(p)
        tex(os.path.basename(p)[:-4], a, gamma=False, mips=False)


data("spider_body", struct.pack("<I", int(open(B + "/baked/spider_body.txt").read())))
surfaces(); fire(); env(); papyrus(); ui(); sprites(); meshes()
off = 16 + 64 * len(entries)
head = struct.pack("<4sI8x", b"PYR1", len(entries))
body = []
for name, t, a, b, c, d in entries:
    pad = -off % 64
    body.append(b"\0" * pad)
    off += pad
    head += struct.pack("<32sIIIIQQ", name.encode(), t, a, b, c, off, len(d))
    body.append(d)
    off += len(d)
with open(B + "/pyramid.pak.part", "wb") as f:
    f.write(head)
    for x in body:
        f.write(x)
os.rename(B + "/pyramid.pak.part", B + "/pyramid.pak")
print(len(entries), "entries,", off // 1000000, "MB")

# the picture on the arcade's card, as the screen has its pixels
a = Image.open(B + "/baked/pic_title.png").convert("RGB").resize((960, 540), Image.LANCZOS).crop((120, 100, 820, 400))
a = np.asarray(a)
np.dstack([a[..., ::-1], np.zeros(a.shape[:2], np.uint8)]).astype(np.uint8).tofile(B + "/preview.raw")
