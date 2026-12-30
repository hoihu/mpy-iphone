#!/usr/bin/env python3
"""The calendar's days and events, against Python's own: tests/test_store.py"""
import datetime
import importlib.util
import json
import os
import tempfile

here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("store", here + "/../store.py")
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)

epoch = datetime.date(1970, 1, 1)
for n in range(-40000, 80000):
    d = epoch + datetime.timedelta(days=n)
    assert s.date(n) == (d.year, d.month, d.day) and s.number(d.year, d.month, d.day) == n, d
    assert s.weekday(n) == d.weekday() and s.week(n) == d.isocalendar()[1], d
    assert s.parse(s.text(n)) == n
    assert (d + datetime.timedelta(days=1)).day == 1 or d.day < s.month_days(d.year, d.month)
assert s.add_months(2026, 12, 1) == (2027, 1) and s.add_months(2026, 1, -1) == (2025, 12)
for bad in ("2026-02-29", "2026-13-01", "x", "2026-1"):
    try:
        s.parse(bad)
    except ValueError:
        continue
    raise SystemExit("took " + bad)


def ev(day, repeat=None, at=None, **k):
    return dict({"id": None, "title": "t", "day": day, "at": at, "mins": 0, "repeat": repeat}, **k)


def days(e, a, b):
    return [s.text(n) for n in s.occurrences(e, s.parse(a), s.parse(b))]


assert days(ev("2026-12-30"), "2026-12-01", "2026-12-31") == ["2026-12-30"]
assert days(ev("2026-12-30"), "2027-01-01", "2027-12-31") == []
assert days(ev("2026-12-30", "week"), "2027-01-01", "2027-01-14") == ["2027-01-06", "2027-01-13"]
assert days(ev("2026-12-30", "day"), "2026-12-01", "2027-01-01") == ["2026-12-30", "2026-12-31", "2027-01-01"]
assert days(ev("2026-01-31", "month"), "2026-02-01", "2026-04-30") == ["2026-02-28", "2026-03-31", "2026-04-30"]
assert days(ev("2024-02-29", "year"), "2025-01-01", "2028-12-31") == ["2025-02-28", "2026-02-28", "2027-02-28", "2028-02-29"]
assert days(ev("2026-12-30", "year"), "2020-01-01", "2027-12-31") == ["2026-12-30", "2027-12-30"]
assert days(ev("2026-05-10", "year"), "2027-05-11", "2028-05-09") == []
# week by week, nothing is missed or told twice
for rep in s.REPEATS:
    e = ev("2026-01-31", rep)
    a, b = s.parse("2025-06-01"), s.parse("2029-06-01")
    bits = [n for k in range(a, b, 7) for n in s.occurrences(e, k, min(b - 1, k + 6))]
    assert bits == s.occurrences(e, a, b - 1), rep

with tempfile.TemporaryDirectory() as t:
    files = (t + "/data/calendar.json", t + "/run.json")
    st = s.Store(files)
    assert not st.load()
    st.put(ev("2026-12-30", at=600, title="B"))
    assert not st.kept                              # no /data yet: only for now
    os.mkdir(t + "/data")
    st.put(ev("2026-12-30", title="A"))
    assert st.kept
    again = s.Store(files)
    assert again.load() and not again.load()
    got = again.between(s.parse("2026-12-01"), s.parse("2026-12-31"))
    assert [e["title"] for _, e in got] == ["A", "B"]
    changed = dict(got[0][1], title="C")
    again.put(changed)
    assert len(again.events) == 2 and again.between(0, 99999, 1)[0][1]["title"] == "C"
    again.remove(changed)
    assert [e["title"] for e in again.events] == ["B"]
    # one bad event does not take the others along; a broken file is kept
    json.dump({"events": again.events + [{"id": 9}, 5, ev("2026-02-30", id=7)]}, open(files[0], "w"))
    third = s.Store(files)
    assert third.load() and len(third.events) == 1
    open(files[0], "w").write("{broken")
    assert third.load() and third.events == [] and open(files[0] + ".bad").read() == "{broken"
print("ok")
