# BRAMBLE DEEP's music and sounds (soundtrack.py plays them; how they are made:
# sdk/music.py). Eight loops of eight bars, one a level, each with its own
# chords, tune, tempo and band (SONGS); the further down, the warmer. Each has
# a glad version as well ("deep1.up"), in step with it: after a find the music
# fades over to that one for a while, and back.
from music import bell, burst, fm, glide, hz, kick, noise, note, punch, sweep, voice

# chords: four of two bars each, (the bass's note, the chord's).
# tune: (note, the sixteenth it starts on, sixteenths long), 128 to the loop.
# lead: what plays the tune; arp: which of the chord's notes on the eighths.
SONGS = {
    "deep1": dict(  # THE OLD WOOD: a morning's walk; G
        s16=7200, chords=((43, 59, 62, 67), (40, 59, 64, 67), (36, 60, 64, 67), (38, 57, 62, 66)),
        arp=(0, 2, 1, 2, 3, 2, 1, 2), arpv="pluck", lead="flute", bass=(0, 8), drums=2,
        tune=((74, 0, 4), (79, 4, 4), (78, 8, 2), (79, 10, 2), (81, 12, 4), (83, 16, 8), (79, 26, 4), (76, 32, 4),
              (79, 36, 4), (83, 40, 6), (81, 46, 2), (79, 48, 8), (76, 58, 4), (72, 64, 4), (76, 68, 4), (79, 72, 6),
              (81, 78, 2), (79, 80, 4), (76, 84, 8), (78, 96, 4), (74, 100, 4), (81, 104, 6), (79, 110, 2),
              (78, 112, 10))),
    "deep3": dict(  # MUSHROOM HOLLOWS: plump and bouncing; F
        s16=6900, chords=((41, 60, 65, 69), (38, 57, 62, 65), (34, 58, 62, 65), (36, 58, 60, 64)),
        arp=(0, 1, 2, 1, 3, 1, 2, 1), arpv="wood", lead="wood", bass=(0, 3, 8, 11), drums=1,
        tune=((77, 0, 2), (81, 3, 2), (84, 6, 4), (81, 12, 2), (79, 14, 2), (77, 16, 4), (72, 24, 3), (74, 27, 3),
              (74, 32, 2), (77, 35, 2), (81, 38, 4), (77, 44, 2), (76, 46, 2), (74, 48, 8),
              (70, 64, 2), (74, 67, 2), (77, 70, 4), (82, 76, 4), (81, 80, 4), (77, 86, 6),
              (76, 96, 2), (79, 99, 2), (82, 102, 4), (79, 108, 4), (77, 112, 2), (76, 114, 2), (72, 116, 8))),
    "deep4": dict(  # THE STILL LAKE: hardly moving; G
        s16=10000, chords=((43, 59, 62, 66), (40, 59, 62, 67), (36, 60, 64, 67), (38, 57, 62, 64)),
        arp=(0, None, 2, None, 3, None, 1, None), arpv="piano", lead="bell", bass=(0,), drums=0,
        tune=((78, 0, 6), (74, 10, 6), (79, 20, 10), (76, 32, 6), (71, 42, 6), (74, 52, 10), (79, 64, 6), (76, 72, 6),
              (72, 80, 12), (81, 96, 6), (78, 104, 6), (76, 112, 12))),
    "deep2": dict(  # BRAMBLE MINE: picks and wheels; A minor
        s16=6300, chords=((33, 57, 60, 64), (33, 57, 62, 65), (29, 57, 60, 65), (28, 56, 59, 64)),
        arp=(0, 2, 0, 3, 0, 2, 1, 3), arpv="pluck", lead="reed", bass=(0, 2, 4, 8, 10, 12), drums=3,
        tune=((69, 0, 3), (72, 4, 3), (76, 8, 6), (74, 16, 3), (72, 20, 3), (71, 24, 6), (74, 32, 3), (77, 36, 3),
              (81, 40, 6), (79, 48, 3), (77, 52, 3), (76, 56, 6), (77, 64, 6), (76, 72, 3), (72, 76, 3), (69, 80, 10),
              (68, 96, 3), (71, 100, 3), (76, 104, 6), (80, 112, 4), (76, 118, 8))),
    "deep5": dict(  # THE WINDWELL: open, rising; C, its fourth raised
        s16=7600, chords=((36, 59, 64, 67), (38, 57, 62, 66), (40, 59, 62, 67), (38, 57, 62, 66)),
        arp=(0, 1, 2, 3, 2, 1, 2, 3), arpv="pluck", lead="flute", bass=(0, 8), drums=2,
        tune=((76, 0, 8), (79, 8, 4), (83, 12, 8), (81, 22, 8), (78, 32, 8), (81, 40, 4), (86, 44, 10), (83, 56, 6),
              (79, 64, 8), (83, 72, 4), (88, 76, 10), (86, 88, 6), (81, 96, 8), (78, 104, 4), (74, 108, 6), (78, 116, 10))),
    "deep6": dict(  # EMBER HOLLOWS: drums; E, the dark way
        s16=6000, chords=((28, 59, 64, 67), (29, 57, 60, 65), (28, 59, 64, 67), (26, 57, 62, 65)),
        arp=(0, 0, 2, 0, 1, 0, 3, 2), arpv="pluck", lead="reed", bass=(0, 3, 6, 8, 11, 14), drums=4,
        tune=((76, 0, 6), (77, 6, 2), (76, 8, 4), (74, 12, 4), (71, 16, 8), (72, 32, 6), (74, 38, 2), (76, 40, 4),
              (77, 44, 4), (81, 48, 10), (79, 64, 4), (77, 68, 2), (76, 70, 6), (71, 80, 4), (74, 84, 8),
              (74, 96, 4), (77, 100, 4), (81, 104, 6), (77, 112, 4), (74, 116, 4), (76, 120, 8))),
    "deep7": dict(  # THE SUNKEN TOWN: bells under water; B minor
        s16=9200, chords=((35, 59, 62, 66), (31, 59, 62, 67), (38, 57, 62, 66), (30, 58, 61, 66)),
        arp=(0, 3, 2, 3, 1, 3, 2, 3), arpv="piano", lead="bell", bass=(0, 10), drums=0,
        tune=((78, 0, 6), (83, 8, 6), (81, 16, 4), (78, 20, 8), (74, 32, 6), (79, 40, 6), (78, 48, 10),
              (81, 64, 6), (86, 72, 6), (85, 80, 4), (81, 84, 8), (82, 96, 6), (78, 104, 6), (73, 112, 6), (78, 120, 8))),
    "deep8": dict(  # THE HEART: everyone; D
        s16=7800, chords=((38, 62, 66, 69), (35, 62, 66, 71), (31, 59, 62, 67), (33, 61, 64, 69)),
        arp=(0, 2, 3, 2, 1, 2, 3, 2), arpv="bell", lead="flute", bass=(0, 6, 8, 14), drums=2,
        tune=((74, 0, 6), (78, 6, 2), (81, 8, 8), (86, 18, 10), (85, 32, 4), (83, 36, 4), (78, 40, 8), (74, 52, 8),
              (79, 64, 6), (83, 70, 2), (86, 72, 8), (91, 82, 10), (88, 96, 4), (85, 100, 4), (81, 104, 8), (76, 114, 4),
              (73, 118, 8))),
}


