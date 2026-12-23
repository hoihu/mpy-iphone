"""The light that never changes, worked out once: how much sun every 0.75 m of
ground gets (its slope, the hills in the way with a soft edge, the shadow of
every tree) and how much of the sky it sees. light.png: R = sqrt(sun), G = sky."""
import json

import cv2
import numpy as np
from numba import njit, prange
from scipy.ndimage import gaussian_filter, map_coordinates

from common import BAKED, CELL, HALF, SIZE, exr, os, sun, track
from land import noise, smooth
from species import SPECIES

M = 4096
PX = SIZE / M
L = np.load(os.path.join(BAKED, "land.npz"))
T = track()
c = (np.arange(M) + 0.5) * PX
Yc, Xc = np.meshgrid(c, c, indexing="ij")
print("heights")
h = np.load(os.path.join(BAKED, "fine.npy"))
d = map_coordinates(L["dist"], [Yc / CELL, Xc / CELL], order=1, mode="nearest").astype(np.float32)
gy, gx = np.gradient(h, PX)
steep = np.hypot(gx, gy)
r = np.random.default_rng(3)
rough = (noise(M, 420, r) + 0.6 * noise(M, 900, r) + 0.4 * noise(M, 1700, r)).astype(np.float32)
h += rough * (0.10 + 0.55 * smooth(0.55, 1.0, steep)) * smooth(7, 13, d)

# the road itself, with its bank, lies on top of the land
@njit(parallel=True, cache=True)
def lay(h, d, px, py, pz, hd, bank, PX, M, half):
    for i in prange(M):
        for j in range(M):
            if d[i, j] < half + 1.6:
                x, y = (j + 0.5) * PX, (i + 0.5) * PX
                b, k = 1e18, 0
                for q in range(px.size):
                    v = (px[q] - x) ** 2 + (py[q] - y) ** 2
                    if v < b:
                        b, k = v, q
                l = -(x - px[k]) * np.sin(hd[k]) + (y - py[k]) * np.cos(hd[k])
                h[i, j] = pz[k] + l * np.sin(bank[k])


lay(h, d, T["x"], T["y"], T["z"], T["head"], T["bank"], PX, M, HALF)
S = sun()


@njit(parallel=True, cache=True)
def shadow(h, PX, sx, sy, tan, width):
    """Sun, 0..1, through the gap between a ray to it and the hills."""
    M = h.shape[0]
    out = np.ones((M, M), np.float32)
    for i in prange(M):
        for j in range(M):
            z0 = h[i, j] + 0.12
            t, v = 1.2, 1.0
            while t < 1800.0:
                x, y = j + sx * t / PX, i + sy * t / PX
                a, b = int(y), int(x)
                if a < 0 or b < 0 or a >= M - 1 or b >= M - 1:
                    break
                fu, fv = x - b, y - a
                g = (h[a, b] * (1 - fu) + h[a, b + 1] * fu) * (1 - fv) + (h[a + 1, b] * (1 - fu) + h[a + 1, b + 1] * fu) * fv
                gap = (z0 + t * tan - g) / (t * width) + 0.5
                if gap < v:
                    v = gap
                    if v <= 0:
                        v = 0.0
                        break
                t += max(0.5, t * 0.018)
            out[i, j] = v
    return out


@njit(parallel=True, cache=True)
def sky(h, PX, step):
    """Share of the sky seen (cosine weighted, 16 directions of horizon)."""
    M = h.shape[0]
    n = M // step
    out = np.empty((n, n), np.float32)
    for i in prange(n):
        for j in range(n):
            ci, cj = i * step + step // 2, j * step + step // 2
            z0 = h[ci, cj] + 0.05
            tot = 0.0
            for q in range(16):
                a = (q + 0.5) / 16 * 2 * np.pi
                dx, dy = np.cos(a), np.sin(a)
                hor, t = 0.0, 1.5
                while t < 240.0:
                    x, y = int(cj + dx * t / PX), int(ci + dy * t / PX)
                    if x < 0 or y < 0 or x >= M or y >= M:
                        break
                    hor = max(hor, (h[y, x] - z0) / t)
                    t *= 1.35
                tot += 1 - hor * hor / (1 + hor * hor)
            out[i, j] = tot / 16
    return out


print("sun")
hz = np.hypot(S[0], S[1])
vis = shadow(h, PX, S[0] / hz, S[1] / hz, S[2] / hz, 0.014)
print("sky")
ao = cv2.resize(sky(h, PX, 2), (M, M), interpolation=cv2.INTER_LINEAR)

print("trees")
P = np.load(os.path.join(BAKED, "plants.npz"))
v = int(round((np.degrees(np.arctan2(S[1], S[0])) % 360) / 45)) % 8     # the side the sun sees
masks, meta = [], []
for name, _, _, _, w, hh, views, metres in SPECIES:
    a = exr(os.path.join(BAKED, "foliage", "%s_%d.exr" % (name, v % views)))[..., 3]
    ppm = max(w, hh) / (metres * max(1, w / hh))
    a = cv2.GaussianBlur(a, (0, 0), 0.22 * ppm)[::-1]          # row 0 at the ground
    masks.append(cv2.resize(a, (64, 128), interpolation=cv2.INTER_AREA))
    meta.append((w / ppm, hh / ppm))
masks = np.array(masks, np.float32)
meta = np.array(meta)


