# BRAMBLE DEEP's pictures, all drawn by this code: the wood, the tiles of the
# eight levels, the caves behind them, Wren, the creatures and the things.
import math

import fbdev
from gamekit import clamp, mix, scale

from .levels import (LW, LH, AIR, ROCK, LADDER, PLAT, WATER, LAVA, SPIKES, CRUMB, SPRING, DRAFT,
                     ROLLER, PUFFER, RAY, DRIP, SAW, LEAPER, WISP, LURKER)

T = 50
VW, VH = 750, 1010                  # the world's window; the controls are below it
sin, cos = math.sin, math.cos

# A level's colours: the cave behind, its two lights, the rock, the rock's
# lighter grain, what grows on its edge, and an accent.
PAL = (
    (0x1E1610, 0x4A3A1C, 0x2E4020, 0x3A2818, 0x5A4028, 0x7CC84A, 0xFFD85A),     # earth and grass
    (0x1C1510, 0x6A431C, 0x33291E, 0x2C2420, 0x4C3E34, 0xC08A4A, 0xFFC95A),     # the mine
    (0x0A2426, 0x0F6A5A, 0x5A2A78, 0x14282C, 0x21413F, 0x5EF0A8, 0xFF7AD0),
    (0x081F38, 0x0C5C88, 0x17407A, 0x14263C, 0x233E5A, 0x59C8E8, 0x8AF0E0),
    (0x14202E, 0x2F7A86, 0x55508A, 0x202A38, 0x35465A, 0xB9E6C8, 0xE9F7B0),
    (0x260C10, 0x8A2A12, 0x5A1230, 0x241316, 0x442026, 0xFF9A4A, 0xFFD23F),
    (0x0A1A36, 0x145A7A, 0x3A2C7A, 0x18243C, 0x2B4460, 0xC9B98A, 0x7FE8D8),
    (0x221018, 0x8A4420, 0x6A2050, 0x2C1620, 0x4C2A34, 0xF0B070, 0xFFE08A),
)


class Dice:
    """The same numbers every time: a level looks the same on every visit."""

    def __init__(self, seed):
        self.s = (seed * 7919 + 13) & 0x7FFFFFFF

    def __call__(self, a, b):
        self.s = (self.s * 1103515245 + 12345) & 0x7FFFFFFF
        return a + (b - a) * ((self.s >> 8) & 0xFFFF) / 65535


# --- the tiles ---------------------------------------------------------------
# One strip a level, 50 x 50 each.
(S_ROCK, S_TOP, S_UNDER, S_LEFT, S_RIGHT, S_GROW, S_HANG, S_LADDER, S_PLAT, S_PLATL, S_PLATR, S_CRUMB, S_SPRING,
 S_SPIKE, S_RAIL, S_DEEP, S_END) = (0, 4, 7, 9, 10, 11, 16, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28)


def strip(lv):
    fb = fbdev.FB(None, T * S_END, T)
    fb.fill(0)
    _, _, _, rock, grain, edge, acc = PAL[lv]
    d = Dice(lv + 3)
    fb.rect(S_DEEP * T, 0, T, T, scale(rock, 0.8))
    for i in range(4):                      # the rock: facets
        x = (S_ROCK + i) * T
        fb.rect(x, 0, T, T, rock)
        for k in range(4):
            cx, cy, r = d(12, 38), d(12, 38), d(7, 12)
            a = d(0, 6.28)
            p = [(x + clamp(cx + r * cos(a + j * 2.1 + d(-.3, .3)), 1, 49),
                  clamp(cy + r * sin(a + j * 2.1 + d(-.3, .3)), 1, 49)) for j in range(3)]
            fb.tri(p[0][0], p[0][1], p[1][0], p[1][1], p[2][0], p[2][1], mix(rock, grain, d(0.3, 1.0)))
        for k in range(3):
            fb.disc(x + d(4, 46), d(4, 46), d(1, 2.6), scale(grain, 1.35))
    for i in range(3):                      # its upper edge, with what grows there
        x = (S_TOP + i) * T
        fb.rect(x, 0, T, 7, scale(edge, 0.55))
        fb.rect(x, 0, T, 3, edge)
        for k in range(9):
            h = d(5, 15)
            xx = x + 2 + k * 5.4
            fb.tri(xx - 3, 6, xx + 3, 6, xx + d(-1, 1), 6 + h, scale(edge, 0.5))
    for i in range(2):                      # the underside
        x = (S_UNDER + i) * T
        fb.rect(x, T - 5, T, 5, scale(grain, 1.5))
        for k in range(5):
            xx = x + 5 + k * 10
            fb.tri(xx - 4, T - 5, xx + 4, T - 5, xx, T - 5 - d(3, 10), scale(grain, 1.3))
    fb.rect(S_LEFT * T, 0, 5, T, scale(grain, 1.5))
    fb.rect(S_LEFT * T, 0, 2, T, scale(edge, 0.45))
    fb.rect(S_RIGHT * T + T - 5, 0, 5, T, scale(grain, 1.5))
    fb.rect(S_RIGHT * T + T - 2, 0, 2, T, scale(edge, 0.45))
    for i in range(5):
        grow(fb, (S_GROW + i) * T, lv, i, d)
    for i in range(3):
        hang(fb, (S_HANG + i) * T, lv, i, d)
    # a ladder, hammered from drill rods
    x = S_LADDER * T
    for xx in (9, 36):
        fb.rect(x + xx, 0, 6, T, 0x9A7B4A)
        fb.rect(x + xx, 0, 2, T, 0xE8C98A)
    for yy in (8, 33):
        fb.rrect(x + 7, yy, 37, 7, 3, 0xC9A565)
        fb.rect(x + 9, yy, 33, 2, 0xF5DDA4)
    for s, l, r in ((S_PLAT, 0, 0), (S_PLATL, 1, 0), (S_PLATR, 0, 1)):
        x = s * T
        fb.rect(x + l * 5, 0, T - (l + r) * 5, 14, scale(edge, 0.42))
        fb.rect(x + l * 5, 0, T - (l + r) * 5, 4, edge)
        fb.tri(x + 10, 14, x + 40, 14, x + 25, 24, scale(edge, 0.28))
    x = S_CRUMB * T
    for k in range(4):
        fb.quad(x + 2 + k * 12, 0, x + 12 + k * 12, 0, x + 11 + k * 12, 13 + (k & 1) * 5, x + 3 + k * 12,
                11 + (k & 1) * 4, mix(0xB08860, edge, 0.25 if k & 1 else 0.05))
        fb.rect(x + 2 + k * 12, 0, 10, 3, 0xE8CDA0)
    # a bouncy cap: its stalk; the cap is alive (cap())
    x = S_SPRING * T
    fb.rrect(x + 17, 12, 16, 40, 6, mix(0xF4E8D0, acc, 0.2))
    x = S_SPIKE * T                         # crystals, sharp ones
    for cx, h, w in ((6, 26, 7), (17, 40, 8), (29, 30, 7), (41, 44, 8)):
        c = mix(0xDFF4FF, acc, 0.35)
        fb.tri(x + cx - w, T, x + cx + w, T, x + cx + 2, T - h, scale(c, 0.62))
        fb.tri(x + cx - w, T, x + cx, T, x + cx + 2, T - h, c)
    x = S_RAIL * T
    for xx in (4, 21, 38):
        fb.rect(x + xx, T - 6, 9, 6, 0x6A4A30)
    fb.rect(x, T - 9, T, 4, 0xB8C0CC)
    return fb


