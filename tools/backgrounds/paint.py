#!/usr/bin/env python3
"""Paint the home screen's pictures: places in nature, each in four lights.

  tools/backgrounds/paint.py [PLACE[-LIGHT] ...]    into system/pictures/

Everything is drawn by brush.py from the few numbers here: no picture of
anybody else's is in them. The same place has the same hills and trees in all
four lights (the random numbers start from the place's name). The upper third
is kept calm, for the clock. Needs Pillow and numpy."""
import os
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from brush import (H, K, W, XX, YY, Ink, bird, blur, disc, fbm, fir, lay, line, mist, mix, paper, ramp, rgb,
                   ridge, sky, smooth, strokes, water)

LIGHTS = ("dawn", "day", "dusk", "night")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../system/pictures")
X = np.arange(W) / K            # phone pixels over the width


# How far down there are stars, and the moon, which outshines those near it.
STARS = {"lake": 430, "meadow": 600, "coast": 520, "forest": 480, "mountain": 415}


def stars(pic, below, moon, n=170):
    """Set with the tip of the brush, when all else is painted."""
    rng = np.random.default_rng(5)
    ink = Ink()
    for _ in range(n):
        y = rng.uniform(0, 1) ** 1.4 * below
        x, r, v = rng.uniform(0, 750), rng.uniform(0.7, 1.9), rng.uniform(80, 240)
        if (x - moon[0]) ** 2 + (y - moon[1]) ** 2 > 95 ** 2:
            ink.dot(x, y, r, int(v))
    lay(pic, ink.mask(0.3), rgb("F3F0DC"))


# --- lake: mountains, firs, and all of it again in the water ----------------------
LAKE = {
    "dawn": dict(sky=("6E86A8", "C9A9B4", "F3CBB0", "F8E3C6"), sun=(545, 520, 34, "FFF3DA", "FFD9A8"),
                 far="A89BB4", near="33475C", mist="F6DCC8", water="7F8FA6", light="FFEBD0"),
    "day": dict(sky=("4F8FB0", "8FBFCB", "CFE2DA", "EFF0DE"), sun=None,
                far="8FB2BF", near="24505A", mist="EAF1E6", water="4F8C97", light="F6FAEE"),
    "dusk": dict(sky=("3B3A66", "8C5478", "D9796B", "F6B777"), sun=(215, 590, 40, "FFE2A6", "FFB46A"),
                 far="8A5A7E", near="2A2542", mist="E59A7C", water="5A3D63", light="FFCF94"),
    "night": dict(sky=("0B1430", "172750", "2C4470", "4C668C"), sun=(650, 372, 30, "F6EFD6", "8FA6C8"),
                  far="34507C", near="0A1428", mist="5B769C", water="152544", light="C9D6E8"),
}


