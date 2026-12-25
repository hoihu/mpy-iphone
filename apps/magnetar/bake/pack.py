#!/usr/bin/env python3
"""Everything the game reads, in one file: build/magnetar/magnetar.pak.

  "MAG1", number of entries; per entry 64 bytes: name[32], type, a, b, c,
  offset (u64), size (u64). Types: 0 data, 1 texture (a x b, c levels, RGBA8,
  colours with gamma 2), 2 mesh (a vertices of 40 bytes, b 32 bit indices).
"""
import glob, math, os, struct, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as nd
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import station
from kit import weld, V, unit
B = HERE + "/../../../build/magnetar"
entries = []

# the light's parts: how much of each the maps hold at 255, and their colours
LM = np.float32([1.1, 1.1, 2.6, .5])
ENV = 14.0
WHITE, WARM, COOL = (.90, .96, 1.0), (1.0, .80, .56), (.74, .88, 1.0)
RED, STARC, COREC = (1.0, .075, .03), (.60, .75, 1.0), (.26, .68, 1.0)
TINT = {"dock": (COOL, WARM, STARC, RED), "way0": (WHITE, WHITE, STARC, RED), "assembly": (WARM, COOL, STARC, RED), "way1": (WARM, WARM, STARC, RED),
        "gallery": (WHITE, WARM, STARC, RED), "way2": (COOL, COOL, STARC, RED), "reactor": (WARM, WARM, COREC, RED)}
POWER = {"gallery": (.45, .45, 1.15, 1), "reactor": (1.5, 1.5, 1.5, 1), "assembly": (1, 1, 1.0, 1)}


def data(name, b):
    entries.append((name, 0, len(b), 0, 0, b))


def half(a):
    if a.shape[0] > 1: a = (a[0::2] + a[1::2]) * .5
    if a.shape[1] > 1: a = (a[:, 0::2] + a[:, 1::2]) * .5
    return a


def tex(name, a, gamma=True, rough_from=None, mips=True, keep=0):
    """gamma: rgb is sRGB-like (2.2) and goes to 2.0. rough_from: the normal
    map whose lost detail makes the small levels rougher."""
    lin = a.astype(np.float32).copy()
    if gamma: lin[..., :3] = lin[..., :3] ** 2.2
    n = None
    if rough_from is not None:
        xy = rough_from[..., :2] * 2 - 1
        n = np.dstack([xy, np.sqrt(np.clip(1 - (xy ** 2).sum(-1), 0, 1))])
    out, lv = [], 0
    while True:
        x = lin.copy()
        if gamma: x[..., :3] = np.sqrt(np.clip(x[..., :3], 0, 1))
        if n is not None:
            var = 1 - np.clip(np.linalg.norm(n, axis=-1), 0, 1)
            x[..., 3] = np.clip(np.sqrt(np.sqrt(x[..., 3] ** 4 + var * 1.0)), 0, 1)
        out.append((np.clip(x, 0, 1) * 255 + .5).astype(np.uint8).tobytes()); lv += 1
        if not mips or min(lin.shape[:2]) <= 4 or (keep and lv >= keep): break
        lin = half(lin)
        if n is not None: n = half(n)
    entries.append((name, 1, a.shape[1], a.shape[0], lv, b"".join(out)))


def png(p):
    return np.asarray(Image.open(p).convert("RGBA")).astype(np.float32) / 255


def surfaces():
    for n in "wall floor ceil trim dark hull hazard".split():
        c, m = png("%s/baked/%s_c.png" % (B, n)), png("%s/baked/%s_n.png" % (B, n))
        tex(n + "_c", c, rough_from=m)
        tex(n + "_n", half(m) if len(m) > 1024 else m, gamma=False)


