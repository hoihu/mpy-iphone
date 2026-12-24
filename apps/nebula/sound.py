# NEBULA STRIKE's music and sounds (soundtrack.py plays them; how they are
# made: sdk/music.py). Driving, E minor, 126 beats a minute; the bosses' is the
# same beat, darker: the two fade into each other without losing it.
from music import PUNCH, bell, burst, fm, glide, hz, kick, noise, note, punch, snare, sweep, voice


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
            inc = note(m)
            voice(master, n, t0, 2 * bar - 9000, inc, inc >> 8, 0, 380, 12000, 20000, 0, 420, 300, 0)
        for k in range(32):
            # the bass gallops between the kicks
            j = NEBULA_BASS[k % 16]
            if j is None:
                continue
            inc = note(root + j)
            voice(master, n, t0 + k * s16, 3800, inc, inc >> 9, 0, 1900, 100, 1500, 8, 220, 2600, 0)
        tell()
        for k in range(32):
            inc = note(notes[NEBULA_ARP[k % 8]] + 12)
            voice(fx, n, t0 + k * s16, 3000, inc, inc >> 8, 0, 560 if k % 4 else 720, 80, 5000, 9, 500, 2800, 0)
        tell()
    for m, at, ln in NEBULA_LEAD:
        inc = note(m)
        voice(fx, n, at * s16, ln * s16 - 1500, inc, inc >> 8, 0, 620, 900, 6000, 0, 1500, 900, 4)
    tell()
    seed = 0x2468ACE1
    for b in range(8):
        t0 = b * bar
        for k in (0, 4, 8, 12):
            seed = punch(master, n, t0 + k * s16, 2600, seed)
        for k in (4, 12):
            seed = snare(master, n, t0 + k * s16, 1800, seed, 7000)
        if b % 4 == 3:
            # a fill into the next four bars
            for k, a in ((13, 1000), (14, 1350), (15, 1700)):
                seed = snare(master, n, t0 + k * s16, a, seed, 4500)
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
            inc = note(root + (12 if k % 8 == 7 else 0))
            voice(master, n, t0 + k * s16, 3200, inc, inc >> 9, 0, 1500 if k % 4 else 2000, 80, 1200, 8,
                  220, 2800, 0)
        for k in BOSS_STABS:
            for m in stabs:
                inc = note(m)
                voice(master, n, t0 + k * s16, 3600 if k % 8 else 5000, inc, inc >> 7, 0, 760, 60, 2600, 10,
                      600, 2600, 0)
        tell()
        for k in range(16):
            inc = note(ost[BOSS_OST[k % 8]] + 12)
            voice(fx, n, t0 + k * s16, 2400, inc, inc >> 8, 0, 420 if k % 2 else 560, 60, 3500, 8, 700, 3000, 0)
        for k in (0, 4, 8, 12):
            seed = punch(master, n, t0 + k * s16, 2800, seed)
        seed = punch(master, n, t0 + 14 * s16, 2100, seed)
        if b % 2:
            seed = punch(master, n, t0 + 10 * s16, 2100, seed)
        if b == 7:
            # a roll through the last half bar, back to the top
            seed = snare(master, n, t0 + 4 * s16, 2100, seed, 7000)
            for k in range(8, 16):
                seed = snare(master, n, t0 + k * s16, 900 + 190 * (k - 8), seed, 4500)
        else:
            for k in (4, 12):
                seed = snare(master, n, t0 + k * s16, 2100, seed, 7000)
        for k in range(16):
            seed = noise(master, n, t0 + k * s16, 1300, 1300 if k % 4 == 2 else 750, 6, 1, seed)
        tell()
    for m, at, ln in BOSS_LEAD:
        inc = note(m)
        voice(fx, n, at * s16, ln * s16 - 1500, inc, inc >> 8, 0, 480, 1500, 6000, 0, 1300, 900, 6)
    return 3, 1300, 2000


