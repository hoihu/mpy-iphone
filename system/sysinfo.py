# Readers for what the status screen shows. Everything comes from sysfs,
# procfs and the small files the system scripts keep in /run/net; a missing
# file means "not available", never an exception.
import json
import os

POWER = "/sys/class/power_supply"
NET = "/run/net"


def read(path, default=None):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def read_int(path, default=None):
    v = read(path)
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def listdir(path):
    try:
        return sorted(os.listdir(path))
    except OSError:
        return []


def battery():
    """dict: capacity (%), status, volts, milliamps, celsius, charger (bool or None)."""
    out = {"capacity": None, "status": None, "volts": None, "milliamps": None,
           "celsius": None, "charger": None}
    for name in listdir(POWER):
        base = POWER + "/" + name + "/"
        kind = read(base + "type")
        if kind == "Battery" and out["capacity"] is None:
            out["capacity"] = read_int(base + "capacity")
            out["status"] = read(base + "status")
            uv = read_int(base + "voltage_now")
            ua = read_int(base + "current_now")
            t = read_int(base + "temp")
            out["volts"] = uv / 1e6 if uv is not None else None
            out["milliamps"] = ua / 1000 if ua is not None else None
            out["celsius"] = t / 10 if t is not None else None
        elif kind in ("USB", "Mains"):
            online = read_int(base + "online")
            if online is not None:
                out["charger"] = bool(online) or bool(out["charger"])
    return out


_iw_cache = {"at": -1e9, "ssid": None, "signal": None, "bitrate": None}


def _iw_link(ifc, now):
    # `iw` is the only source of the SSID here; call it at most every 10 s.
    if now - _iw_cache["at"] < 10:
        return
    _iw_cache["at"] = now
    tmp = NET + "/iwlink"
    os.system("iw dev %s link > %s 2>/dev/null" % (ifc, tmp))
    text = read(tmp, "") or ""
    ssid = signal = bitrate = None
    for line in text.split("\n"):
        line = line.strip()
        if line.startswith("SSID:"):
            ssid = line[5:].strip()
        elif line.startswith("signal:"):
            try:
                signal = int(line.split()[1])
            except (IndexError, ValueError):
                pass
        elif line.startswith("tx bitrate:"):
            bitrate = " ".join(line.split()[2:4])
    _iw_cache["ssid"], _iw_cache["signal"], _iw_cache["bitrate"] = ssid, signal, bitrate


def wifi(now):
    """dict: state (off/nodev/noconfig/joining/connected/down/starting), ifc, ssid, dbm, ip, bitrate."""
    ifc = read(NET + "/wifi-ifc")
    state = read(NET + "/wifi-state", "starting")
    out = {"state": state, "ifc": ifc, "ssid": None, "dbm": None, "ip": None, "bitrate": None}
    if not ifc or state == "off":
        _iw_cache["at"] = -1e9
        return out
    oper = read("/sys/class/net/%s/operstate" % ifc)
    out["ip"] = read(NET + "/" + ifc)
    if oper == "up":
        _iw_link(ifc, now)
        out["ssid"], out["dbm"], out["bitrate"] = _iw_cache["ssid"], _iw_cache["signal"], _iw_cache["bitrate"]
        out["state"] = "connected" if out["ip"] else "no address"
    elif state not in ("noconfig", "nodev"):
        out["state"] = "joining" if state == "joining" else (oper or "down")
        _iw_cache["at"] = -1e9
    return out


def system():
    """dict: uptime (s), load (str), mem_free_mb, mem_total_mb."""
    up = read("/proc/uptime")
    load = read("/proc/loadavg")
    out = {"uptime": float(up.split()[0]) if up else None,
           "load": " ".join(load.split()[:3]) if load else None,
           "mem_free_mb": None, "mem_total_mb": None}
    mem = read("/proc/meminfo")
    if mem:
        for line in mem.split("\n"):
            parts = line.split()
            if len(parts) >= 2 and parts[0] == "MemAvailable:":
                out["mem_free_mb"] = int(parts[1]) // 1024
            elif len(parts) >= 2 and parts[0] == "MemTotal:":
                out["mem_total_mb"] = int(parts[1]) // 1024
    return out


def gps():
    """The GPS daemon's last state (/run/gps.json), or None when it isn't running."""
    try:
        with open("/run/gps.json") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def cell(now):
    """The modem's cellular state (modem/cell.py), or only {"radio": None, "modem": "on",
    "off", "booting" or None} while there is no recent one."""
    try:
        with open("/run/cell.json") as f:
            c = json.load(f)
        if 0 <= now - c["updated"] < 20:
            return c
    except (OSError, ValueError, KeyError):
        pass
    return {"radio": None, "modem": read("/run/modem.state")}


def storage(path="/data"):
    """dict: mounted (bool), total_gb, free_gb for persistent storage."""
    if read("/run/storage.state") != "ready":
        return {"mounted": False, "total_gb": None, "free_gb": None}
    try:
        st = os.statvfs(path)
        total = st[0] * st[2] / (1024 ** 3)
        free = st[0] * st[4] / (1024 ** 3)
        return {"mounted": True, "total_gb": total, "free_gb": free}
    except OSError:
        return {"mounted": False, "total_gb": None, "free_gb": None}
