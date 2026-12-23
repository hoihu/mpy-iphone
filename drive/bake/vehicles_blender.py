"""blender -b -P vehicles_blender.py [-- NAME...]: the other traffic, built
here from a few curves each: how high the shoulder and the roof are along the
car, and how wide. No real make is copied; the lettering is made up. Writes,
per vehicle, NAME.npz, NAME_mid.npz, NAME_far.npz and NAME_hull.npz.

Game frame: x right, y forward, z up, origin on the ground under the middle.
Materials by number, as in car_blender.py, and 11 cargo skin, 12 lettering, 13 number plates."""
import math
import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import carlib
from carlib import WORK, ao, reduce, write

only = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
PAINT, TRIM, GLASS, TYRE, RIM, HEAD, TAIL, SIGNAL, DARK, SECOND, DISC, CARGO, LETTERS, PLATE = range(14)


def mat(k):
    m = bpy.data.materials.get(str(k))
    return m or bpy.data.materials.new(str(k))


def mesh(name, verts, faces, kinds):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    used = sorted(set(kinds))
    for k in used:
        me.materials.append(mat(k))
    me.polygons.foreach_set("material_index", [used.index(k) for k in kinds])
    me.update()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def smooth(o, angle=32):
    for p in o.data.polygons:
        p.use_smooth = True
    o.data.set_sharp_from_angle(angle=math.radians(angle))


def box(c, h, k, bevel=0.0, name="box"):
    """A box: middle, half sizes, material."""
    v = [(c[0] + sx * h[0], c[1] + sy * h[1], c[2] + sz * h[2]) for sz in (-1, 1) for sy in (-1, 1) for sx in (-1, 1)]
    f = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    o = mesh(name, v, f, [k] * 6)
    if bevel:
        m = o.modifiers.new("b", "BEVEL")
        m.width, m.segments = bevel, 2
        apply(o)
        smooth(o, 40)
    return o


def apply(o):
    e = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = bpy.data.meshes.new_from_object(e)
    o.modifiers.clear()
    o.data = me


def both(c, h, k, **a):
    return [box(c, h, k, **a), box((-c[0], c[1], c[2]), h, k, **a)]


def curve(points):
    """A smooth line through (y, value) points that does not overshoot."""
    p = sorted(points)
    x, v = np.array([q[0] for q in p], float), np.array([q[1] for q in p], float)
    d = np.diff(v) / np.diff(x)
    m = np.zeros(len(x))
    for i in range(1, len(x) - 1):
        if d[i - 1] * d[i] > 0:
            m[i] = 2 * d[i - 1] * d[i] / (d[i - 1] + d[i])
    m[0], m[-1] = d[0], d[-1]

    def f(t):
        t = np.clip(t, x[0], x[-1])
        i = np.clip(np.searchsorted(x, t, "right") - 1, 0, len(x) - 2)
        h = x[i + 1] - x[i]
        s = (t - x[i]) / h
        return ((2 * s ** 3 - 3 * s ** 2 + 1) * v[i] + (s ** 3 - 2 * s ** 2 + s) * h * m[i]
                + (-2 * s ** 3 + 3 * s ** 2) * v[i + 1] + (s ** 3 - s ** 2) * h * m[i + 1])
    return f