def lake(rng, P, light):
    shore = 905
    pic = sky(rng, [(0, P["sky"][0]), (.26, P["sky"][1]), (.50, P["sky"][2]), (.68, P["sky"][3])])
    if P["sun"]:
        x, y, r, c, halo = P["sun"]
        disc(pic, x, y, r, rgb(c), rgb(halo), .75)
    far, near, fog = rgb(P["far"]), rgb(P["near"]), rgb(P["mist"])
    def peak(x, h, wide):
        return h * np.exp(-(np.abs(X - x) / wide) ** 1.15)
    crest = np.maximum(peak(232, 262, 190), np.maximum(peak(395, 150, 120), peak(655, 178, 130)))
    ridge(pic, rng, 742 - crest - line(rng, 8, 6, .55, True) * 26, mix(far, fog, .25), fog, 250, .06, .06)
    mist(pic, rng, 745, 60, fog, .75)
    crest = np.maximum(peak(600, 176, 210), peak(18, 128, 170))
    ridge(pic, rng, 806 - crest - line(rng, 7, 6, .52, True) * 20, mix(far, near, .30), fog, 210, .07, .07)
    mist(pic, rng, 812, 42, fog, .8)
    top = 850 - np.exp(-((X - 120) / 220) ** 2) * 62 - line(rng, 5, 5) * 16
    ridge(pic, rng, top, mix(far, near, .58), mix(near, fog, .45), 90, .06, .05)
    ink = Ink()
    for x in np.sort(rng.uniform(-10, 760, 150)):
        g = top[int(np.clip(x, 0, 749) * K)]
        fir(ink, rng, x, g + 12, rng.uniform(20, 46))
    lay(pic, ink.mask(.35), mix(far, near, .66))
    mist(pic, rng, 880, 22, fog, .6, 5)
    # the near shore, left and right, open in the middle
    ink = Ink()
    for side, n in ((0, 17), (1, 12)):
        for i in range(n):
            x = rng.uniform(-20, 235) if side == 0 else rng.uniform(560, 770)
            edge = (235 - x) / 255 if side == 0 else (x - 560) / 210
            fir(ink, rng, x, shore + 3, 46 + 150 * max(0, edge) ** .8 * rng.uniform(.6, 1.1), rng.uniform(-.02, .02))
    bank = shore - 3 - 13 * np.clip(np.abs(X - 400) / 190 - .85, 0, 1) - line(rng, 9, 4) * 3
    m = np.maximum(ink.mask(.3), smooth(-1, 1, YY - bank[None] * K) * (YY < shore * K) * (np.abs(XX / K - 400) > 160))
    c = near * (1 + fbm(rng, 30, 60, 3) * .16)[..., None]
    lay(pic, m, c)
    water(pic, rng, shore, rgb(P["water"]), .40, 1.0, .95, rgb(P["light"]))
    ink = Ink()             # reeds at the very front
    for _ in range(90):
        x = rng.normal(705, 60) if rng.uniform() < .62 else rng.normal(30, 34)
        h, b = rng.uniform(60, 190), rng.uniform(-46, 24)
        ink.stroke([(x + b * t * t, 1345 - h * t) for t in np.linspace(0, 1, 9)], rng.uniform(2, 4), .5)
    lay(pic, ink.mask(.3), near * .82)
    return pic


# --- meadow: grasses against the light ---------------------------------------------
MEADOW = {
    "dawn": dict(sky=("8FA9BC", "D3C3BE", "F5D9BE", "FBEBD0"), sun=(520, 560, 44, "FFF8E4", "FFE1AE"),
                 far="B3B3B6", near="6E7B5C", grass="3E4F3E", tip="F2D9A4", flower=("E8A79A", "FFF3DD", "C98BA0"), mist="FBE6CC"),
    "day": dict(sky=("5B9CBF", "98C5D2", "D5E6DA", "F3F2DC"), sun=None,
                far="9DBFB8", near="7FA35E", grass="2F5F3C", tip="DDE39A", flower=("E4573D", "FFFFFF", "F2B632"), mist="F1F4E0"),
    "dusk": dict(sky=("46406E", "9C5F80", "E58A6B", "FBC47C"), sun=(500, 610, 56, "FFEBB4", "FFBC6A"),
                 far="A0647C", near="6B3F56", grass="2C1E36", tip="F2A765", flower=("F07A5A", "FFD9A0", "C9567A"), mist="F3A878"),
    "night": dict(sky=("0C1734", "1A2D55", "31507A", "5A7C9C"), sun=(612, 300, 34, "F7F1DA", "93ABC8"),
                  far="3A5A80", near="1D3650", grass="0A1626", tip="6F8FA6", flower=("8FA6D0", "DCE6EE", "6C7FB4"), mist="55749A"),
}


