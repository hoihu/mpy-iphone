# system/heat.py: the limit it sets, on a made-up chip that behaves like the
# phone's (measured 2026-12-29: hotter means more current means hotter), its
# log, and the daemon itself in a made-up /sys. Run by tools/test-heat.sh.
import json
import os
import sys
import time

import heat

D = sys.argv[1]
STEPS = [300, 396, 600, 840, 1128, 1392]
bad = 0


def check(what, ok):
    global bad
    print("ok  " if ok else "BAD ", what)
    bad += not ok


# --- the limit alone
m = heat.Limit(STEPS)
check("at first all there is", m.mhz == 1392 and not m.throttled)
for level, mhz in heat.LEVELS.items():
    m.want(level)
    check("%s is %d MHz" % (level, mhz), m.mhz == mhz)
m.want("nonsense")
check("an unknown level is full", m.mhz == 1392)
m.want("medium")
m.feel(81)
check("hot at medium: a step below medium", m.mhz == 600 and m.throttled)
for i in range(9):
    m.feel(85)
check("while it is hot, not below %d" % heat.FLOOR, m.mhz == heat.FLOOR)
m.feel(96)
check("too hot: the lowest", m.mhz == 300)
m.feel(75)
check("between COOL and HOT nothing changes", m.mhz == 300)
m.feel(60)
check("cooler: a step up", m.mhz == 396)
for i in range(9):
    m.feel(60)
check("cool: all it wants", m.mhz == 840 and not m.throttled)
m.want("full")
m.feel(91)
check("very hot: at once to the floor", m.mhz == heat.FLOOR)
m = heat.Limit(STEPS)
m.feel(None)
check("no temperature: medium", m.mhz == 840)

# --- on a chip that runs away: watts by clock (both CPUs busy), more with the heat
WATTS = {300: 0.5, 396: 0.65, 600: 1.0, 840: 1.5, 1128: 2.6, 1392: 4.6}


def run(level, seconds, control=True):
    m = heat.Limit(STEPS)
    m.want(level)
    t, top, due, clocks = 40.0, 0, 0, 0
    for s in range(seconds):
        w = WATTS[m.mhz if control else heat.LEVELS[level]] * 2.7 ** ((t - 40) / 60)
        t += (w * 11 - (t - 38)) / 45        # settles 11 degrees up per watt
        top = max(top, t)
        if t > 150:
            break
        if s >= due:
            m.feel(t)
            due = s + (2 if t >= heat.WARM or m.throttled else 5)
        clocks += m.mhz
    return t, top, clocks / seconds


t, top, mhz = run("full", 120, control=False)
check("(the made-up chip runs away without control: %.0f degrees)" % top, top > 150)
t, top, mhz = run("full", 3600)
check("an hour at full: at most %.0f degrees, %d MHz on average" % (top, mhz), top < 95 and mhz > 800)
t, top, mhz = run("medium", 3600)
check("an hour at medium: at most %.0f degrees, %d MHz" % (top, mhz), top < heat.HOT and mhz == 840)

# --- the log
heat.LOG = D + "/heat.csv"
heat_read, state = heat._read, ["starting"]
heat._read = lambda p, d=None: state[0] if p == "/run/storage.state" else heat_read(p, d)
log = heat.Log()
row = lambda most: "app,full,%.1f" % most
log.add(0, 40, "app", row)
log.add(500, 41, "", row)
check("nothing is written while /data is not there", not os.listdir(D))
state[0] = "ready"
log.add(505, 47, "", row)
log.add(510, 42, "", row)
log.add(1000, 41, "", row)
lines = open(heat.LOG).read().split("\n")
check("a line every 30 s, with the most since the last", len(lines) == 5 and lines[3].endswith("full,47.0,"))
check("a head at the top", lines[0] + "\n" == heat.LOG_HEAD)
log.add(1001, 78, "", row)
check("hot: written at once", ",78.0," in open(heat.LOG).read())
heat.LOG_MAX = 100
log.add(2000, 41, "", row)
check("a full log is put aside", os.listdir(D) and len(open(heat.LOG).read().split("\n")) == 3 and os.stat(heat.LOG + ".1"))

# --- the daemon, in a made-up /sys, without sensors (that is not an iPhone 6 here)
heat._read = heat_read
S = D + "/sys/"
os.mkdir(S)
for n, v in (("scaling_available_frequencies", "300000 396000 600000 840000 1128000 1392000 "),
             ("scaling_max_freq", "1392000"), ("scaling_cur_freq", "300000")):
    with open(S + n, "w") as f:
        f.write(v)
with open(D + "/d.py", "w") as f:
    f.write("import heat\nheat.CPU = %r\nheat.serve()\n" % S)
os.system("mkfifo %s; micropython -X heapsize=256K %s/d.py >%s/out 2>&1 & echo $! >%s" % (heat.ASK, D, D, heat.PID))
ask = open(heat.ASK, "r+b")
heat.CPU = S


def limit_is(mhz):
    for i in range(40):
        time.sleep_ms(50)
        if open(S + "scaling_max_freq").read() == str(mhz * 1000):
            return True
    return False


check("the daemon: without sensors, medium", limit_is(840))
ask.write(b"full a\nlow torch\n")
check("the last thing said counts", limit_is(600))
s = heat.state()
check("what it publishes: %s" % s, s and s["limit"] == 600 and s["app"] == "torch" and s["chip"] is None and not s["throttled"])
print(open(D + "/out").read(), end="")
os.system("kill $(cat %s)" % heat.PID)
sys.exit(1 if bad else 0)
