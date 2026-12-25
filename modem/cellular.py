# Mobile data on the iPhone 6 modem: QMI for the call, rmnet for the packets.
#
#   micropython cellular.py status                what the modem and the SIM say; changes nothing
#   micropython cellular.py up APN [--user=U --password=P] [--roaming]
#   micropython cellular.py down                  end the call, radio off
#   micropython cellular.py link                  only the network devices, no radio (a test)
#
# `up` turns the radio on, so it first makes sure of what that needs: the
# modem calibrated (README.md), a SIM that is ready, and the home network
# unless --roaming. It never enters a PIN. If it fails, the radio goes off
# again. The default route gets a high metric: Wi-Fi wins while it is there.
#
# Packets travel in Qualcomm's QMAP framing with Apple's 16-byte trailer on
# every uplink packet, which the modem's firmware insists on; the kernel's
# rmnet driver does both, on top of wwan0. The message sequence is the one
# Yojx21 found for the iPhone SE's same modem (cellular-mav10).
#
# /dev/cdc-wdm0 has one reader, so gpsd.py is paused meanwhile.
import json
import os
import socket
import struct
import sys
import time

sys.path.insert(0, "/usr/share/mpy-modem")
from qmi import CTL, DMS, NAS, UIM, WDS, Qmi, QmiError, result

DEV = "/dev/cdc-wdm0"
PARENT, IFACE, MUX = "wwan0", "rmnet0", 1
STATE = "/run/cellular.json"
SWITCH = "/run/cell.radio"  # the app's switch, which gpsd.py obeys: exists while the radio is on
METRIC = 700
BSP = 0xE2  # Apple's own service

ONLINE, LOW_POWER = 0, 1
OP_MODES = ("online", "low power", "factory test", "offline", "resetting", "shutting down", "persistent low power")
REG = ("not registered", "registered", "searching", "registration denied", "unknown")
CARD = ("absent", "present", "none, or not readable")
APP = ("unknown", "detected", "PIN required", "PUK required", "personalization check", "PIN blocked", "illegal", "ready")
READY = 7


class Refused(Exception):
    pass


def name(table, i):
    return table[i] if 0 <= i < len(table) else "?%d" % i


def sh(cmd):
    if os.system(cmd):
        raise OSError("failed: " + cmd)


def exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def is_up():
    # The modem starts anew after a sleep; the link goes with it, the file stays.
    return exists(STATE) and exists("/sys/class/net/" + IFACE)


def address():
    """The data call's IP address, or None."""
    if is_up():
        with open(STATE) as f:
            return json.load(f)["ip"]
    return None


# --- the modem's answers

def op_mode(q, cid):
    return q.request(DMS, cid, 0x002D)[0x01][0]


def set_op_mode(q, cid, mode):
    if op_mode(q, cid) != mode:
        q.request(DMS, cid, 0x002E, {0x01: bytes([mode])}, timeout_ms=10000)


def calibrated(q):
    cid = q.alloc(BSP)
    try:
        return all(q.request(BSP, cid, m).get(0x01, b"\0")[0] == 1 for m in (0xE009, 0xE018))
    finally:
        q.release(BSP, cid)


def activation(q):
    """Apple's activation state: 0 is activated, None if the modem doesn't say."""
    cid = q.alloc(BSP)
    try:
        v = q.request(BSP, cid, 0xB003).get(0x03)
        return struct.unpack("<I", v)[0] if v and len(v) == 4 else None
    finally:
        q.release(BSP, cid)


def parse_card(v):
    """(card state, state of the first SIM/USIM application or None) from UIM card status TLV 0x10."""
    if len(v) < 15 or v[8] == 0:
        return 0, None
    card, apps, i = v[9], v[14], 15
    for _ in range(apps):
        if i + 7 > len(v):
            break
        kind, state = v[i], v[i + 1]
        if kind in (1, 2):
            return card, state
        i += 7 + v[i + 6] + 7
    return card, None


def sim(q):
    cid = q.alloc(UIM)
    try:
        t = q.request(UIM, cid, 0x002F, check=False)
        return parse_card(t[0x10]) if result(t)[0] == 0 and 0x10 in t else (0, None)
    finally:
        q.release(UIM, cid)


def serving(q, cid):
    """(registration, packet service attached, roaming, network name)"""
    t = q.request(NAS, cid, 0x0024)
    v = t[0x01]
    net = ""
    if 0x12 in t and len(t[0x12]) >= 5:
        mcc, mnc, n = struct.unpack_from("<HHB", t[0x12])
        net = "%03d/%02d %s" % (mcc, mnc, t[0x12][5:5 + n].decode("ascii", "replace"))
    # roaming indicator: 0 is roaming, 1 is the home network
    return v[0], v[2] == 1, 0x10 in t and t[0x10][0] == 0, net.strip()


# --- network devices

def attr(kind, data):
    n = 4 + len(data)
    return struct.pack("<HH", n, kind) + data + bytes(-n % 4)


