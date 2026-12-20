# Per-pixel kernels for the Fractals page (fractals.py), compiled to aarch64
# machine code by @micropython.viper.
#
# Importing this module raises SyntaxError on a MicroPython build without the
# native emitter; fractals.py catches that.
#
# Every fractal kernel has the same signature:
#
#   kernel(0, 0, 0, dst, idx, lut, sm, pal, g) -> total iterations
#
#   dst   pixels (0xRRGGBB words), e.g. an fbdev.FB
#   idx   16-bit palette position of each pixel drawn (0xFFFF: inside the
#         set), so recolor() can shift the colours without iterating again
#   lut   32-bit palette position of each (smooth) iteration count
#   sm    the kernel's 16-bit table for the smooth iteration count
#   pal   1024 colours
#   g     the picture, a list of ints (plane coordinates in Q28):
#         [0] first pixel in dst    [1] pixels skipped after each row
#         [2] width  [3] height     [4] [5] plane point of the first pixel
#         [6] [7] step per pixel    [8] [9] step per row
#         [10] 1: Julia set of c, 0: c is the pixel   [11] [12] c
#         [13] iteration limit      [14] palette shift
#         [15] first entry in idx
#
# The step per pixel and per row are any two vectors, so a picture can be
# rotated and mirrored as well as moved and scaled.
#
# Viper ints are 64-bit machine words here, so the fractals run in Q28 fixed
# point: the product of two Q28 values stays below 2**63 while both are below
# 11. An orbit is left as soon as |z| > 2, and then |z*z + c| < 7 for |c| < 3;
# pixels may lie up to 7.6 from the origin.
import array
import math

import micropython

PAL = 1024      # colours in a palette
MAXIT = 1500    # the largest iteration limit lut is made for
LUT = MAXIT + 16

# The escape-time kernel. #PRE, #STEP and #TAIL are filled in per formula.
# Native code keeps only a function's first three locals in registers, and
# arguments come first: so the inner loop's zx, zy and n are made arguments.
# n counts the iterations left; x2 and y2 are the squares in Q56.
_ESCAPE = """
@micropython.viper
def kernel(zx: int, zy: int, n: int, dst, idx, lut, sm, pal, g) -> int:
    p = ptr32(dst)
    t = ptr16(idx)
    tl = ptr32(lut)
    ls = ptr16(sm)
    c = ptr32(pal)
    i = int(g[0])
    skip = int(g[1])
    w = int(g[2])
    h = int(g[3])
    rr = int(g[4])
    ri = int(g[5])
    dxr = int(g[6])
    dxi = int(g[7])
    dyr = int(g[8])
    dyi = int(g[9])
    julia = int(g[10])
    cr = int(g[11])
    ci = int(g[12])
    maxit = int(g[13])
    shift = int(g[14])
    j = int(g[15])
    total = 0
    for yy in range(h):
        pr = rr
        pi = ri
        for xx in range(w):
            zx = pr
            zy = pi
            n = maxit
            if julia == 0:
                cr = pr
                ci = pi
                #PRE
            while n:
                x2 = zx * zx
                y2 = zy * zy
                if x2 + y2 > 288230376151711744:
                    break
                #STEP
                n -= 1
            total += maxit - n
            if n == 0:
                p[i] = 0
                t[j] = 0xFFFF
            else:
                #TAIL
                m += (maxit - n) << 6
                zx = m >> 6
                zy = int(tl[zx])
                m = zy + (((int(tl[zx + 1]) - zy) * (m & 63)) >> 6)
                t[j] = m & 1023
                p[i] = c[(m + shift) & 1023]
            i += 1
            j += 1
            pr += dxr
            pi += dxi
        i += skip
        rr += dyr
        ri += dyi
    return total
"""

# Mandelbrot only: a pixel in the main cardioid or the period-2 disc never
# leaves, which spares most of the set's inside its iterations.
_PRE_MANDELBROT = """
y2 = (pi * pi) >> 28
x2 = pr - 67108864
m = ((x2 * x2) >> 28) + y2
if m < 1073741824:
    if ((m * (m + x2)) >> 28) < (y2 >> 2):
        total -= n
        n = 0
    else:
        x2 = pr + 268435456
        if ((x2 * x2) >> 28) + y2 < 16777216:
            total -= n
            n = 0
"""

