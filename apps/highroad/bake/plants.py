"""Where things grow: plants.npz (x, y, z, scale, species of every tree and
bush), and grass.npz (tufts along the roadside, in order along the track)."""
import numpy as np
from scipy.ndimage import map_coordinates
from scipy.spatial import cKDTree

from common import BAKED, CELL, DS, HALF, SIZE, os, track
from land import noise, smooth
from species import SPECIES

rng = np.random.default_rng(11)
L = np.load(os.path.join(BAKED, "land.npz"))
h, dist = L["h"].astype(float), L["dist"]
fine = np.load(os.path.join(BAKED, "fine.npy"))
N = h.shape[0]
gy, gx = np.gradient(h, CELL)
steep = np.hypot(gx, gy)
IDX = {s[0]: i for i, s in enumerate(SPECIES)}


def at(f, x, y, order=1):
    return map_coordinates(f, [np.asarray(y) / CELL, np.asarray(x) / CELL], order=order, mode="nearest")


def jitter(cell, keep):
    n = int(SIZE / cell)
    i, j = np.meshgrid(np.arange(n), np.arange(n), indexing="ij")
    x = (j + rng.random(i.shape)) * cell
    y = (i + rng.random(i.shape)) * cell
    x, y = x.ravel(), y.ravel()
    k = rng.random(x.size) < keep(x, y)
    return x[k], y[k]


r = np.random.default_rng(5)
patch = noise(N, 26, r) + 0.6 * noise(N, 60, r)
kind = noise(N, 9, r) + 0.4 * noise(N, 40, r)


def tree_keep(x, y):
    d, z, s = at(dist, x, y), at(h, x, y), at(steep, x, y)
    p = smooth(-0.35, 0.9, at(patch, x, y)) * 0.95 + 0.05
    p *= (d > HALF + 6.2) * (z > 5) * (1 - smooth(0.75, 1.1, s)) * (1 - smooth(300, 420, z))
    return p * (0.10 + 0.90 * (1 - smooth(130, 420, d)))


x, y = jitter(8.5, tree_keep)
z, k = at(h, x, y), at(kind, x, y) + (at(h, x, y) - 55) / 60
u = rng.random(x.size)
sp = np.empty(x.size, int)
sc = np.empty(x.size)
fir = k > 0
pick = np.array([IDX[n] for n in ("fir_a", "fir_b", "fir_c", "young")])
sp[fir] = pick[np.searchsorted([0.36, 0.66, 0.76], u[fir])]
sc[fir] = rng.uniform(0.78, 1.22, fir.sum())
low = ~fir
pick = np.array([IDX[n] for n in ("leafy", "leafy2", "olive")])
sp[low] = pick[np.searchsorted([0.33, 0.66], u[low])]
sc[low] = rng.uniform(1.5, 2.5, low.sum())


def bush_keep(x, y):
    d, z, s = at(dist, x, y), at(h, x, y), at(steep, x, y)
    return (0.10 + 0.42 * smooth(-0.5, 0.8, at(patch, x, y))) * (d > HALF + 3.8) * (d < 75) * (z > 2.5) * (s < 1.15)


bx, by = jitter(4.2, bush_keep)
bs = np.where(rng.random(bx.size) < 0.5, IDX["bush_a"], IDX["bush_b"])
bk = rng.uniform(0.6, 1.5, bx.size)
X = np.concatenate([x, bx]); Y = np.concatenate([y, by])
S = np.concatenate([sp, bs]); K = np.concatenate([sc, bk])
ground = lambda x, y: map_coordinates(fine, [np.asarray(y) / 0.75 - 0.5, np.asarray(x) / 0.75 - 0.5], order=1, mode="nearest")
Z = ground(X, Y) - 0.08 - 0.25 * np.minimum(at(steep, X, Y), 1.0)
print("%d trees (%d within 60 m of the road), %d bushes" % (x.size, (at(dist, x, y) < 60).sum(), bx.size))
np.savez_compressed(os.path.join(BAKED, "plants.npz"), x=X, y=Y, z=Z, scale=K, species=S)

# tufts on the verge, thicker further from the asphalt
T = track()
n = T["n"] * 9
i = np.sort(rng.random(n) * T["n"])
a = i.astype(int)
side = np.where(rng.random(n) < 0.5, 1.0, -1.0)
off = HALF + 1.1 + rng.exponential(2.6, n)
nx, ny = -np.sin(T["head"][a]), np.cos(T["head"][a])
gx_ = T["x"][a] + (i - a) * DS * np.cos(T["head"][a]) + nx * off * side
gy_ = T["y"][a] + (i - a) * DS * np.sin(T["head"][a]) + ny * off * side
ok = (off < HALF + 11) & (at(dist, gx_, gy_) > HALF + 0.9) & (at(steep, gx_, gy_) < 1.2) & \
     (rng.random(n) < 0.35 + 0.65 * smooth(-0.8, 0.6, at(kind, gx_, gy_) * 0.5 + at(patch, gx_, gy_)))
gx_, gy_, i = gx_[ok], gy_[ok], i[ok]
np.savez_compressed(os.path.join(BAKED, "grass.npz"), x=gx_, y=gy_, z=ground(gx_, gy_) - 0.05,
                    scale=rng.uniform(0.7, 1.7, i.size), station=i,
                    species=np.where(rng.random(i.size) < 0.5, IDX["grass_a"], IDX["grass_b"]))
print("%d tufts" % i.size)
