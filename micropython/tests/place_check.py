# Checks system/place.py and modem/nmea.py (tools/test-place.sh): trips whose true
# speed is known at every moment, with the errors the phone's sensors and its
# GPS have. With an argument it prints the table only.
import math
import random
import sys

import motion
import nmea
import place

bad = 0
REST = (-2.2, 0.3, 0.1)         # what the gyroscope reads at rest
TILTED = (0.012, -0.02, 0.015)  # and the accelerometer, in g
LATE = 0.25                     # s from a fix to its message
R = math.pi / 180


def check(what, got, want=True):
    global bad
    print("ok  " if got == want else "FAIL", what, "" if got == want else "got %r, want %r" % (got, want))
    bad += got != want


def pose(heading, pitch, roll=0):
    """The attitude: turned to a heading, then the top raised, then rolled."""
    q = motion._qmul(motion._qturn(0, 0, -heading * R), motion._qturn(pitch * R, 0, 0))
    return motion._qmul(q, motion._qturn(0, roll * R, 0))


class Trip:
    """go(t) says speed (m/s) and course (degrees); held(t) how the phone is
    held against the course: heading, pitch, roll."""

    def __init__(self, go, held, shake=0.01, steel=None, compass=True, sensors=True, noise=0.15, blind=(), rest=True):
        self.go, self.held, self.shake, self.steel = go, held, shake, steel
        self.compass, self.sensors, self.noise, self.blind = compass, sensors, noise, blind
        self.track = place.Track()
        self.f = motion.Fusion()
        if rest:
            self.f.bias = [r + random.uniform(-0.3, 0.3) for r in REST]     # as remembered
        if compass:
            self.f.offset, self.f.field, self.f.dip = [0, 0, 0], 48.0, 63.0
        self.t = 0.0
        self.pos = [0.0, 0.0]
        self.at = [0.0, 0.0]        # what the GPS has the position wrong by
        self.v = self.vel(0)
        self.q = None
        self.wait = []              # fixes on the way
        self.heard = None
        self.rows = []

    def vel(self, t):
        s, c = self.go(t)
        return s * math.sin(c * R), s * math.cos(c * R)

    def run(self, until):
        gauss = random.gauss if hasattr(random, "gauss") else lambda m, s: m + s * (sum([random.random() for _ in range(12)]) - 6)
        acc, gyr, mag = [], [], []
        k = int(self.t * 50 + 0.5)
        while self.t < until:
            k += 1
            t = self.t = k / 50
            us = int(t * 1e6)
            v = self.vel(t)
            a = [(x - y) * 50 for x, y in zip(v, self.v)]
            self.pos = [p + (x + y) / 100 for p, x, y in zip(self.pos, v, self.v)]
            self.v = v
            bob = self.shake * math.sin(t * 12)
            h, p, r = self.held(t)
            q = pose(self.go(t)[1] + h, p, r)
            f = motion.to_phone(q, (a[0] / 9.80665, a[1] / 9.80665, 1 + bob))
            acc.append((us,) + tuple([x + o + gauss(0, 0.004 + self.shake / 4) for x, o in zip(f, TILTED)]))
            if self.q:
                w = self.q
                d = motion._qmul((w[0], -w[1], -w[2], -w[3]), q)
                s = 2 * 50 / R * (1 if d[0] > 0 else -1)
                gyr.append((us,) + tuple([x * s + o + gauss(0, 0.1 + self.shake * 5) for x, o in zip(d[1:], REST)]))
            self.q = q
            e = motion.to_phone(q, (0, 21.8, -42.8))
            mag.append((us,) + tuple([x + o + gauss(0, 0.4) for x, o in zip(e, self.steel or (0, 0, 0))]))
            if k % 50 == 0 and not any(x <= t < y for x, y in self.blind):
                self.at = [0.95 * x + gauss(0, 1) for x in self.at]
                gv = [x + gauss(0, self.noise) for x in v]
                s = math.sqrt(gv[0] ** 2 + gv[1] ** 2)
                self.wait.append((t + LATE, {
                    "t": us, "fix": True, "state": "fix", "acc": 5.0, "alt": 400.0, "speed": s, "speed_acc": None,
                    "course": math.atan2(*gv) / R % 360 if s > 0.5 else None,
                    "lat": 47 + (self.pos[1] + self.at[1]) / place.METRES,
                    "lon": 8 + (self.pos[0] + self.at[0]) / place.METRES / math.cos(47 * R)}))
            if self.wait and self.wait[0][0] <= t:
                self.heard = self.wait.pop(0)[1]
                self.track.fix(self.heard)
            if k % 2 == 0 and self.sensors:         # a message every 40 ms
                self.f.feed(acc, gyr, mag if self.compass else ())
                b = self.f.rest
                self.track.motion({"q": self.f.q, "rest": b, "state": self.f.state, "heading": self.f.heading, "accel": acc,
                                   "samples": [(r[0], r[1] - b[0], r[2] - b[1], r[3] - b[2]) for r in gyr]})
                acc, gyr, mag = [], [], []
            if k % 5 == 0:
                n = self.track.now(us)
                self.rows.append((t, self.go(t)[0], n["speed"], self.heard["speed"] if self.heard else None, n, list(self.pos)))
        return self.rows[-1][4]

    def errors(self, a, b):
        """(ours, the GPS's alone) from a to b: the mean and the greatest error of the speed, km/h."""
        out = []
        for i in (2, 3):
            e = [abs(r[i] - r[1]) * 3.6 for r in self.rows if a <= r[0] < b and r[i] is not None]
            out.append((sum(e) / len(e), max(e)) if e else (0, 0))
        return out

    def off(self):
        """How far off the position is, metres."""
        n, p = self.rows[-1][4], self.rows[-1][5]
        return math.sqrt(((n["lat"] - 47) * place.METRES - p[1]) ** 2 + ((n["lon"] - 8) * place.METRES * math.cos(47 * R) - p[0]) ** 2)


