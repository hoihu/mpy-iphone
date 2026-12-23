"""What stands along the road: guard rails where the land falls away, marker
posts, chevrons in tight bends, gantries at the checkpoints, and a gallery (a
roof on pillars) where the low sun comes in from the side. roadside.npz:
vertices (position, normal, colour, shine), triangles, and which of them
belong to each CHUNK metres of track. roadside.json: rails, gates, gallery."""
import json

import numpy as np
from scipy.ndimage import map_coordinates

from common import BAKED, CELL, DS, HALF, os, sun, track

CHUNK = 64.0
T = track()
n = T["n"]
L = np.load(os.path.join(BAKED, "land.npz"))
S = sun()
tx, ty = np.cos(T["head"]), np.sin(T["head"])
nx, ny = -ty, tx                          # to the left


def land(x, y):
    return map_coordinates(L["h"], [np.asarray(y) / CELL, np.asarray(x) / CELL], order=1, mode="nearest")


P = np.load(os.path.join(BAKED, "plants.npz"))


def pick_gallery():
    """A stretch of 110 m, nearly straight, with the sun across it, the hill on
    the other side, and little road above that the shadows would miss."""
    m = int(110 / DS)
    best = None
    lat = (S[0] * nx + S[1] * ny) / np.hypot(S[0], S[1])
    for side in (1, -1):                    # the open side: where the sun is
        for i in range(0, n, 2):
            k = np.arange(i, i + m) % n
            if np.abs(T["curv"][k]).max() > 1 / 95 or (lat[k] * side).min() < 0.42:
                continue
            hill = land(T["x"][k] - nx[k] * side * 16, T["y"][k] - ny[k] * side * 16) - T["z"][k]
            drop = land(T["x"][k] + nx[k] * side * 16, T["y"][k] + ny[k] * side * 16) - T["z"][k]
            lit = 0
            for q in k[::8]:                 # is the sun up over the hills there?
                t = 2.5 * 1.12 ** np.arange(56)
                g = land(T["x"][q] + S[0] * t, T["y"][q] + S[1] * t)
                lit += (T["z"][q] + 0.6 + S[2] * t > g).all()
            if lit < len(k[::8]) - 1:
                continue
            wood = 0
            for q in k[::5]:                 # and do trees leave it to the road?
                e = (P["x"] - T["x"][q] - S[0] * 22, P["y"] - T["y"][q] - S[1] * 22)
                wood += ((np.hypot(*e) < 20) & (P["species"] < 7)).sum()
            score = -0.5 * wood + np.clip(hill.mean(), -3, 9) - np.clip(drop.mean(), -9, 9)
            if best is None or score > best[0]:
                best = (score, i, side)
    return best


V, F, C = [], [], []                      # vertices, triangles, station of each triangle


def vert(p, nr, col, shine=0.0):
    V.append((*p, *nr, *col, shine))
    return len(V) - 1


def quad(p, col, at, shine=0.0, two=False):
    p = [np.asarray(q, float) for q in p]
    nr = np.cross(p[1] - p[0], p[2] - p[0])
    nr /= np.linalg.norm(nr) + 1e-9
    for s in ((1, -1) if two else (1,)):
        i = [vert(q, nr * s, col, shine) for q in p]
        for t in ((0, 1, 2), (0, 2, 3)):
            t = t if s > 0 else t[::-1]
            F.append([i[e] for e in t]); C.append(at)


def box(c, ax, ay, az, col, at, shine=0.0, bottom=False):
    """A box: middle c and three half axes."""
    c, ax, ay, az = (np.asarray(v, float) for v in (c, ax, ay, az))
    faces = [(ax, ay, az), (-ax, -ay, az), (ay, -ax, az), (-ay, ax, az), (az, ax, ay)] + ([(-az, ay, ax)] if bottom else [])
    for f, u, v in faces:
        quad([c + f - u - v, c + f + u - v, c + f + u + v, c + f - u + v], col, at, shine)


