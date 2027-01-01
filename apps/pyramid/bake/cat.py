"""The living cat: an orange tabby, young, with a coat of real hairs.

Her body is a distance field, as the statues are. Her bones and the pose she
is made in are S below; src/catbody.c has the same numbers (src/cat_bones.h,
written from here) and bends her.

The coat: every point of the skin knows which way its hair lies and how long
it is. The picture laid round her (an atlas by xatlas) has the colour, drawn
out along the hair, and in its alpha how high each hair stands: the program
draws the skin some times over, each time a little further out, and only what
still stands there. So her outline is soft and the coat has a depth."""
import math
import numpy as np
import xatlas
from scipy import ndimage as nd
from sculpt import HERE, Mesh, ell, cap, su, ss, field, lathe, smoothstep
from pakfile import tex, mesh, data

EYE, ER, SLANT = np.float32((.0240, .3618, .2486)), .0146, .07      # the right eye: where, how large, how much it slants
# name: from, to (metres, y up, z the way she looks; the right side is +x)
S = [("hips", (0, .262, -.150), (0, .268, -.020)), ("chest", (0, .268, -.020), (0, .285, .120)),
     ("neck", (0, .285, .120), (0, .345, .185)), ("head", (0, .345, .185), (0, .352, .285)),
     ("tail0", (0, .272, -.185), (0, .272, -.255)), ("tail1", (0, .272, -.255), (0, .272, -.325)), ("tail2", (0, .272, -.325), (0, .272, -.395)),
     ("tail3", (0, .272, -.395), (0, .272, -.465)), ("tail4", (0, .272, -.465), (0, .272, -.535))]
for s, k in ((1, "r"), (-1, "l")):
    S += [("fu" + k, (s * .036, .235, .098), (s * .038, .148, .078)), ("fl" + k, (s * .038, .148, .078), (s * .037, .040, .098)), ("fp" + k, (s * .037, .040, .098), (s * .037, .012, .128))]
for s, k in ((1, "r"), (-1, "l")):
    S += [("hu" + k, (s * .038, .245, -.140), (s * .046, .150, -.098)), ("hl" + k, (s * .046, .150, -.098), (s * .041, .066, -.172)), ("hp" + k, (s * .041, .066, -.172), (s * .040, .014, -.130))]
for s, k in ((1, "r"), (-1, "l")):                       # the upper lids turn about the line from corner to corner
    S += [("lid" + k, tuple(float(v) for v in EYE * (s, 1, 1)), tuple(float(v) for v in EYE * (s, 1, 1) + (0, 0, .02)))]
BONES = {n: (np.float32(a), np.float32(b)) for n, a, b in S}
ID = {n: i for i, (n, _, _) in enumerate(S)}
COLLAR = np.float32((0, .298, .137)), np.float32((0, .331, .177))
length = lambda v: np.linalg.norm(v, axis=-1)


# ------------------------------------------------------------ the body
def head_field(p):
    q = np.concatenate([np.abs(p[..., :1]), p[..., 1:]], -1)
    h = ell(p, (0, .3645, .2170), (.0510, .0450, .0500))
    h = su(h, ell(q, (.0265, .3470, .2340), (.0300, .0265, .0300)), .016)                   # cheeks
    h = su(h, ell(p, (0, .3440, .2600), (.0205, .0155, .0215)), .014)                       # muzzle
    h = su(h, cap(p, (0, .3740, .2520), (0, .3530, .2810), .0095, .0056), .010)             # bridge of the nose
    h = su(h, ell(q, (.0096, .3395, .2740), (.0122, .0098, .0106)), .005)                   # where the whiskers grow
    h = su(h, ell(p, (0, .3280, .2660), (.0104, .0074, .0122)), .006)                       # chin
    h = ss(h, length(q - (EYE + np.float32((.002, 0, .0060)))) - ER * 1.00, .007)
    e = q - np.float32((.0335, .3900, .2060))            # ears: thin shells, open to the front and a little to the side
    c, s = math.cos(.34), math.sin(.34)
    ex, ey, ez = e[..., 0] * c - e[..., 1] * s, e[..., 0] * s + e[..., 1] * c, e[..., 2]
    c, s = math.cos(.35), math.sin(.35)
    ex, ez = ex * c - ez * s, ex * s + ez * c
    t = np.clip(ey / .057, 0, 1)
    w = .0275 * np.maximum(1 - t ** 1.45, 0) ** .80 + .0012
    ear = np.maximum(np.maximum(np.hypot(ex, ez * 1.5) - w, ey - .057), -ey - .012) * .8
    hol = np.hypot(ex, (ez - .0130) * 1.35) - w * .82
    ear = ss(ear, np.maximum(hol, -ey + .005), .003)
    return su(h, ear, .010)


