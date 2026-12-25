"""Building blocks for the station and its machines: boxes with rounded edges,
turned and lofted shapes. Everything ends up as grids of points with normals,
places on a surface sheet, and a chart of its own on the light map.

y is up, metres. Edges cost no extra shading: the narrow face of an edge takes
the normals of its two neighbours and so looks round."""
import math
import numpy as np

SCALE = {"wall": 4, "floor": 4, "ceil": 4, "trim": 1, "dark": 2, "hull": 1, "hazard": 2, "glow": 1}


def V(*a):
    return np.array(a, float)


def unit(a):
    a = np.asarray(a, float)
    return a / max(np.linalg.norm(a), 1e-12)


def rot(axis, deg):
    a = math.radians(deg); c, s = math.cos(a), math.sin(a)
    m = {"x": [[1, 0, 0], [0, c, -s], [0, s, c]], "y": [[c, 0, s], [0, 1, 0], [-s, 0, c]], "z": [[c, -s, 0], [s, c, 0], [0, 0, 1]]}[axis]
    r = np.eye(4); r[:3, :3] = m
    return r


def move(x, y, z):
    r = np.eye(4); r[:3, 3] = (x, y, z)
    return r


def size(x, y=None, z=None):
    return np.diag([x, x if y is None else y, x if z is None else z, 1.])


