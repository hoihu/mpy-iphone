# Where the phone is and how fast it moves, for every app at once: the service
# behind the topic "place".
#
#   place    10 times a second, a dict:
#       speed     metres per second over the ground, or None: not known
#       course    where it moves to, degrees clockwise from true north, or None
#                 (standing, or as good as)
#       lat, lon  degrees, or None; alt: metres above the sea, from the GPS alone
#       accuracy  of lat and lon: most likely within that many metres
#       error     of the speed, metres per second
#       state     "fix"; "guess": no satellites just now, carried on from the
#                 last ones by the motion sensors; "searching"; "off": GPS is
#                 switched off; "none": there is no GPS
#       sats      satellites in use
#
#   self.subscribe("place", self.on_place)
#
# The GPS knows where the phone is and how fast, but only once a second, a
# quarter of a second late, and not in a tunnel. The motion sensors feel every
# push at once, but adding them up goes wrong within a minute. Track puts the two
# together: the sensors carry position and speed from one fix to the next, and
# each fix corrects them, and also what made them wrong (a Kalman filter):
#
#   tilt     Leaning by one degree looks like braking with 0.17 m/s^2. The
#            attitude of motion.py will not do, it follows the accelerometer
#            within half a second and so takes a car that pulls away for a hill.
#            Track turns its own by the gyroscope and lets the GPS say what of
#            the acceleration was only tilt.
#   compass  Wrong in a car, all that steel. Where a push of the GPS's speed and
#            the same push felt by the sensors differ in direction, that is the
#            compass's error. So it works without the compass too, after the first
#            time the car pulls away.
#
# It needs the GPS to begin with: without a fix there is no speed, however well
# the sensors feel the way.
import math
import time

import bus
import motion
import services

EVERY_MS = 100
G = 9.80665
RAD = math.pi / 180
METRES = 111195.0           # one degree of latitude

GONE = 2500000              # us without a fix until it is a guess
LOST = 2.5                  # m/s: a speed that uncertain is none
STAND = 0.3                 # m/s: slower is standing
SENSORS = 0.15              # m/s in the square root of a second: what adding up the pushes costs
BLIND = 1.2                 # the same without them: anything may have happened
LEARN = 0.1                 # of a tilt is the gyroscope's error
UNKNOWN = 4.0               # (radians)^2: no idea where north is
USABLE = (35 * RAD) ** 2    # knowing it that well makes the pushes useful


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


