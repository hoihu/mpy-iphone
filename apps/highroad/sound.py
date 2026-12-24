# HIGH ROAD's music and sounds (soundtrack.py plays them; how they are made:
# sdk/music.py). Slow synthwave in D minor, 92 beats a minute.
from music import KICK, PUNCH, bell, burst, hz, kick, noise, note, snare, sweep, voice


# Two bars each: Dm9, Bbmaj7, Fmaj7, Cadd9. The pad's notes, and the bass's.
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
            inc = note(m)
            voice(master, n, t0, 2 * bar - 12000, inc, inc >> 8, 0, 620, 20000, 30000, 0, 420, 260, 0)
        tell()
        for k in range(32):
            # the bass: a pluck on every sixteenth, its filter closing as it dies
            inc = note(root + NEON_BASS[k % 16])
            voice(master, n, t0 + k * s16, 5200, inc, inc >> 9, 0, 1500, 150, 1800, 8, 180, 1300, 0)
        for k in range(16):
            # the arpeggio, on the eighths
            inc = note(notes[NEON_ARP[k % 8]] + 12)
            voice(fx, n, t0 + k * 2 * s16, 5000, inc, inc >> 8, 0, 520, 100, 9000, 9, 500, 2600, 0)
        tell()
    for m, at, ln in NEON_LEAD:
        inc = note(m)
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
            seed = snare(master, n, t0 + k * s16, 1300, seed)
        for k in range(0, 16, 2):
            seed = noise(master, n, t0 + k * s16, 1600, 800 if k % 4 else 450, 6, 1, seed)
    return 3, 1750, 2700        # a dotted eighth later, 0.43 as loud


def _fx_bump(bus, n):                   # a knock, a landing
    kick(bus, n, 0, 3400, PUNCH[0], PUNCH[1])
    burst(bus, n, 0, 4500, 2600, 20, 8, 2800, 400, 111)


def _fx_gate(bus, n):                   # through a checkpoint
    bell(bus, n, 0, 81, 2600, 5200, 4)
    bell(bus, n, 5200, 86, 2900, n - 8000, 4)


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
        inc = hz(f)
        voice(bus, n, 0, n, inc, inc // 37, 0, a, 6000, 6000, 0, 2600, 0, 7)
    burst(bus, n, 0, n + 256, 1500, 256, 0, 2600, 2600, 141)


def _fx_siren(bus, n):                  # a loop: the police behind
    h = n // 2
    for at, f in ((0, 930), (h, 700)):
        sweep(bus, n, at, h, hz(f), 0, 2, 1500, 400, 0)
        sweep(bus, n, at, h, hz(f * 2), 0, 3, 1300, 400, 0)


# name: (a sixteenth in samples, bars, the peak to aim for, its version (a new
# number renders it anew), the tracks loaded along with it, its function)
TRACKS = {
    "neon": (7826, 8, 26000, 1, ("neon",), _neon),  # 92 beats a minute, 21 s
}

# name: (samples long, loops, its function)
SOUNDS = {
    "bump": (12000, 0, _fx_bump), "gate": (26000, 0, _fx_gate), "thunder": (100000, 0, _fx_thunder),
    "engine": (8720, 2, _fx_engine), "skid": (24000, 1, _fx_skid), "siren": (28800, 1, _fx_siren),
}