def grow(fb, x, lv, i, d):
    """What stands on a level's floors."""
    _, _, _, rock, grain, edge, acc = PAL[lv]
    if lv == 0:                             # grass, a flower, a small fern
        for k in range(9):
            xx = x + 3 + k * 5.4
            fb.line(xx, T, xx + d(-5, 5), T - d(7, 20), mix(0x3E8A2E, edge, d(0, 1)), 2)
        if i & 1:
            fb.line(x + 25, T, x + 26, T - 24, 0x4A9A38, 2)
            c = (0xFFFFFF, 0xFF8A6A, 0xFFE05A)[i % 3]
            for k in range(5):
                fb.disc(x + 26 + 5 * cos(k * 1.257), T - 26 + 5 * sin(k * 1.257), 3.4, c)
            fb.disc(x + 26, T - 26, 2.6, 0xE0A020)
    elif lv == 1:                           # what the miners left
        if i == 0:                          # a barrel
            fb.rrect(x + 10, T - 32, 27, 32, 7, 0x7A5230)
            fb.rect(x + 14, T - 32, 4, 32, 0x9A6C40)
            for yy in (26, 10):
                fb.rect(x + 9, T - yy, 29, 4, 0x9AA0A8)
        elif i == 1:                        # a pick against the wall
            fb.line(x + 12, T, x + 32, T - 36, 0x9A6C40, 4)
            fb.line(x + 18, T - 40, x + 32, T - 37, 0xB8C0CC, 5)
            fb.line(x + 32, T - 37, x + 42, T - 26, 0xB8C0CC, 5)
        elif i == 2:                        # a crate
            fb.rect(x + 8, T - 28, 32, 28, 0x8A6038)
            fb.frame(x + 8, T - 28, 32, 28, 0xB88850, 3)
            fb.line(x + 10, T - 26, x + 38, T - 3, 0xB88850, 3)
        else:                               # coal, and once some gold in it
            for k in range(5):
                fb.disc(x + 9 + k * 8, T - 5 - (k % 2) * 6, 6 + k % 2 * 2, 0x3A3638)
            fb.disc(x + 24, T - 12, 4, 0xFFC93A if i == 3 else 0x5A5458)
    elif lv == 7:                           # crystals
        for k in range(1 + i % 3):
            cx, h, w = x + 14 + k * 11 + d(-3, 3), d(12, 34), d(4, 7)
            c = mix(edge, acc, d(0, 1))
            fb.quad(cx - w, T, cx + w, T, cx + w * .7, T - h * .7, cx, T - h, scale(c, 0.45))
            fb.tri(cx - w, T, cx, T, cx, T - h, scale(c, 0.75))
    elif lv == 2:                           # little caps that glow
        for k in range(1 + i % 3):
            cx, h, r = x + 12 + k * 13, d(10, 30), d(6, 10)
            fb.line(cx, T, cx + 1, T - h, 0x9ACBB8, 3)
            c = acc if (i + k) & 1 else edge
            fb.disc(cx + 1, T - h, r, scale(c, 0.75))
            fb.rect(int(cx - r), int(T - h + 2), int(2 * r + 3), int(r), 0)
            fb.disc(cx - 1, T - h - r * .5, 2, 0xFFFFFF)
    elif lv in (3, 6):                      # weed, or a broken jar
        if lv == 6 and i == 2:
            fb.rrect(x + 12, T - 26, 24, 26, 9, scale(edge, 0.55))
            fb.rect(x + 17, T - 32, 14, 8, scale(edge, 0.7))
            fb.rect(x + 12, T - 16, 24, 3, scale(edge, 0.9))
            return
        for k in range(3):
            xx = x + 12 + k * 12
            for j in range(4):
                fb.line(xx + 4 * sin(j + i + k), T - j * 9, xx + 4 * sin(j + 1 + i + k), T - j * 9 - 9,
                        scale(0x3FD09A, 0.4 + 0.12 * j), 4 - j * .6)
    elif lv == 4:                           # grass that leans in the wind
        for k in range(8):
            xx = x + 4 + k * 6
            fb.line(xx, T, xx + 6 + d(0, 6), T - d(9, 26), scale(edge, d(0.4, 0.85)), 2)
    else:                                   # basalt and embers
        for k in range(3):
            h = d(5, 18)
            fb.rect(int(x + 8 + k * 12), int(T - h), 11, int(h) + 1, scale(grain, 1.2 + k * .2))
            fb.rect(int(x + 8 + k * 12), int(T - h), 11, 2, scale(edge, 0.7))


def hang(fb, x, lv, i, d):
    """What hangs from its ceilings."""
    _, _, _, rock, grain, edge, acc = PAL[lv]
    if lv == 1:                             # a miner's lamp, or an end of chain
        for j in range(3 if i == 0 else 4 + i):
            fb.ring(x + 25, 4 + j * 7, 4, 2, 0x8A7A68)
        if i == 0:
            fb.rect(x + 18, 23, 14, 4, 0xB8906A)
            fb.rrect(x + 17, 26, 16, 19, 4, 0xFFC95A)
            fb.rrect(x + 21, 29, 8, 13, 4, 0xFFF4C8)
            fb.rect(x + 16, 43, 18, 4, 0xB8906A)
        return
    for k in range(2 + i % 2):
        xx, h = x + 10 + k * 14 + d(-3, 3), d(12, 42)
        if lv == 0:                         # roots
            px, py = xx, 0
            for j in range(4):
                nx, ny = px + d(-5, 5), py + h / 4
                fb.line(px, py, nx, ny, mix(0x7A5230, 0x4A3018, j / 4), 5 - j)
                px, py = nx, ny
        elif lv in (2, 4, 3, 6):            # threads with a light at the end
            fb.line(xx, 0, xx + d(-3, 3), h, scale(edge, 0.35), 2)
            fb.disc(xx, h, 3, scale(acc if k & 1 else edge, 0.8))
        else:                               # stone
            w = d(5, 9)
            fb.tri(xx - w, 0, xx + w, 0, xx, h, scale(grain, 1.15))
            fb.tri(xx - w, 0, xx, 0, xx, h, scale(grain, 1.5))


def cog(fb, x, y, r, n, c, hole, a=0.0):
    for k in range(n):
        b = a + k * 6.2832 / n
        cs, sn = cos(b), sin(b)
        w = r * .2
        fb.quad(x + cs * r * .7 - sn * w, y + sn * r * .7 + cs * w, x + cs * r * 1.22 - sn * w * .7,
                y + sn * r * 1.22 + cs * w * .7, x + cs * r * 1.22 + sn * w * .7, y + sn * r * 1.22 - cs * w * .7,
                x + cs * r * .7 + sn * w, y + sn * r * .7 - cs * w, c)
    fb.disc(x, y, r, c)
    fb.disc(x, y, r * .42, hole)


