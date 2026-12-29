# Checks system/motion.py and pmu.adc() against a made-up /sys and /dev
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
# its own ten times as strong, and a gyroscope that reads 3 degrees/s at rest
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


MAGNETS = (-12, 46, -445)
f = motion.Fusion()
clock = 0


def hold(heading, pitch, roll, n=1, turn=0.0, extra=(0, 0, 0)):
    """n samples like that; turn is what the gyroscope sees around the vertical."""
    global clock
    for _ in range(n):
        clock += 20000
        _, north, up = pose(heading, pitch, roll)
        field = [18.2 * a - 35.6 * b + c + d for a, b, c, d in zip(north, up, MAGNETS, extra)]
        f.feed([(clock,) + up], [(clock,) + tuple(turn * u + b for u, b in zip(up, (3, -0.5, 0)))],
               [(clock,) + tuple(field)])


hold(0, 0, 0, 60)
check("fusion: nothing known yet", [f.state, f.heading], ["learning", None])
check("fusion: the gyroscope's rest", tuple(round(v, 1) for v in f.bias), (3, -0.5, 0))
hold(0, 0, 0, extra=(300, 0, 80), n=1)       # past a loudspeaker
for i in range(300):
    hold(i * 7, 80 * math.sin(i / 11), 170 * math.sin(i / 17))
check("fusion: magnets found", [f.state, f.progress], ["ok", 1.0])
check("fusion: the right ones", max(abs(a - b) for a, b in zip(f.offset, MAGNETS)) < 1, True)
for h, p, r in ((0, 0, 0), (90, 0, 0), (225, 40, 0), (310, 85, 0), (45, 20, 30), (170, -20, -35)):
    hold(h, p, r, 400)
    check("fusion: heading %d, pitch %d, roll %d" % (h, p, r), near(f.heading, h, 2), True)
hold(100, 0, 0, 400)
before = f.turned
for i in range(50):
    hold(100 + 1.8 * i, 0, 0, turn=-90)      # clockwise, 90 degrees in a second
check("fusion: heading follows a turn at once", near(f.heading, 190, 5), True)
check("fusion: turned", near(f.turned - before, -90, 3), True)
hold(190, 0, 0, 100, extra=(0, 60, 0))
check("fusion: a magnet nearby", f.state, "disturbed")
hold(190, 0, 0, 200)
check("fusion: and gone", [f.state, near(f.heading, 190, 3)], ["ok", True])
for i in range(300):                         # a magnetic case goes on
    hold(i * 7, 80 * math.sin(i / 11), 170 * math.sin(i / 17), extra=(80, -40, 60))
hold(75, 10, 0, 300, extra=(80, -40, 60))
check("fusion: a magnetic case", [f.state, near(f.heading, 75, 3)], ["ok", True])
f.relearn()
check("fusion: relearn", [f.state, f.heading, f.progress], ["learning", None, 0.0])

print("%d failed" % bad if bad else "all good")
sys.exit(1 if bad else 0)