def body(hl, hw, top, belt, sill, roof, panes, screens, wheels, radius, step=0.085, round_=0.30, square=0.0):
    """A car's body. top, belt: height of roof and shoulder along y; roof: half
    width of the roof there; panes: (y0, y1) of side windows; screens: (y0,
    y1) where the slope between bonnet and roof is glass; square: 0 for a car,
    1 for the straight sides of a coach."""
    top, belt, roof = curve(top), curve(belt), curve(roof)
    ys = set(np.round(np.arange(-hl, hl + 0.001, step), 4)) | {-hl, hl}
    for a, b in panes + screens:
        ys |= {a, b}
    ys = np.array(sorted(ys))
    ys = ys[np.concatenate([[True], np.diff(ys) > 0.012])]
    V, F, K = [], [], []
    n = 12
    for y in ys:
        end = max(0.0, (abs(y) - (hl - round_)) / round_)
        w = hw * (1 - (0.13 - 0.07 * square) * end ** 2.4)
        zt, zb, wt = float(top(y)), float(belt(y)), min(float(roof(y)), w * 0.97)
        zb = min(zb, zt - 0.03)
        z0 = sill + 0.10 * end ** 2
        tuck = 0.86 + 0.10 * square
        house = zt - zb > 0.22
        a = np.array([w * (0.945 + 0.045 * square), zb]); b = np.array([wt, zt - (0.055 if house else 0.012)])
        c = [(w * tuck, z0), (w * 0.965, z0 + 0.09), (w, z0 + (zb - z0) * 0.45), (w * 0.992, zb - 0.09), tuple(a),
             tuple(a + (b - a) * 0.10), tuple(a + (b - a) * 0.88), tuple(b), (wt * 0.93, zt - (0.016 if house else 0.004)),
             (wt * 0.62, zt + 0.006), (wt * 0.30, zt + 0.012), (0.0, zt + 0.014)]
        V += [(x, y, z) for x, z in c] + [(-x, y, z) for x, z in c[:-1]]
    m = 2 * n - 1
    ring = list(range(n)) + [n + i for i in range(n - 2, -1, -1)]        # right sill .. roof .. left sill
    inside = lambda y, r: any(a - 0.004 <= y <= b + 0.004 for a, b in r)
    for i in range(len(ys) - 1):
        mid = (ys[i] + ys[i + 1]) / 2
        house = min(top(ys[i]) - belt(ys[i]), top(ys[i + 1]) - belt(ys[i + 1])) > 0.12
        for q in range(len(ring) - 1):
            s = min(q, len(ring) - 2 - q)
            k = PAINT
            if s == 0:
                k = TRIM
            elif s == 5 and house and inside(mid, panes):
                k = GLASS
            elif s in (4, 5, 6) and house and any(a < mid < b for a, b in [(min(p[0] for p in panes), max(p[1] for p in panes))]) and s == 5:
                k = TRIM                                                  # pillars between the panes
            elif s >= 8 and inside(mid, screens):
                k = GLASS
            a, b = i * m + ring[q], i * m + ring[q + 1]
            F.append((a, b, b + m, a + m)); K.append(k)
    F.append(tuple(reversed([r for r in ring]))); K.append(PAINT)
    e = (len(ys) - 1) * m
    F.append(tuple(e + r for r in ring)); K.append(PAINT)
    F += [(i * m + ring[-1], i * m + ring[0], (i + 1) * m + ring[0], (i + 1) * m + ring[-1])[::-1] for i in range(len(ys) - 1)]
    K += [DARK] * (len(ys) - 1)
    o = mesh("body", V, F, K)
    # wheel arches, cut out
    for y in wheels:
        for s in (1, -1):
            bpy.ops.mesh.primitive_cylinder_add(vertices=28, radius=radius * 1.17, depth=0.62, location=(s * hw, y, radius * 1.04), rotation=(0, math.pi / 2, 0))
            c = bpy.context.object
            c.data.materials.append(mat(DARK))
            d = o.modifiers.new("arch", "BOOLEAN")
            d.object, d.operation, d.solver = c, "DIFFERENCE", "EXACT"
            d.material_mode = "TRANSFER"
            apply(o)
            bpy.data.objects.remove(c)
    smooth(o)
    return o


def lights(hl, hw, zh, zt, wide=0.17, high=0.055, tall=False, grille=(0.5, 0.10, 0.50), rear_high=0.07):
    """Headlights, tail lights, grille (half width, half height, height), plates."""
    x = hw * 0.80 - wide * 0.55
    both((x, hl - 0.035, zh), (wide, 0.045, high), HEAD, bevel=0.02)
    if grille:
        box((0, hl - 0.012, grille[2]), (grille[0], 0.03, grille[1]), TRIM, bevel=0.015)
    if tall:
        both((hw * 0.82, -hl + 0.02, zt), (0.055, 0.03, 0.24), TAIL, bevel=0.012)
    else:
        both((x - 0.055, -hl + 0.045, zt), (wide, 0.048, rear_high), TAIL, bevel=0.02)
    both((x - 0.055 - wide * 0.55, -hl + 0.040, zt - 0.02), (wide * 0.22, 0.048, rear_high * 0.6), SIGNAL)
    box((0, -hl + 0.004, 0.62 if zt > 0.8 else 0.5), (0.26, 0.012, 0.055), PLATE)
    box((0, hl + 0.010, 0.40), (0.26, 0.010, 0.055), PLATE)