def frame(i):
    i = int(i) % n
    b = T["bank"][i]
    p = np.array([T["x"][i], T["y"][i], T["z"][i]])
    l = np.array([nx[i] * np.cos(b), ny[i] * np.cos(b), np.sin(b)])
    return p, np.array([tx[i], ty[i], 0.0]), l


UP = np.array([0, 0, 1.0])
STEEL, WHITE, BLACK, RED = (0.36, 0.37, 0.38), (0.72, 0.72, 0.70), (0.02, 0.02, 0.02), (0.55, 0.02, 0.015)
CONC = (0.34, 0.325, 0.30)

g = pick_gallery()
gal = None
if g:
    gal = dict(start=int(g[1]), count=int(110 / DS), side=int(g[2]))
    print("gallery at %.0f m, open to the %s, score %.1f" % (g[1] * DS, "left" if g[2] > 0 else "right", g[0]))
in_gal = np.zeros(n, bool)
if gal:
    in_gal[(gal["start"] + np.arange(-2, gal["count"] + 2)) % n] = True

# guard rails
off = HALF + 0.95
rail = np.zeros((2, n), bool)
for q, side in enumerate((1, -1)):
    drop = np.min([land(T["x"] + nx * side * o, T["y"] + ny * side * o) for o in (11.5, 14.5, 18.5)], 0) - T["z"]
    far = np.min([land(T["x"] + nx * side * o, T["y"] + ny * side * o) for o in (24, 32)], 0) - T["z"]
    want = (drop < -1.3) | (far < -4.5)
    want |= (T["curv"] * side < -1 / 90)            # the outside of tight bends
    w = np.convolve(np.concatenate([want[-12:], want, want[:12]]).astype(float), np.ones(25) / 25, "valid")
    rail[q] = (w > 0.35) & ~in_gal
prof = [(0.00, 0.80), (0.075, 0.74), (0.075, 0.68), (0.0, 0.63), (0.075, 0.57), (0.075, 0.51), (0.0, 0.45)]
for q, side in enumerate((1, -1)):
    for i in range(0, n, 2):
        if not rail[q, i]:
            continue
        a, b = frame(i), frame(i + 2)
        ends = []
        for p, t, l in (a, b):
            ends.append([p + l * side * (off - d) + UP * z for d, z in prof])
        for k in range(len(prof) - 1):
            p = [ends[0][k], ends[1][k], ends[1][k + 1], ends[0][k + 1]]
            quad(p if side > 0 else p[::-1], STEEL, i, 0.6)
        quad([ends[0][0] + a[2] * side * 0.02, ends[1][0] + b[2] * side * 0.02, ends[1][6] + b[2] * side * 0.02,
              ends[0][6] + a[2] * side * 0.02][:: -1 if side > 0 else 1], tuple(c * 0.7 for c in STEEL), i, 0.3)
        p, t, l = a
        box(p + l * side * (off + 0.09) + UP * 0.30, t * 0.03, l * 0.06, UP * 0.48, tuple(c * 0.8 for c in STEEL), i, 0.3)

# marker posts where there is no rail
for q, side in enumerate((1, -1)):
    for i in range(0, n, 12):
        if rail[q, i] or in_gal[i]:
            continue
        p, t, l = frame(i)
        c = p + l * side * (HALF + 0.75)
        box(c + UP * 0.38, t * 0.02, l * 0.055, UP * 0.42, WHITE, i, 0.2)
        box(c + UP * 0.92, t * 0.021, l * 0.056, UP * 0.12, BLACK, i, 0.2)
        quad([c - t * 0.024 + l * s + UP * z for s, z in ((0.035, 0.86), (-0.035, 0.86), (-0.035, 0.98), (0.035, 0.98))],
             (0.9, 0.35, 0.05) if side < 0 else (0.85, 0.85, 0.85), i, 0.9)

