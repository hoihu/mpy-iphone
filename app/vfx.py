# Effects for the arcade games, compiled to aarch64 machine code by
# @micropython.viper: they draw straight into an fbdev.FB's pixels (its
# buffer interface, ptr32), so they cost what a C loop costs rather than a
# Python one.
#
#   sparks_burst / sparks_step   hundreds of glowing sparks (gamekit.Sparks)
#   stars_step                   NEBULA STRIKE's starfield, with warp streaks
#   shimmer                      heat haze: rows of pixels wobbling sideways
#   aurora                       PRISM BREAK's curtains of light, low-res
#
# Importing this raises SyntaxError on a MicroPython without the native
# emitter; gamekit catches that and the games draw without these effects.
#
# Viper's ints are 64-bit machine words here, but ptr32 loads 32 bits
# without sign: signed values stored in an array('i') are read back with
# (v ^ 0x80000000) - 0x80000000.
import micropython


@micropython.viper
def sparks_burst(n: int, cap: int, cnt: int, st, col, rng, sint, x: int, y: int, speed: int, life: int,
                 spread: int, angle: int, color: int) -> int:
    """Add cnt sparks at pixel (x, y), flying out at up to speed px/s
    within spread (256 = all round) about angle (0..255, 0 right, 64 down),
    living up to life ms. When full, new sparks replace random old ones.
    st: array('i'), 6 per spark: x, y (Q8 pixels), vx, vy (Q8 px/s), life
    and full life (ms); col: array('I') colours; rng: array('I', [seed]);
    sint: array('h'), 256 sines in Q14. Returns the new count."""
    s = ptr32(st)
    c = ptr32(col)
    r = ptr32(rng)
    sn = ptr16(sint)
    seed = int(r[0])
    j = 0
    while j < cnt:
        seed ^= (seed << 13) & 0xFFFFFFFF
        seed ^= seed >> 17
        seed ^= (seed << 5) & 0xFFFFFFFF
        a = (angle + (((seed & 255) * spread) >> 8) - (spread >> 1)) & 255
        sp = (speed * (64 + ((seed >> 8) & 191))) >> 8
        lf = (life * (128 + ((seed >> 16) & 127))) >> 8
        cs = int(sn[(a + 64) & 255])
        cs = (cs ^ 0x8000) - 0x8000
        si = int(sn[a])
        si = (si ^ 0x8000) - 0x8000
        if n < cap:
            k = n
            n += 1
        else:
            k = (seed >> 7) % cap
        o = k * 6
        s[o] = x << 8
        s[o + 1] = y << 8
        s[o + 2] = (sp * cs) >> 6
        s[o + 3] = (sp * si) >> 6
        s[o + 4] = lf + 1
        s[o + 5] = lf + 1
        c[k] = color
        j += 1
    r[0] = seed
    return n


@micropython.viper
def sparks_step(n: int, i: int, o: int, st, col, dst, w: int, h: int, dt: int, grav: int, drag: int) -> int:
    """Move the first n sparks by dt ms (drag: Q8 share of speed kept this
    frame; grav: Q8 px/s²), fade them, and add each to the picture as a
    bright head with a streak behind it. Dead sparks are dropped, the last
    live one taking their place. Returns the new count."""
    s = ptr32(st)
    c = ptr32(col)
    p = ptr32(dst)
    i = 0
    while i < n:
        o = i * 6
        life = int(s[o + 4]) - dt
        if life <= 0:
            n -= 1
            if i < n:
                q = n * 6
                s[o] = s[q]
                s[o + 1] = s[q + 1]
                s[o + 2] = s[q + 2]
                s[o + 3] = s[q + 3]
                s[o + 4] = s[q + 4]
                s[o + 5] = s[q + 5]
                c[i] = c[n]
            continue
        s[o + 4] = life
        vx = int(s[o + 2])
        vx = (vx ^ 0x80000000) - 0x80000000
        vy = int(s[o + 3])
        vy = (vy ^ 0x80000000) - 0x80000000
        vx = (vx * drag) >> 8
        vy = ((vy * drag) >> 8) + (grav * dt) // 1000
        x = int(s[o])
        x = (x ^ 0x80000000) - 0x80000000
        y = int(s[o + 1])
        y = (y ^ 0x80000000) - 0x80000000
        x += (vx * dt) // 1000
        y += (vy * dt) // 1000
        s[o] = x
        s[o + 1] = y
        s[o + 2] = vx
        s[o + 3] = vy
        f = (life << 8) // int(s[o + 5])
        cc = int(c[i])
        add = ((((cc >> 16) & 255) * f >> 8) << 16) | ((((cc >> 8) & 255) * f >> 8) << 8) | ((cc & 255) * f >> 8)
        half = (add >> 1) & 0x7F7F7F
        px = x >> 8
        py = y >> 8
        # the streak: where it was 1/40 s ago
        lx = (vx >> 8) // 40
        ly = (vy >> 8) // 40
        m = lx if lx > 0 else 0 - lx
        my = ly if ly > 0 else 0 - ly
        if my > m:
            m = my
        if m > 14:
            m = 14
        k = 1
        while k <= m:
            xx = px - (lx * k) // m
            yy = py - (ly * k) // m
            if xx >= 0 and xx < w and yy >= 0 and yy < h:
                q = yy * w + xx
                a = int(p[q])
                t = (a & 0x7F7F7F) + (half & 0x7F7F7F)
                sm = t ^ ((a ^ half) & 0x808080)
                ov = ((a & half) | ((a | half) & (sm ^ 0xFFFFFF))) & 0x808080
                p[q] = (sm | ((ov >> 7) * 0xFF)) & 0xFFFFFF
            k += 1
        # the head: 2 x 2
        yy = py
        while yy < py + 2:
            xx = px
            while xx < px + 2:
                if xx >= 0 and xx < w and yy >= 0 and yy < h:
                    q = yy * w + xx
                    a = int(p[q])
                    t = (a & 0x7F7F7F) + (add & 0x7F7F7F)
                    sm = t ^ ((a ^ add) & 0x808080)
                    ov = ((a & add) | ((a | add) & (sm ^ 0xFFFFFF))) & 0x808080
                    p[q] = (sm | ((ov >> 7) * 0xFF)) & 0xFFFFFF
                xx += 1
            yy += 1
        i += 1
    return n


