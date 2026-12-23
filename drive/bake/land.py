"""The land: hills, cliffs and coast grown around the track, worn down by rain
(droplet erosion), then cut and filled for the road. Writes land.npz: the
height every CELL metres, how far the road is, and the wide land beyond."""
import cv2
import numpy as np
from numba import njit, prange
from scipy.ndimage import distance_transform_edt, gaussian_filter, map_coordinates, zoom

from common import BAKED, CELL, HALF, SIZE, os, track

rng = np.random.default_rng(7)
N = int(SIZE / CELL) + 1


def noise(n, cells, rng):
    """Smooth noise, n x n samples over `cells` lattice cells, about -1..1."""
    g = rng.standard_normal((cells + 4, cells + 4))
    t = np.linspace(1, cells + 1, n)
    return map_coordinates(g, np.meshgrid(t, t, indexing="ij"), order=3) * 0.8


def fbm(n, cells, octaves, rng, gain=0.5, ridged=False):
    out = np.zeros((n, n))
    amp, tot = 1.0, 0.0
    for _ in range(octaves):
        v = noise(n, cells, rng)
        if ridged:
            v = 1 - 2 * np.abs(np.tanh(v * 1.3))
            v = v * (0.6 + 0.4 * np.clip(out + 0.5, 0, 1.3))
        out += amp * v
        tot += amp
        amp *= gain
        cells = min(cells * 2, n // 2)
    return out / tot


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


@njit(parallel=True, cache=True)
def road_field(N, cell, px, py, pz):
    """For every grid point: distance to the track, the height there, and the
    lowest cutting and highest embankment any part of the track asks for."""
    dist = np.empty((N, N)); near = np.empty((N, N)); hi = np.empty((N, N)); lo = np.empty((N, N))
    idx = np.empty((N, N), np.int32)
    for i in prange(N):
        for j in range(N):
            x, y = j * cell, i * cell
            bd, bi, h, l = 1e18, 0, 1e18, -1e18
            for k in range(px.size):
                d2 = (px[k] - x) ** 2 + (py[k] - y) ** 2
                if d2 < bd:
                    bd, bi = d2, k
                if d2 < 40000.0:
                    d = max(0.0, np.sqrt(d2) - (HALF + 2.6))
                    h = min(h, pz[k] + d * 1.15 + 0.004 * d * d)
                    l = max(l, pz[k] - d * 0.62 - 0.004 * d * d)
            dist[i, j] = np.sqrt(bd); near[i, j] = pz[bi]; hi[i, j] = h; lo[i, j] = l; idx[i, j] = bi
    return dist, near, hi, lo, idx


@njit(cache=True)
def erode(h, mask, drops, seed):
    """Water drops run downhill, take soil where they are fast and leave it
    where they slow down."""
    np.random.seed(seed)
    n = h.shape[0]
    for _ in range(drops):
        x, y = np.random.random() * (n - 3) + 1, np.random.random() * (n - 3) + 1
        dx = dy = 0.0
        speed, water, soil = 1.0, 1.0, 0.0
        for _ in range(70):
            i, j = int(y), int(x)
            u, v = x - j, y - i
            a, b, c, d = h[i, j], h[i, j + 1], h[i + 1, j], h[i + 1, j + 1]
            gx = (b - a) * (1 - v) + (d - c) * v
            gy = (c - a) * (1 - u) + (d - b) * u
            z = a * (1 - u) * (1 - v) + b * u * (1 - v) + c * (1 - u) * v + d * u * v
            dx = dx * 0.08 - gx * 0.92
            dy = dy * 0.08 - gy * 0.92
            l = np.sqrt(dx * dx + dy * dy)
            if l < 1e-6 or z < 0.5:
                break
            dx /= l; dy /= l
            x += dx; y += dy
            if x < 1 or y < 1 or x > n - 3 or y > n - 3:
                break
            i2, j2 = int(y), int(x)
            u2, v2 = x - j2, y - i2
            z2 = (h[i2, j2] * (1 - u2) + h[i2, j2 + 1] * u2) * (1 - v2) + \
                 (h[i2 + 1, j2] * (1 - u2) + h[i2 + 1, j2 + 1] * u2) * v2
            dz = z2 - z
            cap = max(-dz, 0.03) * speed * water * 3.0
            if soil > cap or dz > 0:
                t = min(dz, soil) if dz > 0 else (soil - cap) * 0.3
                soil -= t
            else:
                t = -min((cap - soil) * 0.25, -dz) * mask[i, j]
                soil -= t
            h[i, j] += t * (1 - u) * (1 - v); h[i, j + 1] += t * u * (1 - v)
            h[i + 1, j] += t * (1 - u) * v; h[i + 1, j + 1] += t * u * v
            speed = np.sqrt(max(speed * speed - dz * 0.8, 0.01))
            water *= 0.985


@njit(parallel=True, cache=True)
def road_fine(h, coarse, cell, px, py, pz, hd, bank, half):
    """The land near the road once more, every `cell` metres: `h` (as nature
    made it) cut and filled, following the road's bank and not a grid."""
    N, n = h.shape[0], px.size
    out = h.copy()
    for i in prange(N):
        for j in range(N):
            if coarse[i, j] > 44:
                continue
            x, y = (j + 0.5) * cell, (i + 0.5) * cell
            bd, bi, up, lo = 1e18, 0, 1e18, -1e18
            for k in range(n):
                d2 = (px[k] - x) ** 2 + (py[k] - y) ** 2
                if d2 < bd:
                    bd, bi = d2, k
                if d2 < 10000.0:
                    d = max(0.0, np.sqrt(d2) - (HALF + 2.6))
                    up = min(up, pz[k] + d * 1.15 + 0.004 * d * d)
                    lo = max(lo, pz[k] - d * 0.62 - 0.004 * d * d)
            # onto the line between samples, for a smooth height and offset
            c, s = np.cos(hd[bi]), np.sin(hd[bi])
            along = (x - px[bi]) * c + (y - py[bi]) * s
            o = -(x - px[bi]) * s + (y - py[bi]) * c
            q = (bi + (1 if along > 0 else -1)) % n
            f = min(abs(along) / 2.0, 1.0)
            z = pz[bi] * (1 - f) + pz[q] * f
            z += o * np.sin(bank[bi] * (1 - f) + bank[q] * f) * (1 - min(max((abs(o) - 8) / 10, 0.0), 1.0))
            v = min(max(h[i, j], lo), up) if up > lo else h[i, j]
            t = min(max((abs(o) - (HALF + 2.0)) / 2.9, 0.0), 1.0)
            t = t * t * (3 - 2 * t)
            out[i, j] = z * (1 - t) + v * t
    return out


def coast(x):
    """Where the shore runs: y of the waterline, south of the coast road."""
    return (560 + 26 * np.sin(x / 210.0) + 17 * np.sin(x / 93.0 + 1) + 8 * np.sin(x / 41.0 + 2)
            - 150 * smooth(2300, 3072, x) - 120 * (1 - smooth(-300, 420, x)))


def spread(dist_mask, z, sigmas):
    """Heights known along the road, carried smoothly over the whole map."""
    num = np.zeros_like(z); den = np.zeros_like(z)
    for s, w in sigmas:
        num += w * gaussian_filter(np.where(dist_mask, z, 0), s, mode="nearest")
        den += w * gaussian_filter(dist_mask.astype(float), s, mode="nearest")
    return num / np.maximum(den, 1e-12)


def main():
    T = track()
    print("track %.0f m, z %.0f..%.0f, tightest radius %.0f m, steepest %.1f%%" % (
        T["length"], T["z"].min(), T["z"].max(), 1 / np.abs(T["curv"]).max(),
        100 * np.abs(np.gradient(T["z"]) / 2).max()))
    dist, near, hi, lo, idx = road_field(N, CELL, T["x"], T["y"], T["z"])
    g = np.arange(N) * CELL
    X, Y = np.meshgrid(g, g)

    base = spread(dist < 4, near, ((6, 1.0), (20, 1e-2), (60, 1e-4), (180, 1e-6), (400, 1e-9)))
    far = smooth(8, 230, dist)
    inland = smooth(-40, 500, Y - coast(X))
    # inside the lap the hills stay low: the high road looks out over the sea
    ring = np.zeros((N, N), np.uint8)
    cv2.fillPoly(ring, [np.stack([T["x"], T["y"]], 1).__truediv__(CELL).round().astype(np.int32)], 1)
    far = far * (1 - 0.62 * gaussian_filter(ring.astype(float), 14) * smooth(1000, 1700, Y))
    ridge = fbm(N, 5, 8, rng, 0.52, ridged=True)
    hills = fbm(N, 9, 8, rng, 0.5)
    north = smooth(700, 2900, Y)
    h = base + far * inland * (34 + 150 * (ridge + 0.35) * (0.5 + 1.1 * north) + 48 * hills + 95 * north)
    h += smooth(9, 70, dist) * (13 * fbm(N, 40, 6, rng, 0.55) + 4.5)
    # the shore: a cliff, then a sea bed
    c = Y - coast(X)
    cl = 9 + 6 * noise(N, 24, rng)
    shore = np.where(c > 0, np.minimum(h, cl * 0.4 + c * (0.42 + 0.25 * noise(N, 30, rng)) + 3 * noise(N, 90, rng)),
                     np.maximum(-24, c * 0.35 - 1.5 + 2.2 * noise(N, 60, rng)))
    h = np.where(c < 75, shore + (h - shore) * smooth(30, 75, c), h)
    # a few rocks standing in the sea
    rocks = noise(N, 60, rng)
    h = np.where((c < -12) & (c > -120) & (rocks > 1.05), (rocks - 1.05) * 26 - 1, h)
    print("eroding")
    mask = 0.15 + 0.85 * smooth(8, 60, dist)
    h = np.ascontiguousarray(h)
    erode(h, mask, 700000, 3)
    h = gaussian_filter(h, 0.55)
    nature = h.copy()
    # cut and fill for the road
    ok = hi > lo
    h = np.where(ok, np.clip(h, lo, hi), h)
    flat = smooth(HALF + 2.0, HALF + 4.9, dist)
    h = near * (1 - flat) + h * flat - 0.42 * (1 - smooth(HALF + 1.0, HALF + 3.4, dist))
    print("land %.0f..%.0f m" % (h.min(), h.max()))

    # the same every 0.75 m, for light, colours and the slopes beside the road
    M4 = 4096
    fine = (np.arange(M4) + 0.5) * SIZE / M4 / CELL
    FY, FX = np.meshgrid(fine, fine, indexing="ij")
    big = lambda f, o: map_coordinates(f.astype(np.float32), [FY, FX], order=o, mode="nearest").astype(np.float32)
    dist4 = big(dist, 1)
    h4 = big(h, 3)
    k4 = smooth(30, 42, dist4)
    h4 = road_fine(big(nature, 3), dist4, SIZE / M4, T["x"], T["y"], T["z"], T["head"], T["bank"], HALF) * (1 - k4) + h4 * k4
    np.save(os.path.join(BAKED, "fine.npy"), h4.astype(np.float32))

    # the wide land: SIZE * 5 across, every 96 m, joined to the map's edge
    M = 161
    wide = 96.0
    o = SIZE / 2 - wide * (M - 1) / 2
    gx = o + np.arange(M) * wide
    WX, WY = np.meshgrid(gx, gx)
    cx, cy = np.clip(WX, 0, SIZE), np.clip(WY, 0, SIZE)
    edge = map_coordinates(gaussian_filter(h, 8), [cy.ravel() / CELL, cx.ravel() / CELL], order=1).reshape(M, M)
    out = np.hypot(WX - cx, WY - cy)
    r2 = np.random.default_rng(21)
    mount = fbm(M, 9, 6, r2, 0.55, ridged=True)
    land2 = edge + smooth(0, 1400, out) * (90 + 520 * np.clip(mount + 0.45, 0, 2) * smooth(-600, 3500, WY - coast(cx) + 200))
    sea2 = np.maximum(-40, (WY - coast(WX)) * 0.25)
    w2 = smooth(-150, 250, WY - coast(cx) + 220 * noise(M, 14, r2))
    wideh = np.where(out > 0, sea2 * (1 - w2) + land2 * w2, edge - 14.0)
    np.savez_compressed(os.path.join(BAKED, "land.npz"), h=h.astype(np.float32), dist=dist.astype(np.float32),
                        idx=idx, wide=wideh.astype(np.float32), wide_o=o, wide_cell=wide)

    # a look at it
    gy, gx2 = np.gradient(h, CELL)
    sh = np.clip(0.55 - 0.5 * (gx2 * 0.8 - gy * 0.4), 0, 1)
    col = np.where(h[..., None] < 0, np.array([150, 110, 50.0]), np.array([90, 150, 120.0])) * sh[..., None]
    steep = smooth(0.7, 1.1, np.hypot(gx2, gy))[..., None]
    col = col * (1 - steep) + np.array([150, 155, 160.0]) * sh[..., None] * steep
    col[dist < HALF] = (40, 40, 220)
    cv2.imwrite(os.path.join(BAKED, "land_preview.png"), col[::-1].clip(0, 255).astype(np.uint8))


if __name__ == "__main__":
    main()