def cat_field(p):
    q = p.copy()
    q[..., 0] = np.abs(q[..., 0])                        # (both sides alike)
    d = ell(p, (0, .250, .075), (.056, .070, .088))
    d = su(d, ell(p, (0, .245, -.030), (.055, .060, .120)), .05)
    d = su(d, ell(p, (0, .248, -.135), (.056, .064, .070)), .04)
    d = su(d, cap(p, (0, .272, .105), (0, .338, .190), .046, .036), .04)
    d = su(d, head_field(p), .020)
    d = su(d, cap(p, (0, .270, -.180), (0, .272, -.525), .0150, .0100), .022)
    # legs: thighs are broad, paws round with a hint of toes
    f = ell(q, (.036, .215, .092), (.026, .062, .038))
    f = su(f, cap(q, (.037, .190, .086), (.038, .140, .079), .0235, .0185), .02)
    f = su(f, cap(q, (.038, .140, .079), (.037, .035, .099), .0180, .0125), .012)
    f = su(f, ell(q, (.037, .0165, .116), (.0185, .0165, .027)), .010)
    d = su(d, f, .018)
    g = ell(q, (.040, .205, -.122), (.030, .068, .056))
    g = su(g, cap(q, (.044, .165, -.105), (.044, .135, -.112), .030, .022), .02)
    g = su(g, cap(q, (.044, .140, -.110), (.041, .068, -.168), .0205, .0115), .014)
    g = su(g, cap(q, (.041, .068, -.168), (.040, .022, -.150), .0118, .0112), .008)
    g = su(g, ell(q, (.040, .0155, -.136), (.0175, .0155, .030)), .010)
    d = su(d, g, .018)
    for k in (-.5, .5):                                  # between the toes
        for z in (.1410, -.1080):
            d = ss(d, cap(q, (.0385 + k * .0125, .010, z), (.0385 + k * .0125, .034, z - .004), .0022), .004)
    return d


def dist_bone(p, a, b):
    d = b - a
    t = np.clip(((p - a) @ d) / (d @ d), 0, 1)
    return length(p - a - t[:, None] * d)


def skin(p):
    """Two bones and a weight for every point."""
    D = np.stack([dist_bone(p, *BONES[s[0]]) for s in S], 1)
    for s, (nm, a, b) in enumerate(S):
        if nm[0] in "fh" and len(nm) == 3:               # a leg takes nothing from the other side
            D[:, s] += np.where(p[:, 0] * (1 if nm[2] == "r" else -1) < -.004, 1, 0)
        r = {"hips": .050, "chest": .056, "neck": .034, "head": .050, "fu": .020, "hu": .026}.get(nm, {"fu": .020, "hu": .026}.get(nm[:2], .0))
        D[:, s] = np.maximum(D[:, s] - r, .002)          # thick parts reach further
        if nm.startswith("lid"):
            D[:, s] = 9
    D[:, ID["head"]] = np.where((p[:, 2] > .190) | (p[:, 1] > .362), D[:, ID["head"]] * .4, D[:, ID["head"]])
    w = 1 / D ** 3
    o = np.argsort(-w, 1)[:, :2]
    n = np.arange(len(p))
    a, b = w[n, o[:, 0]], w[n, o[:, 1]]
    return o[:, 0], o[:, 1], a / (a + b)


# ------------------------------------------------------------ the coat
RND = np.random.default_rng(11).standard_normal((96, 96, 96)).astype(np.float32)


