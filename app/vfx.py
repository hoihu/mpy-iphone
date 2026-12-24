# Effects for the arcade games, compiled to aarch64 machine code by
# @micropython.viper: they draw straight into an fbdev.FB's pixels (its
# buffer interface, ptr32), so they cost what a C loop costs rather than a
# Python one.
#
#   sparks_burst / sparks_step   hundreds of glowing sparks (gamekit.Sparks)
#   stars_step                   NEBULA STRIKE's starfield, with warp streaks
#   shimmer                      heat haze: rows of pixels wobbling sideways
#   aurora                       PRISM BREAK's curtains of light, low-res
#   clouds / grow2 / starfield   NEBULA STRIKE's space: a nebula of noise,
#                                made small and doubled; the stars in it
#   sphere / rings               ... and its planets: lit, textured balls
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



@micropython.viper
def clouds(dst, lw: int, lh: int, y0: int, y1: int, prm, pal, sint):
    """Rows y0 to y1 of a nebula, lw x lh, that repeats from bottom to top:
    clouds of five octaves of value noise, thinned to wisps, coloured
    through the 256-entry pal by a slow plasma (and dark where its colours
    meet: lanes of dust). prm, ints: seed, cells of the coarsest noise from
    top to bottom, the density below which there is nothing (0..255), gain
    (Q6), the sky's own colour, brightness (Q8)."""
    p = ptr32(dst)
    q = ptr32(prm)
    c = ptr32(pal)
    sn = ptr16(sint)
    seed = int(q[0])
    py = int(q[1])
    thr = int(q[2])
    gain = int(q[3])
    base = int(q[4])
    bright = int(q[5])
    br = (base >> 16) & 255
    bg = (base >> 8) & 255
    bb = base & 255
    step = (py << 16) // lh             # cells a pixel, Q16
    y = y0
    while y < y1:
        ya = (y << 8) // lh             # 0..255 down the picture: sines of it repeat
        w0 = int(sn[(ya * 2) & 255])
        w0 = ((w0 ^ 0x8000) - 0x8000) >> 8          # the row's sideways warp, +-64
        o = y * lw
        x = 0
        while x < lw:
            w1 = int(sn[(ya * 5 + x) & 255])
            w1 = w0 + (((w1 ^ 0x8000) - 0x8000) >> 10)
            w2 = int(sn[(x + 40) & 255])
            w2 = ((w2 ^ 0x8000) - 0x8000) >> 8
            w3 = int(sn[(x * 3 + ya * 4) & 255])
            w2 += ((w3 ^ 0x8000) - 0x8000) >> 10
            fx0 = (x + w1 + 64) * step
            fy0 = (y + w2 + lh) * step
            n = 0
            k = 0
            while k < 5:
                fx = fx0 << k
                fy = fy0 << k
                ix = fx >> 16
                per = py << k
                iy = (fy >> 16) % per
                iy1 = iy + 1
                if iy1 >= per:
                    iy1 = 0
                tx = (fx >> 8) & 255
                ty = (fy >> 8) & 255
                tx = (tx * tx * (768 - 2 * tx)) >> 16
                ty = (ty * ty * (768 - 2 * ty)) >> 16
                s0 = seed + k * 7919
                h = (ix * 668265261 + iy * 374761393 + s0) & 0xFFFFFFFF
                h ^= h >> 15
                h = (h * 739982445) & 0xFFFFFFFF
                v00 = (h ^ (h >> 12)) & 255
                h = ((ix + 1) * 668265261 + iy * 374761393 + s0) & 0xFFFFFFFF
                h ^= h >> 15
                h = (h * 739982445) & 0xFFFFFFFF
                v10 = (h ^ (h >> 12)) & 255
                h = (ix * 668265261 + iy1 * 374761393 + s0) & 0xFFFFFFFF
                h ^= h >> 15
                h = (h * 739982445) & 0xFFFFFFFF
                v01 = (h ^ (h >> 12)) & 255
                h = ((ix + 1) * 668265261 + iy1 * 374761393 + s0) & 0xFFFFFFFF
                h ^= h >> 15
                h = (h * 739982445) & 0xFFFFFFFF
                v11 = (h ^ (h >> 12)) & 255
                a = v00 + (((v10 - v00) * tx) >> 8)
                b = v01 + (((v11 - v01) * tx) >> 8)
                n += (a + (((b - a) * ty) >> 8)) >> k
                k += 1
            n = (n * 255) // 495                    # 0..255, mostly about 128
            d = ((n - thr) * gain) >> 6
            # wisps: a bright seam where the clouds begin
            f = n - thr - 10
            if f < 0:
                f = 0 - f
            if f < 12:
                d += (12 - f) * 7
            if d <= 0:
                p[o + x] = base
                x += 1
                continue
            # which colour: a plasma that repeats down the picture, ruffled by the clouds
            a = int(sn[(x * 2 + ya * 2 + 30) & 255])
            a = (a ^ 0x8000) - 0x8000
            b = int(sn[(ya * 3 - x + 100) & 255])
            b = (b ^ 0x8000) - 0x8000
            m = (a + b) >> 8                        # -128..128
            if m < -24:
                # the plasma's low ground stays dark: the nebula is not everywhere
                f = m + 88
                if f <= 0:
                    p[o + x] = base
                    x += 1
                    continue
                d = (d * f) >> 6
            d += (d * d) >> 7                       # the thick of it brighter still
            if d > 255:
                d = 255
            hi = 128 + (m >> 1) + (n - 128)
            if hi < 0:
                hi = 0
            elif hi > 255:
                hi = 255
            col = int(c[hi])
            d = (d * bright) >> 8
            r = br + ((((col >> 16) & 255) * d) >> 8)
            g = bg + ((((col >> 8) & 255) * d) >> 8)
            b = bb + (((col & 255) * d) >> 8)
            if r > 255:
                r = 255
            if g > 255:
                g = 255
            if b > 255:
                b = 255
            p[o + x] = (r << 16) | (g << 8) | b
            x += 1
        y += 1