def _play(bus, n, how, at, ln, m, amp):
    inc = note(m)
    if how == "bell":
        fm(bus, n, at, ln, inc, inc * 7 // 2, 1500, 9, amp, 60, 16000, 11)
    elif how == "wood":
        fm(bus, n, at, ln // 2, inc, inc * 4, 1300, 8, amp * 5 // 4, 30, 4000, 9)
    elif how == "piano":
        fm(bus, n, at, ln, inc, inc, 1400, 10, amp, 80, 14000, 11)
    elif how == "pluck":
        voice(bus, n, at, ln, inc, inc >> 9, 0, amp * 3 // 4, 60, 2400, 8, 300, 2200, 0)
    elif how == "reed":
        voice(bus, n, at, ln, inc, inc >> 10, 0, amp * 3 // 4, 900, 5000, 0, 700, 700, 4)
    else:                                   # a flute: triangles, breath, a slow shake
        voice(bus, n, at, ln, inc, inc >> 10, 1, amp, 1800, 7000, 0, 2400, 0, 4)


def _song(name, up=False):
    s = SONGS[name]

    def render(master, fx, n, s16, tell):
        bar = 16 * s16
        seed = 0x1234567 + len(name)
        for ci, (root, *notes) in enumerate(s["chords"]):
            t0 = ci * 2 * bar
            for m in notes:                 # the pad
                inc = note(m)
                voice(master, n, t0, 2 * bar - 16000, inc, inc >> 8, 0, 430, 22000, 30000, 0, 360, 240, 0)
            tell()
            for b in range(2):
                for k in s["bass"]:
                    m = root + (12 if root < 34 else 0) + (7 if k > 8 and b else 0)
                    inc = note(m)
                    voice(master, n, t0 + b * bar + k * s16, 3 * s16, inc, inc >> 9, 0, 1300, 160, 4000, 9, 200, 1000, 0)
                for k in range(8):
                    a = s["arp"][k]
                    if a is not None:
                        m = notes[a] if a < 3 else notes[0] + 12
                        _play(fx, n, s["arpv"], t0 + b * bar + 2 * k * s16, 2 * s16, m + 12, 640 if k % 4 else 820)
                tell()
        for m, at, ln in s["tune"]:
            _play(fx, n, s["lead"], at * s16, ln * s16 - 900, m, 1250)
            if up:                          # bells along with the tune, and a third voice
                _play(fx, n, "bell", at * s16, ln * s16, m + 12, 900)
                _play(fx, n, "flute", at * s16, ln * s16 - 900, m - 12, 700)
        tell()
        d = s["drums"]
        if up and d < 2:
            d = 1
        for b in range(8 if d else 0):
            t0 = b * bar
            for k in ((0, 8) if d < 4 else (0, 3, 6, 8, 11, 14)):
                seed = punch(master, n, t0 + k * s16, 1500 if k % 8 == 0 else 1000, seed)
            if d >= 3:
                for k in (4, 12):
                    seed = noise(master, n, t0 + k * s16, 5000, 1100, 8, 0, seed)
            if d == 3:                      # the works
                for k in range(0, 16, 2):
                    inc = note(100 if k % 4 else 95)
                    fm(master, n, t0 + k * s16, 500, inc, inc * 27 // 10, 1800, 7, 420, 10, 600, 7)
            for k in range(0 if d != 2 else 2, 16, 1 if d == 1 else 2 if d > 2 else 4):
                seed = noise(master, n, t0 + k * s16, 1300, 420 if k % 4 else 260, 6, 1, seed)
        tell()
        return 3, 1700, 2300
    return render


def _fx_jump(bus, n):
    sweep(bus, n, 0, n, hz(300), glide(2.1, n), 1, 2800, 60, 9)


def _fx_step(bus, n):
    burst(bus, n, 0, n, 3000, 20, 7, 1500, 300, 71)
    sweep(bus, n, 0, n, hz(190), glide(.6, n), 3, 2000, 20, 7)


def _fx_boing(bus, n):                  # off a round cap
    for k in range(5):
        sweep(bus, n, k * 2600, 3600, hz(230 + k * 60), glide(1.7, 3600), 1, 3000 - k * 480, 60, 9)


def _fx_splash(bus, n):
    burst(bus, n, 0, n, 3400, 300, 9, 3200, 500, 81)
    for k, f in enumerate((620, 840, 520, 980)):
        sweep(bus, n, 2500 + k * 2300, 2200, hz(f), glide(1.9, 2200), 3, 1200, 60, 8)


def _fx_crumble(bus, n):
    seed = 91
    for k in range(9):
        seed = burst(bus, n, k * 1900 + (k * 613) % 900, 2600, 2900 - k * 200, 20, 8, 1300 - k * 80, 200, seed)


def _fx_clank(bus, n):                  # iron on iron
    for at, f in ((0, 520), (2600, 700)):
        inc = hz(f)
        fm(bus, n, at, n - 4200, inc, inc * 141 // 100, 3000, 9, 2600, 15, 1500, 9)
    burst(bus, n, 0, 3000, 2600, 15, 7, 2600, 500, 101)


def _fx_wheels(bus, n):                 # a cart on its rails: it goes round
    seed = burst(bus, n, 0, n, 1200, 1, 0, 500, 500, 111)
    for k in range(4):
        seed = noise(bus, n, k * n // 4, 2200, 2600 if k % 2 == 0 else 1700, 7, 0, seed)


def _fx_pluck(bus, n):                  # a pod's stalk takes the weight
    inc = note(64)
    fm(bus, n, 0, n - 3000, inc, inc * 2, 1900, 9, 2800, 30, 3000, 10)
    inc = note(76)
    fm(bus, n, 2200, n - 5200, inc, inc * 2, 1500, 9, 2000, 30, 3000, 10)


def _fx_beacon(bus, n):                 # a lamp is lit
    for k, m in enumerate((74, 81, 86)):
        bell(bus, n, k * 3000, m, 2200, n - 3000 * k - 2600, 4)


def _fx_found(bus, n):                  # somebody is very glad
    for k, m in enumerate((74, 78, 81, 86, 81, 86, 90)):
        bell(bus, n, k * 3900, m, 2300, 6000 if k < 6 else 20000, 4)
    for k in range(4):
        sweep(bus, n, 1500 + k * 7800, 2600, hz(1200 + k * 180), glide(1.5, 2600), 1, 900, 60, 9)


def _fx_fall(bus, n):
    sweep(bus, n, 0, n, hz(700), glide(.22, n), 1, 2600, 60, 11)
    burst(bus, n, 0, 9000, 2600, 20, 9, 2800, 300, 121)


# name: (a sixteenth in samples, bars, the peak to aim for, its version (a new
# number renders it anew), the tracks loaded along with it, its function)
TRACKS = {}
for _n in SONGS:
    for _u in ("", ".up"):
        TRACKS[_n + _u] = (SONGS[_n]["s16"], 8, 21000, 1, (_n, _n + ".up"), _song(_n, bool(_u)))

# name: (samples long, loops, its function)
SOUNDS = {
    "jump": (8000, 0, _fx_jump), "step": (3000, 0, _fx_step), "boing": (16000, 0, _fx_boing),
    "splash": (20000, 0, _fx_splash), "crumble": (20000, 0, _fx_crumble), "clank": (14000, 0, _fx_clank),
    "wheels": (19200, 1, _fx_wheels), "pluck": (16000, 0, _fx_pluck), "beacon": (30000, 0, _fx_beacon),
    "found": (52000, 0, _fx_found), "fall": (28000, 0, _fx_fall),
}