class Tiles:
    """The part of the map around the window, drawn once: a buffer a little
    larger than it that wraps round, so that moving on draws only the tiles
    that come into it."""
    COLS, ROWS = 17, 22

    def __init__(self, world):
        self.w = world
        self.fb = fbdev.FB(None, self.COLS * T, self.ROWS * T)
        self.strips = [strip(i) for i in range(len(PAL))]
        self.x0 = self.y0 = None
        self.rails = {}
        for a, b, y in world.carts:
            for x in range(min(a, b) - 1, max(a, b) + 2):
                if world.at(x, y) == AIR and world.at(x, y + 1) == ROCK:
                    self.rails[x, y] = True
        for x, y in world.beacons + world.relics + world.birds:    # nothing grows where a thing stands
            self.rails.setdefault((x, y), False)
        for f in world.foes:
            if f[0] in (PUFFER, LURKER):
                self.rails.setdefault((f[1], f[2]), False)

    def close(self):
        self.fb.close()
        for s in self.strips:
            s.close()

    def tile(self, tx, ty, gone=False):
        w = self.w
        b = self.fb
        x, y = (tx % self.COLS) * T, (ty % self.ROWS) * T
        v = AIR if gone or (ty < 8 and tx in (0, LW - 1)) else w.at(tx, ty)      # no walls in the wood
        st = self.strips[clamp(ty // LH, 0, 7)]
        h = (tx * 73856093 ^ ty * 19349663) >> 3 & 0xFFFF
        if v == ROCK:
            u, dn, l, r = w.at(tx, ty - 1) != ROCK, w.at(tx, ty + 1) != ROCK, w.at(tx - 1, ty) != ROCK, w.at(tx + 1, ty) != ROCK
            if not (u or dn or l or r) and w.at(tx, ty - 2) == w.at(tx, ty + 2) == w.at(tx - 2, ty) == w.at(tx + 2, ty) == ROCK:
                b.blit(st, x, y, 0, S_DEEP * T, 0, T, T)
                if h % 3 == 0:
                    b.disc(x + 10 + h % 31, y + 10 + h % 29, 2 + h % 3, PAL[clamp(ty // LH, 0, 7)][3])
                return
            b.blit(st, x, y, 0, (S_ROCK + h % 4) * T, 0, T, T)
            if dn:
                b.blit(st, x, y, 1, (S_UNDER + h % 2) * T, 0, T, T)
            if l:
                b.blit(st, x, y, 1, S_LEFT * T, 0, T, T)
            if r:
                b.blit(st, x, y, 1, S_RIGHT * T, 0, T, T)
            if u:
                b.blit(st, x, y, 1, (S_TOP + h % 3) * T, 0, T, T)
            for on, cx, cy, sx, sy in ((u and l, 0, 0, 1, 1), (u and r, T, 0, -1, 1), (dn and l, 0, T, 1, -1),
                                       (dn and r, T, T, -1, -1)):
                if on:
                    n = 5 if sy > 0 else 9
                    b.tri(x + cx, y + cy, x + cx + sx * n, y + cy, x + cx, y + cy + sy * n, 0)
            return
        b.rect(x, y, T, T, 0)
        if ty < 8 and tx in (0, LW - 1):
            return
        s = None
        if v == LADDER:
            s = S_LADDER
        elif v == PLAT:
            s = S_PLATL if w.at(tx - 1, ty) != PLAT else S_PLATR if w.at(tx + 1, ty) != PLAT else S_PLAT
        elif v == CRUMB:
            s = S_CRUMB
        elif v == SPRING:
            s = S_SPRING
        elif v == SPIKES:
            s = S_SPIKE
        elif v in (AIR, WATER):
            rail = self.rails.get((tx, ty))
            if rail:
                s = S_RAIL
            elif w.at(tx, ty - 1) == ROCK and h % 3 == 0:
                s = S_HANG + h % 7 % 3
            if s is not None:
                b.blit(st, x, y, 1, s * T, 0, T, T)
            if rail is None and w.at(tx, ty + 1) == ROCK and h % 5 < 3:
                s = S_GROW + h % 11 % 5
            else:
                return
        if s is not None:
            b.blit(st, x, y, 1, s * T, 0, T, T)

    def move(self, cx, cy):
        """The window's corner is at (cx, cy) now: draw what is new."""
        x0, y0 = cx // T, cy // T
        C, R = self.COLS, self.ROWS
        if self.x0 is None or abs(x0 - self.x0) >= C or abs(y0 - self.y0) >= R:
            for ty in range(y0, y0 + R):
                for tx in range(x0, x0 + C):
                    self.tile(tx, ty)
        else:
            ox, oy = self.x0, self.y0
            for tx in (range(ox + C, x0 + C) if x0 > ox else range(x0, ox)):
                for ty in range(y0, y0 + R):
                    self.tile(tx, ty)
            for ty in (range(oy + R, y0 + R) if y0 > oy else range(y0, oy)):
                for tx in range(x0, x0 + C):
                    self.tile(tx, ty)
        self.x0, self.y0 = x0, y0

    def draw(self, fb, cx, cy):
        wrap(fb, self.fb, cx, cy, 1)


def wrap(fb, src, cx, cy, mode):
    """The window at (cx, cy) of a picture that repeats both ways."""
    bw, bh = src.width, src.height
    y, sy = 0, cy % bh
    while y < VH:
        h = min(bh - sy, VH - y)
        x, sx = 0, cx % bw
        while x < VW:
            w = min(bw - sx, VW - x)
            fb.blit(src, x, y, mode, sx, sy, w, h)
            x += w
            sx = 0
        y += h
        sy = 0


# --- the caves behind --------------------------------------------------------
BW, BH = 800, 1050


def cave(fb, lv):
    """Paint a level's backdrop, which repeats both ways, bit by bit: a
    generator, so that the next level's gets ready while this one is played."""
    base, l1, l2, rock, grain, edge, acc = PAL[lv]
    d = Dice(lv + 40)
    fb.fill(base)
    yield

    def each(x, y, r):                      # where a thing of radius r shows, wrapped
        for ox in ((0, BW, -BW) if x < r or x > BW - r else (0,)):
            for oy in ((0, BH, -BH) if y < r or y > BH - r else (0,)):
                yield x + ox, y + oy

    for k in range(9):
        x, y, r = d(0, BW), d(0, BH), d(170, 330)
        c = scale(l1 if k % 3 else l2, d(0.5, 0.9))
        for a, b in each(x, y, r):
            fb.glow(a, b, r, c, 120)
        yield
    far, near = mix(base, scale(l1, 0.6), 0.35), mix(base, rock, 0.75)
    for layer, col, n in ((0, far, 9), (1, near, 7)):
        for k in range(n):
            x, y, s = d(0, BW), d(0, BH), d(0.7, 1.3) * (1 + layer * .4)
            for a, b in each(x, y, 190 * s):
                motif(fb, lv, a, b, s, col, k, mix(col, acc, 0.14 if lv in (0, 7) else 0.35))
            yield
    for k in range(60):                     # motes
        fb.disc(d(4, BW - 4), d(4, BH - 4), d(1, 2.4), scale(acc, d(0.25, 0.7)))
    yield


def motif(fb, lv, x, y, s, c, k, hi):
    if lv == 0:                             # stones in the earth, and the wood's roots
        for j in range(4):
            fb.disc(x + (j * 53 % 120 - 60) * s, y + (j * 71 % 130 - 60) * s, (14 + j * 7) * s, c)
        px, py = x + 20 * s, y - 170 * s
        for j in range(7):
            nx, ny = px + sin(j * 1.7 + k) * 34 * s, py + 46 * s
            fb.line(px, py, nx, ny, hi, (13 - j * 1.6) * s)
            if j & 1:
                fb.line(nx, ny, nx + (40 if k & 1 else -40) * s, ny + 34 * s, hi, 5 * s)
            px, py = nx, ny
    elif lv == 1:                           # props and beams, a lamp on every other
        w, h = 105 * s, 170 * s
        for sx in (-1, 1):
            fb.quad(x + sx * w - 11 * s, y - h, x + sx * w + 11 * s, y - h, x + sx * (w + 12 * s) + 12 * s, y + h,
                    x + sx * (w + 12 * s) - 12 * s, y + h, c)
            fb.line(x + sx * w, y - h * .45, x + sx * w * .5, y - h + 8 * s, c, 11 * s)
            fb.line(x + sx * w - 8 * s, y - h, x + sx * (w + 12 * s) - 9 * s, y + h, hi, 2)
        fb.rrect(int(x - w - 26 * s), int(y - h - 14 * s), int(2 * w + 52 * s), int(26 * s), 4, c)
        fb.rect(int(x - w - 24 * s), int(y - h - 13 * s), int(2 * w + 48 * s), 3, hi)
        if k & 1:
            fb.line(x, y - h + 8 * s, x, y - h + 44 * s, hi, 2)
            fb.glow(x, y - h + 56 * s, 110 * s, 0x8A5A20, 190)
            fb.rrect(int(x - 8 * s), int(y - h + 44 * s), int(16 * s), int(22 * s), 4, 0xFFC95A)
        else:                               # a vein of gold
            for j in range(6):
                fb.disc(x + (j * 31 - 80) * s, y + (20 + 22 * sin(j * 1.3)) * s, 4 * s, 0xA07A2A)
    elif lv == 2:                           # caps as big as houses
        fb.quad(x - 14 * s, y, x + 14 * s, y, x + 22 * s, y + 170 * s, x - 22 * s, y + 170 * s, c)
        for j in range(5):
            w = (96 - j * j * 5) * s
            fb.rrect(int(x - w), int(y - j * 17 * s), int(2 * w), int(24 * s), int(11 * s), c)
        for j in range(4):
            fb.disc(x + (j - 1.5) * 40 * s, y - 12 * s - (j % 2) * 22 * s, 6 * s, hi)
    elif lv == 3:                           # columns grown together, and rings on the water
        w = 40 * s
        fb.tri(x - w, y - 180 * s, x + w, y - 180 * s, x, y + 20 * s, c)
        fb.tri(x - w * 1.3, y + 180 * s, x + w * 1.3, y + 180 * s, x, y - 40 * s, c)
        fb.ring(x + 90 * s, y, 30 * s, 2, hi)
        fb.ring(x + 90 * s, y, 18 * s, 2, hi)
    elif lv == 4:                           # long folds in the rock
        for j in range(4):
            xx = x - 90 * s + j * 60 * s
            fb.quad(xx, y - 185 * s, xx + 26 * s, y - 185 * s, xx + 40 * s, y + 185 * s, xx - 8 * s, y + 185 * s, c)
            fb.line(xx + 13 * s, y - 170 * s, xx + 18 * s, y + 170 * s, hi, 1.5)
    elif lv == 5:                           # cracks with fire in them
        px, py = x, y - 150 * s
        fb.quad(x - 70 * s, y - 100 * s, x + 60 * s, y - 130 * s, x + 90 * s, y + 120 * s, x - 50 * s, y + 140 * s, c)
        for j in range(6):
            nx, ny = px + (28 if (j + k) & 1 else -24) * s, py + 48 * s
            fb.line(px, py, nx, ny, 0x9A3414, 5 * s)
            fb.line(px, py, nx, ny, 0xFF8A3A, 2)
            px, py = nx, ny
    elif lv == 6:                           # houses nobody lives in
        w, h = 80 * s, 150 * s
        fb.rect(int(x - w), int(y - h * .5), int(2 * w), int(h * 1.6), c)
        fb.disc(x, y - h * .5, w, c)
        for j in range(3):
            for i in (-1, 1):
                fb.rrect(int(x + i * 34 * s - 13 * s), int(y - 40 * s + j * 60 * s), int(26 * s), int(38 * s), int(12 * s), hi)
    else:                                   # rays, and rings about nothing
        for j in range(8):
            a = j * .785 + k
            fb.tri(x, y, x + 180 * s * cos(a), y + 180 * s * sin(a), x + 180 * s * cos(a + .16),
                   y + 180 * s * sin(a + .16), c)
        fb.ring(x, y, 80 * s, 4, hi)
        fb.ring(x, y, 120 * s, 2, hi)


SKY = 340                           # so much sky is over the map's first row


def sky():
    """The morning above the wood: hills, and trees far off."""
    ww, hh = VW + 260, SKY + 8 * T
    fb = fbdev.FB(None, ww, hh)
    fb.gradient(0, 0, ww, hh, 0x5AAEE0, 0xE6F4D8)
    d = Dice(5)
    fb.glow(230, 150, 230, 0x605020, 200)
    fb.disc(230, 150, 44, 0xFFF6CC)
    for k in range(7):                      # clouds
        x, y = d(0, ww), d(40, 260)
        for j in range(5):
            fb.disc(x + j * 26 - 52, y + (j % 2) * -12, 26 - abs(j - 2) * 6, 0xFFFFFF, 215)
        fb.rrect(int(x - 72), int(y + 2), 144, 20, 10, 0xFFFFFF, )
    for c, y0, a, f in ((0xA9CFC0, 470, 46, .0071), (0x86B89A, 530, 36, .0112), (0x63A077, 590, 26, .017)):
        for x in range(0, ww, 10):          # hills, each row nearer and greener
            y = int(y0 + a * sin(x * f + y0) + a * .4 * sin(x * f * 2.7))
            fb.rect(x, y, 10, hh - y, c)
    for k in range(46):                     # the wood's far edge
        x, h = k * 23 + d(-8, 8), d(60, 130)
        y = 680 + d(-14, 14)
        c = mix(0x4C8C5A, 0x3A7848, d(0, 1))
        if k % 3:
            fb.disc(x, y - h * .5, h * .33, c)
            fb.disc(x - h * .2, y - h * .3, h * .27, c)
            fb.disc(x + h * .2, y - h * .3, h * .27, c)
            fb.rect(int(x - 3), int(y - h * .3), 6, int(h * .5), 0x4A5A3A)
        else:
            for j in range(3):
                fb.tri(x - h * (.17 + j * .06), y - h * (.6 - j * .24), x + h * (.17 + j * .06), y - h * (.6 - j * .24),
                       x, y - h * (1.05 - j * .24), c)
    fb.rect(0, 690, ww, hh - 690, 0x4C8C4A)
    return fb


TREE_W, TREE_H = 300, 420


def trees():
    """Three kinds of tree that stand in the wood: an oak, a fir, a birch."""
    out = []
    for kind in range(3):
        fb = fbdev.FB(None, TREE_W, TREE_H)
        fb.fill(0)
        d = Dice(60 + kind)
        x, g = TREE_W // 2, TREE_H
        if kind == 1:
            fb.rect(x - 11, g - 90, 22, 90, 0x6A4A30)
            fb.rect(x - 11, g - 90, 7, 90, 0x8A6442)
            for j in range(5):
                w, y = 118 - j * 19, g - 62 - j * 66
                fb.tri(x - w, y, x + w, y, x, y - 118, mix(0x1E5A34, 0x3E8A48, j / 4))
                fb.tri(x - w, y, x - w * .2, y, x, y - 118, mix(0x2E7040, 0x5AA858, j / 4))
                for q in range(int(w / 12)):
                    xx = x - w + 12 + q * 24
                    fb.tri(xx - 12, y - 1, xx + 12, y - 1, xx, y + 13, mix(0x1E5A34, 0x3E8A48, j / 4))
        else:
            birch = kind == 2
            tw = 11 if birch else 21
            c, c2 = (0xE8E4D8, 0xFFFFFF) if birch else (0x6E4C30, 0x8E6844)
            fb.quad(x - tw, g - 230, x + tw * .8, g - 230, x + tw * 1.4, g, x - tw * 1.4, g, c)
            fb.quad(x - tw, g - 230, x - tw * .4, g - 230, x - tw * .7, g, x - tw * 1.4, g, c2)
            if birch:
                for j in range(9):
                    fb.rect(int(x - 9 + d(0, 8)), g - 18 - j * 24, 9, 4, 0x4A4640)
            else:
                fb.line(x, g - 170, x - 66, g - 250, c, 13)
                fb.line(x, g - 190, x + 62, g - 262, c, 12)
                fb.disc(x + 3, g - 96, 8, 0x46301C)
            lo, hi = (0x5A9A38, 0xB4D85A) if birch else (0x2E6E30, 0x7CBE48)
            rx, ry = (72, 112) if birch else (108, 88)
            cy = g - 290
            for ring in range(3):           # leaves, in clumps, the light from the left above
                for j in range(26):
                    a, q = d(0, 6.28), d(0, 1) ** .5
                    px, py = x + rx * q * cos(a), cy + ry * q * sin(a)
                    k = clamp(.5 - (py - cy) / ry * .32 - (px - x) / rx * .2 + (ring - 1) * .2, 0, 1)
                    fb.disc(px, py, (40, 29, 14)[ring] * (.7 if birch else 1), mix(lo, hi, k))
        out.append(fb)
    return out


def cabin(fb, x, y, t):
    """Where Wren lives; y is the ground."""
    fb.rect(int(x - 78), int(y - 84), 156, 84, 0x8A6038)
    for j in range(6):
        fb.rect(int(x - 78), int(y - 84 + j * 14), 156, 3, 0x5E3E22)
        for sx in (-82, 74):
            fb.disc(x + sx + 4, y - 77 + j * 14, 7, 0xB88850)
    fb.quad(x + 34, y - 122, x + 56, y - 122, x + 56, y - 170, x + 34, y - 170, 0x8A8078)
    for j in range(4):
        q = (t * .22 + j * .25) % 1.0
        fb.disc(x + 45 + q * 34 + 6 * sin(t + j), y - 178 - q * 96, 8 + q * 18, 0xF4F4F0, int(130 * (1 - q)))
    fb.tri(x - 102, y - 80, x + 102, y - 80, x, y - 156, 0x6E3E2A)
    fb.tri(x - 102, y - 80, x - 20, y - 80, x, y - 156, 0x8E5438)
    fb.rrect(int(x - 52), int(y - 60), 38, 60, 4, 0x4E3018)
    fb.disc(x - 21, y - 28, 3, 0xFFD85A)
    fb.rect(int(x + 14), int(y - 58), 38, 32, 0xFFE9A0)
    fb.frame(int(x + 14), int(y - 58), 38, 32, 0x4E3018, 4)
    fb.rect(int(x + 31), int(y - 58), 4, 32, 0x4E3018)


def tower(fb, x, y, t):
    """The winding tower over the shaft: timber, and a wheel that still turns."""
    B, L, D = 0x8A6038, 0xB88850, 0x5E3E22
    top = y - 270
    fb.line(x - 172, y, x - 34, top + 20, D, 13)
    fb.line(x + 172, y, x + 34, top + 20, D, 13)
    for sx in (-1, 1):
        fb.line(x + sx * 160, y, x + sx * 40, top, B, 16)
        fb.line(x + sx * 160 - 5, y, x + sx * 40 - 5, top, L, 4)
    for q in (.3, .62):
        w = 160 - 120 * q
        fb.line(x - w, y - 270 * q, x + w, y - 270 * q, B, 11)
        w2 = 160 - 120 * (q + .3)
        fb.line(x - w, y - 270 * q, x + w2, y - 270 * (q + .3), D, 6)
        fb.line(x + w, y - 270 * q, x - w2, y - 270 * (q + .3), D, 6)
    fb.rrect(int(x - 74), int(top - 8), 148, 15, 4, L)
    fb.ring(x, top - 40, 42, 7, 0x59606C)
    for j in range(6):
        a = t * .7 + j * 1.0472
        fb.line(x, top - 40, x + 38 * cos(a), top - 40 + 38 * sin(a), 0x59606C, 3)
    fb.disc(x, top - 40, 8, 0x3A4048)
    fb.rect(int(x - 1), int(top - 2), 3, 270, 0x4A4640)


# --- Wren --------------------------------------------------------------------
# dungarees, the far leg's shade, boots and scarf, a jersey, skin, hair, the cap
BLUE, SHADE, CORAL, WOOL, SKIN, HAIR, CAP = 0x4A78B8, 0x345888, 0xC8503A, 0xF0D9A0, 0xF0B890, 0x6A3A20, 0x5C6470
BOOT = 0x6A4428


def wren(fb, x, y, f, pose, ph, look=0.0, k=1.0):
    """The feet at (x, y), facing f. pose: stand, run, air, climb, swim, ride,
    hang. ph drives the limbs."""
    def limb(x0, y0, x1, y1, x2, y2, c, w):
        fb.line(x + x0 * f * k, y + y0 * k, x + x1 * f * k, y + y1 * k, c, w * k)
        fb.line(x + x1 * f * k, y + y1 * k, x + x2 * f * k, y + y2 * k, c, w * k)
        fb.disc(x + x1 * f * k, y + y1 * k, w * k / 2, c)

    bob = 0.0
    s, c = sin(ph), cos(ph)
    if pose == "run":
        bob = -abs(s) * 3
        for sg, col in ((-1, SHADE), (1, BLUE)):
            q, qc = s * sg, c * sg
            fx, fy = q * 17, -5 - max(0, qc) * 13
            limb(0, -30 + bob, q * 8 + 6, -17, fx, fy, col, 11)
            fb.rrect(int(x + (fx - 6 if f > 0 else -fx - 9) * k), int(y + (fy - 3) * k), int(15 * k), int(9 * k), int(4 * k), BOOT)
        a0, a1 = -s * 14, s * 14
    elif pose == "swim":
        for sg, col in ((-1, SHADE), (1, BLUE)):
            q = sin(ph * 1.4 + (sg > 0) * 3.1) * 7
            limb(-4, -30, -12, -20 + q, -22, -10 + q * 1.6, col, 10)
            fb.disc(x - 23 * f * k, y + (-9 + q * 1.6) * k, 6 * k, BOOT)
        a0, a1 = 18 + 6 * c, 20 - 8 * c
    elif pose == "climb":
        for sg, col in ((-1, SHADE), (1, BLUE)):
            q = s * sg
            limb(sg * 5, -30, sg * 10, -18 - q * 5, sg * 8, -5 - max(0, q) * 12, col, 10)
            fb.disc(x + sg * 8 * f * k, y + (-5 - max(0, q) * 12) * k, 6 * k, BOOT)
        a0 = a1 = 0
    elif pose == "air":
        limb(-3, -30, 4, -18, -6, -8, SHADE, 11)
        limb(3, -30, 13, -22, 12, -9, BLUE, 11)
        fb.disc(x - 7 * f * k, y - 7 * k, 6 * k, BOOT)
        fb.disc(x + 13 * f * k, y - 8 * k, 6 * k, BOOT)
        a0, a1 = -16, 16
    elif pose == "hang":
        for sg, col in ((-1, SHADE), (1, BLUE)):
            q = s * 4
            limb(sg * 4, -30, sg * 6 - q, -17, sg * 5 - q * 2.2, -4, col, 10)
            fb.disc(x + (sg * 5 - q * 2.2) * f * k, y - 4 * k, 6 * k, BOOT)
        a0 = a1 = 0
    else:
        bob = sin(ph * .5) * 1.2
        for sg, col in ((-1, SHADE), (1, BLUE)):
            limb(sg * 4, -30, sg * 6, -17, sg * 6, -5, col, 11)
            fb.rrect(int(x + (sg * 6 * f - 7) * k), int(y - 9 * k), int(15 * k), int(9 * k), int(4 * k), BOOT)
        a0, a1 = -4, 6
    # the satchel, the far arm, the body, the near arm
    fb.rrect(int(x + (-20 if f > 0 else 6) * k), int(y + (-46 + bob) * k), int(14 * k), int(18 * k), int(4 * k), 0x9A6C40)
    up = pose in ("climb", "hang")
    q = s * 9 if pose == "climb" else 0
    if up:
        limb(-8, -47, -14, -58 + q, -8, -72 + q, scale(WOOL, .78), 8)
    else:
        limb(1, -47 + bob, 3 + a0 * .5, -37 + bob, 4 + a0, -30 + bob, scale(WOOL, .78), 8)
    fb.rrect(int(x - 12 * k), int(y + (-54 + bob) * k), int(24 * k), int(28 * k), int(9 * k), WOOL)
    fb.rrect(int(x - 12 * k), int(y + (-43 + bob) * k), int(24 * k), int(18 * k), int(5 * k), BLUE)
    fb.line(x + 3 * f * k, y + (-43 + bob) * k, x - 3 * f * k, y + (-53 + bob) * k, BLUE, 5 * k)
    fb.disc(x + 4 * f * k, y + (-41 + bob) * k, 2 * k, 0xFFD85A)
    if up:
        limb(8, -47, 14, -58 - q, 8, -72 - q, WOOL, 8)
        fb.disc(x + 8 * f * k, y + (-73 - q) * k, 5 * k, SKIN)
    else:
        limb(0, -47 + bob, 2 + a1 * .5, -37 + bob, 4 + a1, -31 + bob, WOOL, 8)
        fb.disc(x + (4 + a1) * f * k, y + (-31 + bob) * k, 5 * k, SKIN)
    # the head: hair, face, the cap with its lamp; and a scarf that flies
    hx, hy = x + 1 * f * k, y + (-63 + bob) * k
    fly = 10 if pose in ("run", "air", "ride") else 3
    fb.line(hx - 6 * f * k, hy + 13 * k, hx - (14 + fly) * f * k, hy + (15 + 3 * sin(ph * 2)) * k, CORAL, 6 * k)
    fb.disc(hx - 3 * f * k, hy + 1 * k, 14 * k, HAIR)
    fb.disc(hx + 2 * f * k, hy + 2 * k, 12.5 * k, SKIN)
    fb.disc(hx + 13 * f * k, hy + (4 + look * 2) * k, 3 * k, SKIN)
    fb.disc(hx + 7 * f * k, hy + (1 + look * 3) * k, 2 * k, 0x201018)
    fb.disc(hx + 4 * f * k, hy + 7 * k, 2.6 * k, 0xE89070)
    fb.rrect(int(hx - 11 * k), int(hy + 10 * k), int(22 * k), int(7 * k), int(3 * k), CORAL)
    fb.rrect(int(hx - 14 * k), int(hy - 15 * k), int(28 * k), int(12 * k), int(6 * k), CAP)
    fb.rect(int(hx + (2 if f > 0 else -19) * k), int(hy - 6 * k), int(17 * k), int(4 * k), scale(CAP, .7))
    fb.disc(hx + 11 * f * k, hy - 11 * k, 5 * k, 0xD8A040)
    fb.disc(hx + 12 * f * k, hy - 11 * k, 3.4 * k, 0xFFF6CC)
    fb.glow(hx + 20 * f * k, hy - 10 * k, 46 * k, 0xE0B060, 120)


# --- the creatures -----------------------------------------------------------

def foe(fb, kind, x, y, r, u, t, lv, f):
    """At (x, y) in the window; f is its entry in the world's list."""
    base, l1, l2, rock, grain, edge, acc = PAL[lv]
    if kind == ROLLER:                      # a beetle that rolls itself up
        a = (x + y) * .055 if u < .5 else (x - y) * .055
        fb.disc(x, y, 21, 0x7A3E4A)
        for k in range(3):
            b = a + k * 2.094
            fb.line(x, y, x + 20 * cos(b), y + 20 * sin(b), 0x4A2230, 3)
            fb.disc(x + 12 * cos(b + 1), y + 12 * sin(b + 1), 6, 0xE07A6A)
        fb.ring(x, y, 22, 3, 0xF0A890)
        fb.disc(x + 9 * cos(a), y + 9 * sin(a), 5, 0xFFFFFF)
        fb.disc(x + 9 * cos(a), y + 9 * sin(a), 2.5, 0x200810)
    elif kind == PUFFER:                    # a pod that sheds
        k = 0.6 + 0.4 * (u / .55 if u < .55 else 1)
        fb.line(x, y + 19, x, y, 0x7A9A70, 7)
        fb.disc(x, y - 4, 22 * k, mix(0x8A4A9A, acc, k * k))
        fb.disc(x - 6 * k, y - 10 * k, 6 * k, 0xFFD8F4)
        for j in (-1, 0, 1):
            fb.disc(x + j * 11 * k, y + 2 * k, 3 * k, 0x4A1A5A)
        if r:
            z = 1 - (u - .55) / .45
            fb.disc(x, y - 4, r + 6, acc, int(70 * z) + 20)
            fb.ring(x, y - 4, r + 6, 3, 0xFFFFFF, int(170 * z) + 30)
            for j in range(9):
                b = j * .698 + t
                q = r * (.5 + .5 * ((j * 37 % 10) / 10))
                fb.disc(x + q * cos(b), y - 4 + q * sin(b), 4, 0xFFF0C0, int(220 * z) + 30)
    elif kind == RAY:                       # a ray in the water, a big moth in the air
        g = 1 if u < .5 else -1
        if f[3] < f[1]:
            g = -g
        if lv in (3, 6):
            w = sin(t * 7) * 15
            fb.glow(x, y, 52, scale(acc, 0.5), 130)
            c = mix(0x4A5AB0, acc, 0.25)
            fb.tri(x + 24 * g, y, x - 14 * g, y - 5, x - 8 * g, y - 30 - w, c)
            fb.tri(x + 24 * g, y, x - 14 * g, y + 5, x - 8 * g, y + 22 + w * .7, scale(c, 0.75))
            fb.line(x - 12 * g, y, x - 44 * g, y + 7 * sin(t * 5), c, 4)
            fb.disc(x + 2 * g, y, 11, c)
            fb.disc(x + 14 * g, y - 3, 3.5, 0xFFF6C8)
            return
        w = abs(sin(t * 13))
        for sx in (-1, 1):
            fb.tri(x, y - 2, x + sx * 34, y - 6 - 30 * w, x + sx * 26, y + 8, 0xD8B07A)
            fb.tri(x, y + 2, x + sx * 24, y + 6, x + sx * 17, y + 24 - 8 * w, 0xA87A4E)
            fb.disc(x + sx * 23, y - 4 - 14 * w, 5, 0x5A3A2A)
            fb.line(x + 6 * g, y - 12, x + (12 + sx * 6) * g, y - 24, 0xF0D8A8, 2)
        fb.rrect(int(x - 7), int(y - 14), 14, 32, 7, 0x7A5638)
        fb.disc(x, y - 13, 7, 0xE8D0A0)
        fb.disc(x + 3 * g, y - 14, 2.5, 0xFF5A3A)
    elif kind == DRIP:
        hot = lv in (5, 7)
        c = 0xFFA03A if hot else (0xBFEFFF if lv != 2 else acc)
        if u < .45:
            k = u / .45
            fb.disc(x, y - 6, 4 + 6 * k, c)
            if k > .75:
                fb.glow(x, y - 4, 30, c, 150)
        elif r:
            fb.tri(x - 9, y, x + 9, y, x, y - 28, c)
            fb.disc(x, y, 10, c)
            fb.disc(x - 3, y - 1, 3, 0xFFFFFF)
    elif kind == SAW:                       # the mine's saw, still at it
        cog(fb, x, y, 19, 10, 0xC9CFD8, 0x2A2220, t * 9)
        fb.disc(x, y, 8, 0xFF5A3A)
        fb.disc(x - 2, y - 2, 3, 0xFFE0C0)
        fb.glow(x, y, 46, 0x902A10, 150)
    elif kind == LEAPER:
        if not r:
            return
        wet = lv in (3, 6)
        c, c2 = (0x5AD0F0, 0xDFFBFF) if wet else (0xFF6A1A, 0xFFE58A)
        up = 1 if u < .25 else -1
        for j in range(4):
            fb.disc(x + 3 * sin(t * 20 + j), y + up * j * 11, 13 - j * 3, c, 220 - j * 45)
        fb.glow(x, y, 60, scale(c, 0.6), 170)
        fb.disc(x, y, 14, c)
        fb.disc(x, y - 2, 8, c2)
        for j in (-1, 1):
            fb.disc(x + j * 5, y - 3, 2.5, 0x301008)
    elif kind == WISP:
        cx, cy = x - f[3] * T * cos(u * 6.2832), y - f[3] * T * sin(u * 6.2832)
        for j in range(1, 6):
            b = (u - j * .018) * 6.2832
            fb.disc(cx + f[3] * T * cos(b), cy + f[3] * T * sin(b), 14 - j * 2, acc, 150 - j * 26)
        fb.glow(x, y, 66, scale(acc, 0.6), 190)
        fb.disc(x, y, 14, mix(acc, 0xFFFFFF, .4))
        for j in (-1, 1):
            fb.rrect(int(x + j * 5 - 2), int(y - 6), 4, 9, 2, 0x201030)
    else:                                   # LURKER: a shell with a temper
        still = u < .4
        o = clamp((u - .25) / .15, 0, 1) if still else 1.0
        y += 25
        for j in (-1, 0, 1):
            q = 0 if still else sin(t * 26 + j) * 5
            fb.line(x + j * 12, y - 8, x + j * 19 + q, y, 0x9A5A40, 5)
        fb.disc(x, y - 16, 21, 0x5A7A8A)
        fb.rect(int(x - 22), int(y - 8), 44, 5, 0x35505E)
        for j in range(3):
            fb.disc(x - 11 + j * 11, y - 25 + abs(j - 1) * 5, 4, 0x9AC0C8)
        for j in (-1, 1):
            fb.disc(x + j * 8, y - 12, 6, 0x12202A)
            if o > 0:
                fb.disc(x + j * 8, y - 12, 4 * o + .5, 0xFF5A3A if o > .7 else 0xFFD23F)
        if o > .7:
            fb.glow(x, y - 12, 50, 0xA02A10, 150)


# --- the things --------------------------------------------------------------

def gem(fb, x, y, t, c):
    w = 11 * abs(cos(t * 2.4 + x * .01)) + 2.5
    y += 3 * sin(t * 3 + x)
    fb.quad(x, y - 15, x + w, y, x, y + 15, x - w, y, c)
    fb.tri(x, y - 15, x + w, y, x, y + 2, mix(c, 0xFFFFFF, .75))
    fb.tri(x, y + 15, x - w, y, x, y + 2, scale(c, .55))


def relic(fb, x, y, t, k):
    """Something left down there long ago: a dish, a mask, a star, a bell."""
    y += 3 * sin(t * 2)
    fb.glow(x, y, 62, 0xB07A20, 130 + int(50 * sin(t * 3)))
    G, L, D = 0xF0B840, 0xFFE9A8, 0x9A6418
    k %= 4
    if k == 0:
        fb.disc(x, y, 20, G)
        fb.ring(x, y, 20, 4, L)
        fb.ring(x, y, 11, 3, D)
        fb.disc(x, y, 5, 0x4FE0D0)
    elif k == 1:
        fb.rrect(int(x - 16), int(y - 20), 32, 34, 12, G)
        fb.tri(x - 14, y + 8, x + 14, y + 8, x, y + 24, G)
        for j in (-1, 1):
            fb.disc(x + j * 7, y - 5, 5, 0x302010)
            fb.disc(x + j * 7, y - 5, 2, 0x4FE0D0)
        fb.rect(int(x - 6), int(y + 7), 12, 3, D)
        fb.rect(int(x - 14), int(y - 18), 28, 4, L)
    elif k == 2:
        for j in range(5):
            a = j * 1.2566 - 1.5708
            fb.tri(x + 23 * cos(a), y + 23 * sin(a), x + 10 * cos(a + .8), y + 10 * sin(a + .8), x + 10 * cos(a - .8),
                   y + 10 * sin(a - .8), G if j & 1 else L)
        fb.disc(x, y, 9, 0x4FE0D0)
    else:
        fb.quad(x - 8, y - 18, x + 8, y - 18, x + 18, y + 12, x - 18, y + 12, G)
        fb.quad(x - 8, y - 18, x - 2, y - 18, x - 7, y + 12, x - 18, y + 12, L)
        fb.rrect(int(x - 21), int(y + 10), 42, 7, 3, D)
        fb.disc(x, y + 20, 5, 0x4FE0D0)


BIRD = (0xFFD23F, 0xFFA04A, 0xFFF08A, 0x9AD8FF, 0xC8F07A, 0xFF7A5A, 0x6AE0D0, 0xE8A8FF)


def bird(fb, x, y, t, k, glad=False):
    """One of the eight canaries; glad ones hop and flap."""
    c = BIRD[k]
    b = abs(sin(t * 6)) * 12 if glad else 0
    y -= b
    fb.glow(x, y, 44, scale(c, .4), 150)
    for j in (-1, 1):
        fb.line(x + j * 4, y + 12, x + j * 5, y + 23 + (0 if b < 2 else -3), 0xD8803A, 2.5)
    fb.tri(x - 12, y + 2, x - 14, y + 10, x - 31, y + 1 + 3 * sin(t * 5), scale(c, .7))
    fb.disc(x, y + 1, 15, c)
    fb.disc(x + 8, y - 11, 11, c)
    fb.disc(x + 3, y + 5, 9, mix(c, 0xFFFFFF, .5))
    fb.tri(x + 17, y - 14, x + 17, y - 6, x + 27, y - 9, 0xE8803A)
    if (t * .7 + k * .3) % 1 < .06:
        fb.rect(int(x + 8), int(y - 13), 5, 2, 0x201018)
    else:
        fb.disc(x + 11, y - 12, 2.6, 0x201018)
    w = 14 * sin(t * 24) if b > 2 else 4
    fb.tri(x - 1, y - 5, x + 7, y + 4, x - 15, y + 5 - w, scale(c, .78))
    fb.line(x + 6, y - 21, x + 3, y - 27, c, 3)


def beacon(fb, x, y, t, lit):
    """A lantern on a post; y is the ground."""
    fb.rect(int(x - 4), int(y - 84), 8, 84, 0x7A5230)
    fb.rect(int(x - 4), int(y - 84), 3, 84, 0xA87A48)
    fb.line(x - 4, y - 78, x + 22, y - 86, 0x7A5230, 6)
    fb.line(x + 18, y - 85, x + 18, y - 76, 0x9AA0A8, 2)
    x += 18
    if lit:
        fb.glow(x, y - 62, 84 + 8 * sin(t * 4), 0xA06A20, 210)
    fb.tri(x - 11, y - 72, x + 11, y - 72, x, y - 81, 0x59606C)
    fb.rrect(int(x - 9), int(y - 73), 18, 22, 4, 0xFFC95A if lit else 0x4A5058)
    if lit:
        fb.disc(x, y - 61 + sin(t * 9), 5.5, 0xFFF8D8)
    fb.rect(int(x - 11), int(y - 52), 22, 4, 0x59606C)


def lift(fb, x, y, w, t):
    fb.rect(int(x), int(y), int(w), 14, 0x8A6A3A)
    fb.rect(int(x), int(y), int(w), 4, 0xFFD98A)
    for k in range(3):
        cog(fb, x + w * (k + .5) / 3, y + 15, 9, 7, 0xB08A4A, 0x2A2220, (x + y) * .05 * (1 if k & 1 else -1))


def pod(fb, x, y, t, k=1.0):
    """A seed as large as a head, full of light and lighter than air."""
    s = sin(t * 2.2) * 2
    fb.glow(x, y, 78 * k, 0x8A4A20, 170)
    for j in (-1, 0, 1):
        fb.line(x + j * 9 * k, y + 20 * k, x + j * 4 * k + s, y + 44 * k, 0x9AC07A, 2.5)
    fb.disc(x, y, 27 * k, 0xE0703A)
    fb.disc(x, y - 2 * k, 23 * k, 0xFF9A4A)
    for j in (-1, 0, 1):
        fb.line(x + j * 5 * k, y - 24 * k, x + j * 15 * k, y + 14 * k, 0xFFD08A, 2)
    fb.disc(x - 9 * k, y - 11 * k, 6 * k, 0xFFF4D0)
    fb.tri(x - 8 * k, y - 24 * k, x + 8 * k, y - 24 * k, x + s, y - 38 * k, 0x6FAE5A)
    fb.rrect(int(x - 13 * k + s), int(y + 41 * k), int(26 * k), int(6 * k), 3, 0xD8F0A8)


def cart(fb, x, y, roll):
    """y is the rail."""
    fb.quad(x - 34, y - 36, x + 34, y - 36, x + 26, y - 10, x - 26, y - 10, 0x8A4A30)
    fb.quad(x - 34, y - 36, x - 24, y - 36, x - 18, y - 10, x - 26, y - 10, 0xC07A50)
    fb.rrect(int(x - 37), int(y - 40), 74, 7, 3, 0xD8DCE4)
    for j in (-1, 1):
        wx = x + j * 17
        fb.disc(wx, y - 10, 10, 0x2A3040)
        fb.ring(wx, y - 10, 10, 3, 0xB8C0CC)
        fb.line(wx - 7 * cos(roll), y - 10 - 7 * sin(roll), wx + 7 * cos(roll), y - 10 + 7 * sin(roll), 0xB8C0CC, 2)


def cap(fb, x, y, squash, c):
    """A round cap to jump on; (x, y) is the middle of its top."""
    h = 1 - squash * .55
    y += squash * 14
    for j in range(5):
        w = 38 - j * j * 1.5
        fb.rrect(int(x - w), int(y + (18 - j * 4.6) * h), int(2 * w), 11, 5, mix(scale(c, .7), c, j / 4))
    for j in (-1, 0, 1):
        fb.disc(x + j * 20, y + (8 + abs(j) * 5) * h, 4.5, 0xFFF4E0)


def heart(fb, x, y, t, k=1.0):
    """What the mountain is warmed by, from inside."""
    p = 1 + .08 * sin(t * 2.6) + .05 * sin(t * 5.2)
    fb.glow(x, y, 330 * k * p, 0x7A3A70, 200)
    fb.glow(x, y, 170 * k * p, 0xC08030, 220)
    for j in range(12):
        a = j * .5236 + t * .25
        l = (118 if j & 1 else 84) * k * p
        fb.tri(x + l * cos(a), y + l * sin(a), x + 34 * k * cos(a + .3), y + 34 * k * sin(a + .3),
               x + 34 * k * cos(a - .3), y + 34 * k * sin(a - .3), 0xFFB45A, 130)
    fb.disc(x, y, 44 * k * p, 0xFF9A5A)
    fb.disc(x, y, 36 * k * p, 0xFFD88A)
    fb.disc(x - 6 * k, y - 8 * k, 20 * k * p, 0xFFF8E0)
