# GPS daemon: runs a periodic fix session on the modem's QMI LOC service and
# keeps /run/gps.json up to date for the app:
#   {"state": ..., "fix": bool, "lat":, "lon":, "alt":, "acc":, "speed":,
#    "sats_seen":, "sats_used":, "utc":, "updated": unix time}
# Raw indications are logged to stdout (the supervisor's log) for bring-up.
#
#   micropython gpsd.py [/dev/cdc-wdm0]
import json
import os
import struct
import sys
import time

from qmi import LOC, Qmi, QmiError

DEV = sys.argv[1] if len(sys.argv) > 1 else "/dev/cdc-wdm0"
OUT = "/run/gps.json"
SESSION = 1

# QMI LOC (v02) messages and event mask bits
INFORM_REVISION, REG_EVENTS, START, STOP = 0x0020, 0x0021, 0x0022, 0x0023
IND_POSITION, IND_SV_INFO, IND_NMEA = 0x0024, 0x0025, 0x0026
IND_ENGINE, IND_FIX_SESSION = 0x002B, 0x002C
SET_OPERATION_MODE = 0x004A
EV_POSITION, EV_SV_INFO, EV_NMEA, EV_ENGINE, EV_FIX_SESSION = 0x01, 0x02, 0x04, 0x80, 0x100

state = {"state": "starting", "fix": False, "lat": None, "lon": None, "alt": None, "acc": None,
         "speed": None, "sats_seen": None, "sats_used": None, "utc": None, "updated": None}


def save(**kw):
    state.update(kw)
    state["updated"] = time.time()
    tmp = OUT + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f)
    os.rename(tmp, OUT)


def log(*a):
    print(*a)


def f32(tlvs, t):
    v = tlvs.get(t)
    return struct.unpack("<f", v[:4])[0] if v and len(v) >= 4 else None


def f64(tlvs, t):
    v = tlvs.get(t)
    return struct.unpack("<d", v[:8])[0] if v and len(v) >= 8 else None


def nmea_coord(value, hemi):
    if not value:
        return None
    dot = value.index(".")
    deg = float(value[:dot - 2])
    minutes = float(value[dot - 2:])
    c = deg + minutes / 60
    return -c if hemi in ("S", "W") else c


def on_nmea(sentence):
    # $GPGGA,hhmmss.ss,lat,N,lon,E,fix,sats,hdop,alt,M,...
    parts = sentence.split("*")[0].split(",")
    kind = parts[0][3:]
    if kind == "GGA" and len(parts) > 9:
        fixq = int(parts[6] or 0)
        upd = {"sats_used": int(parts[7] or 0), "fix": fixq > 0}
        if fixq > 0:
            upd.update(lat=nmea_coord(parts[2], parts[3]), lon=nmea_coord(parts[4], parts[5]),
                       alt=float(parts[9]) if parts[9] else None, state="fix")
        else:
            upd["state"] = "searching"
        save(**upd)
    elif kind == "GSV" and len(parts) > 3 and parts[2] == "1":
        # total satellites in view, first sentence of each constellation's group
        save(sats_seen=int(parts[3] or 0))


def on_position(tlvs):
    status = struct.unpack("<I", tlvs[0x01][:4])[0] if 0x01 in tlvs else None
    lat, lon = f64(tlvs, 0x10), f64(tlvs, 0x11)
    upd = {"acc": f32(tlvs, 0x12), "speed": f32(tlvs, 0x18)}
    alt = f32(tlvs, 0x1B)
    if alt is not None:
        upd["alt"] = alt
    utc = tlvs.get(0x25)
    if utc and len(utc) >= 8:
        upd["utc"] = struct.unpack("<Q", utc[:8])[0] // 1000
    if status == 0 and lat is not None and lon is not None:
        upd.update(lat=lat, lon=lon, fix=True, state="fix")
    log("position status=%s lat=%s lon=%s acc=%s" % (status, lat, lon, upd["acc"]))
    save(**upd)


def on_sv_info(tlvs):
    v = tlvs.get(0x10)
    if not v:
        return
    n = v[0]
    seen = 0
    for i in range(n):
        off = 1 + i * 28
        if off + 28 > len(v):
            break
        snr = struct.unpack_from("<f", v, off + 24)[0]
        if snr > 0:
            seen += 1
    save(sats_seen=seen)


def session(q):
    cid = q.alloc(LOC)
    log("LOC client", cid)
    try:
        q.request(LOC, cid, INFORM_REVISION, {0x01: struct.pack("<I", 2)})
    except QmiError as e:
        log("inform revision:", e)
    q.request(LOC, cid, REG_EVENTS,
              {0x01: struct.pack("<Q", EV_POSITION | EV_SV_INFO | EV_NMEA | EV_ENGINE | EV_FIX_SESSION)})
    try:
        q.request(LOC, cid, SET_OPERATION_MODE, {0x01: struct.pack("<I", 3)})  # standalone
    except QmiError as e:
        log("operation mode:", e)
    # periodic fixes, intermediate reports on, one per second
    q.request(LOC, cid, START, {0x01: bytes([SESSION]), 0x10: struct.pack("<I", 1),
                                0x12: struct.pack("<I", 1), 0x13: struct.pack("<I", 1000)})
    save(state="searching")
    log("fix session started")
    last = time.time()
    while True:
        got = False
        for svc, rcid, msgid, tlvs in q.indications(5000):
            got = True
            if svc != LOC:
                continue
            if msgid == IND_NMEA and 0x01 in tlvs:
                s = tlvs[0x01].split(b"\0")[0].decode()
                for line in s.split("\n"):
                    line = line.strip()
                    if line.startswith("$"):
                        try:
                            on_nmea(line)
                        except (ValueError, IndexError):
                            pass
            elif msgid == IND_POSITION:
                on_position(tlvs)
            elif msgid == IND_SV_INFO:
                on_sv_info(tlvs)
            elif msgid in (IND_ENGINE, IND_FIX_SESSION):
                v = tlvs.get(0x01, b"")
                log("%s %s" % ("engine" if msgid == IND_ENGINE else "session", v.hex()))
            else:
                log("ind %#06x %s" % (msgid, {k: v.hex() for k, v in tlvs.items()}))
            last = time.time()
        if not got and time.time() - last > 60:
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
