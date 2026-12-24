# The arcade's music: a small synthesizer and the loops it renders, one per
# game and one more for the shooter's bosses. soundtrack.py plays them.
#
#   import music
#   buf = music.render("prism")       # the loop: 16-bit samples, 48 kHz, mono
#   music.length("prism")             # ... and how many
#
#   neon    HIGH ROAD       slow synthwave in D minor, 92 beats a minute
#   prism   PRISM BREAK     tranquil: pads, an electric piano, bells; no drums
#   prism.heart, ...        ... and a loop of that kind for each of its other
#                           levels (PRISM_SONGS), each in its own key
#   nebula  NEBULA STRIKE   driving, E minor, 126 beats a minute
#   boss    ... its bosses  the same beat, darker: the two fade into each
#                           other without losing it
#   tomb    LOST PYRAMID    setting out: darbuka, claps, an oud and a pipe, in D
#   oasis   ... every other pyramid: lighter, a thumb piano and a flute, in G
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


# PRISM BREAK's other levels: a loop each, of the first one's kind (pads, no
# drums, something that rings on top), each with its own chords, tune, tempo
# and instruments. All are written in D major, like the first, and moved to
# their own key: the game's bricks ring in that key too (game_prism.py).
#
# The chords: (the pad's notes, the bass's)
_D = ((66, 69, 73, 76), 50)         # Dmaj9
_BM = ((62, 66, 69, 73), 47)        # Bm9
_G = ((59, 62, 66, 69), 43)         # Gmaj9
_AS = ((62, 64, 69, 71), 45)        # Asus
_A = ((61, 64, 69, 71), 45)         # Aadd9
_AC = ((61, 64, 69, 76), 49)        # ... over C sharp
_EM = ((59, 62, 66, 67), 40)        # Em9
_FM = ((61, 64, 66, 69), 42)        # F#m7
_DF = ((62, 66, 69, 76), 42)        # D over F sharp

# The bass under a chord: (sixteenth, semitones above its note, sixteenths long)
BASS_LONG = ((0, 0, 12), (16, 0, 9), (26, 7, 5))
BASS_PEDAL = ((0, 0, 28),)
BASS_BOUNCE = ((0, 0, 3), (6, 7, 2), (8, 0, 3), (14, 7, 2), (16, 0, 3), (22, 7, 2), (24, 12, 3), (30, 7, 2))
BASS_THROB = ((0, 0, 3), (4, 0, 3), (8, 0, 3), (12, 0, 3), (16, 0, 3), (20, 0, 3), (24, 0, 3), (28, 7, 3))
BASS_SWAY = ((0, 0, 10), (12, 7, 10), (24, 0, 10), (36, 7, 10))        # for bars of twelve
# The electric piano: (sixteenth, which of the chord's notes (4 and up: an octave higher), how loud)
PIANO_Q = ((0, 0, 10), (4, 2, 8), (8, 3, 9), (16, 1, 8), (20, 3, 7), (24, 2, 9))
PIANO_FEW = ((0, 0, 9), (8, 2, 7), (16, 3, 8), (24, 1, 6))
PIANO_8 = ((0, 0, 8), (2, 1, 5), (4, 2, 6), (6, 3, 5), (8, 2, 6), (10, 1, 5), (12, 2, 6), (14, 3, 5),
           (16, 0, 8), (18, 1, 5), (20, 2, 6), (22, 3, 5), (24, 4, 7), (26, 3, 5), (28, 2, 6), (30, 1, 5))