# chevrons outside tight bends
k = np.abs(T["curv"])
i = 0
while i < n:
    if k[i] > 1 / 72 and not in_gal[i]:
        side = -1 if T["curv"][i] > 0 else 1
        p, t, l = frame(i)
        c = p + l * side * (off + 0.75)
        f = -t * 0.80 - l * side * 0.60         # it faces whoever comes
        r = np.cross(UP, f)
        s0 = 1 if np.dot(r, t) * 1 > 0 else -1
        box(c + UP * 0.6 - f * 0.05, r * 0.03, f * 0.03, UP * 0.75, STEEL, i, 0.4)
        quad([c + r * u * 0.62 + UP * (1.45 + v * 0.5) for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))], RED, i, 0.35, True)
        turn = 1 if np.dot(r, t * 0.2 - l * side) > 0 else -1
        for e in (-0.42, 0.02):
            m = c + f * 0.012 + UP * 1.45
            for v in (1, -1):
                q4 = [m + r * turn * (e + a) + UP * b * v for a, b in ((0.0, 0.42), (0.24, 0.42), (0.42, 0.0), (0.18, 0.0))]
                nr = np.cross(q4[1] - q4[0], q4[2] - q4[0])
                quad(q4 if np.dot(nr, f) > 0 else q4[::-1], WHITE, i, 0.35)
        i += int(9 / DS) + 1
    else:
        i += 1

# gantries: the start, and seven checkpoints
gates = []
for q in range(8):
    i = int(n * q / 8 + 40 / DS) % n
    while in_gal[(i + np.arange(-20, 20)) % n].any():
        i = (i + 10) % n
    gates.append(i)
    p, t, l = frame(i)
    dark = (0.045, 0.047, 0.05)
    w = HALF + 1.7
    for side in (1, -1):
        for a in (-0.28, 0.28):
            for b in (-0.28, 0.28):
                box(p + l * side * (w + a) + t * b + UP * 2.9, l * 0.045, t * 0.045, UP * 3.5, dark, i, 0.5)
        for z in np.arange(0.4, 6.2, 0.7):
            box(p + l * side * w + UP * z - t * 0.28, l * 0.28, t * 0.02, UP * 0.02, dark, i, 0.5)
            box(p + l * side * w + UP * z + t * 0.28, l * 0.28, t * 0.02, UP * 0.02, dark, i, 0.5)
    for z in (5.55, 6.45):
        for b in (-0.28, 0.28):
            box(p + UP * z + t * b, l * (w + 0.3), t * 0.045, UP * 0.045, dark, i, 0.5, True)
    face = (0.62, 0.62, 0.62) if q == 0 else (0.02, 0.10, 0.32)
    quad([p - t * 0.36 + l * a * (HALF + 0.6) + UP * (6.0 + b * 0.62) for a, b in ((1, -1), (-1, -1), (-1, 1), (1, 1))], face, i, 0.3)
    if q == 0:
        sq = 0.31
        for a in range(-16, 16):
            for b in range(4):
                if (a + b) % 2:
                    o = [(a, b), (a + 1, b), (a + 1, b + 1), (a, b + 1)]
                    quad([p - t * 0.375 - l * u * sq + UP * (5.38 + v * sq) for u, v in o], BLACK, i, 0.3)
    else:
        for a in range(-7, 8):
            for v in (1, -1):
                q4 = [p - t * 0.375 + l * (-a * 0.62 - 0.1) + UP * 6.0 + UP * v * z - l * e for e, z in ((0, 0.4), (0.2, 0.4), (0.42, 0), (0.22, 0))]
                nr = np.cross(q4[1] - q4[0], q4[2] - q4[0])
                quad(q4 if np.dot(nr, -t) > 0 else q4[::-1], (0.62, 0.62, 0.62), i, 0.3)