def noise(p, cell, off=0):
    """Smooth noise in space, its grains so large; mean 0, spread about 1."""
    return nd.map_coordinates(RND, (p / cell + 31.7 + off).T, order=1, mode="grid-wrap") * 1.7


def parts(p):
    """How much a point belongs to the head, the legs, the tail."""
    q = np.abs(p[:, 0])
    head = smoothstep(.170, .205, p[:, 2] + (p[:, 1] - .345) * .6) * smoothstep(.305, .322, p[:, 1])
    tail = smoothstep(-.195, -.225, p[:, 2]) * (p[:, 1] > .235)
    legs = smoothstep(.185, .150, p[:, 1])
    ears = smoothstep(.400, .408, p[:, 1] + (q - .035) * .35) * (q > .012)
    return q, head, tail, legs, ears


def comb(p, n):
    """Which way the hair lies, and how long it is (metres)."""
    q, head, tail, legs, ears = parts(p)
    one = np.ones(len(p))
    mix = lambda a, b, w: a * (1 - w[:, None]) + b * w[:, None]
    v = lambda x, y, z: np.stack([x * one, y * one, z * one], 1)
    d = v(0, -.42, -1)
    chest = smoothstep(.10, .15, p[:, 2]) * (1 - head)
    d = mix(d, v(0, -1, -.15), chest)
    d = mix(d, v(0, -1, -.25), legs)
    d = mix(d, v(0, -.35, 1), smoothstep(.040, .022, p[:, 1]))
    d = mix(d, v(0, 0, -1), tail)
    h = p - np.float32((0, .3500, .2950))                # away from the nose, over the skull, down the cheeks
    h = h / length(h)[:, None] + v(0, -.25, -.35)
    h += np.stack([np.sign(p[:, 0]) * .25 * smoothstep(.005, .02, q), 0 * q, 0 * q], 1)
    d = mix(d, h, head)
    d = mix(d, np.stack([np.sign(p[:, 0]) * .30, one, 0 * q - .2], 1), ears)
    d += np.stack([noise(p, .030, k) for k in (0, 7, 13)], 1) * .10
    d -= n * (d * n).sum(1)[:, None]
    d /= np.maximum(length(d), 1e-6)[:, None]
    L = .0138 * one
    L += .0062 * chest + .0082 * smoothstep(.215, .190, p[:, 1]) * (1 - legs)
    L = L * (1 - legs) + legs * (.0028 + .0092 * smoothstep(.06, .17, p[:, 1]))
    L = L * (1 - tail) + .0165 * tail
    hl = .0044 + .0084 * smoothstep(.026, .046, q) * smoothstep(.372, .350, p[:, 1])
    front = smoothstep(.243, .262, p[:, 2])
    hl = hl * (1 - front) + .0016 * front
    eye = length(np.stack([q, p[:, 1]], 1) - EYE[:2])
    hl = np.where(p[:, 2] > .23, np.minimum(hl, .0011 + .16 * np.maximum(eye - .0135, 0)), hl)
    hl = np.minimum(hl, .0004 + .15 * length(p - np.float32((0, .3510, .2860))))             # none on the nose
    L = L * (1 - head) + hl * head
    inner = ears * smoothstep(.25, .55, n[:, 2])
    L = L * (1 - ears) + ears * (.0018 * (1 - inner) + inner * .0042 * smoothstep(.030, .018, q + (p[:, 1] - .41) * -.15))
    a, b = COLLAR                                        # pressed down under the collar
    ax = (b - a) / length(b - a)
    L *= np.where(head < .5, smoothstep(.004, .024, np.abs((p - a - (b - a) * .42) @ ax)) * .9 + .1, 1)
    return d, L


