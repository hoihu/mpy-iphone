# MAGNETAR's music and sounds (soundtrack.py plays them; how they are made:
# sdk/music.py). Three tracks in step, in D minor, 110 beats a minute, so that
# one can fade into another at any moment: "station", hardly more than the hum
# of a hull; "fight", when machines come; "atlas", the reactor's keeper.
from music import bell, burst, fm, glide, hz, kick, noise, note, punch, snare, sweep, voice

S16 = 6545
# a bar each: root, then the chord over it
BARS = ((38, (50, 57, 62, 65)), (38, (50, 57, 62, 65)), (34, (50, 58, 62, 65)), (34, (50, 58, 62, 65)),
        (36, (48, 55, 60, 67)), (36, (48, 55, 60, 64)), (33, (49, 57, 61, 64)), (33, (49, 57, 61, 67)))
RIFF = (0, 0, 12, 0, 0, 10, 0, 12, 0, 0, 12, 0, 15, 12, 10, 7)


def _bed(master, n, s16, loud):
    bar = 16 * s16
    for b in range(0, 8, 2):
        root, ch = BARS[b]
        t = b * bar
        for m, a in ((root, 900), (root + 7, 420), (root + 12, 420)):
            inc = note(m)
            voice(master, n, t, 2 * bar - 12000, inc, inc >> 9, 0, a * loud >> 12, 16000, 26000, 0, 150, 220, 0)
        for m in ch[1:]:
            inc = note(m + 12)
            voice(master, n, t + 4000, 2 * bar - 20000, inc, inc >> 8, 1, 330 * loud >> 12, 24000, 26000, 0, 900, 700, 3)


def _station(master, fx, n, s16, tell):
    bar = 16 * s16
    _bed(master, n, s16, 4096)
    tell()
    seed = burst(master, n, 0, n, 420, 200, 0, 90, 90, 0x51A7)          # air in the pipes
    for b in range(8):
        root, ch = BARS[b]
        t = b * bar
        # a pulse, as of something very large and far away
        for k in (0, 3):
            sweep(master, n, t + k * s16, 15000, hz(74), glide(.6, 15000), 3, 1500 if k == 0 else 900, 260, 9)
        for k, i in ((6, 1), (10, 3), (13, 2)) if b % 2 else ((4, 2), (11, 1)):
            bell(fx, n, t + k * s16, ch[i] + 24, 520, 9000, 5)
        if b % 4 == 3:                                                    # the hull groans
            sweep(fx, n, t + 5 * s16, 42000, hz(92), glide(.72, 42000), 0, 330, 14000, 11)
            seed = burst(fx, n, t + 9 * s16, 16000, 700, 4000, 8, 900, 260, seed)
        tell()
    return 6, 2100, 2600


