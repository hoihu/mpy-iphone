# Checks system/motion.py, system/posture.py and pmu.adc() against a made-up /sys and /dev
# (tools/test-motion.sh). The numbers are the apple-oscar driver's: 1/65536 g,
# degree/s and microtesla per count, and the iPhone 6's mounting matrices.
import math
import os
import struct
import sys

import motion
import pmu

T = sys.argv[1]
motion.IIO_DIR = pmu.IIO_DIR = T + "/sys"
motion.DEV_DIR = T + "/dev"
bad = 0


def check(what, got, want):
    global bad
    if isinstance(want, tuple) and got is not None:
        ok = len(got) == len(want) and all(abs(g - w) < 1e-3 for g, w in zip(got, want))
    else:
        ok = got == want
    print("ok  " if ok else "FAIL", what, "" if ok else "got %r, want %r" % (got, want))
    bad += not ok


def put(path, text):
    with open(path, "w") as f:
        f.write(str(text) + "\n")


def get(path):
    with open(path) as f:
        return f.read().strip()


def raw(dev, prefix, xyz, one=65536):
    for ch, v in zip("xyz", xyz):
        put("%s/sys/%s/%s_%s_raw" % (T, dev, prefix, ch), int(v * one))


def make(dev, name, prefix, scale, matrix):
    d = T + "/sys/" + dev
    os.system("mkdir -p %s/buffer0 %s/dev && mkfifo %s/dev/%s" % (d, T, T, dev))
    put(d + "/name", name)
    put(d + "/%s_scale" % prefix, scale)
    put(d + "/sampling_frequency", "50.000000000")
    put(d + "/buffer0/enable", 1)               # as a crashed program leaves it
    if matrix:
        put(d + "/in_mount_matrix", matrix)
    raw(dev, prefix, (0, 0, 0))


def raises(fn):
    try:
        fn()
    except Exception as e:
        return type(e)


# no sensors: an old kernel, or the simulator
check("accel without the sensor", motion.accel(), None)
check("tilt without the sensor", motion.tilt(), None)
check("side_up without the sensor", motion.side_up(), None)
check("Stream without the sensor", raises(motion.Stream), OSError)

# device0 is the PMU's ADC, as on the phone
d0 = T + "/sys/iio:device0"
os.system("mkdir -p " + d0)
put(d0 + "/name", "apple-d2186-adc")
put(d0 + "/in_voltage4_raw", 1000)
put(d0 + "/in_voltage4_scale", "2.5")
make("iio:device1", "apple-oscar-accel", "in_accel", "0.000149637", "-1, 0, 0; 0, -1, 0; 0, 0, 1")
make("iio:device2", "apple-oscar-gyro", "in_anglvel", "0.000000266", "0, -1, 0; 1, 0, 0; 0, 0, 1")
make("iio:device3", "apple-oscar-magn", "in_magn", "0.000000152", None)

check("pmu.adc() reads the PMU only", pmu.adc(), {"voltage4": 2500.0})

# what the chip reads in each pose, as seen on the phone (2026-12-29)
for pose, chip, want, tilt, side in (
        ("on its back", (0, 0, 1), (0, 0, 1), (0, 0), "front"),
        ("upright", (0, 1, 0), (0, 1, 0), (90, 0), "top"),
        ("on its left side", (1, 0, 0), (1, 0, 0), (0, 90), "right"),
        ("on its right side", (-1, 0, 0), (-1, 0, 0), (0, -90), "left"),
        ("upside down", (0, -1, 0), (0, -1, 0), (-90, 0), "bottom"),
        ("on its face", (0, 0, -1), (0, 0, -1), (0, 180), "back"),
        ("held at 45 degrees", (0, 0.70711, 0.70711), (0, 0.70711, 0.70711), (45, 0), None)):
    raw("iio:device1", "in_accel", chip)
    check("accel " + pose, motion.accel(), want)
    t = motion.tilt()
    check("tilt " + pose, (round(t[0], 1), round(t[1], 1)), tilt)
    check("side_up " + pose, motion.side_up(), side)

