# Base services: what the phone knows about itself, published on the bus.
#
#   topic     value                                          read every
#   time      time.localtime(), on the second                1 s
#   battery   sysinfo.battery()                              10 s
#   wifi      sysinfo.wifi()                                 3 s
#   gps       the GPS daemon's state (/run/gps.json)         0.25 s
#   cell      sysinfo.cell(): SIM, operator, signal          2 s
#   system    sysinfo.system(): uptime, load, memory         3 s
#   storage   sysinfo.storage(): /data mounted, size, free   5 s
#   light     ambient light in lux, or None                  3 s
#   side      which side of the phone points up              0.1 s
#   motion    how it is held and turned (posture.py)         33 ms
#   place     where it is and how fast it moves (place.py)   0.1 s
#
# A service works only while its topic has a subscriber (bus.demand): nobody
# looking at the battery level, nobody reading it. The same switches hardware:
# GPS tracks while somebody subscribes to "gps", and for LINGER_GPS seconds
# longer, so that walking through a few panes does not restart the search.
#
# A message goes out when the value changed, not on every reading.
#
#   import services
#   services.add("steps", 1000, read_steps, start=sensor_on, stop=sensor_off)
#
# The shell calls run() in its loop and flush() before the phone sleeps. With the
# display dark it goes on while an app keeps the phone awake (ctx.stay_awake),
# for those who subscribed with background=True.
import os
import time

import bus
import sysinfo

LINGER_GPS = 120

_all = {}
_NEVER = object()
SAME = object()     # read() has nothing new to say


class Service:
    def __init__(self, topic, every, read, start, stop, linger, align, keep):
        self.topic = topic
        self.every = every      # ms between two readings
        self.read = read
        self.start = start
        self.stop = stop
        self.linger = linger    # ms the hardware stays on after the last subscriber
        self.align = align      # read on the second, not every ms after the last
        self.keep = keep        # its last value still holds after it stopped
        self.on = False
        self.due = 0
        self.stop_at = None     # ticks_ms when a lingering service stops
        self.value = _NEVER


def add(topic, every, read, start=None, stop=None, linger=0, align=False, keep=True):
    """Publish read()'s value on the topic, every that many milliseconds while
    somebody subscribes. start() and stop() switch what it reads from. With
    keep=False the last value goes when the service stops: who subscribes later
    is not told what is long past."""
    s = _all[topic] = Service(topic, every, read, start, stop, linger, align, keep)
    if bus.wanted(topic):
        _demand(topic, True)
    return s


def _call(s, fn):
    if fn is None:
        return
    try:
        fn()
    except Exception as e:
        print("service %s: %r" % (s.topic, e))


def _stop(s):
    s.on = False
    s.stop_at = None
    _call(s, s.stop)
    if not s.keep:
        s.value = _NEVER
        bus.forget(s.topic)


def _demand(topic, wanted):
    s = _all.get(topic)
    if s is None:
        return
    now = time.ticks_ms()
    if wanted:
        s.stop_at = None
        if not s.on:
            s.on = True
            _call(s, s.start)
        s.due = now             # a new subscriber: read at once
    elif s.on:
        if s.linger:
            s.stop_at = time.ticks_add(now, s.linger)
        else:
            _stop(s)


def poke(topic):
    """Read a topic now: something changed it."""
    s = _all.get(topic)
    if s and s.on:
        s.due = time.ticks_ms()


def run():
    """Read what is due and publish what changed. Returns the milliseconds
    until the next reading, or None when no service runs."""
    now = time.ticks_ms()
    wait = None
    for s in _all.values():
        if not s.on:
            continue
        if s.stop_at is not None:
            # nobody listens: only the hardware is still on
            w = time.ticks_diff(s.stop_at, now)
            if w <= 0:
                _stop(s)
                continue
        else:
            w = time.ticks_diff(s.due, now)
            if w <= 0:
                try:
                    value = s.read()
                except Exception as e:
                    print("service %s: %r" % (s.topic, e))
                    value = None
                if value is not SAME and (s.value is _NEVER or value != s.value):
                    s.value = value
                    bus.publish(s.topic, value)
                if s.align:
                    w = s.every - int(time.time_ns() // 1000000) % s.every
                else:
                    w = s.every
                s.due = time.ticks_add(now, w)
        if wait is None or w < wait:
            wait = w
    return wait


def flush():
    """Stop the services nobody subscribes to now, without their linger: the
    phone goes to sleep."""
    for s in _all.values():
        if s.on and s.stop_at is not None:
            _stop(s)


# --- the base services ---------------------------------------------------------

def _gps_cmd(cmd):
    try:
        import gps
        gps._write_cmd(cmd)     # gpsd.py picks it up within 2 s
    except (ImportError, OSError):
        pass


CELL_ON = "/run/cell.on"        # gpsd.py asks the modem while it exists


def _cell_on():
    try:
        open(CELL_ON, "w").close()
    except OSError:
        pass


def _cell_off():
    try:
        os.remove(CELL_ON)
    except OSError:
        pass


def _lux():
    try:
        import als
        return als.lux()
    except Exception:
        return None


def setup():
    bus.demand = _demand
    add("time", 1000, time.localtime, align=True)
    add("battery", 10000, sysinfo.battery)
    add("wifi", 3000, lambda: sysinfo.wifi(time.time()))
    add("gps", 250, sysinfo.gps, start=lambda: _gps_cmd("start"), stop=lambda: _gps_cmd("stop"),
        linger=LINGER_GPS * 1000)
    _cell_off()                 # one left behind by a crash
    add("cell", 2000, lambda: sysinfo.cell(time.time()), start=_cell_on, stop=_cell_off)
    add("system", 3000, sysinfo.system)
    add("storage", 5000, sysinfo.storage)
    add("light", 3000, _lux)
    import posture
    posture.setup()
    import place
    place.setup()
