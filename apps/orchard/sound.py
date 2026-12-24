# FRUIT MUNCH's music and sounds (soundtrack.py plays them; how they are made:
# sdk/music.py). Cheerful, G major, 104 beats a minute: a marimba, a bouncing
# bass, a whistled tune, a shaker.
from music import burst, fm, glide, hz, noise, note, punch, sweep, voice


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
            inc = note(m)
            fm(master, n, t0 + k * 2 * s16, 2 * s16, inc, inc * 4, 1300, 8, 1500 if k % 2 else 1900, 30,
               4000, 9)
            if k % 4 == 3:
                # and the octave below on the last eighth of each half bar
                inc = note(notes[0] - 12)
                fm(master, n, t0 + k * 2 * s16 + s16, s16, inc, inc * 4, 1100, 8, 1100, 30, 3000, 9)
        tell()
        for b in range(2):
            for k, j in ORCHARD_BASS:
                inc = note(root + j)
                voice(master, n, t0 + b * bar + k * s16, 4200, inc, inc >> 9, 0, 1500, 120, 1600, 8, 200,
                      1500, 0)
        tell()
    for m, at, ln in ORCHARD_TUNE:
        # the whistle: triangles with a vibrato, softly in
        inc = note(m)
        voice(fx, n, at * s16, ln * s16 - 1200, inc, inc >> 10, 1, 1150, 900, 5000, 0, 2600, 0, 4)
    tell()
    seed = 0x5EED0A11
    for b in range(8):
        t0 = b * bar
        for k in (0, 8):
            seed = punch(master, n, t0 + k * s16, 1900, seed)
        if b % 2:
            seed = punch(master, n, t0 + 10 * s16, 1300, seed)
        for k in (4, 12):
            # a clap: a short snare without much body
            seed = noise(master, n, t0 + k * s16, 4200, 1300, 7, 0, seed)
        for k in range(16):
            # the shaker: every sixteenth, the off-beats louder
            seed = noise(master, n, t0 + k * s16, 1400, 700 if k % 2 else 380, 6, 1, seed)
    return 3, 1500, 2200        # a dotted eighth later


def _fx_plop(bus, n):                  # a fruit comes off its twig: a plop
    sweep(bus, n, 0, n, hz(1150), glide(0.45, n), 3, 3200, 20, 7)
    noise(bus, n, 0, 300, 1400, 3, 1, 151)


def _fx_chomp(bus, n):                  # into the mouth: two bites and a gulp
    seed = 161
    for at in (0, 4200):
        seed = burst(bus, n, at, 3600, 3200, 20, 8, 3400, 500, seed)
        sweep(bus, n, at, 2600, hz(440), glide(0.5, 2600), 3, 2600, 20, 8)
    sweep(bus, n, 8800, n - 8800, hz(560), glide(0.55, n - 8800), 3, 2800, 300, 9)


def _fx_spit(bus, n):                   # a rotten one: "pthoo", and the spray
    seed = burst(bus, n, 0, 2400, 3600, 20, 7, 4000, 1800, 171)
    burst(bus, n, 1200, n - 1200, 2600, 900, 9, 3900, 700, seed)
    sweep(bus, n, 0, 10000, hz(520), glide(0.35, 10000), 2, 1300, 300, 9)


def _fx_splat(bus, n):                  # the spittle hits: a wet slap
    burst(bus, n, 0, n, 3500, 20, 9, 3300, 300, 181)
    sweep(bus, n, 0, 4500, hz(480), glide(2.2, 4500), 3, 1900, 20, 8)


def _fx_hawk(bus, n):                   # gathering it up: a wet gurgle in the throat
    seed = 191
    for k in range(n // 1300 - 1):
        at = k * 1300
        seed = burst(bus, n, at, 1500, 2000 + (k % 3) * 700, 80, 7, 1900 - (k % 4) * 250, 450, seed)
        sweep(bus, n, at, 1100, hz(290 + (k % 4) * 45), 0, 2, 800 + (k % 2) * 500, 60, 6)


def _fx_snip(bus, n):                   # the shears: two blades meet
    seed = 201
    for at in (0, 2400):
        inc = hz(3300 if at else 2700)
        fm(bus, n, at, 1700, inc, inc * 27 // 10, 2200, 7, 2600, 10, 700, 7)
        seed = noise(bus, n, at, 260, 1800, 3, 1, seed)


def _fx_caw(bus, n):                    # a crow: two hoarse squawks
    seed = 211
    for at in (0, 8500):
        sweep(bus, n, at, 6500, hz(980), glide(0.62, 6500), 2, 1900, 300, 10)
        sweep(bus, n, at, 6500, hz(1475), glide(0.6, 6500), 0, 900, 300, 10)
        seed = burst(bus, n, at, 6500, 1700, 300, 10, 3200, 1600, seed)


def _fx_burp(bus, n):                   # a big one, wobbling down
    for k in range(n // 1800):
        sweep(bus, n, k * 1800, 2100, hz(340 - k * 6), glide(0.9, 2100), 2, 2300 if k % 2 else 2900, 120, 0)
    burst(bus, n, 0, n, 1300, 400, 11, 1500, 500, 221)


def _fx_fire(bus, n):                   # a jet of fire: a roar that opens, crackling
    seed = burst(bus, n, 0, n, 3400, n // 6, 0, 700, 3200, 231)
    for k in range(14):
        seed = noise(bus, n, 2000 + k * 3300 + (k * 977) % 1500, 900, 2200, 4, 1, seed)


# name: (a sixteenth in samples, bars, the peak to aim for, its version (a new
# number renders it anew), the tracks loaded along with it, its function)
TRACKS = {
    "orchard": (6923, 8, 26000, 1, ("orchard",), _orchard),  # 104, 18 s
}

# name: (samples long, loops, its function)
SOUNDS = {
    "plop": (5000, 0, _fx_plop), "chomp": (16000, 0, _fx_chomp), "spit": (20000, 0, _fx_spit),
    "splat": (10000, 0, _fx_splat), "hawk": (36000, 0, _fx_hawk), "snip": (6000, 0, _fx_snip),
    "caw": (17000, 0, _fx_caw), "burp": (34000, 0, _fx_burp), "fire": (72000, 0, _fx_fire),
}
