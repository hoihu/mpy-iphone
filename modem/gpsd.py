# GPS daemon: runs an auto-tracking fix session on the modem's QMI PDS (0x06)
# service (MDM9625M / Mav10 exposes PDS, not LOC) and keeps /run/gps.json up to
# date for the app:
#   {"state": ..., "fix": bool, "lat":, "lon":, "alt":, "acc":, "speed":,
#    "course":, "speed_acc":, "sats_seen":, "sats_used":, "utc": (nmea.py),
#    "t": when all of that was true, by time.ticks_us(), the clock of the
#    motion sensors, "updated": unix time}
#
# As the one reader of the modem's QMI device it also asks for the cellular
# state (cell.py) while /run/cell.on exists, and keeps /run/cell.json.
#
#   micropython gpsd.py [/dev/cdc-wdm0]
import json
import os
import sys
import time

import cell
import nmea
from qmi import PDS, Qmi, QmiError

DEV = sys.argv[1] if len(sys.argv) > 1 else "/dev/cdc-wdm0"
OUT = "/run/gps.json"
CMD = "/run/gps.cmd"
CELL_ON = "/run/cell.on"
CELL_EVERY = 5  # s
# The switches (system/switches.py): GPS off while one of these exists, the
# radio on while this one does.
GPS_OFF = ("/data/var/gps.off", "/run/gps.off")
RADIO_ON = "/run/cell.radio"

# QMI PDS (0x06) messages
PDS_SET_EVENT_REPORT = 0x0001
PDS_EVENT_REPORT_IND = 0x0001
PDS_SET_GPS_SERVICE_STATE = 0x0021
PDS_SET_AUTO_TRACKING_STATE = 0x0031

LATE_US = 250000        # from a fix to its message, about

state = dict(nmea.NONE, state="starting", t=None, updated=None)
epoch = nmea.Epoch()
tracking = False


def save(**kw):
    state.update(kw)
    state["updated"] = time.time()
    tmp = OUT + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f)
    os.rename(tmp, OUT)


def clear_fix(new_state):
    global epoch
    epoch = nmea.Epoch()
    save(state=new_state, t=None, **nmea.NONE)


def log(*a):
    print(*a)


def on_nmea(sentence):
    """One dict a second, all of the same moment (nmea.py)."""
    now = time.ticks_us()
    n = epoch.feed(sentence)
    if n is None:
        return
    if n["fix"] and not state["fix"]:
        log("fix, told %s after %s UTC" % (time.time() % 86400, n["utc"]))
    if n["sats_seen"] is None and n["fix"]:
        n["sats_seen"] = state["sats_seen"]
    save(state="fix" if n["fix"] else "searching", t=now - LATE_US, **n)


def set_tracking(q, cid, enable):
    global tracking
    if enable:
        q.request(PDS, cid, PDS_SET_EVENT_REPORT, {0x10: b"\x01"})
        try:
            q.request(PDS, cid, PDS_SET_GPS_SERVICE_STATE, {0x01: b"\x01"})
        except QmiError as e:
            log("gps service on:", e)
        try:
            q.request(PDS, cid, PDS_SET_AUTO_TRACKING_STATE, {0x01: b"\x01"})
        except QmiError as e:
            log("auto tracking on:", e)
        tracking = True
        save(state="searching")
        log("PDS tracking started")
    else:
        try:
            q.request(PDS, cid, PDS_SET_AUTO_TRACKING_STATE, {0x01: b"\x00"})
        except QmiError as e:
            log("auto tracking off:", e)
        try:
            q.request(PDS, cid, PDS_SET_GPS_SERVICE_STATE, {0x01: b"\x00"})
        except QmiError as e:
            log("gps service off:", e)
        try:
            q.request(PDS, cid, PDS_SET_EVENT_REPORT, {0x10: b"\x00"})
        except QmiError as e:
            log("event report off:", e)
        tracking = False
        clear_fix("off")
        log("PDS tracking stopped")


def gps_off():
    return any(exists(p) for p in GPS_OFF)


def poll_cmd(q, cid):
    try:
        with open(CMD) as f:
            cmd = f.read().strip().lower()
        os.remove(CMD)
    except OSError:
        return False
    if cmd not in ("stop", "disable", "off") and gps_off():
        clear_fix("off")
    elif cmd in ("start", "enable", "on"):
        set_tracking(q, cid, True)
    elif cmd in ("stop", "disable", "off"):
        set_tracking(q, cid, False)
    elif cmd in ("reset", "restart"):
        set_tracking(q, cid, False)
        time.sleep(0.3)
        set_tracking(q, cid, True)
    else:
        log("unknown cmd:", cmd)
    return True


class CellPoll:
    """The cellular state every few seconds, while somebody wants it, and the
    radio on or off as the switch says."""

    def __init__(self, q):
        self.q = q
        self.cell = None
        self.due = 0
        self.radio = None       # as the switch was when last obeyed
        self.error = None

    def switch(self):
        on = exists(RADIO_ON)
        if on == self.radio:
            return
        self.radio = on
        if self.cell is None:
            self.cell = cell.Cell(self.q)
        self.error = self.cell.switch(on)
        if on and self.error:   # the switch goes back, with the reason to read
            log("radio:", self.error)
            self.radio = False
            try:
                os.remove(RADIO_ON)
            except OSError:
                pass
        self.due = 0

    def run(self):
        try:
            self.switch()
        except (QmiError, ValueError, IndexError, KeyError) as e:
            log("radio:", e)
        if not exists(CELL_ON):
            self.due = 0
            return
        now = time.time()
        if now < self.due:
            return
        self.due = now + CELL_EVERY
        try:
            if self.cell is None:
                self.cell = cell.Cell(self.q)
            state = self.cell.read()
            state["error"] = self.error
            cell.save(state)
        except (QmiError, ValueError, IndexError, KeyError) as e:
            log("cell:", e)     # GPS goes on without it


def session(q):
    cid = q.alloc(PDS)
    log("PDS client", cid)
    global tracking
    tracking = False
    if gps_off():
        clear_fix("off")
    else:
        set_tracking(q, cid, True)
    last = time.time()
    cells = CellPoll(q)
    while True:
        if poll_cmd(q, cid):
            last = time.time()
        cells.run()
        got = False
        # Tracking off (display asleep): nothing to parse, so wake up less.
        for svc, rcid, msgid, tlvs in q.indications(500 if tracking or exists(CELL_ON) else 2000):
            got = True
            if tracking and svc == PDS and msgid == PDS_EVENT_REPORT_IND and 0x10 in tlvs:
                s = tlvs[0x10].split(b"\0")[0].decode("ascii", "replace")
                for line in s.split("\n"):
                    line = line.strip()
                    if line.startswith("$"):
                        try:
                            on_nmea(line)
                        except (ValueError, IndexError):
                            pass
            last = time.time()
            if poll_cmd(q, cid):
                break
        if tracking and not got and time.time() - last > 60:
            save(state="no reports")


def exists(p):
    try:
        os.stat(p)
        return True
    except OSError:
        return False


def main():
    while True:
        if not exists(DEV):
            save(state="no modem", fix=False)
            time.sleep(10)
            continue
        q = None
        try:
            q = Qmi(DEV, log=log)
            session(q)
        except (OSError, QmiError) as e:
            log("gpsd:", e)
            save(state="error: %s" % e, fix=False)
        finally:
            if q:
                try:
                    q.close()
                except Exception:
                    pass
        time.sleep(5)


main()
