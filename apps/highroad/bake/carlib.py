"""What the vehicle scripts share, inside Blender: reading parts as shaded
triangles, making them lighter, their ambient occlusion, and writing them for
the game (position, normal, occlusion, material)."""
import os

import bmesh
import bpy
import mathutils
import numpy as np
from mathutils.bvhtree import BVHTree

WORK = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "build", "drive")
kind = lambda name: int(name.split(".")[0]) if name[:1].isdigit() else 1      # a material's number in the game
place = lambda p: np.array(p)                       # from Blender's frame to the game's
turn = lambda n: np.array(n)


def world_tris(o):
    """Triangles of a part in world space with their corner normals."""
    m = o.matrix_world
    nm = m.to_3x3().inverted().transposed()
    me = o.data
    me.calc_loop_triangles()
    cn = me.corner_normals
    P, N, K = [], [], []
    flip = m.determinant() < 0
    for t in me.loop_triangles:
        q = [m @ me.vertices[v].co for v in t.vertices]
        n = [(nm @ cn[l].vector).normalized() for l in t.loops]
        if flip:
            q.reverse(); n.reverse()
        P.append(q); N.append(n)
        K.append(kind(me.materials[t.material_index].name) if me.materials else 1)
    return P, N, K


def reduce(o, budget):
    """The part with about `budget` triangles, its corners shaded as the full part is."""
    P0, N0, K0 = world_tris(o)
    flat = [p for t in P0 for p in t]
    full = BVHTree.FromPolygons(flat, [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(len(P0))])
    o.data = o.data.copy()
    bpy.context.view_layer.objects.active = o
    n = len(P0)
    if n > budget:
        bm = bmesh.new(); bm.from_mesh(o.data)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
        bm.to_mesh(o.data); bm.free()
        d = o.modifiers.new("d", "DECIMATE")
        d.ratio = budget / n
        e = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
        o.data = bpy.data.meshes.new_from_object(e)
        o.modifiers.clear()
    P, N, K = world_tris(o)
    out = []
    for q, nn, k in zip(P, N, K):
        fn = (q[1] - q[0]).cross(q[2] - q[0])
        if fn.length < 1e-9:
            continue
        fn.normalize()
        mid = (q[0] + q[1] + q[2]) / 3
        ns = []
        for c in range(3):
            at = q[c].lerp(mid, 0.08)
            best = None
            for co, _, i, dist in full.find_nearest_range(at, 0.03) or []:
                a, b, c2 = P0[i]
                f0 = (b - a).cross(c2 - a)
                if f0.length < 1e-12 or f0.normalized().dot(fn) < 0.6:
                    continue
                if best is None or dist < best[0]:
                    best = (dist, i, co)
            if best:
                i, co = best[1], best[2]
                w = mathutils.geometry.barycentric_transform(co, *P0[i], *[mathutils.Vector(e) for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1))])
                v = sum((N0[i][e] * max(0.0, w[e]) for e in range(3)), mathutils.Vector())
                ns.append(v.normalized() if v.length > 1e-6 else fn)
            else:
                ns.append(fn)
        out.append((q, ns, k))
    return out


def ao(tris, blockers, ground, rays=96):
    """How much of the hemisphere over every corner is open."""
    flat = [p for t in blockers for p in t[0]]
    bvh = BVHTree.FromPolygons(flat, [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(len(blockers))])
    rng = np.random.default_rng(1)
    u, v = (np.arange(rays) + 0.5) / rays, rng.random(rays)
    z, a = np.sqrt(1 - u), np.arange(rays) * 2.39996
    R = [mathutils.Vector((np.sqrt(uu) * np.cos(aa), np.sqrt(uu) * np.sin(aa), zz)) for uu, aa, zz in zip(u, a, z)]
    done, out = {}, []
    for q, ns, k in tris:
        r = []
        for p, n in zip(q, ns):
            key = tuple(round(c, 3) for c in p) + tuple(round(c, 1) for c in n)
            if key not in done:
                rot = n.to_track_quat("Z", "Y").to_matrix()
                hit = 0.0
                for d in R:
                    w = rot @ d
                    if bvh.ray_cast(p + n * 0.012, w, 1.6)[0] is not None:
                        hit += 1
                    elif ground and w.z < 0:
                        hit += 0.55 * min(1.0, -w.z * 0.6 / max(p.z, 0.05))
                done[key] = 1 - hit / rays
            r.append(done[key])
        out.append(r)
    return out


def weld(tris, occ):
    """Corners that meet with nearly the same normal share it (and the light):
    fewer vertices, and no seams in what the paint mirrors."""
    groups = {}
    for i, (q, ns, k) in enumerate(tris):
        for c in range(3):
            key = tuple(int(round(v * 2500)) for v in q[c]) + (k,)
            g = groups.setdefault(key, [])
            for e in g:
                if (e[0] / e[2]).dot(ns[c]) > 0.88:
                    e[0] += ns[c]; e[1] += occ[i][c]; e[2] += 1; e[3].append((i, c))
                    break
            else:
                g.append([ns[c].copy(), occ[i][c], 1, [(i, c)]])
    for g in groups.values():
        for n, o, k, at in g:
            n = n.normalized()
            for i, c in at:
                tris[i][1][c] = n
                occ[i][c] = o / k


def write(name, tris, occ, centre=None):
    """Corners with equal position, normal and light are one vertex; triangles in order of material."""
    weld(tris, occ)
    seen, V, F = {}, [], []
    order = sorted(range(len(tris)), key=lambda i: tris[i][2])
    for i in order:
        q, ns, k = tris[i]
        f = []
        for p, n, o in zip(q, ns, occ[i]):
            P = place(p) if centre is None else place(p) - centre
            m = turn(n)
            key = (tuple(np.round(P, 3)), tuple(np.round(m, 2)), round(o, 2), k)
            if key not in seen:
                seen[key] = len(V)
                V.append([*P, *m, o, k])
            f.append(seen[key])
        if len(set(f)) == 3:
            F.append(f + [k])
    V, F = np.array(V, np.float32), np.array(F, np.int32)
    np.savez_compressed(os.path.join(WORK, "baked", name + ".npz"), v=V, f=F)
    print("WROTE", name, len(V), "vertices", len(F), "triangles", dict(zip(*np.unique(F[:, 3], return_counts=True))))


def dark(tris, span, size=64, rays=40):
    """How much of the sky a car hides from every place of a square under it."""
    flat = [mathutils.Vector(p) for t in tris for p in t]
    bvh = BVHTree.FromPolygons(flat, [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(len(tris))])
    out = np.zeros((size, size), np.float32)
    for i in range(size):
        for j in range(size):
            p = mathutils.Vector(((j + 0.5) / size * span - span / 2, (i + 0.5) / size * span - span / 2, 0.01))
            n = 0
            for q in range(rays):
                u, a = (q + 0.5) / rays, q * 2.39996 + i * 0.7 + j * 1.3
                d = mathutils.Vector((np.sqrt(u) * np.cos(a), np.sqrt(u) * np.sin(a), np.sqrt(1 - u)))
                n += bvh.ray_cast(p, d, 14.0)[0] is not None
            out[i, j] = n / rays
    return out
