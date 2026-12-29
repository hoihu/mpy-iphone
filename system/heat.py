# How fast the CPUs may run: what the app in front needs, and no more than the
# chip's temperature allows. Linux's governor finds the clock for the load, but
# nothing in the kernel keeps this chip from getting too hot. With both CPUs
# busy at 1.4 GHz it gains a degree a second and draws more current the hotter
# it is (1.1 A, a minute later 3.6 A), until the voltage breaks down and the
# phone resets. The same work at 840 MHz stays below 60 degrees.
#
# An app says what it needs, in its manifest or while it runs:
#
#   APP = {"title": "Rear LED", "cpu": "low"}      # system/apps/*.py
#   "cpu": "medium"                                # a package's app.json
#   self.ctx.cpu("high")                           # from now on; None: as in the manifest
#
#   level     at most    both CPUs busy, on this phone
#   least      300 MHz   with the display off: the shell asks for it, and the
#                        CPUs go into the sleep at the lowest voltage
#   low        600 MHz   for what mostly stands still
#   medium     840 MHz   stays at about 57 degrees, however long
#   high      1128 MHz   about 71 degrees after a minute
#   full      1392 MHz   too hot after 35 s, then throttled. What apps get
#                        that say nothing: right for short bursts
#
# It is a limit, not a speed: the governor still goes down when there is little
# to do. Twice the clock is more than twice the current, so an app that is as
# smooth with less should say so.
#
# This file is both ends of it. The shell calls start() and want(). The rest is
# a process of its own (micropython heat.py), so that a shell that hangs or has
# died does not take the protection with it:
#   - it reads the two sensors on the chip every 5 s, from 55 degrees every 2 s
#   - from HOT on it takes the limit down step by step, below COOL up again
#   - it publishes through /run/heat.json (the topic "heat"): the temperature,
#     the limit, and whether that is because of the heat
#   - it logs to /data/var/heat.csv: a line every 30 s, whenever the app or the
#     limit changes, and every reading while it is hot. tools/heat.sh fetches
#     and sums it up
import json
import os
import select
import sys
import time

LEVELS = {"least": 300, "low": 600, "medium": 840, "high": 1128, "full": 1392}       # MHz
DEFAULT = "full"

HOT, COOL = 80, 70          # degrees: a step down at each reading from there, a step up below
VERY_HOT, FLOOR = 90, 600   # from there at once to this (MHz)
TOO_HOT = 95                # and to the lowest there is
WARM = 55                   # look more often
EVERY_MS, WARM_MS = 5000, 2000
DARK_MS = 30000             # and seldom with the display off
DARK = "dark"               # who asks then

LOG_S = 30
LOG_HOT = 75                # every reading is logged from there, and at once
LOG_FLUSH_S = 120           # else the lines are kept this long: the flash is spared
LOG_MAX = 1 << 20           # bytes; then a new file, the one before is kept
LOG = "/data/var/heat.csv"
LOG_HEAD = "time,app,level,chip_c,limit_mhz,clock_mhz,battery_c,battery_ma,why\n"

ASK = "/run/heat.ask"       # the shell writes "LEVEL APP" lines
STATE = "/run/heat.json"
PID = "/run/heat.pid"
CPU = "/sys/devices/system/cpu/cpufreq/policy0/"
BATTERY = "/sys/class/power_supply/battery/"


def _read(path, default=None):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


# --- the shell's end --------------------------------------------------------------

_ask = None
_said = None


def running():
    pid = _read(PID)
    return bool(pid) and "heat.py" in (_read("/proc/%s/cmdline" % pid) or "")


def start():
    """Start the daemon, in place of one that may be left from before."""
    global _ask, _said
    if _read(CPU + "scaling_max_freq") is None:
        return
    if running():
        os.system("kill " + _read(PID))
    try:
        os.stat(ASK)
    except OSError:
        os.system("mkfifo -m 600 " + ASK)
    # both ways: neither end waits for the other, or ends when the other does
    _ask = _ask or open(ASK, "r+b")
    here = __file__.rsplit("/", 1)[0] if "/" in __file__ else "."
    os.system("micropython -X heapsize=256K %s/heat.py >/run/heat.log 2>&1 </dev/null & echo $! >%s" % (here, PID))
    _said = None


def want(level, app="-"):
    """The app in front needs this much. Cheap when nothing has changed."""
    global _said
    if _ask is None or (level, app) == _said:
        return
    if _said is not None and not running():
        print("heat: the daemon has died, another one")
        start()
    _said = (level, app)
    _ask.write(("%s %s\n" % (level if level in LEVELS else DEFAULT, app)).encode())


