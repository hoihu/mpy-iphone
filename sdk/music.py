# The synthesizer, and the sounds several games share. A game's own music and
# sounds are in its package (apps/NAME/sound.py); soundtrack.py plays them.
#
#   import music
#   buf = music.render(TRACKS["tomb"])     # a loop: 16-bit samples, 48 kHz, mono
#   music.length(TRACKS["tomb"])           # ... and how many
#   buf = music.sound(music.SOUNDS["bip"])   # an effect: the same
#
# All of it is @micropython.viper code: integer oscillators, one-pole
# filters, envelopes, phase modulation, a feedback delay. A loop renders in
# about a second on the phone. The last few functions are the player's
# mixer: music, effects at any pitch, the volume.
#
# A track's function fills two buses, `master`, and `fx`, which is heard with
# its echoes, and returns the echo: (sixteenths between, 4096ths as loud each
# time, 4096ths of it in the mix). A sound's function fills one bus as long as
# the sound.
import music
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


def note(midi):
    return int(440.0 * 2 ** ((midi - 69) / 12) * 4294967296 / RATE)


KICK = (26800000, 7160000)          # 300 to 80 Hz: for the ears of a real loudspeaker
PUNCH = (46500000, 12500000)        # 520 to 140 Hz: what the phone's own can show


