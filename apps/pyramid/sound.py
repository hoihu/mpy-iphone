# LOST PYRAMID's music and sounds (soundtrack.py plays them; how they are made:
# sdk/music.py). "tomb": setting out, with darbuka, claps, an oud and a pipe, in
# D. "oasis", while the
# guardians are about: lighter, a thumb piano and a flute, in G.
import array
import math

import micropython
from music import bell, burst, fm, glide, hz, noise, note, sweep, voice


# The pyramid: a caravan sets out. D major with a C in it, a maqsum beat (dum,
# tek, tek, dum, tek), an oud and a pipe that carry the tune: eight bars of
# it, eight of an answer that climbs.
TOMB_CHORDS = ((50, 57, 62, 66), (50, 57, 62, 66), (43, 59, 62, 67), (50, 57, 62, 66), (48, 60, 64, 67), (43, 59, 62, 67), (45, 57, 61, 64), (50, 57, 62, 66),
               (43, 59, 62, 67), (50, 57, 62, 66), (45, 57, 61, 64), (47, 59, 62, 66), (43, 59, 62, 67), (50, 57, 62, 66), (45, 57, 61, 64), (45, 57, 61, 67))

# (note, sixteenth in the bar, sixteenths long), a bar each
TOMB_TUNE = (((74, 0, 4), (78, 4, 2), (79, 6, 2), (81, 8, 6), (78, 14, 2)), ((81, 0, 4), (83, 4, 2), (81, 6, 2), (78, 8, 7)),
             ((79, 0, 4), (81, 4, 2), (83, 6, 2), (86, 8, 6), (83, 14, 2)), ((81, 0, 6), (78, 6, 2), (74, 8, 7)),
             ((76, 0, 4), (79, 4, 4), (84, 8, 6), (83, 14, 2)), ((83, 0, 4), (81, 4, 2), (79, 6, 2), (83, 8, 7)),
             ((81, 0, 3), (79, 3, 3), (76, 6, 2), (73, 8, 4), (76, 12, 4)), ((74, 0, 9), (69, 12, 2), (73, 14, 2)),
             ((86, 0, 4), (83, 4, 4), (79, 8, 4), (83, 12, 4)), ((81, 0, 4), (78, 4, 4), (81, 8, 6), (86, 14, 2)),
             ((85, 0, 4), (81, 4, 4), (76, 8, 4), (81, 12, 4)), ((83, 0, 6), (78, 6, 2), (83, 8, 7)),
             ((79, 0, 4), (83, 4, 4), (86, 8, 4), (91, 12, 4)), ((90, 0, 4), (86, 4, 4), (81, 8, 7)),
             ((88, 0, 3), (85, 3, 3), (81, 6, 2), (83, 8, 4), (85, 12, 4)), ((81, 0, 6), (81, 8, 2), (83, 10, 2), (85, 12, 2), (88, 14, 2)))