# key: semitones from D. s16, bars: a sixteenth in samples, bars of sixteen
# sixteenths (TRACKS). chords: they share the loop evenly. pad: (loudness,
# brightness, vibrato). lead, tune: the instrument on top (_lead) and its
# notes, (note, sixteenth it starts on, sixteenths long); up: octaves the
# tune is moved. arp: (instrument (_pluck), sixteenths a step, loudness,
# the chord's notes in turn, an octave up). tick: a shaker, (sixteenth of the
# bar, loudness) each. stars: glints far up, (note, sixteenth). echo: as the
# loops' functions return it.
PRISM_SONGS = {
    "invader": {
        "key": 3, "s16": 8600, "chords": (_D, _G, _BM, _A), "lead": "kalimba", "up": -1,
        "bass": BASS_BOUNCE, "arp": ("blip", 2, 230, (0, 2, 1, 3, 2, 1, 3, 2)),
        "tick": ((2, 260), (6, 260), (10, 260), (14, 330)),
        "tune": ((78, 0, 2), (81, 2, 2), (86, 4, 4), (83, 12, 2), (81, 14, 2), (78, 16, 4), (76, 22, 2), (78, 24, 6),
                 (78, 32, 2), (81, 34, 2), (83, 36, 4), (81, 44, 2), (78, 46, 2), (76, 48, 4), (74, 54, 2), (76, 56, 6),
                 (78, 64, 2), (81, 66, 2), (86, 68, 4), (85, 76, 2), (83, 78, 2), (81, 80, 4), (78, 86, 2), (81, 88, 6),
                 (76, 96, 2), (81, 98, 2), (85, 100, 4), (83, 108, 2), (81, 110, 2), (76, 112, 4), (73, 118, 2),
                 (76, 120, 6)),
    },
    "heart": {
        "key": -2, "s16": 10600, "chords": (_D, _AC, _BM, _G), "lead": "box", "piano": PIANO_8,
        "tune": ((86, 0, 4), (85, 4, 2), (81, 6, 6), (78, 16, 4), (81, 20, 4), (83, 24, 8),
                 (88, 32, 4), (85, 36, 2), (81, 38, 6), (76, 48, 4), (81, 52, 4), (85, 56, 8),
                 (86, 64, 4), (85, 68, 2), (83, 70, 6), (78, 80, 4), (83, 84, 4), (81, 88, 8),
                 (83, 96, 4), (81, 100, 2), (79, 102, 6), (74, 112, 4), (78, 116, 4), (76, 120, 8)),
    },
    "pinball": {
        "key": 5, "s16": 8900, "chords": (_G, _D, _EM, _A), "lead": "vibes", "up": -1,
        "bass": BASS_BOUNCE, "piano": PIANO_FEW, "tick": ((4, 220), (12, 220)),
        "tune": ((83, 0, 3), (86, 3, 3), (83, 6, 2), (81, 8, 6), (78, 16, 3), (81, 19, 3), (83, 22, 2), (86, 24, 6),
                 (85, 32, 3), (86, 35, 3), (85, 38, 2), (81, 40, 6), (78, 48, 3), (76, 51, 3), (78, 54, 2), (81, 56, 6),
                 (79, 64, 3), (83, 67, 3), (79, 70, 2), (78, 72, 6), (76, 80, 3), (79, 83, 3), (83, 86, 2), (88, 88, 6),
                 (85, 96, 3), (88, 99, 3), (85, 102, 2), (83, 104, 6), (81, 112, 3), (83, 115, 3), (85, 118, 2),
                 (81, 120, 6)),
    },
    "fortress": {
        "key": -3, "s16": 10800, "chords": (_BM, _EM, _G, _FM), "lead": "bell", "pad": (500, 260, 0),
        "bass": BASS_THROB, "piano": PIANO_FEW,
        "tune": ((78, 0, 8), (74, 8, 4), (71, 12, 12), (76, 32, 8), (79, 40, 4), (78, 44, 12),
                 (74, 64, 8), (71, 72, 4), (74, 76, 6), (78, 82, 10), (73, 96, 8), (76, 104, 4), (78, 108, 10),
                 (73, 120, 6)),
    },
    "storm": {
        "key": 2, "s16": 9400, "chords": (_EM, _G, _D, _A), "lead": "flute",
        "arp": ("harp", 1, 300, (0, 1, 2, 3, 2, 1, 2, 3, 4, 3, 2, 1, 2, 3, 2, 1)),
        "tune": ((83, 0, 12), (79, 12, 4), (78, 16, 10), (76, 26, 6), (79, 32, 12), (83, 44, 4), (86, 48, 14),
                 (85, 64, 6), (86, 70, 2), (81, 72, 8), (78, 80, 10), (76, 90, 6),
                 (76, 96, 8), (81, 104, 8), (85, 112, 6), (83, 118, 10)),
    },
    "diamond": {
        "key": -5, "s16": 10000, "chords": (_G, _A, _BM, _D), "lead": "glass", "piano": PIANO_Q,
        "stars": ((98, 12), (95, 28), (100, 44), (97, 60), (102, 76), (98, 92), (93, 108), (98, 126)),
        "tune": ((74, 0, 2), (78, 2, 2), (83, 4, 2), (86, 6, 6), (83, 16, 2), (81, 18, 2), (78, 20, 8),
                 (76, 32, 2), (81, 34, 2), (85, 36, 2), (88, 38, 6), (85, 48, 2), (83, 50, 2), (81, 52, 8),
                 (78, 64, 2), (83, 66, 2), (86, 68, 2), (90, 70, 6), (86, 80, 2), (85, 82, 2), (83, 84, 8),
                 (74, 96, 2), (78, 98, 2), (81, 100, 2), (86, 102, 6), (85, 112, 2), (81, 114, 2), (78, 116, 4),
                 (76, 120, 6)),
    },
    "wormhole": {
        "key": -4, "s16": 11000, "chords": (_FM, _G, _A, _BM), "lead": "flute", "pad": (600, 300, 3),
        "bass": BASS_PEDAL, "echo": (3, 2300, 3300),
        "stars": ((90, 6), (93, 22), (88, 38), (95, 54), (93, 70), (97, 86), (90, 102), (98, 122)),
        "tune": ((73, 0, 14), (76, 16, 12), (74, 32, 14), (78, 48, 12), (76, 64, 14), (81, 80, 8), (85, 88, 6),
                 (86, 96, 16), (83, 112, 6), (78, 118, 8)),
    },
    "phantom": {
        "key": 1, "s16": 10300, "chords": (_BM, _G, _EM, _FM), "lead": "box", "pad": (520, 280, 4),
        "bass": BASS_PEDAL,
        "tune": ((83, 0, 4), (78, 4, 4), (74, 8, 4), (78, 12, 4), (83, 16, 6), (85, 22, 2), (86, 24, 8),
                 (83, 32, 4), (79, 36, 4), (74, 40, 4), (79, 44, 4), (83, 48, 6), (81, 54, 2), (78, 56, 8),
                 (79, 64, 4), (76, 68, 4), (71, 72, 4), (76, 76, 4), (79, 80, 6), (81, 86, 2), (83, 88, 8),
                 (81, 96, 4), (78, 100, 4), (73, 104, 4), (78, 108, 4), (81, 112, 6), (83, 118, 2), (85, 120, 8)),
    },
    "reactor": {
        "key": -1, "s16": 8800, "chords": (_BM, _A, _G, _A), "lead": "bell", "bass": BASS_THROB,
        "arp": ("kalimba", 2, 420, (0, 2, 3, 2, 1, 2, 3, 2)), "tick": ((0, 200), (4, 150), (8, 200), (12, 150)),
        "tune": ((78, 0, 6), (83, 6, 2), (86, 8, 8), (85, 16, 2), (83, 18, 2), (81, 20, 4), (78, 24, 8),
                 (76, 32, 6), (81, 38, 2), (85, 40, 8), (83, 48, 2), (81, 50, 2), (76, 52, 4), (73, 56, 8),
                 (74, 64, 6), (79, 70, 2), (83, 72, 8), (81, 80, 2), (79, 82, 2), (78, 84, 4), (74, 88, 8),
                 (76, 96, 6), (81, 102, 2), (85, 104, 6), (88, 110, 6), (85, 116, 4), (81, 120, 8)),
    },
    "pyramid": {
        "key": 4, "s16": 9800, "chords": (_D, _FM, _G, _A), "lead": "kalimba", "up": -1,
        "arp": ("harp", 2, 380, (0, 1, 2, 3, 4, 3, 2, 1)),
        "tune": ((74, 0, 2), (76, 2, 2), (78, 4, 4), (81, 8, 4), (78, 12, 4), (76, 16, 2), (74, 18, 2), (76, 20, 4),
                 (78, 24, 8),
                 (73, 32, 2), (76, 34, 2), (78, 36, 4), (81, 40, 4), (85, 44, 4), (81, 48, 2), (78, 50, 2), (81, 52, 4),
                 (78, 56, 8),
                 (74, 64, 2), (79, 66, 2), (83, 68, 4), (86, 72, 4), (83, 76, 4), (81, 80, 2), (79, 82, 2), (81, 84, 4),
                 (83, 88, 8),
                 (76, 96, 2), (81, 98, 2), (83, 100, 4), (85, 104, 4), (88, 108, 4), (85, 112, 2), (83, 114, 2),
                 (81, 116, 4), (76, 120, 8)),
    },
    "tide": {        # in six-eight: twelve sixteenths a bar, four bars a chord
        "key": -2, "s16": 7400, "bars": 12, "chords": (_G, _DF, _EM, _A), "lead": "flute",
        "bass": BASS_SWAY, "arp": ("harp", 2, 360, (0, 2, 3, 1, 2, 3)),
        "tune": ((83, 0, 4), (81, 4, 2), (83, 6, 6), (86, 12, 4), (83, 16, 2), (81, 18, 6), (78, 24, 4), (79, 28, 2),
                 (81, 30, 6), (83, 36, 12),
                 (81, 48, 4), (78, 52, 2), (81, 54, 6), (86, 60, 4), (85, 64, 2), (81, 66, 6), (78, 72, 4), (76, 76, 2),
                 (78, 78, 6), (81, 84, 12),
                 (79, 96, 4), (78, 100, 2), (79, 102, 6), (83, 108, 4), (79, 112, 2), (78, 114, 6), (76, 120, 4),
                 (78, 124, 2), (79, 126, 6), (76, 132, 12),
                 (76, 144, 4), (78, 148, 2), (81, 150, 6), (85, 156, 4), (83, 160, 2), (81, 162, 6), (83, 168, 4),
                 (85, 172, 2), (88, 174, 6), (85, 180, 12)),
    },
    "smiley": {
        "key": 0, "s16": 8600, "chords": (_D, _G, _D, _A), "lead": "bell", "bass": BASS_BOUNCE, "piano": PIANO_Q,
        "tune": ((78, 0, 4), (78, 4, 2), (81, 6, 2), (86, 8, 8), (83, 16, 4), (81, 20, 4), (78, 24, 8),
                 (79, 32, 4), (79, 36, 2), (83, 38, 2), (86, 40, 8), (83, 48, 4), (79, 52, 4), (83, 56, 8),
                 (78, 64, 4), (78, 68, 2), (81, 70, 2), (86, 72, 8), (85, 80, 4), (83, 84, 4), (81, 88, 8),
                 (76, 96, 4), (76, 100, 2), (81, 102, 2), (85, 104, 8), (83, 112, 4), (81, 116, 4), (76, 120, 8)),
    },
    "fuse": {
        "key": 5, "s16": 8300, "chords": (_EM, _BM, _G, _D), "lead": "vibes", "up": -1, "bass": BASS_THROB,
        "arp": ("kalimba", 1, 300, (0, None, 2, None, 3, None, 2, 1)),
        "tick": ((0, 170), (2, 110), (4, 170), (6, 110), (8, 170), (10, 110), (12, 170), (14, 110), (15, 110)),
        "tune": ((76, 0, 2), (79, 2, 2), (83, 4, 2), (79, 6, 2), (76, 8, 4), (78, 14, 2), (79, 16, 2), (83, 18, 2),
                 (88, 20, 4), (86, 26, 6),
                 (78, 32, 2), (83, 34, 2), (86, 36, 2), (83, 38, 2), (78, 40, 4), (81, 46, 2), (83, 48, 2), (86, 50, 2),
                 (90, 52, 4), (85, 58, 6),
                 (74, 64, 2), (79, 66, 2), (83, 68, 2), (79, 70, 2), (74, 72, 4), (78, 78, 2), (79, 80, 2), (83, 82, 2),
                 (86, 84, 4), (83, 90, 6),
                 (74, 96, 2), (78, 98, 2), (81, 100, 2), (78, 102, 2), (74, 104, 4), (76, 110, 2), (78, 112, 2),
                 (81, 114, 2), (86, 116, 4), (85, 122, 6)),
    },
    "vault": {
        "key": -6, "s16": 10600, "chords": (_G, _EM, _A, _D), "lead": "glass", "pad": (560, 300, 3),
        "bass": BASS_PEDAL, "piano": PIANO_FEW,
        "stars": ((98, 14), (102, 46), (100, 78), (98, 110)),
        "tune": ((86, 0, 2), (83, 2, 2), (78, 4, 4), (74, 8, 8), (78, 20, 2), (83, 22, 2), (86, 24, 8),
                 (88, 32, 2), (83, 34, 2), (79, 36, 4), (76, 40, 8), (79, 52, 2), (83, 54, 2), (88, 56, 8),
                 (88, 64, 2), (85, 66, 2), (81, 68, 4), (76, 72, 8), (81, 84, 2), (85, 86, 2), (88, 88, 8),
                 (90, 96, 2), (86, 98, 2), (81, 100, 4), (78, 104, 8), (81, 112, 2), (85, 114, 2), (86, 116, 4),
                 (81, 120, 8)),
    },
    "core": {
        "key": -3, "s16": 9000, "chords": (_BM, _G, _D, _A), "lead": "bell", "pad": (560, 360, 3),
        "piano": PIANO_Q, "arp": ("harp", 2, 330, (0, 2, 4, 3, 2, 4, 3, 1)),
        "tick": ((4, 160), (12, 160)),
        "stars": ((98, 30), (102, 62), (97, 94), (100, 126)),
        "tune": ((83, 0, 6), (86, 6, 2), (90, 8, 8), (88, 16, 4), (86, 20, 4), (83, 24, 8),
                 (83, 32, 6), (86, 38, 2), (88, 40, 8), (86, 48, 4), (83, 52, 4), (81, 56, 8),
                 (81, 64, 6), (86, 70, 2), (90, 72, 8), (88, 80, 4), (86, 84, 4), (85, 88, 8),
                 (85, 96, 6), (86, 102, 2), (88, 104, 8), (85, 112, 4), (83, 116, 4), (81, 120, 8)),
    },
}