def colour(p, n):
    """An orange mackerel tabby with a white bib and paws (linear)."""
    q, head, tail, legs, ears = parts(p)
    x, y, z = p.T
    mix = lambda a, b, w: a * (1 - w[:, None]) + np.float32(b) * w[:, None]
    w1, w2 = noise(p, .045), noise(p, .018, 5)
    light = smoothstep(.285, .190, y) * (1 - legs)
    c = mix(np.broadcast_to(np.float32((.56, .235, .062)), p.shape), (.76, .42, .17), light * .8)
    c = mix(c, (.72, .37, .13), legs * .7)
    # stripes: down the flanks, round the legs and the tail, a line along the spine
    f = np.cos((z + (y - .25) * .30 + w1 * .0045 + w2 * .0015) * 2 * math.pi / .0305)
    st = smoothstep(.0, .50, f + .22 * w2) * smoothstep(.165, .205, y + .010 * w1) * (1 - head) * (1 - tail)
    st *= smoothstep(-1.3, -.5, noise(p, .026, 9))        # broken here and there
    spine = smoothstep(.014, .006, q + .002 * w2) * smoothstep(.5, .8, n[:, 1]) * (1 - head)
    lg = smoothstep(.25, .85, np.cos((y + w1 * .003) * 2 * math.pi / .027) + .2 * w2) * legs * smoothstep(.040, .060, y)
    tl = smoothstep(.0, .6, np.cos((z + w1 * .002) * 2 * math.pi / .046)) * tail
    tl = np.maximum(tl, smoothstep(-.500, -.515, z))
    st = np.maximum.reduce([st, spine * .9, lg * .8, tl])
    # the head: the M on the brow, lines from the eyes' corners, a cap
    s = np.sign(x)
    brow = smoothstep(.3720, .3800, y) * (1 - ears)
    m = np.exp(-((q - (.0062 + .10 * np.maximum(y - .378, 0))) / .0022) ** 2) + np.exp(-((q - (.0175 + .18 * np.maximum(y - .378, 0))) / .0026) ** 2)
    m = np.clip(m, 0, 1) * brow
    ch = 0
    for y0, k in ((.3590, .30), (.3440, .12)):
        ch = np.maximum(ch, np.exp(-((y - (y0 - k * (q - .034))) / .0024) ** 2) * smoothstep(.0345, .039, q) * smoothstep(.150, .20, z))
    hd = np.maximum(m * .85, ch * .75)
    st = np.maximum(st, hd * head)
    c = mix(c, (.215, .058, .012), np.clip(st * 1.25, 0, 1) * .93)
    # white: chin and muzzle, a little between the eyes, throat, chest, belly, paws
    front = smoothstep(.215, .245, z) * head
    muz = smoothstep(1.18, .86, np.hypot(q / .0265, (y - .3350) / .0175) + .05 * w2) * front
    bl = smoothstep(1.3, .5, q / (.0020 + .0062 * smoothstep(.385, .345, y))) * smoothstep(.392, .372, y) * front
    ring = smoothstep(.0215, .0165, np.hypot(q - EYE[0], (y - EYE[1]) * 1.15)) * front * (.10 + .60 * smoothstep(.366, .356, y))
    jaw = smoothstep(.337, .325, y) * head
    bib = smoothstep(.15, .55, n[:, 2] * .9 - n[:, 1] * .35 + .10 * w1) * smoothstep(.10, .135, z) * (1 - head) * smoothstep(.17, .20, y)
    bel = smoothstep(.45, .85, -n[:, 1]) * (y > .15) * (1 - head) * (1 - tail) * (z > -.17)
    paw = smoothstep(.046, .034, y + .006 * w1)
    white = np.clip(np.maximum.reduce([muz, bl, ring, jaw, bib, bel, paw]), 0, 1)
    c = mix(c, (.84, .78, .68), white)
    inner = ears * smoothstep(.20, .50, n[:, 2])
    c = mix(c, (.76, .42, .34), inner * .85)
    c = mix(c, (.38, .14, .045), ears * (1 - inner) * .45)
    # the mouth and the roots of the whiskers
    t = np.clip(q / .0165, 0, 1)
    my = .3352 - .0040 * np.sin(math.pi * np.minimum(t * .95, 1)) + .0046 * t ** 3
    line = np.exp(-((y - my) / .00115) ** 2) * (q < .0165) + np.exp(-(q / .0008) ** 2) * smoothstep(.3345, .3355, y) * (y < .347)
    c = mix(c, (.16, .060, .040), np.clip(line * 1.2, 0, 1) * front * smoothstep(.250, .257, z))
    for a, b in ((.0115, .3405), (.0155, .3390), (.0125, .3372), (.0180, .3412), (.0165, .3362)):
        c = mix(c, (.20, .08, .05), np.exp(-((q - a) ** 2 + (y - b) ** 2) / .00060 ** 2) * front * .5)
    return c


