#!/usr/bin/env python3
"""Everything in the pyramid that is not a scan: columns, statues, coffins,
spiders, blades. Round things are turned on a lathe; statues are modelled as
distance fields and meshed, which gives them smooth normals and shaded
hollows for nothing. y is up, z the way a thing looks."""
import math, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as nd
from skimage.measure import marching_cubes
import fast_simplification
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
B = HERE + "/../../../build/pyramid"
OUT = B + "/baked"
GOLD, BRONZE, BLACK, BLUE, RED, WHITE, STONE, TURQ = [np.float32(c) for c in (
    (.98, .72, .30), (.62, .40, .20), (.035, .033, .038), (.03, .10, .42), (.50, .06, .03), (.80, .74, .62), (.62, .47, .31), (.04, .42, .42))]


class Mesh:
    def __init__(self):
        self.P, self.N, self.T, self.U, self.L, self.C, self.I, self.B = [], [], [], [], [], [], [], []
        self.k = 0

    def add(self, p, n, i, col, ao=None, metal=0.0, rough=1.0, uv=None, bone=0, t=None):
        p, n = np.float32(p), np.float32(n)
        m = len(p)
        n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        if t is None:
            a = np.where(np.abs(n[:, 1:2]) < .9, np.float32([[0, 1, 0]]), np.float32([[1, 0, 0]]))
            t = np.cross(a, n)
        t = t / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)
        if uv is None:
            a = np.abs(n)                               # laid on from the side a surface faces
            ax = np.where((a[:, 1] > a[:, 0]) & (a[:, 1] > a[:, 2]), 1, np.where(a[:, 0] > a[:, 2], 0, 2))
            uv = np.where((ax == 1)[:, None], p[:, [0, 2]], np.where((ax == 0)[:, None], np.stack([p[:, 2], -p[:, 1]], 1), np.stack([p[:, 0], -p[:, 1]], 1))) * 1.6
        col = np.broadcast_to(np.float32(col), (m, 3))
        ao = np.ones(m) if ao is None else ao
        f = lambda v: np.broadcast_to(np.float32(v), (m,))
        self.P.append(p); self.N.append(n); self.T.append(t); self.U.append(np.float32(uv))
        self.L.append(np.stack([f(rough), f(metal)], 1))
        self.C.append(np.column_stack([np.sqrt(np.clip(col, 0, 1)), ao]).astype(np.float32))    # the shader squares it
        self.B.append(np.broadcast_to(np.float32(bone), (m,)))
        self.I.append(np.asarray(i).reshape(-1) + self.k)
        self.k += m
        return self

    def save(self, name):
        np.savez("%s/mesh_%s.npz" % (OUT, name), p=np.concatenate(self.P), n=np.concatenate(self.N), t=np.concatenate(self.T), uv=np.concatenate(self.U),
                 lm=np.concatenate(self.L), c=np.concatenate(self.C), i=np.concatenate(self.I), bone=np.concatenate(self.B))
        print("SCULPT", name, self.k, sum(map(len, self.I)) // 3, flush=True)


def lathe(prof, seg, sharp=35, cap=True):
    """prof: [(radius, y)] from bottom to top. Returns p, n, i, s (0..1 round), h."""
    prof = np.float32(prof)
    d = np.diff(prof, axis=0)
    nn = np.stack([d[:, 1], -d[:, 0]], 1)
    nn /= np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-9)
    rows = []                                            # rings, doubled where the profile bends hard
    for k in range(len(prof)):
        a = nn[max(k - 1, 0)]
        b = nn[min(k, len(nn) - 1)]
        if k in (0, len(prof) - 1) or np.dot(a, b) > math.cos(math.radians(sharp)):
            m = a + b
            rows.append((prof[k], m / np.linalg.norm(m), k))
        else:
            rows.append((prof[k], a, k)); rows.append((prof[k], b, k))
    p, n, s, I = [], [], [], []
    for (r, y), (nr, ny), k in rows:
        for j in range(seg + 1):
            a = j / seg * 2 * math.pi
            p.append((math.sin(a) * r, y, math.cos(a) * r)); n.append((math.sin(a) * nr, ny, math.cos(a) * nr)); s.append(j / seg)
    for q in range(len(rows) - 1):
        if rows[q][2] == rows[q + 1][2]:
            continue
        for j in range(seg):
            a, b = q * (seg + 1) + j, (q + 1) * (seg + 1) + j
            I += [a, a + 1, b + 1, a, b + 1, b]
    return np.float32(p), np.float32(n), np.int64(I), np.float32(s)


def boxm(lo, hi, bev=.015):
    """A box with bevelled edges."""
    lo, hi = np.float32(lo), np.float32(hi)
    P, N, I = [], [], []
    c, h = (lo + hi) / 2, (hi - lo) / 2
    def q(pts, n):
        k = len(P)
        a = np.cross(np.float32(pts[1]) - pts[0], np.float32(pts[2]) - pts[0])
        if np.dot(a, n) < 0:
            pts = pts[::-1]
        P.extend(pts); N.extend([n] * 4); I.extend([k, k + 1, k + 2, k, k + 2, k + 3])
    for ax in range(3):
        u, v = (ax + 1) % 3, (ax + 2) % 3
        for s in (-1, 1):
            pts = []
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                x = np.zeros(3, np.float32); x[ax] = s * h[ax]; x[u] = a * (h[u] - bev); x[v] = b * (h[v] - bev)
                pts.append(tuple(c + x))
            n = np.zeros(3); n[ax] = s
            q(pts, tuple(n))
            for t in (-1, 1):                            # the bevel between this side and the next
                x0, x1, y0, y1 = (np.zeros(3, np.float32) for _ in range(4))
                for x, w in ((x0, -1), (x1, 1)):
                    x[ax] = s * h[ax]; x[u] = t * (h[u] - bev); x[v] = w * (h[v] - bev)
                for y, w in ((y0, -1), (y1, 1)):
                    y[ax] = s * (h[ax] - bev); y[u] = t * h[u]; y[v] = w * (h[v] - bev)
                n = np.zeros(3); n[ax] = s; n[u] = t
                q([tuple(c + x0), tuple(c + x1), tuple(c + y1), tuple(c + y0)], tuple(n / math.sqrt(2)))
    return np.float32(P), np.float32(N), np.int64(I)


# ------------------------------------------------------------ distance fields
def ell(p, c, r):
    q = (p - np.float32(c)) / np.float32(r)
    k = np.linalg.norm(q, axis=-1)
    return (k - 1) * min(r)
def cap(p, a, b, ra, rb=None):
    rb = ra if rb is None else rb
    a, b = np.float32(a), np.float32(b)
    d = b - a
    t = np.clip(((p - a) @ d) / (d @ d), 0, 1)
    return np.linalg.norm(p - a - t[..., None] * d, axis=-1) - (ra + (rb - ra) * t)
def box(p, c, h, r=0.0):
    q = np.abs(p - np.float32(c)) - (np.float32(h) - r)
    return np.linalg.norm(np.maximum(q, 0), axis=-1) + np.minimum(q.max(-1), 0) - r
def su(a, b, k):
    h = np.clip(.5 + .5 * (b - a) / k, 0, 1)
    return b * (1 - h) + a * h - k * h * (1 - h)
def ss(a, b, k):                                         # a without b
    return -su(-a, b, k)


def field(f, lo, hi, step, tris=None, keep=None):
    """Mesh of f = 0, with exact normals and hollows darkened."""
    lo, hi = np.float32(lo), np.float32(hi)
    n = np.ceil((hi - lo) / step).astype(int) + 1
    g = np.stack(np.meshgrid(*[lo[i] + np.arange(n[i]) * step for i in range(3)], indexing="ij"), -1).astype(np.float32)
    v = np.concatenate([f(g[i:i + 8]) for i in range(0, n[0], 8)])
    p, i, _, _ = marching_cubes(v, 0, spacing=(step,) * 3)
    p = p.astype(np.float32) + lo
    i = i[:, ::-1]
    if tris and len(i) > tris:
        p, i = fast_simplification.simplify(p, i.astype(np.int32), target_count=tris)
    e = step * .7
    n = np.stack([f(p + np.float32(d) * e) - f(p - np.float32(d) * e) for d in ((1, 0, 0), (0, 1, 0), (0, 0, 1))], -1)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    a, b, c = p[i[:, 0]], p[i[:, 1]], p[i[:, 2]]
    if (np.cross(b - a, c - a) * (n[i[:, 0]])).sum(-1).mean() < 0:
        i = i[:, ::-1]
    ao = np.zeros(len(p), np.float32)
    for k, d in enumerate((.01, .025, .05, .10, .18)):
        ao += np.clip(d - f(p + n * d), 0, d) / d * (.42 * .72 ** k)
    return p.astype(np.float32), n, i.astype(np.int64), np.clip(1 - ao, .12, 1)


# ------------------------------------------------------------ things
def grain():
    """The surface of everything modelled here: nearly white, finely worn."""
    r = np.random.default_rng(1)
    n = 512
    def ns(s, k):
        q = nd.gaussian_filter(np.random.default_rng(k).standard_normal((n, n)).astype(np.float32), s, mode="wrap")
        return q / q.std()
    h = ns(1.2, 1) * .35 + ns(4, 2) * .8 + ns(14, 3) * 1.2
    scr = np.clip(ns((1, 26), 4) - 1.7, 0, 1) + np.clip(ns((22, 1), 5) - 1.9, 0, 1)
    h -= scr * 1.0
    gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * .16
    gy = -(np.roll(h, -1, 0) - np.roll(h, 1, 0)) * .16
    c = np.clip(.90 + .05 * ns(6, 6) + .035 * ns(1, 7) - .12 * scr, 0, 1)
    ro = np.clip(.46 + .09 * ns(9, 8) + .05 * ns(2, 9) + .2 * scr, .1, 1)
    im = lambda a: Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype(np.uint8), "RGBA")
    im(np.dstack([c, c, c, ro])).save(OUT + "/ptex_grain_c.png")
    im(np.dstack([.5 - gx * .5, .5 - gy * .5, np.clip(1 + np.minimum(h - nd.gaussian_filter(h, 6), 0) * .12, 0, 1), np.zeros((n, n))])).save(OUT + "/ptex_grain_n.png")


