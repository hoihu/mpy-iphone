"""What the ground looks like. macro.png: colour every 1.5 m (A: how much of
it is rock). grass.png, rock.png: photographed detail, divided by its own mean
so that it only adds structure to the macro colour. normals.png: their relief
(RG grass, BA rock). asphalt.png (A: roughness) and asphalt_n.png. wide.png:
the land beyond the map."""
import cv2
import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates

from common import ASSETS, BAKED, CELL, HALF, SIZE, os
from land import coast, fbm, noise, smooth

M = 2048
PX = SIZE / M
L = np.load(os.path.join(BAKED, "land.npz"))
c = (np.arange(M) + 0.5) * PX
Y, X = np.meshgrid(c, c, indexing="ij")
g = lambda f, o=1: map_coordinates(f, [Y / CELL, X / CELL], order=o, mode="nearest")
fine = np.load(os.path.join(BAKED, "fine.npy"))
half = lambda a: (a[::2, ::2] + a[1::2, ::2] + a[::2, 1::2] + a[1::2, 1::2]) / 4
h, d = half(fine), g(L["dist"])
gy, gx = np.gradient(fine, PX / 2)
steep = half(np.hypot(gx, gy))
r = np.random.default_rng(17)


def tex(name, size, lin=True):
    a = cv2.imread(os.path.join(ASSETS, "tex", name + ".jpg"))[:, :, ::-1].astype(np.float32) / 255
    a = a ** 2.2 if lin else a
    return cv2.resize(a, (size, size), interpolation=cv2.INTER_AREA)


def save(name, a, gamma=True):
    a = np.clip(a, 0, 1)
    if gamma:
        a = np.concatenate([np.sqrt(a[..., :3]), a[..., 3:]], -1)
    a = (a * 255 + 0.5).astype(np.uint8)
    cv2.imwrite(os.path.join(BAKED, name + ".png"), cv2.cvtColor(a, cv2.COLOR_RGBA2BGRA if a.shape[2] == 4 else cv2.COLOR_RGB2BGR))


def lerp(a, b, t):
    return a + (b - a) * t[..., None]


C = lambda *v: np.array(v, np.float32)
n1, n2, n3 = noise(M, 28, r), noise(M, 110, r), noise(M, 420, r)
lush, dry = C(0.062, 0.084, 0.028), C(0.178, 0.156, 0.090)
col = lerp(np.broadcast_to(lush, (M, M, 3)), dry, smooth(-0.9, 1.3, n1 + 0.5 * n2 + 0.25 * n3 + (h - 60) / 220))
# under trees: litter and moss
P = np.load(os.path.join(BAKED, "plants.npz"))
big = P["species"] < 7
wood = np.zeros((M, M), np.float32)
np.add.at(wood, (np.clip((P["y"][big] / PX).astype(int), 0, M - 1), np.clip((P["x"][big] / PX).astype(int), 0, M - 1)), 1.0)
wood = np.clip(gaussian_filter(wood, 2.6) * 26, 0, 1)
col = lerp(col, C(0.066, 0.058, 0.028), wood * 0.75)
# woods too far to be drawn tree by tree: their crowns, seen from afar
r5 = np.random.default_rng(5)
patch = noise(1025, 26, r5) + 0.6 * noise(1025, 60, r5)
far = smooth(260, 460, d) * smooth(-0.45, 0.5, g(patch)) * (1 - smooth(0.8, 1.2, steep)) * (h > 8)
crown = far * smooth(-0.5, 0.2, noise(M, 700, r))
col = lerp(col, C(0.022, 0.030, 0.010), crown * 0.9)
# rock where it is steep, scree below it
rockw = smooth(0.62, 0.95, steep + 0.14 * n2 + 0.10 * n3)
strata = 0.5 + 0.5 * np.sin(h * 1.1 + 2.2 * n2 + 1.2 * n1)
rock = lerp(np.broadcast_to(C(0.235, 0.205, 0.165), (M, M, 3)), C(0.150, 0.128, 0.105), strata)
rock = lerp(rock, C(0.105, 0.110, 0.055), smooth(0.2, 1.4, n1 + n3) * 0.7)
col = lerp(col, rock, rockw)
# gravel beside the road, thinning out
shoulder = (1 - smooth(HALF + 1.7, HALF + 3.6, d + 0.9 * n3 + 0.4 * n2))
col = lerp(col, C(0.255, 0.225, 0.180), shoulder)
rockw = np.maximum(rockw, 0.45 * shoulder)
# the shore: pale sand, wet and dark at the water, then the sea bed
beach = 1 - smooth(1.6, 4.0, h + 0.5 * n2)
col = lerp(col, C(0.46, 0.385, 0.265), beach * (1 - rockw * 0.8))
col = lerp(col, col * 0.42, (1 - smooth(0.35, 0.9, h)) * (h > -30))
col *= (1 + 0.10 * n2 + 0.08 * n3)[..., None]
# under water the fourth channel is the depth (1: 9 m and more)
rockw = np.where(h < 0, np.clip(-h / 9, 0, 1), rockw * smooth(0, 1.0, h))
save("macro", np.concatenate([col, rockw[..., None]], -1))

