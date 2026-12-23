"""Shared by the bake steps: where things are, the world's frame, the sun, and
the track as it is laid out on the map.

The world is in metres: x east, y north, z up, the sea at 0. The map is a
square of SIZE metres with its south-west corner at the origin; beyond it a
coarse ring of land and sea goes on to the horizon."""
import json
import os

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORK = os.path.join(ROOT, "build", "drive")
ASSETS = os.path.join(WORK, "assets")
BAKED = os.path.join(WORK, "baked")
os.makedirs(BAKED, exist_ok=True)

SIZE = 3072.0
CELL = 3.0                       # terrain mesh grid
HALF = 6.0                       # half the width of the asphalt
# metres from the middle at which the slopes beside the road are measured
OFFS = tuple(HALF + d for d in (1.35, 2.2, 3.2, 4.4, 6.2, 8.6, 11.6, 15.2, 19.4))
DS = 2.0                         # metres from one track sample to the next

SKY = os.path.join(ASSETS, "hdri", "table_mountain_1_puresky.hdr")
SUN_AZ = -24.0                   # degrees from east, counter-clockwise: over the sea, ahead at the start

# the road's plan: x, y, z of points it passes through, one lap clockwise
# seen from the start on the coast, which it leaves heading east
POINTS = [
    (640, 652, 13), (900, 628, 12), (1180, 664, 13), (1480, 622, 15), (1760, 668, 14), (2020, 640, 15),
    (2270, 690, 18), (2400, 770, 23), (2425, 900, 29), (2470, 1040, 36), (2560, 1210, 46), (2660, 1360, 56),
    (2680, 1490, 63), (2590, 1560, 69), (2460, 1540, 75), (2330, 1500, 81), (2180, 1478, 87), (2070, 1478, 92),
    (2004, 1510, 96), (2000, 1566, 99), (2060, 1600, 102), (2190, 1632, 108), (2370, 1700, 117), (2478, 1760, 123),
    (2505, 1820, 126), (2462, 1866, 129), (2350, 1880, 134), (2200, 1905, 141), (2060, 1965, 147), (1960, 2060, 152),
    (1840, 2080, 155), (1750, 2150, 157), (1700, 2270, 157), (1580, 2330, 155), (1450, 2270, 153), (1360, 2170, 151),
    (1230, 2170, 148), (1130, 2270, 142), (980, 2370, 135), (800, 2350, 125), (680, 2250, 116), (650, 2110, 108),
    (700, 1980, 101), (790, 1890, 94), (835, 1790, 87), (800, 1710, 82), (710, 1660, 77), (590, 1640, 71),
    (490, 1580, 65), (455, 1470, 59), (520, 1385, 53), (640, 1335, 48), (715, 1250, 43), (690, 1150, 37),
    (600, 1080, 32), (480, 1020, 26), (400, 920, 20), (390, 800, 15), (460, 700, 13),
]


def track():
    """The centre line every DS metres: arrays x, y, z, heading, curvature
    (1/m, positive to the left) and bank (radians, positive: left side up)."""
    p = np.array(POINTS, float)
    q = np.vstack([p, p[:1]])
    t = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(q[:, :2], axis=0).T))])
    sp = CubicSpline(t, q, bc_type="periodic")
    fine = sp(np.linspace(0, t[-1], 40001))
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(fine[:, :2], axis=0).T))])
    n = int(round(s[-1] / DS / 8)) * 8
    at = np.linspace(0, s[-1], n, endpoint=False)
    x, y, z = (np.interp(at, s, fine[:, i]) for i in range(3))
    for _ in range(2):
        x = gaussian_filter1d(x, 5, mode="wrap")
        y = gaussian_filter1d(y, 5, mode="wrap")
    z = gaussian_filter1d(z, 22, mode="wrap")
    # a road is never a perfect ramp: long, low waves
    a = np.arange(n) * DS
    L = n * DS
    for k, amp in ((9, 1.3), (23, 0.7), (41, 0.35), (67, 0.16)):
        z += amp * np.sin(2 * np.pi * k * a / L + k)
    dx = (np.roll(x, -1) - np.roll(x, 1)) / 2
    dy = (np.roll(y, -1) - np.roll(y, 1)) / 2
    ds = np.hypot(dx, dy)
    head = np.unwrap(np.arctan2(dy, dx))
    d = np.roll(head, -1) - np.roll(head, 1)
    d = (d + np.pi) % (2 * np.pi) - np.pi
    curv = gaussian_filter1d(d / (2 * ds), 2, mode="wrap")
    bank = -np.clip(gaussian_filter1d(curv, 10, mode="wrap") * 3.2, -0.075, 0.075)
    return dict(x=x, y=y, z=z, head=np.arctan2(dy, dx), curv=curv, bank=bank, n=n, length=L)


def sun():
    """Unit vector to the sun; its elevation is the sky picture's own."""
    with open(os.path.join(BAKED, "sky.json")) as f:
        el = json.load(f)["sun_el"]
    a = np.radians(SUN_AZ)
    return np.array([np.cos(el) * np.cos(a), np.cos(el) * np.sin(a), np.sin(el)])


def exr(path):
    """An RGBA picture from Blender: linear light, premultiplied, float32."""
    import OpenEXR
    with OpenEXR.File(path) as f:
        ch = f.channels()
        k = next(iter(ch))
        if k.endswith("RGBA"):
            return np.array(ch[k].pixels, np.float32)
        p = {n.split(".")[-1]: np.array(c.pixels, np.float32) for n, c in ch.items()}
        return np.stack([p[c] for c in "RGBA"], -1)