raw("iio:device2", "in_anglvel", (10, 20, 30))
g = motion.gyro()
check("gyro: chip axes to phone axes", tuple(round(v, 1) for v in g), (20, -10, 30))
raw("iio:device3", "in_magn", (20, -30, 40))
check("compass", tuple(round(v) for v in motion.compass()), (-20, -30, -40))

# a stream: the FIFO stands in for the character device
d1 = T + "/sys/iio:device1"
w = open(T + "/dev/iio:device1", "r+b")


def feed(rows):
    put(d1 + "/buffer0/data_available", len(rows))
    for t_ns, x, y, z in rows:
        w.write(struct.pack("<iiiiq", int(x * 65536), int(y * 65536), int(z * 65536), 0, t_ns))


check("hz out of range", raises(lambda: motion.Stream("accel", hz=200)), ValueError)
s = motion.Stream("accel", hz=100)
for name, want in (("sampling_frequency", "100"), ("current_timestamp_clock", "monotonic"),
                   ("buffer0/in_accel_x_en", "1"), ("buffer0/in_accel_y_en", "1"),
                   ("buffer0/in_accel_z_en", "1"), ("buffer0/in_timestamp_en", "1"),
                   ("buffer0/length", "100"), ("buffer0/enable", "1")):
    check("stream sets " + name, get(d1 + "/" + name), want)
check("latest before the first sample", s.latest(), None)
check("read with nothing there", s.read(5), [])
feed([(5000000000, 0, 0, 1), (5010000000, 1, 0, 0)])
rows = s.read()
check("both samples", len(rows), 2)
check("first sample", rows[0], (5000000, 0, 0, 1))
check("second sample", rows[1], (5010000, 1, 0, 0))
feed([(5020000000, 0, 0, 1), (5030000000, 0, 1, 0)])
check("latest is the newest", s.latest(), (0, 1, 0))
check("latest with nothing new", s.latest(), (0, 1, 0))
s.close()
s.close()
check("closed: buffer off", get(d1 + "/buffer0/enable"), "0")
check("closed: rate as before", get(d1 + "/sampling_frequency"), "50.000000000")
check("read after close", s.read(), [])
with motion.Stream("accel", hz=10) as s:
    pass
check("with: buffer off at the end", get(d1 + "/buffer0/enable"), "0")

# Fusion: a phone in the earth's field (40 uT, 63 degrees down), with magnets of
# its own ten times as strong, and a gyroscope that reads a few degrees/s at rest
MAGNETS = (-12, 46, -445)
REST = (3, -0.5, 1)


def near(a, b, by):
    return abs((a - b + 180) % 360 - 180) <= by


def pose(heading, pitch, roll):
    """East, north and up on the phone's axes: turned to the heading, then the
    top edge raised, then rolled about it."""
    h, p, r = [math.radians(v) for v in (heading, pitch, roll)]
    rows = []
    for e, n, u in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
        x, y = e * math.cos(h) - n * math.sin(h), e * math.sin(h) + n * math.cos(h)
        y, z = y * math.cos(p) + u * math.sin(p), u * math.cos(p) - y * math.sin(p)
        rows.append((x * math.cos(r) - z * math.sin(r), y, x * math.sin(r) + z * math.cos(r)))
    return rows


class Hand:
    """Moves a made-up phone, and tells a Fusion what its sensors read. Its
    gyroscope is worked out from the movement itself."""

    def __init__(self, f, *at):
        self.f, self.at, self.t, self.now = f, at, 0, pose(*at)

    def sample(self, at, extra=(0, 0, 0), compass=True):
        last, self.now, self.at = self.now, pose(*at), at
        w = [0, 0, 0]           # the world turns the other way, seen from the phone
        for a, b in zip(self.now, last):
            for k in range(3):
                w[k] += a[k - 2] * b[k - 1] - a[k - 1] * b[k - 2]
        n = math.sqrt(sum(v * v for v in w)) / 2        # the sine of the angle
        k = math.asin(min(1, n)) / n / 0.04 * 180 / math.pi if n > 1e-9 else 0
        self.t += 20000
        _, north, up = self.now
        self.f.feed([(self.t,) + up],
                    [(self.t,) + tuple(v * k + b for v, b in zip(w, REST))],
                    [(self.t,) + tuple(18.2 * a - 35.6 * b + c + d
                                       for a, b, c, d in zip(north, up, MAGNETS, extra))] if compass else ())

    def error(self):
        """Degrees between the attitude found and the true one."""
        return max(math.acos(max(-1, min(1, sum(a * b for a, b in zip(self.f.to_phone(e), t))))) * 180 / math.pi
                   for e, t in zip(((1, 0, 0), (0, 1, 0), (0, 0, 1)), self.now))

    def along(self, path, n, **how):
        """n samples of path(i); returns the greatest error on the way."""
        worst = 0
        for i in range(n):
            e = how["extra"](i) if "extra" in how else (0, 0, 0)
            self.sample(path(i), e, how.get("compass", True))
            worst = max(worst, self.error())
        return worst

    def go(self, *to, n=50, still=200, **how):
        """To a pose in n samples, and stay there."""
        a = self.at
        self.along(lambda i: [x + (y - x) * (i + 1) / n for x, y in zip(a, to)], n, **how)
        return self.along(lambda i: to, still, **how)