def scans():
    A = B + "/assets/models"
    for name, model, size in (("cat", "concrete_cat_statue", 512), ("lion", "lion_head", 256), ("vase1", "brass_vase_01", 256), ("vase3", "brass_vase_03", 512),
                              ("pot", "planter_pot_clay", 256), ("chest", "treasure_chest", 512), ("bowl", "brass_pot_02", 256),
                              ("rubble", "sand_rocks_small_01", 512)):
        g = lambda k: np.asarray(Image.open("%s/%s/textures/%s_%s_1k.jpg" % (A, model, model, k)).convert("RGB").resize((size, size), Image.LANCZOS)).astype(np.float32) / 255
        c, n = g("diff"), g("nor_gl")
        try:
            arm = g("arm")
        except FileNotFoundError:
            arm = np.dstack([np.ones((size, size)), g("rough")[..., 0], np.zeros((size, size))])
        ao, ro, me = arm[..., 0], arm[..., 1], arm[..., 2]
        if name == "cat":                                # black basalt, polished by hands
            l = c.mean(-1, keepdims=True)
            c = np.float32([.20, .19, .21]) * (.55 + .9 * l)
            ro = .30 + .35 * ro
        if name == "lion":
            c = c * 0 + (np.float32([.62, .50, .36]) * (.55 + 1.1 * c.mean(-1, keepdims=True)))
            ro = ro * 0 + .75; me = me * 0
        if name == "urn":                                # painted: bands and signs
            y = np.linspace(0, 1, size)[:, None]
            c = np.float32([.74, .52, .34]) * (.6 + .5 * c.mean(-1, keepdims=True))
            ro = ro * .5 + .35
        if name.startswith("vase") or name == "bowl":
            c = np.clip(c * np.float32([1.15, 1.05, .9]), 0, 1)
        if name == "rubble":
            c = c * np.float32([1.0, .92, .78])
        im = lambda a, k: Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype(np.uint8), "RGBA").save(OUT + "/ptex_%s_%s.png" % (name, k))
        im(np.dstack([c, ro]), "c")
        im(np.dstack([n[..., :2], ao, me]), "n")