def _drums(master, n, t, s16, b, seed, hard):
    for k in ((0, 6, 8, 14) if b % 2 else (0, 4, 8, 12)) if not hard else (0, 3, 4, 8, 11, 12):
        seed = punch(master, n, t + k * s16, 2500 if k % 8 == 0 else 2000, seed)
        kick(master, n, t + k * s16, 1500, hz(150), hz(46))
    for k in (4, 12):
        seed = snare(master, n, t + k * s16, 1700 + 300 * hard, seed, 8000)
        inc = hz(415)                                                      # ... on an iron plate
        fm(master, n, t + k * s16, 7000, inc, inc * 141 // 100, 2600, 8, 620, 20, 3000, 8)
    for k in range(16):
        seed = noise(master, n, t + k * s16, 3000 if k % 4 == 2 else 1100, 900 if k % 4 == 2 else 420, 7 if k % 4 == 2 else 5, 1, seed)
    if b % 4 == 3:
        for k in range(10, 16):
            seed = snare(master, n, t + k * s16, 500 + 170 * (k - 9), seed, 3600)
    return seed


def _fight(master, fx, n, s16, tell):
    bar = 16 * s16
    _bed(master, n, s16, 2200)
    tell()
    seed = 0x2F00D
    for b in range(8):
        root, ch = BARS[b]
        t = b * bar
        for k in range(16):
            inc = note(root + RIFF[k])
            voice(master, n, t + k * s16, 3300, inc, inc >> 8, 0, 1900 if k % 4 == 0 else 1450, 60, 1300, 8, 180, 2500 + 500 * (k % 3), 0)
        for k in range(16):
            inc = note(ch[(k * 3 + b) % 4] + 12)
            voice(fx, n, t + k * s16, 2200, inc, inc >> 7, 0, 470 if k % 4 else 640, 60, 4200, 8, 500, 2600, 0)
        tell()
        seed = _drums(master, n, t, s16, b, seed, 0)
        tell()
    for m, at, ln in ((74, 0, 10), (77, 10, 6), (76, 16, 12), (72, 28, 4), (74, 32, 14), (70, 46, 2), (69, 48, 16),
                      (72, 64, 8), (76, 72, 8), (79, 80, 12), (76, 92, 4), (81, 96, 10), (79, 106, 6), (76, 112, 8), (73, 120, 8)):
        inc = note(m)
        voice(fx, n, at * s16, ln * s16 - 1800, inc, inc >> 8, 0, 560, 1800, 7000, 0, 1100, 900, 5)
    return 3, 1500, 2100


def _atlas(master, fx, n, s16, tell):
    bar = 16 * s16
    seed = 0xA71A5
    for b in range(8):
        root, ch = BARS[b]
        t = b * bar
        for k in range(16):
            r = root - (0 if k % 8 < 6 else -1)
            inc = note(r + (12 if k in (3, 11) else 0))
            voice(master, n, t + k * s16, 3000, inc, inc >> 7, 0, 2100 if k % 2 == 0 else 1500, 50, 1000, 8, 240, 3100, 0)
        for k in (0, 3, 6, 8, 11, 14):                                     # great brass, or a ship's horn
            for m in (ch[0], ch[1], ch[2] + (1 if b % 4 == 3 and k > 7 else 0)):
                inc = note(m)
                voice(master, n, t + k * s16, 4200 if k else 8000, inc, inc >> 7, 0, 760, 120, 3000, 10, 420, 2400, 0)
        tell()
        seed = _drums(master, n, t, s16, b, seed, 1)
        if b % 2 == 0:
            sweep(fx, n, t, 26000, hz(58), glide(.8, 26000), 0, 1500, 600, 10)
        for k in range(0, 16, 2):
            bell(fx, n, t + k * s16, ch[(k // 2 * 3) % 4] + 24, 620, 3000, 5)
        tell()
    for m, at, ln in ((86, 0, 12), (85, 12, 4), (86, 16, 16), (82, 32, 14), (81, 46, 2), (82, 48, 16), (84, 64, 12), (83, 76, 4), (84, 80, 16), (85, 96, 16), (88, 112, 16)):
        inc = note(m)
        voice(fx, n, at * s16, ln * s16 - 1500, inc, inc >> 8, 0, 460, 2500, 7000, 0, 1500, 900, 7)
    return 3, 1300, 2000


# --- your gun and your magnet

def _fx_shot(bus, n):                   # a rail: a crack, a whine that falls, a thud in the hand
    s = noise(bus, n, 0, 1300, 4000, 5, 1, 5)
    s = burst(bus, n, 0, 6000, 4200, 12, 7, 3900, 900, s)
    sweep(bus, n, 0, n, hz(2300), glide(.14, 5000), 0, 1900, 12, 7)
    sweep(bus, n, 0, 6000, hz(480), glide(.30, 5000), 3, 2100, 16, 7)


def _fx_mag(bus, n):                    # the coils wake
    sweep(bus, n, 0, n, hz(90), glide(4.2, n), 0, 1700, 3000, 11)
    sweep(bus, n, 0, n, hz(181), glide(4.1, n), 2, 700, 3000, 11)
    burst(bus, n, 0, n, 1500, 5000, 9, 400, 3000, 7)


def _fx_hum(bus, n):                    # a loop: the field
    for f, a in ((100, 1500), (150, 1200), (200, 1200), (300, 1000), (450, 700), (900, 260)):
        k = round(f * n / 48000) * 48000 / n                                # whole waves, so that it goes round
        sweep(bus, n, 0, n + 256, hz(k), 0, 0 if f < 160 else 2, a, 256, 0)      # the end fades into the beginning
    burst(bus, n, 0, n + 256, 500, 256, 0, 1800, 1800, 9)


def _fx_catch(bus, n):                  # iron on iron, held
    for f, a in ((980, 2600), (1530, 1500), (2470, 900)):
        inc = hz(f)
        fm(bus, n, 0, n - 1500, inc, inc * 27 // 10, 1500, 8, a, 14, 1400, 8)
    noise(bus, n, 0, 500, 2600, 4, 0, 11)
    sweep(bus, n, 0, 6000, hz(160), glide(2.0, 6000), 3, 1700, 60, 8)


def _fx_throw(bus, n):                  # all of it at once
    s = burst(bus, n, 0, 26000, 3800, 60, 9, 3400, 260, 13)
    sweep(bus, n, 0, 22000, hz(420), glide(.12, 20000), 0, 2400, 40, 9)
    sweep(bus, n, 0, n, hz(120), glide(.35, 20000), 3, 4000, 30, 9)
    for i in range(6):
        inc = hz(700 + i * 310)
        fm(bus, n, i * 700, 4000, inc, inc * 27 // 10, 1800, 8, 700, 20, 2000, 8)
    burst(bus, n, 3000, n - 3000, 1500, 4000, 10, 2600, 400, s)


def _fx_empty(bus, n):
    sweep(bus, n, 0, n, hz(300), glide(.55, n), 2, 1500, 60, 9)


def _fx_rip(bus, n):                    # bolts shear, plate screams
    s = noise(bus, n, 0, 2400, 3600, 6, 0, 17)
    for i, f in enumerate((640, 910, 1270, 1740)):
        inc = hz(f)
        fm(bus, n, i * 400, 26000, inc, inc * 141 // 100, 4200, 11, 1300, 60, 6000, 10)
    sweep(bus, n, 0, 20000, hz(1100), glide(.4, 20000), 0, 1500, 900, 10)
    for i in range(5):
        s = noise(bus, n, 1500 + i * 2300, 900, 2600, 5, 0, s)
    burst(bus, n, 0, 24000, 2600, 60, 10, 2600, 300, s)


# --- what is hit

def _fx_ping(bus, n):                   # off the armour
    inc = hz(2650)
    fm(bus, n, 0, n - 800, inc, inc * 31 // 10, 1500, 8, 2200, 10, 800, 8)
    noise(bus, n, 0, 260, 2600, 3, 1, 21)
    sweep(bus, n, 300, n - 300, hz(3400), glide(.5, n), 3, 700, 200, 8)


def _fx_clang(bus, n):                  # wreckage lands
    for f, a in ((310, 2400), (523, 1700), (877, 1200), (1490, 700)):
        inc = hz(f)
        fm(bus, n, 0, n - 3000, inc, inc * 141 // 100, 2200, 9, a, 16, 2600, 9)
    noise(bus, n, 0, 700, 3000, 4, 0, 23)


def _fx_crunch(bus, n):                 # a thrown thing goes home
    s = burst(bus, n, 0, 12000, 3800, 14, 7, 3400, 260, 25)
    for i, f in enumerate((210, 370, 590)):
        inc = hz(f)
        fm(bus, n, i * 260, 12000, inc, inc * 161 // 100, 5200, 9, 2000, 16, 2600, 9)
    noise(bus, n, 1600, 2600, 1900, 6, 1, s)
    sweep(bus, n, 0, 9000, hz(150), glide(.4, 8000), 3, 3600, 16, 8)


def _fx_debris(bus, n):                 # a chip off the wall
    noise(bus, n, 0, 1100, 2600, 5, 0, 27)
    sweep(bus, n, 0, 1300, hz(1900), glide(.4, 1300), 3, 1200, 10, 5)


def _fx_blast(bus, n):                  # a fireball: the crack, the body, the long tail, bits that fall
    s = noise(bus, n, 0, 1600, 4000, 5, 0, 31)
    s = burst(bus, n, 0, n, 4600, 40, 11, 3300, 330, s)
    s = burst(bus, n, 600, 30000, 2600, 500, 10, 1500, 200, s)
    sweep(bus, n, 0, 26000, hz(560), glide(.16, 22000), 3, 2700, 30, 9)
    for at in (15000, 19500, 26000, 31000):
        s = noise(bus, n, at, 1700, 620, 6, 1, s)


def _fx_bigblast(bus, n):
    s = noise(bus, n, 0, 2600, 4000, 6, 0, 33)
    s = burst(bus, n, 0, n, 4800, 60, 12, 3000, 240, s)
    s = burst(bus, n, 5000, n - 5000, 2900, 6000, 12, 1100, 190, s)
    sweep(bus, n, 0, 52000, hz(470), glide(.12, 46000), 3, 2900, 40, 10)
    sweep(bus, n, 900, 40000, hz(71), glide(.4, 40000), 0, 1500, 600, 11)
    for i in range(9):
        s = noise(bus, n, 20000 + i * 4300 + (i * i * 613) % 2100, 1900, 720 - i * 50, 6, 1, s)


def _fx_glass(bus, n):
    s = noise(bus, n, 0, 1500, 3400, 5, 1, 35)
    for i in range(16):
        inc = hz(2100 + (i * 977) % 3700)
        fm(bus, n, (i * i * 173) % (n - 9000), 5200, inc, inc * 27 // 10, 1300, 8, 1250 - i * 40, 12, 2400, 8)
    burst(bus, n, 0, 12000, 2300, 20, 8, 3900, 1700, s)


def _fx_lamp(bus, n):                   # a lamp dies: a bang, the choke's last hum
    s = noise(bus, n, 0, 1500, 3800, 5, 0, 37)
    for i in range(7):
        s = noise(bus, n, 1500 + i * 1900 + (i * 733) % 900, 500, 2200 - i * 230, 4, 1, s)
    sweep(bus, n, 0, n, hz(100), glide(.5, n), 2, 1400, 60, 10)
    inc = hz(3100)
    fm(bus, n, 0, 9000, inc, inc * 27 // 10, 1600, 8, 1300, 10, 2600, 8)


def _fx_vent(bus, n):                   # the air goes, all of it
    s = burst(bus, n, 0, n, 4600, 2500, 0, 3000, 420, 39)
    s = burst(bus, n, 0, n, 2200, 9000, 12, 500, 180, s)
    sweep(bus, n, 0, n, hz(880), glide(.3, n), 3, 500, 9000, 12)
    sweep(bus, n, 0, 30000, hz(70), glide(.6, 30000), 3, 3000, 90, 11)


# --- the machines

def _fx_shell(bus, n):                  # one of theirs leaves the barrel
    s = burst(bus, n, 0, 8000, 3400, 20, 7, 2400, 320, 41)
    sweep(bus, n, 0, 9000, hz(520), glide(.22, 8000), 0, 1900, 16, 8)
    sweep(bus, n, 0, 7000, hz(170), glide(.5, 7000), 3, 2700, 16, 7)
    noise(bus, n, 0, 500, 1700, 4, 1, s)


def _fx_charge(bus, n):                 # about to fire
    sweep(bus, n, 0, n, hz(240), glide(3.6, n), 0, 1300, n * 3 // 4, 0)
    sweep(bus, n, 0, n, hz(243), glide(3.6, n), 2, 700, n * 3 // 4, 0)


def _fx_arrive(bus, n):                 # down a bolt of lightning
    s = noise(bus, n, 0, 2400, 3800, 6, 1, 43)
    for i in range(8):
        s = noise(bus, n, 1200 + i * 1100 + (i * 379) % 700, 700, 2300 - i * 200, 4, 1, s)
    sweep(bus, n, 0, 18000, hz(2100), glide(.05, 16000), 0, 1500, 16, 9)
    sweep(bus, n, 0, n, hz(110), glide(.5, n), 2, 1500, 300, 10)


def _fx_found(bus, n):                  # it has seen you
    for i, f in enumerate((620, 830)):
        sweep(bus, n, i * 3600, 3200, hz(f), 0, 2, 1700, 40, 9)


def _fx_beep(bus, n):
    sweep(bus, n, 0, n, hz(1250), 0, 3, 2600, 40, 7)
    sweep(bus, n, 0, n, hz(2510), 0, 3, 700, 40, 6)


def _fx_tread(bus, n):                  # an iron foot
    sweep(bus, n, 0, 5000, hz(300), glide(.40, 5000), 3, 2300, 20, 7)
    inc = hz(420)
    fm(bus, n, 0, 5000, inc, inc * 141 // 100, 2200, 7, 1300, 16, 1500, 7)
    noise(bus, n, 0, 700, 1500, 4, 0, 45)


def _fx_ray(bus, n):                    # a loop: the keeper's beam
    for f, w, a in ((82, 0, 2600), (123, 2, 1200), (330, 0, 900), (660, 2, 420)):
        k = round(f * n / 48000) * 48000 / n
        sweep(bus, n, 0, n + 256, hz(k), 0, w, a, 256, 0)
    s = 47
    for i in range(12):
        s = burst(bus, n, i * n // 12, n // 6, 1500, n // 14, 0, 2600, 1500, s)


# --- the star, the station

def _fx_warn(bus, n):                   # it comes
    for i in range(3):
        sweep(bus, n, i * 12000, 10000, hz(392), glide(1.26, 10000), 2, 1300, 500, 11)
        sweep(bus, n, i * 12000, 10000, hz(196), glide(1.26, 10000), 0, 1300, 500, 11)


def _fx_surge(bus, n):                  # the pulse goes through everything
    sweep(bus, n, 0, n, hz(72), glide(3.2, n), 0, 1900, 26000, 13)
    sweep(bus, n, 0, 60000, hz(330), glide(.2, 60000), 3, 2400, 60, 11)
    s = burst(bus, n, 0, n, 3000, 18000, 13, 300, 2600, 49)
    for i, m in enumerate((50, 57, 62, 69, 74)):
        inc = note(m)
        voice(bus, n, i * 1500, 60000, inc, inc >> 7, 0, 620, 9000, 40000, 0, 500, 1500, 5)
    for i in range(14):
        s = noise(bus, n, 3000 + i * 5100 + (i * 911) % 3000, 900, 1500, 5, 1, s)


def _fx_alarm(bus, n):
    for i in range(4):
        sweep(bus, n, i * 15000, 7200, hz(466), 0, 2, 1500, 200, 0)
        sweep(bus, n, i * 15000 + 7500, 7200, hz(349), 0, 2, 1500, 200, 0)


def _fx_slow(bus, n):                   # time runs thick
    sweep(bus, n, 0, n, hz(520), glide(.12, n), 3, 2600, 200, 12)
    sweep(bus, n, 0, n, hz(260), glide(.12, n), 0, 1400, 200, 12)
    burst(bus, n, 0, n, 2200, 300, 11, 2600, 120, 51)


def _fx_door(bus, n):
    s = burst(bus, n, 0, n, 1900, 3000, 11, 1500, 500, 53)
    sweep(bus, n, 0, n - 5000, hz(74), glide(1.5, n), 0, 1700, 2500, 0)
    sweep(bus, n, n - 7000, 6500, hz(120), glide(.5, 6000), 3, 3400, 20, 7)
    noise(bus, n, n - 7000, 1300, 2200, 5, 0, s)


def _fx_lock(bus, n):
    for at in (0, 5200):
        sweep(bus, n, at, 6000, hz(105), glide(.5, 6000), 3, 3600, 16, 7)
        inc = hz(260)
        fm(bus, n, at, 7000, inc, inc * 141 // 100, 2600, 8, 1800, 16, 2000, 8)


# --- you

def _fx_dash(bus, n):
    burst(bus, n, 0, n, 3600, 900, 8, 900, 3200, 55)
    sweep(bus, n, 0, 7000, hz(150), glide(2.2, 7000), 3, 1700, 200, 7)


def _fx_step(bus, n):                   # a boot on plate
    sweep(bus, n, 0, 2600, hz(330), glide(.45, 2600), 3, 1700, 16, 6)
    inc = hz(610)
    fm(bus, n, 0, 3000, inc, inc * 141 // 100, 1500, 6, 1000, 14, 900, 7)
    burst(bus, n, 1900, 2600, 900, 200, 7, 2200, 900, 57)


def _fx_hurt(bus, n):
    s = burst(bus, n, 0, 8000, 3800, 14, 7, 3200, 600, 59)
    sweep(bus, n, 0, 10000, hz(360), glide(.35, 9000), 3, 2600, 16, 8)
    inc = hz(480)
    fm(bus, n, 0, 6000, inc, inc * 161 // 100, 3200, 8, 1100, 14, 2000, 8)
    noise(bus, n, 2500, 5000, 700, 7, 1, s)


def _fx_down(bus, n):                   # systems off, one by one
    sweep(bus, n, 0, n, hz(330), glide(.10, n), 0, 1900, 200, 13)
    sweep(bus, n, 0, n, hz(166), glide(.10, n), 2, 900, 200, 13)
    burst(bus, n, 0, n, 2800, 200, 12, 1100, 60, 61)
    for i in range(5):
        sweep(bus, n, 9000 + i * 11000, 3600, hz(740 - i * 110), 0, 2, 900, 60, 9)


def _fx_heal(bus, n):
    for i, m in enumerate((62, 69, 74, 81)):
        bell(bus, n, i * 2600, m, 1900, 9000, 4)
    burst(bus, n, 0, n, 700, n // 2, 0, 600, 3000, 63)


def _fx_combo(bus, n):
    bell(bus, n, 0, 81, 2200, 5000, 5)
    bell(bus, n, 1700, 88, 2400, n - 4600, 5)


def _fx_ui(bus, n):
    sweep(bus, n, 0, n, hz(760), glide(1.3, n), 3, 2600, 30, 6)
    noise(bus, n, 0, 260, 1000, 3, 1, 65)


# name: (a sixteenth in samples, bars, the peak to aim for, its version (a new
# number renders it anew), the tracks loaded along with it, its function)
_ALL = ("station", "fight", "atlas")
TRACKS = {
    "station": (S16, 8, 15000, 1, _ALL, _station),
    "fight": (S16, 8, 19000, 1, _ALL, _fight),
    "atlas": (S16, 8, 20000, 1, _ALL, _atlas),
}

# name: (samples long, loops, its function)
SOUNDS = {
    "shot": (9000, 0, _fx_shot), "mag": (14000, 0, _fx_mag), "hum": (24000, 1, _fx_hum), "catch": (11000, 0, _fx_catch), "throw": (34000, 0, _fx_throw),
    "empty": (7000, 0, _fx_empty), "rip": (36000, 0, _fx_rip), "ping": (9000, 0, _fx_ping), "clang": (18000, 0, _fx_clang), "crunch": (18000, 0, _fx_crunch),
    "chip": (1500, 0, _fx_debris), "blast": (46000, 0, _fx_blast), "bigblast": (88000, 0, _fx_bigblast), "glass": (26000, 0, _fx_glass), "lamp": (22000, 0, _fx_lamp),
    "vent": (200000, 0, _fx_vent), "shell": (10000, 0, _fx_shell), "charge": (24000, 0, _fx_charge), "arrive": (24000, 0, _fx_arrive), "found": (8000, 0, _fx_found),
    "beep": (4200, 0, _fx_beep), "tread": (7000, 0, _fx_tread), "ray": (24000, 1, _fx_ray), "warn": (36000, 0, _fx_warn), "surge": (110000, 0, _fx_surge),
    "alarm": (62000, 0, _fx_alarm), "slow": (44000, 0, _fx_slow), "door": (36000, 0, _fx_door), "lock": (14000, 0, _fx_lock), "dash": (13000, 0, _fx_dash),
    "step": (5200, 0, _fx_step), "hurt": (14000, 0, _fx_hurt), "down": (72000, 0, _fx_down), "heal": (26000, 0, _fx_heal), "combo": (13000, 0, _fx_combo),
    "ui": (2600, 0, _fx_ui),
}