@njit(cache=True)
def tree_shadows(vis, ao, h, PX, tx, ty, tz, ts, tk, masks, meta, ux, uy, tan):
    M = h.shape[0]
    for q in range(tx.size):
        w, hh = meta[tk[q], 0] * ts[q], meta[tk[q], 1] * ts[q]
        reach = min(hh / tan * 1.6, 170.0)
        x0, y0 = tx[q], ty[q]
        ex, ey = x0 - ux * reach, y0 - uy * reach
        a0, a1 = int((min(y0, ey) - w) / PX), int((max(y0, ey) + w) / PX) + 1
        b0, b1 = int((min(x0, ex) - w) / PX), int((max(x0, ex) + w) / PX) + 1
        for i in range(max(a0, 0), min(a1, M)):
            for j in range(max(b0, 0), min(b1, M)):
                dx, dy = (j + 0.5) * PX - x0, (i + 0.5) * PX - y0
                r2 = (dx * dx + dy * dy) / (w * w * 0.16)
                if r2 < 4:
                    ao[i, j] *= 1 - 0.38 * np.exp(-r2)
                s = -(dx * ux + dy * uy)
                if s < -0.3 or s > reach:
                    continue
                l = (-dx * uy + dy * ux) / w + 0.5
                z = (h[i, j] + s * tan - tz[q]) / hh
                if l <= 0 or l >= 1 or z < 0 or z >= 1:
                    continue
                fx, fy = l * 63, z * 127
                a, b = int(fy), int(fx)
                u, t = fx - b, fy - a
                m = masks[tk[q]]
                al = (m[a, b] * (1 - u) + m[a, min(b + 1, 63)] * u) * (1 - t) + \
                     (m[min(a + 1, 127), b] * (1 - u) + m[min(a + 1, 127), min(b + 1, 63)] * u) * t
                vis[i, j] *= 1 - 0.93 * al


tree_shadows(vis, ao, h, PX, P["x"], P["y"], P["z"], P["scale"], P["species"], masks, meta,
             S[0] / hz, S[1] / hz, S[2] / hz)
G_ = json.load(open(os.path.join(BAKED, "roadside.json")))["gallery"]


def gallery(vis, ao):
    """Under the gallery's roof: sun only between the pillars, in stripes, and
    sky only through the open side. (Its measures are roadside.py's.)"""
    side, wall, open_, top = G_["side"], HALF + 1.3, HALF + 1.5, 5.6
    k = np.arange(G_["start"] - 8, G_["start"] + G_["count"] + 9) % T["n"]
    x, y = T["x"][k], T["y"][k]
    j0, j1 = int((x.min() - 30) / PX), int((x.max() + 30) / PX)
    i0, i1 = int((y.min() - 30) / PX), int((y.max() + 30) / PX)
    q = 4
    X, Y = np.meshgrid(j0 * PX + (np.arange((j1 - j0) * q) + 0.5) * PX / q, i0 * PX + (np.arange((i1 - i0) * q) + 0.5) * PX / q)
    d2 = np.full(X.shape, 1e9); near = np.zeros(X.shape, int)
    for m in range(k.size):
        e = (X - x[m]) ** 2 + (Y - y[m]) ** 2
        near = np.where(e < d2, m, near); d2 = np.minimum(d2, e)
    a = k[near]
    c, s = np.cos(T["head"][a]), np.sin(T["head"][a])
    dx, dy = X - T["x"][a], Y - T["y"][a]
    o = side * (-dx * s + dy * c)                                # across, towards the open side
    along = (near - 8) * 2.0 + dx * c + dy * s
    long = G_["count"] * 2.0
    under = (o > -wall) & (o < open_ + 0.4) & (along > 0) & (along < long)
    la, lb = side * (-S[0] * s + S[1] * c), S[0] * c + S[1] * s
    t = np.maximum(open_ - o, 0) / np.maximum(la, 0.05)
    z, at = t * S[2], along + lb * t
    open_there = smooth(0.70, 0.85, z) * (1 - smooth(top - 0.55, top - 0.35, z))
    post = np.abs((at + 3) % 6 - 3)
    open_there *= np.where((at > -0.5) & (at < long + 0.5), smooth(0.40, 0.55, post), 1)
    v = np.where(under, open_there, 1.0)
    g = np.where(under, 0.16 + 0.42 * smooth(-wall, open_, o) ** 1.5, 1.0)
    shrink = lambda f: f.reshape(i1 - i0, q, j1 - j0, q).mean((1, 3))
    vis[i0:i1, j0:j1] *= shrink(v).astype(np.float32)
    ao[i0:i1, j0:j1] *= shrink(g).astype(np.float32)


if G_:
    gallery(vis, ao)
gy, gx = np.gradient(cv2.GaussianBlur(h, (0, 0), 0.7), PX)
nl = np.clip((S[2] - gx * S[0] - gy * S[1]) / np.sqrt(1 + gx * gx + gy * gy), 0, 1)
nz = 1 / np.sqrt(1 + gx * gx + gy * gy)
R = np.sqrt(cv2.GaussianBlur(nl * vis, (0, 0), 0.6))
G = np.clip(ao * (0.35 + 0.65 * nz), 0, 1)
im = np.zeros((M, M, 3), np.uint8)
im[..., 2] = (R * 255 + 0.5).astype(np.uint8)
im[..., 1] = (G * 255 + 0.5).astype(np.uint8)
cv2.imwrite(os.path.join(BAKED, "light.png"), im)
np.save(os.path.join(BAKED, "rough.npy"), cv2.resize(rough, (2048, 2048), interpolation=cv2.INTER_AREA))
print("road: sun %.2f, sky %.2f on average" % ((R[d < HALF] ** 2).mean(), G[d < HALF].mean()))