def mirrors(hw, y, z, h=0.07, k=PAINT):
    both((hw + 0.035, y, z), (0.105, 0.05, h), k, bevel=0.02)


def text(s, size, at, side, k=LETTERS):
    """Lettering on a side (1 right, -1 left, 0 back)."""
    c = bpy.data.curves.new("t", "FONT")
    c.body, c.size, c.align_x, c.align_y, c.resolution_u = s, size, "CENTER", "CENTER", 2
    o = bpy.data.objects.new("text", c)
    bpy.context.scene.collection.objects.link(o)
    o.location = at
    o.rotation_euler = (math.pi / 2, 0, math.pi / 2 * side)
    bpy.context.view_layer.update()
    me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    me.transform(o.matrix_world)
    bpy.data.objects.remove(o)
    me.materials.clear(); me.materials.append(mat(k))
    n = bpy.data.objects.new("text", me)
    bpy.context.scene.collection.objects.link(n)
    return n


def hatch():
    hl, hw = 2.02, 0.89
    body(hl, hw, [(2.02, 0.64), (1.92, 0.74), (1.30, 0.93), (0.98, 0.99), (0.22, 1.41), (-0.25, 1.47), (-1.15, 1.43), (-1.62, 1.33), (-1.90, 1.00), (-2.02, 0.72)],
         [(2.02, 0.58), (1.92, 0.67), (1.30, 0.83), (0.98, 0.90), (-0.3, 0.95), (-1.5, 1.00), (-1.88, 0.95), (-2.02, 0.68)], 0.20,
         [(2.02, 0.66), (1.0, 0.74), (0.22, 0.60), (-1.2, 0.58), (-1.7, 0.60), (-2.02, 0.70)],
         [(-0.28, 0.62), (-1.12, -0.36), (-1.55, -1.22)], [(0.26, 0.96), (-1.86, -1.62)], (1.27, -1.27), 0.315)
    lights(hl, hw, 0.68, 0.90, grille=(0.42, 0.07, 0.52), rear_high=0.10); mirrors(hw, 0.62, 0.98)


def wagon():
    hl, hw = 2.36, 0.92
    body(hl, hw, [(2.36, 0.62), (2.25, 0.72), (1.45, 0.90), (1.05, 0.96), (0.22, 1.40), (-0.35, 1.47), (-1.5, 1.44), (-2.02, 1.36), (-2.26, 1.00), (-2.36, 0.72)],
         [(2.36, 0.57), (2.25, 0.65), (1.45, 0.82), (1.05, 0.88), (-0.4, 0.93), (-2.0, 0.97), (-2.24, 0.93), (-2.36, 0.68)], 0.19,
         [(2.36, 0.70), (1.05, 0.77), (0.22, 0.61), (-1.6, 0.59), (-2.1, 0.62), (-2.36, 0.72)],
         [(-0.26, 0.66), (-1.12, -0.34), (-1.98, -1.22)], [(0.26, 1.02), (-2.24, -2.02)], (1.42, -1.42), 0.335)
    lights(hl, hw, 0.66, 0.88, grille=(0.40, 0.09, 0.52)); mirrors(hw, 0.68, 0.96)
    both((0.53, -0.80, 1.468), (0.018, 0.80, 0.022), TRIM)


def suv():
    hl, hw = 2.36, 0.97
    body(hl, hw, [(2.36, 0.82), (2.27, 0.96), (1.50, 1.10), (1.10, 1.15), (0.36, 1.62), (-0.2, 1.74), (-1.5, 1.72), (-2.05, 1.62), (-2.28, 1.15), (-2.36, 0.86)],
         [(2.36, 0.77), (2.27, 0.88), (1.50, 1.01), (1.10, 1.07), (-0.4, 1.12), (-2.0, 1.16), (-2.27, 1.08), (-2.36, 0.80)], 0.30,
         [(2.36, 0.76), (1.1, 0.82), (0.36, 0.67), (-1.6, 0.66), (-2.1, 0.68), (-2.36, 0.78)],
         [(-0.22, 0.74), (-1.10, -0.30), (-1.96, -1.20)], [(0.40, 1.07), (-2.26, -2.06)], (1.42, -1.42), 0.375)
    lights(hl, hw, 0.90, 1.08, high=0.05, grille=(0.44, 0.13, 0.76), rear_high=0.12); mirrors(hw, 0.76, 1.18, 0.09)
    both((0.60, -0.85, 1.742), (0.02, 0.85, 0.026), TRIM)
    for y in (1.42, -1.42):                                   # black cladding round the wheels
        both((hw + 0.004, y, 0.80), (0.012, 0.46, 0.035), TRIM, bevel=0.01)