@micropython.viper
def grow2(src, lw: int, lh: int, dst, w: int):
    """dst (2 lw by 2 lh, w ints a row) = src at twice its size, smoothly;
    the bottom row runs into the top one."""
    s = ptr32(src)
    d = ptr32(dst)
    y = 0
    while y < lh:
        y2 = y + 1
        if y2 >= lh:
            y2 = 0
        r0 = y * lw
        r1 = y2 * lw
        o = 2 * y * w
        x = 0
        while x < lw:
            x2 = x + 1
            if x2 >= lw:
                x2 = x
            a = int(s[r0 + x]) & 0xFEFEFE
            b = int(s[r0 + x2]) & 0xFEFEFE
            e = int(s[r1 + x]) & 0xFEFEFE
            f = int(s[r1 + x2]) & 0xFEFEFE
            d[o] = a
            d[o + 1] = (a + b) >> 1
            d[o + w] = (a + e) >> 1
            d[o + w + 1] = ((((a + b) >> 1) & 0xFEFEFE) + (((e + f) >> 1) & 0xFEFEFE)) >> 1
            o += 2
            x += 1
        y += 1


@micropython.viper
def starfield(dst, w: int, h: int, n: int, seed: int, dim: int):
    """n stars added to a picture: most of them faint, a few bright with a
    cross of light, in the colours stars have; dim (Q8) scales them. Near
    the bottom they run on at the top."""
    p = ptr32(dst)
    i = 0
    while i < n:
        seed ^= (seed << 13) & 0xFFFFFFFF
        seed ^= seed >> 17
        seed ^= (seed << 5) & 0xFFFFFFFF
        x = 3 + (seed & 0xFFFF) % (w - 6)
        y = ((seed >> 16) & 0xFFFF) % h
        seed ^= (seed << 13) & 0xFFFFFFFF
        seed ^= seed >> 17
        seed ^= (seed << 5) & 0xFFFFFFFF
        b = seed & 255
        b = 26 + ((((b * b) >> 8) * b) >> 8)        # few are bright
        b = (b * dim) >> 8
        t = (seed >> 8) & 7                         # blue-white, white, yellow, orange, red
        if t < 2:
            col = (((b * 190) >> 8) << 16) | (((b * 215) >> 8) << 8) | b
        elif t < 5:
            col = (b << 16) | (b << 8) | b
        elif t < 7:
            col = (b << 16) | (((b * 225) >> 8) << 8) | ((b * 170) >> 8)
        else:
            col = (b << 16) | (((b * 160) >> 8) << 8) | ((b * 120) >> 8)
        arm = 0
        if b > 150:
            arm = (b - 130) >> 4
        k = 0 - arm
        while k <= arm:
            j = 0
            while j < 2:
                # one arm across, one down; fainter away from the middle
                xx = x
                yy = y
                if j == 0:
                    xx = x + k
                else:
                    yy = y + k
                    if yy < 0:
                        yy += h
                    elif yy >= h:
                        yy -= h
                a = k
                if a < 0:
                    a = 0 - a
                f = 256
                if a > 0:
                    f = 150 // (a + 1)
                add = ((((col >> 16) & 255) * f >> 8) << 16) | ((((col >> 8) & 255) * f >> 8) << 8) | ((col & 255) * f >> 8)
                if j == 0 or k != 0:
                    q = yy * w + xx
                    a = int(p[q])
                    t = (a & 0x7F7F7F) + (add & 0x7F7F7F)
                    sm = t ^ ((a ^ add) & 0x808080)
                    ov = ((a & add) | ((a | add) & (sm ^ 0xFFFFFF))) & 0x808080
                    p[q] = (sm | ((ov >> 7) * 0xFF)) & 0xFFFFFF
                j += 1
            k += 1
        i += 1


