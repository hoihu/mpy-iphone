"""HALCYON station: its plan, and every wall, beam and crate in it. Read by
light_blender.py (which works out the light) and pack.py (which writes it for
the game). x east, y up, z south; the player goes north. The plan lies on a
grid of 25 cm."""
import math
import numpy as np
from kit import Mesh, V, rot, move, size, unit

# where the star stands (towards it), and the zones: rooms and the ways between
STAR = unit((-.60, .46, -.66))
ZONES = [
    dict(name="dock", rects=[(-11, -16, 11, 0)], h=7.0, room=1),
    dict(name="way0", rects=[(-1.75, -21.5, 1.75, -16), (-1.75, -25, 12.5, -21.5), (9, -31, 12.5, -25)], h=3.5, room=0),
    dict(name="assembly", rects=[(0, -49, 22, -31)], h=6.25, room=1),
    dict(name="way1", rects=[(-8, -41.75, 0, -38.25), (-8, -56, -4.5, -41.75)], h=3.5, room=0),
    dict(name="gallery", rects=[(-22, -69, 8, -56)], h=5.5, room=1),
    dict(name="way2", rects=[(-30, -64.25, -22, -60.75), (-30, -76, -26.5, -64.25)], h=3.5, room=0),
    dict(name="reactor", rects=[(-42.25, -104, -14.25, -76)], h=13.0, room=1, cut=8.0),
]
# doors: x, z, along x (1) or z (0), zone before, zone after
DOORS = [(0, -16, 1, 0, 1), (10.75, -31, 1, 1, 2), (0, -40, 0, 2, 3), (-6.25, -56, 1, 3, 4), (-22, -62.5, 0, 4, 5), (-28.25, -76, 1, 5, 6)]
DW, DH = 1.5, 3.0                       # half a door's width, its height
CORE = (-28.25, 5.4, -90.0, 1.25)       # the reactor's heart