class Track:
    """The arithmetic. motion() takes messages of the topic "motion", fix() those
    of "gps"; now() is what "place" says. Times are those of the sensors, us."""

    def __init__(self):
        self.t = None               # when all of this holds
        self.at = None              # lat, lon of the origin
        self.p = [0.0, 0.0]         # metres east and north of it
        self.v = [0.0, 0.0]         # m/s
        self.b = [0.0, 0.0]         # m/s^2 that are only tilt
        # How uncertain they are, for east and north alike: the two are measured
        # and carried on in the same way. pp pv pb vv vb bb.
        self.c = [1e6, 0.0, 0.0, 400.0, 0.0, 0.1]
        self.q = None               # the phone's axes to a level frame ...
        self.yaw = 0.0              # ... which is turned by that against east and north
        self.yaw_c = UNKNOWN
        self.rest = None            # what the gyroscope reads at rest, as far as we know
        self.felt = [0.0, 0.0]      # all pushes so far, in that frame
        self.past = []              # (t, p, v, felt): the last two seconds
        self.anchor = None          # the fix to compare pushes with
        self.last = None            # when the last fix was, and its accuracy
        self.acc = self.alt = None
        self.doubt = None           # when the compass was last found wrong
        self.slow = False           # it said that we stand
        self.m = None
        self._ta = self._tg = None
        self._quiet = None
        self._wild = 0

    # --- the sensors ------------------------------------------------------------
    def motion(self, m):
        """Take in what the sensors measured since the last message."""
        self.m = m
        if not m or not m["accel"]:
            return
        t0 = m["accel"][0][0]
        if self.q is None or self._ta is None or not 0 <= t0 - self._ta < 500000:
            self.q = m["q"]                     # (a new start, or after a pause)
            self.yaw, self.yaw_c = 0.0, UNKNOWN
            self._ta = self._tg = t0
            self.rest = self.rest or list(m["rest"])
            self.anchor = None
            self.b = [0.0, 0.0]
            self.c[2] = self.c[4] = 0.0
            self.c[5] = 0.1
        q = self.q
        # motion.py takes a long push for the gyroscope's error, too: ours is
        # the one that fits the GPS.
        ox, oy, oz = [a - b for a, b in zip(m["rest"], self.rest)]
        rows = [(r[0], 0, r) for r in m["samples"]] + [(r[0], 1, r) for r in m["accel"]]
        rows.sort(key=lambda r: r[0] * 2 + r[1])
        sx = sy = sz = span = turned = 0.0
        for t, kind, r in rows:
            if kind == 0:
                dt = min(0.1, max(0.0, (t - self._tg) / 1e6))
                self._tg = t
                k = dt * RAD
                x, y, z = r[1] + ox, r[2] + oy, r[3] + oz
                q = motion._qmul(q, motion._qturn(k * x, k * y, k * z))
                turned += k * (abs(x) + abs(y) + abs(z))
            else:
                dt = min(0.1, max(0.0, (t - self._ta) / 1e6))
                self._ta = t
                x, y, z = motion._rotate(q, r[1:])
                sx += x * dt
                sy += y * dt
                sz += z * dt
                span += dt
        n = math.sqrt(q[0] ** 2 + q[1] ** 2 + q[2] ** 2 + q[3] ** 2)
        self.q = tuple([v / n for v in q])
        self._step(self._ta, sx * G, sy * G, span)
        if span:
            # Without a GPS that says what is tilt: over a while, up is where the
            # accelerometer says. (Not soon: a corner pushes sideways for seconds.)
            x, y = sx / span, sy / span
            if (self.last is None or self._ta - self.last > 60000000) and x * x + y * y < 0.01:
                self._lean(span / 8 * x, span / 8 * y)
        self.c[5] = min(0.5, self.c[5] + (1.5 * turned) ** 2 / 30)     # turned over, its own error points elsewhere
        self._still(rows, m["rest"])

    def _lean(self, x, y):
        """Turn the level frame so that a push by (x, y) g goes away."""
        self.q = motion._qmul(motion._qturn(y, -x, 0.0), self.q)

    def _step(self, t, dx=0.0, dy=0.0, span=0.0):
        """On to t, with the pushes felt on the way (m/s, in the level frame)."""
        if self.t is None:
            self.t = t
        dt = (t - self.t) / 1e6
        if dt <= 0:
            return
        self.t = t
        pp, pv, pb, vv, vb, bb = self.c
        p, v, b = self.p, self.v, self.b
        self.yaw_c = min(UNKNOWN, self.yaw_c + (1.0 * RAD) ** 2 * dt)
        self.felt = [self.felt[0] + dx, self.felt[1] + dy]
        if span > 0.5 * dt and self.yaw_c < USABLE:
            s, c = math.sin(self.yaw), math.cos(self.yaw)
            dv = (c * dx - s * dy - b[0] * dt, s * dx + c * dy - b[1] * dt)
            cost = SENSORS ** 2 * dt + self.yaw_c * (dx * dx + dy * dy)
            k = dt
        else:
            dv = (0.0, 0.0)
            cost = BLIND ** 2 * dt
            k = 0.0
        self.p = [p[i] + (v[i] + dv[i] / 2) * dt for i in (0, 1)]
        self.v = [v[i] + dv[i] for i in (0, 1)]
        # v loses k*b, then p gains dt*v
        nvb = vb - k * bb
        nvv = vv - 2 * k * vb + k * k * bb
        npv = pv - k * pb
        self.c = [pp + 2 * dt * npv + dt * dt * nvv, npv + dt * nvv, pb + dt * nvb,
                  nvv + cost, nvb, bb + 0.002 * dt]
        past = self.past
        past.append((t, self.p, self.v, self.felt))
        while past[0][0] < t - 2000000:
            past.pop(0)

    def _still(self, rows, rest):
        """Lying still, slow as it is by all we know: then it stands. (In a train
        that glides along the sensors feel no more than that.)"""
        q = self._quiet
        if q is None:
            q = self._quiet = [rows[-1][0], [99.0] * 6, [-99.0] * 6, [0.0] * 3, 0]
        for _, kind, r in rows:
            for i in (0, 1, 2):
                v = r[i + 1]
                if kind == 0:
                    q[3][i] += v
                    v += rest[i]
                k = 3 * kind + i
                q[1][k] = min(q[1][k], v)
                q[2][k] = max(q[2][k], v)
            if kind == 0:
                q[4] += 1
        if rows[-1][0] - q[0] < 400000:
            return
        self._quiet = None
        far = [b - a for a, b in zip(q[1], q[2])]
        if max(far[3:]) > 0.03 or max(far[:3]) > 1.2 or q[4] < 5:
            return
        rest = [v / q[4] + r for v, r in zip(q[3], rest)]
        if max([abs(v) for v in rest]) < 8:
            self.rest = rest
        if self.slow and self.c[3] < 1 and self.v[0] ** 2 + self.v[1] ** 2 < 1:
            self._correct(1, (-self.v[0], -self.v[1]), 0.0025)

    # --- the GPS ----------------------------------------------------------------
    def _correct(self, what, off, r):
        """The position (what = 0) or the speed (1) is off by that much, says
        somebody whose own error squared is r."""
        pp, pv, pb, vv, vb, bb = self.c
        hp, hv, hb = (pp, pv, pb) if what == 0 else (pv, vv, vb)
        s = (pp if what == 0 else vv) + r
        kp, kv, kb = hp / s, hv / s, hb / s
        for i in (0, 1):
            self.p[i] += kp * off[i]
            self.v[i] += kv * off[i]
            self.b[i] += kb * off[i]
        self.c = [pp - kp * hp, pv - kp * hv, pb - kp * hb, vv - kv * hv, vb - kv * hb, bb - kb * hb]

    def _then(self, t):
        """(p, v, felt) at t, not long ago."""
        a = None
        for e in self.past:
            if e[0] >= t:
                if a is None:
                    break
                k = (t - a[0]) / (e[0] - a[0])
                return [[x + k * (y - x) for x, y in zip(a[i], e[i])] for i in (1, 2, 3)]
            a = e
        return self.p, self.v, self.felt

    def fix(self, g):
        """Take in what the GPS measured. g["t"] says when that was."""
        if not g or not g.get("fix") or g.get("lat") is None:
            return
        t, lat, lon = g["t"], g["lat"], g["lon"]
        if self.last is not None and t <= self.last:
            return
        since = max(1.0, (t - self.last) / 1e6) if self.last else 1.0
        self._step(max(t, self.t or 0))
        self.acc = acc = max(2.0, g.get("acc") or 10.0)
        self.alt = g.get("alt")
        first = self.at is None or self.c[0] > 1e6
        if first:
            self.at = lat, lon
            self.p = [0.0, 0.0]
            self.past = []
            self.c[0], self.c[1], self.c[2] = acc * acc, 0.0, 0.0
        p, v, felt = self._then(t)
        self.last = t

        # the speed first: it is the better measurement by far
        speed, course = g.get("speed"), g.get("course")
        err = max(0.15, g.get("speed_acc") or 0.3)
        gv = None
        if speed is not None:
            if course is not None:
                gv = speed * math.sin(course * RAD), speed * math.cos(course * RAD)
            elif speed < 1:             # too slow for a direction
                gv, err = (0.0, 0.0), err + speed
        if gv:
            if course is not None or speed < 0.3:
                self._align(t, gv, felt, err)
            off = gv[0] - v[0], gv[1] - v[1]
            if off[0] ** 2 + off[1] ** 2 > 25 * (self.c[3] + err * err):
                self._wild += 1         # once is an echo between houses, again is the truth
                if self._wild >= 3:
                    self._wild = 0
                    self.c[3] = 400.0
                    self.c[1] = self.c[4] = 0.0
                    self._ta = None         # and the attitude is not what we think
                    self.yaw_c, self.doubt = UNKNOWN, t
            else:
                self._wild = 0
            if not self._wild:
                self._correct(1, off, err * err)
            self.slow = speed < 0.8
        else:
            self.slow = False
        off = ((lon - self.at[1]) * METRES * math.cos(self.at[0] * RAD) - p[0], (lat - self.at[0]) * METRES - p[1])
        far = off[0] ** 2 + off[1] ** 2
        if far > 25 * (self.c[0] + acc * acc) and far > 10000:
            self.at, self.p, self.past = (lat, lon), [0.0, 0.0], []
            self.c[0], self.c[1], self.c[2] = acc * acc, 0.0, 0.0
        else:
            # one fix is wrong much like the one before: it counts for less
            self._correct(0, off, 6 * acc * acc)
        if self.p[0] ** 2 + self.p[1] ** 2 > 4e6:
            self.at, self.p, self.past = self.where(), [0.0, 0.0], []
        m = self.m
        if m and self.q:
            if m["state"] == "ok" and m["heading"] is not None and (self.doubt is None or t - self.doubt > 120000000):
                e, n, _ = motion.to_world(m["q"], motion.to_phone(self.q, (0, 1, 0)))
                a = math.atan2(-e, n)
                if self.yaw_c > 1:
                    self.yaw, self.yaw_c = a, (20 * RAD) ** 2
                else:
                    self._turn(a, 1.8)
            # what was only tilt: hold the frame straight instead
            s, c = math.sin(self.yaw), math.cos(self.yaw)
            x, y = 0.5 * self.b[0], 0.5 * self.b[1]
            self.b = [x, y]
            x, y = (c * x + s * y) / G, (c * y - s * x) / G
            self._lean(x, y)
            # and it leaned because the gyroscope reads a little wrong
            if self.yaw_c < USABLE:
                k = LEARN / RAD / since
                w = motion.to_phone(self.q, (y, -x, 0.0))
                self.rest = [r - max(-0.1, min(0.1, k * v)) for r, v in zip(self.rest, w)]

    def _turn(self, a, r):
        """The level frame is turned by a, with an error of r squared."""
        off = _wrap(a - self.yaw)
        k = self.yaw_c / (self.yaw_c + r)
        self.yaw = _wrap(self.yaw + k * off)
        self.yaw_c *= 1 - k

    def _align(self, t, gv, felt, err):
        """How the speed changed, against the pushes felt: that must be the same
        direction."""
        a = self.anchor
        if a is None or t - a[0] > 5000000:
            self.anchor = t, gv, felt
            return
        fx, fy = felt[0] - a[2][0], felt[1] - a[2][1]
        n = math.sqrt(fx * fx + fy * fy)
        if n < 1.5:
            return
        self.anchor = t, gv, felt
        gx, gy = gv[0] - a[1][0], gv[1] - a[1][1]
        if not 0.6 * n < math.sqrt(gx * gx + gy * gy) < 1.7 * n:
            return
        r = 2 * err * err / (n * n) + (6 * RAD) ** 2
        angle = _wrap(math.atan2(gy, gx) - math.atan2(fy, fx))
        off = _wrap(angle - self.yaw)
        if self.yaw_c > 1 or off * off > 9 * (self.yaw_c + r):
            if self.yaw_c <= 1:
                self.doubt = t
            if self.yaw_c < USABLE:
                self.c[3] += n * n          # the pushes went the wrong way so far
            self.yaw, self.yaw_c = angle, r
        else:
            self._turn(angle, r)

    # --- what came of it --------------------------------------------------------
    def where(self):
        lat, lon = self.at
        return lat + self.p[1] / METRES, lon + self.p[0] / (METRES * math.cos(lat * RAD))

    def now(self, t):
        """The message, at t."""
        if self.t is None or t - self.t > 200000:
            self._step(t)           # no sensors
        out = {"speed": None, "course": None, "lat": None, "lon": None, "alt": self.alt, "accuracy": None,
               "error": None, "state": "searching", "sats": None}
        if self.last is None:
            return out
        fresh = t - self.last < GONE
        e = math.sqrt(self.c[3])
        if not fresh and e > LOST:
            return out
        out["state"] = "fix" if fresh else "guess"
        out["lat"], out["lon"] = self.where()
        out["accuracy"] = self.acc if fresh else math.sqrt(self.acc ** 2 + self.c[0])
        if e < LOST:
            v = math.sqrt(self.v[0] ** 2 + self.v[1] ** 2)
            out["speed"] = v if v >= STAND else 0.0
            out["error"] = e
            if v >= 0.6 and v > e:
                out["course"] = math.atan2(self.v[0], self.v[1]) / RAD % 360
        return out


class Place:
    def __init__(self):
        self.track = None
        self.subs = []
        self.g = None

    def start(self):
        self.track = Track()
        self.subs = [bus.subscribe("motion", self.on_motion), bus.subscribe("gps", self.on_gps)]

    def stop(self):
        for s in self.subs:
            bus.unsubscribe(s)
        self.subs = []
        self.track = self.g = None

    def on_motion(self, m):
        if self.track:
            self.track.motion(m)

    def on_gps(self, g):
        self.g = g
        # (an old one is kept on the bus: where the phone was when it last looked)
        if self.track and g and g.get("t") and time.ticks_us() - g["t"] < 3000000:
            self.track.fix(g)

    def read(self):
        out = self.track.now(time.ticks_us())
        g = self.g
        if not g or g["state"] in ("no modem", "starting") or g["state"].startswith("error"):
            state = "none"
        elif g["state"] == "off":
            state = "off"
        else:
            state = None
            out["sats"] = g.get("sats_used") if g.get("fix") else g.get("sats_seen")
        if state and out["state"] == "searching":
            out["state"] = state
        return out


place = Place()


def setup():
    services.add("place", EVERY_MS, place.read, start=place.start, stop=place.stop, keep=False)
