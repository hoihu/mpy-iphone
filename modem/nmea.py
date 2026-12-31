# The GPS receiver's NMEA sentences, put together to one dict a second for
# gpsd.py. This receiver ends each second with GPRMC.
#
#   e = Epoch()
#   e.feed("$GPGGA,...*66")     # None, or at the last one of a second:
#       fix (bool), lat, lon (degrees), alt (m), acc (m, estimated),
#       speed (m/s), course (degrees from true north; None when hardly moving),
#       speed_acc (m/s), sats_used, sats_seen, utc ("hhmmss.ss")
#   What is not known is None.

KNOT = 0.514444
NONE = {"fix": False, "lat": None, "lon": None, "alt": None, "acc": None, "speed": None, "course": None,
        "speed_acc": None, "sats_used": None, "sats_seen": None, "utc": None}


def coord(value, hemi):
    if not value:
        return None
    dot = value.index(".")
    c = float(value[:dot - 2]) + float(value[dot - 2:]) / 60
    return -c if hemi in ("S", "W") else c


def number(s):
    return float(s) if s else None


def good(line):
    """Its checksum is right."""
    try:
        body, sum_ = line[1:].split("*")
        n = 0
        for c in body.encode():
            n ^= c
        return line[0] == "$" and n == int(sum_[:2], 16)
    except (ValueError, IndexError):
        return False


class Epoch:
    def __init__(self):
        self.seen = {}          # GP, GL, ...: satellites in view
        self.now = dict(NONE)

    def feed(self, line):
        if not good(line):
            return None
        p = line.split("*")[0].split(",")
        now = self.now
        if p[0] == "$PQXFI" and len(p) > 9:         # Qualcomm's own: with the errors
            now["acc"], now["speed_acc"] = number(p[7]), number(p[9])
            return None
        kind = p[0][3:]
        if kind == "GGA" and len(p) > 9:
            now["fix"] = int(p[6] or 0) > 0 and bool(p[2] and p[4])
            now["sats_used"] = int(p[7] or 0)
            if now["fix"]:
                now["lat"], now["lon"], now["alt"] = coord(p[2], p[3]), coord(p[4], p[5]), number(p[9])
                if now["acc"] is None and p[8]:
                    now["acc"] = 5 * float(p[8])    # the usual rule of thumb
        elif kind == "GSV" and len(p) > 3:
            self.seen[p[0][1:3]] = int(p[3] or 0)
        elif kind == "RMC" and len(p) > 8:
            now["utc"] = p[1] or None
            if p[2] == "A":
                now["speed"] = float(p[7]) * KNOT if p[7] else None
                now["course"] = number(p[8])
            if self.seen:
                now["sats_seen"] = sum(self.seen.values())
            self.now, self.seen = dict(NONE), {}
            return now
        return None
