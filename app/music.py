# The arcade's music: a small synthesizer and the loops it renders, one per
# game and one more for the shooter's bosses. soundtrack.py plays them.
#
#   import music
#   buf = music.render("prism")       # the loop: 16-bit samples, 48 kHz, mono
#   music.length("prism")             # ... and how many
#
#   neon    NEON DRIVE      slow synthwave in D minor, 92 beats a minute
#   prism   PRISM BREAK     tranquil: pads, an electric piano, bells; no drums
#   nebula  NEBULA STRIKE   driving, E minor, 126 beats a minute
#   boss    ... its bosses  the same beat, darker: the two fade into each
#                           other without losing it
#   orchard FRUIT MUNCH     cheerful, G major, 104 beats a minute: marimba,
#                           a bouncing bass, a whistled tune, a shaker
#
# And the games' sound effects, made by the same synthesizer:
#
#   buf = music.sound("chime")        # one of SOUNDS: 16-bit samples
#
# The synthesizer is @micropython.viper code: integer oscillators, one-pole
# filters, envelopes, phase modulation, a feedback delay. A loop renders in
# about a second on the phone. The last few functions are the player's
# mixer: music, effects at any pitch, the volume.
import gc

import micropython

RATE = 48000


# --- the synthesizer ---------------------------------------------------------
# Everything adds into buses of n 32-bit samples that wrap around, so a
# note's tail past the end of the loop sounds at its beginning. ptr32 reads
# 32 bits without sign: (v ^ 0x80000000) - 0x80000000 gives the sign back.

@micropython.viper
def voice(out, n: int, start: int, length: int, inc: int, det: int, wave: int, amp: int,
          attack: int, release: int, dk: int, cut: int, cutenv: int, vib: int):
    """One note: two oscillators `det` apart (wave 0 saws, 1 triangles)
    through a one-pole low-pass at `cut` (plus `cutenv` with the envelope),
    with a linear attack and release and, if dk, a decay between them (a
    pluck). vib: vibrato depth. inc: frequency * 2^32 / RATE; amp in 4096ths."""
    o = ptr32(out)
    ph1 = 0
    ph2 = 0x55555555
    lfo = 0
    y = 0
    e = 0                     # the envelope, Q20
    total = length + release
    a_step = (1 << 20) // attack
    r_step = 0
    idx = start % n
    i = 0
    while i < total:
        f = inc
        if vib:
            lfo = (lfo + 520000) & 0xFFFFFFFF      # 5.8 Hz
            t = lfo >> 16
            if t >= 32768:
                t = 65535 - t
            f = inc + (((inc >> 10) * vib * (t - 16384)) >> 14)
        ph1 = (ph1 + f) & 0xFFFFFFFF
        ph2 = (ph2 + f + det) & 0xFFFFFFFF
        a = ph1 >> 16
        b = ph2 >> 16
        if wave == 1:
            if a >= 32768:
                a = 65535 - a
            if b >= 32768:
                b = 65535 - b
            s = (a + b) * 2 - 65536
        else:
            s = a + b - 65536
        if i < attack:
            e += a_step
        elif i >= length:
            if i == length:
                r_step = e // release + 1
            e -= r_step
            if e < 0:
                e = 0
        elif dk and (i & 15) == 0:
            e -= e >> dk
        g = e >> 8            # Q12
        c = cut + ((cutenv * g) >> 12)
        y += ((s - y) * c) >> 12
        v = o[idx]
        v = (v ^ 0x80000000) - 0x80000000
        o[idx] = v + ((((y * g) >> 12) * amp) >> 12)
        idx += 1
        if idx >= n:
            idx = 0
        i += 1


@micropython.viper
def fm(out, n: int, start: int, length: int, inc: int, minc: int, index: int, idk: int,
       amp: int, attack: int, release: int, dk: int):
    """One note of phase modulation: a sine at `inc` whose phase a sine at
    `minc` pushes about, by up to `index` (1024 = one radian), less as it
    dies (idk). With minc = inc an electric piano, with 3.5 times inc a
    bell. The loudness decays by dk; both decays halve every 11 * 2^dk
    samples."""
    o = ptr32(out)
    ph = 0
    mph = 0
    e = 0                     # the loudness, Q20
    ie = 1 << 20              # the index's envelope, Q20
    k = (index * 20861) >> 10     # phase per unit of the modulator, at full index
    total = length + release
    a_step = (1 << 20) // attack
    r_step = 0
    idx = start % n
    i = 0
    while i < total:
        mph = (mph + minc) & 0xFFFFFFFF
        x = (mph >> 16) - 32768
        ax = x
        if ax < 0:
            ax = 0 - ax
        m = (x * (32768 - ax)) >> 13          # a parabola for a sine
        ph = (ph + inc) & 0xFFFFFFFF
        x = (((ph + m * ((k * (ie >> 8)) >> 12)) & 0xFFFFFFFF) >> 16) - 32768
        ax = x
        if ax < 0:
            ax = 0 - ax
        s = (x * (32768 - ax)) >> 13
        if i < attack:
            e += a_step
        elif i >= length:
            if i == length:
                r_step = e // release + 1
            e -= r_step
            if e < 0:
                e = 0
        if (i & 15) == 0:
            ie -= ie >> idk
            if i >= attack and i < length:
                e -= e >> dk
        v = o[idx]
        v = (v ^ 0x80000000) - 0x80000000
        o[idx] = v + ((((s * (e >> 8)) >> 12) * amp) >> 12)
        idx += 1
        if idx >= n:
            idx = 0
        i += 1


@micropython.viper
def kick(out, n: int, start: int, amp: int, inc: int, low: int):
    """A kick drum: a sine falling from `inc` to `low`, dying away."""
    o = ptr32(out)
    ph = 0
    e = 1 << 20
    idx = start % n
    i = 0
    while i < 12000:
        inc -= (inc - low) >> 10
        ph = (ph + inc) & 0xFFFFFFFF
        x = (ph >> 16) - 32768
        ax = x
        if ax < 0:
            ax = 0 - ax
        s = (x * (32768 - ax)) >> 13      # a parabola for a sine
        if (i & 15) == 0:
            e -= e >> 7
        v = o[idx]
        v = (v ^ 0x80000000) - 0x80000000
        o[idx] = v + ((((s * (e >> 8)) >> 12) * amp) >> 12)
        idx += 1
        if idx >= n:
            idx = 0
        i += 1