# ------------------------------------------------------------ all of it
def atlas(p, n, i, W):
    """Lay the skin out flat. Returns which point each new one was, the triangles, where they lie."""
    at = xatlas.Atlas()
    at.add_mesh(p, i.reshape(-1, 3).astype(np.uint32), n)
    co = xatlas.ChartOptions(); co.max_iterations = 4; co.normal_deviation_weight = 1.2
    po = xatlas.PackOptions(); po.resolution = W; po.padding = 5; po.bilinear = True; po.create_image = False
    at.generate(chart_options=co, pack_options=po)
    vm, ix, uv = at[0]
    k = max(at.width, at.height)
    print("coat: %d charts, %d x %d, %.0f%% used" % (at.chart_count, at.width, at.height, at.utilization * 100 if np.isscalar(at.utilization) else at.utilization[0] * 100))
    return np.asarray(vm), np.asarray(ix).reshape(-1, 3).astype(np.int64), np.float32(uv) * (np.float32((at.width, at.height)) / k)


def spread(p, n, tri, uv, W):
    """Every texel's place on the skin: position, normal, and a mask."""
    P, N, M = np.zeros((W, W, 3), np.float32), np.zeros((W, W, 3), np.float32), np.zeros((W, W), bool)
    for t in tri:
        a = uv[t] * W - .5
        x0, y0 = np.floor(a.min(0)).astype(int); x1, y1 = np.ceil(a.max(0)).astype(int)
        x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W - 1), min(y1, W - 1)
        X, Y = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
        d = (a[1, 1] - a[2, 1]) * (a[0, 0] - a[2, 0]) + (a[2, 0] - a[1, 0]) * (a[0, 1] - a[2, 1])
        if abs(d) < 1e-9:
            continue
        u = ((a[1, 1] - a[2, 1]) * (X - a[2, 0]) + (a[2, 0] - a[1, 0]) * (Y - a[2, 1])) / d
        v = ((a[2, 1] - a[0, 1]) * (X - a[2, 0]) + (a[0, 0] - a[2, 0]) * (Y - a[2, 1])) / d
        w = 1 - u - v
        on = (u > -.02) & (v > -.02) & (w > -.02)
        b = np.stack([u[on], v[on], w[on]], 1).astype(np.float32)
        P[Y[on], X[on]] = b @ p[t]; N[Y[on], X[on]] = b @ n[t]; M[Y[on], X[on]] = True
    return P, N, M


def lids():
    """Four shells over the eyes, as part of the skin: where they are, where they
    would be with the eyes shut (that is how they are painted), and their bones."""
    P, N, Q, I, B = [], [], [], [], []
    for s, k in ((1, "r"), (-1, "l")):
        C0 = EYE * np.float32((s, 1, 1))
        c, e = math.cos(s * SLANT), math.sin(s * SLANT)
        R = np.float32([[c, -e, 0], [e, c, 0], [0, 0, 1]])
        for bone, e0, way, rr, down in (("lid" + k, 55, 1, 1.050, 80), ("head", -36, -1, 1.040, 0)):
            K, J = (8, 17) if way == 1 else (4, 17)
            k0 = len(P)
            for a in range(K):
                for b in range(J):
                    f = (b / (J - 1) - .5) * math.pi * .985
                    for o, dn in ((P, 0), (Q, down)):
                        t = math.radians(e0 + way * (3, 12, 26, 42, 58, 74, 92, 110)[a] - dn)
                        v = R @ np.float32((math.sin(f), math.cos(f) * math.sin(t), math.cos(f) * math.cos(t)))
                        o.append(v * ER * rr + C0)
                        if o is P:
                            N.append(v)
                    B.append(ID[bone])
            for a in range(K - 1):
                for b in range(J - 1):
                    u = k0 + a * J + b
                    q = [u, u + 1, u + J + 1, u, u + J + 1, u + J]
                    for t3 in (q[:3], q[3:]):
                        x, y, z = (P[v] for v in t3)
                        I += t3 if np.cross(y - x, z - x) @ N[t3[0]] > 0 else t3[::-1]
    return np.float32(P), np.float32(N), np.float32(Q), np.int64(I), np.array(B)