def van():
    hl, hw = 2.85, 1.01
    body(hl, hw, [(2.85, 0.86), (2.76, 1.02), (2.25, 1.20), (2.02, 1.27), (1.16, 2.18), (0.80, 2.40), (0.2, 2.45), (-2.72, 2.44), (-2.80, 2.34), (-2.85, 2.20)],
         [(2.85, 0.80), (2.76, 0.93), (2.25, 1.10), (2.02, 1.17), (0.3, 1.24), (-2.85, 1.24)], 0.26,
         [(2.85, 0.78), (2.02, 0.86), (1.1, 0.80), (0.2, 0.84), (-2.85, 0.86)],
         [(0.42, 1.60)], [(1.12, 1.98)], (1.85, -1.75), 0.35, square=0.5)
    lights(hl, hw, 0.92, 1.12, tall=True, grille=(0.50, 0.10, 0.66)); mirrors(hw, 1.66, 1.42, 0.16, TRIM)
    both((0.42, -2.853, 1.75), (0.33, 0.008, 0.30), GLASS, bevel=0.01)
    both((hw - 0.002, -1.0, 1.10), (0.012, 1.35, 0.012), TRIM)
    for s in (1, -1):
        text("ROHR & SOHN", 0.34, (s * (hw * 0.955 + 0.018), -1.15, 1.62), s)
        text("SANITÄR", 0.20, (s * (hw * 0.965 + 0.022), -1.15, 1.34), s)


def pickup():
    hl, hw = 2.70, 0.96
    body(hl, hw, [(2.70, 0.86), (2.60, 1.02), (1.80, 1.14), (1.42, 1.19), (0.74, 1.66), (0.35, 1.80), (-0.42, 1.78), (-0.66, 1.62), (-0.80, 1.16), (-2.66, 1.13), (-2.70, 1.05)],
         [(2.70, 0.80), (2.60, 0.94), (1.80, 1.06), (1.42, 1.10), (0.0, 1.13), (-0.8, 1.11), (-2.66, 1.09), (-2.70, 1.00)], 0.34,
         [(2.70, 0.76), (1.42, 0.80), (0.74, 0.68), (-0.5, 0.67), (-0.8, 0.86), (-2.70, 0.88)],
         [(-0.02, 1.08), (-0.55, -0.12)], [(0.80, 1.38), (-0.79, -0.64)], (1.72, -1.62), 0.39)
    lights(hl, hw, 0.94, 0.92, high=0.06, tall=False, grille=(0.50, 0.14, 0.78), rear_high=0.13); mirrors(hw, 1.10, 1.22, 0.10, TRIM)
    box((0, -1.74, 1.165), (0.80, 0.86, 0.03), TRIM, bevel=0.01)           # a cover over the bed
    box((0, -2.74, 0.56), (0.86, 0.06, 0.07), RIM, bevel=0.02)


def cab(y0, y1, high, hw, floor, z_glass):
    """A lorry's cab between y0 and y1: flat face, big screen."""
    hl = (y1 - y0) / 2
    o = body(hl, hw, [(hl, high * 0.62), (hl - 0.05, high * 0.80), (hl - 0.22, high * 0.97), (hl - 0.45, high), (-hl, high)],
             [(hl, z_glass), (-hl, z_glass)], floor, [(hl, hw * 0.93), (-hl, hw * 0.94)],
             [(-0.05, hl - 0.28)], [], (), 0.5, step=0.12, round_=0.25, square=0.9)
    o.data.transform(__import__("mathutils").Matrix.Translation((0, y0 + hl, 0)))
    w = high - z_glass
    box((0, y1 - 0.045, z_glass + w * 0.40), (hw * 0.86, 0.05, w * 0.27), GLASS, bevel=0.03)
    box((0, y1 - 0.01, z_glass - 0.42), (hw * 0.62, 0.035, 0.24), TRIM, bevel=0.02)
    for i in range(4):
        box((0, y1 + 0.028, z_glass - 0.58 + i * 0.11), (hw * 0.60, 0.008, 0.016), RIM)
    both((hw * 0.80, y1 - 0.02, floor + 0.32), (0.19, 0.045, 0.085), HEAD, bevel=0.02)
    box((0, y1 + 0.01, floor + 0.10), (hw * 0.97, 0.05, 0.13), TRIM, bevel=0.03)
    both((hw + 0.16, y1 - 0.16, z_glass + 0.42), (0.09, 0.07, 0.24), TRIM, bevel=0.02)
    both((hw + 0.02, y0 + hl - 0.1, z_glass - 0.50), (0.03, 0.30, 0.02), RIM)