def meadow(rng, P, light):
    pic = sky(rng, [(0, P["sky"][0]), (.28, P["sky"][1]), (.52, P["sky"][2]), (.66, P["sky"][3])])
    if light == "day":              # clouds, wet in wet
        n = fbm(np.random.default_rng(12), 3, 11, 5, .55)
        m = smooth(.05, .42, n + .25 - np.abs(YY / H - .34) * 2.4)
        lay(pic, m * .85, rgb("FFFDF2"))
    if P["sun"]:
        x, y, r, c, halo = P["sun"]
        disc(pic, x, y, r, rgb(c), rgb(halo), .8, 6)
    far, near, fog, grass = (rgb(P[k]) for k in ("far", "near", "mist", "grass"))
    ridge(pic, rng, 742 - np.exp(-((X - 160) / 260) ** 2) * 70 - line(rng, 3, 5, .45) * 26, mix(far, fog, .35), fog, 130, .04)
    ridge(pic, rng, 800 - np.exp(-((X - 640) / 240) ** 2) * 66 - line(rng, 3, 5, .45) * 20, far, mix(far, fog, .7), 150, .05)
    top = 856 - np.exp(-((X - 330) / 200) ** 2) * 26 - line(rng, 3, 4, .4) * 12
    ridge(pic, rng, top, mix(far, near, .6), mix(near, fog, .25), 200, .06)
    ink = Ink()                     # one old tree on the hill, and bushes
    tx, ty = 205, top[205 * K] + 6
    ink.stroke([(tx, ty), (tx + 3, ty - 34), (tx - 1, ty - 62)], 9, 4)
    for bx, by, br in ((-26, -84, 25), (4, -104, 30), (32, -86, 25), (2, -78, 28), (-44, -70, 13), (52, -72, 13)):
        for _ in range(60):
            a, d = rng.uniform(0, 6.283), rng.uniform(0, 1) ** .5
            ink.dot(tx + bx + np.cos(a) * br * d, ty + by + np.sin(a) * br * .74 * d, rng.uniform(2.5, 6.5))
    for bx in (420, 446, 610, 702):
        for _ in range(7):
            ink.dot(bx + rng.uniform(-14, 14), top[int(bx * K)] - rng.uniform(-2, 9), rng.uniform(5, 10))
    lay(pic, ink.mask(.5), mix(near, grass, .55))
    mist(pic, rng, 868, 26, fog, .45)
    ridge(pic, rng, 930 - np.exp(-((X - 80) / 240) ** 2) * 34 - line(rng, 3, 4) * 10, near, mix(near, grass, .55), 330, .09, .03)
    tip = rgb(P["tip"])
    # the grasses, back to front: each row darker, taller, sharper
    for row in range(6):
        t = row / 5
        ink, heads, buds = Ink(), Ink(), [Ink(), Ink(), Ink()]
        y0 = 1010 + 345 * t
        for _ in range(int(430 - 210 * t)):
            x = rng.uniform(-30, 780)
            h = rng.uniform(.5, 1) * (70 + 215 * t)
            b = rng.normal(.10, .16) * h
            p = [(x - b * .1, y0 + 110)] + [(x + b * s * s, y0 - h * s) for s in np.linspace(0, 1, 10)]
            ink.stroke(p, 1.6 + 3.2 * t, .5)
            if rng.uniform() < .16:
                ex, ey = p[-1]
                n = 12
                for j in range(n):      # an ear of grass
                    s = j / n
                    heads.dot(ex - b * .30 * s * (1 - s * .3), ey + (15 + 32 * t) * s, (.7 + 2.1 * t) * (.45 + 1.1 * s * (1.25 - s)))
            elif rng.uniform() < .09 and row > 0:
                ex, ey = p[-1]
                f, s = buds[int(rng.integers(3))], 2.6 + 6.0 * t
                for a in np.linspace(0, 5.0, 5) + rng.uniform(0, 1):
                    f.dot(ex + np.cos(a) * s * .62, ey + np.sin(a) * s * .44, s * .62)
        soft = .9 * (1 - t) + .25
        c = mix(mix(near, grass, .35), grass * .8, t)
        lay(pic, ink.mask(soft), c)
        lay(pic, heads.mask(soft) * .9, mix(tip, c, .15 + .25 * t))
        for f, col in zip(buds, P["flower"]):
            lay(pic, f.mask(soft) * .95, mix(rgb(col), c, .10))
    ink = Ink()
    if light in ("dawn", "day"):
        for x, y, s in ((560, 470, 13), (598, 452, 10), (632, 478, 8)):
            bird(ink, x, y, s, .1)
    lay(pic, ink.mask(.2) * .8, mix(grass, far, .3))
    return pic