@micropython.viper
def stars_step(n: int, i: int, o: int, st, dst, w: int, h: int, dt: int, boost: int, streak: int, rng) -> int:
    """NEBULA STRIKE's stars, 4 ints each: x, y (Q8 pixels), speed (Q8 px/s)
    and look (size << 8 | brightness). They fall at their speed times
    boost (Q8), wrap to the top at a new x, and are drawn as dots or, while
    streak (pixels at full speed) is set, as warp streaks."""
    s = ptr32(st)
    p = ptr32(dst)
    r = ptr32(rng)
    seed = int(r[0])
    hq = h << 8
    i = 0
    while i < n:
        o = i * 4
        spd = int(s[o + 2])
        y = int(s[o + 1]) + (((spd * boost) >> 8) * dt) // 1000
        if y >= hq:
            y -= hq
            seed ^= (seed << 13) & 0xFFFFFFFF
            seed ^= seed >> 17
            seed ^= (seed << 5) & 0xFFFFFFFF
            s[o] = (seed % w) << 8
        s[o + 1] = y
        look = int(s[o + 3])
        size = look >> 8
        b = look & 255
        col = (b << 16) | (b << 8) | (b + 30 if b < 225 else 255)
        x = int(s[o]) >> 8
        yy = y >> 8
        if streak > 0:
            ln = (streak * (spd >> 8)) // 420 + 4
            top = yy - ln
            if top < 0:
                top = 0
            q = top * w + x
            while top <= yy and top < h:
                p[q] = col
                if size > 2 and x + 1 < w:
                    p[q + 1] = col
                q += w
                top += 1
        elif size >= 3:
            k = 0
            while k < 14 and yy + k < h:
                q = (yy + k) * w + x
                p[q] = col
                if x + 1 < w:
                    p[q + 1] = col
                k += 1
        else:
            k = 0
            while k < size and yy + k < h:
                q = (yy + k) * w + x
                p[q] = col
                if size > 1 and x + 1 < w:
                    p[q + 1] = col
                k += 1
        i += 1
    r[0] = seed
    return n


@micropython.viper
def shimmer(y0: int, y1: int, k: int, dst, w: int, sint, t: int, amp: int):
    """Heat haze: each row from y0 to y1 slides sideways by up to amp
    pixels, the sines rippling up the rows with time t (0..255 a cycle);
    the slide fades out toward y1."""
    p = ptr32(dst)
    sn = ptr16(sint)
    y = y0
    span = y1 - y0
    while y < y1:
        v = int(sn[(y * 9 + t) & 255])
        v = (v ^ 0x8000) - 0x8000
        v2 = int(sn[(y * 23 - t * 2) & 255])
        v2 = (v2 ^ 0x8000) - 0x8000
        d = ((v * 2 + v2) * amp * (y1 - y)) // (span * 49152)
        row = y * w
        if d > 0:
            k = w - 1
            while k >= d:
                p[row + k] = p[row + k - d]
                k -= 1
        elif d < 0:
            k = 0
            e = w + d
            while k < e:
                p[row + k] = p[row + k - d]
                k += 1
        y += 1


@micropython.viper
def aurora(x: int, v: int, q: int, dst, w: int, h: int, sint, pal, t: int):
    """Curtains of light into a w x h buffer (meant to be scaled up and
    added onto the picture): folds that sway along each row, brightest in a
    band that drifts up and down, coloured through the 64-entry pal."""
    p = ptr32(dst)
    sn = ptr16(sint)
    c = ptr32(pal)
    q = 0
    for y in range(h):
        # how bright this row may be: a soft band, moving with time
        band = int(sn[(y * 2 + (t >> 1)) & 255])
        band = ((band ^ 0x8000) - 0x8000 + 16384) >> 9      # 0..64
        band = (band * band) >> 6                           # soft edges
        if y > h - 24:
            band = (band * (h - y)) // 24                   # fading out at the bottom
        if band == 0:
            x = 0
            while x < w:
                p[q] = 0
                q += 1
                x += 1
            continue
        sway = int(sn[(y * 3 + t) & 255])
        sway = ((sway ^ 0x8000) - 0x8000) >> 10
        x = 0
        while x < w:
            v = int(sn[(x * 4 + sway + t) & 255])
            v = (v ^ 0x8000) - 0x8000
            v2 = int(sn[(x * 9 - t * 2 + (y >> 1)) & 255])
            v2 = (v2 ^ 0x8000) - 0x8000
            v = (v + v2 + 32768) >> 10                       # 0..64
            v = (v * v * band) >> 11                          # folds, sharpened
            p[q] = c[v if v < 63 else 63]
            q += 1
            x += 1

