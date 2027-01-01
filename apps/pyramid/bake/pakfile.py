"""The pack's format: see pack.py."""
import os, struct
import numpy as np
from PIL import Image

entries = []


def data(name, b):
    entries.append((name, 0, len(b), 0, 0, b))


def half(a):
    h, w = a.shape[:2]
    if h > 1:
        a = (a[0::2] + a[1::2]) * .5
    if w > 1:
        a = (a[:, 0::2] + a[:, 1::2]) * .5
    return a


def tex(name, a, gamma=True, rough_from=None, mips=True, keep=0):
    """a: floats 0..1, h x w x 4. gamma: rgb is sRGB-like (2.2) and goes to 2.0.
    rough_from: the normal map whose lost detail makes the small levels rougher."""
    a = a.astype(np.float32)
    lin = a.copy()
    if gamma:
        lin[..., :3] = a[..., :3] ** 2.2
    n = None
    if rough_from is not None:
        xy = rough_from[..., :2] * 2 - 1
        n = np.dstack([xy, np.sqrt(np.clip(1 - (xy ** 2).sum(-1), 0, 1))])
    out, lv = [], 0
    while True:
        x = lin.copy()
        if gamma:
            x[..., :3] = np.sqrt(np.clip(x[..., :3], 0, 1))
        if n is not None:
            var = 1 - np.clip(np.linalg.norm(n, axis=-1), 0, 1)
            x[..., 3] = np.clip(np.sqrt(np.sqrt(x[..., 3] ** 4 + var * 1.2)), 0, 1)
        out.append((np.clip(x, 0, 1) * 255 + .5).astype(np.uint8).tobytes())
        lv += 1
        if not mips or min(lin.shape[:2]) <= 4 or (keep and lv >= keep):
            break
        lin = half(lin)
        if n is not None:
            n = half(n)
    entries.append((name, 1, a.shape[1], a.shape[0], lv, b"".join(out)))


def png(p):
    return np.asarray(Image.open(p).convert("RGBA")).astype(np.float32) / 255


def mesh(name, z):
    """z: p, n, t, uv, lm, c, i and perhaps bone, as sculpt.py saves them."""
    n = len(z["p"])
    v = np.zeros((n, 40), np.uint8)
    v[:, 0:12] = z["p"].astype("<f4").view(np.uint8).reshape(n, 12)
    s8 = lambda a: np.clip(np.round(a * 127), -127, 127).astype(np.int8).view(np.uint8)
    v[:, 12:15] = s8(z["n"])
    v[:, 16:19] = s8(z["t"])
    if "bone" in z:
        v[:, 15] = z["bone"].astype(np.uint8)
    v[:, 20:28] = z["uv"].astype("<f4").view(np.uint8).reshape(n, 8)
    v[:, 28:36] = z["lm"].astype("<f4").view(np.uint8).reshape(n, 8)
    v[:, 36:40] = (np.clip(z["c"], 0, 1) * 255 + .5).astype(np.uint8)
    ix = z["i"].astype("<u4").reshape(-1)
    entries.append((name, 2, n, len(ix), 0, v.tobytes() + ix.tobytes()))
    print("mesh", name, n, len(ix) // 3)


def write(path):
    off = 16 + 64 * len(entries)
    head = struct.pack("<4sI8x", b"PYR1", len(entries))
    body = []
    for name, t, a, b, c, d in entries:
        pad = -off % 64
        body.append(b"\0" * pad)
        off += pad
        head += struct.pack("<32sIIIIQQ", name.encode(), t, a, b, c, off, len(d))
        body.append(d)
        off += len(d)
    with open(path + ".part", "wb") as f:
        f.write(head)
        for x in body:
            f.write(x)
    os.rename(path + ".part", path)
    print(len(entries), "entries,", off // 1000000, "MB")
