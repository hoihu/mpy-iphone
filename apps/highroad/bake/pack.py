"""Everything the game loads, in one file: build/highroad/drive.pak. Textures come
with their mip levels (averaged as light, not as numbers); each entry is
compressed with zstd.

  "DPAK" count; per entry: name[24], kind, w, h, levels, offset, packed, size
  kind 0: RGBA8 texture, 1: RG8 texture, 9: plain data (w = item size)"""
import json
import struct

import cv2
import numpy as np
import zstandard
from scipy.ndimage import distance_transform_edt, gaussian_filter

from common import BAKED, HALF, OFFS, WORK, exr, os, track
from land import noise
from species import ATLAS, SPECIES, frames

out = []


def add(name, kind, w, h, levels, blob):
    out.append((name, kind, w, h, levels, blob))
    print("%-10s %8.2f MB" % (name, len(blob) / 1e6))


def data(name, a, item):
    add(name, 9, item, len(a.tobytes()) // item, 1, a.tobytes())


def halve(a):
    h, w = a.shape[:2]
    if h > 1:
        a = (a[0::2] + a[1::2]) / 2
    if w > 1:
        a = (a[:, 0::2] + a[:, 1::2]) / 2
    return a


def texture(name, a, light=(0, 1, 2), mips=True):
    """a: uint8 h x w x (2 or 4); the channels in `light` hold square roots of light."""
    f = a.astype(np.float32) / 255
    light = [c for c in light if c < a.shape[2]]
    f[..., light] **= 2
    blob, n = b"", 0
    while True:
        g = f.copy()
        g[..., light] = np.sqrt(np.clip(g[..., light], 0, 1))
        blob += (g * 255 + 0.5).clip(0, 255).astype(np.uint8).tobytes()
        n += 1
        if f.shape[0] == f.shape[1] == 1 or not mips:
            break
        f = halve(f)
    add(name, 1 if a.shape[2] == 2 else 0, a.shape[1], a.shape[0], n, blob)


def png(name):
    a = cv2.imread(os.path.join(BAKED, name + ".png"), cv2.IMREAD_UNCHANGED)
    if a.shape[2] == 3:
        a = np.dstack([a, np.full(a.shape[:2], 255, np.uint8)])
    return cv2.cvtColor(a, cv2.COLOR_BGRA2RGBA)


L = np.load(os.path.join(BAKED, "land.npz"))
T = track()
sky = json.load(open(os.path.join(BAKED, "sky.json")))
road = json.load(open(os.path.join(BAKED, "roadside.json")))
rails = np.load(os.path.join(BAKED, "rails.npy"))

texture("sky", png("sky"))
texture("env", png("env"))
texture("soft", png("env_rough"))
texture("macro", png("macro"))
texture("light", png("light")[..., :2], (0,))
texture("wide", png("wide"))
texture("detail", png("detail"))
texture("relief", png("relief"), ())
texture("asphalt", png("asphalt"))
texture("asphaltn", png("asphalt_n"), ())

# foliage: colour bled into the empty parts, and every mip level as dense as
# the picture itself (averaging alone would thin trees out with distance)
FR = 1.2
W, H = ATLAS
col, al = np.zeros((H, W, 3), np.float32), np.zeros((H, W), np.float32)
rect = []
for i, v, x, y, w, h in frames():
    a = exr(os.path.join(BAKED, "foliage", "%s_%d.exr" % (SPECIES[i][0], v)))
    rgb = np.clip(a[..., :3] / np.maximum(a[..., 3:], 1e-3), 0, FR)
    ok = a[..., 3] > 0.5
    ok = ok if ok.any() else a[..., 3] > 0.05
    near = distance_transform_edt(~ok, return_distances=False, return_indices=True)
    fill = rgb[near[0], near[1]]
    fill = np.where(ok[..., None], fill, cv2.GaussianBlur(fill, (0, 0), 3))
    k = np.clip(a[..., 3:] * 1.6 - 0.3, 0, 1)
    col[y:y + h, x:x + w] = rgb * k + fill * (1 - k)
    al[y:y + h, x:x + w] = a[..., 3]
    rect.append((i, v, x / W, y / H, w / W, h / H))
blob, n, c, a = b"", 0, col / FR, al
want = [(a[y:y + h, x:x + w] > 0.5).mean() for _, _, x, y, w, h in frames()]
while n < 7:                                    # smaller and neighbours would mix
    b = a.copy()
    s = 2 ** n
    if n:
        for q, (_, _, x, y, w, h) in enumerate(frames()):
            f = a[y // s:(y + h) // s, x // s:(x + w) // s]
            t = np.quantile(f, 1 - want[q]) if want[q] > 0 else 0.5
            b[y // s:(y + h) // s, x // s:(x + w) // s] = np.clip(f * 0.5 / max(t, 0.06), 0, 1)
    g = np.dstack([np.sqrt(np.clip(c, 0, 1)), b])
    blob += (g * 255 + 0.5).clip(0, 255).astype(np.uint8).tobytes()
    n += 1
    w8 = np.maximum(a, 0.02)[..., None]
    c = halve(c * w8) / halve(w8)
    a = halve(a)
add("foliage", 0, W, H, n, blob)
# per species: height and width in metres, views, then u v w h of 8 views
table = np.zeros((len(SPECIES), 36), np.float32)
for i, s in enumerate(SPECIES):
    m = s[7] * max(1.0, s[4] / s[5])
    table[i, :4] = (m * s[4] / max(s[4], s[5]), m * s[5] / max(s[4], s[5]), s[6], 0)
for i, v, x, y, w, h in rect:
    table[i, 4 + v * 4:8 + v * 4] = (x, y, w, h)
data("species", table, 36 * 4)
# how wide each is at four heights: three pieces that just hold every view
hulls = np.zeros((len(SPECIES), 4, 2), np.float32)
for i, s in enumerate(SPECIES):
    m = np.max([exr(os.path.join(BAKED, "foliage", "%s_%d.exr" % (s[0], v)))[..., 3] for v in range(s[6])], 0) > 0.25
    m = m[::-1]                                             # from the ground up
    h, w = m.shape
    x = np.abs((np.arange(w) + 0.5) / w * 2 - 1)
    wide = np.array([x[r].max() if r.any() else 0.0 for r in m])
    top = np.nonzero(m.any(1))[0].max() + 1
    best = None
    for a in np.linspace(0.06, 0.6, 14):                    # where to cut, so that the pieces are smallest
        for b in np.linspace(a + 0.08, 0.92, 14):
            y = np.array([0, a, b, 1.0]) * top
            c = [int(q) for q in y]
            k = [wide[c[0]:max(c[1], 1)].max(), 0, 0, 0]
            seg = [wide[c[j]:max(c[j + 1], c[j] + 1)].max() for j in range(3)]
            # a side runs straight between cuts: take the wider neighbour at each, then the top as narrow as holds
            e = [seg[0], max(seg[0], seg[1]), max(seg[1], seg[2]), 0.0]
            for q in np.linspace(0.02, 1, 30):
                line = e[2] + (q - e[2]) * (np.arange(c[2], c[3]) - c[2]) / max(1, c[3] - c[2])
                if (line >= wide[c[2]:c[3]]).all():
                    e[3] = q
                    break
            else:
                e[3] = seg[2]
            for lo in np.linspace(0.02, 1, 30):
                line = lo + (e[1] - lo) * np.arange(c[0], c[1]) / max(1, c[1])
                if (line >= wide[c[0]:c[1]]).all():
                    e[0] = lo
                    break
            area = sum((e[j] + e[j + 1]) / 2 * (y[j + 1] - y[j]) for j in range(3))
            if best is None or area < best[0]:
                best = (area, y / h, e)
    hulls[i, :, 0], hulls[i, :, 1] = best[1], np.minimum(np.array(best[2]) + 0.02, 1)
    print("  %s: %.0f%% of the rectangle" % (s[0], 100 * best[0] / h))
data("hulls", hulls, 32)

# The vehicles' shadows for 32 directions of the sun around them (R), and the
# darkness under them (G). Eight by four pictures a vehicle, in two columns;
# each shows a square of `span` metres. The order is that of KIND (car.h).
NAMES = ("coupe", "hatch", "wagon", "suv", "van", "pickup", "truck", "coach", "tractor", "trailer", "cabrio")
S, UPS = 128, 4
atlas = np.zeros((4 * S * ((len(NAMES) + 1) // 2), 16 * S, 2), np.uint8)
near = np.minimum(np.arange(S), S - 1 - np.arange(S))
edge = np.clip(np.minimum.outer(near, near) / 3.0, 0, 1)
spans = []
for v, name in enumerate(NAMES):
    m = np.load(os.path.join(BAKED, name + "_hull.npz"))
    hull, SPAN = m["t"], float(m["span"])
    spans.append(SPAN)
    dark = cv2.GaussianBlur(cv2.resize(m["dark"], (S, S), interpolation=cv2.INTER_CUBIC), (0, 0), 1.0).clip(0, 1)
    for k in range(32):
        a = 2 * np.pi * k / 32
        im = np.zeros((S * UPS, S * UPS), np.uint8)
        p = hull[..., :2] - np.array([np.cos(a), np.sin(a)]) * hull[..., 2:3] / np.tan(sky["sun_el"])
        p = ((p + SPAN / 2) / SPAN * S * UPS * 16).round().astype(np.int32)
        for t in p:
            cv2.fillConvexPoly(im, t, 255, cv2.LINE_8, 4)
        f = cv2.GaussianBlur(im.astype(np.float32) / 255, (0, 0), 0.055 / SPAN * S * UPS)
        f = cv2.resize(f, (S, S), interpolation=cv2.INTER_AREA) * edge
        y, x = (v // 2 * 4 + k // 8) * S, (v % 2 * 8 + k % 8) * S
        atlas[y:y + S, x:x + S, 0] = (f * 255).astype(np.uint8)
        atlas[y:y + S, x:x + S, 1] = (dark * edge * 255).clip(0, 255).astype(np.uint8)
texture("carshadow", atlas, (), mips=False)
data("spans", np.array(spans, np.float32), 4)

# waves: a patch of sea as wind makes it (a spectrum of waves), tiling; RG
# slopes, B height; and puffs of smoke
r = np.random.default_rng(4)
N = 512
k = np.fft.fftfreq(N) * N
kx, ky = np.meshgrid(k, k)
kk = np.hypot(kx, ky)
wind = np.abs(np.cos(np.arctan2(ky, kx) - 0.6)) ** 2 + 0.12
amp = np.where(kk > 0, np.exp(-(3.2 / np.maximum(kk, 1)) ** 2) * np.maximum(kk, 1) ** -2.1, 0) * np.sqrt(wind)
spec = amp * np.exp(2j * np.pi * r.random((N, N)))
hh = np.fft.ifft2(spec).real
sx, sy = np.fft.ifft2(spec * 1j * kx).real, np.fft.ifft2(spec * 1j * ky).real
u = lambda a: a / (3.2 * a.std()) * 0.5 + 0.5
w = np.dstack([u(sx), u(sy), u(hh), np.ones((N, N))])
texture("waves", (w * 255).clip(0, 255).astype(np.uint8), ())
q = np.linspace(-1, 1, 256)
QX, QY = np.meshgrid(q, q)
puff = sum(noise(256, 2 ** (o + 2), r) * 0.55 ** o for o in range(5))
d = np.hypot(QX, QY)
fall = np.clip(1 - d, 0, 1)
fall = fall * fall * (3 - 2 * fall)
alpha = np.clip(fall * (0.80 + 0.42 * gaussian_filter(puff, 5)), 0, 1)
gy, gx = np.gradient(gaussian_filter(puff, 3))
shade = np.clip(0.72 + gx * 9 - QX * 0.18, 0, 1)
texture("puff", (np.dstack([shade, alpha]) * 255).clip(0, 255).astype(np.uint8), ())

# geometry
h = np.clip((L["h"] + 40) / 640 * 65535 + 0.5, 0, 65535).astype(np.uint16)
data("height", h, 2)
# the slopes beside the road, across it: heights at OFFS metres to the left and right of every sample
fine = np.load(os.path.join(BAKED, "fine.npy"))
from scipy.ndimage import map_coordinates
z = np.zeros((T["n"], 2, len(OFFS)), np.float32)
for s, side in enumerate((1, -1)):
    for k, o in enumerate(OFFS):
        x, y = T["x"] - np.sin(T["head"]) * o * side, T["y"] + np.cos(T["head"]) * o * side
        z[:, s, k] = map_coordinates(fine, [y / 0.75 - 0.5, x / 0.75 - 0.5], order=1, mode="nearest")
data("banks", z, 4 * len(OFFS) * 2)
data("wideh", L["wide"].astype(np.float32), 4)
data("track", np.stack([T["x"], T["y"], T["z"], T["head"], T["curv"], T["bank"],
                        rails[0].astype(float), rails[1].astype(float)], 1).astype(np.float32), 32)


def snorm(a):
    return (np.clip(a, -1, 1) * 127).round().astype(np.int8)


def unorm(a):
    return (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)


CREW = ("him", "her", "him_head", "her_head", "him_upper", "him_fore", "her_upper", "her_fore", "her_point", "wheel_s")
VT = np.dtype([("p", "<f4", 3), ("n", "i1", 4), ("c", "u1", 4)])
for name in ["car", "car_mid", "car_far", "wheel_l", "wheel_r", "wheel_t", "cabrio", *CREW] + [n + f for n in NAMES[1:-1] for f in ("", "_mid", "_far")]:
    m = np.load(os.path.join(BAKED, name + ".npz"))
    v = np.zeros(len(m["v"]), VT)
    v["p"], v["n"][:, :3] = m["v"][:, :3], snorm(m["v"][:, 3:6])
    v["c"][:, 0] = unorm(m["v"][:, 6])
    data(name + "_v", v, 20)
    data(name + "_i", m["f"][:, :3].astype(np.uint16), 2)
    k = m["f"][:, 3]
    parts = [(q, int(np.argmax(k == q)) * 3, int((k == q).sum()) * 3) for q in np.unique(k)]
    data(name + "_p", np.array(parts, np.int32), 12)
m = np.load(os.path.join(BAKED, "roadside.npz"))
v = np.zeros(len(m["v"]), VT)
v["p"], v["n"][:, :3] = m["v"][:, :3], snorm(m["v"][:, 3:6])
v["c"][:, :3], v["c"][:, 3] = unorm(np.sqrt(m["v"][:, 6:9])), unorm(m["v"][:, 9])
data("side_v", v, 20)
data("side_i", m["f"].astype(np.uint32), 4)
data("side_c", (m["first"] * 3).astype(np.int32), 4)
P = np.load(os.path.join(BAKED, "plants.npz"))
data("plants", np.stack([P["x"], P["y"], P["z"], P["scale"], P["species"]], 1).astype(np.float32), 20)
P = np.load(os.path.join(BAKED, "grass.npz"))
data("tufts", np.stack([P["x"], P["y"], P["z"], P["scale"], P["species"], P["station"]], 1).astype(np.float32), 24)
gal = road["gallery"] or dict(start=0, count=0, side=0)
s = np.radians(-24.0)
data("meta", np.array([L["h"].shape[0], 3.0, L["wide"].shape[0], float(L["wide_cell"]), float(L["wide_o"]), HALF, 2.0, T["n"],
                       sky["sun_el"], s, sky["range"], FR, *sky["sun"], *sky["sky"], *sky["fog"], *sky["fog_sun"],
                       gal["start"], gal["count"], gal["side"], 0, *road["gates"]], np.float32), 4)

z = zstandard.ZstdCompressor(level=17, threads=-1)
packed = [z.compress(b) for *_, b in out]
at = 8 + 48 * len(out)
head, body = struct.pack("<4sI", b"DPAK", len(out)), b""
for (name, kind, w, h, n, b), p in zip(out, packed):
    head += struct.pack("<24sIIIIII", name.encode(), kind | n << 8, w, h, at + len(body), len(p), len(b))
    body += p
path = os.path.join(WORK, "drive.pak")
open(path, "wb").write(head + body)
print("%s: %.1f MB" % (path, os.path.getsize(path) / 1e6))