def cat(W=1024):
    p, n, i, ao = field(cat_field, (-.085, -.006, -.555), (.085, .470, .312), .0036, 6600)
    lp, ln, lq, li, lb = lids()
    own = np.concatenate([np.full(len(p), -1), lb])      # whose bone a lid hangs on
    shut = np.concatenate([p, lq])                       # where a point is when it is painted
    i = np.concatenate([i.reshape(-1), li + len(p)])
    p, n, ao = np.concatenate([p, lp]), np.concatenate([n, ln]), np.concatenate([ao, np.ones(len(lp))])
    vm, tri, uv = atlas(p, n, i, W)
    p, n, ao, own, shut = p[vm], n[vm], ao[vm], own[vm], shut[vm]
    d, L = comb(p, n)
    L = np.where(own >= 0, .0011, L)
    m = Mesh()
    nose = smoothstep(.0085, .0060, length((p - np.float32((0, .3515, .2865))) * np.float32((.95, 1.35, .8))))
    m.add(p, n, tri, (1, 1, 1), ao=.40 + .60 * ao, rough=L, metal=nose, uv=uv, t=d)
    body, skinned = len(p), len(tri)
    bones = []                                           # of what follows: each piece hangs on one
    white = np.float32((uv[:, 0].max() * 0 + 1.5 / W, 1.5 / W))

    def piece(bone, P, N, I, col, out=None, **kw):
        P, N = np.float32(P), np.float32(N)
        t3 = np.int64(I).reshape(-1, 3)
        o = N[t3[:, 0]] if out is None else out
        fl = (np.cross(P[t3[:, 1]] - P[t3[:, 0]], P[t3[:, 2]] - P[t3[:, 0]]) * o).sum(-1) < 0
        t3[fl] = t3[fl][:, ::-1]
        m.add(P, N, t3, col, uv=np.zeros((len(P), 2)), **kw)
        bones.extend([ID[bone]] * len(P))

    def grid(K, J, closed=True):
        I = []
        for a in range(K - 1):
            for b in range(J if closed else J - 1):
                u, v = a * J + b, a * J + (b + 1) % J
                I += [u, u + J, v + J, u, v + J, v]
        return I
    # eyes: amber going over to green, pupils wide in the half dark, a wet light in them
    for s, k in ((1, "r"), (-1, "l")):
        C0 = EYE * np.float32((s, 1, 1))
        c, e = math.cos(s * .24), math.sin(s * .24)
        R = np.float32([[c, 0, e], [0, 1, 0], [-e, 0, c]])
        J = 28
        rings = ((0, 0), (.30, 0), (.58, 0), (.62, 1), (.74, 2), (.88, 3), (.98, 4), (1.05, 5), (1.3, 5), (1.6, 5))
        hue = ((.004, .004, .004), (.30, .17, .03), (.44, .29, .05), (.32, .29, .07), (.12, .12, .035), (.010, .007, .005))
        P, N, C = [], [], []
        r = np.random.default_rng(4)
        fib = .80 + .40 * r.random(J)
        for t, h in rings:
            for b in range(J):
                f = b / J * 2 * math.pi
                v = np.float32((math.sin(t) * math.cos(f), math.sin(t) * math.sin(f), math.cos(t)))
                P.append(R @ v * ER + C0); N.append(R @ v)
                C.append(np.float32(hue[h]) * (fib[b] * (1.15 - .55 * v[1]) if 0 < h < 5 else 1))    # a light from above brightens the iris below
        piece("head", P, N, grid(len(rings), J), C, rough=.10)
        for x, y, r0 in ((-.20, .34, .0017), (.24, -.16, .0007)):
            v = np.float32((x, y, math.sqrt(1 - x * x - y * y)))
            a = np.cross(v, (0, 1, 0)); a /= length(a); b_ = np.cross(a, v)
            P = [v * (ER + .0003)] + [v * (ER + .0002) + (a * math.cos(f) + b_ * math.sin(f) * 1.25) * r0 for f in np.arange(8) / 8 * 2 * math.pi]
            piece("head", np.float32(P) + C0, [v] * 9, sum([[0, 1 + j, 1 + (j + 1) % 8] for j in range(8)], []), (.95, .97, 1), rough=.3)
        # the lids: shells whose edges run from corner to corner, dark at the rim
        c, e = math.cos(s * SLANT), math.sin(s * SLANT)
        R = np.float32([[c, -e, 0], [e, c, 0], [0, 0, 1]])
        for bone, e0, way, rr in (("lid" + k, 55, 1, 1.050), ("head", -36, -1, 1.040)):
            P, N = [], []
            for t, r0 in ((0, 1.006), (1.5, rr + .004), (6, rr + .002)):
                t = math.radians(e0 + way * t)
                for b in range(17):
                    f = (b / 16 - .5) * math.pi * .985
                    v = R @ np.float32((math.sin(f), math.cos(f) * math.sin(t), math.cos(f) * math.cos(t)))
                    P.append(v * ER * r0 + C0); N.append(v)
            piece(bone, P, N, grid(3, 17, False), (.035, .016, .010), rough=.6)
    # nostrils
    for s in (-1, 1):
        P, N = [], []
        for a in range(9):
            f = (a - 1) / 8 * 2 * math.pi
            v = np.float32((0, 0, 0)) if a == 0 else np.float32((math.cos(f) * .0016, math.sin(f) * .0009 + math.cos(f) * s * .0006, 0))
            x = np.float32((s * .0033, .3497, 0)) + v
            z = np.linspace(.310, .250, 240)
            g = np.stack([np.full(240, x[0]), np.full(240, x[1]), z], 1).astype(np.float32)
            P.append((x[0], x[1], z[np.argmax(head_field(g) < 0)] + .0003)); N.append((0, -.2, 1))
        piece("head", P, N, sum([[0, 1 + j, 1 + (j + 1) % 8] for j in range(8)], []), (.05, .016, .014), out=np.float32((0, 0, 1)), rough=.8)
    # a collar of gold with a blue stone: whose cat this is
    a, b = COLLAR
    ax = (b - a) / length(b - a)
    x = np.float32((1, 0, 0)); y = np.cross(ax, x)
    P, N = [], []
    J = 30
    prof = [(-.0052, .0010), (-.0040, .0052), (.0040, .0052), (.0052, .0010)]
    for k, (h, o) in enumerate(prof):
        for j in range(J):
            f = j / J * 2 * math.pi
            v = x * math.cos(f) + y * math.sin(f)
            c0 = a + (b - a) * .42 + ax * h
            rad = np.linspace(.02, .09, 120)             # the neck's own width there
            g = cat_field((c0 + v * rad[:, None]).astype(np.float32))
            P.append(c0 + v * (min(rad[np.argmax(g > 0)], .058) + o)); N.append(v + ax * (-.8, -.25, .25, .8)[k])
    I = []
    for k in range(3):
        for j in range(J):
            u, v = k * J + j, k * J + (j + 1) % J
            I += [u, v, v + J, u, v + J, u + J]
    piece("neck", P, N, I, (.98, .70, .26), metal=1, rough=.34)
    P = np.float32(P)
    front = P[np.argmax(P[:, 2] - P[:, 1] * .8)]
    LP, LN, LI, _ = lathe([(.0001, -.009), (.0062, -.0055), (.0076, 0), (.0062, .0055), (.0001, .009)], 10, sharp=80)
    piece("neck", LP * np.float32((1, 1.15, .55)) + front + np.float32((0, -.011, .005)), LN, LI, (.03, .42, .50), rough=.2)
    # whiskers, and brows: fine, hanging a little
    def hair(a, d, ln, sag, w):
        d = np.float32(d) / length(np.float32(d))
        up = np.float32((0, w, 0))
        q = [a + d * ln * t - np.float32((0, sag * t * t, 0)) for t in (0, .35, .7, 1)]
        for sg in (1, -1):
            m.add([q[0] - up * sg, q[0] + up * sg, q[1] - up * .8 * sg, q[1] + up * .8 * sg, q[2] - up * .5 * sg, q[2] + up * .5 * sg, q[3]], [np.float32((0, .6, sg * .8))] * 7,
                  [0, 1, 3, 0, 3, 2, 2, 3, 5, 2, 5, 4, 4, 5, 6], (.95, .93, .88), rough=.6, uv=np.zeros((7, 2)))
            bones.extend([ID["head"]] * 7)
    for s in (-1, 1):
        for k in range(6):
            hair(np.float32((s * (.0165 + .0015 * (k % 2)), .3365 + .0011 * k, .2770 - .0012 * (k % 3))), (s, .07 * (k - 2), .18 - .13 * (k % 3)), .058 - .004 * (k % 3), .007, .00030)
        for k in range(2):
            hair(np.float32((s * (.0200 + .004 * k), .3805, .2560)), (s * (.35 + .25 * k), 1, .55), .026, .004, .00024)
    z = {k: np.concatenate(getattr(m, f)) for k, f in dict(p="P", n="N", t="T", uv="U", lm="L", c="C", i="I").items()}
    b0, b1, w0 = skin(z["p"][:body])
    b0, w0 = np.where(own >= 0, own, b0), np.where(own >= 0, 1, w0)
    bones = np.array(bones)
    z["bone"] = np.concatenate([b0, bones])
    assert len(z["bone"]) == len(z["p"])
    mesh("kitty", z)
    wgt = np.concatenate([w0, np.ones(len(bones))])
    data("kitty_skin", np.stack([np.concatenate([b1, bones]), np.round(wgt * 255)], 1).astype(np.uint8).tobytes())
    data("kitty_parts", np.uint32([body, skinned * 3]).tobytes())
    # the coat's picture
    P, N, M = spread(shut, n, tri, uv, W)
    o = nd.distance_transform_edt(~M, return_distances=False, return_indices=True)           # a margin round every piece
    P, N = P[o[0], o[1]], N[o[0], o[1]]
    P, N = P.reshape(-1, 3), N.reshape(-1, 3)
    N /= np.maximum(length(N), 1e-6)[:, None]
    D, Lh = comb(P, N)
    c = colour(P, N)
    fine, tone = 0, 0                                    # noise drawn out along the hair
    for t in np.linspace(-1, 1, 15):
        q = P + D * (t * np.maximum(Lh, .002) * .9)[:, None]
        fine = fine + noise(q, .00055, 3); tone = tone + noise(q, .0016, 17)
    fine, tone = fine / fine.std(), tone / tone.std()
    c = c * np.clip(1 + (.17 * fine + .13 * tone) * (.45 + .55 * smoothstep(.0012, .005, Lh)), .45, 1.7)[:, None]
    high = noise(P, .00075, 21) * .6 + noise(P, .0021, 29) * .5 + fine * .35                 # how high each hair stands
    high = np.argsort(np.argsort(high)) / len(high)      # (evenly spread)
    nz = smoothstep(.0085, .0060, length((P - np.float32((0, .3515, .2865))) * np.float32((.95, 1.35, .8))))[:, None]
    c = c * (1 - nz) + np.float32((.50, .205, .165)) * nz * (1 + .05 * fine[:, None])        # the nose: bare
    im = np.concatenate([np.clip(c, 0, 1) ** (1 / 2.2), high[:, None]], 1).reshape(W, W, 4)
    tex("kitty_c", im)
    with open(HERE + "/../src/cat_bones.h", "w") as f:   # the same numbers for the program
        f.write("// made by bake/cat.py: the pose the cat is modelled in\nenum { %s, CB_N };\n" % ", ".join("CB_" + s[0].upper() for s in S))
        f.write("#define CAT_SLANT %.3ff\n" % SLANT)
        f.write("static const float CAT_BIND[CB_N][2][3] = {\n%s};\n" % "".join("    {{%sf}, {%sf}},\n" % ("f, ".join("%.4f" % v for v in a), "f, ".join("%.4f" % v for v in b)) for _, a, b in S))
