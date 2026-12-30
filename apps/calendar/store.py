# Days and events, without anything to draw. A day is a number: days since
# 1 January 1970 (0, a Thursday), so that "in 12 days" is a subtraction.
#
# An event is a dict, as it is kept in the file:
#   id       a number of its own
#   title    text
#   day      the first day, "2026-12-30"
#   at       when it begins, in minutes after midnight; None: all day
#   mins     how long it takes, in minutes; 0: not said
#   repeat   None, "day", "week", "month" or "year"
import json
import os

FILES = ("/data/var/calendar.json", "/run/calendar.json")
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")
REPEATS = (None, "day", "week", "month", "year")


# --- days ----------------------------------------------------------------------

def number(y, m, d):
    """The number of a day."""
    y -= m <= 2
    era = y // 400
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    return era * 146097 + yoe * 365 + yoe // 4 - yoe // 100 + doy - 719468


def date(n):
    """(year, month, day) of a day's number."""
    n += 719468
    era = n // 146097
    doe = n - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    m = mp + (3 if mp < 10 else -9)
    return yoe + era * 400 + (m <= 2), m, doy - (153 * mp + 2) // 5 + 1


def weekday(n):
    """0 is Monday."""
    return (n + 3) % 7


def month_days(y, m):
    return 28 + (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) if m == 2 else 30 if m in (4, 6, 9, 11) else 31


def week(n):
    """The number of the week, as ISO 8601 counts: week 1 has the year's first
    Thursday."""
    thursday = n - weekday(n) + 3
    return (thursday - number(date(thursday)[0], 1, 1)) // 7 + 1


def add_months(y, m, by):
    k = y * 12 + m - 1 + by
    return k // 12, k % 12 + 1


def text(n):
    return "%04d-%02d-%02d" % date(n)


def parse(s):
    y, m, d = [int(v) for v in s.split("-")]
    if not (1 <= m <= 12 and 1 <= d <= month_days(y, m)):
        raise ValueError(s)
    return number(y, m, d)


def distance(n, today):
    """How far away a day is, in words."""
    k = n - today
    if k in (0, 1, -1):
        return ("today", "tomorrow", "yesterday")[k]
    return "in %d days" % k if k > 0 else "%d days ago" % -k


def clock(mins):
    return "%02d:%02d" % (mins // 60 % 24, mins % 60)


# --- events --------------------------------------------------------------------

def _good(e):
    """Whether what the file holds is an event."""
    try:
        parse(e["day"])
        at, mins = e["at"], e["mins"]
        return (isinstance(e["id"], int) and isinstance(e["title"], str) and e["repeat"] in REPEATS
                and (at is None or isinstance(at, int) and 0 <= at < 1440) and isinstance(mins, int) and mins >= 0)
    except (KeyError, ValueError, TypeError, AttributeError):
        return False


def occurrences(e, first, last):
    """The days from first to last on which it takes place. One on the 31st
    is on the last day of a month that has none."""
    start, every = parse(e["day"]), e["repeat"]
    if every is None:
        return [start] if first <= start <= last else []
    if every in ("day", "week"):
        step = 7 if every == "week" else 1
        n = start if start >= first else first + (start - first) % step
        return list(range(n, last + 1, step))
    step = 12 if every == "year" else 1
    y, m, d = date(start)
    y1, m1, _ = date(max(start, first))
    k = ((y1 - y) * 12 + m1 - m) // step * step
    out = []
    while True:
        yy, mm = add_months(y, m, k)
        n = number(yy, mm, min(d, month_days(yy, mm)))
        if n > last:
            return out
        if n >= first and n >= start:
            out.append(n)
        k += step


class Store:
    def __init__(self, files=FILES):
        self.files = files
        self.events = []
        self.seen = None        # the file as it was read or written: (path, size, time)
        self.kept = True        # the last change is in a file that outlives a restart

    def _stamp(self):
        for p in self.files:
            try:
                st = os.stat(p)
                return p, st[6], st[8]
            except OSError:
                pass
        return None

    def load(self):
        """Read the file if it is not the one known; True if it was read. (/data
        comes a moment after the phone's start.)"""
        now = self._stamp()
        if now == self.seen or now is None:
            return False
        try:
            with open(now[0]) as f:
                found = json.load(f)["events"]
            if not isinstance(found, list):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            # not to be written over: somebody may still save something from it
            print("calendar: cannot read", now[0], "- kept as", now[0] + ".bad")
            os.rename(now[0], now[0] + ".bad")
            self.events, self.seen = [], None
            return True
        self.events, self.seen = [e for e in found if _good(e)], now
        return True

    def _save(self):
        self.kept = False
        for p in self.files:
            try:
                with open(p + ".tmp", "w") as f:
                    json.dump({"events": self.events}, f)
                os.rename(p + ".tmp", p)
            except OSError:
                continue
            self.seen = self._stamp()
            self.kept = p == self.files[0]
            return

    def put(self, e):
        """Add an event, or replace the one with its id."""
        self.load()
        if e.get("id") is None:
            e["id"] = max([v["id"] for v in self.events] or [0]) + 1
        self.events = [v for v in self.events if v["id"] != e["id"]] + [e]
        self._save()

    def remove(self, e):
        self.load()
        self.events = [v for v in self.events if v["id"] != e["id"]]
        self._save()

    def between(self, first, last, most=None):
        """What takes place from the day first to the day last, in order:
        [(day, event)]; those of a whole day come first on it."""
        out = []
        for e in self.events:
            for n in occurrences(e, first, last):
                out.append((n, -1 if e["at"] is None else e["at"], e["id"], e))
        out.sort(key=lambda v: v[:3])
        return [(v[0], v[3]) for v in out[:most]]