# --- coast: rocks in the sea, and the swell ------------------------------------------
COAST = {
    "dawn": dict(sky=("7C93AE", "CDB2B8", "F4CFB4", "FAE6CB"), sun=(250, 640, 36, "FFF6E0", "FFDDB0"),
                 rock="4B5468", far="A5A3B4", sea=("C9B7B9", "7E95A6", "3F6377"), foam="FFF6EA", mist="F7DEC8"),
    "day": dict(sky=("4A93B8", "93C6D4", "D3E7DE", "F1F2E1"), sun=None,
                rock="4A4E4C", far="8FB4BE", sea=("A9D2CF", "3F93A3", "14566F"), foam="FFFFFB", mist="ECF3EA"),
    "dusk": dict(sky=("3C3B68", "93567A", "E27C66", "FABB78"), sun=(500, 668, 50, "FFE7AE", "FFB267"),
                 rock="2A2240", far="8B5B7E", sea=("E6997A", "84507A", "2C2850"), foam="FFE3C4", mist="F0A07C"),
    "night": dict(sky=("0A1330", "16264E", "2B4470", "50709A"), sun=(520, 300, 32, "F7F0D8", "90A8C8"),
                  rock="0A1326", far="2F4A74", sea=("5B7CA4", "20406A", "0B1A36"), foam="D5E2EE", mist="5A789E"),
}