def wave(i):
    return i * 1.3, 60 * math.sin(i / 23), 80 * math.sin(i / 31)


def magnet(i):          # a loudspeaker the phone moves around
    return 110 * math.sin(i / 7), 70 * math.cos(i / 11), 90 * math.sin(i / 17)


f = motion.Fusion()
hand = Hand(f, 0, 0, 0)
hand.along(lambda i: (0, 0, 0), 60)
check("fusion: nothing known yet", [f.state, f.heading], ["learning", None])
check("fusion: the gyroscope's rest", tuple(round(v, 1) for v in f.bias), REST)
hand.sample((0, 0, 0), (300, 0, 80))        # past a loudspeaker
hand.along(wave, 600)
check("fusion: magnets found", [f.state, f.progress], ["ok", 1.0])
check("fusion: the right ones", max(abs(a - b) for a, b in zip(f.offset, MAGNETS)) < 1, True)
check("fusion: the dip", abs(f.dip - 62.9) < 2, True)
for h, p, r in ((0, 0, 0), (90, 0, 0), (225, 40, 0), (310, 85, 0), (45, 20, 30), (170, -20, -35)):
    hand.go(h, p, r)
    check("fusion: heading %d, pitch %d, roll %d" % (h, p, r), near(f.heading, h, 1.5), True)
    check("fusion: and the attitude", hand.error() < 1.5, True)
hand.go(100, 0, 0)
hand.go(190, 0, 0, n=15, still=0)           # 300 degrees a second
check("fusion: heading follows a turn at once", near(f.heading, 190, 1.5), True)
hand.go(0, 0, 0)
check("fusion: follows, all axes", hand.along(wave, 500) < 1.5, True)
v = f.to_phone(f.to_world((0.1, -0.7, 0.7)))
check("fusion: there and back", v, (0.1, -0.7, 0.7))
hand.go(0, 0, 0)
check("fusion: 20 s near a magnet, on the gyroscope", hand.along(wave, 1000, extra=magnet) < 3, True)
hand.go(190, 0, 0, still=60, extra=lambda i: (0, 60, 0))
check("fusion: a magnet nearby", f.state, "disturbed")
hand.go(190, 0, 0)
check("fusion: and gone", [f.state, near(f.heading, 190, 1.5)], ["ok", True])
# as strong as the earth's field, but the wrong way: a table with a magnet in it
hand.go(190, 0, 0, extra=lambda i: (20, 0, 14))
check("fusion: a field that dips wrong", [f.state, near(f.heading, 190, 5)], ["disturbed", True])
# a door frame: a quarter weaker, and 20 degrees off north
hand.go(190, 0, 0)
frame = lambda i: tuple(-0.25 * a + 5 * b for a, b in zip([18.2 * a - 35.6 * b for a, b in zip(hand.now[1], hand.now[2])], hand.now[0]))
check("fusion: 10 s at a door frame", [hand.go(190, 80, 0, still=500, extra=frame) < 3, max(abs(a - b) for a, b in zip(f.bias, REST)) < 0.45], [True, True])
case = lambda i: (80, -40, 60)
hand.go(0, 0, 0, extra=case)
hand.along(wave, 700, extra=case)
hand.go(75, 10, 0, extra=case)
check("fusion: a magnetic case", [f.state, near(f.heading, 75, 3)], ["ok", True])
f.relearn()
check("fusion: relearn", [f.state, f.heading, f.progress], ["learning", None, 0.0])

