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
# The compass is raw: nobody has measured how its chip sits in the iPhone 6, so
# its axes may not be the phone's, and the magnets nearby are not taken out.
import math
import os
import select
import struct

IIO_DIR = "/sys/bus/iio/devices"
DEV_DIR = "/dev"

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
        turn = (1, 1, 1) if kind == "compass" else (-1, -1, 1)      # to ours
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
