# MicroPython driver for the iPhone 6's motion sensors: accelerometer, gyroscope
# and compass, behind Apple's M8 motion coprocessor. The kernel's apple-oscar
# driver starts the M8 and shows each sensor as an IIO device.
#
#   import motion
#   motion.accel()      # (x, y, z) in g, or None without the sensor
#   motion.gyro()       # (x, y, z) in degrees per second
#   motion.compass()    # (x, y, z) in microtesla, see below
#   motion.tilt()       # (pitch, roll) in degrees
#   motion.side_up()    # "top", "bottom", "left", "right", "front", "back", None
#
#   with motion.Stream("accel", hz=100) as s:      # every sample, for games
#       s.latest()      # the newest (x, y, z), at once
#       s.read(50)      # [(t_us, x, y, z), ...] since the last read; waits up
#                       # to 50 ms for the first
#
# Axes, looking at the screen with the Home button at the bottom: x to the
# right, y to the top, z out of the glass. accel() is positive on the axis that
# points up: flat on a table (0, 0, 1), upright (0, 1, 0). gyro() is positive
# counterclockwise, seen from the tip of the axis. It is not zero at rest (one
# phone reads 3 degrees per second about x): to add up a rotation, first take the
# average over a second at rest and subtract it.
#
# accel(), gyro() and compass() switch the sensor on; it goes off 3 s after the
# last call. The first call takes up to half a second, the next ones do not wait.
# A Stream keeps the sensor on until it is closed: close it when the app leaves
# the screen. One Stream per sensor at a time, others get OSError EBUSY.
#
# compass() is raw: the phone's own magnets are in it, ten times as strong as
# the earth. Orientation knows better:
#
#   with motion.Orientation() as o:
#       o.update(50)    # take in what the sensors measured, wait up to 50 ms
#       o.heading       # degrees clockwise from magnetic north, or None
#       o.up            # where up is, on the phone's axes: a steadier accel()
#       o.rate          # gyro() less what it reads at rest
#       o.state         # "learning": turn the phone every way; "ok"; or
#                       # "disturbed": something magnetic is near
#
# heading is where the top edge points; for a phone that stands, where its back
# points. The phone's magnets are found by turning it (progress goes to 1.0) and
# remembered in /data/var/compass.json.
import json
import math
import os
import select
import struct
import time

IIO_DIR = "/sys/bus/iio/devices"
DEV_DIR = "/dev"
CAL_FILE = "/data/var/compass.json"

ENODEV = 19

# kind: IIO device name, channel prefix, factor from IIO's unit to ours
_KINDS = {
    "accel": ("apple-oscar-accel", "in_accel", 1 / 9.80665),            # m/s^2 -> g
    "gyro": ("apple-oscar-gyro", "in_anglvel", 180 / math.pi),          # rad/s -> deg/s
    "compass": ("apple-oscar-magn", "in_magn", 100.0),                  # gauss -> uT
}
_SAMPLE = "<iiiiq"      # x, y, z, padding, time in ns
_SAMPLE_LEN = 24


def _read(path):
    with open(path) as f:
        return f.read().strip()


def _write(path, value):
    with open(path, "w") as f:
        f.write(str(value))


def _find(name):
    """The IIO device of that name, "iio:device1", or None."""
    try:
        devs = os.listdir(IIO_DIR)
    except OSError:
        return None
    for dev in devs:
        try:
            if _read(IIO_DIR + "/" + dev + "/name") == name:
                return dev
        except OSError:
            pass
    return None