f = motion.Fusion()                         # never at rest
f.offset, f.field, f.dip = list(MAGNETS), 40.0, 62.9
hand = Hand(f, 0, 0, 0)
hand.along(wave, 1500)
check("fusion: the gyroscope's error, learned in motion",
      max(abs(a - b) for a, b in zip(f.bias or f._guess, REST)) < 0.5, True)

# --- posture.py: the topics "side" and "motion" -------------------------------
import random
import select
import time

import bus
import posture
import services


def lean(roll, back):
    """Up on the phone's axes: turned by roll (90: the right side up), then its
    top leaning back (90: flat on its back)."""
    r, b = math.radians(roll), math.radians(back)
    return math.sin(r) * math.cos(b), math.cos(r) * math.cos(b), math.sin(b)


def sides(what, path, want, shake=0.0):
    """path: [(seconds, roll, back)], a straight way from one to the next. The
    sensors have their noise, and the gyroscope its error."""
    f, last, said, t = motion.Fusion(), None, [], 0.0
    prev = lean(*path[0][1:])
    for secs, a, b in [(path[0][0], path[0], path[0])] + [(b[0], a, b) for a, b in zip(path, path[1:])]:
        n = max(1, int(secs / 0.04))
        for i in range(1, n + 1):
            u = lean(a[1] + (b[1] - a[1]) * i / n, a[2] + (b[2] - a[2]) * i / n)
            w = [u[k - 2] * prev[k - 1] - u[k - 1] * prev[k - 2] for k in range(3)]     # the turn from prev to u
            prev, t = u, t + 0.04
            us = int(t * 1e6)
            f.feed([(us,) + tuple([v + random.uniform(-shake - .01, shake + .01) for v in u])],
                   [(us,) + tuple([v / 0.04 * 180 / math.pi + e + random.uniform(-.3, .3) for v, e in zip(w, (-2.2, .3, 0))])])
            s = posture.side(f.up, last)
            if s != last:
                last = s
                said.append(s)
    check("side: " + what, said, want)


random.seed(1)
sides("upright", [(3, 0, 0)], ["top"])
sides("upright, leaning back 60 degrees", [(3, 0, 60)], ["top"])
sides("upright, leaning forward 60 degrees", [(3, 0, -60)], ["top"])
sides("each of them", [(1, 0, 10), (.5, 90, 10), (1, 90, 10), (.5, 180, 10), (1, 180, 10), (.5, 270, 10), (1, 270, 10),
                       (.5, 360, 10), (1, 360, 10)], ["top", "right", "bottom", "left", "top"])
sides("landscape to portrait, quickly", [(1, 90, 0), (.2, 0, 0), (1, 0, 0)], ["right", "top"])
sides("laid flat keeps its side", [(1, 90, 0), (1, 90, 88), (3, 90, 88)], ["right"])
sides("flat from the start says nothing", [(3, 0, 89)], [])
sides("a hand that wavers about 45 degrees", [(1, 0, 0)] + [(.4, 45 + 8 * (-1) ** i, 5) for i in range(12)], ["top"])
sides("walking", [(6, 0, 20)], ["top"], shake=0.5)

# the services, with devices that let only one in, as the kernel's
taken = set()
w.close()


class Device:
    def __init__(self, path):
        if path in taken:
            raise OSError(motion.EBUSY)
        self.f, self.path = io_open(path, "r+b"), path
        taken.add(path)

    def read(self, n):
        put(T + "/sys/" + self.path.split("/")[-1] + "/buffer0/data_available", 0)
        return self.f.read(n)

    def close(self):
        taken.discard(self.path)
        self.f.close()


class Poll:             # (select wants the file itself)
    def register(self, dev, what):
        self.p = select.poll()
        self.p.register(dev.f, what)

    def poll(self, wait):
        return self.p.poll(wait)


class Select:
    POLLIN = select.POLLIN
    poll = Poll