def chassis(y0, y1, hw):
    both((0.42, (y0 + y1) / 2, 0.86), (0.05, (y1 - y0) / 2, 0.13), TRIM)


def cargo(y0, y1, z0, z1, hw):
    m, h = (y0 + y1) / 2, (y1 - y0) / 2
    box((0, m, (z0 + z1) / 2), (hw, h, (z1 - z0) / 2), CARGO, bevel=0.035)
    both((hw + 0.004, m, z0 + 0.05), (0.012, h, 0.05), RIM)
    both((hw + 0.004, m, z1 - 0.04), (0.012, h, 0.04), RIM)
    for x in (-0.45, 0.45):                                                 # the doors behind
        for d in (-0.22, 0.22):
            box((x * hw * 1.05 + d, y0 - 0.014, (z0 + z1) / 2), (0.018, 0.018, (z1 - z0) / 2 - 0.12), RIM)
    box((0, y0 - 0.006, (z0 + z1) / 2), (0.012, 0.01, (z1 - z0) / 2 - 0.05), TRIM)
    box((0, y0 + 0.02, z0 - 0.20), (hw * 0.98, 0.04, 0.09), TRIM)
    both((hw * 0.78, y0 - 0.03, z0 - 0.20), (0.20, 0.03, 0.065), TAIL, bevel=0.01)
    both((hw * 0.50, y0 - 0.03, z0 - 0.20), (0.07, 0.03, 0.055), SIGNAL)
    box((0, y0 - 0.025, z0 - 0.20), (0.26, 0.01, 0.06), PLATE)
    box((0, y0 + 0.10, 0.55), (hw * 0.95, 0.04, 0.06), RIM)                 # keeps cars from going under


def guards(ys, hw, r, k=TRIM):
    for y in ys:
        for a in range(-3, 4):                                              # arched, in pieces
            t = a * 0.33
            both((hw * 0.80, y + math.sin(t) * (r + 0.09), r + math.cos(t) * (r + 0.09)), (0.23, 0.10, 0.018), k)


def truck():
    hw = 1.25
    cab(2.35, 4.30, 2.86, 1.18, 0.52, 1.72)
    chassis(-4.2, 2.6, hw)
    cargo(-4.30, 2.22, 1.08, 3.52, hw)
    guards((-2.05,), hw, 0.48)
    both((1.0, 0.35, 0.72), (0.22, 0.55, 0.24), RIM, bevel=0.06)
    both((1.12, -0.55, 0.62), (0.02, 0.30, 0.10), TRIM)
    for s in (1, -1):
        text("ALPKÄSE", 0.86, (s * (hw + 0.012), -1.05, 2.45), s)
        text("direkt vom Berg", 0.34, (s * (hw + 0.012), -1.05, 1.72), s)
    text("ALPKÄSE", 0.44, (0, -4.345, 2.75), 0)


def tractor():
    cab(0.75, 2.95, 3.55, 1.24, 0.52, 1.86)
    chassis(-2.85, 1.0, 1.2)
    guards((-1.50, -2.30), 1.25, 0.50)
    both((1.0, -0.20, 0.70), (0.23, 0.50, 0.27), RIM, bevel=0.07)
    box((0, -1.75, 1.10), (0.42, 0.45, 0.05), TRIM)
    both((0.42, 0.58, 2.4), (0.05, 0.05, 1.05), RIM, bevel=0.02)            # exhausts
    both((0.98, -2.90, 0.90), (0.18, 0.03, 0.06), TAIL)
    for x in (-0.6, -0.2, 0.2, 0.6):
        box((x, 2.55, 3.60), (0.06, 0.04, 0.035), SIGNAL)