def booms():
    for q in (1, 2):
        at = np.zeros((2048, 2048, 4), np.float32); S = 256
        yy, xx = np.mgrid[0:S, 0:S]
        e = np.clip(np.minimum(np.minimum(xx, S - 1 - xx), np.minimum(yy, S - 1 - yy)) / 14, 0, 1)[..., None]
        for i in range(64):
            a = png("%s/boom%d/b_%02d.png" % (B, q, i))
            a[..., 3:] *= e
            # what lies under the cover keeps its colour to the very rim
            bl = nd.gaussian_filter(a * np.r_[1, 1, 1, 1].astype(np.float32) * np.dstack([a[..., 3:]] * 3 + [np.ones_like(a[..., 3:])]), (5, 5, 0))
            under = bl[..., :3] / np.maximum(bl[..., 3:], 1e-3)
            k = np.clip(a[..., 3:] * 4, 0, 1)
            a[..., :3] = a[..., :3] * k + np.clip(under, 0, 1) * (1 - k)
            at[i // 8 * S:(i // 8 + 1) * S, i % 8 * S:(i % 8 + 1) * S] = a
        tex("boom%d" % q, at, keep=4)


def octa_dirs(n, pad=.02):
    v, u = np.mgrid[0:n, 0:n].astype(np.float32)
    px, pz = ((u + .5) / n - pad) / (1 - 2 * pad) * 2 - 1, ((v + .5) / n - pad) / (1 - 2 * pad) * 2 - 1
    y = 1 - np.abs(px) - np.abs(pz); t = np.clip(-y, 0, 1)
    d = np.stack([px + np.where(px >= 0, -t, t), y, pz + np.where(pz >= 0, -t, t)], -1)
    return d / np.linalg.norm(d, axis=-1, keepdims=True)


def pano(img, d):
    """what an equirectangular picture shows in the directions d (its middle is north, -z)"""
    h, w = img.shape[:2]
    u = (np.arctan2(d[..., 0], -d[..., 2]) / (2 * math.pi) + .5) * w - .5
    v = np.arccos(np.clip(d[..., 1], -1, 1)) / math.pi * h - .5
    return np.stack([nd.map_coordinates(img[..., c], [v, u], order=1, mode="grid-wrap") for c in range(3)], -1)


def mirrors():
    """one picture as it is (256 x 256), beside it four of 128 x 128, blurred as rougher
    and rougher metal shows it"""
    D = octa_dirs(256)
    LV = (700, 210, 70, 22)
    for i, zn in enumerate(station.ZONES):
        z = np.load("%s/baked/light_%s.npz" % (B, zn["name"]))
        env = z["env"].astype(np.float32)
        g = [pano(nd.gaussian_filter(np.minimum(e, 60), (1.2, 1.2, 0)), D) for e in env]
        # rough things see it blurred, over the sphere; from a small copy, weighted by solid angle
        eh, ew = 64, 128
        el = (np.arange(eh) + .5) / eh * math.pi; az = ((np.arange(ew) + .5) / ew - .5) * 2 * math.pi
        E, A = np.meshgrid(el, az, indexing="ij")
        W = np.stack([np.sin(E) * np.sin(A), np.cos(E), -np.sin(E) * np.cos(A)], -1).reshape(-1, 3); sa = np.sin(E).ravel()
        lv = [g]
        for sharp in LV:
            k = np.exp((octa_dirs(64).reshape(-1, 3) @ W.T - 1) * sharp) * sa; k /= k.sum(1, keepdims=True)
            lv.append([(k @ e.reshape(eh, 512 // eh, ew, 1024 // ew, 3).mean((1, 3)).reshape(-1, 3)).reshape(64, 64, 3) for e in env])
        lv[1:] = [[np.stack([nd.zoom(c, 2, order=1, grid_mode=True, mode="nearest") for c in np.moveaxis(e, -1, 0)], -1) for e in b] for b in lv[1:]]
        lv = [np.concatenate([lv[0][q], np.concatenate([np.concatenate([lv[1][q], lv[2][q]], 1), np.concatenate([lv[3][q], lv[4][q]], 1)], 0)], 1) for q in range(4)]
        t, pw = TINT[zn["name"]], POWER.get(zn["name"], (1, 1, 1, 1))
        for st in range(4):
            red = (1.0, .28, .28, .04)[st]
            x = lv[3] * np.float32(t[3]) * red + lv[2] * np.float32(t[2]) * .22 * pw[2]
            if st & 1: x = x + lv[0] * np.float32(t[0]) * pw[0]
            if st & 2: x = x + lv[1] * np.float32(t[1]) * pw[1]
            tex("env%d_%d" % (i, st), np.sqrt(np.clip(np.dstack([x, lv[2].mean(-1) * pw[2]]) / ENV, 0, 1)), gamma=False, mips=False)


def noise3(d, f, seed):
    r = np.random.default_rng(seed); g = r.standard_normal((32, 32, 32)).astype(np.float32)
    return nd.map_coordinates(g, [(d[..., c] * f + 40) % 32 for c in range(3)], order=3, mode="grid-wrap")


def sky():
    """a dead star that spins, its field drawn in glowing gas, and the world it is slowly boiling away"""
    n = 2048; d = octa_dirs(n, .004); S = station.STAR.astype(np.float32)
    fb = lambda f, s: sum(noise3(d, f * 2 ** i, s + i) * .52 ** i for i in range(6))
    q = fb(1.6, 5); q2 = fb(2.4, 25); band = np.exp(-((d @ unit((.35, .8, -.3)).astype(np.float32) + .15 * q) / .30) ** 2)
    neb = np.clip(q * .45 + .25, 0, 2) * band
    c = np.float32([.05, .10, .24]) * (neb * 1.1)[..., None] + np.float32([.32, .05, .16]) * (np.clip(q2 * .6 - .1, 0, 2) * band * .55)[..., None] + np.float32([.0015, .002, .004])
    c *= np.clip(1 - np.clip(fb(3.1, 45) * .8 - .3, 0, 1) * .9, 0, 1)[..., None]                  # dust lanes
    r = np.random.default_rng(8)
    st = np.zeros((n, n, 3), np.float32)
    k = 9000; ix, iy = r.integers(2, n - 2, k), r.integers(2, n - 2, k); m = r.pareto(1.5, k) * .05 + .02
    tint = np.float32([(1, .8, .6), (.7, .85, 1), (1, 1, 1), (.8, .9, 1)])[r.integers(0, 4, k)]
    np.add.at(st, (iy, ix), tint * np.minimum(m, 4)[:, None])
    st = nd.gaussian_filter(st, (.42, .42, 0)) * 1.3
    # the world: low in the north, lit from the star's side
    P = unit((.30, -.13, -1.)).astype(np.float32); R = math.radians(17)
    ca = d @ P; ang = np.arccos(np.clip(ca, -1, 1)); disc = np.clip((R - ang) * n / 2.2, 0, 1)
    # the point on it
    D = 1 / math.sin(R); b = ca * D; h2 = np.clip(1 - (D * D - b * b), 0, 1); t = b - np.sqrt(h2)
    N = d * t[..., None] - P * D; N /= np.maximum(np.linalg.norm(N, axis=-1, keepdims=True), 1e-6)
    L = unit(S * 1.0 - P * .35).astype(np.float32)
    nl = N @ L
    ax = unit((.25, 1, .15)).astype(np.float32); lat = N @ ax
    w = sum(noise3(N, 3 * 2 ** i, 60 + i) * .6 ** i for i in range(7))
    bands = .5 + .5 * np.sin(lat * 17 + w * 1.5); land = np.clip(w * .8 + .4, 0, 1)
    body = (np.float32([.50, .30, .20]) * (bands * .7 + .2)[..., None] + np.float32([.62, .52, .44]) * ((1 - bands) * .65)[..., None]) * (.55 + .45 * land)[..., None]
    lava = np.clip(1 - np.abs(sum(noise3(N, 5 * 2 ** i, 90 + i) * .62 ** i for i in range(6))) * 3.2, 0, 1) ** 3 * np.clip(.3 - nl, 0, 1) * np.clip(.6 + .7 * noise3(N, 4, 99), 0, 1.4)
    pl = body * (np.clip(nl + .04, 0, 1) ** .85)[..., None] * .80 + np.float32([1.4, .30, .05]) * (lava * .9)[..., None]
    rim = np.clip(1 - np.abs(N @ d[..., :, None])[..., 0] if False else 1 - np.abs((N * d).sum(-1)), 0, 1) ** 3
    pl += np.float32([.30, .60, 1.0]) * (rim * np.clip(nl + .25, 0, 1) * .8)[..., None]
    c = (c + st) * (1 - disc[..., None]) + pl * disc[..., None]
    air = np.exp(-np.clip(ang - R, 0, 9) / .018) * (1 - disc) * np.clip((unit(S - P * (S @ P)) * 1.).astype(np.float32) @ np.moveaxis((d - P * ca[..., None]) / np.maximum(np.sin(ang), 1e-3)[..., None], -1, 0).reshape(3, -1), 0, 1).reshape(n, n)
    c += np.float32([.25, .5, 1]) * (air * .30)[..., None]
    # the star, its field lines (a dipole, seen from the side), two beams
    a1 = unit(np.cross(S, (.3, 1, .2))).astype(np.float32); a2 = np.cross(S, a1).astype(np.float32)
    x, y, f = d @ a1, d @ a2, d @ S
    rr = np.hypot(x, y) + 1e-5; front = f > 0
    th = np.arctan2(y, x)
    g = np.exp(-(rr / .010) ** 2) * 60 + .055 / (rr * 9 + .02) ** 1.5 * np.exp(-rr * 5) * .5
    lines = 0
    wob = .10 * noise3(d, 9, 120)
    for LL in (.045, .075, .115, .165, .23):
        rl = LL * np.cos(th + wob) ** 2                                   # r = L cos^2 of the latitude
        lines = lines + np.exp(-((rr - rl) / (.0016 + .035 * rl)) ** 2) * (.10 / LL) * .10 * (rl > .012)
    beam = np.exp(-(x / (.004 + .05 * np.abs(y))) ** 2) * np.exp(-np.abs(y) * 4.2) * .9 * (.75 + .25 * noise3(d, 30, 130))
    c += (np.float32([.72, .86, 1]) * (g * front)[..., None] + np.float32([.45, .40, 1.0]) * (lines * front * 7)[..., None] + np.float32([.45, .75, 1]) * (np.clip(beam, 0, 9) * front)[..., None]) * (1 - disc[..., None])
    a = np.dstack([np.sqrt(np.clip(c / 4, 0, 1)), np.ones((n, n), np.float32)])
    tex("sky", a, gamma=False, mips=False)
    Image.fromarray((np.clip(a[..., :3], 0, 1) * 255).astype(np.uint8)).resize((1024, 1024)).save(B + "/sky.png")


def sprites():
    """light, smoke, sparks, scars: 4 x 4 fields of 256."""
    n = 256; yy, xx = (np.mgrid[0:n, 0:n].astype(np.float32) + .5) / n * 2 - 1; d = np.hypot(xx, yy); th = np.arctan2(yy, xx)
    one = np.ones((n, n, 3), np.float32); F = []
    def g(s, seed, k=0):
        q = nd.gaussian_filter(np.random.default_rng(seed).standard_normal((n, n)).astype(np.float32), s); return q / q.std()
    edge = np.clip((1 - d) * 5, 0, 1); box = np.clip((1 - np.maximum(np.abs(xx), np.abs(yy))) * 12, 0, 1)
    F.append(np.dstack([one, np.clip(1 - d, 0, 1) ** 2 * (3 - 2 * np.clip(1 - d, 0, 1))]))             # 0 soft dot
    F.append(np.dstack([one, np.exp(-d * 5) * np.clip((1 - d) * 3, 0, 1)]))                            # 1 glow
    for s in (3, 13):                                                                                 # 2, 3 smoke
        p = np.clip(1.0 - d * 1.15 + g(22, s) * .20 + g(9, s + 1) * .12 + g(4, s + 2) * .06, 0, 1) * edge
        sh = np.clip(.62 + g(11, s + 3) * .13 - yy * .22 + g(5, s + 4) * .06, 0, 1)
        F.append(np.dstack([one * sh[..., None], p ** 1.25]))
    F.append(np.dstack([one, np.exp(-(xx * 7) ** 2) * np.clip(1 - yy ** 2, 0, 1) * np.clip((1 + yy) * .75, 0, 1)]))      # 4 a spark
    fl = np.exp(-np.abs(yy * 60)) * np.clip(1 - np.abs(xx), 0, 1) ** 2 + .5 * np.exp(-np.abs(xx * 70)) * np.clip(1 - np.abs(yy) * 1.7, 0, 1) ** 3 + np.exp(-d * 14)
    F.append(np.dstack([one, np.clip(fl, 0, 1) * box]))                                                 # 5 a flare
    F.append(np.dstack([one, np.exp(-((d - .80) / .06) ** 2) + .25 * np.clip(d / .8, 0, 1) ** 4 * (d < .8)]))      # 6 a ring
    rays = np.clip(.5 + g(2, 31)[128][((th / 6.2832 + .5) * 255).astype(int) % 256] * .35, 0, 1)
    sc = np.clip(1.25 - d * (1.1 + .7 * rays) + g(7, 32) * .10, 0, 1) * edge
    F.append(np.dstack([one * (.02 + .05 * np.clip(d, 0, 1))[..., None], np.clip(sc * 1.1, 0, .92)]))        # 7 scorched
    hole = np.clip((.16 - d) * 16, 0, 1); rim = np.exp(-((d - .22) / .06) ** 2); hot = np.clip(1 - d * 1.5 + g(6, 41) * .12, 0, 1) * edge
    F.append(np.dstack([(one * .03 * hole[..., None] + one * (.55 * rim)[..., None] + one * .05), np.clip(np.maximum(hole, np.maximum(rim * .8, hot * .55)), 0, 1)]))      # 8 a hit
    F.append(np.dstack([one * 0, np.clip(1 - d, 0, 1) ** 1.4]))                                           # 9 shadow
    im = Image.new("L", (n * 2, n * 2), 0); dr = ImageDraw.Draw(im); r = np.random.default_rng(5)         # 10 lightning, along y, repeats
    def bolt(x0, x1, y0, y1, w, dep):
        pts = [(x0, y0), (x1, y1)]
        for k in range(6):
            q = [pts[0]]
            for a, b in zip(pts[:-1], pts[1:]): q += [((a[0] + b[0]) / 2 + r.normal(0, 46 * .56 ** k), (a[1] + b[1]) / 2), b]
            pts = q
        dr.line(pts, fill=255, width=w)
        if dep:
            for k in r.integers(8, 56, 5): bolt(pts[k][0], pts[k][0] + r.normal(0, 90), pts[k][1], pts[k][1] + r.uniform(40, 120), 2, 0)
    bolt(256, 256, 0, 511, 6, 1)
    a = np.asarray(im.resize((n, n), Image.LANCZOS)).astype(np.float32) / 255
    F.append(np.dstack([one, np.clip(a + nd.gaussian_filter(a, 5) * 1.6 + nd.gaussian_filter(a, 14) * 1.3, 0, 1) * np.clip((1 - np.abs(xx)) * 5, 0, 1)]))
    pet = np.clip(np.cos(th * 3 + .5), 0, 1) ** 2 * .55 + np.clip(np.cos(th * 5 + 1.7), 0, 1) ** 4 * .35 + .25
    F.append(np.dstack([one, np.clip((pet + .12 * g(3, 51) - d * .95) * 2.2, 0, 1) * edge]))              # 11 muzzle, from ahead
    F.append(np.dstack([one, np.clip(1 - np.abs(xx) * (3.2 + 2.6 * np.clip(yy, -1, 1)) + g(6, 52) * .14, 0, 1) * np.clip((1 - yy) * 1.1, 0, 1) * np.clip((1 + yy) * 5, 0, 1)]))      # 12 ... from the side
    im = Image.new("L", (n * 3, n * 3), 0); dr = ImageDraw.Draw(im); r = np.random.default_rng(6); m = n * 1.5         # 13 cracks in glass
    an = np.sort(r.uniform(0, 6.283, 23)); rad = []
    for a in an:
        p = [(m, m)]; q = r.uniform(.25, 1.0) * m; b = a
        for k in range(8): b += r.normal(0, .10); p.append((p[-1][0] + math.cos(b) * q / 8, p[-1][1] + math.sin(b) * q / 8))
        dr.line(p, fill=230, width=4); rad.append(p)
    for k in (1, 2, 4, 6):
        for p, q in zip(rad, rad[1:] + rad[:1]):
            if r.random() < (.75 if k < 3 else .22): dr.line([p[k], q[min(8, k + r.integers(-1, 2))]], fill=170, width=3)
    a = np.asarray(im.resize((n, n), Image.LANCZOS)).astype(np.float32) / 255
    F.append(np.dstack([one, np.clip(a + np.clip(.13 - d, 0, 1) * 5 + nd.gaussian_filter(a, 4) * .5, 0, 1) * edge]))
    hx = np.abs(((xx * 5 + (np.floor(yy * 5.77) % 2) * .5) % 1) - .5); hy = np.abs(((yy * 5.77) % 1) - .5)                  # 14 a field of force
    hexa = np.clip(1 - np.abs(np.maximum(hx * 1.0, hx * .5 + hy * .87) - .44) * 14, 0, 1)
    F.append(np.dstack([one, np.clip(hexa * .7 + .12, 0, 1) * np.clip(d * 1.3, .15, 1) * edge]))
    F.append(np.dstack([one, np.clip(np.exp(-((np.abs(xx) - .5) * 9) ** 2) * 0 + np.exp(-(xx * 3.2) ** 2), 0, 1) * np.clip((1 - np.abs(yy)) * 4, 0, 1)]))      # 15 a trail
    at = np.zeros((n * 4, n * 4, 4), np.float32)
    for i, f in enumerate(F): at[i // 4 * n:(i // 4 + 1) * n, i % 4 * n:(i % 4 + 1) * n] = f
    tex("sprites", at, gamma=False, keep=4)


def ui():
    n = 1024; at = np.zeros((n, n, 4), np.float32); at[..., :3] = 1
    x = y = 2; row = 0; meta = b""
    def put(a):
        nonlocal x, y, row
        h, w = a.shape
        if x + w + 3 > n: x, y, row = 2, y + row + 3, 0
        at[y:y + h, x:x + w, 3] = a; r = (x, y, w, h); x += w + 3; row = max(row, h)
        return r
    for size, f in ((36, "SemiBold"), (92, "Bold")):
        f = ImageFont.truetype("%s/assets/Rajdhani-%s.ttf" % (B, f), size); asc = f.getmetrics()[0]
        for c in range(32, 127):
            ch = chr(c); b = f.getbbox(ch); w, h = max(1, b[2] - b[0]), max(1, b[3] - b[1])
            im = Image.new("L", (w + 2, h + 2), 0); ImageDraw.Draw(im).text((1 - b[0], 1 - b[1]), ch, font=f, fill=255)
            meta += struct.pack("<4H3h2x", *put(np.asarray(im).astype(np.float32) / 255), b[0] - 1, b[1] - 1 - asc, int(round(f.getlength(ch))))
    names = b""
    yy, xx = np.mgrid[0:128, 0:128].astype(np.float32) - 63.5; d = np.hypot(xx, yy)
    def draw(f, s=128):
        im = Image.new("L", (s * 4, s * 4), 0); f(ImageDraw.Draw(im)); return np.asarray(im.resize((s, s), Image.LANCZOS)).astype(np.float32) / 255
    def magnet(q):
        q.arc((96, 60, 416, 380), 180, 360, fill=255, width=88)
        q.rectangle((96, 216, 183, 300), fill=255); q.rectangle((329, 216, 415, 300), fill=255)
        q.rectangle((96, 320, 183, 392), fill=255); q.rectangle((329, 320, 415, 392), fill=255)
        for u in (-1, 1): q.line([(256 + u * 116, 424), (256 + u * 116, 470)], fill=255, width=22)
    def arrow(q): q.polygon([(256, 60), (440, 330), (256, 262), (72, 330)], fill=255)
    def cross(q): q.rectangle((206, 90, 306, 422), fill=255); q.rectangle((90, 206, 422, 306), fill=255)
    def skull(q): q.polygon([(256, 70), (450, 400), (62, 400)], outline=255, width=34); q.rectangle((238, 190, 274, 300), fill=255); q.ellipse((234, 322, 278, 366), fill=255)
    def hex_(q): q.regular_polygon((256, 256, 236), 6, outline=255, width=22) if hasattr(q, "regular_polygon") else None
    for k, a in (("disc", np.clip(62 - d, 0, 1)), ("ring", np.clip(3.2 - np.abs(d - 58), 0, 1)), ("glow", np.clip(1 - d / 63, 0, 1) ** 2), ("arrow", draw(arrow)), ("magnet", draw(magnet)),
                 ("cross", draw(cross)), ("warn", draw(skull)), ("white", np.ones((16, 16), np.float32)), ("rim", np.clip((d - 40) / 23, 0, 1) ** 2 * np.clip(63 - d, 0, 1))):
        names += k.encode().ljust(12, b"\0") + struct.pack("<4H", *put(a.astype(np.float32)))
    # a dark rim for the whole screen when hurt comes from the shader; here only letters and signs
    assert y + row < n, (y, row)
    tex("ui", at, gamma=False, mips=False); data("font", meta); data("icons", names)


MATS = "wall floor ceil trim dark hull hazard glow".split()


def verts(a, bone=None):
    n = len(a["p"]); v = np.zeros((n, 40), np.uint8)
    v[:, 0:12] = a["p"].astype("<f4").view(np.uint8).reshape(n, 12)
    s8 = lambda q: np.clip(np.round(q * 127), -127, 127).astype(np.int8).view(np.uint8)
    v[:, 12:15] = s8(a["n"]); v[:, 16:19] = s8(a["t"])
    v[:, 20:28] = a["uv"].astype("<f4").copy().view(np.uint8).reshape(n, 8)
    v[:, 28:36] = a["lm"].astype("<f4").copy().view(np.uint8).reshape(n, 8)
    c = np.clip(a["c"], 0, 1).copy(); c[:, :3] = np.sqrt(c[:, :3])
    v[:, 36:40] = (c * 255 + .5).astype(np.uint8)
    return v.tobytes()


CELL = .25


def zones():
    Z = station.zones()
    gx0, gz0 = min(z.x0 for z in Z) - 1, min(z.z0 for z in Z) - 1
    gx1, gz1 = max(z.x1 for z in Z) + 1, max(z.z1 for z in Z) + 1
    nx, nz = int(round((gx1 - gx0) / CELL)), int(round((gz1 - gz0) / CELL))
    hi = np.full((nz, nx), 255, np.uint8); own = np.full((nz, nx), 255, np.uint8)
    ix = lambda v, o: int(round((v - o) / CELL))
    for i, z in enumerate(Z):
        for r in z.rects: hi[ix(r[1], gz0):ix(r[3], gz0), ix(r[0], gx0):ix(r[2], gx0)] = 0; own[ix(r[1], gz0):ix(r[3], gz0), ix(r[0], gx0):ix(r[2], gx0)] = i
        for x0, z0, x1, z1, h in z.solid:
            a, b = int(math.floor((x0 - gx0) / CELL + .3)), int(math.ceil((x1 - gx0) / CELL - .3)); c, d = int(math.floor((z0 - gz0) / CELL + .3)), int(math.ceil((z1 - gz0) / CELL - .3))
            q = hi[c:d, a:b]; np.maximum(q, 255 if h > 50 else min(254, int(math.ceil(h / CELL))), out=q)
    data("grid", struct.pack("<ffii", gx0, gz0, nx, nz) + hi.tobytes() + own.tobytes())
    f = [len(Z)]
    for i, z in enumerate(Z):
        n = 1024 if z.room else 512
        L = np.load("%s/baked/light_%s.npz" % (B, z.name)); lm = L["lm"]
        assert lm.shape[1] == n
        z.m.pack(n, probes=L["probe"].shape[1] * 6)
        a = weld(z.m.arrays())
        ind, rng = [], []
        first = 0
        for m in MATS:
            t = a["tri"].get(m, np.zeros((0, 3), int)); rng.append((first, t.size)); ind.append(t.ravel()); first += t.size
        ind = np.concatenate(ind)
        entries.append(("zone%d" % i, 2, len(a["p"]), len(ind), 0, verts(a) + ind.astype("<u4").tobytes()))
        data("range%d" % i, np.array(rng, "<u4").tobytes())
        q = np.moveaxis(np.sqrt(np.clip(np.minimum(lm, 4) / LM[:, None, None], 0, 1)), 0, -1)
        tex("lm%d" % i, q, gamma=False, mips=False)
        # light in the air: per part its slope and mean; places inside a crate borrow from beside it
        p = L["probe"] / 1.0; k = p.shape[1]; dim = L["dim"]
        x = np.stack([(p[..., 0] - p[..., 1]) / 2, (p[..., 2] - p[..., 3]) / 2, (p[..., 4] - p[..., 5]) / 2, p.mean(-1)], -1)          # part, probe, 4
        x = np.moveaxis(x, 0, 1).reshape(dim[1], dim[2], dim[0], 16)
        ok = x[..., [3, 7, 11, 15]].sum(-1) > 2e-3
        if (~ok).any():
            idx = nd.distance_transform_edt(~ok, sampling=(3, 1, 1), return_indices=True)[1]; x = x[tuple(idx)]
        data("probe%d" % i, x.astype("<f4").tobytes())
        t, pw = TINT[z.name], POWER.get(z.name, (1, 1, 1, 1))
        f += [z.x0, z.z0, z.x1, z.z1, z.h, z.room, *L["at"], *dim, *(list(L["ys"]) + [0] * 4)[:4]]
        for g in range(4): f += [c * pw[g] for c in t[g]]
        f += [len(z.rects)] + [v for r in z.rects for v in r]
        f += [len(z.lamps)] + [v for l in z.lamps for v in l]
        f += [len(z.windows)] + [v for w, nr in z.windows for v in [*np.array(w).ravel(), *nr]]
        f += [len(z.red)] + [v for p_, nr in z.red for v in [*p_, *nr]]
        f += [len(z.spawn)] + [v for s in z.spawn for v in s]
        f += [len(z.cells)] + [v for s in z.cells for v in s]
        print(z.name, len(a["p"]), "points", len(ind) // 3, "triangles; light 99%%: %s" % np.round([np.percentile(l, 99) for l in lm], 3))
    f += [len(station.DOORS)] + [v for d in station.DOORS for v in d] + [*station.CORE, *station.STAR, *LM]
    data("plan", np.array(f, "<f4").tobytes())


def meshes():
    for p in sorted(glob.glob(B + "/baked/mesh_*.npz")):
        z = np.load(p); a = {k: z[k] for k in z}
        # glow comes as gloss above 1.5; the paint's share of metal in lm.y
        entries.append((os.path.basename(p)[5:-4], 2, len(a["p"]), a["i"].size, 0, verts(a) + a["i"].astype("<u4").tobytes()))


if __name__ == "__main__":
    surfaces(); booms(); mirrors(); sky(); sprites(); ui(); zones(); meshes()
    for p in sorted(glob.glob(B + "/baked/pic_*.png")): tex(os.path.basename(p)[:-4], png(p), gamma=False, mips=False)
    off = 16 + 64 * len(entries); head = struct.pack("<4sI8x", b"MAG1", len(entries)); body = []
    for name, t, a, b, c, d in entries:
        pad = -off % 64; body.append(b"\0" * pad); off += pad
        head += struct.pack("<32sIIIIQQ", name.encode(), t, a, b, c, off, len(d)); body.append(d); off += len(d)
    with open(B + "/magnetar.pak.part", "wb") as f:
        f.write(head)
        for x in body: f.write(x)
    os.rename(B + "/magnetar.pak.part", B + "/magnetar.pak")
    print(len(entries), "entries,", off // 1000000, "MB")