motion.select = Select
io_open = open
motion.open = lambda path, mode="r": Device(path) if mode == "rb" else io_open(path, mode)
motion.CAL_FILE = T + "/none.json"
ACCEL, GYRO, COMPASS = [T + "/dev/iio:device%d" % i for i in (1, 2, 3)]
clock = 1000


def sample(up, turn=(0, 0, 0), n=1):
    """n readings of each sensor that runs."""
    global clock
    for _ in range(n):
        clock += 20
        for i, v in ((1, up), (2, turn), (3, (20, 0, 30))):
            d = "%s/sys/iio:device%d/buffer0/" % (T, i)
            path = "%s/dev/iio:device%d" % (T, i)
            if path in taken:
                put(d + "data_available", int(get(d + "data_available")) + 1)
                devices[i].write(struct.pack("<iiiiq", *([int(x * 65536) for x in v] + [0, clock * 1000000])))


def settle(ms=0):
    """Let the services read what is due within ms, and deliver it."""
    end = time.ticks_add(time.ticks_ms(), ms)
    while True:
        services.run()
        bus.pump()
        if time.ticks_diff(end, time.ticks_ms()) <= 0:
            return
        time.sleep_ms(5)


devices = {i: io_open("%s/dev/iio:device%d" % (T, i), "r+b") for i in (1, 2, 3)}
for i in (1, 2, 3):
    put("%s/sys/iio:device%d/buffer0/data_available" % (T, i), 0)
raw("iio:device1", "in_accel", (0, 1, 0))
raw("iio:device2", "in_anglvel", (0, 0, 0))
posture.setup()
bus.demand = services._demand
heard, told = [], []
check("posture: the sensors are off", taken, set())
a = bus.subscribe("side", heard.append)
check("posture: side runs without the compass", taken, {ACCEL, GYRO})
settle()
check("posture: says nothing before it knows", heard, [])
sample((0, 1, 0), n=5)
settle(110)
check("posture: side", heard, ["top"])
sample((0, 1, 0), n=5)
settle(110)
check("posture: once", heard, ["top"])
b = bus.subscribe("motion", told.append)
check("posture: motion adds the compass", taken, {ACCEL, GYRO, COMPASS})
settle()
told.clear()
sample((0, 1, 0), (0, 0, 10), n=4)
settle(40)
check("posture: motion", [len(told) > 0, tuple(round(v, 1) for v in told[0]["up"]), told[0]["state"]], [True, (0, 1, 0), "learning"])
check("posture: with each reading of the gyroscope", sum([len(m["samples"]) for m in told]), 4)
check("posture: and an attitude", motion.to_phone(told[-1]["q"], (0, 0, 1)), tuple(told[-1]["up"]))

s = motion.Stream("accel")      # a game wants a sensor for itself
check("posture: steps aside", taken, {ACCEL})
told.clear()
raw("iio:device1", "in_accel", (-1, 0, 0))
for _ in range(40):
    settle(40)
check("posture: goes on with single readings", [heard[-1], len(told) > 20, told[-1]["heading"]], ["left", True, None])
check("posture: with samples too", len(told[-1]["samples"]), 1)
posture.posture.again = time.ticks_ms()
settle(110)
check("posture: does not take it away", taken, {ACCEL})
check("free", [motion.free("gyro"), motion.free("gyro", "accel")], [True, False])
s.close()
posture.posture.again = time.ticks_ms()
settle(110)
check("posture: takes them back", taken, {ACCEL, GYRO, COMPASS})
bus.unsubscribe(b)
check("posture: the compass goes with motion", taken, {ACCEL, GYRO})
check("posture: no old motion for who comes later", bus.last("motion"), None)
bus.unsubscribe(a)
check("posture: all off", [taken, get(d1 + "/buffer0/enable")], [set(), "0"])
check("posture: the last side stays", bus.last("side"), "left")

for i in (1, 2, 3):
    put("%s/sys/iio:device%d/name" % (T, i), "gone")
motion._sensors.clear()
told.clear()
b = bus.subscribe("motion", told.append)
a = bus.subscribe("side", heard.append)
settle(110)
check("posture: None without sensors", [told, heard[-1]], [[None], None])

print("%d failed" % bad if bad else "all good")
sys.exit(1 if bad else 0)