@micropython.viper
def noise(out, n: int, start: int, length: int, amp: int, dk: int, hp: int, seed: int) -> int:
    """A burst of noise dying away: a snare (hp 0, the top tamed) or a hi-hat
    (hp 1, only the top). Returns the generator's state for the next call."""
    o = ptr32(out)
    e = 1 << 20
    lp = 0
    idx = start % n
    i = 0
    while i < length:
        seed = (seed * 1664525 + 1013904223) & 0xFFFFFFFF
        s = (seed >> 16) - 32768
        if hp:
            lp += (s - lp) >> 2
            s = s - lp
        else:
            lp += (s - lp) >> 1
            s = lp
        if (i & 15) == 0:
            e -= e >> dk
        v = o[idx]
        v = (v ^ 0x80000000) - 0x80000000
        o[idx] = v + ((((s * (e >> 8)) >> 12) * amp) >> 12)
        idx += 1
        if idx >= n:
            idx = 0
        i += 1
    return seed


@micropython.viper
def echo(dry, wet, n: int, delay: int, fb: int):
    """wet = the echoes of dry: each `delay` samples after the last and `fb`
    (4096ths) as loud. One pass takes the echoes that come round the end of
    the loop from the pass before, so three passes settle it."""
    d = ptr32(dry)
    w = ptr32(wet)
    j = n - delay
    i = 0
    while i < n:
        a = d[j]
        a = (a ^ 0x80000000) - 0x80000000
        b = w[j]
        b = (b ^ 0x80000000) - 0x80000000
        w[i] = ((a + b) * fb) >> 12
        j += 1
        if j >= n:
            j = 0
        i += 1


@micropython.viper
def add(dst, src, n: int, gain: int) -> int:
    """dst += src * gain / 4096; returns dst's peak."""
    d = ptr32(dst)
    s = ptr32(src)
    peak = 0
    i = 0
    while i < n:
        a = d[i]
        a = (a ^ 0x80000000) - 0x80000000
        b = s[i]
        b = (b ^ 0x80000000) - 0x80000000
        a += (b * gain) >> 12
        d[i] = a
        if a < 0:
            a = 0 - a
        if a > peak:
            peak = a
        i += 1
    return peak


@micropython.viper
def to_s16(src, dst, n: int, gain: int):
    """dst (16 bit) = src * gain / 65536, the loudest peaks rounded off."""
    s = ptr32(src)
    d = ptr16(dst)
    i = 0
    while i < n:
        v = s[i]
        v = (((v ^ 0x80000000) - 0x80000000) * gain) >> 16
        if v > 24000:
            v = 24000 + ((v - 24000) >> 2)
            if v > 32767:
                v = 32767
        elif v < -24000:
            v = -24000 + ((v + 24000) >> 2)
            if v < -32767:
                v = -32767
        d[i] = v
        i += 1


@micropython.viper
def sweep(out, n: int, start: int, length: int, inc: int, k: int, wave: int, amp: int,
          attack: int, dk: int):
    """A tone on the move: each sample its frequency changes by k / 2^24 of
    itself (see _k). wave 0 saw, 1 triangle, 2 square, 3 sine. A linear
    attack, then dying by dk (0: held); the last 256 samples fade out."""
    o = ptr32(out)
    ph = 0
    e = 0
    a_step = (1 << 20) // attack
    idx = start % n
    i = 0
    while i < length:
        inc += (inc * k) >> 24
        ph = (ph + inc) & 0xFFFFFFFF
        x = (ph >> 16) - 32768
        ax = x
        if ax < 0:
            ax = 0 - ax
        if wave == 1:
            s = ax * 2 - 32768
        elif wave == 2:
            s = 20000
            if x < 0:
                s = -20000
        elif wave == 3:
            s = (x * (32768 - ax)) >> 13
        else:
            s = x
        if i < attack:
            e += a_step
        elif dk and (i & 15) == 0:
            e -= e >> dk
        g = e >> 8
        r = length - i
        if r < 256:
            g = (g * r) >> 8
        v = o[idx]
        v = (v ^ 0x80000000) - 0x80000000
        o[idx] = v + ((((s * g) >> 12) * amp) >> 12)
        idx += 1
        if idx >= n:
            idx = 0
        i += 1


@micropython.viper
def burst(out, n: int, start: int, length: int, amp: int, attack: int, dk: int,
          cut0: int, cut1: int, seed: int) -> int:
    """Noise through a low-pass (two poles) that moves from cut0 to cut1:
    explosions (closing), whooshes (opening). Envelope as sweep's. Returns
    the noise generator's state."""
    o = ptr32(out)
    lp = 0
    lp2 = 0
    e = 0
    a_step = (1 << 20) // attack
    idx = start % n
    i = 0
    while i < length:
        seed = (seed * 1664525 + 1013904223) & 0xFFFFFFFF
        s = (seed >> 16) - 32768
        c = cut0 + ((cut1 - cut0) * i) // length
        lp += ((s - lp) * c) >> 12
        lp2 += ((lp - lp2) * c) >> 12
        if i < attack:
            e += a_step
        elif dk and (i & 15) == 0:
            e -= e >> dk
        g = e >> 8
        r = length - i
        if r < 256:
            g = (g * r) >> 8
        v = o[idx]
        v = (v ^ 0x80000000) - 0x80000000
        o[idx] = v + ((((lp2 * g) >> 12) * amp) >> 12)
        idx += 1
        if idx >= n:
            idx = 0
        i += 1
    return seed


# --- the player's mixer ------------------------------------------------------
# A chunk of n 32-bit samples: the music goes in (put, or cross while one
# track fades into another), the effects on top (strike), and it comes out
# at the volume asked for (master).

@micropython.viper
def put(dst, n: int, src, pos: int, slen: int):
    """dst = the n samples of the loop src (16 bit, slen long) from pos on."""
    d = ptr32(dst)
    s = ptr16(src)
    i = 0
    while i < n:
        x = s[pos]
        d[i] = (x ^ 0x8000) - 0x8000
        pos += 1
        if pos >= slen:
            pos = 0
        i += 1