def trailer():
    hw = 1.27
    cargo(-6.30, 6.30, 1.18, 3.95, hw)
    chassis(-6.0, 5.0, hw)
    guards((-1.40, -2.70, -4.00), hw, 0.50)
    both((hw * 0.97, 1.4, 0.82), (0.02, 1.75, 0.26), CARGO, bevel=0.01)     # side skirts
    both((0.75, 3.55, 0.62), (0.06, 0.06, 0.52), TRIM)
    for s in (1, -1):
        text("BERGFRACHT", 1.35, (s * (hw + 0.012), 0.2, 2.72), s)
        text("Tal - Pass - Meer", 0.46, (s * (hw + 0.012), 0.2, 1.72), s)
    text("BERGFRACHT", 0.36, (0, -6.345, 3.15), 0)
    text("überholen? gern.", 0.20, (0, -6.345, 2.70), 0)


def coach():
    hl, hw = 5.80, 1.27
    body(hl, hw, [(5.80, 1.10), (5.72, 1.75), (5.50, 2.9), (5.22, 3.36), (4.8, 3.46), (-5.55, 3.46), (-5.74, 3.30), (-5.80, 3.05)],
         [(5.80, 0.95), (5.6, 1.62), (5.2, 1.72), (-5.80, 1.72)], 0.34, [(5.80, 1.12), (5.2, 1.14), (-5.80, 1.14)],
         [(3.95, 5.02), (2.55, 3.88), (1.15, 2.48), (-0.25, 1.08), (-1.65, -0.32), (-3.05, -1.72), (-4.45, -3.12), (-5.50, -4.52)],
         [(5.16, 5.76)], (3.10, -2.90), 0.50, step=0.16, round_=0.30, square=1.0)
    lights(hl, hw, 0.92, 1.30, wide=0.22, high=0.10, tall=True, grille=None)
    box((0, -5.80, 2.65), (0.95, 0.02, 0.42), GLASS, bevel=0.03)
    both((hw + 0.20, 5.55, 2.55), (0.10, 0.08, 0.28), TRIM, bevel=0.03)
    box((0, -1.0, 3.55), (0.75, 1.3, 0.10), TRIM, bevel=0.05)
    for s in (1, -1):
        text("GIPFELREISEN", 0.52, (s * (hw + 0.012), 0.2, 1.22), s)


def wheel_truck():
    """A lorry's wheel, twice as wide behind; the axle along x."""
    n, r, w = 24, 0.50, 0.15
    ring = [(w * 0.86, 0.30, RIM), (w, 0.33, TYRE), (w, r - 0.045, TYRE), (w * 0.86, r, TYRE), (-w * 0.86, r, TYRE), (-w, r - 0.045, TYRE), (-w, 0.30, TYRE)]
    V, F, K = [], [], []
    for x, q, _ in ring:
        V += [(x, math.cos(2 * math.pi * i / n) * q, math.sin(2 * math.pi * i / n) * q) for i in range(n)]
    for j in range(len(ring) - 1):
        for i in range(n):
            a, b = j * n + i, j * n + (i + 1) % n
            F.append((a, a + n, b + n, b)); K.append(ring[j + 1][2] if j else RIM)
    o = mesh("tyre", V, F, K)
    # a dished steel rim with ten holes, and the hub
    V, F, K = [], [], []
    prof = [(0.12, 0.30), (0.03, 0.24), (0.05, 0.15), (0.13, 0.12), (0.14, 0.0)]
    for x, q in prof[:-1]:
        V += [(x, math.cos(2 * math.pi * i / 20) * q, math.sin(2 * math.pi * i / 20) * q) for i in range(20)]
    V.append((prof[-1][0], 0, 0))
    for j in range(3):
        for i in range(20):
            a, b = j * 20 + i, j * 20 + (i + 1) % 20
            F.append((a, b, b + 20, a + 20)[::-1]); K.append(TRIM if j == 1 and i % 2 else RIM)
    for i in range(20):
        F.append((60 + i, 60 + (i + 1) % 20, 80)[::-1]); K.append(RIM)
    d = mesh("disc", V, F, K)
    for q in (o, d):
        smooth(q, 40)


