"""blender -b -P cabrio_blender.py [-- people]: the player's car: the coupe
of car_blender.py without its roof, with a cockpit, a deck behind it, and
two people in it. Writes cabrio.npz (body and cockpit), its hull for the
shadow, and what moves by itself, each around its own joint:

wheel_s                 the steering wheel (axis +y)
him, her                torso (joint: the hip)
him_head, her_head      (joint: the base of the neck)
him_upper, him_fore, her_upper, her_fore, her_point     arms along +y from
                        shoulder and elbow; her_point: a hand that points

The people are modelled as distances: soft unions of ellipsoids and
capsules, cut into triangles where the distance is zero.

Materials (scene.c): 0..10 as in concept.py, 14 skin, 15 his shirt, 16 her
top, 17 her hair, 18 his hair, 19 leather, 20 cloth, 21 lips."""
import math
import os
import sys

import bpy
import mathutils
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import carlib
from concept import AXLE, BUDGET, KEEP, SKIP, kind, place
from carlib import WORK, ao, reduce, write

only = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
V = mathutils.Vector
TRIM, GLASS, RIM, DARK, CARBON = 1, 2, 4, 8, 9
SKIN, SHIRT, TOP, HAIR, HAIR2, LEATHER, CLOTH, LIPS = 14, 15, 16, 17, 18, 19, 20, 21

# ---------------------------------------------------------------- people


def ell(p, c, r):
    q = (p - np.array(c)) / np.array(r)
    k0 = np.linalg.norm(q, axis=-1)
    k1 = np.linalg.norm(q / np.array(r), axis=-1)
    return k0 * (k0 - 1) / np.maximum(k1, 1e-6)


def cap(p, a, b, ra, rb=None):
    a, b = np.array(a, float), np.array(b, float)
    rb = ra if rb is None else rb
    h = np.clip(((p - a) @ (b - a)) / ((b - a) @ (b - a)), 0, 1)
    return np.linalg.norm(p - a - h[..., None] * (b - a), axis=-1) - (ra + (rb - ra) * h)


def block(p, c, h, r):
    q = np.abs(p - np.array(c)) - np.array(h) + r
    return np.linalg.norm(np.maximum(q, 0), axis=-1) + np.minimum(q.max(-1), 0) - r


def soft(k, *d):
    out = d[0]
    for e in d[1:]:
        h = np.clip(0.5 + 0.5 * (e - out) / k, 0, 1)
        out = e + (out - e) * h - k * h * (1 - h)
    return out


def surface(field, lo, hi, step):
    """The mesh where field(p) is zero (surface nets), and which of its parts is nearest: a list of (distance, material)."""
    ax = [np.arange(a, b + step, step) for a, b in zip(lo, hi)]
    P = np.stack(np.meshgrid(*ax, indexing="ij"), -1)
    d = np.min([e for e, _ in field(P)], 0)
    s = d < 0
    cells = np.zeros(tuple(n - 1 for n in d.shape), int)
    acc = np.zeros(cells.shape + (3,)); cnt = np.zeros(cells.shape)
    corner = [(i, j, k) for i in (0, 1) for j in (0, 1) for k in (0, 1)]
    cut = lambda a, o: a[o[0]:a.shape[0] - 1 + o[0], o[1]:a.shape[1] - 1 + o[1], o[2]:a.shape[2] - 1 + o[2]]
    for a in corner:
        for q in range(3):
            if a[q]:
                continue
            b = tuple(a[i] + (i == q) for i in range(3))
            da, db = cut(d, a), cut(d, b)
            x = (da < 0) != (db < 0)
            t = np.where(x, da / np.where(x, da - db, 1), 0)
            at = np.zeros(cells.shape + (3,)) + np.array(a, float)
            at[..., q] = t
            acc += at * x[..., None]; cnt += x
    use = cnt > 0
    idx = np.full(cells.shape, -1); idx[use] = np.arange(use.sum())
    v = (np.stack(np.nonzero(use), -1) + acc[use] / cnt[use][:, None]) * step + np.array(lo)
    f = []
    for q in range(3):
        u, w = (q + 1) % 3, (q + 2) % 3
        a = np.moveaxis(s, (q, u, w), (0, 1, 2)); I = np.moveaxis(idx, (q, u, w), (0, 1, 2))
        x = a[:-1, 1:-1, 1:-1] != a[1:, 1:-1, 1:-1]
        i, j, k = np.nonzero(x)
        quad = np.stack([I[i, j, k], I[i, j + 1, k], I[i, j + 1, k + 1], I[i, j, k + 1]], -1)
        out = a[:-1, 1:-1, 1:-1][x]
        quad[~out] = quad[~out][:, ::-1]
        f.append(quad)
    f = np.concatenate(f)
    f = f[(f >= 0).all(1)]
    # a step or two onto the exact surface, and the true normals
    e = step * 0.3
    val = lambda p: np.min([g for g, _ in field(p)], 0)
    for _ in range(2):
        g = np.stack([(val(v + np.eye(3)[i] * e) - val(v - np.eye(3)[i] * e)) / (2 * e) for i in range(3)], -1)
        g /= np.linalg.norm(g, axis=1, keepdims=True) + 1e-9
        v = v - g * np.clip(val(v), -step, step)[:, None] * 0.8
    mid = v[f].mean(1)
    parts = field(mid)
    k = np.array([m for _, m in parts])[np.argmin([e for e, _ in parts], 0)]
    return v, f, k


