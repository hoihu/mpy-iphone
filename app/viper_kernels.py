# Per-pixel kernels for the Viper page (viper_demo.py), compiled to aarch64
# machine code by @micropython.viper. Each writes 0xRRGGBB words into an
# off-screen fbdev.FB through its buffer interface (ptr32), w pixels per row.
#
# Importing this module raises SyntaxError on a MicroPython build without the
# native emitter; viper_demo.py catches that.
#
# Viper ints are 64-bit machine words here, so the fractal runs in Q28 fixed
# point: products of two Q28 values stay below 2**63 while |z| <= 6.
import micropython
from micropython import const

FRAC = const(28)
FOUR = const(4 << 28)  # escape radius squared, Q28


@micropython.viper
def fire(dst, heat, w: int, h: int, pal, seed: int) -> int:
    """One frame of a rising fire. heat holds h + 3 rows of w bytes, the last
    two the burning source: patches of 4 pixels, now and then flipped between
    hot and cold, which shape the flames. Each pixel becomes the average of
    four pixels two and three rows below it (as last frame left them), cooled
    by one step, so flames rise two rows a frame. Returns the new seed."""
    p = ptr32(dst)
    t = ptr8(heat)
    c = ptr32(pal)
    r = uint(seed)
    i = (h + 1) * w
    end = (h + 3) * w
    while i < end:
        r ^= r << 13
        r ^= r >> 17
        r ^= r << 5
        r &= 0xFFFFFFFF
        k = int(r)
        if (k & 7) == 0:
            v = 255 if k & 0x300 else 90
            j = i + 4
            if j > end:
                j = end
            while i < j:
                t[i] = v
                i += 1
        else:
            i += 4
    i = 0
    last = w - 1
    for y in range(h):
        b2 = i + 2 * w
        b3 = b2 + w
        for x in range(w):
            xl = x - 1 if x > 0 else x
            xr = x + 1 if x < last else x
            v = int(t[b2 - x + xl]) + int(t[b2]) + int(t[b2 - x + xr]) + int(t[b3])
            v = v >> 2
            if v > 0:
                v -= 1
            t[i] = v
            p[i] = c[v]
            i += 1
            b2 += 1
            b3 += 1
    return int(r)


@micropython.viper
def heat_disc(heat, w: int, h: int, cx: int, cy: int, r: int):
    """Set a disc of the heat field to full heat (a tap on the fire)."""
    t = ptr8(heat)
    rr = r * r
    for y in range(cy - r, cy + r + 1):
        if y >= 0 and y < h:
            dy = y - cy
            for x in range(cx - r, cx + r + 1):
                if x >= 0 and x < w:
                    dx = x - cx
                    if dx * dx + dy * dy <= rr:
                        t[y * w + x] = 255


@micropython.viper
def plasma(dst, w: int, h: int, sint, pal, t: int):
    """A plasma of four interfering sine fields with a warped one, from a
    256-entry 0..255 sine table, coloured through pal."""
    p = ptr32(dst)
    s = ptr8(sint)
    c = ptr32(pal)
    t1 = t * 3
    t2 = t * 2
    t3 = t * 5
    i = 0
    for y in range(h):
        sy = int(s[(y * 2 - t2) & 255])
        for x in range(w):
            v = int(s[(x * 3 + t1) & 255]) + sy
            v += int(s[((x + y) * 2 + t3) & 255])
            v += int(s[(int(s[(x * 2 + t2) & 255]) + y * 3 - t1) & 255])
            p[i] = c[((v >> 2) + t) & 255]
            i += 1



def julia(dst, w, h, re0, im0, step, cr, ci, maxit, pal, shift):
    """Julia set of z*z + (cr + ci*i), all Q28, coloured through pal (interior
    black). Transposed to suit a portrait screen: the real part runs down the
    rows from re0, the imaginary part along each row from im0. Returns the
    total number of iterations."""
    return _julia(0, 0, 0, dst, w, h, re0, im0, step, cr, ci, maxit, pal, shift)


# Native code keeps only a function's first three locals in registers, and
# arguments come first: so the inner loop's zx, zy and n are made arguments.
@micropython.viper
def _julia(zx: int, zy: int, n: int, dst, w: int, h: int, re0: int, im0: int, step: int, cr: int, ci: int, maxit: int, pal, shift: int) -> int:
    p = ptr32(dst)
    c = ptr32(pal)
    total = 0
    i = 0
    re = re0
    for yy in range(h):
        im = im0
        for xx in range(w):
            zx = re
            zy = im
            n = 0
            while n < maxit:
                x2 = (zx * zx) >> FRAC
                y2 = (zy * zy) >> FRAC
                if x2 + y2 > FOUR:
                    break
                zy = ((zx * zy) >> (FRAC - 1)) + ci
                zx = x2 - y2 + cr
                n += 1
            total += n
            if n >= maxit:
                p[i] = 0
            else:
                p[i] = c[(n * 4 + shift) & 255]
            i += 1
            im += step
        re += step
    return total