class Mesh:
    def __init__(self):
        self.g = []             # grids: dict(p, n, t, uv, mat, c, lm (nu, nv, 2) in metres on its chart)
        self.stack = [np.eye(4)]
        self.col = (1, 1, 1); self.metal = 0.; self.gloss = 1.     # for things with the hull sheet

    # where it stands
    def push(self, *m):
        a = self.stack[-1]
        for k in m:
            a = a @ k
        self.stack.append(a)
        return self

    def pop(self):
        self.stack.pop()

    def __enter__(self): return self
    def __exit__(self, *a): self.pop()

    def paint(self, col, metal=0., gloss=1.):
        self.col, self.metal, self.gloss = col, metal, gloss

    def grid(self, P, N, mat, T=None, uv=None, size=None, chart=True, flip=False):
        """P, N: (nu, nv, 3); faces so that (d/du x d/dv) points out, or flip."""
        P, N = np.asarray(P, float), np.asarray(N, float)
        nu, nv = P.shape[:2]
        if T is None:
            T = np.gradient(P, axis=0)
        T = np.broadcast_to(np.asarray(T, float), P.shape).copy()
        m = self.stack[-1]
        W = P @ m[:3, :3].T + m[:3, 3]
        ni = np.linalg.inv(m[:3, :3])
        Nw = N @ ni; Nw /= np.maximum(np.linalg.norm(Nw, axis=-1, keepdims=True), 1e-9)
        Tw = T @ m[:3, :3].T
        Tw -= Nw * (Tw * Nw).sum(-1, keepdims=True); Tw /= np.maximum(np.linalg.norm(Tw, axis=-1, keepdims=True), 1e-9)
        s = SCALE[mat]
        if uv is None:                                  # flat: laid on by the place in the world
            B = np.cross(Nw, Tw)
            uv = np.stack([(W * Tw).sum(-1), -(W * B).sum(-1)], -1) / s
        else:
            uv = np.asarray(uv, float) / s
        if size is None:
            size = (np.linalg.norm(np.diff(W, axis=0), axis=-1).sum(0).max(), np.linalg.norm(np.diff(W, axis=1), axis=-1).sum(1).max())
        det = np.linalg.det(m[:3, :3]) < 0
        self.g.append(dict(p=W, n=Nw, t=Tw, uv=uv, mat=mat, flip=flip ^ det, size=size, chart=chart, c=(*self.col, 1.), gm=(self.gloss, self.metal), lmp=None))
        return len(self.g) - 1

    def quad(self, a, b, c, d, mat, T=None, n=None):
        """corners against the clock, seen from outside"""
        a, b, c, d = (np.asarray(q, float) for q in (a, b, c, d))
        N = unit(np.cross(b - a, d - a)) if n is None else unit(n)
        P = np.array([[a, d], [b, c]])
        return self.grid(P, np.broadcast_to(N, P.shape), mat, T=(b - a) if T is None else T, flip=np.dot(np.cross(b - a, d - a), N) < 0)

    def box(self, x0, y0, z0, x1, y1, z1, mat, ch=.02, skip="", mats={}):
        """skip: faces nobody sees, of xXyYzZ (small: the low side)"""
        lo, hi = V(x0, y0, z0), V(x1, y1, z1)
        ch = min(ch, *(0.45 * (hi - lo)))
        face, F = {}, "xXyYzZ"
        for i, f in enumerate(F):
            if f in skip:
                continue
            ax, up = i // 2, i % 2
            n = V(0, 0, 0); n[ax] = 1 if up else -1
            T = V(1, 0, 0) if ax == 1 else np.cross(V(0, 1, 0), n)
            B = np.cross(n, T)
            ta, ba = int(np.argmax(np.abs(T))), int(np.argmax(np.abs(B)))
            c = (lo + hi) / 2
            # (no edge towards a side that is left out: go all the way)
            def end(a, sgn):
                q = F[a * 2 + (sgn > 0)]
                e = (hi if sgn > 0 else lo)[a]
                return e if q in skip else e - sgn * ch
            tl, th = end(ta, -T[ta]), end(ta, T[ta])
            bl, bh = end(ba, -B[ba]), end(ba, B[ba])
            def pt(t, b):
                p = c.copy(); p[ax] = (hi if up else lo)[ax]; p[ta] = t; p[ba] = b
                return p
            P = np.array([[pt(tl, bl), pt(tl, bh)], [pt(th, bl), pt(th, bh)]])
            face[f] = (self.grid(P, np.broadcast_to(n, P.shape), mats.get(f, mat), T=T), n)
        if ch < .002:
            return
        # edges, lit as the face beside them
        for i in range(6):
            for j in range(i + 1, 6):
                a, b = F[i], F[j]
                if i // 2 == j // 2 or a not in face or b not in face:
                    continue
                e = 3 - i // 2 - j // 2
                def edge(f, other):
                    q = face[f][0]; g = self.g[q]
                    ax = "xyz".index(other.lower()); s = 1 if other.isupper() else -1
                    m = np.linalg.inv(self.stack[-1])
                    loc = g["p"] @ m[:3, :3].T + m[:3, 3]
                    ids = [(u, v) for u in (0, 1) for v in (0, 1)]
                    ids.sort(key=lambda k: -s * loc[k][ax])
                    ids = sorted(ids[:2], key=lambda k: loc[k][e])
                    return q, ids
                (qa, ia), (qb, ib) = edge(a, b), edge(b, a)
                ga, gb = self.g[qa], self.g[qb]
                P = np.array([[ga["p"][ia[0]], gb["p"][ib[0]]], [ga["p"][ia[1]], gb["p"][ib[1]]]])
                N = np.array([[ga["n"][ia[0]], gb["n"][ib[0]]], [ga["n"][ia[1]], gb["n"][ib[1]]]])
                U = np.array([[ga["uv"][ia[0]], ga["uv"][ia[0]]], [ga["uv"][ia[1]], ga["uv"][ia[1]]]])
                fl = np.dot(np.cross(P[1, 0] - P[0, 0], P[0, 1] - P[0, 0]), N.sum((0, 1))) < 0
                self.g.append(dict(p=P, n=N, t=np.broadcast_to(ga["t"][0, 0], P.shape), uv=U, mat=ga["mat"], flip=fl, size=(0, 0), chart=False,
                                   c=(*self.col, 1.), gm=(self.gloss, self.metal), lmp=(qa, ia)))
        # corners: one small triangle each
        for sx in "xX":
            for sy in "yY":
                for sz in "zZ":
                    if sx in face and sy in face and sz in face:
                        w = []
                        for f in (sx, sy, sz):
                            g = self.g[face[f][0]]; m = np.linalg.inv(self.stack[-1]); loc = g["p"] @ m[:3, :3].T + m[:3, 3]
                            w.append((face[f][0], max(((u, v) for u in (0, 1) for v in (0, 1)), key=lambda k: sum((1 if o.isupper() else -1) * loc[k]["xyz".index(o.lower())] for o in (sx, sy, sz)))))
                        A, B_, C = (self.g[q]["p"][i] for q, i in w)
                        nA, nB, nC = (self.g[q]["n"][i] for q, i in w)
                        P = np.array([[A, C], [B_, C]]); N = np.array([[nA, nC], [nB, nC]])
                        g = self.g[w[0][0]]; u = g["uv"][w[0][1]]
                        self.g.append(dict(p=P, n=N, t=np.broadcast_to(g["t"][0, 0], P.shape), uv=np.broadcast_to(u, (2, 2, 2)), mat=g["mat"], flip=np.dot(np.cross(B_ - A, C - A), nA + nB + nC) < 0,
                                           size=(0, 0), chart=False, c=(*self.col, 1.), gm=(self.gloss, self.metal), lmp=(w[0][0], [w[0][1]] * 2)))

    def lathe(self, prof, mat, seg=16, a0=0., a1=360., crease=35., caps=False):
        """prof: (radius, y) from the bottom up; round the y axis"""
        prof = np.array(prof, float)
        if caps:
            prof = np.vstack([[0, prof[0, 1]], prof, [0, prof[-1, 1]]])
        # split where it bends sharply
        d = np.diff(prof, axis=0); d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
        runs, cur = [], [0]
        for i in range(1, len(prof) - 1):
            cur.append(i)
            if np.dot(d[i - 1], d[i]) < math.cos(math.radians(crease)):
                runs.append(cur); cur = [i]
        cur.append(len(prof) - 1); runs.append(cur)
        th = np.radians(np.linspace(a0, a1, seg + 1))
        for r in runs:
            q = prof[r]; e = np.diff(q, axis=0); e /= np.maximum(np.linalg.norm(e, axis=1, keepdims=True), 1e-9)
            t = np.vstack([e[:1], (e[:-1] + e[1:]) / 2, e[-1:]]) if len(e) > 1 else np.vstack([e, e])
            nr, ny = t[:, 1], -t[:, 0]
            P = np.stack([np.outer(np.sin(th), q[:, 0]), np.broadcast_to(q[:, 1], (seg + 1, len(q))), np.outer(np.cos(th), q[:, 0])], -1)
            N = np.stack([np.outer(np.sin(th), nr), np.broadcast_to(ny, (seg + 1, len(q))), np.outer(np.cos(th), nr)], -1)
            T = np.stack([np.cos(th), 0 * th, -np.sin(th)], -1)[:, None].repeat(len(q), 1)
            L = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
            R = max(q[:, 0].max(), .01)
            uv = np.stack([np.broadcast_to((th * R)[:, None], P.shape[:2]), np.broadcast_to(-L[None], P.shape[:2])], -1)
            self.grid(P, N, mat, T=T, uv=uv)

    def pipe(self, a, b, r, mat="trim", seg=8):
        a, b = np.asarray(a, float), np.asarray(b, float)
        d = b - a; l = np.linalg.norm(d); y = d / l
        x = unit(np.cross(y, V(0, 0, 1) if abs(y[2]) < .9 else V(1, 0, 0))); z = np.cross(x, y)
        m = np.eye(4); m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x, y, z, a
        with self.push(m):
            self.lathe([(r, 0), (r, l)], mat, seg)

    def torus(self, R, r, mat, seg=32, side=8, a0=0., a1=360., sy=1.):
        th, ph = np.radians(np.linspace(a0, a1, seg + 1)), np.linspace(0, 2 * math.pi, side + 1)
        c, s = np.cos(ph), np.sin(ph)
        P = np.stack([np.outer(np.sin(th), R + r * c), np.broadcast_to(r * s * sy, (seg + 1, side + 1)), np.outer(np.cos(th), R + r * c)], -1)
        N = np.stack([np.outer(np.sin(th), c), np.broadcast_to(s, (seg + 1, side + 1)), np.outer(np.cos(th), c)], -1)
        T = np.stack([np.cos(th), 0 * th, -np.sin(th)], -1)[:, None].repeat(side + 1, 1)
        uv = np.stack([np.broadcast_to((th * R)[:, None], P.shape[:2]), np.broadcast_to(-(ph * r)[None], P.shape[:2])], -1)
        self.grid(P, N, mat, T=T, uv=uv)

    def loft(self, secs, mat, seg=16, caps=True, crease=()):
        """secs: (z, half width, half height, x, y, squareness): rounded cross
        sections along z. crease: indices of sections with a hard edge."""
        secs = [tuple(s) + (0, 0, 2.)[len(s) - 3:] for s in secs]
        th = np.linspace(0, 2 * math.pi, seg + 1)
        def ring(s):
            z, w, h, x, y, e = s
            c, q = np.cos(th), np.sin(th)
            k = (np.abs(c) ** e + np.abs(q) ** e) ** (-1 / e)
            return np.stack([x + w * c * k, y + h * q * k, np.full_like(th, z)], -1)
        R = np.array([ring(s) for s in secs])                       # (ns, seg + 1, 3)
        cuts = [0, *sorted(crease), len(secs) - 1]
        for a, b in zip(cuts[:-1], cuts[1:]):
            P = R[a:b + 1].transpose(1, 0, 2)
            du = np.empty_like(P); du[1:-1] = P[2:] - P[:-2]; du[0] = du[-1] = P[1] - P[-2]
            dv = np.gradient(P, axis=1)
            N = np.cross(du, dv); N /= np.maximum(np.linalg.norm(N, axis=-1, keepdims=True), 1e-9)
            L = np.concatenate([np.zeros((seg + 1, 1)), np.cumsum(np.linalg.norm(np.diff(P, axis=1), axis=-1), 1)], 1)
            U = np.concatenate([np.zeros((1, P.shape[1])), np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=-1), 0)], 0)
            self.grid(P, N, mat, T=du, uv=np.stack([U, -L], -1))
        if caps:
            for s, sg in ((secs[0], -1), (secs[-1], 1)):
                r = ring(s); c = np.broadcast_to([s[3], s[4], s[0]], r.shape)
                P = np.stack([r, c], 1)
                self.grid(P, np.broadcast_to([0, 0, sg], P.shape), mat, T=V(1, 0, 0), flip=sg < 0)

    # --- all of it as arrays

    def pack(self, n, pad=2, probes=0):
        """Give every chart its place on an n x n light map; probes: so many
        6-sided lamps' eyes of 4 x 4 texels get the first rows."""
        q = [(i, g["size"]) for i, g in enumerate(self.g) if g["chart"]]
        first = 0
        if probes:
            per = n // 4
            first = -(-probes // per) * 4
        def tryit(k):
            R = [(max(2, math.ceil(a * k)), max(2, math.ceil(b * k)), i) for i, (a, b) in q]
            R = [(w, h, i, 0) if w >= h else (h, w, i, 1) for w, h, i in R]
            if max(r[0] for r in R) + pad > n:
                return None
            R.sort(key=lambda r: (-r[1], -r[0]))
            x, y, row, at = 0, first, 0, {}
            shelves = []                                   # (y, height, x used)
            for w, h, i, t in R:
                for s in shelves:
                    if h <= s[1] and s[2] + w + pad <= n:
                        at[i] = (s[2], s[0], w, h, t); s[2] += w + pad
                        break
                else:
                    if y + h + pad > n:
                        return None
                    shelves.append([y, h, w + pad]); at[i] = (0, y, w, h, t); y += h + pad
            return at
        lo, hi, best = .5, 200., None
        for _ in range(18):
            k = (lo + hi) / 2
            a = tryit(k)
            if a: best, lo = a, k
            else: hi = k
        self.density = lo
        for i, g in enumerate(self.g):
            nu, nv = g["p"].shape[:2]
            if g["chart"]:
                x, y, w, h, t = best[i]
                def frac(p, ax):
                    d = np.linalg.norm(np.diff(p, axis=ax), axis=-1).max(1 - ax)
                    f = np.concatenate([[0], np.cumsum(d)])
                    return f / max(f[-1], 1e-9)
                fu, fv = frac(g["p"], 0), frac(g["p"], 1)
                U, W = np.meshgrid(fu, fv, indexing="ij")
                if t: U, W = W, U
                g["lm"] = np.stack([(x + .5 + U * (w - 1)) / n, (y + .5 + W * (h - 1)) / n], -1)
        for g in self.g:
            if not g["chart"]:
                q, ids = g["lmp"]
                L = self.g[q]["lm"]
                g["lm"] = np.array([[L[ids[0]], L[ids[0]]], [L[ids[1]], L[ids[1]]]])

    def arrays(self, mats=None):
        """p n t uv lm c gm, and triangles per material"""
        out = {k: [] for k in ("p", "n", "t", "uv", "lm", "c", "gm")}
        tri = {}
        base = 0
        for g in self.g:
            nu, nv = g["p"].shape[:2]; k = nu * nv
            for a in ("p", "n", "t", "uv"):
                out[a].append(g[a].reshape(k, -1))
            out["lm"].append(g["lm"].reshape(k, 2) if "lm" in g else np.zeros((k, 2)))
            out["c"].append(np.tile(g["c"], (k, 1))); out["gm"].append(np.tile(g["gm"], (k, 1)))
            i, j = np.meshgrid(np.arange(nu - 1), np.arange(nv - 1), indexing="ij")
            a, b, c, d = (base + (x * nv + y) for x, y in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)))
            t = np.stack([a, b, c, a, c, d], -1).reshape(-1, 3)
            if g["flip"]:
                t = t[:, ::-1]
            tri.setdefault(g["mat"], []).append(t)
            base += k
        out = {k: np.concatenate(v) for k, v in out.items()}
        for m in tri:
            t = np.concatenate(tri[m]); p = out["p"][t]
            ar = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1)
            tri[m] = t[ar > 1e-9]
        out["tri"] = tri
        return out


def weld(a):
    """join vertices that are the same in every way; order for the GPU's cache"""
    import numpy as np
    key = np.concatenate([np.round(a["p"] * 5000), np.round(a["n"] * 100), np.round(a["t"] * 20), np.round(a["uv"] * 4000), np.round(a["lm"] * 8000), np.round(a["c"] * 255), np.round(a["gm"] * 100)], 1).astype(np.int64)
    _, idx, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    order = np.argsort(idx); rank = np.empty_like(order); rank[order] = np.arange(len(order))
    r = {k: a[k][idx[order]] for k in ("p", "n", "t", "uv", "lm", "c", "gm")}
    r["tri"] = {m: rank[inv[t]] for m, t in a["tri"].items()}
    return r