def state():
    """What the daemon last said: {"chip": degrees or None, "limit": MHz,
    "throttled": bool, "app": who, "level": what it asked for}; or None."""
    try:
        with open(STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# --- the daemon -------------------------------------------------------------------

class Limit:
    """The clock's limit, from what is wanted and the temperatures seen."""

    def __init__(self, steps):
        self.steps = sorted(steps)          # the clocks there are, MHz
        self.top = len(self.steps) - 1
        self.wanted = self.top
        self.heat = self.top                # the highest step the heat allows

    def _step(self, mhz):
        """The highest step that is not above mhz."""
        return max([i for i, s in enumerate(self.steps) if s <= mhz] or [0])

    def want(self, level):
        self.wanted = self._step(LEVELS.get(level, LEVELS[DEFAULT]))

    def feel(self, t):
        """A new temperature, or None: the sensors do not answer."""
        if t is None:
            self.heat = min(self.heat, self._step(LEVELS["medium"]))        # to be on the safe side
        elif t >= TOO_HOT:
            self.heat = 0
        elif t >= VERY_HOT:
            self.heat = min(self.heat, self._step(FLOOR))
        elif t >= HOT:
            self.heat = max(min(self.heat, self._step(FLOOR)), min(self.heat, self.wanted) - 1)
        elif t < COOL and self.heat < self.top:
            self.heat += 1

    @property
    def throttled(self):
        return self.heat < self.wanted

    @property
    def mhz(self):
        return self.steps[min(self.heat, self.wanted)]


class Sensors:
    """The A8's two temperature sensors (Apple's device tree: tempsensor0 and
    1, "PMGR SOC Die Temp Sensor"; what the registers do is known from the
    A9's, drivers/thermal/apple_s8003_thermal.c)."""

    BASE = 0x20E02B000
    AT = ((0x00, 0x04, 0x18), (0x44, 0x48, 0x5C))       # control: set, clear; the reading
    COLLECT = 8

    def __init__(self):
        self.mem = None
        if "apple,t7000" in (_read("/proc/device-tree/compatible") or ""):      # no other chip has them there
            import machine
            self.mem = machine.mem32

    def read(self):
        """Degrees: the hotter of the two, or None."""
        if self.mem is None:
            return None
        out = None
        for on, off, value in self.AT:
            self.mem[self.BASE + off] = self.COLLECT        # hold what was collected since the last time,
            v = self.mem[self.BASE + value]
            self.mem[self.BASE + on] = self.COLLECT         # and go on collecting
            t = v & 0x7FFF
            t = (t - 0x8000 if t & 0x4000 else t) / 64
            if v & 0x80000000 and -40 < t < 150 and (out is None or t > out):
                out = t
        return out


class Log:
    def __init__(self):
        self.lines = []
        self.at = self.flushed = -100000        # seconds since the start
        self.most = None                        # the highest temperature since the last line

    def add(self, now, t, why, row):
        """One reading. It becomes a line if it is time, hot, or there is a why."""
        if t is not None and (self.most is None or t > self.most):
            self.most = t
        hot = t is not None and t >= LOG_HOT
        if why or hot or now - self.at >= LOG_S:
            d = time.localtime()
            head = "%04d-%02d-%02d %02d:%02d:%02d" % d[:6]
            self.lines.append("%s,%s,%s\n" % (head, row(self.most), why))
            self.at = now
            self.most = None
        if self.lines and (hot or now - self.flushed >= LOG_FLUSH_S or len(self.lines) > 200):
            self.flush(now)

    def flush(self, now):
        if not self.lines or _read("/run/storage.state") != "ready":
            del self.lines[:-200]               # /data is not there (yet)
            return
        try:
            try:
                size = os.stat(LOG)[6]
            except OSError:
                size = 0
            if size > LOG_MAX:
                os.rename(LOG, LOG + ".1")
                size = 0
            with open(LOG, "a") as f:
                f.write(("" if size else LOG_HEAD) + "".join(self.lines))
        except OSError as e:
            print("log:", e)
        self.lines = []
        self.flushed = now


def _int(path, unit):
    try:
        return "%d" % round(int(_read(path)) / unit)
    except (TypeError, ValueError):
        return ""


def serve():
    limit = Limit([int(v) // 1000 for v in _read(CPU + "scaling_available_frequencies").split()])
    sensors, log = Sensors(), Log()
    ask = open(ASK, "r+b")
    poll = select.poll()
    poll.register(ask, select.POLLIN)
    level, app, last, t, due = DEFAULT, "-", None, None, 0
    t0 = time.ticks_ms()
    secs = 0
    while True:
        now = time.ticks_ms()
        secs += time.ticks_diff(now, t0) / 1000
        t0 = now
        why = ""
        if poll.poll(0):
            level, _, new = ask.readline().decode().strip().partition(" ")
            if poll.poll(0):
                continue                        # only the last one counts
            why = "app" if new != app else "level"
            app = new
            limit.want(level)
        if time.ticks_diff(now, due) >= 0:
            t = sensors.read()
            limit.feel(t)
            due = time.ticks_add(now, WARM_MS if t is None or t >= WARM or limit.throttled else DARK_MS if app == DARK else EVERY_MS)
        mhz = limit.mhz
        if mhz != last:
            with open(CPU + "scaling_max_freq", "w") as f:
                f.write(str(mhz * 1000))
            if not why:
                why = "hot" if last is not None and mhz < last else "cool"
            last = mhz
        with open(STATE + ".new", "w") as f:
            json.dump({"chip": t if t is None else round(t), "limit": mhz, "throttled": limit.throttled, "app": app, "level": level}, f)
        os.rename(STATE + ".new", STATE)
        log.add(secs, t, why, lambda most: ",".join((
            app, level, "" if most is None else "%.1f" % most, str(mhz), _int(CPU + "scaling_cur_freq", 1000),
            _int(BATTERY + "temp", 10), _int(BATTERY + "current_now", 1000))))
        if app == DARK:
            log.flush(secs)                     # the phone may go to sleep, or off
        poll.poll(max(1, time.ticks_diff(due, time.ticks_ms())))


if __name__ == "__main__":
    serve()