class Zone:
    def __init__(self, i):
        self.i, z = i, ZONES[i]
        self.name, self.rects, self.h, self.room, self.cut = z["name"], z["rects"], z["h"], z["room"], z.get("cut", 0)
        self.m = Mesh()
        self.lamps = []         # x y z, half length along x, along z, bank (0, 1)
        self.windows = []       # four corners (seen from inside, against the clock), normal
        self.red = []           # emergency lamps: x y z, normal
        self.solid = []         # x0 z0 x1 z1 height
        self.plugs = []         # quads that keep the light in while baking
        self.spawn = []         # x y z kind (0 in the air, 1 on the floor)
        self.cells = []         # fuel cells: x z
        self.x0 = min(r[0] for r in self.rects); self.z0 = min(r[1] for r in self.rects)
        self.x1 = max(r[2] for r in self.rects); self.z1 = max(r[3] for r in self.rects)
        getattr(self, "make_" + ("way" if not self.room else self.name))()

    # --- walls: built in their own frame: x along, y up, z into the room

    def edges(self):
        """outline of the rectangles' union: (a, b), the inside on b's left when seen from above ... as wall() wants it"""
        out = []
        def inside(x, z):
            return any(r[0] < x < r[2] and r[1] < z < r[3] for r in self.rects)
        for x0, z0, x1, z1 in self.rects:
            for ax, fix, lo, hi, d in ((0, z0, x0, x1, 1), (0, z1, x0, x1, -1), (1, x0, z0, z1, 1), (1, x1, z0, z1, -1)):
                run = None
                q = lo
                while q <= hi + 1e-6:
                    p = (q + .125, fix - d * .05) if ax == 0 else (fix - d * .05, q + .125)
                    free = q < hi - 1e-6 and not inside(*p)
                    if free and run is None: run = q
                    if not free and run is not None:
                        a, b = ((run, fix), (q, fix)) if ax == 0 else ((fix, run), (fix, q))
                        n = V(0, 0, d) if ax == 0 else V(d, 0, 0)
                        # x along the wall = up x normal
                        t = np.cross(V(0, 1, 0), n)
                        A, B = V(a[0], 0, a[1]), V(b[0], 0, b[1])
                        if np.dot(B - A, t) < 0: A, B = B, A
                        out.append((A, B)); run = None
                    q += .25
        return out

    def frame(self, a, b):
        t = unit(b - a); n = np.cross(t, V(0, 1, 0))
        m = np.eye(4); m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = t, (0, 1, 0), n, a
        return m, np.linalg.norm(b - a)

    def openings(self, fr, L):
        inv = np.linalg.inv(fr); out = []
        for i, (x, z, ax, za, zb) in enumerate(DOORS):
            if self.i in (za, zb):
                p = inv @ V(x, 0, z, 1)
                if abs(p[2]) < .1 and -.01 <= p[0] <= L + .01:
                    out.append((p[0] - DW, p[0] + DW, 0, DH))
        return out

    def panels(self, L, h, holes, mat="wall", step=4., y0=0., z=0.):
        m = self.m
        us = sorted({0, L, *[u for q in holes for u in q[:2]], *np.arange(step, L - .5, step)})
        ys = sorted({y0, h, *[y for q in holes for y in q[2:]], *([4.] if h > 4.6 else [])})
        for a, b in zip(us[:-1], us[1:]):
            for c, d in zip(ys[:-1], ys[1:]):
                x, y = (a + b) / 2, (c + d) / 2
                if b - a < 1e-6 or d <= y0 or any(q[0] < x < q[1] and q[2] < y < q[3] for q in holes):
                    continue
                # the sheet is 4 m high, its foot on the floor
                P = np.array([[(a, c, z), (a, d, z)], [(b, c, z), (b, d, z)]], float)
                w = m.stack[-1] @ V(0, 0, 0, 1)
                off = (w[0] * 1.7 + w[2] * 2.3) // 1
                uv = np.array([[(a + off, 4 - c), (a + off, 4 - d)], [(b + off, 4 - c), (b + off, 4 - d)]], float)
                m.grid(P, np.broadcast_to(V(0, 0, 1), P.shape), mat, T=V(1, 0, 0), uv=uv)

    def doorframe(self, u, deep=.32):
        m = self.m
        for s in (-1, 1):
            a, b = sorted((u + s * DW, u + s * (DW + .42)))
            m.box(a, 0, -.02, b, DH + .1, deep, "dark", .05, skip="yz")
            a, b = sorted((u + s * (DW + .10), u + s * (DW + .30)))
            m.box(a, .25, deep - .02, b, DH - .2, deep + .05, "hazard", .015, skip="z")
        m.box(u - DW - .42, DH, -.02, u + DW + .42, DH + .42, deep + .02, "dark", .05, skip="z")
        m.box(u - .8, DH + .10, deep, u + .8, DH + .32, deep + .05, "trim", .015, skip="z")

    def kick(self, L, holes, d=.13, h=.28):
        q = 0.
        cuts = sorted((max(0, a - .42), min(L, b + .42)) for a, b, c, e in holes if c < .1)
        for a, b in cuts + [(L, L)]:
            if a - q > .3: self.m.box(q, 0, 0, a, h, d, "dark", .035, skip="zy" + ("x" if q == 0 else "") + ("X" if a == L else ""))
            q = b

    def window(self, a, b, c, d, fr):
        """an opening a..b, c..d in the wall whose frame is on top of the stack"""
        m = self.m; z = -.55
        def q(*p): m.quad(*p, "dark")
        q((a, c, 0), (b, c, 0), (b, c, z), (a, c, z)); q((a, d, z), (b, d, z), (b, d, 0), (a, d, 0))
        q((a, c, 0), (a, c, z), (a, d, z), (a, d, 0)); q((b, c, z), (b, c, 0), (b, d, 0), (b, d, z))
        t = .11
        for r in ((a - t, c - t, b + t, c), (a - t, d, b + t, d + t), (a - t, c, a, d), (b, c, b + t, d)):
            m.box(r[0], r[1], 0, r[2], r[3], .09, "trim", .02, skip="z")
        n = max(1, round((b - a) / 2.2))
        for i in range(1, n):
            u = a + (b - a) * i / n
            m.box(u - .05, c, z, u + .05, d, -.14, "dark", .02, skip="yYz")
        w = [(a, c, z), (b, c, z), (b, d, z), (a, d, z)]
        self.windows.append(([(fr @ V(*p, 1))[:3] for p in w], fr[:3, 2].copy()))

    def redlamp(self, u, y, fr):
        self.m.box(u - .13, y - .07, 0, u + .13, y + .07, .07, "dark", .015, skip="z")
        p = fr @ V(u, y, .075, 1)
        self.red.append((p[:3], fr[:3, 2].copy()))

    def lamp(self, x, y, z, hx, hz, bank, drop=.0):
        """a fitting that hangs at y (its lower side), lit side down"""
        m = self.m; f = .07
        m.box(x - hx - f, y, z - hz - f, x + hx + f, y + .16, z + hz + f, "dark", .03, skip="y")
        # the rim round the light
        for r in ((x - hx - f, z - hz - f, x + hx + f, z - hz), (x - hx - f, z + hz, x + hx + f, z + hz + f), (x - hx - f, z - hz, x - hx, z + hz), (x + hx, z - hz, x + hx + f, z + hz)):
            m.box(r[0], y - .035, r[1], r[2], y, r[3], "trim", .01, skip="Y")
        for s in (-1, 1):
            if drop > .02:
                q = (x + s * hx * .8, z) if hx > hz else (x, z + s * hz * .8)
                m.pipe((q[0], y + .16, q[1]), (q[0], y + .16 + drop, q[1]), .018, "trim", 5)
        self.lamps.append((x, y, z, hx, hz, bank))

    # --- things

    def block(self, x0, z0, x1, z1, h):
        self.solid.append((min(x0, x1), min(z0, z1), max(x0, x1), max(z0, z1), h))

    def crate(self, x, z, w, d, h, col, y=0., solid=True):
        m = self.m; a, b, c, e = x - w / 2, z - d / 2, x + w / 2, z + d / 2
        m.paint(col)
        m.box(a + .035, y + .03, b + .035, c - .035, y + h - .03, e - .035, "hull", .02, skip="y")
        m.paint((1, 1, 1))
        p = .10
        for u in (a, c - p):
            for v in (b, e - p):
                m.box(u, y, v, u + p, y + h, v + p, "dark", .018, skip="y")
        for v in (b, e - .06):
            m.box(a + p, y + h - .11, v, c - p, y + h, v + .06, "dark", .015, skip="xX")
            m.box(a + p, y, v, c - p, y + .10, v + .06, "dark", .015, skip="yxX")
        for u in (a, c - .06):
            m.box(u, y + h - .11, b + p, u + .06, y + h, e - p, "dark", .015, skip="zZ")
            m.box(u, y, b + p, u + .06, y + .10, e - p, "dark", .015, skip="yzZ")
        if solid: self.block(a, b, c, e, y + h)

    def tank(self, x, z, r, h, col):
        m = self.m
        with m.push(move(x, 0, z)):
            m.lathe([(r * 1.04, 0), (r * 1.04, .22), (r * .93, .30)], "dark", 20)
            m.paint(col)
            m.lathe([(r * .93, .28), (r, .40), (r, h - r * .62), (r * .93, h - r * .34), (r * .70, h - r * .12), (r * .35, h - .01), (.02, h)], "hull", 20, crease=60)
            m.paint((1, 1, 1))
            for y in (h * .30, h * .62):
                m.torus(r + .005, .035, "trim", 20, 6)
                m.g[-1]["p"][..., 1] += y
        k = r * .85
        self.block(x - k, z - k, x + k, z + k, h)

    def console(self, x, z, yaw):
        m = self.m
        with m.push(move(x, 0, z), rot("y", yaw)):
            m.box(-.75, 0, -.30, .75, .80, .25, "dark", .03, skip="y")
            m.quad((-.75, .80, .42), (.75, .80, .42), (.75, 1.18, -.12), (-.75, 1.18, -.12), "trim")
            m.quad((-.75, .72, .42), (.75, .72, .42), (.75, .80, .42), (-.75, .80, .42), "trim")
            m.quad((-.75, .72, .24), (.75, .72, .24), (.75, .72, .42), (-.75, .72, .42), "dark", n=(0, -1, 0))
            m.quad((.75, .72, .42), (.75, .80, -.12), (.75, 1.18, -.12), (.75, .80, .42), "dark"); m.quad((-.75, .80, -.12), (-.75, .72, .42), (-.75, .80, .42), (-.75, 1.18, -.12), "dark")
            m.quad((.75, 0, -.30), (-.75, 0, -.30), (-.75, 1.18, -.12), (.75, 1.18, -.12), "dark")
            m.paint((.16, .55, .75))
            for a, b in ((-.66, -.10), (-.02, .30)):
                n = unit((0, .54, .38)); o = n * .006
                m.quad(V(a, .845, .356) + o, V(b, .845, .356) + o, V(b, 1.12, -.035) + o, V(a, 1.12, -.035) + o, "glow")
            m.paint((.9, .35, .05))
            for i in range(4):
                o = n * .008; u = .38 + (i % 2) * .15; w = .06 + (i // 2) * .45
                p = lambda s, t: V(u + s, .80 + .38 * t, .42 - .54 * t) + o
                m.quad(p(0, w), p(.09, w), p(.09, w + .18), p(0, w + .18), "glow")
            m.paint((1, 1, 1))
        c, s = abs(math.cos(math.radians(yaw))), abs(math.sin(math.radians(yaw)))
        w, d = .75 * c + .35 * s, .75 * s + .35 * c
        self.block(x - w, z - d, x + w, z + d, 1.1)

    def flooring(self, step=4.):
        m = self.m
        for x0, z0, x1, z1 in self.rects:
            xs = [*np.arange(x0, x1 - .5, step), x1]; zs = [*np.arange(z0, z1 - .5, step), z1]
            for a, b in zip(xs[:-1], xs[1:]):
                for c, d in zip(zs[:-1], zs[1:]):
                    m.quad((a, 0, d), (b, 0, d), (b, 0, c), (a, 0, c), "floor", T=V(1, 0, 0))

    def ceiling(self, h, step=4., mat="ceil"):
        m = self.m
        for x0, z0, x1, z1 in self.rects:
            xs = [*np.arange(x0, x1 - .5, step), x1]; zs = [*np.arange(z0, z1 - .5, step), z1]
            for a, b in zip(xs[:-1], xs[1:]):
                for c, d in zip(zs[:-1], zs[1:]):
                    m.quad((a, h, c), (b, h, c), (b, h, d), (a, h, d), mat, T=V(1, 0, 0))

    def hall_wall(self, a, b, holes=(), ribs=4., pipes=True, windows=(), red=()):
        m = self.m; fr, L = self.frame(a, b); h = self.h
        with m.push(fr):
            hs = [*holes, *self.openings(fr, L)]
            self.panels(L, h, [*hs, *windows])
            self.kick(L, hs)
            taken = [(q[0] - .5, q[1] + .5) for q in hs] + [(q[0] - .1, q[1] + .1) for q in windows]
            us = [u for u in np.arange(0, L + .1, ribs) if not any(p < u < q for p, q in taken)]
            for u in us:
                w, d = .22, .30
                m.box(u - w, 0, -.05, u + w, h, d, "dark", .06, skip="yYz")
                m.box(u - .09, .5, d - .01, u + .09, 3.9, d + .07, "trim", .025, skip="z")
            if h > 5:
                m.box(0, 4.02, 0, L, 4.24, .22, "trim", .04, skip="zxX")
                if pipes:
                    m.pipe((0, 4.62, .17), (L, 4.62, .17), .085, "trim", 8); m.pipe((0, 4.86, .13), (L, 4.86, .13), .05, "dark", 6)
            for q in self.openings(fr, L):
                self.doorframe((q[0] + q[1]) / 2)
                x = (q[0] + q[1]) / 2
                self.plugs.append([(fr @ V(*p, 1))[:3] for p in ((x - DW, 0, -.02), (x + DW, 0, -.02), (x + DW, DH, -.02), (x - DW, DH, -.02))])
            for w in windows:
                self.window(*w, fr)
            for u, y in red:
                self.redlamp(u, y, fr)

    def make_way(self):
        """a way: frames every 2 m, slanted under the ceiling"""
        m = self.m; h = self.h; self.flooring(3.5); self.ceiling(h, 3.5)
        n = 0
        for a, b in self.edges():
            fr, L = self.frame(a, b)
            with m.push(fr):
                hs = self.openings(fr, L)
                self.panels(L, h, hs)
                self.kick(L, hs, .16, .24)
                for q in hs:
                    self.doorframe((q[0] + q[1]) / 2, .22)
                    x = (q[0] + q[1]) / 2
                    self.plugs.append([(fr @ V(*p, 1))[:3] for p in ((x - DW, 0, -.02), (x + DW, 0, -.02), (x + DW, DH, -.02), (x - DW, DH, -.02))])
                if not hs:
                    # the slope under the ceiling, and the frames
                    m.quad((0, 2.75, .02), (L, 2.75, .02), (L, h, .62), (0, h, .62), "dark", n=(0, -.62, .78))
                    for u in np.arange(1.0, L - .3, 2.):
                        m.box(u - .14, 0, -.02, u + .14, 2.75, .17, "dark", .04, skip="yYz")
                        with m.push(move(0, 2.72, .02), rot("x", 38.5)):
                            m.box(u - .14, 0, 0, u + .14, .99, .15, "dark", .04, skip="yYz")
                        m.box(u - .05, .5, .165, u + .05, 2.4, .20, "trim", .012, skip="z")
                    m.pipe((0, 2.52, .10), (L, 2.52, .10), .05, "trim", 7)
                    if L > 4 and n % 2 == 0:
                        self.redlamp(L / 2 + 1.0 if L > 5 else L / 2, 2.2, fr)
                    n += 1
        for r in self.rects:
            w, d = r[2] - r[0], r[3] - r[1]
            k = max(1, int(max(w, d) // 3.2))
            for i in range(k):
                t = (i + .5) / k
                x, z = (r[0] + w * t, (r[1] + r[3]) / 2) if w > d else ((r[0] + r[2]) / 2, r[1] + d * t)
                if any(q is not r and q[0] < x < q[2] and q[1] < z < q[3] for q in self.rects[:self.rects.index(r)]): continue
                self.lamp(x, h - .2, z, .75 if w > d else .16, .16 if w > d else .75, 0)

    def make_dock(self):
        m = self.m; h = self.h; self.flooring(); self.ceiling(h)
        S, E, N, W = ((V(11, 0, 0), V(-11, 0, 0)), (V(11, 0, -16), V(11, 0, 0)), (V(-11, 0, -16), V(11, 0, -16)), (V(-11, 0, 0), V(-11, 0, -16)))
        self.hall_wall(*N, red=((6.0, 3.4), (16, 3.4)))
        self.hall_wall(*S, red=((6.0, 3.4), (16, 3.4)))
        self.hall_wall(*E, red=((6.0, 3.4), (10, 3.4)))
        self.hall_wall(*W, windows=((2.5, 13.5, 1.0, 5.2),), pipes=False)
        # the great door the ships came through, shut
        with m.push(move(11, 0, -8), rot("y", -90)):
            m.box(-3.6, 0, .02, 3.6, 4.6, .16, "dark", .05, skip="yz")
            for i in range(4):
                m.box(-3.4, .25 + i * 1.07, .14, 3.4, 1.20 + i * 1.07, .24, "wall", .06, skip="z")
            for s in (-1, 1):
                m.box(s * 3.75 - .28, 0, 0, s * 3.75 + .28, 4.9, .45, "hazard", .06, skip="yz")
            m.box(-4.03, 4.6, 0, 4.03, 5.05, .5, "dark", .06, skip="z")
        self.block(10.5, -12.25, 11, -3.75, 5)
        # girders, a crane
        for z in (-3, -8, -13):
            m.box(-11, h - .55, z - .16, 11, h - .30, z + .16, "dark", .04, skip="xX"); m.box(-11, h - .30, z - .06, 11, h, z + .06, "dark", .02, skip="xXY")
        for x in (-6.2, 6.2):
            m.box(x - .14, h - .95, -16, x + .14, h - .55, 0, "hazard", .03, skip="zZ")
        m.box(-6.4, h - 1.25, -10.6, 6.4, h - .95, -10.1, "dark", .05); m.box(1.4, h - 1.75, -10.95, 2.6, h - 1.2, -9.75, "trim", .08)
        m.pipe((2, h - 1.75, -10.35), (2, h - 3.1, -10.35), .03, "trim", 6)
        with m.push(move(2, h - 3.3, -10.35)):
            m.torus(.16, .04, "trim", 12, 6); m.g[-1]["n"] = m.g[-1]["n"]
        for x, z, b in ((-7.5, -4, 0), (-7.5, -12, 0), (0, -5.5, 0), (7.5, -4, 1), (7.5, -12, 1), (0, -13.6, 1)):
            self.lamp(x, h - .95, z, 1.3, .24, b, .4)
        for x in (-10.4, 10.4):
            m.pipe((x, 5.6, -16), (x, 5.6, 0), .16, "trim", 10)
        # cargo
        BLUE, SAND, RED, GREY = (.10, .20, .34), (.55, .42, .24), (.45, .08, .05), (.42, .44, .46)
        self.crate(-5.5, -9.5, 2, 1.5, 1.5, BLUE); self.crate(-5.75, -9.5, 1.5, 1.0, 1.0, SAND, 1.5, False)
        self.crate(-7.0, -6.0, 1.5, 1.5, 1.5, RED); self.crate(4.5, -6.5, 2.5, 1.5, 1.5, GREY); self.crate(4.0, -4.5, 1.5, 1.5, 1.0, BLUE)
        self.crate(7.5, -14.5, 1.5, 1.5, 1.5, SAND); self.crate(9.5, -14.75, 1.5, 1.5, 2.5, BLUE); self.crate(-9.0, -14.75, 2, 1.5, 2.0, GREY)
        self.crate(4.75, -12, 1.0, 1.0, 1.0, RED); self.crate(-1.5, -10.25, 1.5, 1.0, 1.0, SAND)
        self.tank(9.5, -1.6, .85, 3.2, (.62, .60, .55)); self.tank(7.4, -1.4, .85, 3.2, (.62, .60, .55))
        self.console(-9.4, -1.6, 125)
        # a yellow line to walk by, and the landing mark
        for r in ((-1.9, -16, -1.75, 0), (1.75, -16, 1.9, 0)):
            m.paint((1, 1, 1)); m.box(r[0], 0, r[1], r[2], .006, r[3], "hazard", 0, skip="yxXzZ")
        self.cells = [(-3.5, -12.5), (6.25, -9.25), (-8.0, -10.5)]
        self.spawn = [(-8, 4, -8, 0), (8, 4, -9, 0), (0, 4.6, -13, 0), (-3, 4.4, -14, 0), (5, 4, -14, 0), (-9, 0, -12, 1), (8.5, 0, -11, 1), (0, 0, -14, 1), (3, 0, -14.5, 1)]

    def make_assembly(self):
        m = self.m; h = self.h; self.flooring()
        x0, z0, x1, z1 = self.rects[0]
        # the roof has three slits to the star
        slits = [(4.5, 6.0), (10.25, 11.75), (16.0, 17.5)]
        xs = [x0, *[q for s in slits for q in s], x1]
        for i, (a, b) in enumerate(zip(xs[:-1], xs[1:])):
            for c, d in ((-49, -46.5), (-46.5, -42), (-42, -38), (-38, -33.5), (-33.5, -31)):
                if i % 2 == 0 or c == -49 or d == -31:
                    m.quad((a, h, c), (b, h, c), (b, h, d), (a, h, d), "ceil", T=V(1, 0, 0))
        for a, b in slits:
            c, d, t = -46.5, -33.5, h + .7
            m.quad((a, h, d), (a, h, c), (a, t, c), (a, t, d), "dark"); m.quad((b, h, c), (b, h, d), (b, t, d), (b, t, c), "dark")
            m.quad((a, h, c), (b, h, c), (b, t, c), (a, t, c), "dark"); m.quad((b, h, d), (a, h, d), (a, t, d), (b, t, d), "dark")
            for i in range(1, 6):
                z = c + (d - c) * i / 6
                m.box(a, h + .1, z - .06, b, h + .4, z + .06, "dark", .02, skip="xX")
            for r in ((a - .12, c - .12, a, d + .12), (b, c - .12, b + .12, d + .12), (a, c - .12, b, c), (a, d, b, d + .12)):
                m.box(r[0], h - .08, r[1], r[2], h, r[3], "trim", .02, skip="Y")
            self.windows.append(([V(a, t, c), V(b, t, c), V(b, t, d), V(a, t, d)], V(0, -1, 0)))
        N, E, S, W = ((V(0, 0, -49), V(22, 0, -49)), (V(22, 0, -49), V(22, 0, -31)), (V(22, 0, -31), V(0, 0, -31)), (V(0, 0, -31), V(0, 0, -49)))
        self.hall_wall(*N, red=((6, 3.4), (14, 3.4))); self.hall_wall(*E, red=((6, 3.4), (10, 3.4))); self.hall_wall(*S, red=((2, 3.4), (18, 3.4))); self.hall_wall(*W, red=((2, 3.4), (14, 3.4)))
        for z in (-46, -40, -34):
            m.box(0, h - .5, z - .18, 22, h, z + .18, "dark", .05, skip="xXY")
        # columns
        for x in (7.5, 14.5):
            for z in (-45, -35):
                with m.push(move(x, 0, z), rot("y", 22.5)):
                    m.lathe([(.72, 0), (.72, .35), (.50, .55), (.46, .8), (.46, h - 1.2), (.62, h - .7), (.62, h)], "dark", 8, crease=5)
                    for y in (1.2, 3.1): m.lathe([(.47, y), (.53, y + .04), (.53, y + .22), (.47, y + .26)], "trim", 8, crease=5)
                self.block(x - .5, z - .5, x + .5, z + .5, 7)
        # the line the machines are built on
        m.box(3.5, 0, -40.75, 18.5, .62, -39.25, "dark", .05, skip="y")
        for z in (-40.75, -39.4): m.box(3.4, .55, z, 18.6, .74, z + .15, "trim", .03)
        for i in range(24): m.pipe((3.75 + i * .63, .66, -40.6), (3.75 + i * .63, .66, -39.4), .07, "trim", 7)
        self.block(3.5, -40.75, 18.5, -39.25, .75)
        # arms over it
        for x, s in ((6.5, 1), (11, -1), (15.5, 1)):
            z = -40
            m.box(x - .35, h - 1.1, z - .35, x + .35, h - .5, z + .35, "hazard", .06)
            with m.push(move(x, h - 1.1, z)):
                m.lathe([(.26, -.35), (.30, -.3), (.30, 0)], "trim", 12, caps=True)
                m.paint((.75, .30, .04))
                with m.push(rot("z", s * 38)):
                    m.box(-.15, -1.45, -.17, .15, -.2, .17, "hull", .05)
                    m.paint((1, 1, 1))
                    with m.push(move(0, -1.45, 0), rot("z", -s * 74)):
                        m.pipe((0, 0, -.24), (0, 0, .24), .20, "dark", 12)
                        m.paint((.75, .30, .04)); m.box(-.11, -1.15, -.12, .11, -.1, .12, "hull", .04); m.paint((1, 1, 1))
                        m.lathe([(.02, -1.52), (.05, -1.35), (.10, -1.30), (.10, -1.12)], "trim", 8)
        for x, z, b in ((3, -36.5, 0), (3, -43.5, 0), (11, -36.8, 0), (11, -43.4, 1), (19, -36.5, 1), (19, -43.5, 1)):
            self.lamp(x, h - 1.1, z, .24, 1.2, b, .6)
        BLUE, SAND, GREY = (.10, .20, .34), (.55, .42, .24), (.42, .44, .46)
        self.crate(3, -46.75, 2, 1.5, 1.5, GREY); self.crate(19.5, -34, 1.5, 2, 1.5, BLUE); self.crate(19.5, -34.25, 1.0, 1.0, 1.0, SAND, 1.5, False)
        self.crate(11, -46.5, 2.5, 1.0, 1.0, SAND); self.crate(3.5, -35.5, 1.5, 1.5, 1.0, BLUE); self.crate(18.5, -46.5, 1.5, 1.5, 2.0, GREY)
        self.tank(20.6, -47.6, .8, 3.0, (.45, .10, .06)); self.console(20.9, -40, -90); self.console(14.5, -32, 180)
        self.cells = [(9.0, -34), (13.25, -43.75), (5.25, -43.25), (20.25, -37.5)]
        self.spawn = [(3, 3.8, -47, 0), (19, 3.8, -47, 0), (11, 3.8, -47.5, 0), (20, 3.8, -40, 0), (3, 0, -44.5, 1), (19, 0, -44.5, 1), (11, 0, -44.5, 1), (15.5, 0, -47, 1), (20, 0, -42, 1)]

    def make_gallery(self):
        m = self.m; h = self.h; self.flooring(); self.ceiling(h)
        N, E, S, W = ((V(-22, 0, -69), V(8, 0, -69)), (V(8, 0, -69), V(8, 0, -56)), (V(8, 0, -56), V(-22, 0, -56)), (V(-22, 0, -56), V(-22, 0, -69)))
        self.hall_wall(*N, ribs=6., pipes=False, windows=[(6 * i + .75, 6 * i + 5.25, .75, 4.0) for i in range(5)], red=[(6 * i + .42, 4.6) for i in range(1, 5)])
        self.hall_wall(*S, red=((4, 3.4), (22, 3.4))); self.hall_wall(*E, red=((6, 3.4),)); self.hall_wall(*W, red=((2.0, 3.4), (11, 3.4)))
        for i in range(6):
            x = -22 + i * 6
            if 0 < i < 5: m.box(x - .25, h - .75, -69, x + .25, h, -56, "dark", .08, skip="zZY")
        for i in range(5):
            x = -19 + i * 6
            self.lamp(x, h - .42, -60.2, 1.5, .22, i > 1, .2)
            if i in (0, 2, 4): self.lamp(x, h - .42, -65.8, 1.5, .16, i > 1, .2)
        # benches before the windows, desks, a table with the star on it
        for x in (-16, -4, 2):
            m.box(x - 1.1, .36, -67.1, x + 1.1, .48, -66.4, "trim", .04)
            for s in (-.8, .8): m.box(x + s - .06, 0, -67.0, x + s + .06, .36, -66.5, "dark", .02, skip="yY")
            self.block(x - 1, -67, x + 1, -66.5, .5)
        with m.push(move(-10, 0, -62.5)):
            m.lathe([(1.5, 0), (1.5, .14), (1.02, .34), (.95, .7), (1.35, .92), (1.42, 1.0), (1.42, 1.06), (1.28, 1.08)], "dark", 28, crease=25)
            m.lathe([(1.28, 1.08), (.4, 1.05), (.02, 1.05)], "trim", 28)
            m.paint((.12, .45, .85)); m.torus(1.20, .014, "glow", 28, 4); m.g[-1]["p"][..., 1] += 1.085; m.paint((1, 1, 1))
        self.block(-11.25, -63.75, -8.75, -61.25, 1.1)
        BLUE, SAND, GREY = (.10, .20, .34), (.55, .42, .24), (.42, .44, .46)
        self.console(-16.5, -58.2, 180); self.console(-14.5, -58.2, 180); self.console(3.5, -58.2, 180)
        self.crate(5.75, -65.5, 1.5, 1.5, 1.5, GREY); self.crate(1.5, -61.5, 2, 1.0, 1.0, SAND); self.crate(-19.0, -58.25, 1.5, 1.5, 1.5, BLUE); self.crate(-3.0, -58.0, 1.5, 1.0, 1.5, GREY)
        self.crate(-17, -62.5, 1.0, 2.0, 1.0, SAND)
        self.cells = [(-13.5, -65.5), (-1.25, -64.75), (4.25, -62.0)]
        self.spawn = [(-19, 3.4, -66, 0), (-12, 3.6, -65, 0), (-4, 3.4, -66, 0), (-19, 3.4, -59, 0), (5, 3.4, -67, 0), (-20, 0, -66, 1), (-13, 0, -60, 1), (-6, 0, -66, 1), (-20.5, 0, -61, 1)]

    def make_reactor(self):
        m = self.m; h = self.h
        x0, z0, x1, z1 = self.rects[0]; k = self.cut; cx, cy, cz, cr = CORE
        # eight walls
        P = [(x0 + k, z1), (x0, z1 - k), (x0, z0 + k), (x0 + k, z0), (x1 - k, z0), (x1, z0 + k), (x1, z1 - k), (x1 - k, z1)]
        for i in range(8):
            a, b = P[i], P[(i + 1) % 8]
            self.hall_wall(V(a[0], 0, a[1]), V(b[0], 0, b[1]), ribs=6., red=((3.0, 3.4), (9., 3.4)) if i % 2 == 0 else ((5.6, 3.4),))
        # floor and roof: rings round the core
        n = 8
        R = [1.0, 4.5, 9.0]
        def corner(i, r):
            a = P[i % 8]
            return V(cx + (a[0] - cx) * r, 0, cz + (a[1] - cz) * r)
        for r0, r1 in ((.18, .42), (.42, .70), (.70, 1.0)):
            for i in range(8):
                a, b, c, d = corner(i, r0), corner(i, r1), corner(i + 1, r1), corner(i + 1, r0)
                m.quad(a, b, c, d, "floor", T=V(1, 0, 0), n=(0, 1, 0))
                u = V(0, h, 0)
                m.quad(a + u, d + u, c + u, b + u, "ceil", T=V(1, 0, 0), n=(0, -1, 0))
        with m.push(move(cx, 0, cz)):
            # what holds the core: from below and from above
            m.lathe([(3.5, 0), (3.5, .5), (3.1, .75), (2.7, .85), (2.5, 1.6), (1.7, 2.3), (1.35, 3.1), (1.5, 3.4), (1.5, 3.62)], "dark", 32, crease=28)
            m.lathe([(1.5, 3.62), (1.05, 3.62), (.80, 3.35), (.02, 3.3)], "trim", 32)
            m.lathe([(.02, 7.5), (.80, 7.45), (1.05, 7.2), (1.5, 7.2)], "trim", 32)
            m.lathe([(1.5, 7.2), (1.5, 7.5), (1.3, 7.8), (1.7, 8.8), (2.6, 9.8), (2.9, 11.2), (3.6, h)], "dark", 32, crease=28)
            for y, r in ((.62, 3.42), (9.5, 2.45), (11.4, 3.05)):
                m.torus(r, .09, "trim", 32, 8); m.g[-1]["p"][..., 1] += y
            m.paint((.10, .55, .9))
            for r in (4.3, 7.4):
                m.lathe([(r + .09, .004), (r, .004)], "glow", 48)
            m.lathe([(1.36, 3.08), (1.36, 3.14)], "glow", 32); m.lathe([(2.62, 1.18), (2.60, 1.26)], "glow", 32)
            m.paint((1, 1, 1))
            for i in range(8):
                with m.push(rot("y", i * 45 + 22.5)):
                    # ribs up the foot, and pipes out to the wall
                    m.box(-.16, .5, 1.55, .16, 1.9, 2.95, "trim", .05, skip="y")
                    m.pipe((0, 9.9, 2.4), (0, 10.4, 12.4), .24, "trim", 10); m.pipe((.5, 9.6, 2.3), (.5, 10.0, 12.4), .12, "dark", 8)
                    if i % 2 == 0:
                        with m.push(move(0, 0, 9.0)):
                            # pillars to hide behind
                            m.box(-.75, 0, -.5, .75, .5, .5, "dark", .08, skip="y"); m.box(-.5, .5, -.36, .5, h, .36, "dark", .09, skip="yY")
                            m.box(-.34, .8, .34, .34, 5, .43, "trim", .03, skip="z"); m.box(-.34, .8, -.43, .34, 5, -.34, "trim", .03, skip="Z")
                            m.box(-.60, 5.2, -.46, .60, 5.6, .46, "hazard", .05); m.box(-.62, 8.6, -.48, .62, 9.0, .48, "trim", .05)
        for i in range(0, 8, 2):
            a = math.radians(i * 45 + 22.5); x, z = cx + math.sin(a) * 9, cz + math.cos(a) * 9
            self.block(x - .75, z - .75, x + .75, z + .75, h)
        q = 2.5
        self.block(cx - 3.5, cz - q, cx + 3.5, cz + q, 2); self.block(cx - q, cz - 3.5, cx + q, cz + 3.5, 2)
        # the corners that are walls
        for i in range(int(k / .25)):
            for a, b in ((x0, z0), (x1, z0), (x0, z1), (x1, z1)):
                w = k - (i + .5) * .25; sx, sz = (1 if a == x0 else -1), (1 if b == z0 else -1)
                self.block(a, b + sz * i * .25, a + sx * w, b + sz * (i + 1) * .25, 99)
        for i in range(8):
            a = math.radians(i * 45); x, z = cx + math.sin(a) * 10.4, cz + math.cos(a) * 10.4
            self.lamp(x, 7.2, z, .24 if i % 4 == 2 else 1.1, 1.1 if i % 4 == 2 else .24, i % 2, h - 7.4)
        BLUE, SAND, GREY = (.10, .20, .34), (.55, .42, .24), (.42, .44, .46)
        self.crate(-21, -83, 1.5, 1.5, 1.5, GREY); self.crate(-36, -97.5, 1.5, 2, 1.5, BLUE); self.crate(-19.5, -96, 2, 1.5, 1.0, SAND); self.crate(-37, -84, 1.5, 1.5, 1.0, SAND)
        self.console(-28.25, -102.9, 0); self.console(-41.2, -90, 90)
        self.cells = [(-22.5, -79.5), (-34.25, -79.5), (-16.5, -90), (-39, -93), (-24, -101), (-33.5, -100.5)]
        self.spawn = [(-38, 5, -90, 0), (-18, 5, -90, 0), (-28, 5, -101, 0), (-37, 4.5, -98, 0), (-20, 4.5, -98, 0), (-39, 0, -90, 1), (-17.5, 0, -88, 1), (-28, 0, -100, 1), (-35, 0, -100, 1)]


def zones():
    return [Zone(i) for i in range(len(ZONES))]


if __name__ == "__main__":
    for z in zones():
        z.m.pack(1024 if z.room else 512)
        from kit import weld
        a = weld(z.m.arrays())
        bad = 0
        for k, t in a["tri"].items():
            p = a["p"][t]; f = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]); bad += int(((f * a["n"][t].sum(1)).sum(1) < 0).sum())
        print("%-9s %6d triangles %6d points, %4.1f texels a metre, %d lamps, wrong %d" % (z.name, sum(len(t) for t in a["tri"].values()), len(a["p"]), z.m.density, len(z.lamps), bad), {k: len(t) for k, t in a["tri"].items()})