def coast(rng, P, light):
    horizon = 712
    pic = sky(rng, [(0, P["sky"][0]), (.24, P["sky"][1]), (.44, P["sky"][2]), (.54, P["sky"][3])])
    if light == "day":
        m = smooth(.10, .46, fbm(np.random.default_rng(3), 3, 13, 5, .55) + .18 - np.abs(YY / H - .36) * 3)
        lay(pic, m * .8, rgb("FFFEF4"))
    if P["sun"]:
        x, y, r, c, halo = P["sun"]
        disc(pic, x, y, r, rgb(c), rgb(halo), .8, 5)
    far, rock, fog, foam = (rgb(P[k]) for k in ("far", "rock", "mist", "foam"))
    s0, s1, s2 = (rgb(c) for c in P["sea"])
    cape = horizon + 6 - np.clip((X - 430) / 320, 0, 1) ** .7 * 74 - line(rng, 6, 6, .5) * 8 * (X > 430)
    ridge(pic, rng, cape, mix(far, fog, .3), mix(far, fog, .6), 80, .05)
    # the sea, a wash of its own
    t = np.clip((YY / K - horizon) / (1334 - horizon), 0, 1)
    c = ramp([(0, s0), (.30, s1), (1, s2)], np.clip(t + fbm(rng, 4, 60, 4) * .05, 0, 1))
    lay(pic, smooth(-.6, .6, YY - horizon * K), c)
    if P["sun"]:                    # its road over the water
        x = P["sun"][0]
        n = fbm(rng, 16, 330, 2)
        w = 26 + 190 * t
        m = np.exp(-((XX / K - x) / w) ** 2) * smooth(.02, .42, n + .22 * (1 - t)) * (t > 0) * (1 - t) ** .7
        lay(pic, m * .85, rgb(P["sun"][3]))

    def stack(cx, base, w, h, col, foot, crown=((-.30, .80), (-.12, 1.0), (.10, .93), (.26, .62), (.40, .30)), arch=None):
        """A rock standing in the sea: crown says how high it is, from left to
        right (parts of w and h); light from the left."""
        xs = np.linspace(-.5, .56, 160)
        cxs, cys = zip(*(((-.46, 0),) + tuple(crown) + ((.53, 0),)))
        hh = np.interp(xs, cxs, cys)
        jag = line(rng, 9, 5, .6, True, n=160) * .055 + np.round(line(rng, 5, 3, n=160) * 3) * .022
        hh = np.clip(hh + jag * (hh > .02), 0, None) ** .82
        ink, shade = Ink(), Ink()
        ink.poly([(cx + x * w, base - v * h) for x, v in zip(xs, hh)] + [(cx + .58 * w, base + 3), (cx - .52 * w, base + 3)])
        if arch:
            ax, aw, ah = arch
            pts = [(cx + ax * w + aw * w * np.cos(q) * (1 + .1 * np.sin(5 * q)), base - ah * h * np.sin(q) ** .8) for q in np.linspace(0, np.pi, 24)]
            ink.poly([(cx + ax * w + aw * w, base + 5)] + pts + [(cx + ax * w - aw * w, base + 5)], 0)
        m = ink.mask(.35)
        n = fbm(rng, 30, 34, 5, .6)
        # strata, tilted, and the side in the shade in broad facets
        lie = np.sin((YY / K + XX / K * .28) / 7.5 + n * 5) * .5 + .5
        facet = smooth(-.05, .05, (XX / K - cx) / w + n * .30 - .02 + .10 * np.sin(YY / K / 26 + cx))
        c = col * (1.16 + n * .22 - lie * .12)[..., None]
        c = c + (col * .60 - c) * (facet * .85)[..., None]
        c = c + (foot - c) * (smooth(base - h * .30, base, YY / K) * .5)[..., None]
        lay(pic, m, c)
        green = m * smooth(h * .16, h * .02, YY / K - np.interp(XX[0] / K, cx + xs * w, base - hh * h, left=9999, right=9999)[None] + n * 7)
        lay(pic, green * .6, mix(col, rgb(P["sky"][2]), .38))
        f = np.exp(-(((YY / K - base - 2) / (2.5 + h * .018)) ** 2)) * smooth(w * .74, w * .44, np.abs(XX / K - cx - w * .03)) * smooth(-.5, .3, fbm(rng, 40, 100, 3))
        lay(pic, f * .9, foam)

    stack(598, 764, 84, 88, mix(rock, far, .45), mix(fog, s0, .4))
    stack(498, 752, 50, 42, mix(rock, far, .55), mix(fog, s0, .4))
    mist(pic, rng, horizon + 6, 20, fog, .55)
    stack(170, 836, 300, 250, mix(rock, far, .10), mix(rock, s1, .5),
          ((-.40, .34), (-.27, .86), (-.12, 1.0), (.02, .90), (.12, .56), (.26, .50), (.40, .40)), (.25, .085, .26))
    stack(372, 852, 64, 62, mix(rock, far, .06), mix(rock, s1, .5))
    # the swell: each wave a dark face, a pale back and a torn white edge
    for i, y in enumerate((900, 972, 1062, 1176, 1300)):
        t = i / 4
        crest = y - line(rng, 2.2 + (4 - i) * .8, 4, .42) * (13 + 26 * t)
        deep = mix(s1, s2, .25 + .75 * t)
        d = (YY / K - crest[None])
        face = smooth(-.6, .8, d) * np.exp(-np.clip(d, 0, None) / (24 + 62 * t))
        lay(pic, face * .80, deep * .90)
        back = smooth(0, -1.5, d) * np.exp(np.clip(d, None, 0) / (9 + 20 * t))
        lay(pic, back * .35, mix(s0, foam, .3))
        n = fbm(rng, 24, 120, 4)
        w = (2.0 + 6.5 * t) * (.7 + .8 * line(rng, 9, 4)[None].clip(-.6, 1))
        lay(pic, smooth(w + 1, w - 1, np.abs(d - 1) + n * (3 + 9 * t)) * .92, foam)
        lace = smooth(.18, .40, n + fbm(rng, 60, 200, 2) * .5) * smooth(0, 5, d) * np.exp(-np.clip(d, 0, None) / (14 + 34 * t))
        lay(pic, lace * .55, foam)
    ink = Ink()
    for x, y, s in ((372, 470, 15), (420, 505, 11), (330, 520, 9), (455, 448, 8)):
        bird(ink, x, y, s, -.08)
    if light != "night":
        lay(pic, ink.mask(.2) * .85, mix(rock, far, .15))
    return pic


# --- forest: firs in the fog, one behind the other ------------------------------------
FOREST = {
    "dawn": dict(sky=("9DB0BD", "D8CFC8", "F4DFC6", "F8E8D2"), sun=(430, 430, 40, "FFFAEA", "FFE8C0"), far="B9BDBE", near="2C4448", mist="F6E5CF"),
    "day": dict(sky=("86AFB4", "B4CFC9", "DDE8DA", "EEF2E2"), sun=(470, 390, 36, "FFFFF4", "FDFBE4"), far="A9C4BD", near="1C4A42", mist="E9F0E2"),
    "dusk": dict(sky=("51466F", "A5687F", "E8997A", "F8C48C"), sun=(320, 560, 46, "FFEBBB", "FFC67E"), far="B0748A", near="271D38", mist="EFA684"),
    "night": dict(sky=("0B1631", "182B50", "2D4A70", "476788"), sun=(470, 330, 32, "F6F1DC", "8DA8C4"), far="38587C", near="07111F", mist="4C6E90"),
}