SPAN = {"hatch": 12, "wagon": 12, "suv": 14, "van": 18, "pickup": 14, "truck": 26, "coach": 28, "tractor": 24, "trailer": 34}
AXLES = {"hatch": (0.315, 0.77, (1.27, -1.27)), "wagon": (0.335, 0.80, (1.42, -1.42)), "suv": (0.375, 0.83, (1.42, -1.42)), "van": (0.35, 0.87, (1.85, -1.75)),
         "pickup": (0.39, 0.82, (1.72, -1.62)), "truck": (0.48, 1.02, (2.95, -2.05)), "coach": (0.50, 1.05, (3.10, -2.90)),
         "tractor": (0.50, 1.02, (1.60, -1.50, -2.30)), "trailer": (0.50, 1.02, (-1.40, -2.70, -4.00))}


def plain_wheel(x, y, r, big):
    """A wheel for the middle distance: a drum with a bright disc."""
    n, w = 14, (0.15 if big else 0.10) if y > 0 or not big else 0.28
    s = 1 if x > 0 else -1
    V, F, K = [], [], []
    for d, q in ((-w, r), (w, r), (w, r * 0.62), (w * 0.8, r * 0.55)):
        V += [(x + s * d, y + math.cos(2 * math.pi * i / n) * q, r + math.sin(2 * math.pi * i / n) * q) for i in range(n)]
    for j, k in ((0, TYRE), (1, TYRE), (2, RIM)):
        for i in range(n):
            a, b = j * n + i, j * n + (i + 1) % n
            f = (a, b, b + n, a + n)
            F.append(f if s > 0 else f[::-1]); K.append(k)
    f = tuple(3 * n + i for i in range(n))
    F.append(f if s > 0 else f[::-1]); K.append(RIM if big else DISC)
    o = mesh("wheel", V, F, K)
    smooth(o, 50)


for name, build in (("hatch", hatch), ("wagon", wagon), ("suv", suv), ("van", van), ("pickup", pickup), ("truck", truck),
                    ("coach", coach), ("tractor", tractor), ("trailer", trailer), ("wheel_t", wheel_truck)):
    if only and name not in only:
        continue
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build()
    parts = [o for o in bpy.context.scene.collection.objects if o.type == "MESH"]
    count = {o.name: len(o.data.polygons) for o in parts}
    tris = []
    for o in parts:
        tris += [t for t in zip(*carlib.world_tris(o))]
    tris = [(q, n, k) for q, n, k in tris if (q[1] - q[0]).cross(q[2] - q[0]).length > 1e-8]
    # which way is out? a closed body tells by its volume; single pieces are checked too
    if name == "wheel_t":
        write(name, tris, ao(tris, tris, False, 48))
        continue
    r, track, axles = AXLES[name]
    big = r > 0.45
    for y in axles:
        for s in (1, -1):
            plain_wheel(s * track, y, r, big)
    drums = [o for o in bpy.context.scene.collection.objects if o.type == "MESH" and o.name.startswith("wheel")]
    wt = []
    for o in drums:
        wt += [t for t in zip(*carlib.world_tris(o))]
    write(name, tris, ao(tris, tris + wt, True, 72))
    for far, share in (("mid", 0.30), ("far", 0.07)):
        less = []
        for o in parts:
            if far == "far" and (o.name.startswith("text") and name not in ("trailer", "truck")):
                continue
            n = count[o.name]
            if o.name.startswith("box") and far == "far" and max(o.dimensions) < 0.6 and not any(m.name.startswith(("5", "6")) for m in o.data.materials):
                continue
            less += reduce(o, max(12, int(n * 2 * (share if not o.name.startswith("text") else share * 1.2))))
        for o in drums:
            less += reduce(o, 60 if far == "mid" else 20)
        write(name + "_" + far, less, ao(less, less, True, 48))
    every = np.array([[tuple(p) for p in t[0]] for t in tris + wt])
    np.savez_compressed(os.path.join(WORK, "baked", name + "_hull.npz"), t=every, dark=carlib.dark(every, SPAN[name]), span=float(SPAN[name]))
    print("BUILT", name, [round(float(v), 2) for v in every.reshape(-1, 3).min(0)], [round(float(v), 2) for v in every.reshape(-1, 3).max(0)], flush=True)