def punch(bus, n, at, amp, seed):
    """A kick the phone's speaker does not swallow: higher, with a click."""
    kick(bus, n, at, amp, PUNCH[0], PUNCH[1])
    return noise(bus, n, at, 600, amp // 2, 4, 0, seed)


def snare(bus, n, at, amp, seed, length=9000):
    """Noise with a body under it. Returns the noise generator's state."""
    seed = noise(bus, n, at, length, amp, 9, 0, seed)
    voice(bus, n, at, 700, note(55), 0, 1, amp * 9 // 13, 30, 2200, 0, 3000, 0, 0)
    return seed


# --- the sound effects -------------------------------------------------------
# Each function fills a bus as long as its sound; sound() brings it to full
# level. The player plays them at the loudness and pitch a game asks for.

def hz(f):
    return int(f * 4294967296 / RATE)


def glide(ratio, length):
    """sweep's k for a frequency that is `ratio` times itself after `length` samples."""
    return int((ratio ** (1.0 / length) - 1) * 16777216)


def bell(bus, n, at, midi, amp, length, ratio2=7):
    inc = note(midi)
    fm(bus, n, at, length, inc, inc * ratio2 // 2, 1500, 9, amp, 50, 2500, 10)


def _fx_bip(bus, n):                    # a count, a button
    sweep(bus, n, 0, n, hz(880), 0, 3, 3000, 60, 8)


def _fx_tink(bus, n):                   # steel: no way through
    inc = hz(2300)
    fm(bus, n, 0, n - 1200, inc, inc * 27 // 10, 2600, 8, 2600, 20, 1000, 8)
    noise(bus, n, 0, 500, 900, 4, 1, 99)


def _fx_boom(bus, n):                   # a bomb brick, a mine
    burst(bus, n, 0, n, 3600, 30, 10, 3200, 160, 7)
    sweep(bus, n, 0, 9000, hz(420), glide(0.2, 9000), 3, 3000, 30, 9)


def _fx_power(bus, n):                  # something good caught: up a D major chord
    for i, m in enumerate((74, 78, 81, 86)):
        bell(bus, n, i * 2600, m, 2300, 5000, 4)


def _fx_lost(bus, n):                   # a life gone, the game over
    sweep(bus, n, 0, n, hz(740), glide(0.33, n), 1, 2600, 200, 11)
    sweep(bus, n, 0, n, hz(745), glide(0.32, n), 0, 700, 200, 11)
    burst(bus, n, 0, 9000, 1500, 30, 9, 1500, 200, 21)


def _fx_clear(bus, n):                  # a level cleared
    for i, m in enumerate((74, 78, 81, 86, 90, 93)):
        bell(bus, n, i * 4200, m, 2100, 9000 if i < 5 else 24000, 7 if i == 5 else 4)


def _fx_hit(bus, n):                    # a shot lands; a wheel on the kerb
    noise(bus, n, 0, n, 2400, 5, 0, 77)
    sweep(bus, n, 0, n, hz(900), glide(0.5, n), 3, 1500, 10, 6)


def _fx_crash(bus, n):                  # metal: the car into something
    seed = burst(bus, n, 0, n, 3600, 20, 11, 3900, 300, 101)
    inc = hz(310)
    fm(bus, n, 0, 14000, inc, inc * 141 // 100, 4000, 11, 2600, 20, 4000, 10)
    inc = hz(730)
    fm(bus, n, 1800, 9000, inc, inc * 27 // 10, 3500, 10, 1600, 20, 3000, 9)
    for at in (7000, 12500, 19000):     # glass and bits
        seed = noise(bus, n, at, 2600, 1500, 7, 1, seed)


def _fx_whoosh(bus, n):                 # past a car; through water
    burst(bus, n, 0, n, 3600, n // 2, 8, 500, 3400, 121)


def _fx_zap(bus, n):                    # lightning along a row
    sweep(bus, n, 0, n, hz(2600), glide(0.08, n), 0, 2200, 20, 10)
    sweep(bus, n, 0, n, hz(1900), glide(0.1, n), 2, 1200, 20, 10)
    burst(bus, n, 0, n, 2600, 20, 9, 3900, 1200, 23)


def _fx_coin(bus, n):                   # a gem caught: two notes, the second rings
    bell(bus, n, 0, 86, 2400, 2500, 4)
    bell(bus, n, 2500, 93, 2800, n - 5100, 4)


def _fx_gems(bus, n):                   # glitter: a gem brick bursts, a long combo ends
    for i, m in enumerate((98, 93, 95, 90, 93, 98)):
        bell(bus, n, i * 2600, m, 2000, 5000, 4)


def _fx_shatter(bus, n):                # the key turns: all the steel breaks like glass
    seed = burst(bus, n, 0, 9000, 3000, 20, 9, 3900, 2000, 53)
    for at, f in ((0, 3100), (1500, 4200), (3800, 2500), (7000, 5200), (11000, 3600), (16000, 4700),
                  (22000, 2900)):
        inc = hz(f)
        fm(bus, n, at, 6000, inc, inc * 27 // 10, 2200, 8, 1800, 20, 6000, 9)
        seed = noise(bus, n, at, 2200, 1300, 7, 1, seed)


def _fx_oneup(bus, n):                  # a life more
    for i, m in enumerate((86, 90, 93, 98)):
        bell(bus, n, i * 2000, m, 2300, 4000 if i < 3 else 16000, 4)


# name: (samples long, loops (2: made of voices that need a round to settle),
# its function)
SOUNDS = {
    "bip": (5000, 0, _fx_bip), "tink": (6000, 0, _fx_tink), "boom": (26000, 0, _fx_boom),
    "power": (18000, 0, _fx_power), "lost": (30000, 0, _fx_lost), "clear": (52000, 0, _fx_clear),
    "hit": (1500, 0, _fx_hit), "crash": (32000, 0, _fx_crash), "whoosh": (10000, 0, _fx_whoosh),
    "zap": (14000, 0, _fx_zap), "coin": (16000, 0, _fx_coin), "gems": (24000, 0, _fx_gems),
    "shatter": (40000, 0, _fx_shatter), "oneup": (30000, 0, _fx_oneup),
}


# --- made ready for the player -------------------------------------------------

def length(track):
    """The loop's length in samples."""
    return 16 * track[1] * track[0]


def render(track, progress=None):
    """A track's loop as a bytearray of 16-bit samples."""
    def tell():
        if progress:
            progress()

    s16, bars, level, _, _, fn = track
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


def sound(spec):
    """A sound effect as a bytearray of 16-bit samples, at full level."""
    n, loops, fn = spec
    if loops == 2:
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