def town(t):
    """60 s of a car in town: 50 km/h in 8 s, a corner, a stop, on again."""
    t = t - 10
    if t < 0:
        return 0.0, 40.0
    t %= 60
    s = (min(13.9, 1.74 * t) if t < 18 else max(6.0, 13.9 - 2.6 * (t - 18)) if t < 25 else min(13.9, 6 + 1.5 * (t - 25)) if t < 40
         else max(0.0, 13.9 - 3.5 * (t - 40)))
    c = 40 + 90 * min(1, max(0, (t - 21) / 4))
    return s, c if t < 25 else 130 - 90 * min(1, max(0, (t - 32) / 6))


def walk(t):
    return (0 if t < 5 else 1.35 + 0.2 * math.sin(t * 12)), 80 + 20 * math.sin(t / 9)


mount = lambda t: (12, 65, 3)
hand = lambda t: (6 * math.sin(t * 6), 40 + 5 * math.sin(t * 5), 4 * math.sin(t * 6 + 1))
table = lambda t: (25, 0, 0)


def show(what, trip, a, b):
    ours, gps = trip.errors(a, b)
    print("    %-34s ours %4.1f, at worst %4.1f; the GPS alone %4.1f, %4.1f km/h" % ((what,) + ours + gps))
    return ours, gps


for seed in (1, 2, 3):
    random.seed(seed)
    trip = Trip(town, mount, 0.05)
    trip.run(130)
    ours, gps = show("a car in town", trip, 40, 130)
    check("car: better than the GPS alone, by half", ours[0] < 0.5 * gps[0] and ours[1] < 0.6 * gps[1])
    check("car: the position", trip.off() < 12)

    trip = Trip(town, mount, 0.05, steel=(25, 12, -8))
    trip.run(130)
    ours, gps = show("with a compass 40 degrees wrong", trip, 60, 130)
    check("car, wrong compass: better than the GPS alone", ours[0] < 0.7 * gps[0] and ours[1] < 0.8 * gps[1])

    trip = Trip(town, mount, 0.05, compass=False)
    trip.run(130)
    ours, gps = show("with no compass at all", trip, 40, 130)
    check("car, no compass: better than the GPS alone", ours[0] < 0.5 * gps[0] and ours[1] < 0.7 * gps[1])

    trip = Trip(town, mount, 0.05, blind=((92, 104),))
    n = trip.run(104)
    ours, gps = show("12 s in a tunnel, with a corner", trip, 92, 104)
    check("tunnel: carries on", n["state"], "guess")
    check("tunnel: within 15 km/h", ours[1] < 15)
    check("tunnel: the position", trip.off() < 40)
    check("tunnel: and out of it", [trip.run(130)["state"], show("after it", trip, 108, 130)[0][1] < 5], ["fix", True])

    trip = Trip(walk, hand, 0.2)
    trip.run(70)
    ours, gps = show("on foot", trip, 10, 70)
    check("walk: within 1 km/h, mostly", ours[0] < 1.0 and ours[1] < 3.5)

    trip = Trip(lambda t: (0, 0), table, 0.0)
    trip.run(60)
    show("on a table", trip, 10, 60)
    check("table: stands still", max([r[2] for r in trip.rows if r[0] > 15]), 0.0)

    trip = Trip(lambda t: (30, 10), mount, 0.002)       # a train as smooth as a table
    trip.run(30)
    check("train: not taken for standing", trip.errors(10, 30)[0][1] < 3)

    trip = Trip(town, mount, sensors=False)
    trip.run(70)
    ours, gps = show("without the sensors", trip, 10, 70)
    check("no sensors: as good as the GPS", ours[0] < 1.3 * gps[0])

trip = Trip(town, mount, 0.05, blind=((0, 40), (60, 200)))
check("no satellites yet: no speed", [trip.run(30)[k] for k in ("state", "speed", "lat")], ["searching", None, None])
trip.run(59)
n = trip.run(200)
check("satellites long gone: no speed", [n["state"], n["speed"]], ["searching", None])

e = nmea.Epoch()
said = [e.feed(s) for s in ("$GPGGA,,,,,,0,,,,,,,,*66", "$PQXFI,,,,,,,,,,*56", "$GPRMC,,V,,,,,,,,,,N*53")]
check("nmea: searching", [said[:2], said[2]["fix"], said[2]["speed"]], [[None, None], False, None])


def line(s):
    n = 0
    for c in s.encode():
        n ^= c
    return "$%s*%02X" % (s, n)


said = [e.feed(line(s)) for s in (
    "GPGSV,3,1,11,03,03,111,00", "GLGSV,2,1,07,70,03,111,00", "GPGGA,123519.0,4807.038,N,01131.000,W,1,08,0.9,545.4,M,46.9,M,,",
    "PQXFI,123519.0,4807.038,N,01131.000,W,545.4,4.5,6.0,0.4", "GPRMC,123519.0,A,4807.038,N,01131.000,W,022.4,084.4,230394,003.1,W")]
n = said[-1]
check("nmea: a fix", [round(n[k], 3) for k in ("lat", "lon", "alt", "acc", "speed", "course", "speed_acc", "sats_used", "sats_seen")],
      [48.117, -11.517, 545.4, 4.5, 11.524, 84.4, 0.4, 8, 18])
check("nmea: a broken line", e.feed("$GPRMC,,A,,,,,,,,,,N*53"), None)
print("%d wrong" % bad if bad else "all right")
sys.exit(1 if bad else 0)