def netlink(msgtype, flags, body):
    s = socket.socket(16, 3, 0)  # AF_NETLINK, SOCK_RAW, NETLINK_ROUTE
    try:
        # NLM_F_REQUEST | NLM_F_ACK
        s.send(struct.pack("<IHHII", 16 + len(body), msgtype, flags | 0x05, 1, 0) + body)
        r = s.recv(4096)
    finally:
        s.close()
    kind, = struct.unpack_from("<H", r, 4)
    if kind != 2:  # NLMSG_ERROR, which is the acknowledgement as well
        raise OSError("netlink answered with message %d" % kind)
    err, = struct.unpack_from("<i", r, 16)
    if err:
        raise OSError(-err)


def ifindex(ifc):
    with open("/sys/class/net/%s/ifindex" % ifc) as f:
        return int(f.read())


def ifinfo(index):
    return struct.pack("<BBHiII", 0, 0, 0, index, 0, 0)


def link_down():
    if exists("/sys/class/net/" + IFACE):
        netlink(17, 0, ifinfo(ifindex(IFACE)))  # RTM_DELLINK


def link_message(parent, ifc, mux):
    # Take apart aggregated downlink frames (1 << 0), add Apple's trailer (1 << 6).
    flags = 1 << 0 | 1 << 6
    data = attr(1, struct.pack("<H", mux)) + attr(2, struct.pack("<II", flags, flags))
    info = attr(1, b"rmnet\0") + attr(2, data)  # IFLA_INFO_KIND, IFLA_INFO_DATA
    # IFLA_LINK, IFLA_IFNAME, IFLA_LINKINFO
    return ifinfo(0) + attr(5, struct.pack("<I", parent)) + attr(3, ifc.encode() + b"\0") + attr(18, info)


def link_up(mtu=1500):
    if not exists("/sys/module/rmnet") and os.system("modprobe rmnet"):
        raise Refused("this kernel has no rmnet driver (kernel/README.md)")
    link_down()
    sh("ip link set %s down" % PARENT)
    with open("/proc/sys/net/ipv6/conf/%s/disable_ipv6" % PARENT, "w") as f:
        f.write("1")
    for key in ("raw_ip", "pass_through"):
        with open("/sys/class/net/%s/qmi/%s" % (PARENT, key), "w") as f:
            f.write("Y")
    sh("ip link set %s mtu 16383 up" % PARENT)
    netlink(16, 0x600, link_message(ifindex(PARENT), IFACE, MUX))  # RTM_NEWLINK, CREATE | EXCL
    with open("/proc/sys/net/ipv6/conf/%s/disable_ipv6" % IFACE, "w") as f:
        f.write("1")
    sh("ip link set %s mtu %d up" % (IFACE, mtu))


def ipv4(v):
    n, = struct.unpack("<I", v)
    return "%d.%d.%d.%d" % (n >> 24, n >> 16 & 255, n >> 8 & 255, n & 255)


# --- commands

def status(q):
    cid = q.alloc(DMS)
    print("radio:", name(OP_MODES, op_mode(q, cid)))
    q.release(DMS, cid)
    print("calibrated:", "yes" if calibrated(q) else "no")
    a = activation(q)
    print("activated by Apple:", "?" if a is None else "yes" if a == 0 else "no (%#x)" % a)
    card, app = sim(q)
    print("SIM:", name(CARD, card) + ("" if app is None else ", " + name(APP, app)))
    cid = q.alloc(NAS)
    reg, ps, roaming, net = serving(q, cid)
    q.release(NAS, cid)
    print("network:", name(REG, reg) + (", " + net if net else "") + (", roaming" if roaming and reg == 1 else ""))
    print("data:", "up" if is_up() else "down")


def register(q, roaming_ok, timeout=60):
    cid = q.alloc(NAS)
    try:
        end = time.time() + timeout
        while True:
            reg, ps, roaming, net = serving(q, cid)
            if reg == 1 and roaming and not roaming_ok:
                raise Refused("roaming on %s; allow it with --roaming" % (net or "another network"))
            if reg == 1 and ps:
                print("registered:", net)
                return
            if reg == 3:
                raise Refused("the network denied registration")
            if time.time() > end:
                raise Refused("no network within %d s (%s)" % (timeout, name(REG, reg)))
            time.sleep(1)
    finally:
        q.release(NAS, cid)