def column():
    # a bundle column with an open flower on top, wrapped in a panel of writing
    prof = [(.54, 0), (.54, .10), (.50, .16), (.34, .17), (.385, .45), (.39, .9), (.365, 1.6), (.335, 2.18), (.36, 2.19), (.36, 2.24), (.335, 2.25), (.335, 2.30), (.36, 2.31), (.36, 2.36),
            (.34, 2.37), (.36, 2.50), (.42, 2.64), (.53, 2.76), (.56, 2.80), (.55, 2.83)]
    p, n, i, s = lathe(prof, 28)
    uv = np.stack([s, 1 - p[:, 1] / 3.0], 1)
    m = Mesh()
    ao = np.clip(.35 + p[:, 1] * 1.6, 0, 1) * np.where(p[:, 1] > 2.37, .82, 1)
    m.add(p, n, i, (1, 1, 1), ao=ao, uv=uv, t=np.stack([n[:, 2], n[:, 1] * 0, -n[:, 0]], 1))
    p, n, i = boxm((-.42, 2.82, -.42), (.42, 3.0, .42), .02)
    m.add(p, n, i, (.9, .85, .8), uv=np.stack([(p[:, 0] + p[:, 2]) * .35, .07 - (p[:, 1] - 2.8) * .2], 1))
    m.save("column")
    for k in "cn":
        a = np.asarray(Image.open(OUT + "/text0_%s.png" % k)).copy()
        if k == "n":
            a[..., 3] = 0
        else:                                            # the band takes no quarter's colour here: paint it blue
            t = np.asarray(Image.open(OUT + "/text0_n.png"))[..., 3:4] / 255.
            c = (a[..., :3] / 255.) ** 2.2
            c = c * (1 - t) + c * np.float32([.12, .36, 1.0]) * t
            a[..., :3] = (np.clip(c, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)
        resz(a, 512, 640).save(OUT + "/ptex_column_%s.png" % k)
        resz(a, 1024, 1280).save(OUT + "/ptex_bigcol_%s.png" % k)


def bigcol():
    """Seven metres, as in a hall of columns: writing below, an open papyrus flower on top."""
    prof = [(.80, 0), (.80, .22), (.76, .30), (.56, .32), (.62, .75), (.645, 1.5), (.63, 3.0), (.58, 5.2), (.565, 5.3), (.60, 5.31), (.60, 5.37), (.565, 5.38), (.565, 5.44), (.60, 5.45), (.60, 5.51),
            (.565, 5.52), (.60, 5.75), (.68, 6.0), (.80, 6.25), (.93, 6.42), (.97, 6.50), (.94, 6.55)]
    p, n, i, s = lathe(prof, 36)
    uv = np.stack([s * 2, 1 - p[:, 1] / 3.0], 1)
    top = p[:, 1] > 5.52
    c = np.ones((len(p), 3), np.float32)
    leaf = np.floor(s * 36 + .5).astype(int)
    pet = np.float32([[.30, .55, .30], [.95, .85, .60], [.25, .40, .75], [.95, .85, .60]])
    c[top] = pet[leaf[top] % 4]
    uv[top, 1] = 1 - .2 - (p[top, 1] - 5.5) * .05         # plain stone under the petals' paint
    ao = np.clip(.4 + p[:, 1] * .9, 0, 1) * np.where(top, .86, 1)
    m = Mesh()
    m.add(p, n, i, c, ao=ao, uv=uv, t=np.stack([n[:, 2], n[:, 1] * 0, -n[:, 0]], 1))
    p, n, i = boxm((-.62, 6.52, -.62), (.62, 7.0, .62), .03)
    m.add(p, n, i, (.92, .88, .8), uv=np.stack([(p[:, 0] + p[:, 2]) * .4, .22 - (p[:, 1] - 6.5) * .2], 1))
    m.save("bigcol")


def giant(name, head, tris):
    """A guardian of black stone, three and a half metres with its base, one foot ahead, a staff in the left hand."""
    SC = 1.78
    def body(p):
        a = p.copy()
        d = 1e9
        for s, z in ((1, .17), (-1, -.09)):
            d = su(d, cap(p, (s * .085, .92, 0), (s * .088, .50, z * .62 + .02), .088, .062), .03) if isinstance(d, np.ndarray) else cap(p, (s * .085, .92, 0), (s * .088, .50, z * .62 + .02), .088, .062)
            d = su(d, cap(p, (s * .088, .50, z * .62 + .02), (s * .085, .09, z), .058, .040), .025)
            d = su(d, ell(p, (s * .088, .36, z * .8 - .012), (.052, .11, .056)), .02)
            d = su(d, cap(p, (s * .088, .045, z - .02), (s * .092, .030, z + .175), .042, .026), .025)
        # kilt
        y = p[..., 1]
        t = np.clip((1.06 - y) / .46, 0, 1)
        k = np.hypot(p[..., 0] / (.150 + .062 * t), (p[..., 2] - .025 * t) / (.108 + .085 * t))
        kilt = np.maximum((k - 1) * .13, np.maximum(y - 1.07, .585 - y))
        d = su(d, kilt, .012)
        d = su(d, np.maximum(box(p, (0, .80, .155), (.052, .20, .035), .02), -1e9), .02)
        # trunk
        d = su(d, ell(p, (0, 1.10, 0), (.132, .14, .090)), .05)
        d = su(d, ell(p, (0, 1.315, .004), (.178, .165, .108)), .06)
        for s in (-1, 1):
            d = su(d, ell(p, (s * .075, 1.36, .062), (.075, .058, .040)), .03)
            d = su(d, ell(p, (s * .205, 1.435, 0), (.066, .060, .062)), .04)
        # arms
        d = su(d, cap(p, (-.225, 1.42, 0), (-.252, 1.14, -.015), .050, .041), .025)
        d = su(d, cap(p, (-.252, 1.14, -.015), (-.238, .885, .045), .040, .030), .02)
        d = su(d, ell(p, (-.236, .845, .055), (.034, .046, .042)), .012)
        d = su(d, cap(p, (.225, 1.42, 0), (.262, 1.16, .03), .050, .041), .025)
        d = su(d, cap(p, (.262, 1.16, .03), (.238, 1.17, .27), .040, .030), .02)
        d = su(d, ell(p, (.236, 1.175, .315), (.036, .046, .040)), .012)
        d = su(d, cap(p, (0, 1.44, -.005), (0, 1.56, .005), .062, .054), .03)
        return d
    def skull_(p):
        a = p.copy(); a[..., 0] = np.abs(a[..., 0])
        if head == "jackal":
            d = ell(p, (0, 1.655, .015), (.064, .064, .088))
            d = su(d, cap(p, (0, 1.648, .07), (0, 1.618, .225), .040, .020), .03)
            e = a - np.float32([.044, 1.70, -.012])
            y = np.clip(e[..., 1] / .215, 0, 1)
            wv = .034 * np.sqrt(np.maximum(1 - y, 0)) + .001
            ear = np.maximum(np.maximum(np.hypot(e[..., 0] - .016 * y, e[..., 2] + .012 * y) - wv, -e[..., 1] - .03), e[..., 1] - .215)
            ear = ss(ear, np.maximum(np.hypot(e[..., 0] - .016 * y, e[..., 2] - .028) - wv * .86, -e[..., 1] + .01), .006)
            d = su(d, ear, .014)
        else:
            d = ell(p, (0, 1.665, .012), (.070, .076, .088))
            d = su(d, cap(p, (0, 1.668, .075), (0, 1.622, .142), .030, .007), .025)
            d = np.minimum(d, np.maximum(np.hypot(p[..., 0], p[..., 1] - 1.862) - .112, np.abs(p[..., 2] - .01) - .022))
        # the headcloth
        d = su(d, ell(p, (0, 1.63, -.045), (.095, .098, .070)), .02)
        d = su(d, cap(a, (.082, 1.60, -.01), (.082, 1.37, .085), .040, .030), .02)
        d = su(d, cap(p, (0, 1.60, -.075), (0, 1.36, -.095), .062, .045), .02)
        return d
    B_ = .25 / SC
    def f(q):
        p = q / SC - np.float32([0, B_, 0])
        return su(body(p), skull_(p), .012) * SC
    p, n, i, ao = field(f, (-.55, .22, -.36), (.55, 3.95 if head != "jackal" else 3.75, .72), .024, tris)
    h = p / SC - np.float32([0, B_, 0])
    x, y, z = h[:, 0], h[:, 1], h[:, 2]
    c = np.tile(BLACK * 1.15, (len(p), 1)); me = np.zeros(len(p), np.float32); ro = np.full(len(p), .62, np.float32)
    def paint(k, col, m=0, r=.8):
        c[k] = col; me[k] = m; ro[k] = r
    arm = np.abs(x) > .195
    kilt = (y > .58) & (y < 1.075) & ~arm
    st = np.floor((np.arctan2(x, z - .02) * 9)).astype(int) % 2 == 0
    paint(kilt, GOLD, 1, .6); paint(kilt & st & (y < 1.03), GOLD * .62, 1, .75)
    paint(kilt & (np.abs(x) < .055) & (z > .13) & (np.floor(y / .035).astype(int) % 3 == 0), BLUE)
    r = np.hypot(x, (y - 1.56) * .95)
    col = (y > 1.30) & (y < 1.50) & ~arm & (r > .085) & (r < .205)
    b = np.floor((r - .085) / .024).astype(int)
    for q, cc in ((0, GOLD), (1, BLUE), (2, GOLD), (3, RED), (4, GOLD)):
        paint(col & (b == q), cc, float(cc is GOLD), .6)
    wig = (y > 1.355) & (((np.abs(x) > .048) & (np.abs(x) < .125) & (z > -.03) & (y < 1.62)) | (z < -.035)) & ~arm & ~(col & (np.abs(x) < .045))
    paint(wig & (np.floor(y / .024).astype(int) % 2 == 0), BLUE)
    paint(wig & (np.floor(y / .024).astype(int) % 2 == 1), GOLD, 1, .6)
    for s in (-1, 1):
        w1 = (np.abs(x - s * .245) < .07) & ((np.abs(y - (1.27)) < .022) | ((s < 0) & (np.abs(y - .93) < .025)) | ((s > 0) & (np.abs(z - .225) < .025) & (y > 1.08)))
        paint(w1, GOLD, 1, .5)
    if head == "jackal":
        paint((y > 1.715) & (n[:, 2] > .25) & (np.abs(x) > .02), GOLD, 1, .55)
        paint(np.linalg.norm(np.stack([np.abs(x) - .048, y - 1.668, z - .072], 1), axis=1) < .017, GOLD, 1, .4)
    else:
        paint((y > 1.755), RED * .9, 0, .35)
        paint((y > 1.755) & (np.hypot(x, y - 1.862) > .094), GOLD, 1, .5)
        paint((z > .098) & (y > 1.58), GOLD, 1, .45)
        paint(np.linalg.norm(np.stack([np.abs(x) - .055, y - 1.690, z - .062], 1), axis=1) < .019, GOLD, 1, .4)
    m = Mesh()
    m.add(p, n, i, c, ao=ao, metal=me, rough=ro)
    q, nn, ii = boxm((-.55, 0, -.48), (.55, .25, .68), .02)
    m.add(q, nn, ii, STONE * .8, rough=1.5)
    q, nn, ii, s = lathe([(.026, .25), (.026, 3.42)], 8)
    m.add(q + np.float32([.420, 0, .575]), nn, ii, GOLD, metal=1, rough=.7)
    for a, b_, r0, r1 in (((.42, 3.40, .575), (.42, 3.52, .70), .024, .012), ((.42, 3.40, .575), (.42, 3.46, .47), .024, .010)):
        a, b_ = np.float32(a), np.float32(b_); d = b_ - a; L = np.linalg.norm(d); d /= L
        q, nn, ii, s = lathe([(0, 0), (r0, 0), (r1, L), (0, L)], 7)
        u = np.cross((1, 0, 0), d); u /= np.linalg.norm(u); w = np.cross(u, d); R = np.stack([u, d, w], 1)
        if np.linalg.det(R) < 0: R[:, 0] *= -1
        m.add(q @ R.T + a, nn @ R.T, ii, GOLD, metal=1, rough=.7)
    m.save(name)


def giants():
    giant("guard", "jackal", 7000); giant("guard_far", "jackal", 2600)
    giant("horus", "falcon", 7000); giant("horus_far", "falcon", 2600)


def two(P, N, I, tri, n):
    """A leaf: seen from both sides."""
    tri = np.float32(tri)
    f = np.cross(tri[1] - tri[0], tri[2] - tri[0])
    if np.dot(f, n) < 0: tri = tri[::-1]
    for t, nn in ((tri, n), (tri[::-1], -np.float32(n))):
        k = len(P); P += list(t); N += [nn] * 3; I += [k, k + 1, k + 2]


def palm():
    r = np.random.default_rng(12)
    m = Mesh()
    prof = []
    for k in range(27):
        y = k * .137
        prof += [(.150 - .012 * y + .035 * math.exp(-y * 3), y), (.134 - .011 * y + .03 * math.exp(-y * 3), y + .105)]
    p, n, i, s = lathe(prof[:-1:1], 9, sharp=70)
    bend = lambda y: .30 * (y / 3.7) ** 2
    q = p.copy(); q[:, 0] += bend(p[:, 1])
    ring = (p[:, 1:2] / .137) % 1
    m.add(q, n, i, np.float32([.150, .092, .050]) * (.45 + .85 * (1 - ring)) , rough=1.7, ao=np.clip(.5 + p[:, 1], 0, 1))
    top = np.float32([bend(3.62), 3.62, 0])
    P, N, I, C = [], [], [], []
    for f in range(16):
        dead = f >= 13
        az = f * 2.399 + r.uniform(-.2, .2)
        el = -1.15 if dead else 1.22 - 1.15 * (f / 13) + r.uniform(-.08, .08)
        L = r.uniform(1.75, 2.15) * (.6 if dead else 1)
        h = np.float32([math.cos(az), 0, math.sin(az)]); side = np.float32([-math.sin(az), 0, math.cos(az)])
        pts, a, x = [], el, top.copy()
        for k in range(13):
            pts.append(x.copy())
            d = h * math.cos(a) + np.float32([0, math.sin(a), 0])
            x = x + d * L / 12
            a -= .135 + .012 * k
        pts = np.float32(pts)
        c0, c1 = (np.float32([.30, .20, .09]), np.float32([.36, .25, .12])) if dead else (np.float32([.070, .170, .035]), np.float32([.22, .30, .07]))
        for k in range(12):
            t = (k + .5) / 12
            d = pts[k + 1] - pts[k]; d /= np.linalg.norm(d)
            up = np.cross(side, d); up = up if up[1] > 0 or dead else -up
            w = .016 * (1 - t) + .003
            for tri in ((pts[k] - side * w, pts[k] + side * w, pts[k + 1]),):
                b = len(P); two(P, N, I, tri, up); C += [c1 * 1.1] * (len(P) - b)
            if k == 0: continue
            for j in range(2 if k % 2 else 1):
                tt = (k + j * .5) / 12
                o = pts[k] + (pts[k + 1] - pts[k]) * j * .5
                ll = .50 * math.sin(math.pi * min(1, .18 + tt * .80)) ** .8 * r.uniform(.85, 1.1)
                for sg in (-1, 1):
                    tip = o + (side * sg * .78 + d * .55 + up * .10 - np.float32([0, .16 + .1 * r.random(), 0])) * ll
                    nn = up * .85 + side * sg * -.25
                    b = len(P); two(P, N, I, (o - d * .026, o + d * .034, tip), nn / np.linalg.norm(nn))
                    cc = c0 * r.uniform(.8, 1.25)
                    C += [cc, cc, c1] * ((len(P) - b) // 3)
    m.add(np.float32(P), np.float32(N), I, np.float32(C), rough=1.25, ao=np.full(len(P), .95))
    for cl in range(3):                                   # dates
        az = cl * 2.1 + .6
        o = top + np.float32([math.cos(az) * .22, -.10, math.sin(az) * .22])
        for k in range(9):
            q, nn, ii, s = lathe([(0, -.034), (.021, -.010), (.021, .010), (0, .034)], 5, sharp=80)
            m.add(q + o + r.normal(0, 1, 3) * np.float32([.055, .10, .055]) - np.float32([0, .12, 0]), nn, ii, np.float32([.42, .15, .03]) * r.uniform(.7, 1.3), rough=.7)
    m.save("palm")


def reed():
    """Papyrus: bare stems with a head of rays."""
    r = np.random.default_rng(3)
    P, N, I, C = [], [], [], []
    for k in range(13):
        a, q = r.uniform(0, 6.28), r.uniform(.02, .20)
        b = np.float32([math.cos(a) * q, 0, math.sin(a) * q]); h = r.uniform(.75, 1.45)
        t = b + np.float32([math.cos(a) * h * .22, h, math.sin(a) * h * .22])
        for s in range(3):
            e0, e1 = s * 2.094, (s + 1) * 2.094
            o0, o1 = np.float32([math.cos(e0), 0, math.sin(e0)]) * .011, np.float32([math.cos(e1), 0, math.sin(e1)]) * .011
            n = (o0 + o1); n /= np.linalg.norm(n)
            for tri in ((b + o0, t + o0 * .6, b + o1), (b + o1, t + o0 * .6, t + o1 * .6)):
                f = np.cross(tri[1] - tri[0], tri[2] - tri[0])
                tri = tri if np.dot(f, n) > 0 else tri[::-1]
                c = len(P); P += list(tri); N += [n] * 3; I += [c, c + 1, c + 2]; C += [(.08, .17, .04)] * 3
        for s in range(20):
            e, el = r.uniform(0, 6.28), r.uniform(-.25, 1.25)
            d = np.float32([math.cos(e) * math.cos(el), math.sin(el), math.sin(e) * math.cos(el)]); w = np.cross(d, r.standard_normal(3)); w /= np.linalg.norm(w)
            c = len(P); two(P, N, I, (t - w * .004, t + w * .004, t + d * r.uniform(.17, .27)), np.float32([0, .8, 0]) + d * .5)
            C += [(.10, .22, .05), (.10, .22, .05), (.28, .34, .10)] * ((len(P) - c) // 3)
    m = Mesh(); m.add(np.float32(P), np.float32(N), I, np.float32(C), rough=1.3); m.save("reed")


def fallen():
    """A block that has come down, and a drum of a column."""
    def nz(p, k, s): return sum(a * np.sin(p @ np.float32(v) * k + o + s) for a, v, o in ((.5, (1, .4, .2), 0), (.35, (-.5, 1.1, .6), 1), (.3, (.8, -.9, 1.4), 2), (.2, (2.1, 1.6, -1.8), 3)))
    def f(p):
        d = box(p, (0, .235, 0), (.36, .235, .27), .015) + .010 * nz(p, 14, 0) + .005 * nz(p, 37, 1)
        d = ss(d, ell(p, (.36, .47, .24), (.17, .13, .15)) + .02 * nz(p, 19, 2), .01)
        return ss(d, ell(p, (-.37, .16, .27), (.09, .16, .08)) + .02 * nz(p, 23, 4), .01)
    p, n, i, ao = field(f, (-.42, -.03, -.33), (.42, .52, .33), .018, 900)
    m = Mesh(); m.add(p, n, i, (1, 1, 1), ao=ao * np.clip(.45 + p[:, 1] * 3, 0, 1), rough=1); m.save("block")
    for k in "cn":
        a = np.asarray(Image.open(OUT + "/weather_%s.png" % k)).copy()
        if k == "n": a[..., 3] = 0
        for nm in ("block", "drum"): resz(a, 512, 512).save(OUT + "/ptex_%s_%s.png" % (nm, k))
    p, n, i, s = lathe([(0, 0), (.44, 0), (.46, .02), (.46, .50), (.43, .53), (0, .53)], 26)
    m = Mesh(); m.add(p, n, i, (1, 1, 1), uv=np.stack([s * 1.2, -p[:, 1] / 2.4], 1), ao=np.clip(.5 + p[:, 1] * 2, 0, 1)); m.save("drum")


def coin():
    m = Mesh()
    p, n, i, s = lathe([(0, -.012), (.100, -.012), (.106, -.017), (.122, -.017), (.128, -.010), (.128, .010), (.122, .017), (.106, .017), (.100, .012), (0, .012)], 26)
    q = np.stack([p[:, 0], p[:, 2], p[:, 1]], 1); nq = np.stack([n[:, 0], n[:, 2], n[:, 1]], 1)
    m.add(q, nq, np.asarray(i).reshape(-1, 3)[:, ::-1], GOLD, metal=1, rough=.45)
    for sg in (1, -1):                                    # a sun with rays on either side
        P, N, I = [], [], []
        for k in range(10):
            a, w = k * .6283, .13
            t = [np.float32([math.cos(a + e) * q_, math.sin(a + e) * q_, sg * z]) for e, q_, z in ((-w, .044, .0125), (w, .044, .0125), (0, .088, .0125), (0, .058, .022))]
            for tri in ((t[0], t[3], t[2]), (t[3], t[1], t[2]), (t[0], t[1], t[3])):
                f = np.cross(tri[1] - tri[0], tri[2] - tri[0])
                if f[2] * sg < 0: tri, f = tri[::-1], -f
                b = len(P); P += list(tri); N += [f] * 3; I += [b, b + 1, b + 2]
        m.add(np.float32(P), np.float32(N), I, GOLD * .9, metal=1, rough=.4)
        q, nn, ii, s = lathe([(.036, .012), (.030, .022), (0, .026)], 12, sharp=70)
        o = np.stack([q[:, 0], q[:, 2] , q[:, 1] * sg], 1); on = np.stack([nn[:, 0], nn[:, 2], nn[:, 1] * sg], 1)
        ii = np.asarray(ii).reshape(-1, 3); ii = ii[:, ::-1] if sg > 0 else ii
        m.add(o, on, ii, GOLD, metal=1, rough=.4)
    m.save("coin")


def handtorch():
    """The torch you carry, and the hand that holds it. z is towards the eye."""
    m = Mesh()
    p, n, i, s = lathe([(0, -.62), (.0165, -.62)] + [(.0165 + .0045 * (t + .62) + .0007 * math.sin(t * 90), t) for t in np.linspace(-.60, .06, 26)], 12, sharp=80)
    grain = .8 + .4 * np.random.default_rng(1).random(len(p))
    m.add(p, n, i, np.float32([.17, .085, .040]) * grain[:, None], rough=1.35, uv=np.stack([s * .35, p[:, 1] * .25], 1))
    # a rag wound round and round, tied below, burnt above
    P, N, I = [], [], []
    seg, rows = 20, 26
    for a in range(rows + 1):
        t = a / rows
        for b in range(seg + 1):
            f = b / seg * 2 * math.pi
            y = -.005 + t * .205
            wind = ((y / .030 + f / 6.283) % 1)
            rr = .0245 + .0265 * math.sin(math.pi * min(1, .10 + t * .82)) ** .7 + .0050 * (wind ** .6) - .0035 * math.exp(-((wind - 1) * 9) ** 2)
            rr += .0016 * math.sin(f * 5 + t * 21) + .0013 * math.sin(f * 11 - t * 47)
            if t > .93: rr *= 1 - (t - .93) / .07 * .75
            P.append((math.sin(f) * rr, y, math.cos(f) * rr))
    for a in range(rows):
        for b in range(seg):
            k = a * (seg + 1) + b
            I += [k, k + 1, k + seg + 2, k, k + seg + 2, k + seg + 1]
    P = np.float32(P); T_ = np.array(I).reshape(-1, 3)
    N = np.zeros_like(P); fn = np.cross(P[T_[:, 1]] - P[T_[:, 0]], P[T_[:, 2]] - P[T_[:, 0]])
    for k in range(3): np.add.at(N, T_[:, k], fn)
    for a in range(rows + 1):
        k = a * (seg + 1); v = N[k] + N[k + seg]; N[k] = N[k + seg] = v
    y = P[:, 1:2]
    char = smoothstep(.075, .165, y)
    f = np.arctan2(P[:, 0], P[:, 2])
    wind = ((P[:, 1] / .030 + (f % 6.2832) / 6.283) % 1)[:, None]
    ember = smoothstep(.150, .20, y) * (np.sin(P[:, 0:1] * 400) * np.sin(P[:, 2:3] * 370) > -.1)
    c = np.float32([.40, .30, .185]) * (1 - char) + np.float32([.022, .017, .014]) * char
    c = c * (.55 + .55 * wind) + np.float32([.85, .16, .02]) * ember * .9
    m.add(P, N, T_, c, rough=1.7, ao=np.clip(.55 + .55 * wind[:, 0], .3, 1), uv=np.stack([f * .16, -P[:, 1] * 3], 1))
    p, n, i, s = lathe([(.0225, -.030)] + [(.0255 + .0022 * math.sin(k * math.pi / 1.0 + .5), -.030 + k * .0045) for k in range(9)] + [(.0225, .012)], 14, sharp=90)
    m.add(p, n, i, (.30, .21, .12), rough=1.5)
    # the hand
    y0 = -.150
    def f_(p):
        q = p - np.float32([0, y0, 0])
        d = box(q, (.041, -.002, .002), (.021, .042, .034), .019)
        d = su(d, ell(q, (.046, .006, -.026), (.022, .040, .022)), .016)
        fing = None
        for k in range(4):
            y = .034 - k * .0215
            l = (0, .003, .002, -.004)[k]
            g = cap(q, (.046, y, -.030), (.006, y + .001, -.0405), .0118, .0112)
            g = su(g, cap(q, (.006, y + .001, -.0405), (-.0300 - l, y + .002, -.0230), .0112, .0104), .004)
            g = su(g, cap(q, (-.0300 - l, y + .002, -.0230), (-.0335 - l * .5, y + .003, .0065 + l), .0104, .0090), .004)
            fing = g if fing is None else su(fing, g, .0016)
        d = su(d, fing, .007)
        th = cap(q, (.048, .012, .030), (.022, .036, .0385), .0165, .0132)
        th = su(th, cap(q, (.022, .036, .0385), (-.016, .050, .0335), .0132, .0108), .006)
        d = su(d, th, .010)
        d = su(d, cap(q, (.052, -.018, .010), (.098, -.120, .062), .0285, .0275), .022)
        d = su(d, cap(q, (.098, -.120, .062), (.215, -.370, .190), .0285, .0470), .02)
        # sleeve and bracelet
        sl = cap(q, (.150, -.232, .118), (.235, -.410, .212), .0500, .0660) - .003 * np.sin((q @ np.float32([.4, -.8, .45])) * 210 + q[..., 0] * 90)
        d = np.minimum(d, sl)
        return np.minimum(d, cap(q, (.108, -.142, .073), (.117, -.161, .083), .0325, .0330))
    p, n, i, ao = field(f_, (-.06, y0 - .40, -.075), (.30, y0 + .075, .27), .0046, 2700)
    q = p - np.float32([0, y0, 0])
    c = np.tile(np.float32([.395, .195, .110]), (len(p), 1)); me = np.zeros(len(p)); ro = np.full(len(p), 1.05)
    tipk = (q[:, 0] < -.022) & (q[:, 2] > -.012)
    c[tipk] = (.47, .245, .150)
    kn = np.exp(-((q[:, 0] - .046) / .016) ** 2 - ((q[:, 2] + .036) / .012) ** 2)
    c *= (1 - .22 * kn)[:, None]
    along = (q - np.float32([.098, -.120, .062])) @ (np.float32([.117, -.25, .128]) / .304)
    br = (along > .018) & (along < .052) & (q[:, 1] < -.10) & (np.linalg.norm(np.cross(q - np.float32([.098, -.120, .062]), np.float32([.117, -.25, .128]) / .304), axis=1) > .0305)
    c[br] = GOLD; me[br] = 1; ro[br] = .55
    sl = np.linalg.norm(np.cross(q - np.float32([.150, -.232, .118]), np.float32([.085, -.178, .094]) / .218), axis=1) > .0475
    sl &= q[:, 1] < -.19
    c[sl] = (.62, .54, .40); ro[sl] = 1.8
    m.add(p, n, i, c * (.45 + .55 * ao[:, None]), ao=ao, metal=me, rough=ro, uv=np.stack([(p[:, 0] + p[:, 2]) * 5, -p[:, 1] * 5], 1))
    m.save("handtorch")


def obelisk():
    m = Mesh()
    P, N, I, U = [], [], [], []
    h, b, t = 3.0, .36, .25
    for k in range(4):
        a = k * math.pi / 2
        R = np.float32([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
        q = np.float32([[-b, .34, b], [b, .34, b], [t, h, t], [-t, h, t]]) @ R.T
        n = np.float32([0, (b - t) / h, 1]) @ R.T
        j = len(P)
        P += list(q); N += [n] * 4; I += [j, j + 1, j + 2, j, j + 2, j + 3]
        U += [(.06, .84), (.34, .84), (.34, .16), (.06, .16)] if k % 2 else [(.38, .80), (.62, .80), (.62, .20), (.38, .20)]
    m.add(P, N, I, (1, 1, 1), uv=U, rough=.7)
    p, n, i, s = lathe([(.0, 0), (.0, 0)], 4) if False else (None,) * 4
    P, N, I = [], [], []
    for k in range(4):                                   # its golden tip
        a = k * math.pi / 2
        R = np.float32([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
        q = np.float32([[-t - .012, h - .02, t + .012], [t + .012, h - .02, t + .012], [0, h + .42, 0]]) @ R.T
        n = np.float32([0, t / .42, 1]) @ R.T
        j = len(P)
        P += list(q); N += [n] * 3; I += [j, j + 1, j + 2]
    m.add(P, N, I, GOLD, metal=.45, rough=.7, uv=np.float32(P)[:, :2] * 0 + .03)
    for lo, hi in (((-.62, 0, -.62), (.62, .16, .62)), ((-.48, .16, -.48), (.48, .34, .48))):
        p, n, i = boxm(lo, hi, .02)
        m.add(p, n, i, (.8, .72, .62), uv=np.stack([.70 + (p[:, 0] + p[:, 2]) * .05, .92 + p[:, 1] * .05], 1))
    m.save("obelisk")
    for k in "cn":
        a = np.asarray(Image.open(OUT + "/text1_%s.png" % k)).copy()
        if k == "n":
            a[..., 3] = 0
        else:                                            # rose granite
            c = (a[..., :3] / 255.) ** 2.2 * np.float32([1.0, .80, .80])
            a[..., :3] = (np.clip(c, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)
        resz(a, 512, 640).save(OUT + "/ptex_obelisk_%s.png" % k)


def sarco():
    sarco_("sarco", 18000)
    sarco_("sarco_far", 6000)


def sarco_(name, tris):
    """The king in his golden coffin, on a stone base."""
    m = Mesh()
    p, n, i = boxm((-.62, 0, -1.28), (.62, .42, 1.28), .03)
    m.add(p, n, i, (.30, .20, .16), rough=1.2, ao=np.clip(.5 + p[:, 1], 0, 1))
    p, n, i = boxm((-.66, .42, -1.32), (.66, .50, 1.32), .02)
    m.add(p, n, i, GOLD, metal=1, rough=.8)
    z = [-1.12, -1.0, -.85, -.3, .15, .52, .66, .74, .86, 1.02, 1.12]
    w = [.20, .235, .225, .27, .33, .385, .34, .27, .27, .24, .05]
    h = [.36, .40, .29, .27, .31, .33, .30, .30, .31, .28, .05]
    y0 = .50

    def f(p):
        x, y, zz = p[..., 0], p[..., 1] - y0, p[..., 2]
        W, H_ = np.interp(zz, z, w), np.interp(zz, z, h)
        q = ((np.abs(x) / W) ** 2.6 + (np.maximum(y, 0) / H_) ** 2.6 + 1e-9) ** (1 / 2.6)
        d = (q - 1) * np.minimum(W, H_)
        d = np.maximum(d, np.maximum(-y, np.maximum(-1.13 - zz, zz - 1.12)))
        # face, nose, brow, lips, beard
        fy = .30
        d = su(d, ell(p, (0, y0 + fy - .015, .845), (.135, .11, .165)), .03)
        d = su(d, cap(p, (0, y0 + fy + .100, .86), (0, y0 + fy + .118, .815), .012, .021), .018)
        d = su(d, cap(p, (-.075, y0 + fy + .072, .905), (.075, y0 + fy + .072, .905), .012), .025)
        d = su(d, cap(p, (-.032, y0 + fy + .094, .765), (.032, y0 + fy + .094, .765), .013), .010)
        d = ss(d, cap(p, (-.032, y0 + fy + .108, .766), (.032, y0 + fy + .108, .766), .003), .006)
        for s in (-1, 1):
            d = ss(d, ell(p, (s * .052, y0 + fy + .098, .872), (.036, .018, .017)), .012)
            d = su(d, ell(p, (s * .052, y0 + fy + .078, .872), (.028, .016, .013)), .004)
            # headcloth falling to the chest, crossed arms with crook and flail
            d = su(d, cap(p, (s * .185, y0 + .27, .78), (s * .15, y0 + .315, .44), .055, .040), .03)
            d = su(d, cap(p, (s * .30, y0 + .20, .10), (-s * .07, y0 + .315, .26), .056, .042), .025)
            d = su(d, ell(p, (-s * .085, y0 + .335, .275), (.05, .04, .045)), .012)
            d = np.minimum(d, cap(p, (-s * .085, y0 + .365, .20), (-s * .20, y0 + .355, .60), .014))
        d = su(d, cap(p, (0, y0 + fy + .075, .715), (0, y0 + fy + .06, .54), .022, .030), .012)
        d = su(d, cap(p, (0, y0 + fy + .07, .975), (0, y0 + fy + .13, .945), .014, .018), .012)      # the cobra on the brow
        return d
    p, n, i, ao = field(f, (-.45, y0 - .02, -1.2), (.45, y0 + .52, 1.2), .0135, tris)
    x, y, zz = p[:, 0], p[:, 1] - y0, p[:, 2]
    c = np.tile(GOLD, (len(p), 1))
    me, ro = np.ones(len(p), np.float32), np.full(len(p), .62, np.float32)
    def paint(k, col, metal=0, rough=.8):
        c[k] = col; me[k] = metal; ro[k] = rough
    face = ell(p, (0, y0 + .30, .845), (.128, .30, .150)) < 0
    nem = (zz > .44) & ~face & ((zz > .70) | (np.abs(np.abs(x) - .165) < .062) & (y > .27))
    k = np.floor((zz * 1.0 + np.abs(x) * .35) / .030).astype(int) % 2 == 0
    paint(nem & k, BLUE)
    r = np.hypot(x * 1.0, (zz - .72) * 1.05)
    col = (zz < .69) & (zz > .28) & (r > .13) & (r < .42) & ~nem & (y > .16)
    bands = np.floor((r - .13) / .032).astype(int)
    for q, cc in ((0, BLUE), (2, RED), (4, TURQ), (6, BLUE), (8, RED)):
        paint(col & (bands == q), cc)
    low = (zz < .07) & (zz > -.98)
    fe = (np.floor((zz + np.abs(x) * .9) / .042).astype(int)) % 4
    paint(low & (fe == 0) & (np.abs(x) > .055), BLUE)
    paint(low & (fe == 2) & (np.abs(x) > .055) & (np.floor((zz + np.abs(x) * .9) / .042).astype(int) % 8 < 4), RED)
    mid = low & (np.abs(x) < .042) & (y > .1)
    paint(mid & (np.abs(x) > .034), BLUE)
    r_ = np.random.default_rng(2)
    cells = np.floor((zz + 1) / .020).astype(int)
    pat = r_.random((120, 6)) < .48
    paint(mid & (np.abs(x) < .028) & pat[np.clip(cells, 0, 119), np.clip(((x + .028) / .0094).astype(int), 0, 5)], BLACK)
    for s in (-1, 1):
        e = ell(p, (s * .052, y0 + .378, .872), (.034, .03, .0135)) < 0
        paint(e, WHITE, 0, .4)
        paint(np.hypot(x - s * .052, zz - .872) < .0125, BLACK, 0, .3)
        paint((np.abs(zz - .906 + np.abs(np.abs(x) - .05) * .12) < .0065) & (np.abs(np.abs(x) - .056) < .042) & (y > .3), BLUE)
        paint((np.abs(zz - .858) < .0045) & (np.abs(np.abs(x) - .066) < .040) & (y > .3), BLACK)
    m.add(p, n, i, c, ao=ao, metal=me, rough=ro)
    m.save(name)


def jackal(name="jackal", tris=15000):
    """Anubis lying on his shrine."""
    m = Mesh()
    p, n, i = boxm((-.36, 0, -.72), (.36, .70, .74), .02)
    m.add(p, n, i, BLACK * 1.5, rough=.9, ao=np.clip(.4 + p[:, 1], 0, 1))
    for y0, y1, e, c, me in ((0, .10, .05, GOLD, 1), (.62, .67, .03, GOLD, 1), (.67, .78, .08, BLACK * 1.4, 0), (.78, .81, .09, GOLD, 1), (.16, .19, .008, GOLD, 1)):
        p, n, i = boxm((-.36 - e, y0, -.72 - e), (.36 + e, y1, .74 + e), .012)
        m.add(p, n, i, c, metal=me, rough=.8)
    for s in (-1, 1):                                     # signs along the sides
        for k in range(9):
            zc = -.6 + k * .155
            p, n, i = boxm((s * .36 - .006, .25, zc - .035), (s * .36 + .006, .57, zc + .035), .004)
            m.add(p, n, i, GOLD if k % 2 else BLUE, metal=k % 2, rough=.8)
    T = .81

    def f(p):
        q = p - np.float32([0, T, 0])
        a = q.copy(); a[..., 0] = np.abs(a[..., 0])
        d = cap(q, (0, .185, -.36), (0, .235, .18), .120, .125)                        # belly, chest
        d = su(d, ell(q, (0, .17, -.42), (.165, .175, .20)), .07)                      # haunches
        d = su(d, ell(a, (.125, .13, -.36), (.065, .135, .19)), .04)
        d = su(d, ell(q, (0, .25, .22), (.125, .165, .13)), .06)
        d = su(d, cap(q, (0, .30, .25), (0, .565, .34), .085, .062), .06)              # neck
        d = su(d, ell(q, (0, .61, .385), (.066, .062, .088)), .035)                    # head
        d = su(d, cap(q, (0, .598, .44), (0, .567, .585), .040, .021), .03)            # snout
        d = su(d, ell(q, (0, .578, .603), (.017, .014, .014)), .008)
        for s in (0,):
            e = a - np.float32([.047, .655, .35])                                      # ears
            y = np.clip(e[..., 1] / .23, 0, 1)
            wv = .036 * np.sqrt(np.maximum(1 - y, 0)) * (1 - .15 * (1 - y)) + .001
            ear = np.maximum(np.maximum(np.hypot(e[..., 0] - .02 * y, (e[..., 2] + .012 * y) * 1.0) - wv, -e[..., 1] - .03), e[..., 1] - .23)
            ear = ss(ear, np.maximum(np.hypot(e[..., 0] - .02 * y, e[..., 2] - .030) - wv * .86, -e[..., 1] + .01), .006)
            d = su(d, ear, .014)
            d = su(d, cap(a, (.085, .055, .18), (.082, .040, .60), .046, .036), .04)   # forelegs
            d = su(d, cap(a, (.09, .17, .20), (.086, .06, .24), .055, .046), .04)
            d = su(d, ell(a, (.082, .034, .625), (.038, .032, .05)), .02)
            d = su(d, cap(a, (.155, .045, -.42), (.165, .038, -.12), .040, .032), .03) # hind feet
        d = su(d, cap(q, (0, .15, -.60), (0, -.42, -.70), .032, .040), .04)            # tail, down the shrine
        return d
    p, n, i, ao = field(f, (-.26, T - .5, -.78), (.26, T + .92, .70), .0135, tris)
    q = p - np.float32([0, T, 0])
    c = np.tile(BLACK, (len(p), 1)); me = np.zeros(len(p), np.float32); ro = np.full(len(p), .66, np.float32)
    ax = np.abs(q[:, 0])
    inner = (q[:, 1] > .668) & (n[:, 2] > .2) & (q[:, 2] > .325)
    collar = (np.abs((q[:, 1] - .43) - (q[:, 2] - .30) * -.35) < .030) & (q[:, 1] > .33) & (q[:, 2] < .42)
    claws = (q[:, 2] > .635) & (q[:, 1] < .07)
    eye = (np.linalg.norm(np.stack([ax - .050, q[:, 1] - .622, q[:, 2] - .445], 1), axis=1) < .019)
    for k in (inner, collar, claws, eye):
        c[k] = GOLD; me[k] = 1; ro[k] = .5
    m.add(p, n, i, c, ao=ao, metal=me, rough=ro)
    m.save(name)


def skull():
    def f(p):
        a = p.copy(); a[..., 0] = np.abs(a[..., 0])
        d = ell(p, (0, .125, -.015), (.072, .075, .093))
        d = su(d, ell(p, (0, .085, .055), (.052, .055, .045)), .03)
        d = su(d, cap(a, (.03, .075, .085), (.058, .078, .035), .013), .012)            # cheekbones
        d = su(d, ell(p, (0, .045, .068), (.034, .026, .032)), .015)
        d = su(d, cap(a, (.045, .035, .0), (.018, .012, .072), .014, .014), .012)       # jaw
        d = su(d, cap(a, (.03, .108, .083), (.012, .106, .090), .010), .012)
        d = ss(d, ell(a, (.026, .092, .098), (.0185, .0165, .030)), .006)               # sockets
        e = np.maximum(ell(p, (0, .066, .100), (.011, .017, .02)), 0 * p[..., 0] - 1)
        d = ss(d, e, .004)
        d = np.maximum(d, -np.maximum(np.abs(p[..., 1] - .030) - .0022, np.maximum(np.abs(p[..., 0]) - .028, .06 - p[..., 2])))
        t = np.maximum(np.abs(((p[..., 0] / .0075) % 1) - .5) * .0075 - .0007, np.maximum(np.abs(p[..., 1] - .030) - .011, .08 - p[..., 2]))
        return np.maximum(d, -t)
    p, n, i, ao = field(f, (-.09, -.005, -.12), (.09, .21, .12), .0036, 5200)
    m = Mesh()
    m.add(p, n, i, np.float32([.78, .66, .48]) * (.55 + .45 * ao[:, None]), ao=ao ** 1.6, rough=1.3)
    m.save("skull")


def urn():
    """A painted jar."""
    ks = [(.0, 0), (.075, 0), (.088, .012), (.125, .06), (.158, .13), (.168, .20), (.155, .265), (.120, .315), (.090, .340), (.082, .365), (.100, .388), (.102, .396), (.092, .398), (.075, .37)]
    y = np.linspace(0, 1, 46)
    a = np.float32(ks); t = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(a, axis=0), axis=1))]); t /= t[-1]
    prof = [(np.interp(q, t, a[:, 0]), np.interp(q, t, a[:, 1])) for q in y]
    p, n, i, s = lathe(prof, 32, sharp=70)
    uv = np.stack([s * 1.6, -p[:, 1] * 1.6], 1)
    c = np.tile(np.float32([.56, .27, .13]), (len(p), 1))
    h = p[:, 1]
    zig = np.abs(((s * 16) % 1) - .5) * 2
    for lo, hi, cc in ((.105, .118, BLACK), (.118, .150, BLUE), (.150, .160, WHITE), (.215, .222, WHITE), (.222, .245, RED), (.245, .252, WHITE), (.268, .276, BLACK), (.34, .366, BLUE)):
        c[(h > lo) & (h < hi)] = cc
    k = (h > .165) & (h < .212)
    c[k & ((h - .165) / .047 < zig)] = TURQ
    m = Mesh()
    m.add(p, n, i, c, uv=uv, rough=1.05, ao=np.where((n[:, 1] > 0) & (np.hypot(p[:, 0], p[:, 2]) < .085) & (h > .36), .2, np.clip(.5 + h * 6, 0, 1)))
    m.save("urn")


def smalls():
    m = Mesh()                                            # a wall torch: bracket, stick, rag; the wall behind it at z = 0
    p, n, i = boxm((-.05, -.10, -.02), (.05, .06, .018), .008)
    m.add(p, n, i, BRONZE * .7, metal=1, rough=1.1)
    def bar(a, b, r0, r1, col, metal, rough, seg=9, bone=0, mm=m, rings=2, bulge=0.0):
        a, b = np.float32(a), np.float32(b)
        d = b - a; L = np.linalg.norm(d); d /= L
        prof = [(0, 0)] + [((r0 + (r1 - r0) * t) * (1 + bulge * math.sin(math.pi * t)), t * L) for t in np.linspace(0, 1, rings)] + [(0, L)]
        p, n, i, s = lathe(prof, seg)
        u = np.cross((0, 0, 1) if abs(d[2]) < .9 else (1, 0, 0), d); u /= np.linalg.norm(u)
        w = np.cross(u, d)
        R = np.stack([u, d, w], 1)
        if np.linalg.det(R) < 0:
            R[:, 0] *= -1
        mm.add(p @ R.T + a, n @ R.T, i, col, metal=metal, rough=rough, bone=bone)
        return mm
    bar((0, -.05, 0), (0, .02, .20), .014, .014, BRONZE * .7, 1, 1.1)
    p, n, i, s = lathe([(.055, 0), (.055, .03), (.045, .03), (.045, 0), (.055, 0)], 14)
    m.add(p + np.float32([0, .015, .235]), n, i, BRONZE * .8, metal=1, rough=1.0)
    bar((0, -.30, .17), (0, .28, .262), .021, .027, (.16, .085, .04), 0, 1.5)
    p, n, i, s = lathe([(.026, 0), (.046, .03), (.055, .09), (.050, .16), (.030, .20), (0, .205)], 10)
    q = p @ np.float32([[1, 0, 0], [0, .987, .157], [0, -.157, .987]]) + np.float32([0, .22, .255])
    m.add(q, n, i, np.float32([.10, .05, .025]) * (1 + .5 * np.sin(p[:, 1:2] * 160)), rough=1.7)
    m.save("torch")

    m = Mesh()                                            # fire bowl on three legs
    p, n, i, s = lathe([(.05, .78), (.16, .80), (.30, .90), (.36, 1.02), (.385, 1.04), (.385, 1.07), (.36, 1.07), (.33, 1.00), (.20, .93), (0, .92)], 24)
    m.add(p, n, i, BRONZE, metal=1, rough=.95, ao=np.where((p[:, 1] < 1.05) & (n[:, 1] > 0), .5, 1))
    for k in range(3):
        a = k * 2.0944
        c, s_ = math.cos(a), math.sin(a)
        bar((c * .20, .84, s_ * .20), (c * .16, .42, s_ * .16), .020, .018, BRONZE, 1, 1, 7, mm=m)
        bar((c * .16, .43, s_ * .16), (c * .34, 0, s_ * .34), .018, .024, BRONZE, 1, 1, 7, mm=m)
    p, n, i, s = lathe([(.155, .40), (.172, .415), (.155, .43), (.145, .415), (.155, .40)], 18)
    m.add(p, n, i, GOLD, metal=1, rough=.8)
    r = np.random.default_rng(1)
    for k in range(16):                                   # coals
        a, q = r.uniform(0, 6.28), r.uniform(0, .24)
        s = r.uniform(.035, .06)
        p, n, i = boxm((-s, -s, -s), (s, s, s), .014)
        R = np.linalg.qr(r.standard_normal((3, 3)))[0]
        if np.linalg.det(R) < 0: R[:, 0] *= -1
        m.add(p @ R.T + np.float32([math.cos(a) * q, .97 + .03 * r.random(), math.sin(a) * q]), n @ R.T, i, (.5, .10, .02) if k % 2 else (.03, .02, .02), rough=1.6)
    m.save("brazier")

    m = Mesh()                                            # pedestal
    for lo, hi, c in (((-.29, 0, -.29), (.29, .10, .29), STONE * .9), ((-.22, .10, -.22), (.22, .56, .22), STONE), ((-.25, .56, -.25), (.25, .60, .25), GOLD),
                      ((-.29, .60, -.29), (.29, .72, .29), STONE)):
        p, n, i = boxm(lo, hi, .015)
        g = c is GOLD
        m.add(p, n, i, c, metal=float(g), rough=.8 if g else 1.6, ao=np.clip(.45 + p[:, 1] * 2, 0, 1))
    for k in range(4):
        a = k * math.pi / 2
        R = np.float32([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
        for y, c in ((.46, BLUE), (.20, RED)):
            p, n, i = boxm((-.17, y - .025, .218), (.17, y + .025, .226), .003)
            m.add(p @ R.T, n @ R.T, i, c, rough=1.3)
    m.save("pedestal")

    m = Mesh()                                            # a stone that gives way
    p, n, i = boxm((-.56, -.03, -.56), (.56, .034, .56), .016)
    m.add(p, n, i, STONE * 1.08, rough=1.5)
    p, n, i, s = lathe([(.30, .030), (.31, .040), (.27, .040), (.27, .030)], 28)
    m.add(p, n, i, STONE * .6, rough=1.5)
    p, n, i = eye3d(.36, .012)
    q = np.stack([p[:, 0], p[:, 2] + .034, -p[:, 1]], 1)
    m.add(q, np.stack([n[:, 0], n[:, 2], -n[:, 1]], 1), i, RED * .8, rough=1.2)
    m.save("plate")

    m = Mesh()                                            # amulet
    p, n, i = eye3d(.34, .022)
    m.add(p, n, i, GOLD, metal=1, rough=.4)
    m.save("eye")

    m = Mesh()                                            # arrow, flying along +z
    bar((0, 0, -.42), (0, 0, .30), .009, .009, (.34, .19, .09), 0, 1.2, 6, mm=m)
    P, N, I = [], [], []
    for s in (0, 1):
        for sg in (1, -1):
            ax = np.float32([[1, 0, 0], [0, 1, 0]][s]); nn = np.float32([[0, 1, 0], [1, 0, 0]][s]) * sg
            tip, l, r_, b = np.float32([0, 0, .44]), ax * -.032 + np.float32([0, 0, .29]), ax * .032 + np.float32([0, 0, .29]), np.float32([0, 0, .32])
            for t in ((tip, l, b), (tip, b, r_)):
                q = np.float32(t)
                if np.dot(np.cross(q[1] - q[0], q[2] - q[0]), nn) < 0: q = q[::-1]
                k = len(P); P += list(q); N += [nn] * 3; I += [k, k + 1, k + 2]
    m.add(P, N, I, BRONZE * 1.2, metal=1, rough=.6)
    P, N, I = [], [], []
    for k3 in range(3):
        a = k3 * 2.0944
        d = np.float32([math.cos(a), math.sin(a), 0]); nn = np.float32([-math.sin(a), math.cos(a), 0])
        for sg in (1, -1):
            q = np.float32([d * .008 + [0, 0, -.42], d * .042 + [0, 0, -.44], d * .042 + [0, 0, -.33], d * .008 + [0, 0, -.27]])
            if np.dot(np.cross(q[1] - q[0], q[2] - q[0]), nn * sg) < 0: q = q[::-1]
            k = len(P); P += list(q); N += [nn * sg] * 4; I += [k, k + 1, k + 2, k, k + 2, k + 3]
    m.add(P, N, I, RED, rough=1.4)
    m.save("arrow")

    m = Mesh()                                            # the swinging blade: hangs from the origin down
    bar((0, 0, 0), (0, -1.75 - 1.3, 0), .028, .034, BRONZE * .8, 1, 1.1, 10, mm=m)
    for y in (-.5, -1.2, -1.9, -2.6, -3.02):
        p, n, i, s = lathe([(.036, 0), (.050, .02), (.050, .05), (.036, .07)], 12)
        m.add(p + np.float32([0, y, 0]), n, i, GOLD, metal=1, rough=.7)
    P, N, I, C = [], [], [], []
    K = 26
    for side in (1, -1):
        for j in range(K + 1):                            # a crescent: thick in the middle, sharp below; it swings along x
            a = math.radians(-78 + 156 * j / K)
            o = np.float32([math.sin(a) * .64, -2.92 - math.cos(a) * .64 + .12, 0])
            q = np.float32([math.sin(a) * .56, -2.92 - math.cos(a) * .54 + .12, .017 * side])
            w = np.float32([math.sin(a) * .50 * .9, -2.86 - math.cos(a) * .22, .017 * side])
            nb = np.float32([math.sin(a) * .25, -math.cos(a) * .25, side])
            for v, nn, c in ((o, nb, .95), (q, nb, .95), (q, (0, 0, side), .55), (w, (0, 0, side), .42)):
                P.append(v); N.append(nn); C.append(np.float32([1, .97, .92]) * c)
        base = 0 if side == 1 else (K + 1) * 4
        for j in range(K):
            for r0 in (0, 2):
                a, b = base + j * 4 + r0, base + (j + 1) * 4 + r0
                t = [a, b, b + 1, a, b + 1, a + 1]
                I += t if side == 1 else t[::-1]
    P, N, I = np.float32(P), np.float32(N), np.array(I)
    tr = I.reshape(-1, 3)
    fl = (np.cross(P[tr[:, 1]] - P[tr[:, 0]], P[tr[:, 2]] - P[tr[:, 0]]) * N[tr[:, 0]]).sum(-1) < 0
    tr[fl] = tr[fl][:, ::-1]
    m.add(P, N, tr, C, metal=1, rough=.38)
    m.save("blade")

    m = Mesh()                                            # a bed of spikes, 1.9 x 1.9, tips at 0.85
    r = np.random.default_rng(3)
    for a in range(5):
        for b in range(5):
            x, z = (a - 2) * .42 + r.uniform(-.03, .03), (b - 2) * .42 + r.uniform(-.03, .03)
            h = r.uniform(.74, .85)
            p, n, i, s = lathe([(.036, -.2), (.034, .0), (.026, h * .55), (0.002, h)], 7)
            rust = np.clip(p[:, 1:2] / h, 0, 1)
            m.add(p + np.float32([x, 0, z]), n, i, np.float32([.30, .15, .08]) * (1 - rust) + np.float32([.72, .68, .62]) * rust, metal=1, rough=1.3 - .5 * rust[:, 0])
    m.save("spikes")

    # a diamond, brilliant cut, flat facets, height 0.30
    m = Mesh()
    P, I = [], []
    R, T_, hc, hp, g = .15, .085, .055, .125, .008
    ring = lambda r, y, n, o=0: [np.float32([math.sin((k + o) / n * 6.28318) * r, y, math.cos((k + o) / n * 6.28318) * r]) for k in range(n)]
    tab, cr, gi, gi2, pv = ring(T_, hc, 8), ring(.122, hc * .62, 8, .5), ring(R, g, 16), ring(R, -g, 16), ring(.075, -hp * .52, 8, .5)
    tip, top = np.float32([0, -hp, 0]), np.float32([0, hc, 0])
    F = []
    for k in range(8):
        k1 = (k + 1) % 8
        F += [(top, tab[k], tab[k1]), (tab[k], cr[k], tab[k1]), (cr[k], gi[2 * k + 1], gi[(2 * k + 2) % 16], tab[k1]) if False else (cr[k], gi[(2 * k + 2) % 16], tab[k1]),
              (cr[k], tab[k], gi[2 * k]), (cr[k], gi[2 * k], gi[2 * k + 1]), (cr[k], gi[2 * k + 1], gi[(2 * k + 2) % 16])]
        F += [(gi2[2 * k], pv[k], gi2[2 * k + 1]), (gi2[2 * k + 1], pv[k], gi2[(2 * k + 2) % 16]), (gi2[(2 * k + 2) % 16], pv[k], pv[k1]), (pv[k], tip, pv[k1])]
    for k in range(16):
        F += [(gi[k], gi2[k], gi2[(k + 1) % 16]), (gi[k], gi2[(k + 1) % 16], gi[(k + 1) % 16])]
    P, N, I = [], [], []
    for t in F:
        q = np.float32(t)
        n = np.cross(q[1] - q[0], q[2] - q[0])
        if np.dot(n, q.mean(0)) < 0:
            q, n = q[::-1], -n
        k = len(P); P += list(q * 1.35); N += [n] * 3; I += [k, k + 1, k + 2]
    m.add(P, N, I, WHITE)
    m.save("gem")

    # a scarab, 7 cm
    m = Mesh()
    def dome(c, r, n1, n2, col, me, ro):
        P, N, I = [], [], []
        for a in range(n1 + 1):
            t = a / n1 * math.pi / 2
            for b in range(n2 + 1):
                f = b / n2 * 2 * math.pi
                d = np.float32([math.sin(f) * math.cos(t), math.sin(t), math.cos(f) * math.cos(t)])
                P.append(d * r + c); N.append(d / r)
        for a in range(n1):
            for b in range(n2):
                k = a * (n2 + 1) + b
                I += [k, k + 1, k + n2 + 2, k, k + n2 + 2, k + n2 + 1]
        m.add(P, N, I, col, metal=me, rough=ro)
    dome((0, .008, -.006), np.float32([.019, .017, .026]), 2, 8, (.10, .32, .20), .7, .5)
    dome((0, .008, .020), np.float32([.015, .011, .011]), 1, 6, (.12, .26, .12), .7, .5)
    dome((0, .007, .033), np.float32([.009, .006, .008]), 1, 5, (.04, .05, .04), .3, .6)
    for s in (-1, 1):
        for z, dz in ((.018, .016), (.002, .0), (-.014, -.016)):
            bar((s * .010, .010, z), (s * .036, 0, z + dz), .0030, .0008, (.02, .02, .02), .2, .8, 3, mm=m)
    m.save("scarab")

    # the rolling boulder: radius 1
    def f(p):
        l = np.linalg.norm(p, axis=-1)
        d = p / np.maximum(l, 1e-6)[..., None]
        w = sum(a * np.sin(d @ np.float32(k) + o) for a, k, o in ((.018, (5, 3, 2), 0), (.014, (-3, 6, 4), 1), (.012, (8, -5, 6), 2), (.007, (13, 11, -9), 3), (.006, (-17, 8, 15), 4)))
        return l - .97 - w
    p, n, i, ao = field(f, (-1.1,) * 3, (1.1,) * 3, .05, 3000)
    d = p / np.linalg.norm(p, axis=1, keepdims=True)
    m = Mesh()
    m.add(p, n, i, (1, 1, 1), ao=ao, uv=np.stack([(p[:, 0] + p[:, 2] * .8) * .55, (p[:, 1] - p[:, 2] * .5) * .55], 1))
    m.save("boulder")
    for k in "cn":
        a = np.asarray(Image.open(OUT + "/stone_%s.png" % k)).copy()
        if k == "n": a[..., 3] = 0
        resz(a, 512, 512).save(OUT + "/ptex_boulder_%s.png" % k)
        if k == "n":
            continue


def resz(a, w, h):
    """Each channel by itself: Pillow would weigh the colours with alpha, which is no alpha here."""
    return Image.merge("RGBA", [Image.fromarray(a[..., k]).resize((w, h), Image.LANCZOS) for k in range(4)])


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def eye3d(w, d):
    f = ImageFont.truetype("/System/Library/Fonts/Supplemental/NotoSansEgyptianHieroglyphs-Regular.ttf", 260)
    ch = unicodedata.lookup("EGYPTIAN HIEROGLYPH D010")
    b = f.getbbox(ch)
    im = Image.new("L", (b[2] - b[0] + 40, b[3] - b[1] + 40), 0)
    ImageDraw.Draw(im).text((20 - b[0], 20 - b[1]), ch, font=f, fill=255)
    a = nd.gaussian_filter(np.asarray(im).astype(np.float32) / 255, 2.0) > .30
    a = a[::3, ::3]
    sd = (nd.distance_transform_edt(~a) - nd.distance_transform_edt(a)).astype(np.float32)
    H_, W_ = sd.shape
    s = w / W_
    sd *= s
    n = 9
    z = np.linspace(-d * 1.6, d * 1.6, n)
    v = np.stack([np.hypot(np.maximum(sd + d * .5, 0), np.maximum(np.abs(q) - d * .5, 0)) - d * .5 for q in z], 0)
    p, i, nn, _ = marching_cubes(v, 0, spacing=(z[1] - z[0], s, s))
    p = np.stack([p[:, 2] - w / 2, H_ * s / 2 - p[:, 1], p[:, 0] - d * 1.6], 1).astype(np.float32)
    p, i = fast_simplification.simplify(p, i.astype(np.int32), target_count=3400)
    a, b_, c = p[i[:, 0]], p[i[:, 1]], p[i[:, 2]]
    fn = np.cross(b_ - a, c - a)
    N = np.zeros_like(p)
    for k in range(3):
        np.add.at(N, i[:, k], fn)
    front = p[:, 2] > d * .4
    if (N[front][:, 2]).mean() < 0:
        N = -N; i = i[:, ::-1]
    return p, N, i


def spider():
    """Bones: 0 forebody, 1 abdomen, 2 + 3 * leg + part. Every part is made at its own origin;
    legs run along +z. The hairs come last, so that far spiders can do without."""
    m = Mesh()
    r = np.random.default_rng(8)
    H = []                                                # hairs: root, direction, length, colour, bone
    DK, BR, OR = np.float32([.045, .030, .022]), np.float32([.13, .075, .04]), np.float32([.55, .21, .06])

    def thorax(p):
        d = ell(p, (0, .0, 0), (.070, .040, .082))
        d = su(d, ell(p, (0, .018, .045), (.040, .030, .040)), .025)
        d = ss(d, cap(p, (0, .050, -.02), (0, .046, -.03), .010), .012)
        a = p.copy(); a[..., 0] = np.abs(a[..., 0])
        d = su(d, cap(a, (.020, .000, .078), (.020, -.040, .108), .019, .013), .010)        # jaws
        return d
    p, n, i, ao = field(thorax, (-.09, -.075, -.10), (.09, .07, .14), .0072, 1000)
    rad = np.hypot(p[:, 0], p[:, 2])
    c = DK * (1 + .9 * np.clip(np.cos(np.arctan2(p[:, 0], p[:, 2]) * 8), 0, 1) * smoothstep(.02, .06, rad))[:, None]
    m.add(p, n, i, c, ao=ao, rough=.75)
    for k in range(170):
        j = r.integers(len(p))
        H.append((p[j], n[j] + r.normal(0, .25, 3) + np.float32([0, .1, -.5]), r.uniform(.012, .024), BR * r.uniform(.8, 2.2), 0))
    for s in (-1, 1):                                     # fangs, eyes
        P, N, I, S_ = lathe([(.010, 0), (.0085, .015), (.005, .032), (.0005, .046)], 7)
        q = np.stack([P[:, 0] + s * .020, -.043 - P[:, 1] * .93, .115 - P[:, 1] ** 2 * 7 + P[:, 2]], 1)
        m.add(q, np.stack([N[:, 0], -N[:, 1], N[:, 2]], 1), I.reshape(-1, 3)[:, ::-1], (.015, .008, .008), rough=.25)
        for ex, ey, ez, er in ((.011, .044, .072, .0085), (.026, .040, .064, .006), (.014, .030, .082, .0055), (.030, .029, .070, .0045)):
            P, N, I, S_ = lathe([(er * math.cos(t), er * math.sin(t)) for t in np.linspace(-1.5, 1.5, 6)], 8, sharp=90)
            m.add(P + np.float32([s * ex, ey, ez]), N, I, (.05, .004, .004), rough=.22)

    def abdo(p):
        d = ell(p, (0, .026, -.130), (.088, .080, .128))
        a = p.copy(); a[..., 0] = np.abs(a[..., 0])
        d = su(d, cap(p, (0, .0, .0), (0, .010, -.05), .018), .02)
        return su(d, cap(a, (.012, .01, -.245), (.016, .012, -.280), .010, .005), .008)
    p, n, i, ao = field(abdo, (-.11, -.075, -.31), (.11, .125, .03), .010, 1000)
    zz = (p[:, 2] + .13) / .128
    pat = (np.abs(p[:, 0]) < .016 + .030 * np.abs(np.sin(zz * 7.5)) * (1 - np.abs(zz))) & (n[:, 1] > .2)
    c = np.where(pat[:, None], OR, DK * 1.2 + BR * .5 * np.clip(n[:, 1:2], 0, 1))
    m.add(p, n, i, c, ao=ao, rough=1.1, bone=1)
    for k in range(430):
        j = r.integers(len(p))
        H.append((p[j], n[j] + r.normal(0, .2, 3) + np.float32([0, .05, -.75]), r.uniform(.016, .036), (OR if pat[j] else BR * 1.3) * r.uniform(.7, 1.8), 1))
    L = (.215, .195, .225)
    for leg in range(8):
        for part in range(3):
            b = 2 + leg * 3 + part
            l = L[part]
            r0, r1, bu = ((.0165, .0135, .28), (.0140, .0095, .16), (.0090, .0022, .04))[part]
            t = np.linspace(0, 1, 6)
            prof = [(0, -.004)] + [((r0 + (r1 - r0) * q) * (1 + bu * math.sin(math.pi * min(1, q * 1.2))), q * l) for q in t] + [(0, l + .002)]
            P, N, I, S_ = lathe(prof, 7, sharp=80)
            y = P[:, 1] / l
            col = np.where(((y > .72) & (part < 2) | (y < .16) & (part > 0))[:, None], OR * .9, DK * 1.3)
            q = np.stack([P[:, 0], P[:, 2], P[:, 1]], 1); nq = np.stack([N[:, 0], N[:, 2], N[:, 1]], 1)
            m.add(q, nq, I.reshape(-1, 3)[:, ::-1], col, rough=.85, bone=b)
            for k in range((26, 24, 20)[part]):
                a, u = r.uniform(0, 6.283), r.uniform(.04, .96)
                rr = (r0 + (r1 - r0) * u)
                d = np.float32([math.cos(a), math.sin(a), 0])
                H.append((d * rr + np.float32([0, 0, u * l]), d + np.float32([0, 0, .75]), r.uniform(.012, .026), (OR if u > .72 and part < 2 else BR * 1.4) * r.uniform(.7, 1.9), b))
    body = sum(map(len, m.I))
    P, N, I, C, BO = [], [], [], [], []
    for root, d, l, col, bone in H:
        d = d / np.linalg.norm(d)
        s = np.cross(d, r.standard_normal(3)); s /= np.linalg.norm(s)
        nn = np.cross(s, d)
        for sg in (1, -1):
            k = len(P)
            P += [root - s * .0011 * sg, root + s * .0011 * sg, root + d * l]
            N += [nn * sg + d * .3] * 3; C += [col * .6, col * .6, col * 1.5]; BO += [bone] * 3
            I += [k, k + 1, k + 2]
    P, N = np.float32(P), np.float32(N)
    tr = np.array(I).reshape(-1, 3)
    fl = (np.cross(P[tr[:, 1]] - P[tr[:, 0]], P[tr[:, 2]] - P[tr[:, 0]]) * N[tr[:, 0]]).sum(-1) < 0
    tr[fl] = tr[fl][:, ::-1]
    m.add(P, N, tr, C, rough=1.2, bone=BO)
    m.save("spider")
    open(OUT + "/spider_body.txt", "w").write(str(body))


if __name__ == "__main__":
    todo = sys.argv[1:] or ["grain", "scans", "column", "bigcol", "obelisk", "sarco", "jackal", "giants", "palm", "reed", "fallen", "coin", "skull", "urn", "smalls", "handtorch", "spider"]
    for f in todo:
        globals()[f]()