def forest(rng, P, light):
    pic = sky(rng, [(0, P["sky"][0]), (.24, P["sky"][1]), (.46, P["sky"][2]), (.70, P["sky"][3])], .05)
    x, y, r, c, halo = P["sun"]
    disc(pic, x, y, r, rgb(c), rgb(halo), .8, 6)
    far, near, fog = rgb(P["far"]), rgb(P["near"]), rgb(P["mist"])
    rows = 7
    for i in range(rows):
        t = i / (rows - 1)
        base = 640 + 640 * t ** 1.15
        hill = base - line(rng, 2.5, 4, .45) * (34 + 26 * t) - (np.cos((X - 375 + 180 * (-1) ** i) / 230) * (26 + 22 * t))
        col = mix(mix(far, fog, .45), near, t ** 1.25)
        ink = Ink()
        size = 58 + 330 * t ** 1.35
        for x in np.sort(rng.uniform(-40, 790, int(74 * (1 - t) ** 1.2 + 9))):
            if t > .7 and 210 < x < 560 and rng.uniform() < .75:
                continue                # a clearing to look through
            g = hill[int(np.clip(x, 0, 749) * K)]
            fir(ink, rng, x, g + 14, size * rng.uniform(.55, 1.1), rng.uniform(-.015, .015), 1.0 + .1 * t)
        m = np.maximum(ink.mask(1.1 * (1 - t) + .3), smooth(-1, 1, YY - hill[None] * K))
        depth = np.clip((YY / K - base + size * .55) / (size * .9 + 70), 0, 1)
        c = col + (mix(col, fog, .80 - .55 * t) - col) * (depth ** 1.4)[..., None]
        lay(pic, m, c * (1 + fbm(rng, 22, 44, 3) * .07)[..., None])
        if i < rows - 1:
            mist(pic, rng, base + 34, 40 + 16 * t, fog, .62 - .34 * t, 3)
    ink = Ink()
    if light != "night":
        for x, y, s in ((250, 500, 12), (286, 484, 9), (226, 470, 7)):
            bird(ink, x, y, s, .12)
    lay(pic, ink.mask(.2) * .8, mix(near, far, .3))
    return pic


# --- mountain: one great peak above a sea of clouds -------------------------------------
MOUNTAIN = {
    "dawn": dict(sky=("7489AC", "C6A9BB", "F3C8B4", "FAE2CA"), sun=None, rock="7C7290", snow="FFE6D6", shade="A99BBC", near="3A4660", mist="FBE4D2"),
    "day": dict(sky=("3F86B0", "7FB6CC", "C6E0DE", "EDF2E4"), sun=None, rock="55788A", snow="FFFFFB", shade="A9C8D6", near="23505A", mist="F6FAF2"),
    "dusk": dict(sky=("3A3A68", "85507A", "D67470", "F7B47C"), sun=None, rock="59406A", snow="FFB795", shade="8C5F8C", near="2A2344", mist="F2A689"),
    "night": dict(sky=("091230", "14244C", "27406C", "456490"), sun=(628, 236, 30, "F6EFD8", "8CA5C6"), rock="22395F", snow="B9CDE4", shade="5474A0", near="0A152B", mist="5F7FA8"),
}


