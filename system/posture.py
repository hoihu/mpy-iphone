# How the phone is held, for every app at once: the services behind the topics
# "side" and "motion" (motion.py does the arithmetic).
#
#   side     the side that points up: "top", "right", "bottom" or "left", at
#            every change. Lying flat it stays what it was. None: no sensors
#   motion   30 times a second, a dict (None without the sensors):
#       up        where up is, on the phone's axes (motion.py): (0, 1, 0) upright
#       rate      how it turns, degrees per second about x, y, z
#       heading   degrees clockwise from magnetic north, or None
#       state     of the compass: "learning", "ok" or "disturbed"
#       q         the whole attitude: motion.to_world(q, v), motion.to_phone(q, v)
#       samples   every reading of the gyroscope since the last message, 50 a
#                 second, its error taken off: [(t_us, x, y, z), ...]
#       accel     and of the accelerometer, in g, as it is
#       rest      what the gyroscope reads at rest, as taken off
#       progress, strength, field    of the compass, see motion.Orientation
#
#   self.subscribe("side", self.on_side)
#
# The sensors run while somebody subscribes; without "motion" the compass stays
# off. They can be streamed only once. Who opens a motion.Stream of its own gets
# it: this steps aside, goes on with single readings (no heading then) and takes
# the sensors back when they are free.
import math
import time

import motion
import services

SIDE_MS = 100
MOTION_MS = 33
AGAIN_MS = 5000     # until it looks whether the sensors are free again

FLAT = 0.3          # less of "up" along the glass (17 degrees off lying flat): no side is up
STAY = 55           # degrees off its middle until another side takes over: 45 is half way
SIDES = ("top", "right", "bottom", "left")      # clockwise


def side(up, last=None):
    """The side for "up" on the phone's axes; the last one where it is not clear."""
    x, y = up[0], up[1]
    if x * x + y * y < FLAT * FLAT:
        return last
    a = math.atan2(x, y) * 180 / math.pi        # 0: the top, 90: the right side
    if last is not None and abs((a - 90 * SIDES.index(last) + 180) % 360 - 180) < STAY:
        return last
    return SIDES[int((a + 45) % 360 // 90)]


class Posture:
    def __init__(self):
        self.wants = set()      # the topics somebody listens to
        self.o = None           # motion.Orientation, while the sensors are ours
        self.f = None           # motion.Fusion for single readings, while they are not
        self.again = 0
        self.side = None        # kept when nobody listens: the best guess at the start
        self.samples = []
        self.accel = []
        self.there = True       # there are sensors

    def start(self, topic):
        self.wants.add(topic)
        motion.lend = self.lend
        if self.o:
            self.o.use_compass("motion" in self.wants)
        else:
            self.open()

    def stop(self, topic):
        self.wants.discard(topic)
        self.samples = []
        self.accel = []
        if not self.wants:
            self.close()
        elif self.o:
            self.o.use_compass("motion" in self.wants)

    def open(self):
        self.again = time.ticks_add(time.ticks_ms(), AGAIN_MS)
        compass = "motion" in self.wants
        try:
            if not motion.free("gyro", "accel", *(("compass",) if compass else ())):
                raise OSError(motion.EBUSY)
            self.o = motion.Orientation(compass=compass)
            self.f = None
            self.there = True
        except OSError:         # somebody else has them, or there are none
            if self.f is None:
                self.f = motion.Fusion()

    def close(self):
        o, self.o, self.f = self.o, None, None
        if o:
            o.close()

    def lend(self):
        """Somebody wants a sensor for itself. True if it was ours."""
        if not self.o:
            return False
        self.close()
        self.f = motion.Fusion()
        self.again = time.ticks_add(time.ticks_ms(), AGAIN_MS)
        return True

    def take(self):
        """Take in what the sensors measured. Returns the arithmetic's state."""
        if not self.o and time.ticks_diff(time.ticks_ms(), self.again) >= 0:
            self.open()
        if self.o:
            try:
                rows = self.o.update()
                if "motion" in self.wants:
                    self.samples += rows
                    self.accel += self.o.pushes
                return self.o
            except OSError as e:
                print("motion:", e)
                self.lend()
        a, g, t = motion.accel(), motion.gyro(), time.ticks_us()
        self.there = a is not None
        self.f.feed([(t,) + a] if a else (), [(t,) + g] if g else ())
        if g and "motion" in self.wants:
            self.samples.append((t,) + self.f.rate)
            if a:
                self.accel.append((t,) + a)
        return self.f

    def read_side(self):
        f = self.take()
        if not self.there:
            return None
        if f.up:
            self.side = side(f.up, self.side)
        return self.side or services.SAME       # (flat from the start: not known yet)

    def read_motion(self):
        f = self.take()
        samples, self.samples = self.samples, []
        accel, self.accel = self.accel, []
        if not self.there:
            return None
        if not f.up:
            return services.SAME                # the first reading is on its way
        return {"up": f.up, "rate": f.rate, "heading": f.heading, "state": f.state, "q": f.q, "samples": samples,
                "accel": accel, "rest": f.rest, "progress": f.progress, "strength": f.strength, "field": f.field}

    def relearn(self):
        """Forget the phone's own magnets and find them again."""
        if self.o:
            self.o.relearn()


posture = Posture()
relearn = posture.relearn


def setup():
    p = posture
    services.add("side", SIDE_MS, p.read_side, start=lambda: p.start("side"), stop=lambda: p.stop("side"))
    services.add("motion", MOTION_MS, p.read_motion, start=lambda: p.start("motion"), stop=lambda: p.stop("motion"),
                 keep=False)