# the gallery
if gal:
    side = gal["side"]
    wall, open_, top = HALF + 1.3, HALF + 1.5, 5.6
    idx = gal["start"] + np.arange(gal["count"] + 1)
    for a, b in zip(idx[:-1:2], idx[2::2]):
        A, B = frame(a), frame(b)
        P = lambda f, o, z: f[0] + f[2] * side * o + UP * z
        i = a % n
        for o, z0, z1, flip in ((-wall, -0.3, top, 0),):
            q4 = [P(A, o, z0), P(B, o, z0), P(B, o, z1), P(A, o, z1)]
            quad(q4 if side > 0 else q4[::-1], CONC, i)
        q4 = [P(A, -wall, top), P(B, -wall, top), P(B, open_ + 0.5, top - 0.35), P(A, open_ + 0.5, top - 0.35)]
        quad(q4 if side > 0 else q4[::-1], CONC, i)                                      # ceiling
        q4 = [P(A, -wall - 3.0, top + 1.5), P(A, open_ + 0.7, top + 0.45), P(B, open_ + 0.7, top + 0.45), P(B, -wall - 3.0, top + 1.5)]
        quad(q4 if side > 0 else q4[::-1], (0.10, 0.11, 0.05), i)                        # grass on the roof
        q4 = [P(A, open_ + 0.7, top - 0.45), P(B, open_ + 0.7, top - 0.45), P(B, open_ + 0.7, top + 0.5), P(A, open_ + 0.7, top + 0.5)]
        quad(q4 if side < 0 else q4[::-1], CONC, i)
        q4 = [P(A, open_ + 0.5, top - 0.45), P(B, open_ + 0.5, top - 0.45), P(B, open_ + 0.7, top - 0.45), P(A, open_ + 0.7, top - 0.45)]
        quad(q4 if side > 0 else q4[::-1], CONC, i)
        # a low wall between the pillars
        for o in (open_ - 0.12, open_ + 0.12):
            q4 = [P(A, o, -0.6), P(B, o, -0.6), P(B, o, 0.75), P(A, o, 0.75)]
            quad(q4 if (side > 0) == (o > open_) else q4[::-1], CONC, i)
        q4 = [P(A, open_ - 0.12, 0.75), P(B, open_ - 0.12, 0.75), P(B, open_ + 0.12, 0.75), P(A, open_ + 0.12, 0.75)]
        quad(q4 if side < 0 else q4[::-1], CONC, i)
    for a in idx[::3]:
        p, t, l = frame(a)
        box(p + l * side * open_ + UP * (top / 2 - 0.4), t * 0.45, l * 0.30, UP * (top / 2 + 0.3), CONC, a % n)
    for a in (idx[0], idx[-1]):                    # its faces
        p, t, l = frame(a)
        s = -1 if a == idx[0] else 1
        q4 = [p + l * side * o + UP * z for o, z in ((-wall - 3.5, top), (open_ + 0.7, top - 0.45), (open_ + 0.7, top + 0.55), (-wall - 3.5, top + 1.7))]
        nr = np.cross(q4[1] - q4[0], q4[2] - q4[0])
        quad(q4 if np.dot(nr, t * s) > 0 else q4[::-1], CONC, a % n)
        q4 = [p + l * side * o + UP * z for o, z in ((-wall - 3.5, -1), (-wall, -1), (-wall, top + 0.1), (-wall - 3.5, top + 0.1))]
        nr = np.cross(q4[1] - q4[0], q4[2] - q4[0])
        quad(q4 if np.dot(nr, t * s) > 0 else q4[::-1], CONC, a % n)

V, F, C = np.array(V, np.float32), np.array(F, np.int32), np.array(C)
ch = (C * DS // CHUNK).astype(int)
o = np.argsort(ch, kind="stable")
F, ch = F[o], ch[o]
m = int(np.ceil(n * DS / CHUNK))
first = np.searchsorted(ch, np.arange(m + 1))
np.savez_compressed(os.path.join(BAKED, "roadside.npz"), v=V, f=F, first=first)
json.dump(dict(gates=gates, gallery=gal), open(os.path.join(BAKED, "roadside.json"), "w"))
np.save(os.path.join(BAKED, "rails.npy"), rail)
print("%d vertices, %d triangles, busiest chunk %d; rails %.0f%% left %.0f%% right; gates %s" % (
    len(V), len(F), np.diff(first).max(), 100 * rail[0].mean(), 100 * rail[1].mean(), gates))
