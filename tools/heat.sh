#!/bin/sh
# The phone's temperature log (system/heat.py): fetch it to build/heat.csv and
# sum it up by app: how long, how hot, how often the heat slowed it down.
#   tools/heat.sh          the whole log
#   tools/heat.sh 2h       only its last 2 hours (or 30m, 3d)
set -eu
. "$(dirname "$0")/env.sh"
mkdir -p "$repo/build"
phone_run 'cat /data/var/heat.csv.1 /data/var/heat.csv 2>/dev/null; true' > "$repo/build/heat.csv"
python3 - "$repo/build/heat.csv" "${1:-}" <<'P'
import collections, csv, datetime, sys
rows = []
for r in csv.DictReader(open(sys.argv[1])):
    try:
        r["t"] = datetime.datetime.strptime(r["time"], "%Y-%m-%d %H:%M:%S")
        r["c"] = float(r["chip_c"]) if r["chip_c"] else None
        r["ma"] = -int(r["battery_ma"]) if r["battery_ma"] else None
        rows.append(r)
    except (ValueError, TypeError, KeyError):
        pass                    # the second file's head, or half a line
if not rows:
    sys.exit("the log is empty (the first lines come after two minutes)")
if sys.argv[2]:
    n, unit = int(sys.argv[2][:-1]), {"m": "minutes", "h": "hours", "d": "days"}[sys.argv[2][-1]]
    rows = [r for r in rows if r["t"] >= rows[-1]["t"] - datetime.timedelta(**{unit: n})]
apps = collections.OrderedDict()
for a, b in zip(rows, rows[1:] + rows[-1:]):
    s = (b["t"] - a["t"]).total_seconds()
    if not 0 <= s <= 90:        # the phone slept, was off, or its clock was set
        s = 0
    x = apps.setdefault((a["app"], a["level"]), {"s": 0, "cs": 0, "max": None, "slow": 0, "ma": []})
    x["s"] += s
    if a["c"] is not None:
        x["cs"] += a["c"] * s
        x["max"] = max(x["max"] or 0, a["c"])
    x["slow"] += a["why"] == "hot"
    if a["ma"] is not None:
        x["ma"].append(a["ma"])
print("%s to %s, %d lines, in build/heat.csv" % (rows[0]["time"], rows[-1]["time"], len(rows)))
print("%-12s %-7s %8s %8s %8s %8s %14s" % ("app", "cpu", "minutes", "mean C", "most C", "slowed", "battery out mA"))
for (app, level), x in sorted(apps.items(), key=lambda v: -(v[1]["max"] or 0)):
    print("%-12s %-7s %8.1f %8s %8s %8d %14s" % (app, level, x["s"] / 60, "%.0f" % (x["cs"] / x["s"]) if x["s"] else "-",
          "%.0f" % x["max"] if x["max"] else "-", x["slow"], "%d" % (sum(x["ma"]) / len(x["ma"])) if x["ma"] else "-"))
P
