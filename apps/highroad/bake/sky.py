"""The sky: a photographed panorama (HDR), turned so that its sun stands at
SUN_AZ, split into what the game draws (sky.png: the upper half and a little
below, compressed into 8 bits), what shiny things mirror (env.png: the whole
sphere, small, with a ground), and the light it sheds (sky.json)."""
import json

import cv2
import numpy as np
from scipy.interpolate import PchipInterpolator

from common import ASSETS, BAKED, SKY, SUN_AZ, os

W, H = 4096, 1024
SUN_EL = 21.0
RANGE = 6.0          # the brightest value 8 bits hold, before the square root


def load(path):
    im = cv2.imread(path, cv2.IMREAD_UNCHANGED | cv2.IMREAD_ANYDEPTH)
    return im[:, :, ::-1].astype(np.float32)


im = load(SKY)
h, w = im.shape[:2]
lum = im @ np.array([0.2126, 0.7152, 0.0722], np.float32)
yy, xx = np.unravel_index(np.argmax(cv2.GaussianBlur(lum, (0, 0), 3)), lum.shape)
el = np.pi / 2 - (yy + 0.5) / h * np.pi
# the sun as photographed is very low: stretch the sky so that it stands at
# SUN_EL (nothing moves at the horizon or overhead)
e = np.pi / 2 - (np.arange(h) + 0.5) / h * np.pi
new = np.array([-np.pi / 2, 0, np.radians(SUN_EL), np.pi / 2])
old = np.array([-np.pi / 2, 0, el, np.pi / 2])
row = (np.pi / 2 - PchipInterpolator(new, old)(e)) / np.pi * h - 0.5
im = cv2.remap(im, np.tile(np.arange(w, dtype=np.float32), (h, 1)), np.tile(row.astype(np.float32)[:, None], (1, w)),
               cv2.INTER_LINEAR)
el = np.radians(SUN_EL)
print("sun at elevation %.1f, peak %.0f" % (np.degrees(el), lum.max()))
# columns so that column c looks toward azimuth 360 * c / w, counter-clockwise from east
im = im[:, ::-1]
xx = w - 1 - xx
im = np.roll(im, int(round((SUN_AZ % 360) / 360 * w)) - xx, axis=1)
lum = im @ np.array([0.2126, 0.7152, 0.0722], np.float32)

# the light: sun = everything within 4 degrees of it, sky = the cosine-weighted rest
a = (np.arange(w) + 0.5) / w * 2 * np.pi
e = np.pi / 2 - (np.arange(h) + 0.5) / h * np.pi
az, ev = np.meshgrid(a, e)
s = np.array([np.cos(el) * np.cos(np.radians(SUN_AZ)), np.cos(el) * np.sin(np.radians(SUN_AZ)), np.sin(el)])
d = np.stack([np.cos(ev) * np.cos(az), np.cos(ev) * np.sin(az), np.sin(ev)], -1)
da = (2 * np.pi / w) * (np.pi / h) * np.cos(ev)
near = (d @ s) > np.cos(np.radians(4))
sunE = (im * (da * near)[..., None]).sum((0, 1))
up = np.where(near, 0, np.maximum(d[..., 2], 0)) * da
skyE = (im * up[..., None]).sum((0, 1))
print("sun irradiance", sunE, "sky irradiance", skyE)
# a horizon colour all round and the one toward the sun: what distance fades into
ring = im[int(h * 0.455):int(h * 0.495)].mean(0)
fog = np.median(ring, 0)
k = int((SUN_AZ % 360) / 360 * w)
fog_sun = np.minimum(ring[np.arange(k - w // 24, k + w // 24) % w], 4.0).mean(0)
print("fog", fog, "toward the sun", fog_sun)
json.dump(dict(sun_el=float(el), sun=sunE.tolist(), sky=skyE.tolist(), fog=fog.tolist(), fog_sun=fog_sun.tolist(),
               range=RANGE), open(os.path.join(BAKED, "sky.json"), "w"))


def enc(x):
    return (np.sqrt(np.clip(x / RANGE, 0, 1)) * 255 + 0.5).astype(np.uint8)


# upper half and 5.6 degrees below the horizon, evenly in elevation
lo = np.radians(-5.625)
v = np.linspace(np.pi / 2, lo, H, endpoint=False) + (lo - np.pi / 2) / H / 2
m = ((np.pi / 2 - v) / np.pi * h - 0.5).astype(np.float32)
mx, my = np.meshgrid(((np.arange(W) + 0.5) / W * w - 0.5).astype(np.float32), m)
out = cv2.remap(im, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
cv2.imwrite(os.path.join(BAKED, "sky.png"), enc(out)[:, :, ::-1])

# what the car mirrors: the whole sphere; below the horizon a ground lit by all this
g = np.array([0.105, 0.10, 0.075]) * (sunE * np.sin(el) * 0.55 + skyE) / np.pi
env = np.where((ev < 0)[..., None], g * (1 + 0.5 * np.exp(ev * 9))[..., None], np.minimum(im, 40.0))


def octa(size, src):
    """The sphere folded onto a square: up in the middle, down in the corners."""
    t = (np.arange(size) + 0.5) / size * 2 - 1
    x, y = np.meshgrid(t, t)
    z = 1 - np.abs(x) - np.abs(y)
    fx, fy = (1 - np.abs(y)) * np.where(x >= 0, 1, -1), (1 - np.abs(x)) * np.where(y >= 0, 1, -1)
    x, y = np.where(z < 0, fx, x), np.where(z < 0, fy, y)
    r = np.sqrt(x * x + y * y + z * z)
    sh, sw = src.shape[:2]
    mx = (np.arctan2(y, x) / (2 * np.pi) % 1) * sw - 0.5
    my = (0.5 - np.arcsin(z / r) / np.pi) * sh - 0.5
    return cv2.remap(np.hstack([src, src[:, :1]]), np.maximum(mx, 0).astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR)


env = env.astype(np.float32)
cv2.imwrite(os.path.join(BAKED, "env.png"), enc(octa(512, cv2.GaussianBlur(env, (0, 0), 3)))[:, :, ::-1])
# blurred over some 35 degrees on the sphere (not on the picture of it)
lowr = cv2.resize(env, (128, 64), interpolation=cv2.INTER_AREA)
lz, la = np.meshgrid((0.5 - (np.arange(64) + 0.5) / 64) * np.pi, (np.arange(128) + 0.5) / 128 * 2 * np.pi, indexing="ij")
D = np.stack([np.cos(lz) * np.cos(la), np.cos(lz) * np.sin(la), np.sin(lz)], -1).reshape(-1, 3)
K = np.exp((D @ D.T - 1) * 7.0) * np.cos(lz).reshape(1, -1)
soft = (K @ lowr.reshape(-1, 3) / K.sum(1, keepdims=True)).reshape(64, 128, 3).astype(np.float32)
cv2.imwrite(os.path.join(BAKED, "env_rough.png"), enc(octa(64, soft))[:, :, ::-1])

# the same sky for Blender: its panoramas run the other way round, from the west
cv2.imwrite(os.path.join(BAKED, "turned.hdr"), np.roll(im[:, ::-1], w // 2, axis=1)[:, :, ::-1])