def call(q, cid, apn, user, password):
    """Start the packet data call; its handle and IP settings."""
    # QMAP frames with raw IP inside
    q.request(CTL, 0, 0x0026, {0x01: b"\0", 0x10: struct.pack("<H", 2), 0x11: b"\x05"})
    req = {0x14: apn.encode(), 0x19: b"\x04"}  # IPv4
    if user:
        req[0x16] = b"\x03"  # PAP or CHAP
        req[0x17] = user.encode()
        req[0x18] = (password or "").encode()
    t = q.request(WDS, cid, 0x0020, req, timeout_ms=45000, check=False)
    res, err = result(t)
    if res != 0:
        why = ""
        if 0x11 in t and len(t[0x11]) >= 4:
            why = ", reason %d/%d" % struct.unpack("<HH", t[0x11][:4])
        elif 0x10 in t:
            why = ", reason %d" % struct.unpack("<H", t[0x10][:2])
        raise Refused("the data call failed: error %s%s" % (err, why))
    handle, = struct.unpack("<I", t[0x01])
    for i in range(6):
        t = q.request(WDS, cid, 0x002D, {0x10: struct.pack("<I", 0x3F0 | 0x2000)}, check=False)
        if result(t)[0] == 0 and 0x1E in t:
            break
        time.sleep(0.5)
    else:
        raise Refused("the network gave no IP address")
    mtu = struct.unpack("<I", t[0x29])[0] if 0x29 in t else 0
    return handle, {"ip": ipv4(t[0x1E]), "dns": [ipv4(t[k]) for k in (0x15, 0x16) if k in t and any(t[k])],
                    "mtu": mtu if 576 <= mtu <= 1500 else 1500}


def up(q, apn, user=None, password=None, roaming=False):
    if is_up():
        raise Refused("already up; `down` first")
    if not calibrated(q):
        raise Refused("the modem is not calibrated: the radio stays off (README.md)")
    card, app = sim(q)
    if card != 1 or app != READY:
        raise Refused("SIM: " + name(CARD, card) + ("" if app is None else ", " + name(APP, app)))
    dms = q.alloc(DMS)
    wds = None
    handle = None
    try:
        set_op_mode(q, dms, ONLINE)
        register(q, roaming)
        # Before the call: the modem's first packets find the link ready.
        link_up()
        wds = q.alloc(WDS)
        handle, cfg = call(q, wds, apn, user, password)
        sh("ip link set %s mtu %d" % (IFACE, cfg["mtu"]))
        sh("ip addr add %s/32 dev %s" % (cfg["ip"], IFACE))
        sh("ip route add default dev %s metric %d" % (IFACE, METRIC))
        cfg.update(cid=wds, handle=handle, iface=IFACE)
        with open(STATE, "w") as f:
            json.dump(cfg, f)
        # Wi-Fi's name servers stay if it has any.
        try:
            with open("/etc/resolv.conf") as f:
                have = "nameserver" in f.read()
        except OSError:
            have = False
        if not have:
            with open("/etc/resolv.conf", "w") as f:
                for d in cfg["dns"]:
                    f.write("nameserver %s\n" % d)
        open(SWITCH, "w").close()
        # The call lives as long as its client: Qmi.close() must not release it.
        q.cids.pop(WDS)
        print("up: %s on %s, mtu %d, dns %s" % (cfg["ip"], IFACE, cfg["mtu"], " ".join(cfg["dns"])))
    except BaseException:
        undo(q, dms, wds, handle)
        raise


def undo(q, dms, wds, handle):
    """Everything off; one failing step must not keep the next from running."""
    if wds is not None:
        if handle is not None:
            attempt(q.request, WDS, wds, 0x0021, {0x01: struct.pack("<I", handle)})
        attempt(q.release, WDS, wds)
    attempt(link_down)
    attempt(set_op_mode, q, dms, LOW_POWER)
    for path in (STATE, SWITCH):
        if exists(path):
            attempt(os.remove, path)


def attempt(f, *a):
    try:
        f(*a)
    except (OSError, QmiError) as e:
        print("cellular: %s" % e)


def down(q, dms=None):
    cid = handle = None
    if is_up():
        with open(STATE) as f:
            s = json.load(f)
        cid, handle = s["cid"], s["handle"]
    undo(q, q.alloc(DMS) if dms is None else dms, cid, handle)
    print("down")


def gpsd_pids():
    pids = []
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                with open("/proc/%s/cmdline" % p) as f:
                    if "/gpsd.py" in f.read():
                        pids.append(p)
            except OSError:
                pass
    return pids


def main(argv):
    opts = {}
    args = []
    for a in argv:
        if a.startswith("--"):
            k, _, v = a[2:].partition("=")
            opts[k] = v or True
        else:
            args.append(a)
    cmd = args[0] if args else ""
    if cmd not in ("status", "up", "down", "link") or (cmd == "up") != (len(args) == 2) or \
            any(k not in ("user", "password", "roaming") for k in opts):
        print("usage: cellular.py status | up APN [--user=U --password=P] [--roaming] | down | link")
        return 2
    # `link` asks the modem nothing, so gpsd can go on
    paused = gpsd_pids() if cmd != "link" else []
    q = None
    try:
        if cmd == "link":
            link_up()
            print("link: %s on %s, no call" % (IFACE, PARENT))
            return 0
        for p in paused:
            os.system("kill -STOP " + p)
        q = Qmi(DEV)
        while q._recv(50):  # what was still on its way to gpsd
            pass
        if cmd == "up":
            up(q, args[1], opts.get("user"), opts.get("password"), "roaming" in opts)
        else:
            {"status": status, "down": down}[cmd](q)
        return 0
    except (Refused, QmiError, OSError) as e:
        print("cellular: %s" % e)
        return 1
    finally:
        if q:
            q.close()
        for p in paused:
            os.system("kill -CONT " + p)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
