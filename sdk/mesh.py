# Meshes for fbdev's mesh(): vertices, faces and named anchors, put together
# once. (From NEON DRIVE's car, which is gone; NEBULA STRIKE's ships are made
# with it.)


class Model:
    """Vertices, faces and named anchors, built once."""

    def __init__(self):
        self.v = []
        self.g = []
        self.f = []
        self.c = []
        self.fl = []
        self.anchors = {}

    def vert(self, x, y, z, g=0):
        self.v += [x, y, z]
        self.g.append(g)
        return len(self.g) - 1

    def poly(self, pts, col, out, g=0, flags=0, alpha=0):
        """A face through 3 or 4 points (x, y, z), wound so that its normal
        points along `out`. Returns the face's index."""
        a, b, c = pts[0], pts[1], pts[2]
        u = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        w = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
        n = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
        if n[0] * out[0] + n[1] * out[1] + n[2] * out[2] < 0:
            pts = list(reversed(pts))
        idx = [self.vert(p[0], p[1], p[2], g) for p in pts]
        if len(idx) == 3:
            idx.append(idx[2])
        self.f += idx
        self.c.append((alpha << 24) | col)
        self.fl.append(flags)
        return len(self.c) - 1

    def box(self, x0, x1, y0, y1, z0, z1, col, g=0, skip=(), flags=0):
        """An axis-aligned box; skip names sides to leave out
        ('l', 'r', 'b', 't', 'k' back, 'f' front)."""
        if "l" not in skip:
            self.poly(((x0, y0, z0), (x0, y1, z0), (x0, y1, z1), (x0, y0, z1)), col, (-1, 0, 0), g, flags)
        if "r" not in skip:
            self.poly(((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)), col, (1, 0, 0), g, flags)
        if "b" not in skip:
            self.poly(((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)), col, (0, -1, 0), g, flags)
        if "t" not in skip:
            self.poly(((x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)), col, (0, 1, 0), g, flags)
        if "k" not in skip:
            self.poly(((x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)), col, (0, 0, -1), g, flags)
        if "f" not in skip:
            self.poly(((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)), col, (0, 0, 1), g, flags)

    def anchor(self, name, x, y, z, g=0):
        self.anchors[name] = self.vert(x, y, z, g)
