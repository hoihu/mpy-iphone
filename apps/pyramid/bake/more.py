#!/usr/bin/env python3
"""The small pack, build/pyramid/more.pak: the living cat (cat.py), shards,
and the signs on the buttons. Apart from the large one, so that a change to
them goes to the phone in a second."""
import math
import numpy as np
from PIL import Image, ImageDraw
from sculpt import Mesh, B, OUT, jackal
from pakfile import tex, mesh, write
from cat import cat


def shard():
    """A piece of a broken jar: a bent, three-cornered bit of clay."""
    m = Mesh()
    r = np.random.default_rng(3)
    for s, (n_, t) in enumerate(((1, 0), (-1, .012))):
        P, N = [], []
        for a in (0.2, 1.3, 2.5, 3.6, 5.0):
            q = .055 * (.7 + .6 * r.random()) if s == 0 else Q[len(P)]
            P.append((math.cos(a) * q, -q * q * 3 * n_ * 0 - t - (math.cos(a) * q) ** 2 * 4, math.sin(a) * q)); N.append((math.cos(a) * .3, n_, math.sin(a) * .3))
        if s == 0:
            Q = [math.hypot(p[0], p[2]) for p in P]
        I = [0, 2, 1, 0, 3, 2, 0, 4, 3] if s == 0 else [0, 1, 2, 0, 2, 3, 0, 3, 4]
        m.add(P, N, I, (.60, .30, .16), rough=1.4)
    z = {k: np.concatenate(getattr(m, f)) for k, f in dict(p="P", n="N", t="T", uv="U", lm="L", c="C", i="I").items()}
    mesh("shard", z)


def signs():
    """White on nothing, 128 x 128 each, in a row: hand, cat, coin, paw, tap."""
    K, N = 4, 128
    def sheet():
        im = Image.new("L", (N * K, N * K), 0)
        return im, ImageDraw.Draw(im)
    def capsule(d, a, b, w, f=255):
        d.line([tuple(v * K for v in a), tuple(v * K for v in b)], fill=f, width=int(w * K))
        for c in (a, b):
            d.ellipse([(c[0] - w / 2) * K, (c[1] - w / 2) * K, (c[0] + w / 2) * K, (c[1] + w / 2) * K], fill=f)
    small = lambda im: np.asarray(im.resize((N, N), Image.LANCZOS)).astype(np.float32) / 255
    out = []
    # an open hand
    im, d = sheet()
    d.rounded_rectangle([38 * K, 58 * K, 88 * K, 112 * K], 18 * K, fill=255)
    for a, b in (((44, 66), (40, 30)), ((57, 62), (56, 18)), ((70, 62), (73, 21)), ((82, 68), (88, 35))):
        capsule(d, a, b, 11.5)
    capsule(d, (46, 96), (22, 68), 13)
    out.append((small(im), None))
    # a cat's head
    im, d = sheet()
    d.ellipse([22 * K, 36 * K, 106 * K, 110 * K], fill=255)
    for s in (-1, 1):
        d.polygon([((64 + s * x) * K, y * K) for x, y in ((40, 62), (38, 14), (10, 42))], fill=255)
    ink, e = Image.new("L", (N * K, N * K), 255), None
    e = ImageDraw.Draw(ink)
    for s in (-1, 1):
        e.ellipse([(64 + s * 19 - 8) * K, 60 * K, (64 + s * 19 + 8) * K, 78 * K], fill=30)
        for q in (-1, 0, 1):
            e.line([((64 + s * 24) * K, (90 + q * 3) * K), ((64 + s * 48) * K, (90 + q * 8) * K)], fill=90, width=2 * K)
    e.polygon([(58 * K, 83 * K), (70 * K, 83 * K), (64 * K, 90 * K)], fill=60)
    e.arc([53 * K, 84 * K, 64 * K, 98 * K], 10, 170, fill=60, width=2 * K)
    e.arc([64 * K, 84 * K, 75 * K, 98 * K], 10, 170, fill=60, width=2 * K)
    out.append((small(im), small(ink)))
    # a coin, with the sign of life
    im, d = sheet()
    d.ellipse([10 * K, 10 * K, 118 * K, 118 * K], fill=255)
    ink = Image.new("L", (N * K, N * K), 255)
    e = ImageDraw.Draw(ink)
    e.ellipse([19 * K, 19 * K, 109 * K, 109 * K], outline=120, width=5 * K)
    e.ellipse([51 * K, 30 * K, 77 * K, 62 * K], outline=90, width=8 * K)
    e.line([(64 * K, 60 * K), (64 * K, 98 * K)], fill=90, width=9 * K)
    e.line([(44 * K, 69 * K), (84 * K, 69 * K)], fill=90, width=9 * K)
    out.append((small(im), small(ink)))
    # a paw
    im, d = sheet()
    d.ellipse([38 * K, 62 * K, 90 * K, 106 * K], fill=255)
    for x, y in ((28, 56), (50, 34), (78, 34), (100, 56)):
        d.ellipse([(x - 11) * K, (y - 15) * K, (x + 11) * K, (y + 15) * K], fill=255)
    out.append((small(im), None))
    # a heart
    im, d = sheet()
    d.ellipse([20 * K, 24 * K, 68 * K, 72 * K], fill=255); d.ellipse([60 * K, 24 * K, 108 * K, 72 * K], fill=255)
    d.polygon([(25 * K, 62 * K), (103 * K, 62 * K), (64 * K, 108 * K)], fill=255)
    out.append((small(im), None))
    at = np.zeros((N, N * len(out), 4), np.float32)
    at[..., :3] = 1
    for k, (a, c) in enumerate(out):
        at[:, k * N:(k + 1) * N, 3] = a
        if c is not None:
            at[:, k * N:(k + 1) * N, :3] = c[..., None]
    tex("signs", at, gamma=False, keep=3)


def guardians():
    """Anubis on his shrine with fewer triangles: two of them can be in view, and the cat."""
    for name, tris in (("anubis", 7000), ("anubis_far", 2400)):
        jackal(name, tris)
        mesh(name, dict(np.load("%s/mesh_%s.npz" % (OUT, name))))


cat(); shard(); signs(); guardians()
write(B + "/more.pak")