def mountain(rng, P, light):
    pic = sky(rng, [(0, P["sky"][0]), (.25, P["sky"][1]), (.47, P["sky"][2]), (.62, P["sky"][3])])
    if P["sun"]:
        x, y, r, c, halo = P["sun"]
        disc(pic, x, y, r, rgb(c), rgb(halo), .7)
    rock, snow, shade, near, fog = (rgb(P[k]) for k in ("rock", "snow", "shade", "near", "mist"))
    px, py = 452, 432
    d = np.abs(X - px)
    top = py + 330 * (d / 360) ** .80 - line(rng, 7, 7, .55, True) * np.clip(d / 90, .10, 1) * 26
    m = smooth(-1, 1, YY - top[None] * K)
    # the ridge that parts light from shadow runs down from the summit
    down = np.clip(YY / K - py, 0, None)
    part = px + down * .16 + (line(rng, 9, 6, .55, n=H) * 34)[:, None] * np.clip(down / 130, .05, 1)
    side = smooth(-9, 9, XX / K - part)     # 1: in the shade
    fan = np.arctan2(XX / K - px, down + 30) / 1.2          # -1..1 over its width
    rough = fbm(rng, 16, 26, 5, .6)
    knots = line(rng, 15, 5, .62, True, n=4096)
    gully = knots[np.clip((fan + 1) / 2 * 4095 + rough * 130, 0, 4095).astype(int)] * .75 + rough * .5
    line_y = 628 + gully * 95 + np.where(XX / K < px, -14, 26)
    cover = smooth(9, -9, YY / K - line_y) * smooth(-.62, -.50, gully - down / 900)
    body = rock * (1 + gully * .22)[..., None] * (1 - .24 * side)[..., None]
    white = snow + (shade - snow) * side[..., None]
    white = white * (1 + gully * .05)[..., None]
    c = body + (white - body) * cover[..., None]
    c = c + (fog - c) * (smooth(600, 830, YY / K) * .85)[..., None]
    lay(pic, m, c)
    lay(pic, m * np.exp(-((XX / K - part) / 5) ** 2) * (down > 4) * .22, shade * .8)
    # clouds lie in the valleys
    for y, thick, s in ((800, 46, .95), (838, 40, .9)):
        n = fbm(rng, 4, 12, 5, .55)
        lay(pic, smooth(-.10, .55, n * .9 + 1 - np.abs(YY / K - y) / thick) * s, fog)
    for i, (y, a) in enumerate(((880, .28), (950, .52), (1036, .74), (1150, 1.0))):
        hill = y - line(rng, 3, 6, .5) * (40 + 8 * i) - np.cos((X - (80 if i % 2 else 640)) / 250) * 38
        col = mix(mix(rock, fog, .25), near, a)
        ink = Ink()
        size = 18 + 36 * i
        if i:
            for x in np.sort(rng.uniform(-20, 770, 150 - 34 * i)):
                fir(ink, rng, x, hill[int(np.clip(x, 0, 749) * K)] + 6, size * rng.uniform(.5, 1.1))
        ridge(pic, rng, hill, col, mix(col, fog, .62 - .16 * i), 120 + 40 * i, .07, .03)
        lay(pic, ink.mask(.3), col * .97)
        if i < 3:
            n = fbm(rng, 4, 14, 5, .55)
            lay(pic, smooth(.0, .6, n + .85 - np.abs(YY / K - y - 62) / (26 + 4 * i)) * (.85 - .14 * i), fog)
    return pic


PLACES = {"lake": (lake, LAKE), "meadow": (meadow, MEADOW), "coast": (coast, COAST), "forest": (forest, FOREST),
          "mountain": (mountain, MOUNTAIN)}


def one(job):
    place, light = job
    fn, palettes = PLACES[place]
    rng = np.random.default_rng(zlib.crc32(place.encode()))
    pic = fn(rng, palettes[light], light)
    pic = strokes(pic, np.random.default_rng(11))
    if light == "night":
        stars(pic, STARS[place], palettes[light]["sun"])
    im = paper(pic, np.random.default_rng(7))
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "%s-%s.jpg" % (place, light))
    im.save(path, quality=88, subsampling=0, optimize=True)
    return path, os.path.getsize(path)


def main():
    want = sys.argv[1:] or list(PLACES)
    jobs = [(p, l) for p in PLACES for l in LIGHTS if p in want or "%s-%s" % (p, l) in want]
    with ProcessPoolExecutor(4) as pool:
        for path, size in pool.map(one, jobs):
            print("%s %d kB" % (os.path.relpath(path), size // 1024))


if __name__ == "__main__":
    main()