@micropython.viper
def cross(dst, n: int, a, b, pos: int, slen: int, w0: int, w1: int):
    """As put, of a fading into b: b's share goes from w0 to w1 (4096ths)."""
    d = ptr32(dst)
    p = ptr16(a)
    q = ptr16(b)
    i = 0
    while i < n:
        w = w0 + ((w1 - w0) * i) // n
        x = p[pos]
        x = (x ^ 0x8000) - 0x8000
        y = q[pos]
        y = (y ^ 0x8000) - 0x8000
        d[i] = (x * (4096 - w) + y * w) >> 12
        pos += 1
        if pos >= slen:
            pos = 0
        i += 1


@micropython.viper
def strike(dst, n: int, src, slen: int, pos: int, step: int, g0: int, g1: int, loop: int) -> int:
    """dst += the sound src (16 bit, slen long) from pos on, taking `step`
    of it per sample (pos and step in 4096ths: 4096 is its own pitch, 8192
    an octave up), its loudness going from g0 to g1 (4096ths). Returns
    where it got to, or -1 at the end of a sound that does not loop."""
    d = ptr32(dst)
    s = ptr16(src)
    end = slen << 12
    i = 0
    while i < n:
        if pos >= end:
            if loop:
                pos -= end
            else:
                return -1
        j = pos >> 12
        x = s[j]
        x = (x ^ 0x8000) - 0x8000
        j += 1
        if j >= slen:
            j = 0
            if loop == 0:
                j = slen - 1
        y = s[j]
        y = (y ^ 0x8000) - 0x8000
        x += ((y - x) * (pos & 4095)) >> 12
        g = g0 + ((g1 - g0) * i) // n
        v = d[i]
        v = (v ^ 0x80000000) - 0x80000000
        d[i] = v + ((x * g) >> 12)
        pos += step
        i += 1
    return pos