def build(name, field, lo, hi, step, budget):
    """A piece of a person, written for the game."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    v, f, k = surface(field, lo, hi, step)
    tris = []
    kinds = sorted(set(k.tolist()))
    me = bpy.data.meshes.new(name)
    me.from_pydata(v.tolist(), [], f.tolist())
    for q in kinds:
        me.materials.append(bpy.data.materials.get(str(q)) or bpy.data.materials.new(str(q)))
    me.polygons.foreach_set("material_index", [kinds.index(q) for q in k])
    me.polygons.foreach_set("use_smooth", [True] * len(f))
    me.update()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    bpy.context.view_layer.update()
    tris = reduce(o, budget)
    write(name, tris, ao(tris, tris, False, 64))


def face(woman):
    """Head on its neck; the joint is where the neck begins. y: forwards."""
    s = 0.96 if woman else 1.0

    def f(p):
        p = p / s
        x = np.abs(p[..., 0])
        m = np.concatenate([x[..., None], p[..., 1:]], -1)      # both sides at once
        skull = ell(p, (0, -0.008, 0.172), (0.077, 0.097, 0.090))
        jaw = ell(p, (0, 0.030, 0.105), (0.056 if woman else 0.061, 0.060, 0.070 if woman else 0.074))
        chin = ell(p, (0, 0.066, 0.052), (0.019 if woman else 0.026, 0.018, 0.017))
        cheek = ell(m, (0.036, 0.058, 0.118), (0.024, 0.024, 0.024))
        brow = ell(m, (0.026, 0.078, 0.162), (0.030, 0.014, 0.010))
        neck = cap(p, (0, -0.022, -0.05), (0, -0.004, 0.09), 0.043 if woman else 0.054)
        nose = cap(p, (0, 0.086, 0.148), (0, 0.108 if woman else 0.113, 0.114), 0.007, 0.011)
        ears = ell(m, (0.080, -0.006, 0.128), (0.010, 0.021, 0.031))
        skin = soft(0.022, skull, jaw, chin, cheek, brow, neck)
        skin = soft(0.010, skin, nose, ears)
        lips = ell(p, (0, 0.087, 0.083), (0.023, 0.010, 0.0085 if woman else 0.005))
        # sunglasses: two lenses, a bridge, and the arms to the ears
        lens = ell(m, (0.034, 0.087, 0.143), (0.031 if woman else 0.029, 0.012, 0.023 if woman else 0.018))
        frame = np.minimum(cap(m, (0.0, 0.098, 0.150), (0.03, 0.096, 0.152), 0.0045), cap(m, (0.062, 0.078, 0.150), (0.081, -0.002, 0.143), 0.0048))
        # hair close to the head: behind a line from the forehead over the ear to the neck
        line = -(p[..., 1] * 0.92 - (p[..., 2] - 0.172) * (0.62 if woman else 0.55)) + (0.040 if woman else 0.034)
        if woman:
            crown = soft(0.03, ell(p, (0, -0.014, 0.178), (0.090, 0.108, 0.099)), ell(p, (0, -0.055, 0.110), (0.074, 0.050, 0.075)))
        else:
            crown = soft(0.02, ell(p, (0, -0.010, 0.180), (0.086, 0.106, 0.098)), ell(p, (0, 0.030, 0.258), (0.052, 0.055, 0.022)), ell(p, (0, -0.060, 0.115), (0.060, 0.042, 0.055)))
            crown = np.maximum(crown, 0.078 - p[..., 2])
        wave = 0.0026 * np.sin(np.arctan2(p[..., 0], p[..., 2] - 0.15) * 23 + p[..., 1] * 40)
        hair = np.maximum(crown + wave, -line)
        return [(e * s, k) for e, k in ((skin, SKIN), (hair, HAIR if woman else HAIR2), (lens, GLASS), (frame, TRIM), (lips, LIPS if woman else SKIN))]
    return f


def torso(woman):
    """From the hip (the joint) to the shoulders; the neck begins at z = 0.52."""
    def f(p):
        m = np.concatenate([np.abs(p[..., :1]), p[..., 1:]], -1)
        if woman:
            body = soft(0.05, ell(p, (0, 0, 0.02), (0.155, 0.115, 0.12)), ell(p, (0, 0.004, 0.18), (0.108, 0.082, 0.16)), ell(p, (0, 0, 0.35), (0.132, 0.088, 0.14)))
            bust = ell(m, (0.062, 0.072, 0.335), (0.062, 0.058, 0.060))
            sh = cap(m, (0.0, -0.012, 0.470), (0.150, -0.012, 0.448), 0.044, 0.046)
            neck = cap(p, (0, -0.012, 0.44), (0, -0.016, 0.56), 0.043)
            skin = soft(0.035, body, bust, sh, neck)
            top = np.maximum(skin - 0.006, p[..., 2] - 0.375 - 0.10 * np.abs(p[..., 0]) + 0.05 * (p[..., 1] < 0))
            strap = np.maximum(skin - 0.005, np.abs(m[..., 0] - 0.088) - 0.012)
            return [(skin, SKIN), (top, TOP), (strap, TOP)]
        body = soft(0.05, ell(p, (0, 0, 0.02), (0.165, 0.125, 0.12)), ell(p, (0, 0.006, 0.18), (0.142, 0.105, 0.17)), ell(p, (0, 0.004, 0.36), (0.170, 0.108, 0.15)))
        sh = cap(m, (0.0, -0.012, 0.480), (0.180, -0.012, 0.452), 0.050, 0.060)
        neck = cap(p, (0, -0.012, 0.44), (0, -0.018, 0.56), 0.054)
        skin = soft(0.04, body, sh, neck)
        open_ = p[..., 2] - 0.515 + 1.15 * np.maximum(p[..., 1], 0) - 0.9 * np.maximum(0, np.abs(p[..., 0]) - 0.03) * (p[..., 1] > 0)
        shirt = np.maximum(soft(0.04, body, sh) - 0.010 + 0.002 * np.sin(p[..., 2] * 55 + p[..., 0] * 22), open_)
        collar = np.maximum(np.abs(cap(p, (0, -0.012, 0.49), (0, -0.022, 0.545), 0.066, 0.070)) - 0.006, np.maximum(p[..., 1] - 0.028, np.maximum(0.49 - p[..., 2], p[..., 2] - 0.548 + 0.3 * p[..., 1])))
        return [(skin, SKIN), (shirt, SHIRT), (collar, SHIRT)]
    return f


UPPER, FORE = 0.285, 0.255


def upper(woman):
    r = 0.80 if woman else 1.0

    def f(p):
        arm = soft(0.03, cap(p, (0, 0, 0), (0, UPPER, 0), 0.050 * r, 0.040 * r), ell(p, (0, 0.11, 0.010), (0.044 * r, 0.09, 0.046 * r)))
        if woman:
            return [(arm, SKIN)]
        sleeve = np.maximum(cap(p, (0, -0.01, 0), (0, UPPER, 0), 0.064, 0.056) + 0.002 * np.sin(p[..., 1] * 90), p[..., 1] - 0.185)
        return [(arm, SKIN), (sleeve, SHIRT)]
    return f


def fore(woman, hand):
    """hand: "fist" round the wheel, "open" with the fingers spread, "point"."""
    r = 0.80 if woman else 1.0
    e = FORE

    def f(p):
        arm = soft(0.02, cap(p, (0, 0, 0), (0, e, 0), 0.040 * r, 0.026 * r), ell(p, (0, 0.075, 0), (0.043 * r, 0.085, 0.041 * r)))
        parts = []
        if hand == "fist":
            parts = [ell(p, (0, e + 0.050, 0.004), (0.041, 0.043, 0.036)), cap(p, (-0.03, e + 0.078, -0.012), (0.03, e + 0.078, -0.012), 0.017)]
        else:
            q = 0.88 if woman else 1.0
            parts = [block(p, (0, e + 0.052 * q, 0), (0.038 * q, 0.044 * q, 0.014), 0.012)]
            for i in range(4):
                x = (-0.029 + 0.0193 * i) * q
                if hand == "open" or i == 0:
                    a = (x, e + 0.088 * q, 0)
                    b = (x * (2.0 if hand == "open" else 1.0), e + (0.088 + (0.078, 0.088, 0.083, 0.064)[i]) * q, 0.010 if hand == "open" else 0)
                    parts.append(cap(p, a, b, 0.0095 * q, 0.0078 * q))
                else:
                    parts.append(cap(p, (x, e + 0.092 * q, 0), (x, e + 0.075 * q, -0.030), 0.0105 * q))
            parts.append(cap(p, (-0.034 * q, e + 0.030, 0), (-0.072 * q, e + 0.082 * q, -0.004), 0.0115 * q, 0.009 * q))
        skin = soft(0.012, arm, *parts)
        ring = np.maximum(np.abs(cap(p, (0, e - 0.05, 0), (0, e, 0), 0.033 * r + 0.002)) - 0.004, np.abs(p[..., 1] - (e - 0.012)) - (0.007 if woman else 0.014))
        return [(skin, SKIN), (ring, RIM if woman else TRIM)]
    return f


def people():
    build("him", torso(False), (-0.30, -0.18, -0.13), (0.30, 0.18, 0.58), 0.011, 520)
    build("her", torso(True), (-0.26, -0.18, -0.13), (0.26, 0.18, 0.58), 0.011, 560)
    build("him_head", face(False), (-0.13, -0.16, -0.07), (0.13, 0.15, 0.31), 0.0052, 1050)
    build("her_head", face(True), (-0.13, -0.16, -0.07), (0.13, 0.15, 0.30), 0.0052, 950)
    build("him_upper", upper(False), (-0.09, -0.09, -0.09), (0.09, 0.36, 0.09), 0.008, 150)
    build("her_upper", upper(True), (-0.08, -0.08, -0.08), (0.08, 0.36, 0.08), 0.008, 130)
    build("him_fore", fore(False, "fist"), (-0.07, -0.06, -0.07), (0.07, 0.37, 0.07), 0.0065, 260)
    build("her_fore", fore(True, "open"), (-0.10, -0.06, -0.06), (0.08, 0.45, 0.06), 0.0050, 340)
    build("her_point", fore(True, "point"), (-0.10, -0.06, -0.06), (0.08, 0.45, 0.06), 0.0050, 320)

    # the steering wheel, facing +y
    def rim(p):
        ring = np.hypot(np.hypot(p[..., 0], p[..., 2]) - 0.180, p[..., 1]) - 0.015
        spokes = np.minimum(np.minimum(cap(p, (0, 0, 0), (0.175, 0, 0.02), 0.012), cap(p, (0, 0, 0), (-0.175, 0, 0.02), 0.012)), cap(p, (0, 0, 0), (0, 0, -0.175), 0.012))
        hub = ell(p, (0, 0, 0), (0.045, 0.022, 0.045))
        return [(ring, LEATHER), (spokes, RIM), (hub, TRIM)]
    build("wheel_s", rim, (-0.21, -0.04, -0.21), (0.21, 0.04, 0.21), 0.0075, 420)


# ---------------------------------------------------------------- the car


def carve(tris, *planes):
    """Cut away what lies inside all of the planes (functions, positive inside)."""
    keep, rest = [], tris
    for f in planes:
        inside = []
        for q, ns, k in rest:
            d = [f(p) for p in q]
            if min(d) >= 0:
                inside.append((q, ns, k)); continue
            if max(d) <= 0:
                keep.append((q, ns, k)); continue
            for sign, to in ((1, inside), (-1, keep)):
                P, N = [], []
                for i in range(3):
                    j = (i + 1) % 3
                    if d[i] * sign >= 0:
                        P.append(q[i]); N.append(ns[i])
                    if (d[i] > 0) != (d[j] > 0):
                        t = d[i] / (d[i] - d[j])
                        P.append(q[i].lerp(q[j], t)); N.append(ns[i].lerp(ns[j], t).normalized())
                for i in range(1, len(P) - 1):
                    to.append(([P[0], P[i], P[i + 1]], [N[0], N[i], N[i + 1]], k))
        rest = inside
    return keep


# heights of the car's shoulder along it (y of the model: its nose is at -2.4)
BELT = np.array([(-1.4, 0.872), (-1.1, 0.878), (-0.8, 0.902), (-0.5, 0.922), (-0.2, 0.936), (0.2, 0.950), (0.6, 0.960), (1.0, 0.966), (1.3, 0.978),
                 (1.45, 0.995), (1.56, 1.06), (1.7, 1.4)])
belt = lambda y: float(np.interp(y, BELT[:, 0], BELT[:, 1]))
END = -0.60          # where the windscreen is cut off
BACK = 0.44          # the end of the cockpit


def sheet(name, P, k, thick=0.0):
    """A grid of points as a smooth surface."""
    P = np.array(P)
    n, m = P.shape[:2]
    f = [(i * m + j, i * m + j + 1, (i + 1) * m + j + 1, (i + 1) * m + j) for i in range(n - 1) for j in range(m - 1)]
    me = bpy.data.meshes.new(name)
    me.from_pydata(P.reshape(-1, 3).tolist(), [], f)
    me.materials.append(bpy.data.materials.get(str(k)) or bpy.data.materials.new(str(k)))
    me.polygons.foreach_set("use_smooth", [True] * len(f))
    me.update()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def pad(name, c, h, k, r=0.04, tilt=0.0, taper=0.0, seg=4):
    """A cushion: a box with soft edges; tilt: leaning back; taper: narrower at the top."""
    bpy.ops.mesh.primitive_cube_add(size=2, location=c, rotation=(tilt, 0, 0))
    o = bpy.context.object
    o.name = name
    for v in o.data.vertices:
        s = 1 - taper * (v.co.z > 0)
        v.co = V((v.co.x * h[0] * s, v.co.y * h[1], v.co.z * h[2]))
    m = o.modifiers.new("b", "BEVEL"); m.width, m.segments = r, seg
    e = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = bpy.data.meshes.new_from_object(e)
    o.modifiers.clear(); o.data = me
    me.materials.clear(); me.materials.append(bpy.data.materials.get(str(k)) or bpy.data.materials.new(str(k)))
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    return o


def cockpit():
    """What the model does not have. In its own frame: nose to -y, her side is -x."""
    made = []
    xs = np.linspace(-1, 1, 33)
    # the deck behind the seats, a little crowned, down to the lights
    ys = np.linspace(BACK, 1.60, 17)
    deck = lambda x, y: float(np.interp(y, (0.44, 0.9, 1.3, 1.5, 1.60), (0.962, 0.976, 0.982, 0.975, 0.955))) + 0.030 * (1 - (x / 0.93) ** 2) - 0.030 * max(0, (abs(x) - 0.80) / 0.13) ** 2
    made.append(sheet("deck", [[(0.935 * x, y, deck(0.935 * x, y)) for x in xs] for y in ys], 0))
    # slats over the engine
    for i in range(7):
        y = 0.92 + i * 0.078
        w = 0.50 - 0.012 * i
        made.append(sheet("slat", [[(w * x, y + dy, deck(w * x, y + dy) + dz) for x in np.linspace(-1, 1, 9)] for dy, dz in ((0, 0.004), (0.004, 0.022), (0.050, 0.010), (0.056, 0.003))], TRIM))
    # the folded roof, under its cover
    c = []
    for a in np.linspace(0, math.pi, 11):
        c.append([(0.86 * x, 0.60 - 0.135 * math.cos(a) + 0.02 * x * x, deck(0.86 * x, 0.60) - 0.012 + (0.062 - 0.030 * x ** 6) * math.sin(a) + 0.004 * math.sin(a * 5) * math.sin(a)) for x in xs])
    made.append(sheet("roof", c, CLOTH))
    # the tub: walls, floor, bulkhead
    for s in (1, -1):
        made.append(pad("side", (s * 0.835, -0.40, 0.56), (0.035, 0.90, 0.36), DARK, 0.02, seg=1))
        made.append(sheet("sill", [[(s * x, y, belt(y) - 0.004 + dz) for x, dz in ((0.775, -0.05), (0.785, -0.008), (0.82, 0.008), (0.90, 0.006), (0.950, -0.002))] for y in np.linspace(-1.02, 0.46, 13)], LEATHER))
        made.append(pad("rest", (s * 0.775, -0.42, 0.72), (0.040, 0.30, 0.035), LEATHER, 0.025, seg=2))
    made.append(pad("floor", (0, -0.45, 0.17), (0.86, 1.05, 0.03), DARK, 0.01, seg=1))
    made.append(pad("bulkhead", (0, BACK + 0.02, 0.56), (0.86, 0.03, 0.39), DARK, 0.01, seg=1))
    made.append(sheet("edge", [[(0.90 * x, BACK - 0.03 + dy, deck(0.90 * x, BACK) + dz) for x in xs] for dy, dz in ((0, -0.10), (0.004, -0.004), (0.02, 0.010), (0.05, 0.004))], LEATHER))
    # dashboard, with a hood over his dials
    prof = ((-1.45, 0.80), (-1.15, 0.865), (-0.95, 0.880), (-0.88, 0.862), (-0.865, 0.80), (-0.90, 0.66), (-1.0, 0.52))
    made.append(sheet("dash", [[(0.84 * x, y + 0.05 * x * x * (y > -1.1), z) for x in xs] for y, z in prof], CARBON))
    made.append(sheet("trim", [[(0.84 * x, -0.858 + 0.05 * x * x, 0.80 + dz) for x in xs] for dz in (0.03, -0.03)], LEATHER))
    made.append(sheet("hood", [[(0.37 + 0.20 * math.cos(a) * r, y, 0.835 + 0.085 * math.sin(a) * r) for a in np.linspace(0, math.pi, 13)] for y, r in ((-1.05, 0.55), (-0.95, 0.95), (-0.84, 1.0), (-0.84, 0.88), (-0.90, 0.80))], TRIM))
    made.append(sheet("dials", [[(0.37 + 0.15 * x, -0.875, 0.838 + 0.062 * z) for x in (-1, 1)] for z in (0, 1)], 5))
    # tunnel and gear lever
    made.append(pad("tunnel", (0, -0.42, 0.34), (0.10, 0.62, 0.17), DARK, 0.05, seg=2))
    made.append(pad("lid", (0, -0.12, 0.525), (0.085, 0.24, 0.025), LEATHER, 0.02, seg=2))
    made.append(pad("lever", (0, -0.55, 0.60), (0.010, 0.010, 0.075), RIM, 0.004, seg=1))
    made.append(pad("knob", (0, -0.55, 0.685), (0.026, 0.026, 0.026), TRIM, 0.024, seg=3))
    # seats: her side and his
    for x in (0.38, -0.38):
        made.append(pad("cushion", (x, -0.17, 0.335), (0.215, 0.27, 0.085), LEATHER, 0.06, tilt=-0.12))
        for s in (1, -1):
            made.append(pad("bolster", (x + s * 0.205, -0.17, 0.385), (0.045, 0.26, 0.075), LEATHER, 0.04, tilt=-0.12, seg=3))
            made.append(pad("wing", (x + s * 0.205, 0.225, 0.68), (0.050, 0.075, 0.235), LEATHER, 0.045, tilt=-0.22, seg=3))
        made.append(pad("back", (x, 0.265, 0.665), (0.205, 0.060, 0.300), LEATHER, 0.055, tilt=-0.22, taper=0.10))
        made.append(pad("top", (x, 0.340, 0.955), (0.145, 0.045, 0.045), LEATHER, 0.040, tilt=-0.22, seg=3))
        # legs into the dark
        for s in (1, -1):
            made += limb([(x + s * 0.085, -0.02, 0.46), (x + s * 0.115, -0.44, 0.56), (x + s * 0.085, -0.92, 0.27)], (0.082, 0.062, 0.045), 20 if x > 0 else SKIN)
    # the frame along the cut windscreen
    return made


def limb(points, radii, k):
    made = []
    for (a, ra), (b, rb) in zip(list(zip(points, radii))[:-1], list(zip(points, radii))[1:]):
        a, b = V(a), V(b)
        q = (b - a).to_track_quat("Z", "Y")
        ring = lambda c, r: [tuple(c + q @ V((math.cos(t) * r, math.sin(t) * r, 0))) for t in np.linspace(0, 2 * math.pi, 11)]
        made.append(sheet("limb", [ring(a.lerp(b, f), ra + (rb - ra) * f) for f in (0, 0.33, 0.66, 1)], k))
    return made


def car():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=os.path.join(WORK, "assets", "car", "CarConcept.glb"))
    bpy.context.view_layer.update()
    carlib.kind, carlib.place = kind, place
    carlib.turn = lambda n: np.array([-n[0], -n[1], n[2]])
    GONE = ("RoofPanel", "Rearwindow", "WindowsRearSides", "DoorLWindow", "DoorRWindow", "Handle01", "InteriorRearHatch", "InteriorRearPanels", "InteriorMid", "Wiper")
    WHOLE = ("Mirror", "Taillights", "Turnsignals")         # not to be cut

    def budget(o, share=0.72):
        for k, v in BUDGET.items():
            if k in o.name:
                return max(8, int(v * share))
        return max(8, int(max(60, min(400, len(o.data.polygons) // 4)) * share))

    above = lambda p: p.z - belt(p.y) + 0.004
    behind = lambda p: p.y - END
    middle = lambda p: 0.945 - abs(p.x)
    body, skin, wheels = [], [], []
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    for o in meshes:
        if "Mesh_" in o.name or o.name.startswith("Wheel"):
            if "Mesh_" in o.name:
                wheels += [t for t in reduce(o, 90)]
            continue
        if any(w in o.name for w in GONE) or (any(w in o.name for w in SKIP) and o.name not in KEEP):
            continue
        t = reduce(o, budget(o))
        if not any(w in o.name for w in WHOLE):
            t = carve(t, above, behind, middle) if o.name.startswith("BodyRear") else carve(t, above, behind)
        body += t
        if o.name.startswith("Body") and not any(w in o.name for w in ("Mirror", "Handle", "Light", "light", "Gasket", "HoodUnder")):
            for q, ns, k in carve(reduce(o, max(24, budget(o, 0.10))), lambda p: p.z - belt(p.y) + 0.03, lambda p: p.y - END + 0.1):
                skin.append(([p - n * 0.022 for p, n in zip(q, ns)], ns, DARK))
    # black slats across the tail, a number plate between them, and round lamps
    from mathutils.bvhtree import BVHTree
    flat = [p for t in body for p in t[0]]
    tail = BVHTree.FromPolygons(flat, [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(len(body))])
    on = lambda x, z, out: (x, tail.ray_cast(V((x, 3.5, z)), V((0, -1, 0)))[0].y + out, z)
    back = []
    for i in range(5):
        z = 0.635 + 0.047 * i
        back.append(sheet("slats", [[on(0.80 * x, z + dz, out) for x in np.linspace(1, -1, 17)] for dz, out in ((-0.006, 0.002), (0.0, 0.022), (0.022, 0.020), (0.034, 0.002))], TRIM))
    back.append(sheet("slatback", [[on(0.83 * x, z, 0.004) for x in np.linspace(-1, 1, 17)] for z in np.linspace(0.615, 0.868, 5)], DARK))
    for x in (0.70, 0.52, -0.52, -0.70):
        for r, k, out in ((0.083, TRIM, 0.028), (0.068, 6 if abs(x) > 0.6 else 6, 0.034)):
            back.append(sheet("lamp", [[on(x, 0.742, out + 0.012)] * 15, [on(x + r * math.cos(a), 0.742 + r * math.sin(a), out) for a in np.linspace(0, 2 * math.pi, 15)]], k))
        back.append(sheet("ring", [[on(x + r * math.cos(a), 0.742 + r * math.sin(a), out) for a in np.linspace(0, 2 * math.pi, 15)] for r, out in ((0.070, 0.036), (0.077, 0.044), (0.086, 0.036), (0.088, 0.0))], RIM))
    back.append(sheet("plate", [[on(0.20 * x, z, 0.014) for x in np.linspace(1, -1, 5)] for z in (0.505, 0.590)], 13))
    # a frame along the windscreen's cut edge, where the glass is
    glass = [p for q, _, k in body if k == GLASS for p in q if abs(p.y - END) < 1e-4 and p.z > 0.95]
    edge = sorted({(round(p.x, 3), round(p.z, 4)) for p in glass})
    print("EDGE", len(edge), edge[:2], edge[-2:])
    ex = np.array([e[0] for e in edge]); ez = np.array([e[1] for e in edge])
    X = np.linspace(-0.865, 0.865, 31)
    fit = np.polyfit(ex, ez, 6)
    Z = np.polyval(fit, np.clip(X, ex.min(), ex.max()))
    # down to the shoulder at the sides
    for i in range(31):
        t = max(0.0, (abs(X[i]) - ex.max()) / (0.865 - ex.max() + 1e-6))
        Z[i] = Z[i] * (1 - t) + (belt(END) + 0.01) * t
    ring = [[(X[i], END + 0.004 + 0.016 * math.cos(a), Z[i] + 0.014 * math.sin(a)) for i in range(31)] for a in np.linspace(0, 2 * math.pi, 9)]
    extra = cockpit() + back + [sheet("frame", ring, CARBON)]
    bpy.context.view_layer.update()
    # their materials are numbers
    carlib.kind = lambda name: int(name.split(".")[0])
    for o in extra:
        n = len(o.data.polygons)
        most = 0.62 if o.name.startswith(("deck", "roof", "frame")) else 0.36 if n > 60 else 1       # of its triangles
        body += [t for t in (reduce(o, int(n * 2 * most)) if most < 1 else zip(*carlib.world_tris(o))) if (t[0][1] - t[0][0]).cross(t[0][2] - t[0][0]).length > 1e-9]
    body += skin
    print("CABRIO", len(body), "triangles")
    write("cabrio", body, ao(body, body + wheels, True))
    # what throws its shadow: the car, and the two of them roughly
    every = [[place(p) for p in t[0]] for t in body + wheels]
    for x, s in ((-0.38, 1.0), (0.38, 0.92)):
        for c, r in (((x, -0.17, 1.13), (0.085, 0.105, 0.13)), ((x, -0.13, 0.80), (0.21 * s, 0.11, 0.22))):
            bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, location=c, scale=r)
            o = bpy.context.object
            o.data.materials.append(bpy.data.materials.get("8") or bpy.data.materials.new("8"))
            bpy.context.view_layer.update()
            every += [[np.array(p) for p in t[0]] for t in zip(*carlib.world_tris(o))]
    every = np.array(every)
    np.savez_compressed(os.path.join(WORK, "baked", "cabrio_hull.npz"), t=every, dark=carlib.dark(every, 11.0), span=11.0)


if not only or "people" in only:
    people()
if not only or "car" in only:
    car()