# The smooth iteration count: the whole iterations done plus m, in 1/64ths.
# m is BIAS - log_d(log2 |z|^2) from the table sm, for a z**d fractal; BIAS
# keeps it positive and the colours of the formulas alike. The count is only
# smooth to the eye when |z| is taken well outside the circle the orbit left,
# so it is iterated on for as long as Q28 holds it.
#
# z*z fractals: one more iteration (its x2 and y2 are at hand, and |z| < 7
# fits), and a second one if that is still within 7.8. The table is indexed
# by |z|^2 in quarters.
_TAIL_SQUARE = """
#STEP
x2 = zx >> 13
y2 = zy >> 13
m = (x2 * x2 + y2 * y2) >> 28
if m < 244:
    x2 = zx * zx
    y2 = zy * zy
    #STEP
    zx = zx >> 13
    zy = zy >> 13
    m = (zx * zx + zy * zy) >> 28
    n -= 1
if m > 16383:
    m = 16383
m = 384 - int(ls[m])
"""
# z*z*z: one more iteration fits only if the orbit left within 2.5. The table
# is indexed by |z|^2 in 8ths.
_TAIL_CUBE = """
m = (x2 + y2) >> 53
if m < 50:
    #STEP
    x2 = zx >> 13
    y2 = zy >> 13
    m = (x2 * x2 + y2 * y2) >> 27
    n -= 1
if m > 4095:
    m = 4095
m = 320 - int(ls[m])
"""

# One iteration z -> f(z) + c, given x2 = zx*zx and y2 = zy*zy in Q56:
# (step, tail, degree, the table's index units per 1 of |z|^2).
_FORMULAS = {
    # z*z + c
    "mandelbrot": ("""
zy = ((zx * zy) >> 27) + ci
zx = ((x2 - y2) >> 28) + cr
""", _TAIL_SQUARE, 2, 4),
    # (|x| + i|y|)^2 + c
    "ship": ("""
zy = zx * zy
if zy < 0:
    zy = 0 - zy
zy = (zy >> 27) + ci
zx = ((x2 - y2) >> 28) + cr
""", _TAIL_SQUARE, 2, 4),
    # conj(z)^2 + c
    "tricorn": ("""
zy = ci - ((zx * zy) >> 27)
zx = ((x2 - y2) >> 28) + cr
""", _TAIL_SQUARE, 2, 4),
    # |Re(z*z)| + i Im(z*z) + c
    "celtic": ("""
zy = ((zx * zy) >> 27) + ci
zx = x2 - y2
if zx < 0:
    zx = 0 - zx
zx = (zx >> 28) + cr
""", _TAIL_SQUARE, 2, 4),
    # z*z*z + c
    "cubic": ("""
x2 = x2 >> 28
y2 = y2 >> 28
zy = (((3 * x2 - y2) * zy) >> 28) + ci
zx = (((x2 - 3 * y2) * zx) >> 28) + cr
""", _TAIL_CUBE, 3, 8),
}