# the land beyond
W = 512
k = (np.arange(W) + 0.5) / W * (L["wide"].shape[0] - 1)
WY, WX = np.meshgrid(k, k, indexing="ij")
wh = map_coordinates(L["wide"], [WY, WX], order=3, mode="nearest")
cell = L["wide_cell"] * (L["wide"].shape[0] - 1) / W
wy, wx = np.gradient(wh, cell)
ws = np.hypot(wx, wy) + 0.12 * noise(W, 60, r)
wc = lerp(np.broadcast_to(C(0.040, 0.047, 0.018), (W, W, 3)), C(0.150, 0.130, 0.068), smooth(-0.3, 1.2, noise(W, 40, r) + 0.4 * noise(W, 130, r)))
wc = lerp(wc, C(0.20, 0.175, 0.145), smooth(0.38, 0.62, ws + (wh - 250) / 900))
wc = lerp(wc, C(0.40, 0.34, 0.24), 1 - smooth(2, 9, wh))
save("wide", np.concatenate([wc, np.zeros((W, W, 1), np.float32)], -1))

# photographed detail: its structure (divided by its mean, so that it adds no
# colour of its own) and its relief. The shaders take few textures: grass,
# rock and gravel share one.
D = 1024
gray = lambda a: a @ np.array([0.3, 0.55, 0.15], np.float32)


def structure(a, power=1.0):
    a = gray(a) if a.ndim == 3 else a
    a = a / gaussian_filter(a, D / 6, mode="wrap")          # no light and dark halves: they would show as a pattern
    a = np.maximum(a, 0) ** power
    return np.sqrt(np.clip(a / a.mean() * 0.25, 0, 1))


tile = lambda n: np.tile(tex(n, D // 2), (2, 2, 1))
grass = 0.35 * structure(tex("aerial_grass_rock_diff", D)) + 0.65 * structure(tile("sparse_grass_diff"), 0.9)
rockt = structure(tex("aerial_rocks_02_diff", D), 1.25)
grav = structure(tile("gravel_floor_02_diff"))
save("detail", np.dstack([grass, rockt, grav, np.ones((D, D))]), False)
gn = 0.35 * tex("aerial_grass_rock_nor", D, False) + 0.65 * np.tile(tex("sparse_grass_nor", D // 2, False), (2, 2, 1))
rn = tex("aerial_rocks_02_nor", D, False)
save("relief", np.dstack([gn[..., :2], rn[..., :2]]), False)
a = 0.6 * structure(tex("asphalt_02_diff", D)) + 0.4 * structure(tex("asphalt_pit_lane_diff", D))
save("asphalt", np.dstack([a, a, a, tex("asphalt_02_rough", D, False)[..., 0]]), False)
save("asphalt_n", np.dstack([tex("asphalt_02_nor", D, False)[..., :2], tex("asphalt_02_disp", D, False)[..., 0]]), False)