def _fx_pew(bus, n):                    # the ship's guns
    sweep(bus, n, 0, n, hz(3000), glide(0.22, n), 2, 1500, 20, 8)
    sweep(bus, n, 0, n, hz(1500), glide(0.25, n), 3, 2000, 20, 8)


def _fx_pop(bus, n):                    # a small ship goes
    burst(bus, n, 0, n, 3400, 20, 9, 3800, 350, 31)
    sweep(bus, n, 0, 6000, hz(700), glide(0.2, 6000), 3, 2200, 20, 8)


def _fx_blast(bus, n):                  # a big one
    seed = burst(bus, n, 0, n, 3600, 20, 11, 3000, 140, 41)
    sweep(bus, n, 0, 12000, hz(360), glide(0.2, 12000), 3, 3200, 20, 10)
    for at in (5000, 9500, 15000):      # it crackles on
        seed = burst(bus, n, at, 3000, 1500, 20, 8, 3500, 900, seed)


def _fx_kaboom(bus, n):                 # a boss
    seed = 51
    for at, a in ((0, 3600), (9000, 2600), (17000, 3000), (30000, 2400), (42000, 3300)):
        seed = burst(bus, n, at, 30000, a, 20, 11, 3200, 150, seed)
        sweep(bus, n, at, 10000, hz(400), glide(0.18, 10000), 3, a, 20, 10)
    burst(bus, n, 42000, n - 42000, 3000, 20, 13, 2200, 120, seed)
    sweep(bus, n, 0, n, hz(1800), glide(0.05, n), 1, 700, 4000, 13)


def _fx_hurt(bus, n):                   # the ship is hit
    sweep(bus, n, 0, n, hz(620), glide(0.2, n), 2, 2400, 20, 10)
    sweep(bus, n, 0, n, hz(655), glide(0.2, n), 0, 1600, 20, 10)
    burst(bus, n, 0, 7000, 2600, 20, 9, 3500, 600, 61)


def _fx_nova(bus, n):                   # the bomb: a rush, then the blow
    seed = burst(bus, n, 0, 12000, 2600, 11000, 0, 300, 3800, 71)
    sweep(bus, n, 0, 12000, hz(200), glide(8.0, 12000), 0, 900, 11000, 0)
    seed = burst(bus, n, 12000, n - 12000, 3800, 20, 12, 3600, 150, seed)
    sweep(bus, n, 12000, 14000, hz(500), glide(0.12, 14000), 3, 3400, 20, 10)


def _fx_missile(bus, n):                # a rocket leaves
    burst(bus, n, 0, n, 2800, 1500, 9, 500, 3600, 81)
    sweep(bus, n, 0, n, hz(300), glide(4.0, n), 0, 800, 1500, 9)


def _fx_alarm(bus, n):                  # a boss is coming
    for i in range(3):
        sweep(bus, n, i * 13000, 9500, hz(620), glide(1.5, 9500), 2, 1900, 300, 0)
        sweep(bus, n, i * 13000, 9500, hz(310), glide(1.5, 9500), 0, 2000, 300, 0)