# Newton's method on z^3 = 1, relaxed by the complex factor a (g[11], g[12];
# plain Newton is a = 1): z -> z - a * (z^3 - 1) / (3 z^2). Coloured by the
# root reached (a third of the palette each) and how fast. 1 / z^2 is worked
# out in Q24, with one division; a z too near 0 is thrown no further than
# about 3 away.
_NEWTON = """
@micropython.viper
def kernel(zx: int, zy: int, n: int, dst, idx, lut, sm, pal, g) -> int:
    p = ptr32(dst)
    t = ptr16(idx)
    c = ptr32(pal)
    i = int(g[0])
    skip = int(g[1])
    w = int(g[2])
    h = int(g[3])
    rr = int(g[4])
    ri = int(g[5])
    dxr = int(g[6])
    dxi = int(g[7])
    dyr = int(g[8])
    dyi = int(g[9])
    ar = int(g[11])
    ai = int(g[12])
    maxit = int(g[13])
    shift = int(g[14])
    j = int(g[15])
    total = 0
    for yy in range(h):
        pr = rr
        pi = ri
        for xx in range(w):
            zx = pr
            zy = pi
            n = 0
            m = 1 << 40
            while n < maxit:
                wr = (zx * zx - zy * zy) >> 32
                wi = (zx * zy) >> 31
                d = (wr * wr + wi * wi) >> 24
                while d < 262144:
                    if wr == 0 and wi == 0:
                        wr = 4096
                    wr = wr << 4
                    wi = wi << 4
                    d = (wr * wr + wi * wi) >> 24
                d = 4503599627370496 // d
                fr = ((zx - ((wr * d) >> 24)) * 21845) >> 16
                fi = ((zy + ((wi * d) >> 24)) * 21845) >> 16
                sr = (ar * fr - ai * fi) >> 28
                si = (ar * fi + ai * fr) >> 28
                zx -= sr
                zy -= si
                n += 1
                e = m
                m = (sr * sr + si * si) >> 28
                if m < 4096:
                    break
            total += n
            if m >= 4096:
                p[i] = 0
                t[j] = 0xFFFF
            else:
                # how far below the limit the last step went, against the
                # step before it: the fraction of an iteration to take off
                wr = 0
                while m > 0:
                    m = m >> 1
                    wr += 1
                wi = wr
                e = e >> wr
                while e > 0:
                    e = e >> 1
                    wi += 1
                m = (n << 4) - ((13 - wr) << 4) // (wi - wr + 1)
                if zx > 0:
                    m += 0
                elif zy > 0:
                    m += 341
                else:
                    m += 682
                t[j] = m & 1023
                p[i] = c[(m + shift) & 1023]
            i += 1
            j += 1
            pr += dxr
            pi += dxi
        i += skip
        rr += dyr
        ri += dyi
    return total
"""


def _fill(src, mark, code):
    """Replace each line holding mark by code, at the mark's indentation."""
    lines = [ln for ln in code.split("\n") if ln] or ["pass"]
    while mark in src:
        a = src.index(mark)
        pad = src[src.rindex("\n", 0, a) + 1:a]
        src = src[:a] + ("\n" + pad).join(lines) + src[a + len(mark):]
    return src


def _compile(src):
    ns = {}
    exec(src, ns)
    return ns["kernel"]


_tables = {}


def kernel(name):
    """Compile the kernel of a formula: (function, its table sm)."""
    if name == "newton":
        return _compile(_NEWTON), b""
    step, tail, degree, units = _FORMULAS[name]
    sm = _tables.get(degree)
    if sm is None:
        k = 64 / math.log(degree)
        v = [int(k * math.log(math.log(max(i / units, 4.0), 2)) + 0.5) for i in range(2048)]
        for i in range(2048, 16384, 16):   # nearly flat from here on
            v += [int(k * math.log(math.log((i + 8) / units, 2)) + 0.5)] * 16
        sm = _tables[degree] = array.array("H", v)
    src = _fill(_ESCAPE, "#PRE", _PRE_MANDELBROT if name == "mandelbrot" else "")
    src = _fill(src, "#TAIL", tail)
    return _compile(_fill(src, "#STEP", step)), sm


@micropython.viper
def recolor(i: int, j: int, k: int, dst, idx, pal, skip: int, w: int, h: int, shift: int):
    """Colour w x h pixels again from their palette positions in idx (from
    entry j), shifted by shift: dst from pixel i, skip pixels between rows."""
    p = ptr32(dst)
    t = ptr16(idx)
    c = ptr32(pal)
    for y in range(h):
        for x in range(w):
            k = int(t[j])
            if k == 0xFFFF:
                p[i] = 0
            else:
                p[i] = c[(k + shift) & 1023]
            i += 1
            j += 1
        i += skip


# A Julia set of an even formula is its own half-turn around the origin, so
# with the origin in the middle of a picture only the first half of the
# pixels has to be iterated: these copy n pixels (or idx entries) from i on to
# the places before j, backwards.
@micropython.viper
def mirror32(i: int, j: int, n: int, buf):
    p = ptr32(buf)
    while n:
        j -= 1
        p[j] = p[i]
        i += 1
        n -= 1


@micropython.viper
def mirror16(i: int, j: int, n: int, buf):
    p = ptr16(buf)
    while n:
        j -= 1
        p[j] = p[i]
        i += 1
        n -= 1