class Sensor:
    """One of "accel", "gyro", "compass". OSError if the phone does not have it."""

    def __init__(self, kind):
        name, self.prefix, unit = _KINDS[kind]
        self.dev = _find(name)
        if self.dev is None:
            raise OSError(ENODEV)
        self.dir = IIO_DIR + "/" + self.dev
        scale = float(_read(self.dir + "/" + self.prefix + "_scale")) * unit
        try:
            # "-1, 0, 0; 0, -1, 0; 0, 0, 1": the chip's axes to the ones of
            # Linux desktops (iio-sensor-proxy): x to the left, y to the bottom
            text = _read(self.dir + "/in_mount_matrix")
            m = [[float(v) for v in row.split(",")] for row in text.split(";")]
        except OSError:
            m = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
        if kind == "compass" and m == [[1, 0, 0], [0, 1, 0], [0, 0, 1]]:
            m = [[1, 0, 0], [0, -1, 0], [0, 0, -1]]     # the kernel does not know it: measured
        turn = (-1, -1, 1)      # the desktops' axes to ours
        self.m = [v * k * scale for row, k in zip(m, turn) for v in row]

    def convert(self, x, y, z):
        """Raw counts to our units and axes."""
        m = self.m
        return (m[0] * x + m[1] * y + m[2] * z,
                m[3] * x + m[4] * y + m[5] * z,
                m[6] * x + m[7] * y + m[8] * z)

    def read(self):
        """(x, y, z) now. OSError if the sensor does not answer."""
        p = self.dir + "/" + self.prefix
        return self.convert(int(_read(p + "_x_raw")), int(_read(p + "_y_raw")),
                            int(_read(p + "_z_raw")))