def _fx_warp(bus, n):                   # the jump to the next sector
    sweep(bus, n, 0, n, hz(110), glide(14.0, n), 0, 1500, n * 3 // 4, 12)
    sweep(bus, n, 0, n, hz(165), glide(14.0, n), 1, 1500, n * 3 // 4, 12)
    burst(bus, n, 0, n, 2400, n * 4 // 5, 11, 200, 3600, 91)


# NEBULA STRIKE's story: the radio, the pods, the things that charge and burn
def _fx_comm(bus, n):                   # a message comes in: a radio's chirps over static
    at = 0
    for f in (1400, 1900, 1250, 2300, 1700, 2050):
        sweep(bus, n, at, 1500, hz(f), 0, 3, 2400, 60, 0)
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
    sweep(bus, n, 0, n, hz(1800), glide(0.25, n), 0, 1500, 600, 11)
    burst(bus, n, 0, n, 1800, n // 3, 10, 3600, 700, 171)


def _fx_arm(bus, n):                    # a mine wakes
    sweep(bus, n, 0, n, hz(1760), 0, 2, 2000, 30, 8)


def _fx_rock(bus, n):                   # stone breaks
    burst(bus, n, 0, n, 3400, 20, 10, 2400, 300, 181)
    kick(bus, n, 0, 2400, PUNCH[0] // 2, PUNCH[1] // 2)


def _fx_shot(bus, n):                   # they fire
    sweep(bus, n, 0, n, hz(900), glide(0.5, n), 1, 2400, 20, 8)


def _fx_roar(bus, n):                   # a boss arrives
    inc = hz(70)
    fm(bus, n, 0, n - 8000, inc, inc * 141 // 100, 5000, 13, 3000, 6000, 8000, 14)
    sweep(bus, n, 0, n, hz(140), glide(0.6, n), 0, 1500, 8000, 13)
    burst(bus, n, 0, n, 2200, 9000, 13, 900, 250, 191)


def _fx_shieldup(bus, n):               # a shield comes on
    sweep(bus, n, 0, 9000, hz(300), glide(4.0, 9000), 3, 2200, 2000, 0)
    bell(bus, n, 8000, 88, 2600, n - 10600, 4)


def _fx_sos(bus, n):                    # an escape pod's beacon
    sweep(bus, n, 0, 4000, hz(1319), 0, 3, 2400, 60, 0)
    sweep(bus, n, 6000, 4000, hz(988), 0, 3, 2400, 60, 0)


def _fx_rescue(bus, n):                 # ... taken aboard: up a G major chord (the music is in E minor)
    for i, m in enumerate((79, 83, 86, 91)):
        bell(bus, n, i * 2400, m, 2300, 4600 if i < 3 else 12000, 4)


def _fx_launch(bus, n):                 # a carrier lets one go
    kick(bus, n, 0, 2600, PUNCH[0], PUNCH[1])
    burst(bus, n, 0, n, 2000, n // 2, 9, 600, 3200, 201)


def _fx_mult(bus, n):                   # the multiplier steps up
    sweep(bus, n, 0, n, hz(880), glide(2.0, n), 3, 2600, 40, 9)


def _fx_fanfare(bus, n):                # the flagship is free
    for i, m in enumerate((67, 71, 74, 79, 83, 86)):
        bell(bus, n, i * 5000, m, 2200, 9000, 4)
    for m in (67, 74, 79, 83, 91):
        bell(bus, n, 32000, m, 1500, n - 36000, 7 if m == 91 else 4)


# name: (a sixteenth in samples, bars, the peak to aim for, its version (a new
# number renders it anew), the tracks loaded along with it, its function)
TRACKS = {
    "nebula": (5714, 8, 33000, 1, ("nebula", "boss"), _nebula),  # 126, 15 s
    "boss": (5714, 8, 40000, 1, ("nebula", "boss"), _boss),
}

# name: (samples long, loops, its function)
SOUNDS = {
    "pew": (2600, 0, _fx_pew), "pop": (13000, 0, _fx_pop), "blast": (34000, 0, _fx_blast),
    "kaboom": (110000, 0, _fx_kaboom), "hurt": (16000, 0, _fx_hurt), "nova": (48000, 0, _fx_nova),
    "missile": (8000, 0, _fx_missile), "alarm": (36000, 0, _fx_alarm), "warp": (120000, 0, _fx_warp),
    "comm": (12000, 0, _fx_comm), "charge": (9600, 1, _fx_charge), "beam": (9600, 1, _fx_beam),
    "flame": (14400, 1, _fx_flame), "dive": (11000, 0, _fx_dive), "arm": (4000, 0, _fx_arm),
    "rock": (12000, 0, _fx_rock), "shot": (3000, 0, _fx_shot), "roar": (60000, 0, _fx_roar),
    "shieldup": (20000, 0, _fx_shieldup), "sos": (14000, 0, _fx_sos), "rescue": (24000, 0, _fx_rescue),
    "launch": (9000, 0, _fx_launch), "mult": (6000, 0, _fx_mult), "fanfare": (96000, 0, _fx_fanfare),
}