@micropython.viper
def sphere(dst, w: int, y0: int, y1: int, prm, pal):
    """Rows y0 to y1 of a planet: a ball lit from one side, its surface
    three-dimensional noise looked up in the 256-entry pal, so that it
    wraps round without a seam; the night side is all but black (never
    quite: black is what blit() leaves out). prm, ints:
      0-2    centre x, y and radius
      3, 4   cosine and sine (Q12) of the tilt of its axis
      5, 6   ... of how far it has turned about that axis
      7-9    toward the light (Q8): x, y (down), z (toward the viewer)
      10     kind: 0 gas (bands of pal from pole to pole, stirred by the
             noise), 1 earth (pal by height, with ice at the poles, clouds
             and lights at night), 2 lava (pal by height; cracks that
             glow), 3 rock or ice (pal by height)
      11     seed; 12 noise cells a pixel (Q12); 13 octaves
      14     gas: how far the noise moves the bands; lava: how wide the
             cracks are; earth: sea level
      15     the air's colour at the rim (0: none)
      16     earth: clouds from this much noise on (0: none)
      17-20  gas: a storm's x and y from the centre (as turned), its
             radius and colour (radius 0: none)"""
    p = ptr32(dst)
    q = ptr32(prm)
    c = ptr32(pal)
    cx = int(q[0])
    cy = int(q[1])
    r = int(q[2])
    ct = int(q[3])
    ct = (ct ^ 0x80000000) - 0x80000000
    st = int(q[4])
    st = (st ^ 0x80000000) - 0x80000000
    cs = int(q[5])
    cs = (cs ^ 0x80000000) - 0x80000000
    ss = int(q[6])
    ss = (ss ^ 0x80000000) - 0x80000000
    lx = int(q[7])
    lx = (lx ^ 0x80000000) - 0x80000000
    ly = int(q[8])
    ly = (ly ^ 0x80000000) - 0x80000000
    lz = int(q[9])
    lz = (lz ^ 0x80000000) - 0x80000000
    kind = int(q[10])
    seed = int(q[11])
    fq = int(q[12])
    octs = int(q[13])
    turb = int(q[14])
    air = int(q[15])
    cthr = int(q[16])
    spx = int(q[17])
    spx = (spx ^ 0x80000000) - 0x80000000
    spy = int(q[18])
    spy = (spy ^ 0x80000000) - 0x80000000
    spr = int(q[19])
    spc = int(q[20])
    r2 = r * r
    norm = 510 - (510 >> octs)
    y = y0
    while y < y1:
        dy = y - cy
        rest = r2 - dy * dy
        if rest <= 0:
            y += 1
            continue
        hw = r                          # half the row's width: a square root, by Newton
        k = 0
        while k < 12:
            hw = (hw + rest // hw) >> 1
            if hw < 1:
                hw = 1
            k += 1
        z = 1
        x = cx - hw
        xe = cx + hw
        first = 1
        while x <= xe:
            dx = x - cx
            zz = rest - dx * dx
            if zz <= 0:
                x += 1
                continue
            k = 12 if first else 3
            first = 0
            while k > 0:
                z = (z + zz // z) >> 1
                if z < 1:
                    z = 1
                k -= 1
            # how much light: the surface faces (dx, dy, z)
            num = dx * lx + dy * ly + z * lz
            if num >= 0:
                lit = num // r
            else:
                lit = 0 - ((0 - num) // r)
            lit = lit + (lit >> 2) + 22
            if lit < 0:
                lit = 0
            elif lit > 256:
                lit = 256
            lit = (lit * 7) >> 3        # not so bright that what flies in front is lost
            # the same point on the ball as it lies: tilted, turned
            X = (dx * ct + dy * st) >> 12
            Y = (dy * ct - dx * st) >> 12
            Xr = (X * cs + z * ss) >> 12
            Zr = (z * cs - X * ss) >> 12
            n = 0
            cn = 0
            ps = 0
            while ps < 2:
                ax = (Xr + 2 * r) * fq << ps
                ay = (Y + 2 * r) * fq << ps
                az = (Zr + 2 * r) * fq << ps
                s0 = seed + ps * 104729
                acc = 0
                k = 0
                kn = octs if ps == 0 else 3
                while k < kn:
                    fx = ax << k
                    fy = ay << k
                    fz = az << k
                    ix = fx >> 12
                    iy = fy >> 12
                    iz = fz >> 12
                    tx = (fx >> 4) & 255
                    ty = (fy >> 4) & 255
                    tz = (fz >> 4) & 255
                    tx = (tx * tx * (768 - 2 * tx)) >> 16
                    ty = (ty * ty * (768 - 2 * ty)) >> 16
                    tz = (tz * tz * (768 - 2 * tz)) >> 16
                    g0 = (ix * 668265261 + iy * 374761393 + iz * 1274126177 + s0 + k * 7919) & 0xFFFFFFFF
                    # the eight corners of the cell, two at a time along x
                    h = g0
                    h ^= h >> 15
                    h = (h * 739982445) & 0xFFFFFFFF
                    a = (h ^ (h >> 12)) & 255
                    h = (g0 + 668265261) & 0xFFFFFFFF
                    h ^= h >> 15
                    h = (h * 739982445) & 0xFFFFFFFF
                    b = (h ^ (h >> 12)) & 255
                    v0 = a + (((b - a) * tx) >> 8)
                    h = (g0 + 374761393) & 0xFFFFFFFF
                    h ^= h >> 15
                    h = (h * 739982445) & 0xFFFFFFFF
                    a = (h ^ (h >> 12)) & 255
                    h = (g0 + 374761393 + 668265261) & 0xFFFFFFFF
                    h ^= h >> 15
                    h = (h * 739982445) & 0xFFFFFFFF
                    b = (h ^ (h >> 12)) & 255
                    v1 = a + (((b - a) * tx) >> 8)
                    u0 = v0 + (((v1 - v0) * ty) >> 8)
                    g1 = (g0 + 1274126177) & 0xFFFFFFFF
                    h = g1
                    h ^= h >> 15
                    h = (h * 739982445) & 0xFFFFFFFF
                    a = (h ^ (h >> 12)) & 255
                    h = (g1 + 668265261) & 0xFFFFFFFF
                    h ^= h >> 15
                    h = (h * 739982445) & 0xFFFFFFFF
                    b = (h ^ (h >> 12)) & 255
                    v0 = a + (((b - a) * tx) >> 8)
                    h = (g1 + 374761393) & 0xFFFFFFFF
                    h ^= h >> 15
                    h = (h * 739982445) & 0xFFFFFFFF
                    a = (h ^ (h >> 12)) & 255
                    h = (g1 + 374761393 + 668265261) & 0xFFFFFFFF
                    h ^= h >> 15
                    h = (h * 739982445) & 0xFFFFFFFF
                    b = (h ^ (h >> 12)) & 255
                    v1 = a + (((b - a) * tx) >> 8)
                    u1 = v0 + (((v1 - v0) * ty) >> 8)
                    acc += (u0 + (((u1 - u0) * tz) >> 8)) >> k
                    k += 1
                if ps == 0:
                    n = (acc * 255) // norm
                    n = 128 + (n - 128) * 2         # spread: the noise crowds about its middle
                    if n < 0:
                        n = 0
                    elif n > 255:
                        n = 255
                    if kind != 1 or cthr == 0:
                        ps = 2
                else:
                    cn = (acc * 255) // 446
                ps += 1
            er = 0                      # light of its own, whatever the sun does
            eg = 0
            eb = 0
            if kind == 0:
                i = ((Y + r) * 255) // (2 * r) + (((n - 128) * turb) >> 7)
                if i < 0:
                    i = 0
                elif i > 255:
                    i = 255
                col = int(c[i])
                if spr > 0 and Zr > 0:
                    ex = Xr - spx
                    ey = (Y - spy) * 2
                    e = ex * ex + ey * ey
                    if e < spr * spr:
                        f = 256 - (e * 256) // (spr * spr)
                        col = ((((col >> 16) & 255) * (256 - f) + ((spc >> 16) & 255) * f) >> 8 << 16) | \
                              ((((col >> 8) & 255) * (256 - f) + ((spc >> 8) & 255) * f) >> 8 << 8) | \
                              (((col & 255) * (256 - f) + (spc & 255) * f) >> 8)
            elif kind == 1:
                i = n
                a = Y
                if a < 0:
                    a = 0 - a
                a = (a * 256) // r
                if a > 196:
                    i += (a - 196) * 5              # ice toward the poles
                    if i > 255:
                        i = 255
                col = int(c[i])
                if lit < 10 and i > turb + 6 and i < turb + 50:
                    h = (x * 668265261 + y * 374761393) & 0xFFFFFFFF
                    h ^= h >> 15
                    h = (h * 739982445) & 0xFFFFFFFF
                    if (h >> 12) & 31 == 0:
                        er = 80                     # towns, on the night side
                        eg = 60
                        eb = 26
                if cthr > 0 and cn > cthr:
                    f = (cn - cthr) * 7
                    if f > 256:
                        f = 256
                    col = ((((col >> 16) & 255) * (256 - f) + 250 * f) >> 8 << 16) | \
                          ((((col >> 8) & 255) * (256 - f) + 250 * f) >> 8 << 8) | \
                          (((col & 255) * (256 - f) + 255 * f) >> 8)
                    er = (er * (256 - f)) >> 8
                    eg = (eg * (256 - f)) >> 8
                    eb = (eb * (256 - f)) >> 8
            elif kind == 2:
                col = int(c[n])
                a = n - 128
                if a < 0:
                    a = 0 - a
                if a * 2 < turb:
                    f = 256 - (a * 512) // turb
                    er = (255 * f) >> 8
                    eg = (150 * f * f) >> 16
                    eb = (40 * f * f) >> 16
            else:
                col = int(c[n])
            rr = ((((col >> 16) & 255) * lit) >> 8) + er
            gg = ((((col >> 8) & 255) * lit) >> 8) + eg
            bb = (((col & 255) * lit) >> 8) + eb
            if air:
                f = 256 - (z * 256) // r            # 0 in the middle, 256 at the rim
                f = (f * f) >> 8
                f = (((f * f) >> 8) * lit) >> 8
                rr += (((air >> 16) & 255) * f) >> 8
                gg += (((air >> 8) & 255) * f) >> 8
                bb += ((air & 255) * f) >> 8
            if rr > 255:
                rr = 255
            if gg > 255:
                gg = 255
            if bb > 255:
                bb = 255
            if bb < 2:
                bb = 2
            p[y * w + x] = (rr << 16) | (gg << 8) | bb
            x += 1
        y += 1


@micropython.viper
def rings(dst, w: int, y0: int, y1: int, prm, bands):
    """Rows y0 to y1 of a planet's rings, drawn over (and behind) a ball
    made by sphere(): thin, seen at a slant, in bands of their own
    brightness (bands: 256 bytes from the inner edge out, 0 a gap), dark
    where the planet's shadow falls. prm, ints: the planet's centre x, y
    and radius; the rings' inner and outer radius; cosine and sine (Q12) of
    their tilt on the screen; how much flatter they look than they are
    (Q8: 256 / sin of the slant); toward the light x, y (Q8); colour."""
    p = ptr32(dst)
    q = ptr32(prm)
    bd = ptr8(bands)
    cx = int(q[0])
    cy = int(q[1])
    r = int(q[2])
    rin = int(q[3])
    rout = int(q[4])
    ct = int(q[5])
    ct = (ct ^ 0x80000000) - 0x80000000
    st = int(q[6])
    st = (st ^ 0x80000000) - 0x80000000
    inv = int(q[7])
    lx = int(q[8])
    lx = (lx ^ 0x80000000) - 0x80000000
    ly = int(q[9])
    ly = (ly ^ 0x80000000) - 0x80000000
    col = int(q[10])
    r2 = r * r
    y = y0
    while y < y1:
        dy = y - cy
        x = cx - rout
        while x <= cx + rout:
            dx = x - cx
            X = (dx * ct + dy * st) >> 12
            Y = (dy * ct - dx * st) >> 12
            Yp = (Y * inv) >> 8
            rho2 = X * X + Yp * Yp
            if rho2 < rin * rin or rho2 >= rout * rout:
                x += 1
                continue
            d2 = dx * dx + dy * dy
            if Y < 0 and d2 < r2:
                x += 1                  # the far half, behind the planet
                continue
            rho = (rin + rout) >> 1
            rho = (rho + rho2 // rho) >> 1
            rho = (rho + rho2 // rho) >> 1
            rho = (rho + rho2 // rho) >> 1
            b = int(bd[((rho - rin) * 255) // (rout - rin)])
            if b == 0:
                x += 1
                continue
            al = dx * lx + dy * ly      # how far toward the light, Q8
            if al < 0 and d2 - ((al * al) >> 16) < r2:
                b = (b * 36) >> 8       # in the planet's shadow
            rr = (((col >> 16) & 255) * b) >> 8
            gg = (((col >> 8) & 255) * b) >> 8
            bb = ((col & 255) * b) >> 8
            if bb < 2:
                bb = 2
            p[y * w + x] = (rr << 16) | (gg << 8) | bb
            x += 1
        y += 1