def _lead(fx, n, s16, kind, m, at, ln):
    """A note of the tune, on one of the instruments that carry it."""
    inc = _inc(m)
    if kind == "bell":          # the first level's
        # the higher, the plainer: up there the full bell would pierce
        fm(fx, n, at, ln, inc, inc * 7 // 2, 1700 - 90 * max(0, m - 79), 10, 950, 100, 30000, 12)
        inc *= 4 if m < 84 else 2       # ... and so would its glint
        fm(fx, n, at, s16, inc, inc, 600, 9, 260, 80, 12000, 10)
    elif kind == "box":         # a music box: bright, soon gone
        fm(fx, n, at, ln, inc, inc * 3, 1100, 8, 800, 60, 16000, 10)
        fm(fx, n, at, s16 // 2, inc * 2, inc * 2, 300, 8, 200, 60, 8000, 9)
    elif kind == "vibes":       # a vibraphone: round, ringing long
        fm(fx, n, at, ln, inc, inc * 4, 650, 9, 900, 80, 30000, 12)
        fm(fx, n, at, ln, inc, inc, 300, 9, 450, 80, 30000, 12)
    elif kind == "glass":       # a celesta
        fm(fx, n, at, ln, inc, inc * 2, 900, 9, 850, 60, 26000, 11)
        fm(fx, n, at, s16, inc * 4, inc * 4, 400, 8, 220, 60, 10000, 9)
    elif kind == "kalimba":     # a tine: a knock, then a hollow note
        fm(fx, n, at, ln, inc, inc * 27 // 5, 900, 7, 1000, 40, 14000, 10)
        fm(fx, n, at, ln, inc, inc, 200, 8, 350, 40, 14000, 10)
    else:                       # a flute: held, with a slow vibrato
        voice(fx, n, at, max(2000, ln - 2000), inc, inc >> 9, 1, 620, 3000, 10000, 0, 2200, 0, 5)


def _pluck(fx, n, kind, m, at, amp):
    """A note of the arpeggio."""
    inc = _inc(m)
    if kind == "harp":
        voice(fx, n, at, 5000, inc, inc >> 8, 1, amp, 100, 9000, 9, 900, 2400, 0)
    elif kind == "kalimba":
        fm(fx, n, at, 4000, inc, inc * 27 // 5, 900, 7, amp, 40, 8000, 9)
    else:                       # "blip": a small square wave, from an older arcade
        sweep(fx, n, at, 3600, inc, 0, 2, amp, 40, 7)


def _song(name):
    """The function that renders one of PRISM_SONGS."""
    def fn(master, fx, n, s16, tell):
        s = PRISM_SONGS[name]
        tr = s["key"]
        chords = s["chords"]
        span = n // s16 // len(chords)          # sixteenths a chord
        pamp, pcut, pvib = s.get("pad", (560, 330, 0))
        piano = s.get("piano", ())
        arp = s.get("arp")
        for ci, (notes, root) in enumerate(chords):
            t0 = ci * span * s16
            hold = span * s16 - 30000
            for m in notes:
                # the pad and its air, as the first level's
                inc = _inc(m + tr)
                voice(master, n, t0, hold, inc, inc >> 8, 0, pamp, 40000, 50000, 0, pcut, 220, pvib)
                inc = _inc(m + tr + 12)
                voice(master, n, t0, hold, inc, inc >> 8, 1, pamp * 150 // 560, 60000, 50000, 0, 1200, 0, 0)
            tell()
            root += tr
            if root < 40:
                root += 12
            for k, up, ln in s.get("bass", BASS_LONG):
                inc = _inc(root + up)
                voice(master, n, t0 + k * s16, ln * s16, inc, inc >> 9, 0, 1000 if ln < 20 else 650, 1500, 20000,
                      0, 170, 420, 0)
            for k, i, vel in piano:
                inc = _inc(notes[i % 4] + 12 * (i // 4) + tr)
                fm(fx, n, t0 + k * s16, 5 * s16, inc, inc, 1500, 11, 150 * vel, 120, 20000, 12)
            if arp:
                kind, step, amp, pat = arp
                for k in range(0, span, step):
                    i = pat[(k // step) % len(pat)]
                    if i is not None:
                        _pluck(fx, n, kind, notes[i % 4] + 12 * (i // 4) + tr + 12, t0 + k * s16, amp)
            tell()
        kind = s["lead"]
        up = tr + 12 * s.get("up", 0)
        for m, at, ln in s["tune"]:
            _lead(fx, n, s16, kind, m + up, at * s16, ln * s16)
        for m, at in s.get("stars", ()):
            inc = _inc(m + tr)
            fm(fx, n, at * s16, s16, inc, inc, 600, 9, 300, 80, 12000, 10)
        tell()
        seed = 0x5EED1234
        for k, amp in s.get("tick", ()):
            for at in range(k * s16, n, 16 * s16):
                seed = noise(master, n, at, 1600, amp, 6, 1, seed)
        return s.get("echo", (3, 2050, 2900))
    return fn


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
            sweep(bus, n, at, 9000, _hz(165), _k(.55, 5000), 3, a, 30, 7)
            seed = burst(bus, n, at, 1600, a // 3, 20, 5, 900, 300, seed)
        elif what == "t":
            sweep(bus, n, at, 2600, _hz(620), _k(.8, 2600), 3, a * 2 // 3, 12, 5)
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
            inc = _inc(m)
            voice(master, n, t + k * s16, ln * s16 - 900, inc, inc >> 9, 0, 1050, 90, 1600, 9, 260, 1500, 0)
        # the oud strums off the beat
        for k in (2, 6, 10, 12, 14):
            for i, m in enumerate(ch[1:]):
                inc = _inc(m + 12)
                fm(fx, n, t + k * s16 + i * 260, 9000, inc, inc, 1700, 7, 420 if k != 10 else 560, 40, 1500, 8)
        # a soft bed under it
        for m in ch[1:]:
            inc = _inc(m)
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
            inc = _inc(m)
            at = t + k * s16
            voice(fx, n, at, ln * s16 - 1300, inc, inc >> 9, 1, 1250, 1100, 2600, 0, 3000, 0, 7 if ln > 3 else 2)
            seed = burst(fx, n, at, 1500, 260, 300, 6, 3600, 2400, seed)
            inc = _inc(m - 12)
            fm(fx, n, at, 12000, inc, inc, 2600, 7, 1050, 30, 2600, 9)
            if b >= 8 and ln >= 4:        # in the answer a second voice below
                inc = _inc(ch[2] + 12 if m - 12 > ch[2] + 3 else ch[1] + 12)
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
            inc = _inc(m)
            voice(master, n, t + k * s16, ln * s16, inc, inc >> 9, 1, 1500, 200, 3000, 10, 900, 1200, 0)
        for m in ch[1:]:
            inc = _inc(m)
            voice(master, n, t, bar - 8000, inc, inc >> 8, 0, 230, 9000, 12000, 0, 520, 300, 0)
        for k in range(16):               # the thumb piano
            m = ch[1 + OASIS_ARP[k % 8] % 3] + (24 if OASIS_ARP[k % 8] == 3 else 12)
            inc = _inc(m)
            fm(fx, n, t + k * s16 + (260 if k % 2 else 0), 9000, inc, inc * 3, 900, 6, 1000 if k % 4 == 0 else 680, 24, 2600, 9)
        seed = _darbuka(master, n, t, s16, seed, ((0, "d", 1900), (3, "k", 500), (6, "t", 800), (8, "k", 500), (10, "d", 1500), (12, "t", 850), (14, "k", 600)))
        for k in range(16):
            seed = noise(master, n, t + k * s16, 1000, 230 if k % 4 == 2 else 120, 5, 1, seed)
        tell()
    for m, at, ln in OASIS_FLUTE:
        inc = _inc(m)
        voice(fx, n, at * s16, ln * s16 - 1800, inc, inc >> 10, 1, 1200, 2600, 5000, 0, 2300, 0, 8)
        seed = burst(fx, n, at * s16, ln * s16 - 1800, 90, 2500, 0, 2600, 2200, seed)
    tell()
    return 6, 1500, 2300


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
    "tomb": (6667, 16, 22000, 2, ("tomb",), _tomb),                 # 108, 36 s
    "oasis": (7500, 8, 20000, 1, ("oasis",), _oasis),               # 96, 20 s
    "orchard": (6923, 8, 26000, 1, ("orchard",), _orchard),         # 104, 18 s
}
# PRISM BREAK's levels after the first: "prism.heart" and so on, each loaded
# on its own when its level begins
for _n in PRISM_SONGS:
    _s = PRISM_SONGS[_n]
    TRACKS["prism." + _n] = (_s["s16"], _s.get("bars", 8), 21000, 1, ("prism." + _n,), _song(_n))


def kit(track):
    """The game whose effects (KITS) go with a track."""
    return TRACKS[track][4][0].split(".")[0]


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


# In the pyramid

def _grit(bus, n, count, length, amp, dk, cut, seed, hp=0):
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
    sweep(bus, n, 0, n, _hz(520), 0, 3, 3000, 20, 5)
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
    sweep(bus, n, 0, 7000, _hz(120), _k(.4, 6000), 3, 3000, 20, 7)
    burst(bus, n, 0, n, 2600, 60, 8, 1500, 300, 8)


def _fx_step(bus, n):                   # a sole on sandy stone: heel, grit, toe
    sweep(bus, n, 0, 2200, _hz(150), _k(.5, 2200), 3, 1500, 20, 6)
    s = burst(bus, n, 0, 2600, 2300, 40, 7, 1300, 500, 9)
    s = noise(bus, n, 500, 3000, 520, 8, 1, s)
    burst(bus, n, 2300, 3200, 1500, 500, 8, 2600, 900, s)


def _fx_splash(bus, n):
    s = burst(bus, n, 0, n, 2600, 700, 9, 900, 3200, 10)
    for i in range(7):
        sweep(bus, n, 900 + i * 1300, 1400, _hz(500 + (i * 373) % 700), _k(1.7, 1400), 3, 500, 60, 7)


def _fx_click(bus, n):                  # the stone gives way under your foot
    sweep(bus, n, 0, 5000, _hz(210), _k(.45, 3000), 2, 1700, 10, 6)
    noise(bus, n, 0, 900, 2600, 5, 0, 11)
    noise(bus, n, 2600, 1500, 2200, 5, 0, 12)
    sweep(bus, n, 2600, 3000, _hz(140), _k(.5, 3000), 3, 2200, 10, 6)


def _fx_bow(bus, n):                    # an arrow leaves
    sweep(bus, n, 0, 5000, _hz(320), _k(.35, 4000), 0, 1300, 20, 6)
    burst(bus, n, 200, n - 200, 3000, 1500, 9, 3300, 900, 13)


def _fx_thunk(bus, n):                  # ... and lands in the wall
    sweep(bus, n, 0, 4000, _hz(260), _k(.4, 3000), 1, 2600, 10, 6)
    noise(bus, n, 0, 1500, 2600, 5, 0, 14)
    inc = _hz(95)
    fm(bus, n, 200, n - 2000, inc, inc * 3, 1500, 8, 1400, 20, 1600, 8)


def _fx_spikes(bus, n):                 # iron out of the floor
    burst(bus, n, 0, 5000, 2600, 200, 8, 900, 3000, 15)
    for i, f in enumerate((1900, 2630, 3310)):
        inc = _hz(f)
        fm(bus, n, 500 + i * 130, n - 3000, inc, inc * 27 // 10, 1800, 8, 900, 20, 1500, 9)
    sweep(bus, n, 300, 5000, _hz(130), _k(.5, 4000), 3, 2200, 20, 7)


def _fx_swing(bus, n):                  # the great blade goes by
    burst(bus, n, 0, n, 3600, n // 3, 11, 300, 1500, 17)
    voice(bus, n, 0, n - 6000, _hz(61), _hz(1), 0, 500, 6000, 5000, 0, 240, 0, 0)


def _fx_chop(bus, n):
    _fx_tink(bus, n)
    burst(bus, n, 0, 9000, 3200, 40, 8, 2000, 300, 18)


def _fx_gout(bus, n):                  # fire out of a stone mouth
    s = burst(bus, n, 0, n, 3000, 3500, 0, 500, 900, 19)
    s = burst(bus, n, 0, n, 1300, 6000, 0, 2600, 1500, s)
    for i in range(20):
        s = burst(bus, n, 3000 + i * 2400, 3500, 1500, 900, 7, 700 + (i * 211) % 900, 300, s)


def _fx_rumble(bus, n):                 # something very large comes loose
    s = burst(bus, n, 0, n, 5200, 9000, 13, 130, 60, 20)
    for i in range(6):
        s = burst(bus, n, 2000 + i * 6700, 9000, 2600, 60, 8, 700, 120, s)
    sweep(bus, n, 0, n, _hz(44), _k(.7, n), 3, 2600, 6000, 12)


def _fx_roll(bus, n):                   # a loop: the rolling stone
    s = 31
    for i in range(18):
        s = burst(bus, n, i * n // 18, n // 6, 3600, n // 14, 0, 210, 120, s)
    _grit(bus, n, 46, 2600, 1900, 7, 900, 33)


def _fx_hiss(bus, n):                   # a spider has seen you
    s = burst(bus, n, 0, n, 2200, 1500, 10, 3300, 2400, 22)
    for i in range(16):
        s = noise(bus, n, i * 620, 500, 1700 - i * 70, 4, 1, s)


def _fx_skitter(bus, n):                # a loop: eight legs on stone
    for i in range(40):
        at = i * n // 40 + (i * i * 71) % 300
        noise(bus, n, at, 420, 1500 + (i * 577) % 1100, 3, 1, 100 + i)
        sweep(bus, n, at, 500, _hz(1500 + (i * 397) % 1300), 0, 1, 380, 10, 3)


def _fx_bite(bus, n):
    s = noise(bus, n, 0, 1800, 3000, 5, 1, 24)
    burst(bus, n, 700, 6000, 3000, 60, 7, 1700, 300, s)
    sweep(bus, n, 0, 5000, _hz(420), _k(.4, 5000), 0, 900, 40, 7)


def _fx_squish(bus, n):
    s = burst(bus, n, 0, 8000, 3600, 60, 7, 1300, 200, 25)
    for i in range(5):
        s = burst(bus, n, 900 + i * 1100, 1900, 2300, 100, 6, 2300 - i * 300, 500, s)
    sweep(bus, n, 0, 5000, _hz(200), _k(.35, 5000), 1, 1800, 30, 7)


def _fx_ouch(bus, n):                   # a blow, and the breath out of you
    sweep(bus, n, 0, 8000, _hz(95), _k(.5, 8000), 3, 4200, 20, 8)
    burst(bus, n, 0, 5000, 2600, 30, 7, 1700, 300, 26)
    voice(bus, n, 1500, 5500, _hz(155), _hz(3), 0, 900, 900, 4000, 9, 700, 500, 0)
    burst(bus, n, 1500, 9000, 900, 1500, 9, 1500, 700, 27)


def _fx_dead(bus, n):                   # the light goes out
    for m, at in ((50, 0), (45, 9000), (39, 20000)):
        inc = _inc(m)
        fm(bus, n, at, n - at - 9000, inc, inc * 2, 2200, 11, 2400, 200, 8000, 12)
    burst(bus, n, 0, n, 3000, 400, 13, 500, 60, 28)


def _fx_gem(bus, n):                    # found: up the scale of the place, and a shimmer
    for i, m in enumerate((74, 78, 81, 86, 90)):
        _bell(bus, n, i * 2300, m, 2000 + i * 150, 30000)
    for i in range(9):
        _bell(bus, n, 15000 + i * 2300, 93 + (i * 5) % 9, 420, 12000, 5)


def _fx_gold(bus, n):                   # gold: two bright rings, the second a fourth above
    _bell(bus, n, 0, 86, 2400, 7000, 6)
    _bell(bus, n, 3000, 91, 2900, n - 6200, 6)
    noise(bus, n, 0, 300, 700, 4, 1, 51)


def _fx_eye(bus, n):                    # the eye opens
    for i, m in enumerate((62, 66, 69, 74, 78)):
        inc = _inc(m)
        fm(bus, n, i * 3600, 34000, inc, inc * 7 // 2, 1700, 11, 1300, 1500, 9000, 12)
    burst(bus, n, 0, n, 700, n // 2, 0, 700, 3300, 29)


def _fx_won(bus, n):                    # the last diamond
    for i, m in enumerate((50, 57, 62, 66, 69, 74, 78, 81)):
        inc = _inc(m)
        voice(bus, n, i * 5200, 62000 - i * 3000, inc, inc >> 8, 0, 620, 3000, 24000, 0, 700, 900, 3)
    for i, m in enumerate((86, 90, 93, 98)):
        _bell(bus, n, 40000 + i * 4200, m, 1500, 40000)
    burst(bus, n, 0, n, 1400, n // 2, 0, 200, 2200, 30)


def _fx_crackle(bus, n):                # a loop: a torch near by
    _grit(bus, n, 34, 700, 2300, 4, 2600, 41)
    _grit(bus, n, 26, 260, 2600, 3, 0, 43, 1)
    s = 45
    for i in range(12):
        s = burst(bus, n, i * n // 12, n // 4, 520, n // 9, 0, 420, 300, s)


# PRISM BREAK's bricks ring differently from level to level. Like the chime,
# these sound a D, and the game plays them up the scale.

def _fx_glass(bus, n):                  # a brick of glass
    inc = _inc(74)
    fm(bus, n, 0, n - 2600, inc, inc * 2, 800, 9, 2800, 30, 2500, 10)
    fm(bus, n, 0, 3000, inc * 4, inc * 4, 300, 8, 900, 30, 2000, 9)


def _fx_marimba(bus, n):                # ... of wood
    inc = _inc(74)
    fm(bus, n, 0, n - 2000, inc, inc * 4, 1300, 7, 3000, 20, 1800, 9)
    fm(bus, n, 0, n - 2000, inc // 2, inc // 2, 300, 8, 1100, 20, 1800, 9)
    noise(bus, n, 0, 300, 600, 4, 0, 7)


def _fx_pluck(bus, n):                  # a string
    inc = _inc(74)
    voice(bus, n, 0, n - 4000, inc, inc >> 8, 0, 3000, 40, 3500, 8, 600, 3000, 0)


def _fx_vibe(bus, n):                   # a vibraphone's bar
    inc = _inc(74)
    fm(bus, n, 0, n - 3000, inc, inc * 4, 600, 9, 3000, 60, 2800, 11)
    fm(bus, n, 0, n - 3000, inc, inc, 300, 9, 1200, 60, 2800, 11)


def _fx_musicbox(bus, n):               # a music box's tooth
    inc = _inc(74)
    fm(bus, n, 0, n - 2500, inc, inc * 3, 1200, 8, 2800, 20, 2000, 10)
    fm(bus, n, 0, 3000, inc * 4, inc * 4, 300, 8, 700, 20, 1200, 9)


def _fx_blip(bus, n):                   # a square wave, as invaders sound
    sweep(bus, n, 0, n, _inc(74), 0, 2, 2400, 30, 7)
    sweep(bus, n, 0, n // 2, _inc(86), 0, 2, 900, 30, 6)


def _fx_drop(bus, n):                   # a drop of water: up to the note, then it rings
    sweep(bus, n, 0, 1800, _inc(62), _k(2.0, 1800), 3, 2800, 60, 0)
    sweep(bus, n, 1600, n - 1600, _inc(74), 0, 3, 3000, 200, 8)


# ... and what else happens there

def _fx_crack(bus, n):                  # a tough brick cracks
    burst(bus, n, 0, n, 3000, 20, 8, 3600, 500, 17)
    inc = _hz(180)
    fm(bus, n, 0, 3000, inc, inc * 141 // 100, 2500, 8, 2600, 20, 2000, 8)


def _fx_zap(bus, n):                    # lightning along a row
    sweep(bus, n, 0, n, _hz(2600), _k(0.08, n), 0, 2200, 20, 10)
    sweep(bus, n, 0, n, _hz(1900), _k(0.1, n), 2, 1200, 20, 10)
    burst(bus, n, 0, n, 2600, 20, 9, 3900, 1200, 23)


def _fx_bumper(bus, n):                 # the ball off a bumper
    sweep(bus, n, 0, n, _inc(62), _k(1.5, n), 3, 3000, 20, 9)
    _bell(bus, n, 0, 86, 1300, n - 2600)
    noise(bus, n, 0, 400, 1200, 4, 0, 9)


def _fx_coin(bus, n):                   # a gem caught: two notes, the second rings
    _bell(bus, n, 0, 86, 2400, 2500, 4)
    _bell(bus, n, 2500, 93, 2800, n - 5100, 4)


def _fx_gems(bus, n):                   # glitter: a gem brick bursts, a long combo ends
    for i, m in enumerate((98, 93, 95, 90, 93, 98)):
        _bell(bus, n, i * 2600, m, 2000, 5000, 4)


def _fx_portal(bus, n):                 # through the wormhole
    sweep(bus, n, 0, n, _hz(180), _k(9.0, n), 3, 2600, n // 3, 10)
    sweep(bus, n, 0, n, _hz(271), _k(9.0, n), 1, 1500, n // 3, 10)
    burst(bus, n, 0, n, 1200, n // 2, 9, 300, 3600, 33)


def _fx_shield(bus, n):                 # the floor of light catches the ball: a gong
    inc = _inc(50)
    fm(bus, n, 0, n - 6000, inc, inc * 141 // 100, 3000, 11, 3000, 30, 6000, 12)
    inc = _inc(62)
    fm(bus, n, 0, n - 6000, inc, inc, 800, 10, 1500, 30, 6000, 12)
    burst(bus, n, 0, 8000, 1800, 20, 9, 3800, 600, 43)


def _fx_bad(bus, n):                    # a capsule better left alone
    sweep(bus, n, 0, n, _hz(330), _k(0.55, n), 2, 2000, 30, 10)
    sweep(bus, n, 0, n, _hz(349), _k(0.55, n), 0, 1600, 30, 10)


def _fx_shatter(bus, n):                # the key turns: all the steel breaks like glass
    seed = burst(bus, n, 0, 9000, 3000, 20, 9, 3900, 2000, 53)
    for at, f in ((0, 3100), (1500, 4200), (3800, 2500), (7000, 5200), (11000, 3600), (16000, 4700),
                  (22000, 2900)):
        inc = _hz(f)
        fm(bus, n, at, 6000, inc, inc * 27 // 10, 2200, 8, 1800, 20, 6000, 9)
        seed = noise(bus, n, at, 2200, 1300, 7, 1, seed)


def _fx_oneup(bus, n):                  # a life more
    for i, m in enumerate((86, 90, 93, 98)):
        _bell(bus, n, i * 2000, m, 2300, 4000 if i < 3 else 16000, 4)


# NEBULA STRIKE's story: the radio, the pods, the things that charge and burn

def _fx_comm(bus, n):                   # a message comes in: a radio's chirps over static
    at = 0
    for f in (1400, 1900, 1250, 2300, 1700, 2050):
        sweep(bus, n, at, 1500, _hz(f), 0, 3, 2400, 60, 0)
        at += 1900
    noise(bus, n, 0, n, 300, 12, 1, 7)


def _fx_charge(bus, n):                 # a loop: a beam gathering; the game raises its pitch
    inc = 48 * 4294967296 // n
    voice(bus, n, 0, n, inc, inc // 50, 0, 1500, 2000, 2000, 0, 2200, 0, 6)
    voice(bus, n, 0, n, inc * 3 // 2, inc // 40, 1, 1500, 2000, 2000, 0, 3000, 0, 0)


def _fx_beam(bus, n):                   # a loop: the beam itself
    inc = 30 * 4294967296 // n
    voice(bus, n, 0, n, inc, inc // 23, 0, 2200, 1500, 1500, 0, 3600, 0, 0)
    voice(bus, n, 0, n, inc * 3 + inc // 7, inc // 11, 0, 1300, 1500, 1500, 0, 3900, 0, 9)
    burst(bus, n, 0, n + 256, 1100, 256, 0, 3800, 3800, 151)


def _fx_flame(bus, n):                  # a loop: the serpent's breath
    burst(bus, n, 0, n + 256, 2600, 256, 0, 1700, 1700, 161)
    inc = 12 * 4294967296 // n
    voice(bus, n, 0, n, inc, inc // 9, 0, 1500, 2000, 2000, 0, 900, 0, 12)


def _fx_dive(bus, n):                   # a dart comes down
    sweep(bus, n, 0, n, _hz(1800), _k(0.25, n), 0, 1500, 600, 11)
    burst(bus, n, 0, n, 1800, n // 3, 10, 3600, 700, 171)


def _fx_arm(bus, n):                    # a mine wakes
    sweep(bus, n, 0, n, _hz(1760), 0, 2, 2000, 30, 8)


def _fx_rock(bus, n):                   # stone breaks
    burst(bus, n, 0, n, 3400, 20, 10, 2400, 300, 181)
    kick(bus, n, 0, 2400, PUNCH[0] // 2, PUNCH[1] // 2)


def _fx_shot(bus, n):                   # they fire
    sweep(bus, n, 0, n, _hz(900), _k(0.5, n), 1, 2400, 20, 8)


def _fx_roar(bus, n):                   # a boss arrives
    inc = _hz(70)
    fm(bus, n, 0, n - 8000, inc, inc * 141 // 100, 5000, 13, 3000, 6000, 8000, 14)
    sweep(bus, n, 0, n, _hz(140), _k(0.6, n), 0, 1500, 8000, 13)
    burst(bus, n, 0, n, 2200, 9000, 13, 900, 250, 191)


def _fx_shieldup(bus, n):               # a shield comes on
    sweep(bus, n, 0, 9000, _hz(300), _k(4.0, 9000), 3, 2200, 2000, 0)
    _bell(bus, n, 8000, 88, 2600, n - 10600, 4)


def _fx_sos(bus, n):                    # an escape pod's beacon
    sweep(bus, n, 0, 4000, _hz(1319), 0, 3, 2400, 60, 0)
    sweep(bus, n, 6000, 4000, _hz(988), 0, 3, 2400, 60, 0)


def _fx_rescue(bus, n):                 # ... taken aboard: up a G major chord (the music is in E minor)
    for i, m in enumerate((79, 83, 86, 91)):
        _bell(bus, n, i * 2400, m, 2300, 4600 if i < 3 else 12000, 4)


def _fx_launch(bus, n):                 # a carrier lets one go
    kick(bus, n, 0, 2600, PUNCH[0], PUNCH[1])
    burst(bus, n, 0, n, 2000, n // 2, 9, 600, 3200, 201)


def _fx_mult(bus, n):                   # the multiplier steps up
    sweep(bus, n, 0, n, _hz(880), _k(2.0, n), 3, 2600, 40, 9)


def _fx_fanfare(bus, n):                # the flagship is free
    for i, m in enumerate((67, 71, 74, 79, 83, 86)):
        _bell(bus, n, i * 5000, m, 2200, 9000, 4)
    for m in (67, 74, 79, 83, 91):
        _bell(bus, n, 32000, m, 1500, n - 36000, 7 if m == 91 else 4)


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
    "siren": (28800, 1, _fx_siren),
    "tick": (1800, 0, _fx_tick),
    "paper": (12000, 0, _fx_paper),
    "cloth": (9000, 0, _fx_cloth),
    "slide": (26000, 0, _fx_slide),
    "hop": (8000, 0, _fx_hop),
    "land": (11000, 0, _fx_land),
    "step": (6000, 0, _fx_step),
    "splash": (14000, 0, _fx_splash),
    "click": (9000, 0, _fx_click),
    "bow": (13000, 0, _fx_bow),
    "thunk": (13000, 0, _fx_thunk),
    "spikes": (22000, 0, _fx_spikes),
    "swing": (30000, 0, _fx_swing),
    "chop": (16000, 0, _fx_chop),
    "pyr_flame": (60000, 0, _fx_gout),
    "rumble": (62000, 0, _fx_rumble),
    "roll": (36000, 1, _fx_roll),
    "hiss": (15000, 0, _fx_hiss),
    "skitter": (24000, 1, _fx_skitter),
    "bite": (9000, 0, _fx_bite),
    "squish": (11000, 0, _fx_squish),
    "ouch": (16000, 0, _fx_ouch),
    "dead": (90000, 0, _fx_dead),
    "gem": (52000, 0, _fx_gem),
    "pyr_coin": (21000, 0, _fx_gold), "eye": (66000, 0, _fx_eye),
    "won": (130000, 0, _fx_won),
    "crackle": (48000, 1, _fx_crackle),
    "glass": (20000, 0, _fx_glass), "marimba": (14000, 0, _fx_marimba), "pluck": (16000, 0, _fx_pluck),
    "vibe": (26000, 0, _fx_vibe), "musicbox": (16000, 0, _fx_musicbox), "blip": (5000, 0, _fx_blip),
    "drop": (9000, 0, _fx_drop), "crack": (7000, 0, _fx_crack), "zap": (14000, 0, _fx_zap),
    "bumper": (9000, 0, _fx_bumper), "coin": (16000, 0, _fx_coin), "gems": (24000, 0, _fx_gems),
    "portal": (14000, 0, _fx_portal), "shield": (30000, 0, _fx_shield), "bad": (14000, 0, _fx_bad),
    "shatter": (40000, 0, _fx_shatter), "oneup": (30000, 0, _fx_oneup),
    "comm": (12000, 0, _fx_comm), "charge": (9600, 1, _fx_charge), "beam": (9600, 1, _fx_beam),
    "flame": (14400, 1, _fx_flame), "dive": (11000, 0, _fx_dive), "arm": (4000, 0, _fx_arm),
    "rock": (12000, 0, _fx_rock), "shot": (3000, 0, _fx_shot), "roar": (60000, 0, _fx_roar),
    "shieldup": (20000, 0, _fx_shieldup), "sos": (14000, 0, _fx_sos), "rescue": (24000, 0, _fx_rescue),
    "launch": (9000, 0, _fx_launch), "mult": (6000, 0, _fx_mult), "fanfare": (96000, 0, _fx_fanfare),
    "plop": (5000, 0, _fx_plop), "chomp": (16000, 0, _fx_chomp),
    "spit": (20000, 0, _fx_spit), "splat": (10000, 0, _fx_splat), "hawk": (36000, 0, _fx_hawk),
    "snip": (6000, 0, _fx_snip), "caw": (17000, 0, _fx_caw), "burp": (34000, 0, _fx_burp),
    "fire": (72000, 0, _fx_fire),
}

# The effects a game uses, by its first track: the player makes these and no others
KITS = {
    "neon": ("engine", "skid", "siren", "crash", "bump", "gate", "whoosh", "thunder", "bip", "hit",
             "power", "lost"),
    "prism": ("chime", "tink", "pad", "wall", "pip", "boom", "power", "lost", "clear", "bip",
              "glass", "marimba", "pluck", "vibe", "musicbox", "blip", "drop", "crack", "zap", "bumper",
              "coin", "gems", "portal", "shield", "bad", "shatter", "oneup"),
    "nebula": ("pew", "hit", "pop", "blast", "kaboom", "hurt", "nova", "missile", "alarm", "warp",
               "power", "lost", "boom", "tink", "bip", "comm", "charge", "beam", "flame", "dive", "arm",
               "rock", "shot", "roar", "shieldup", "sos", "rescue", "launch", "mult", "fanfare", "coin",
               "oneup", "shatter", "zap", "gems"),
    "tomb": ("tick", "paper", "cloth", "slide", "hop", "land", "step", "splash", "click", "bow", "thunk", "spikes", "swing", "chop",
             "pyr_flame", "rumble", "roll", "hiss", "skitter", "bite", "squish", "ouch", "dead", "gem", "eye", "won", "crackle",
             "crash", "pyr_coin"),
    "orchard": ("plop", "chomp", "spit", "splat", "power", "lost", "clear", "bip", "whoosh", "hawk", "snip",
                "caw", "burp", "fire"),
}
KITS["oasis"] = KITS["tomb"]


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