class Stream:
    """Every sample of a sensor, hz (1 to 100) of them a second. depth is how
    many the kernel keeps between two reads, a second's worth by default; the
    ones after that are lost."""

    def __init__(self, kind="accel", hz=50, depth=None):
        if not 1 <= hz <= 100:
            raise ValueError("hz: 1 to 100")
        self.f = None
        self.hz = hz
        self.depth = depth or max(16, int(hz))
        self.last = None
        self.sensor = s = Sensor(kind)
        self.buf = buf = s.dir + "/buffer0"
        self.old_hz = _read(s.dir + "/sampling_frequency")
        self.f = open(DEV_DIR + "/" + s.dev, "rb")     # EBUSY: somebody else streams
        try:
            _write(buf + "/enable", 0)      # left on by a program that crashed
            _write(s.dir + "/current_timestamp_clock", "monotonic")
            _write(s.dir + "/sampling_frequency", hz)
            for ch in (s.prefix + "_x", s.prefix + "_y", s.prefix + "_z", "in_timestamp"):
                _write(buf + "/" + ch + "_en", 1)
            _write(buf + "/length", self.depth)
            _write(buf + "/enable", 1)
        except OSError:
            self.close()
            raise
        self.poll = select.poll()
        self.poll.register(self.f, select.POLLIN)

    def read(self, wait=0):
        """The samples since the last read, oldest first, as (t_us, x, y, z).
        If there are none, waits up to that many ms for one."""
        if self.f is None or not self.poll.poll(wait):
            return []
        n = int(_read(self.buf + "/data_available"))
        data = self.f.read(n * _SAMPLE_LEN)
        out = []
        for i in range(0, len(data), _SAMPLE_LEN):
            x, y, z, _, t = struct.unpack_from(_SAMPLE, data, i)
            out.append((t // 1000,) + self.sensor.convert(x, y, z))
        if out:
            self.last = out[-1][1:]
        return out

    def latest(self):
        """The newest (x, y, z); None before the first one. Does not wait,
        except after a pause of more than depth samples, for a fresh one."""
        if len(self.read()) >= self.depth:
            self.read(int(2000 / self.hz))      # the full buffer held old ones
        return self.last

    def close(self):
        if self.f is None:
            return
        for path, value in ((self.buf + "/enable", 0),
                            (self.sensor.dir + "/sampling_frequency", self.old_hz)):
            try:
                _write(path, value)
            except OSError:
                pass
        self.f.close()
        self.f = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


_sensors = {}


def _now(kind):
    try:
        s = _sensors.get(kind)
        if s is None:
            s = _sensors[kind] = Sensor(kind)
        return s.read()
    except OSError:
        _sensors.pop(kind, None)        # look for it again next time
        return None


def accel():
    return _now("accel")


def gyro():
    return _now("gyro")


def compass():
    return _now("compass")


def tilt(a=None):
    """(pitch, roll) in degrees, of a sample or of now; None without the sensor.
    Flat on its back (0, 0). Pitch: the top edge raised, 90 upright. Roll: the
    right edge raised, -180 to 180. Shaking the phone shows up as tilt."""
    a = a or accel()
    if a is None:
        return None
    x, y, z = a
    return (math.degrees(math.atan2(y, math.sqrt(x * x + z * z))),
            math.degrees(math.atan2(x, z)))


def side_up(a=None):
    """Which side of the phone points up, of a sample or of now: "top" is
    upright, "bottom" upside down, "front" the glass. None when it is held in
    between: keep the last answer."""
    a = a or accel()
    if a is None:
        return None
    for v, plus, minus in zip(a, ("right", "top", "front"), ("left", "bottom", "back")):
        if v > 0.8:
            return plus
        if v < -0.8:
            return minus
    return None


# --- which way the phone points ------------------------------------------------

def ahead(up):
    """What "ahead" means for a phone held like that: how much its top edge
    counts and how much its back. Lying it is the top edge, standing (on any
    edge) the back; in between, held upright, the two point the same way."""
    t = min(1.0, max(0.0, (abs(up[2]) - 0.3) / 0.4))
    t = t * t * (3 - 2 * t)
    return t, 1 - t


class _Magnets:
    """The phone's own magnets. However the phone is turned, the earth's field
    has the same strength, so the readings lie on a sphere around what the
    magnets add. A least squares fit finds its centre. It looks at the latest
    readings only and leaves out those off the sphere: the phone may have
    passed something magnetic."""
    STEP = 4.0      # uT: a reading closer to the last one says nothing new
    KEEP = 100      # readings
    SURE = 2.0      # uT: the centre must be known this well

    def __init__(self):
        self.reset()

    def reset(self):
        self.pts = []
        self.count = 0
        self.progress = 0.0

    def add(self, p):
        """Take in a reading. (offset, field) when the fit is good, else None."""
        if self.pts:
            q = self.pts[-1]
            if (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2 < self.STEP ** 2:
                return None
            if len(self.pts) >= self.KEEP:
                self.pts.pop(0)
        self.pts.append(p)
        self.count += 1
        if len(self.pts) < 24 or self.count % 8:
            return None
        pts = self.pts
        sure = None
        for _ in range(4):
            f = _sphere(pts)
            if f is None:
                break
            c, field, noise, sure = f
            if noise < 3 and sure < self.SURE and 15 < field < 90:
                self.progress = 1.0
                return c, field
            off = [abs(math.sqrt((q[0] - c[0]) ** 2 + (q[1] - c[1]) ** 2 + (q[2] - c[2]) ** 2) - field)
                   for q in pts]
            cut = sorted(off)[len(off) * 4 // 5]
            pts = [q for q, o in zip(pts, off) if o <= cut]
        if sure:
            self.progress = min(0.95, max(self.progress * 0.9, self.SURE / sure))
        return None


def _sphere(pts):
    """Centre, radius, how far the points are off it (rms) and how uncertain
    the centre is, of the sphere through the points; None if there is none."""
    n = len(pts)
    ox, oy, oz = pts[0]         # small numbers keep the sums exact
    m = [[0.0] * 9 for _ in range(4)]
    sq = 0.0
    b = [0.0] * 4
    for x, y, z in pts:
        x -= ox
        y -= oy
        z -= oz
        v = x * x + y * y + z * z
        sq += v * v
        row = (2 * x, 2 * y, 2 * z, 1.0)
        for i in range(4):
            k, mi = row[i], m[i]
            b[i] += k * v
            for j in range(i, 4):
                mi[j] += k * row[j]
    for i in range(4):
        for j in range(i):
            m[i][j] = m[j][i]
        m[i][4] = b[i]
        m[i][5 + i] = 1.0
    # Gauss-Jordan: column 4 becomes the solution, the last four the inverse
    for c in range(4):
        k = max(range(c, 4), key=lambda r: abs(m[r][c]))
        if abs(m[k][c]) < 1e-6:
            return None
        m[c], m[k] = m[k], m[c]
        d = m[c][c]
        m[c] = [v / d for v in m[c]]
        for r in range(4):
            if r != c:
                f = m[r][c]
                m[r] = [v - f * w for v, w in zip(m[r], m[c])]
    sol = [m[i][4] for i in range(4)]
    r2 = sol[3] + sol[0] ** 2 + sol[1] ** 2 + sol[2] ** 2
    if r2 <= 0:
        return None
    field = math.sqrt(r2)
    rest = max(0.0, sq - sum(sol[i] * b[i] for i in range(4))) / n
    noise = math.sqrt(rest) / (2 * field)
    sure = 2 * field * max(1.0, noise) * math.sqrt(max(0.0, max(m[i][5 + i] for i in range(3))))
    return (sol[0] + ox, sol[1] + oy, sol[2] + oz), field, noise, sure


class Fusion:
    """The arithmetic of Orientation, fed with rows of (t_us, x, y, z)."""
    WRONG = 0.35    # a field this much off the earth's is not the earth's

    def __init__(self):
        self.up = None
        self.heading = None
        self.rate = (0.0, 0.0, 0.0)
        self.turned = 0.0       # degrees counterclockwise around the vertical, ever
        self.offset = None      # what the phone's magnets add, uT
        self.field = None       # the strength of what is left
        self.strength = None    # the same, now
        self.bias = None        # what the gyroscope reads at rest
        self.magnets = _Magnets()
        self._other = _Magnets()
        self._t = None
        self._rest = None
        self._jump = True       # take the next heading as it is

    @property
    def progress(self):
        return 1.0 if self.offset else self.magnets.progress

    @property
    def state(self):
        if not self.offset:
            return "learning"
        if self.strength is not None and abs(self.strength - self.field) > self.WRONG * self.field:
            return "disturbed"
        return "ok"

    def relearn(self):
        """Forget the phone's magnets and find them again."""
        self.offset = self.field = self.strength = self.heading = None
        self.magnets.reset()
        self._other.reset()
        self._jump = True

    def feed(self, accel=(), gyro=(), compass=()):
        for t, x, y, z in gyro:
            self._gyro(t, x, y, z)
        for t, x, y, z in accel:
            self._accel(x, y, z)
        for t, x, y, z in compass:
            self._compass((x, y, z))

    def _gyro(self, t, *g):
        # still for half a second: that is what it reads at rest
        r = self._rest
        if r is None:
            r = self._rest = [0, list(g), list(g), [0.0] * 3]
        r[0] += 1
        for i in range(3):
            r[1][i] = min(r[1][i], g[i])
            r[2][i] = max(r[2][i], g[i])
            r[3][i] += g[i]
        if r[0] >= 25:
            if all(r[2][i] - r[1][i] < 0.8 and abs(r[3][i]) < 8 * r[0] for i in range(3)):
                self.bias = [v / r[0] for v in r[3]]
            self._rest = None
        b = self.bias or (0.0, 0.0, 0.0)
        self.rate = w = (g[0] - b[0], g[1] - b[1], g[2] - b[2])
        dt = 0 if self._t is None else min(0.1, (t - self._t) / 1e6)
        self._t = t
        u = self.up
        if u is None or dt <= 0:
            return
        k = dt * math.pi / 180
        self._up(u[0] + k * (u[1] * w[2] - u[2] * w[1]),
                 u[1] + k * (u[2] * w[0] - u[0] * w[2]),
                 u[2] + k * (u[0] * w[1] - u[1] * w[0]))
        yaw = (w[0] * u[0] + w[1] * u[1] + w[2] * u[2]) * dt
        self.turned += yaw
        if self.heading is not None:
            self.heading = (self.heading - yaw) % 360

    def _up(self, x, y, z):
        n = math.sqrt(x * x + y * y + z * z)
        if n > 1e-6:
            self.up = (x / n, y / n, z / n)

    def _accel(self, x, y, z):
        n = math.sqrt(x * x + y * y + z * z)
        if n < 0.2:
            return              # falling
        if self.up is None:
            self._up(x, y, z)
            return
        k = 0.05 if 0.93 < n < 1.07 else 0.005      # a shaken phone: trust the gyroscope
        u = self.up
        self._up(u[0] + k * (x / n - u[0]), u[1] + k * (y / n - u[1]), u[2] + k * (z / n - u[2]))

    def _compass(self, p):
        off = 0.0       # how wrong the strength is, 1.0: too much
        if self.offset:
            o = self.offset
            m = (p[0] - o[0], p[1] - o[1], p[2] - o[2])
            now = math.sqrt(m[0] ** 2 + m[1] ** 2 + m[2] ** 2)
            self.strength = now if self.strength is None else self.strength + 0.1 * (now - self.strength)
            off = abs(now - self.field) / (self.WRONG * self.field)
        if off < 1:
            found = self.magnets.add(p)
            if found and self.offset:       # go along with small changes, slowly
                self.offset = [a + 0.4 * (b - a) for a, b in zip(self.offset, found[0])]
                self.field += 0.4 * (found[1] - self.field)
        else:
            # Something else is magnetic here. If it moves along with the phone
            # (a case, say), these readings make a sphere of their own.
            found = self._other.add(p)
        if found and (off >= 1 or not self.offset):
            self.offset, self.field = found
            self.strength = None
            if off >= 1:
                self.magnets, self._other = self._other, self.magnets
            self._other.reset()
            self._jump = True
            return
        if off >= 1 or not self.offset or self.up is None:
            return
        u = self.up
        d = m[0] * u[0] + m[1] * u[1] + m[2] * u[2]
        n = (m[0] - d * u[0], m[1] - d * u[1], m[2] - d * u[2])     # north, level
        e = (n[1] * u[2] - n[2] * u[1], n[2] * u[0] - n[0] * u[2], n[0] * u[1] - n[1] * u[0])
        t, b = ahead(u)
        x, y = t * n[1] - b * n[2], t * e[1] - b * e[2]
        if x * x + y * y < 4:
            return
        h = math.atan2(y, x) * 180 / math.pi
        if self.heading is None or self._jump:
            self.heading, self._jump = h % 360, False
        else:
            self.heading = (self.heading + 0.04 * (1 - off) * ((h - self.heading + 180) % 360 - 180)) % 360


class Orientation(Fusion):
    """Which way the phone points and how it is held, from all three sensors.
    They stay on until close(). OSError without them, or if one is streaming."""

    def __init__(self, hz=50, file=CAL_FILE):
        super().__init__()
        self.file = file
        self.streams = []
        try:
            with open(file) as f:
                d = json.load(f)
            self.offset, self.field, self.bias = d["offset"], d["field"], d["bias"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self._saved = self.offset
        try:
            for kind in ("gyro", "accel", "compass"):
                self.streams.append(Stream(kind, hz))
        except OSError:
            self.close()
            raise

    def update(self, wait=0):
        """Take in the new samples; waits up to that many ms for the first.
        Returns the gyroscope's, rest taken off: [(t_us, x, y, z), ...]."""
        g, a, c = self.streams
        rows = g.read(wait)
        self.feed(a.read(), rows, c.read())
        b = self.bias or (0, 0, 0)
        return [(t, x - b[0], y - b[1], z - b[2]) for t, x, y, z in rows]

    def close(self):
        for s in self.streams:
            s.close()
        self.streams = []
        if self.offset and self.offset is not self._saved:
            try:
                with open(self.file + ".tmp", "w") as f:
                    json.dump({"offset": self.offset, "field": self.field, "bias": self.bias}, f)
                os.rename(self.file + ".tmp", self.file)
                self._saved = self.offset
            except OSError:
                pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