def _darbuka(bus, n, t, s16, seed, hits):
    """hits: (sixteenth, "d" dum, "t" tek, "k" a light one, loudness)."""
    for k, what, a in hits:
        at = t + k * s16
        if what == "d":
            sweep(bus, n, at, 9000, hz(165), glide(.55, 5000), 3, a, 30, 7)
            seed = burst(bus, n, at, 1600, a // 3, 20, 5, 900, 300, seed)
        elif what == "t":
            sweep(bus, n, at, 2600, hz(620), glide(.8, 2600), 3, a * 2 // 3, 12, 5)
            seed = burst(bus, n, at, 2400, a, 14, 5, 3800, 2000, seed)
        else:
            seed = burst(bus, n, at, 1300, a, 12, 4, 3300, 2200, seed)
    return seed


def _clap(bus, n, t, a, seed):
    for d in (0, 420, 900):
        seed = burst(bus, n, t + d, 2600 if d == 900 else 700, a, 16, 5, 2700, 1500, seed)
    return seed


def _tomb(master, fx, n, s16, tell):
    bar = 16 * s16
    seed = 0x1357BEEF
    for b, ch in enumerate(TOMB_CHORDS):
        t = b * bar
        root = ch[0]
        # the bass walks: root, root, fifth
        for k, m, ln in ((0, root, 5), (6, root, 2), (8, root + 7, 4), (12, root + 12, 2), (14, root + 7, 2)):
            inc = note(m)
            voice(master, n, t + k * s16, ln * s16 - 900, inc, inc >> 9, 0, 1050, 90, 1600, 9, 260, 1500, 0)
        # the oud strums off the beat
        for k in (2, 6, 10, 12, 14):
            for i, m in enumerate(ch[1:]):
                inc = note(m + 12)
                fm(fx, n, t + k * s16 + i * 260, 9000, inc, inc, 1700, 7, 420 if k != 10 else 560, 40, 1500, 8)
        # a soft bed under it
        for m in ch[1:]:
            inc = note(m)
            voice(master, n, t, bar - 6000, inc, inc >> 8, 0, 190, 5000, 9000, 0, 700, 300, 0)
        full = b % 4 != 3
        seed = _darbuka(master, n, t, s16, seed, ((0, "d", 3000), (2, "t", 1500), (4, "k", 500), (6, "t", 1300), (8, "d", 2700), (10, "k", 600), (12, "t", 1500), (14, "k", 700))
                        if full else ((0, "d", 3000), (2, "t", 1500), (6, "t", 1300), (8, "d", 2700), (10, "t", 1100), (11, "t", 900), (12, "t", 1500), (13, "k", 900), (14, "t", 1300), (15, "t", 1500)))
        for k in range(0, 16, 2):         # a tambourine keeps going
            seed = noise(master, n, t + k * s16, 1500, 420 if k % 4 else 260, 6, 1, seed)
        if b >= 8 or b in (3, 7):
            for k in (4, 12):
                seed = _clap(fx, n, t + k * s16, 1000, seed)
        tell()
        # the tune: the pipe, and the oud with it an octave below
        for m, k, ln in TOMB_TUNE[b]:
            inc = note(m)
            at = t + k * s16
            voice(fx, n, at, ln * s16 - 1300, inc, inc >> 9, 1, 1250, 1100, 2600, 0, 3000, 0, 7 if ln > 3 else 2)
            seed = burst(fx, n, at, 1500, 260, 300, 6, 3600, 2400, seed)
            inc = note(m - 12)
            fm(fx, n, at, 12000, inc, inc, 2600, 7, 1050, 30, 2600, 9)
            if b >= 8 and ln >= 4:        # in the answer a second voice below
                inc = note(ch[2] + 12 if m - 12 > ch[2] + 3 else ch[1] + 12)
                voice(fx, n, at, ln * s16 - 1500, inc, inc >> 9, 1, 520, 1500, 3000, 0, 2400, 0, 5)
        tell()
    return 3, 1150, 1700


# Every other pyramid: shade and water. G major without its half tones.
OASIS_CHORDS = ((43, 59, 62, 67), (40, 59, 64, 67), (48, 60, 64, 67), (50, 57, 62, 66), (43, 59, 62, 67), (47, 59, 62, 66), (48, 60, 64, 69), (50, 57, 62, 67))
OASIS_ARP = (0, 2, 1, 3, 2, 1, 3, 2)
OASIS_FLUTE = ((86, 0, 6), (83, 6, 2), (81, 8, 7), (79, 16, 4), (81, 20, 4), (83, 24, 7), (88, 32, 6), (86, 38, 2), (83, 40, 7), (81, 48, 4), (79, 52, 2), (81, 54, 9),
               (91, 64, 6), (88, 70, 2), (86, 72, 7), (83, 80, 4), (86, 84, 4), (90, 88, 7), (88, 96, 4), (86, 100, 4), (83, 104, 4), (81, 108, 4), (79, 112, 4), (81, 116, 4), (83, 120, 7))


def _oasis(master, fx, n, s16, tell):
    bar = 16 * s16
    seed = 0x0A515
    for b, ch in enumerate(OASIS_CHORDS):
        t = b * bar
        for k, m, ln in ((0, ch[0], 6), (8, ch[0] + 7, 4), (12, ch[0] + 12, 3)):
            inc = note(m)
            voice(master, n, t + k * s16, ln * s16, inc, inc >> 9, 1, 1500, 200, 3000, 10, 900, 1200, 0)
        for m in ch[1:]:
            inc = note(m)
            voice(master, n, t, bar - 8000, inc, inc >> 8, 0, 230, 9000, 12000, 0, 520, 300, 0)
        for k in range(16):               # the thumb piano
            m = ch[1 + OASIS_ARP[k % 8] % 3] + (24 if OASIS_ARP[k % 8] == 3 else 12)
            inc = note(m)
            fm(fx, n, t + k * s16 + (260 if k % 2 else 0), 9000, inc, inc * 3, 900, 6, 1000 if k % 4 == 0 else 680, 24, 2600, 9)
        seed = _darbuka(master, n, t, s16, seed, ((0, "d", 1900), (3, "k", 500), (6, "t", 800), (8, "k", 500), (10, "d", 1500), (12, "t", 850), (14, "k", 600)))
        for k in range(16):
            seed = noise(master, n, t + k * s16, 1000, 230 if k % 4 == 2 else 120, 5, 1, seed)
        tell()
    for m, at, ln in OASIS_FLUTE:
        inc = note(m)
        voice(fx, n, at * s16, ln * s16 - 1800, inc, inc >> 10, 1, 1200, 2600, 5000, 0, 2300, 0, 8)
        seed = burst(fx, n, at * s16, ln * s16 - 1800, 90, 2500, 0, 2600, 2200, seed)
    tell()
    return 6, 1500, 2300


# In the pyramid
def grit(bus, n, count, length, amp, dk, cut, seed, hp=0):
    """Many small sounds strewn over a loop (they go round its end)."""
    for i in range(count):
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        at = (seed >> 8) % n
        a = amp * (40 + (seed >> 5) % 60) // 100
        if hp:
            noise(bus, n, at, length, a, dk, 1, seed)
        else:
            burst(bus, n, at, length, a, 20, dk, cut, cut // 2, seed)


def _fx_tick(bus, n):                   # a button; a mark on the map
    sweep(bus, n, 0, n, hz(520), 0, 3, 3000, 20, 5)
    noise(bus, n, 0, 300, 1200, 4, 1, 9)


def _fx_paper(bus, n):                  # the map unrolls
    s = burst(bus, n, 0, n, 1600, 5000, 0, 1500, 3400, 21)
    for i in range(14):
        s = noise(bus, n, 400 + i * 640 + (i * i * 97) % 500, 900, 900 + (i * 331) % 900, 5, 1, s + i)


def _fx_cloth(bus, n):                  # down on your knees
    burst(bus, n, 0, n, 2400, 1800, 9, 500, 1500, 5)


def _fx_slide(bus, n):                  # sliding over sand
    burst(bus, n, 0, n, 2600, 900, 11, 2600, 700, 6)
    burst(bus, n, 0, n, 1500, 2500, 11, 500, 200, 16)


def _fx_hop(bus, n):
    burst(bus, n, 0, n, 1900, 1200, 8, 700, 2000, 7)


def _fx_land(bus, n):
    sweep(bus, n, 0, 7000, hz(120), glide(.4, 6000), 3, 3000, 20, 7)
    burst(bus, n, 0, n, 2600, 60, 8, 1500, 300, 8)


def _fx_step(bus, n):                   # a sole on sandy stone: heel, grit, toe
    sweep(bus, n, 0, 2200, hz(150), glide(.5, 2200), 3, 1500, 20, 6)
    s = burst(bus, n, 0, 2600, 2300, 40, 7, 1300, 500, 9)
    s = noise(bus, n, 500, 3000, 520, 8, 1, s)
    burst(bus, n, 2300, 3200, 1500, 500, 8, 2600, 900, s)


def _fx_splash(bus, n):
    s = burst(bus, n, 0, n, 2600, 700, 9, 900, 3200, 10)
    for i in range(7):
        sweep(bus, n, 900 + i * 1300, 1400, hz(500 + (i * 373) % 700), glide(1.7, 1400), 3, 500, 60, 7)


def _fx_click(bus, n):                  # the stone gives way under your foot
    sweep(bus, n, 0, 5000, hz(210), glide(.45, 3000), 2, 1700, 10, 6)
    noise(bus, n, 0, 900, 2600, 5, 0, 11)
    noise(bus, n, 2600, 1500, 2200, 5, 0, 12)
    sweep(bus, n, 2600, 3000, hz(140), glide(.5, 3000), 3, 2200, 10, 6)


def _fx_thunk(bus, n):                  # ... and lands in the wall
    sweep(bus, n, 0, 4000, hz(260), glide(.4, 3000), 1, 2600, 10, 6)
    noise(bus, n, 0, 1500, 2600, 5, 0, 14)
    inc = hz(95)
    fm(bus, n, 200, n - 2000, inc, inc * 3, 1500, 8, 1400, 20, 1600, 8)


def _fx_rumble(bus, n):                 # something very large comes loose
    s = burst(bus, n, 0, n, 5200, 9000, 13, 130, 60, 20)
    for i in range(6):
        s = burst(bus, n, 2000 + i * 6700, 9000, 2600, 60, 8, 700, 120, s)
    sweep(bus, n, 0, n, hz(44), glide(.7, n), 3, 2600, 6000, 12)


def _fx_roll(bus, n):                   # a loop: the rolling stone
    s = 31
    for i in range(18):
        s = burst(bus, n, i * n // 18, n // 6, 3600, n // 14, 0, 210, 120, s)
    grit(bus, n, 46, 2600, 1900, 7, 900, 33)


def _fx_skitter(bus, n):                # a loop: a scarab's legs on stone
    for i in range(40):
        at = i * n // 40 + (i * i * 71) % 300
        noise(bus, n, at, 420, 1500 + (i * 577) % 1100, 3, 1, 100 + i)
        sweep(bus, n, at, 500, hz(1500 + (i * 397) % 1300), 0, 1, 380, 10, 3)


def _fx_jar(bus, n):                    # a clay jar breaks: a dull crack, then the shards
    s = burst(bus, n, 0, 6000, 3400, 20, 8, 2600, 500, 61)
    for at, f, a in ((0, 410, 2400), (300, 655, 1700), (2600, 980, 1300), (5200, 1240, 1100), (8300, 890, 900), (12500, 1420, 700), (17000, 1130, 450)):
        inc = hz(f)
        fm(bus, n, at, 2600, inc, inc * 23 // 10, 1900, 6, a, 15, 1800, 7)
        s = noise(bus, n, at, 1200, a * 2 // 3, 5, 0, s)


def _fx_scratch(bus, n):                # claws on a wall: three strokes
    s = 63
    for i in range(3):
        at = i * 5200
        s = burst(bus, n, at, 4200, 2600, 1200, 9, 2400 + 300 * i, 3600, s)
        for k in range(9):
            s = noise(bus, n, at + k * 420, 300, 900 + (k * 313) % 500, 4, 1, s)


@micropython.viper
def _throat(out, n: int, start: int, length: int, st, i0: int, i1: int, a0: int, a1: int, b0: int, b1: int, v0: int, v1: int):
    """A voice: a buzz whose pitch goes from i0 to i1, through a mouth that
    rings at two pitches (a and b, 4096ths: 2 sin(pi f / RATE)), at a loudness
    from v0 to v1. st keeps its state from one piece to the next."""
    o = ptr32(out)
    z = ptr32(st)
    ph = z[0]
    la = (z[1] ^ 0x80000000) - 0x80000000
    ba = (z[2] ^ 0x80000000) - 0x80000000
    lb = (z[3] ^ 0x80000000) - 0x80000000
    bb = (z[4] ^ 0x80000000) - 0x80000000
    sm = (z[5] ^ 0x80000000) - 0x80000000
    i = 0
    while i < length:
        q = (i << 12) // length
        ph = (ph + i0 + (((i1 - i0) >> 12) * q)) & 0xFFFFFFFF
        x = ((ph >> 17) & 0x7FFF) - 16384
        sm += (x - sm) >> 2
        f = a0 + (((a1 - a0) * q) >> 12)
        la += (f * ba) >> 12
        ba += (f * (((sm - la) >> 2) - (ba >> 2))) >> 12
        f = b0 + (((b1 - b0) * q) >> 12)
        lb += (f * bb) >> 12
        bb += (f * (((sm - lb) >> 2) - (bb >> 2))) >> 12
        v = v0 + (((v1 - v0) * q) >> 12)
        p = start + i
        if p < n:
            o[p] += ((ba + (bb >> 1) + (sm >> 4)) * v) >> 12
        i += 1
    z[0] = ph
    z[1] = la
    z[2] = ba
    z[3] = lb
    z[4] = bb
    z[5] = sm


def _say(bus, n, at, points):
    """points: (samples, pitch, the mouth's two pitches, loudness), one after the other."""
    st = array.array("i", (0,) * 6)
    for k in range(len(points) - 1):
        (ln, p, a, b, v), (_, p1, a1, b1, v1) = points[k], points[k + 1]
        _throat(bus, n, at, ln, st, hz(p), hz(p1), _ring(a), _ring(a1), _ring(b), _ring(b1), v, v1)
        at += ln


def _ring(f):
    return int(8192 * math.sin(math.pi * f / 48000))


def _fx_meow(bus, n):                   # "mi-au", a small cat, a question in it
    _say(bus, n, 0, ((2600, 520, 500, 2300, 0), (4200, 610, 620, 2900, 1500), (6000, 760, 1150, 2500, 3600), (8000, 740, 1400, 2100, 4000),
                     (7000, 650, 1100, 1700, 3000), (5000, 590, 750, 1300, 1500), (0, 560, 600, 1100, 0)))
    burst(bus, n, 3000, 24000, 130, 6000, 13, 2600, 1200, 65)


def _fx_purr(bus, n):                   # out and in, out and in; high enough for a small loudspeaker
    s = 67
    at = 0
    k = 0
    while at < n - 6000:
        part = (at * 4 // n) & 1
        edge = at * 4 % n                   # soft where the breath turns
        a = min(edge, n - edge, n // 4) * 4 * 3000 // n
        s = burst(bus, n, at, 1700, a * (3 if part else 4) // 4, 120, 7, 1250 if part else 900, 420, s)
        sweep(bus, n, at, 1500, hz(250 if part else 215), glide(.7, 1500), 1, a * 2 // 3, 100, 7)
        at += (1950 if part else 2130) + (k * 53) % 90
        k += 1


def _fx_gem(bus, n):                    # found: up the scale of the place, and a shimmer
    for i, m in enumerate((74, 78, 81, 86, 90)):
        bell(bus, n, i * 2300, m, 2000 + i * 150, 30000)
    for i in range(9):
        bell(bus, n, 15000 + i * 2300, 93 + (i * 5) % 9, 420, 12000, 5)


def _fx_gold(bus, n):                   # gold: two bright rings, the second a fourth above
    bell(bus, n, 0, 86, 2400, 7000, 6)
    bell(bus, n, 3000, 91, 2900, n - 6200, 6)
    noise(bus, n, 0, 300, 700, 4, 1, 51)


def _fx_won(bus, n):                    # daylight
    for i, m in enumerate((50, 57, 62, 66, 69, 74, 78, 81)):
        inc = note(m)
        voice(bus, n, i * 5200, 62000 - i * 3000, inc, inc >> 8, 0, 620, 3000, 24000, 0, 700, 900, 3)
    for i, m in enumerate((86, 90, 93, 98)):
        bell(bus, n, 40000 + i * 4200, m, 1500, 40000)
    burst(bus, n, 0, n, 1400, n // 2, 0, 200, 2200, 30)


def _fx_crackle(bus, n):                # a loop: a torch near by
    grit(bus, n, 34, 700, 2300, 4, 2600, 41)
    grit(bus, n, 26, 260, 2600, 3, 0, 43, 1)
    s = 45
    for i in range(12):
        s = burst(bus, n, i * n // 12, n // 4, 520, n // 9, 0, 420, 300, s)


# name: (a sixteenth in samples, bars, the peak to aim for, its version (a new
# number renders it anew), the tracks loaded along with it, its function)
TRACKS = {
    "tomb": (6667, 16, 22000, 2, ("tomb",), _tomb),  # 108, 36 s
    "oasis": (7500, 8, 20000, 1, ("oasis",), _oasis),  # 96, 20 s
}

# name: (samples long, loops, its function)
SOUNDS = {
    "tick": (1800, 0, _fx_tick), "paper": (12000, 0, _fx_paper), "cloth": (9000, 0, _fx_cloth),
    "slide": (26000, 0, _fx_slide), "hop": (8000, 0, _fx_hop), "land": (11000, 0, _fx_land),
    "step": (6000, 0, _fx_step), "splash": (14000, 0, _fx_splash), "click": (9000, 0, _fx_click),
    "thunk": (13000, 0, _fx_thunk), "rumble": (62000, 0, _fx_rumble), "roll": (36000, 1, _fx_roll),
    "skitter": (24000, 1, _fx_skitter), "jar": (26000, 0, _fx_jar), "scratch": (17000, 0, _fx_scratch),
    "meow": (34000, 0, _fx_meow), "purr": (110000, 0, _fx_purr), "gem": (52000, 0, _fx_gem),
    "coin": (21000, 0, _fx_gold), "won": (130000, 0, _fx_won), "crackle": (48000, 1, _fx_crackle),
}