@micropython.viper
def master(src, dst, n: int, g0: int, g1: int):
    """dst (16 bit) = src at a volume going from g0 to g1 (4096ths), the
    loudest peaks rounded off."""
    s = ptr32(src)
    d = ptr16(dst)
    i = 0
    while i < n:
        v = s[i]
        v = (((v ^ 0x80000000) - 0x80000000) * (g0 + ((g1 - g0) * i) // n)) >> 12
        if v > 24000:
            v = 24000 + ((v - 24000) >> 2)
            if v > 32767:
                v = 32767
        elif v < -24000:
            v = -24000 + ((v + 24000) >> 2)
            if v < -32767:
                v = -32767
        d[i] = v
        i += 1


def _inc(midi):
    return int(440.0 * 2 ** ((midi - 69) / 12) * 4294967296 / RATE)


KICK = (26800000, 7160000)          # 300 to 80 Hz: for the ears of a real loudspeaker
PUNCH = (46500000, 12500000)        # 520 to 140 Hz: what the phone's own can show


def _punch(bus, n, at, amp, seed):
    """A kick the phone's speaker does not swallow: higher, with a click."""
    kick(bus, n, at, amp, PUNCH[0], PUNCH[1])
    return noise(bus, n, at, 600, amp // 2, 4, 0, seed)


def _snare(bus, n, at, amp, seed, length=9000):
    """Noise with a body under it. Returns the noise generator's state."""
    seed = noise(bus, n, at, length, amp, 9, 0, seed)
    voice(bus, n, at, 700, _inc(55), 0, 1, amp * 9 // 13, 30, 2200, 0, 3000, 0, 0)
    return seed


# --- the loops ---------------------------------------------------------------
# A loop's function fills two buses: `master`, and `fx`, which is heard with
# its echoes. It returns the echo: (sixteenths between, 4096ths as loud each
# time, 4096ths of it in the mix).

# NEON DRIVE. Two bars each: Dm9, Bbmaj7, Fmaj7, Cadd9. The pad's notes, and the bass's.
NEON_CHORDS = (((62, 65, 69, 76), 50), ((58, 62, 65, 69), 46), ((65, 69, 72, 76), 41), ((60, 64, 67, 74), 48))
NEON_BASS = (0, 0, 12, 0, 0, 0, 12, 0, 0, 0, 12, 0, 0, 12, 0, 12)     # sixteenths: octave jumps
NEON_ARP = (0, 1, 2, 3, 2, 1, 2, 3)                                    # eighths: chord notes, an octave up
# The lead: (note, sixteenth it starts on, sixteenths long)
NEON_LEAD = ((81, 0, 6), (79, 6, 2), (77, 8, 8), (76, 24, 8),
             (74, 32, 6), (77, 38, 2), (81, 40, 12), (79, 56, 4), (77, 60, 4),
             (84, 64, 6), (81, 70, 2), (79, 72, 8), (76, 88, 8),
             (74, 96, 6), (76, 102, 2), (79, 104, 10), (76, 116, 4), (74, 120, 6))


def _neon(master, fx, n, s16, tell):
    bar = 16 * s16
    for ci, (notes, root) in enumerate(NEON_CHORDS):
        t0 = ci * 2 * bar
        for m in notes:
            # the pad: slow in, held for two bars, out under the next chord
            inc = _inc(m)
            voice(master, n, t0, 2 * bar - 12000, inc, inc >> 8, 0, 620, 20000, 30000, 0, 420, 260, 0)
        tell()
        for k in range(32):
            # the bass: a pluck on every sixteenth, its filter closing as it dies
            inc = _inc(root + NEON_BASS[k % 16])
            voice(master, n, t0 + k * s16, 5200, inc, inc >> 9, 0, 1500, 150, 1800, 8, 180, 1300, 0)
        for k in range(16):
            # the arpeggio, on the eighths
            inc = _inc(notes[NEON_ARP[k % 8]] + 12)
            voice(fx, n, t0 + k * 2 * s16, 5000, inc, inc >> 8, 0, 520, 100, 9000, 9, 500, 2600, 0)
        tell()
    for m, at, ln in NEON_LEAD:
        inc = _inc(m)
        voice(fx, n, at * s16, ln * s16 - 2000, inc, inc >> 9, 1, 1250, 2500, 10000, 0, 2200, 0, 5)
    tell()
    seed = 0x1234ABCD
    for b in range(8):
        t0 = b * bar
        for k in (0, 8):
            kick(master, n, t0 + k * s16, 3000, KICK[0], KICK[1])
        if b % 2:
            kick(master, n, t0 + 14 * s16, 2000, KICK[0], KICK[1])
        for k in (4, 12):
            seed = _snare(master, n, t0 + k * s16, 1300, seed)
        for k in range(0, 16, 2):
            seed = noise(master, n, t0 + k * s16, 1600, 800 if k % 4 else 450, 6, 1, seed)
    return 3, 1750, 2700        # a dotted eighth later, 0.43 as loud


# PRISM BREAK. Two bars each: Dmaj9, Bm9, Gmaj9, Asus. Nothing keeps time
# but the notes themselves.
PRISM_CHORDS = (((66, 69, 73, 76), 50), ((62, 66, 69, 73), 47), ((59, 62, 66, 69), 43), ((62, 64, 69, 71), 45))
# The electric piano, on the quarters: which of the chord's notes, how loud
PRISM_PIANO = ((0, 10), (2, 8), (3, 9), None, (1, 8), (3, 7), (2, 9), None)
# The bells: (note, sixteenth it starts on, sixteenths long)
PRISM_BELLS = ((81, 0, 6), (78, 6, 2), (76, 8, 10), (74, 22, 2), (76, 24, 2), (78, 26, 6),
               (74, 32, 6), (71, 38, 4), (73, 48, 4), (74, 52, 4), (78, 56, 8),
               (83, 64, 6), (81, 70, 2), (78, 72, 8), (74, 86, 2), (76, 88, 2), (78, 90, 6),
               (76, 96, 6), (74, 102, 2), (71, 104, 8), (69, 116, 4), (76, 120, 8))


def _prism(master, fx, n, s16, tell):
    bar = 16 * s16
    for ci, (notes, root) in enumerate(PRISM_CHORDS):
        t0 = ci * 2 * bar
        for m in notes:
            # the pad: very slow in and out, the chords melt into each other
            inc = _inc(m)
            voice(master, n, t0, 2 * bar - 30000, inc, inc >> 8, 0, 560, 40000, 50000, 0, 330, 220, 0)
            # ... and its air: triangles an octave up, barely there
            inc = _inc(m + 12)
            voice(master, n, t0, 2 * bar - 30000, inc, inc >> 8, 1, 150, 60000, 50000, 0, 1200, 0, 0)
        tell()
        # the bass: one long soft note a bar, and its fifth before the change
        for k, m, ln in ((0, root, 12), (16, root, 9), (26, root + 7, 5)):
            inc = _inc(m)
            voice(master, n, t0 + k * s16, ln * s16, inc, inc >> 9, 0, 1000, 1500, 20000, 0, 170, 420, 0)
        for k in range(16):
            p = PRISM_PIANO[k % 8]
            if p is None or (ci == 3 and k == 14):
                continue
            inc = _inc(notes[p[0]])
            fm(fx, n, t0 + k * 4 * s16, 5 * s16, inc, inc, 1500, 11, 150 * p[1], 120, 20000, 12)
        tell()
    for m, at, ln in PRISM_BELLS:
        inc = _inc(m)
        fm(fx, n, at * s16, ln * s16, inc, inc * 7 // 2, 1700, 10, 950, 100, 30000, 12)
        # the same note two octaves up, a glint on top
        fm(fx, n, at * s16, s16, inc * 4, inc * 4, 600, 9, 260, 80, 12000, 10)
    return 3, 2050, 2900        # 0.6 s later, half as loud: long tails


# NEBULA STRIKE. Two bars each: Em, C, G, D.
NEBULA_CHORDS = (((64, 67, 71, 76), 40), ((64, 67, 72, 76), 48), ((62, 67, 71, 74), 43), ((62, 66, 69, 74), 50))
NEBULA_BASS = (0, None, 0, 0, 0, None, 0, 12, 0, None, 0, 0, 0, None, 12, 0)    # sixteenths, off the kick
NEBULA_ARP = (0, 2, 1, 2, 3, 2, 1, 2)                                           # sixteenths, an octave up
NEBULA_LEAD = ((71, 0, 6), (76, 6, 2), (79, 8, 6), (78, 14, 2), (76, 16, 8), (71, 24, 4), (74, 28, 4),
               (76, 32, 6), (79, 38, 2), (84, 40, 8), (83, 48, 4), (79, 52, 4), (76, 56, 8),
               (74, 64, 6), (79, 70, 2), (83, 72, 6), (81, 78, 2), (79, 80, 8), (74, 88, 4), (79, 92, 4),
               (81, 96, 6), (78, 102, 2), (74, 104, 8), (78, 112, 4), (81, 116, 4), (83, 120, 6))


def _nebula(master, fx, n, s16, tell):
    bar = 16 * s16
    for ci, (notes, root) in enumerate(NEBULA_CHORDS):
        t0 = ci * 2 * bar
        for m in notes:
            inc = _inc(m)
            voice(master, n, t0, 2 * bar - 9000, inc, inc >> 8, 0, 380, 12000, 20000, 0, 420, 300, 0)
        for k in range(32):
            # the bass gallops between the kicks
            j = NEBULA_BASS[k % 16]
            if j is None:
                continue
            inc = _inc(root + j)
            voice(master, n, t0 + k * s16, 3800, inc, inc >> 9, 0, 1900, 100, 1500, 8, 220, 2600, 0)
        tell()
        for k in range(32):
            inc = _inc(notes[NEBULA_ARP[k % 8]] + 12)
            voice(fx, n, t0 + k * s16, 3000, inc, inc >> 8, 0, 560 if k % 4 else 720, 80, 5000, 9, 500, 2800, 0)
        tell()
    for m, at, ln in NEBULA_LEAD:
        inc = _inc(m)
        voice(fx, n, at * s16, ln * s16 - 1500, inc, inc >> 8, 0, 620, 900, 6000, 0, 1500, 900, 4)
    tell()
    seed = 0x2468ACE1
    for b in range(8):
        t0 = b * bar
        for k in (0, 4, 8, 12):
            seed = _punch(master, n, t0 + k * s16, 2600, seed)
        for k in (4, 12):
            seed = _snare(master, n, t0 + k * s16, 1800, seed, 7000)
        if b % 4 == 3:
            # a fill into the next four bars
            for k, a in ((13, 1000), (14, 1350), (15, 1700)):
                seed = _snare(master, n, t0 + k * s16, a, seed, 4500)
        for k in range(16):
            # hats: the off-beats ring, the rest tick
            if k % 4 == 2:
                seed = noise(master, n, t0 + k * s16, 3600, 1300, 8, 1, seed)
            else:
                seed = noise(master, n, t0 + k * s16, 1200, 480, 6, 1, seed)
    return 3, 1500, 2300


# The bosses. A bar each: Em, Em, F, F, Em, G, Am, B: the step up from E to F
# and the climb back to the dominant. (stabs, bass, ostinato)
BOSS_BARS = (((52, 59, 64), 40, (64, 71, 76, 79)), ((52, 59, 64), 40, (64, 71, 76, 79)),
             ((53, 60, 65), 41, (65, 72, 77, 81)), ((53, 60, 65), 41, (65, 72, 77, 81)),
             ((52, 59, 64), 40, (64, 71, 76, 79)), ((55, 62, 67), 43, (67, 74, 79, 83)),
             ((57, 64, 69), 45, (69, 76, 81, 84)), ((59, 63, 66, 71), 47, (66, 71, 75, 78)))
BOSS_STABS = (0, 3, 6, 8, 11, 14)           # sixteenths: three, three, two, twice a bar
BOSS_OST = (3, 2, 1, 2, 3, 2, 0, 2)
# The line on top: B and the C a semitone above it, then upwards
BOSS_LEAD = ((83, 0, 14), (84, 14, 2), (83, 16, 12), (79, 28, 4),
             (84, 32, 14), (86, 46, 2), (84, 48, 8), (81, 56, 8),
             (83, 64, 8), (88, 72, 8), (86, 80, 12), (83, 92, 4),
             (84, 96, 8), (88, 104, 8), (87, 112, 12), (90, 124, 4))


def _boss(master, fx, n, s16, tell):
    bar = 16 * s16
    seed = 0x0BADF00D
    for b, (stabs, root, ost) in enumerate(BOSS_BARS):
        t0 = b * bar
        for k in range(16):
            # the bass hammers every sixteenth, the beats harder
            inc = _inc(root + (12 if k % 8 == 7 else 0))
            voice(master, n, t0 + k * s16, 3200, inc, inc >> 9, 0, 1500 if k % 4 else 2000, 80, 1200, 8,
                  220, 2800, 0)
        for k in BOSS_STABS:
            for m in stabs:
                inc = _inc(m)
                voice(master, n, t0 + k * s16, 3600 if k % 8 else 5000, inc, inc >> 7, 0, 760, 60, 2600, 10,
                      600, 2600, 0)
        tell()
        for k in range(16):
            inc = _inc(ost[BOSS_OST[k % 8]] + 12)
            voice(fx, n, t0 + k * s16, 2400, inc, inc >> 8, 0, 420 if k % 2 else 560, 60, 3500, 8, 700, 3000, 0)
        for k in (0, 4, 8, 12):
            seed = _punch(master, n, t0 + k * s16, 2800, seed)
        seed = _punch(master, n, t0 + 14 * s16, 2100, seed)
        if b % 2:
            seed = _punch(master, n, t0 + 10 * s16, 2100, seed)
        if b == 7:
            # a roll through the last half bar, back to the top
            seed = _snare(master, n, t0 + 4 * s16, 2100, seed, 7000)
            for k in range(8, 16):
                seed = _snare(master, n, t0 + k * s16, 900 + 190 * (k - 8), seed, 4500)
        else:
            for k in (4, 12):
                seed = _snare(master, n, t0 + k * s16, 2100, seed, 7000)
        for k in range(16):
            seed = noise(master, n, t0 + k * s16, 1300, 1300 if k % 4 == 2 else 750, 6, 1, seed)
        tell()
    for m, at, ln in BOSS_LEAD:
        inc = _inc(m)
        voice(fx, n, at * s16, ln * s16 - 1500, inc, inc >> 8, 0, 480, 1500, 6000, 0, 1300, 900, 6)
    return 3, 1300, 2000


# FRUIT MUNCH. Two bars each: G, Em, C, D. A marimba keeps the chords going,
# the bass bounces between root and fifth, a whistle has the tune.
ORCHARD_CHORDS = (((67, 71, 74, 79), 43), ((64, 67, 71, 76), 40), ((64, 67, 72, 76), 48), ((66, 69, 74, 78), 50))
ORCHARD_MARIMBA = (0, 2, 1, 3, 2, 1, 3, 2)          # eighths: which of the chord's notes
# The bass: (sixteenth, semitones above the root)
ORCHARD_BASS = ((0, 0), (6, 0), (8, 7), (12, 12), (14, 7))
ORCHARD_TUNE = ((79, 0, 2), (78, 2, 2), (76, 4, 2), (74, 6, 2), (71, 8, 4), (74, 12, 4),
                (79, 16, 6), (81, 22, 2), (79, 24, 8),
                (76, 32, 4), (79, 36, 4), (83, 40, 6), (81, 46, 2), (79, 48, 4), (76, 52, 4), (71, 56, 8),
                (72, 64, 2), (74, 66, 2), (76, 68, 4), (79, 72, 4), (76, 76, 4),
                (84, 80, 6), (83, 86, 2), (81, 88, 8),
                (78, 96, 4), (81, 100, 4), (86, 104, 6), (84, 110, 2), (83, 112, 4), (81, 116, 4),
                (78, 120, 4), (74, 124, 4))


def _orchard(master, fx, n, s16, tell):
    bar = 16 * s16
    for ci, (notes, root) in enumerate(ORCHARD_CHORDS):
        t0 = ci * 2 * bar
        for k in range(16):
            # the marimba: a wooden knock (phase modulation at four times
            # the note), on the eighths, the beats a little louder
            m = notes[ORCHARD_MARIMBA[k % 8]]
            inc = _inc(m)
            fm(master, n, t0 + k * 2 * s16, 2 * s16, inc, inc * 4, 1300, 8, 1500 if k % 2 else 1900, 30,
               4000, 9)
            if k % 4 == 3:
                # and the octave below on the last eighth of each half bar
                inc = _inc(notes[0] - 12)
                fm(master, n, t0 + k * 2 * s16 + s16, s16, inc, inc * 4, 1100, 8, 1100, 30, 3000, 9)
        tell()
        for b in range(2):
            for k, j in ORCHARD_BASS:
                inc = _inc(root + j)
                voice(master, n, t0 + b * bar + k * s16, 4200, inc, inc >> 9, 0, 1500, 120, 1600, 8, 200,
                      1500, 0)
        tell()
    for m, at, ln in ORCHARD_TUNE:
        # the whistle: triangles with a vibrato, softly in
        inc = _inc(m)
        voice(fx, n, at * s16, ln * s16 - 1200, inc, inc >> 10, 1, 1150, 900, 5000, 0, 2600, 0, 4)
    tell()
    seed = 0x5EED0A11
    for b in range(8):
        t0 = b * bar
        for k in (0, 8):
            seed = _punch(master, n, t0 + k * s16, 1900, seed)
        if b % 2:
            seed = _punch(master, n, t0 + 10 * s16, 1300, seed)
        for k in (4, 12):
            # a clap: a short snare without much body
            seed = noise(master, n, t0 + k * s16, 4200, 1300, 7, 0, seed)
        for k in range(16):
            # the shaker: every sixteenth, the off-beats louder
            seed = noise(master, n, t0 + k * s16, 1400, 700 if k % 2 else 380, 6, 1, seed)
    return 3, 1500, 2200        # a dotted eighth later


# name: (a sixteenth in samples, bars, the peak to aim for (past 24000 the drums'
# peaks are rounded off: louder music under them), its version (a new number
# renders it anew), the tracks loaded along with it, its function)
TRACKS = {
    "neon": (7826, 8, 26000, 1, ("neon",), _neon),                  # 92 beats a minute, 21 s
    "prism": (10000, 8, 21000, 1, ("prism",), _prism),              # 72, 27 s
    "nebula": (5714, 8, 33000, 1, ("nebula", "boss"), _nebula),     # 126, 15 s
    "boss": (5714, 8, 40000, 1, ("nebula", "boss"), _boss),
    "orchard": (6923, 8, 26000, 1, ("orchard",), _orchard),         # 104, 18 s
}


def length(name):
    """The loop's length in samples."""
    t = TRACKS[name]
    return 16 * t[1] * t[0]


def render(name, progress=None):
    """The loop as a bytearray of 16-bit samples."""
    def tell():
        if progress:
            progress()

    s16, bars, level, _, _, fn = TRACKS[name]
    n = 16 * bars * s16
    master = bytearray(4 * n)           # 32-bit samples
    fx = bytearray(4 * n)               # what goes through the echo
    delay, fb, share = fn(master, fx, n, s16, tell)
    tell()
    wet = bytearray(4 * n)
    for _ in range(3):
        echo(fx, wet, n, delay * s16, fb)
    tell()
    add(master, fx, n, 4096)
    peak = add(master, wet, n, share)
    fx = wet = None
    gc.collect()
    out = bytearray(2 * n)
    to_s16(master, out, n, level * 65536 // max(1, peak))
    return out


# --- the sound effects -------------------------------------------------------
# Each function fills a bus as long as its sound; sound() brings it to full
# level. The player plays them at the loudness and pitch a game asks for.

def _hz(f):
    return int(f * 4294967296 / RATE)


def _k(ratio, length):
    """sweep's k for a frequency that is `ratio` times itself after `length` samples."""
    return int((ratio ** (1.0 / length) - 1) * 16777216)


def _bell(bus, n, at, midi, amp, length, ratio2=7):
    inc = _inc(midi)
    fm(bus, n, at, length, inc, inc * ratio2 // 2, 1500, 9, amp, 50, 2500, 10)


def _fx_bip(bus, n):                    # a count, a button
    sweep(bus, n, 0, n, _hz(880), 0, 3, 3000, 60, 8)


def _fx_chime(bus, n):                  # a brick goes: a bell on D, played up the scale
    _bell(bus, n, 0, 74, 3000, n - 2600)
    fm(bus, n, 0, 3000, _inc(98), _inc(98), 500, 8, 700, 40, 1500, 9)


def _fx_tink(bus, n):                   # steel: no way through
    inc = _hz(2300)
    fm(bus, n, 0, n - 1200, inc, inc * 27 // 10, 2600, 8, 2600, 20, 1000, 8)
    noise(bus, n, 0, 500, 900, 4, 1, 99)


def _fx_pad(bus, n):                    # the ball on the paddle: a soft low D
    inc = _inc(62)
    fm(bus, n, 0, n - 2200, inc, inc, 1900, 9, 3000, 40, 2000, 10)
    noise(bus, n, 0, 400, 500, 4, 0, 5)


def _fx_wall(bus, n):                   # ... on a wall
    sweep(bus, n, 0, n, _inc(81), 0, 1, 2400, 30, 7)


def _fx_pip(bus, n):                    # the paddle's lasers
    sweep(bus, n, 0, n, _hz(2400), _k(0.4, n), 3, 2600, 30, 8)


def _fx_boom(bus, n):                   # a bomb brick, a mine
    burst(bus, n, 0, n, 3600, 30, 10, 3200, 160, 7)
    sweep(bus, n, 0, 9000, _hz(420), _k(0.2, 9000), 3, 3000, 30, 9)


def _fx_power(bus, n):                  # something good caught: up a D major chord
    for i, m in enumerate((74, 78, 81, 86)):
        _bell(bus, n, i * 2600, m, 2300, 5000, 4)


def _fx_lost(bus, n):                   # a life gone, the game over
    sweep(bus, n, 0, n, _hz(740), _k(0.33, n), 1, 2600, 200, 11)
    sweep(bus, n, 0, n, _hz(745), _k(0.32, n), 0, 700, 200, 11)
    burst(bus, n, 0, 9000, 1500, 30, 9, 1500, 200, 21)


def _fx_clear(bus, n):                  # a level cleared
    for i, m in enumerate((74, 78, 81, 86, 90, 93)):
        _bell(bus, n, i * 4200, m, 2100, 9000 if i < 5 else 24000, 7 if i == 5 else 4)


def _fx_pew(bus, n):                    # the ship's guns
    sweep(bus, n, 0, n, _hz(3000), _k(0.22, n), 2, 1500, 20, 8)
    sweep(bus, n, 0, n, _hz(1500), _k(0.25, n), 3, 2000, 20, 8)


def _fx_hit(bus, n):                    # a shot lands; a wheel on the kerb
    noise(bus, n, 0, n, 2400, 5, 0, 77)
    sweep(bus, n, 0, n, _hz(900), _k(0.5, n), 3, 1500, 10, 6)


def _fx_pop(bus, n):                    # a small ship goes
    burst(bus, n, 0, n, 3400, 20, 9, 3800, 350, 31)
    sweep(bus, n, 0, 6000, _hz(700), _k(0.2, 6000), 3, 2200, 20, 8)


def _fx_blast(bus, n):                  # a big one
    seed = burst(bus, n, 0, n, 3600, 20, 11, 3000, 140, 41)
    sweep(bus, n, 0, 12000, _hz(360), _k(0.2, 12000), 3, 3200, 20, 10)
    for at in (5000, 9500, 15000):      # it crackles on
        seed = burst(bus, n, at, 3000, 1500, 20, 8, 3500, 900, seed)


def _fx_kaboom(bus, n):                 # a boss
    seed = 51
    for at, a in ((0, 3600), (9000, 2600), (17000, 3000), (30000, 2400), (42000, 3300)):
        seed = burst(bus, n, at, 30000, a, 20, 11, 3200, 150, seed)
        sweep(bus, n, at, 10000, _hz(400), _k(0.18, 10000), 3, a, 20, 10)
    burst(bus, n, 42000, n - 42000, 3000, 20, 13, 2200, 120, seed)
    sweep(bus, n, 0, n, _hz(1800), _k(0.05, n), 1, 700, 4000, 13)


def _fx_hurt(bus, n):                   # the ship is hit
    sweep(bus, n, 0, n, _hz(620), _k(0.2, n), 2, 2400, 20, 10)
    sweep(bus, n, 0, n, _hz(655), _k(0.2, n), 0, 1600, 20, 10)
    burst(bus, n, 0, 7000, 2600, 20, 9, 3500, 600, 61)


def _fx_nova(bus, n):                   # the bomb: a rush, then the blow
    seed = burst(bus, n, 0, 12000, 2600, 11000, 0, 300, 3800, 71)
    sweep(bus, n, 0, 12000, _hz(200), _k(8.0, 12000), 0, 900, 11000, 0)
    seed = burst(bus, n, 12000, n - 12000, 3800, 20, 12, 3600, 150, seed)
    sweep(bus, n, 12000, 14000, _hz(500), _k(0.12, 14000), 3, 3400, 20, 10)


def _fx_missile(bus, n):                # a rocket leaves
    burst(bus, n, 0, n, 2800, 1500, 9, 500, 3600, 81)
    sweep(bus, n, 0, n, _hz(300), _k(4.0, n), 0, 800, 1500, 9)


def _fx_alarm(bus, n):                  # a boss is coming
    for i in range(3):
        sweep(bus, n, i * 13000, 9500, _hz(620), _k(1.5, 9500), 2, 1900, 300, 0)
        sweep(bus, n, i * 13000, 9500, _hz(310), _k(1.5, 9500), 0, 2000, 300, 0)


def _fx_warp(bus, n):                   # the jump to the next sector
    sweep(bus, n, 0, n, _hz(110), _k(14.0, n), 0, 1500, n * 3 // 4, 12)
    sweep(bus, n, 0, n, _hz(165), _k(14.0, n), 1, 1500, n * 3 // 4, 12)
    burst(bus, n, 0, n, 2400, n * 4 // 5, 11, 200, 3600, 91)


def _fx_crash(bus, n):                  # metal: the car into something
    seed = burst(bus, n, 0, n, 3600, 20, 11, 3900, 300, 101)
    inc = _hz(310)
    fm(bus, n, 0, 14000, inc, inc * 141 // 100, 4000, 11, 2600, 20, 4000, 10)
    inc = _hz(730)
    fm(bus, n, 1800, 9000, inc, inc * 27 // 10, 3500, 10, 1600, 20, 3000, 9)
    for at in (7000, 12500, 19000):     # glass and bits
        seed = noise(bus, n, at, 2600, 1500, 7, 1, seed)


def _fx_bump(bus, n):                   # a knock, a landing
    kick(bus, n, 0, 3400, PUNCH[0], PUNCH[1])
    burst(bus, n, 0, 4500, 2600, 20, 8, 2800, 400, 111)


def _fx_gate(bus, n):                   # through a checkpoint
    _bell(bus, n, 0, 81, 2600, 5200, 4)
    _bell(bus, n, 5200, 86, 2900, n - 8000, 4)


def _fx_whoosh(bus, n):                 # past a car; through water
    burst(bus, n, 0, n, 3600, n // 2, 8, 500, 3400, 121)


def _fx_thunder(bus, n):
    seed = burst(bus, n, 0, 5000, 3600, 20, 9, 3800, 1500, 131)        # the crack
    for at, a in ((2500, 3200), (16000, 2400), (34000, 1900), (52000, 1300)):
        seed = burst(bus, n, at, n - at - 300, a, 3000, 13, 900, 220, seed)


def _fx_engine(bus, n):                 # a loop: sixteen turns of it, and the fifth above
    inc = 16 * 4294967296 // n
    voice(bus, 3 * n, 0, 3 * n, inc, inc // 2, 0, 2000, 1, 1, 0, 1300, 0, 0)
    voice(bus, 3 * n, 0, 3 * n, inc * 2, inc // 2, 0, 1100, 1, 1, 0, 2400, 0, 0)


def _fx_skid(bus, n):                   # a loop: tyres letting go
    # each part runs past the end into its own beginning, fading across
    for f, a in ((1180, 1500), (1730, 1100), (2390, 700)):
        inc = _hz(f)
        voice(bus, n, 0, n, inc, inc // 37, 0, a, 6000, 6000, 0, 2600, 0, 7)
    burst(bus, n, 0, n + 256, 1500, 256, 0, 2600, 2600, 141)


def _fx_siren(bus, n):                  # a loop: the police behind
    h = n // 2
    for at, f in ((0, 930), (h, 700)):
        sweep(bus, n, at, h, _hz(f), 0, 2, 1500, 400, 0)
        sweep(bus, n, at, h, _hz(f * 2), 0, 3, 1300, 400, 0)


def _fx_plop(bus, n):                  # a fruit comes off its twig: a plop
    sweep(bus, n, 0, n, _hz(1150), _k(0.45, n), 3, 3200, 20, 7)
    noise(bus, n, 0, 300, 1400, 3, 1, 151)


def _fx_chomp(bus, n):                  # into the mouth: two bites and a gulp
    seed = 161
    for at in (0, 4200):
        seed = burst(bus, n, at, 3600, 3200, 20, 8, 3400, 500, seed)
        sweep(bus, n, at, 2600, _hz(440), _k(0.5, 2600), 3, 2600, 20, 8)
    sweep(bus, n, 8800, n - 8800, _hz(560), _k(0.55, n - 8800), 3, 2800, 300, 9)


def _fx_spit(bus, n):                   # a rotten one: "pthoo", and the spray
    seed = burst(bus, n, 0, 2400, 3600, 20, 7, 4000, 1800, 171)
    burst(bus, n, 1200, n - 1200, 2600, 900, 9, 3900, 700, seed)
    sweep(bus, n, 0, 10000, _hz(520), _k(0.35, 10000), 2, 1300, 300, 9)


def _fx_splat(bus, n):                  # the spittle hits: a wet slap
    burst(bus, n, 0, n, 3500, 20, 9, 3300, 300, 181)
    sweep(bus, n, 0, 4500, _hz(480), _k(2.2, 4500), 3, 1900, 20, 8)


def _fx_hawk(bus, n):                   # gathering it up: a wet gurgle in the throat
    seed = 191
    for k in range(n // 1300 - 1):
        at = k * 1300
        seed = burst(bus, n, at, 1500, 2000 + (k % 3) * 700, 80, 7, 1900 - (k % 4) * 250, 450, seed)
        sweep(bus, n, at, 1100, _hz(290 + (k % 4) * 45), 0, 2, 800 + (k % 2) * 500, 60, 6)


def _fx_snip(bus, n):                   # the shears: two blades meet
    seed = 201
    for at in (0, 2400):
        inc = _hz(3300 if at else 2700)
        fm(bus, n, at, 1700, inc, inc * 27 // 10, 2200, 7, 2600, 10, 700, 7)
        seed = noise(bus, n, at, 260, 1800, 3, 1, seed)


def _fx_caw(bus, n):                    # a crow: two hoarse squawks
    seed = 211
    for at in (0, 8500):
        sweep(bus, n, at, 6500, _hz(980), _k(0.62, 6500), 2, 1900, 300, 10)
        sweep(bus, n, at, 6500, _hz(1475), _k(0.6, 6500), 0, 900, 300, 10)
        seed = burst(bus, n, at, 6500, 1700, 300, 10, 3200, 1600, seed)


def _fx_burp(bus, n):                   # a big one, wobbling down
    for k in range(n // 1800):
        sweep(bus, n, k * 1800, 2100, _hz(340 - k * 6), _k(0.9, 2100), 2, 2300 if k % 2 else 2900, 120, 0)
    burst(bus, n, 0, n, 1300, 400, 11, 1500, 500, 221)


def _fx_fire(bus, n):                   # a jet of fire: a roar that opens, crackling
    seed = burst(bus, n, 0, n, 3400, n // 6, 0, 700, 3200, 231)
    for k in range(14):
        seed = noise(bus, n, 2000 + k * 3300 + (k * 977) % 1500, 900, 2200, 4, 1, seed)


# name: (samples long, loops, its function)
SOUNDS = {
    "bip": (5000, 0, _fx_bip), "chime": (22000, 0, _fx_chime), "tink": (6000, 0, _fx_tink),
    "pad": (9000, 0, _fx_pad), "wall": (3000, 0, _fx_wall), "pip": (2600, 0, _fx_pip),
    "boom": (26000, 0, _fx_boom), "power": (18000, 0, _fx_power), "lost": (30000, 0, _fx_lost),
    "clear": (52000, 0, _fx_clear), "pew": (2600, 0, _fx_pew), "hit": (1500, 0, _fx_hit),
    "pop": (13000, 0, _fx_pop), "blast": (34000, 0, _fx_blast), "kaboom": (110000, 0, _fx_kaboom),
    "hurt": (16000, 0, _fx_hurt), "nova": (48000, 0, _fx_nova), "missile": (8000, 0, _fx_missile),
    "alarm": (36000, 0, _fx_alarm), "warp": (120000, 0, _fx_warp), "crash": (32000, 0, _fx_crash),
    "bump": (12000, 0, _fx_bump), "gate": (26000, 0, _fx_gate), "whoosh": (10000, 0, _fx_whoosh),
    "thunder": (100000, 0, _fx_thunder), "engine": (8720, 1, _fx_engine), "skid": (24000, 1, _fx_skid),
    "siren": (28800, 1, _fx_siren), "plop": (5000, 0, _fx_plop), "chomp": (16000, 0, _fx_chomp),
    "spit": (20000, 0, _fx_spit), "splat": (10000, 0, _fx_splat), "hawk": (36000, 0, _fx_hawk),
    "snip": (6000, 0, _fx_snip), "caw": (17000, 0, _fx_caw), "burp": (34000, 0, _fx_burp),
    "fire": (72000, 0, _fx_fire),
}

# The effects a game uses, by its first track: the player makes these and no others
KITS = {
    "neon": ("engine", "skid", "siren", "crash", "bump", "gate", "whoosh", "thunder", "bip", "hit",
             "power", "lost"),
    "prism": ("chime", "tink", "pad", "wall", "pip", "boom", "power", "lost", "clear", "bip"),
    "nebula": ("pew", "hit", "pop", "blast", "kaboom", "hurt", "nova", "missile", "alarm", "warp",
               "power", "lost", "boom", "tink", "bip"),
    "orchard": ("plop", "chomp", "spit", "splat", "power", "lost", "clear", "bip", "whoosh", "hawk", "snip",
                "caw", "burp", "fire"),
}



def sound(name):
    """A sound effect as a bytearray of 16-bit samples, at full level."""
    n, loops, fn = SOUNDS[name]
    if name == "engine":
        # three times over, the middle kept: the filters have settled there,
        # and the end runs into the beginning
        big = bytearray(12 * n)
        fn(big, n)
        bus = bytearray(4 * n)
        bus[:] = memoryview(big)[4 * n:8 * n]
        big = None
    else:
        bus = bytearray(4 * n)
        fn(bus, n)
    peak = add(bus, bus, n, 0)
    out = bytearray(2 * n)
    to_s16(bus, out, n, 22000 * 65536 // max(1, peak))
    return out
