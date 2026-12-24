# PRISM BREAK's music and sounds (soundtrack.py plays them; how they are made:
# sdk/music.py). Tranquil: pads, an electric piano, bells; no drums. The first
# level has "prism", the others "prism.heart" and so on (PRISM_SONGS), each in
# its own key.
from music import bell, burst, fm, glide, hz, noise, note, sweep, voice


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
            inc = note(m)
            voice(master, n, t0, 2 * bar - 30000, inc, inc >> 8, 0, 560, 40000, 50000, 0, 330, 220, 0)
            # ... and its air: triangles an octave up, barely there
            inc = note(m + 12)
            voice(master, n, t0, 2 * bar - 30000, inc, inc >> 8, 1, 150, 60000, 50000, 0, 1200, 0, 0)
        tell()
        # the bass: one long soft note a bar, and its fifth before the change
        for k, m, ln in ((0, root, 12), (16, root, 9), (26, root + 7, 5)):
            inc = note(m)
            voice(master, n, t0 + k * s16, ln * s16, inc, inc >> 9, 0, 1000, 1500, 20000, 0, 170, 420, 0)
        for k in range(16):
            p = PRISM_PIANO[k % 8]
            if p is None or (ci == 3 and k == 14):
                continue
            inc = note(notes[p[0]])
            fm(fx, n, t0 + k * 4 * s16, 5 * s16, inc, inc, 1500, 11, 150 * p[1], 120, 20000, 12)
        tell()
    for m, at, ln in PRISM_BELLS:
        inc = note(m)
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
    inc = note(m)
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
    inc = note(m)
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
                inc = note(m + tr)
                voice(master, n, t0, hold, inc, inc >> 8, 0, pamp, 40000, 50000, 0, pcut, 220, pvib)
                inc = note(m + tr + 12)
                voice(master, n, t0, hold, inc, inc >> 8, 1, pamp * 150 // 560, 60000, 50000, 0, 1200, 0, 0)
            tell()
            root += tr
            if root < 40:
                root += 12
            for k, up, ln in s.get("bass", BASS_LONG):
                inc = note(root + up)
                voice(master, n, t0 + k * s16, ln * s16, inc, inc >> 9, 0, 1000 if ln < 20 else 650, 1500, 20000,
                      0, 170, 420, 0)
            for k, i, vel in piano:
                inc = note(notes[i % 4] + 12 * (i // 4) + tr)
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
            inc = note(m + tr)
            fm(fx, n, at * s16, s16, inc, inc, 600, 9, 300, 80, 12000, 10)
        tell()
        seed = 0x5EED1234
        for k, amp in s.get("tick", ()):
            for at in range(k * s16, n, 16 * s16):
                seed = noise(master, n, at, 1600, amp, 6, 1, seed)
        return s.get("echo", (3, 2050, 2900))
    return fn


def _fx_chime(bus, n):                  # a brick goes: a bell on D, played up the scale
    bell(bus, n, 0, 74, 3000, n - 2600)
    fm(bus, n, 0, 3000, note(98), note(98), 500, 8, 700, 40, 1500, 9)


def _fx_pad(bus, n):                    # the ball on the paddle: a soft low D
    inc = note(62)
    fm(bus, n, 0, n - 2200, inc, inc, 1900, 9, 3000, 40, 2000, 10)
    noise(bus, n, 0, 400, 500, 4, 0, 5)


def _fx_wall(bus, n):                   # ... on a wall
    sweep(bus, n, 0, n, note(81), 0, 1, 2400, 30, 7)


def _fx_pip(bus, n):                    # the paddle's lasers
    sweep(bus, n, 0, n, hz(2400), glide(0.4, n), 3, 2600, 30, 8)


# PRISM BREAK's bricks ring differently from level to level. Like the chime,
# these sound a D, and the game plays them up the scale.
def _fx_glass(bus, n):                  # a brick of glass
    inc = note(74)
    fm(bus, n, 0, n - 2600, inc, inc * 2, 800, 9, 2800, 30, 2500, 10)
    fm(bus, n, 0, 3000, inc * 4, inc * 4, 300, 8, 900, 30, 2000, 9)


def _fx_marimba(bus, n):                # ... of wood
    inc = note(74)
    fm(bus, n, 0, n - 2000, inc, inc * 4, 1300, 7, 3000, 20, 1800, 9)
    fm(bus, n, 0, n - 2000, inc // 2, inc // 2, 300, 8, 1100, 20, 1800, 9)
    noise(bus, n, 0, 300, 600, 4, 0, 7)


def _fx_pluck(bus, n):                  # a string
    inc = note(74)
    voice(bus, n, 0, n - 4000, inc, inc >> 8, 0, 3000, 40, 3500, 8, 600, 3000, 0)


def _fx_vibe(bus, n):                   # a vibraphone's bar
    inc = note(74)
    fm(bus, n, 0, n - 3000, inc, inc * 4, 600, 9, 3000, 60, 2800, 11)
    fm(bus, n, 0, n - 3000, inc, inc, 300, 9, 1200, 60, 2800, 11)


def _fx_musicbox(bus, n):               # a music box's tooth
    inc = note(74)
    fm(bus, n, 0, n - 2500, inc, inc * 3, 1200, 8, 2800, 20, 2000, 10)
    fm(bus, n, 0, 3000, inc * 4, inc * 4, 300, 8, 700, 20, 1200, 9)


def _fx_blip(bus, n):                   # a square wave, as invaders sound
    sweep(bus, n, 0, n, note(74), 0, 2, 2400, 30, 7)
    sweep(bus, n, 0, n // 2, note(86), 0, 2, 900, 30, 6)


def _fx_drop(bus, n):                   # a drop of water: up to the note, then it rings
    sweep(bus, n, 0, 1800, note(62), glide(2.0, 1800), 3, 2800, 60, 0)
    sweep(bus, n, 1600, n - 1600, note(74), 0, 3, 3000, 200, 8)


# ... and what else happens there
def _fx_crack(bus, n):                  # a tough brick cracks
    burst(bus, n, 0, n, 3000, 20, 8, 3600, 500, 17)
    inc = hz(180)
    fm(bus, n, 0, 3000, inc, inc * 141 // 100, 2500, 8, 2600, 20, 2000, 8)


def _fx_bumper(bus, n):                 # the ball off a bumper
    sweep(bus, n, 0, n, note(62), glide(1.5, n), 3, 3000, 20, 9)
    bell(bus, n, 0, 86, 1300, n - 2600)
    noise(bus, n, 0, 400, 1200, 4, 0, 9)


def _fx_portal(bus, n):                 # through the wormhole
    sweep(bus, n, 0, n, hz(180), glide(9.0, n), 3, 2600, n // 3, 10)
    sweep(bus, n, 0, n, hz(271), glide(9.0, n), 1, 1500, n // 3, 10)
    burst(bus, n, 0, n, 1200, n // 2, 9, 300, 3600, 33)


def _fx_shield(bus, n):                 # the floor of light catches the ball: a gong
    inc = note(50)
    fm(bus, n, 0, n - 6000, inc, inc * 141 // 100, 3000, 11, 3000, 30, 6000, 12)
    inc = note(62)
    fm(bus, n, 0, n - 6000, inc, inc, 800, 10, 1500, 30, 6000, 12)
    burst(bus, n, 0, 8000, 1800, 20, 9, 3800, 600, 43)


def _fx_bad(bus, n):                    # a capsule better left alone
    sweep(bus, n, 0, n, hz(330), glide(0.55, n), 2, 2000, 30, 10)
    sweep(bus, n, 0, n, hz(349), glide(0.55, n), 0, 1600, 30, 10)


# name: (a sixteenth in samples, bars, the peak to aim for, its version (a new
# number renders it anew), the tracks loaded along with it, its function)
TRACKS = {
    "prism": (10000, 8, 21000, 1, ("prism",), _prism),  # 72, 27 s
}
# the levels after the first, each loaded on its own when its level begins
for _n in PRISM_SONGS:
    _s = PRISM_SONGS[_n]
    TRACKS["prism." + _n] = (_s["s16"], _s.get("bars", 8), 21000, 1, ("prism." + _n,), _song(_n))

# name: (samples long, loops, its function)
SOUNDS = {
    "chime": (22000, 0, _fx_chime), "pad": (9000, 0, _fx_pad), "wall": (3000, 0, _fx_wall),
    "pip": (2600, 0, _fx_pip), "glass": (20000, 0, _fx_glass), "marimba": (14000, 0, _fx_marimba),
    "pluck": (16000, 0, _fx_pluck), "vibe": (26000, 0, _fx_vibe), "musicbox": (16000, 0, _fx_musicbox),
    "blip": (5000, 0, _fx_blip), "drop": (9000, 0, _fx_drop), "crack": (7000, 0, _fx_crack),
    "bumper": (9000, 0, _fx_bumper), "portal": (14000, 0, _fx_portal), "shield": (30000, 0, _fx_shield),
    "bad": (14000, 0, _fx_bad),
}
