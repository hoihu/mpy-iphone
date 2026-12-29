# Sahara host for the iPhone 6 modem (MDM9625M "Mav10"), with Apple's ticket
# messages: streams the firmware images the modem asks for from a directory
# and hands over bbticket.der when it asks for it (0xA2). Logs every Apple
# message in full.
#
#   micropython sahara.py <fw dir> [/dev/ttyUSB0] [--map=id=file ...] [--tss=template] [--unit=dir] [--stop-at-ticket]
#
# --unit names the directory with this phone's own EFS, calibration and
# provisioning (efs1.bin, bbcl.mbn, bbpv.mbn; see README.md). They are used all
# or none: without them the modem gets empty headers and stays uncalibrated.
#
# With --tss the ticket is requested from Apple when the modem asks for it,
# bound to the modem's nonce (tss.py); otherwise <fw dir>/bbticket.der is sent.
#
# Apple's messages (after sbl1 has started and said HELLO again):
#   0xA0 start   -> 0xA1 (0)
#   0xA2 info    (u32 max ticket size, then the modem's ticket inputs)
#                -> 0xA3 bbticket.der
#   0xA5 result  -> 0xA6 ack
#   0xA4 done    -> DONE
import os
import select
import struct
import sys
import termios

HELLO, HELLO_RESP, READ, END_TX, DONE, DONE_RESP = 0x01, 0x02, 0x03, 0x04, 0x05, 0x06
RESET, RESET_RESP, READ64 = 0x07, 0x08, 0x12
A_START, A_START_RSP, A_INFO, A_TICKET, A_DONE, A_RESULT, A_RESULT_ACK = 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6

NAMES = {2: "qdsp6sw.mbn", 6: "apps.mbn", 8: "qdsp6sw.mbn", 16: "efs1.bin", 17: "efs2.bin", 20: "efs3.bin",
         21: "sbl1.mbn", 23: "rpm.mbn", 25: "tz.mbn", 28: "dsp3.mbn", 29: "acdb.mbn", 30: "wdt.mbn", 31: "mba.mbn",
         0x43464700: "bbcfg.mbn"}
UNIT = {16: "efs1.bin", 0x43414c00: "bbcl.mbn", 0x50524f56: "bbpv.mbn"}
OPTIONAL = (16, 17, 20, 0x50524f56, 0x43414c00)

args = [a for a in sys.argv[1:] if not a.startswith("--")]
fw = args[0]
dev = args[1] if len(args) > 1 else "/dev/ttyUSB0"
stop_at_ticket = "--stop-at-ticket" in sys.argv
tss_template = None
a3 = "plain"
unit = None
for a in sys.argv[1:]:
    if a.startswith("--map="):
        i, name = a[6:].split("=", 1)
        NAMES[int(i, 0)] = name
    elif a.startswith("--tss="):
        tss_template = a[6:]
    elif a.startswith("--unit="):
        unit = a[7:]
    elif a.startswith("--a3="):
        a3 = a[5:]

f = open(dev, "r+b")
# The modem says HELLO as soon as the port is open. Until setraw() Linux echoes
# it back, and now and then that garbles the start: status 1 (invalid command)
# at once, or half a HELLO. Only a power cycle helps; modem-up does that.
saved = termios.tcgetattr(f.fileno())
termios.setraw(f.fileno())
poller = select.poll()
poller.register(f, select.POLLIN)
files = {}
xbuf = bytearray(65536)
xmv = memoryview(xbuf)


def log(*a):
    print(*a)


def exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


if unit and not all(exists(unit + "/" + n) for n in UNIT.values()):
    log("no complete set of this phone's own files in %s" % unit)
    unit = None


def path(i):
    if unit and i in UNIT:
        return unit + "/" + UNIT[i]
    return fw + "/" + NAMES[i] if i in NAMES else None


def read_exact(n, timeout):
    out = b""
    while len(out) < n:
        if not poller.poll(timeout):
            raise OSError("timeout after %d of %d bytes" % (len(out), n))
        out += f.read(1)    # read(n) would wait for all n, whatever the timeout
    return out


def send(data):
    mv = memoryview(data)
    while mv:
        n = f.write(mv)
        mv = mv[n:]


def image(i):
    if i not in files:
        p = path(i)
        if not p:
            raise OSError("modem asks for unknown image %d (%#x)" % (i, i))
        files[i] = open(p, "rb")
        log("image %d: %s (%d bytes)" % (i, p.split("/")[-1], os.stat(p)[6]))
    return files[i]


def poke():
    # no answer to the ticket: is the modem still listening, and in what state?
    for name, pkt in (("DONE", struct.pack("<II", DONE, 8)),
                      ("A3 again", None),
                      ("RESET", struct.pack("<II", RESET, 8))):
        if poller.poll(8000):
            return
        if pkt is None:
            continue
        log("poke: %s" % name)
        send(pkt)


def run(timeout=int(os.getenv("SAHARA_TIMEOUT") or 60000)):
    wait = min(timeout, 5000)       # for the first HELLO, which comes at once
    while True:
        cmd, ln = struct.unpack("<II", read_exact(8, wait))
        body = read_exact(ln - 8, wait) if ln > 8 else b""
        wait = timeout
        if cmd == HELLO:
            version, compat, maxlen, mode = struct.unpack_from("<IIII", body)
            log("HELLO version=%d max_cmd=%d mode=%#x" % (version, maxlen, mode))
            send(struct.pack("<12I", HELLO_RESP, 48, 2, 1, 0, mode, 0, 0, 0, 0, 0, 0))
        elif cmd in (READ, READ64):
            i, off, n = struct.unpack("<III" if cmd == READ else "<QQQ", body)
            if i in OPTIONAL and i not in files:
                p = path(i)
                if not (p and exists(p)) and off == 0 and n == 40:
                    log("image %d (%#x): empty 40-byte MBN header" % (i, i))
                    send(struct.pack("<10I", i, 3, 0, 0, 0, 0, 0, 0, 0, 0))
                    continue
            src = image(i)
            src.seek(off)
            rem = n
            while rem > 0:
                want = min(rem, len(xbuf))
                got = src.readinto(xmv[:want])
                if not got:
                    raise OSError("image %d: read past the end (%d+%d)" % (i, off, n))
                send(xmv[:got])
                rem -= got
        elif cmd == END_TX:
            i, status = struct.unpack("<II", body[:8])
            log("END_IMAGE_TX image=%d status=%#x" % (i, status))
            if status:
                return status
            send(struct.pack("<II", DONE, 8))
        elif cmd == DONE_RESP:
            st, = struct.unpack("<I", body[:4])
            log("DONE_RESP %s" % ("complete" if st == 1 else "more pending"))
            if st == 1:
                return 0
            if "--exit-after-done" in sys.argv:
                return 0
        elif cmd == A_START:
            log("A0 start %s" % body.hex())
            send(struct.pack("<III", A_START_RSP, 12, 0))
        elif cmd == A_INFO:
            log("A2 info (%d bytes): %s" % (len(body), body.hex()))
            if stop_at_ticket:
                return 0
            if tss_template:
                import tss
                nonce = body[4:24]
                tkt = tss.ticket(tss_template, nonce)
                log("ticket from Apple for nonce %s (%d bytes)" % (nonce.hex(), len(tkt)))
                with open(fw + "/bbticket.der", "wb") as t:
                    t.write(tkt)
            else:
                tkt = open(fw + "/bbticket.der", "rb").read()
            maxlen = struct.unpack_from("<I", body)[0]
            if a3 == "pad":
                send(struct.pack("<II", A_TICKET, 8 + maxlen) + tkt + bytes(maxlen - len(tkt)))
            elif a3 == "len":
                send(struct.pack("<III", A_TICKET, 12 + len(tkt), len(tkt)) + tkt)
            elif a3 == "split":
                send(struct.pack("<II", A_TICKET, 8 + len(tkt)))
                send(tkt)
            else:
                send(struct.pack("<II", A_TICKET, 8 + len(tkt)) + tkt)
            log("A3 ticket sent (%d bytes, %s)" % (len(tkt), a3))
            if "--poke" in sys.argv:
                poke()
        elif cmd == A_RESULT:
            log("A5 result (%d bytes) %s" % (len(body), body[:32].hex()))
            send(struct.pack("<III", A_RESULT_ACK, 12, 1))
        elif cmd == A_DONE:
            log("A4 done %s" % body.hex())
            send(struct.pack("<II", DONE, 8))
        else:
            log("unknown cmd %#x len %d: %s" % (cmd, ln, body.hex()))
            return -1


try:
    rc = run()
except OSError as e:
    log("sahara:", e)
    rc = 1
finally:
    termios.tcsetattr(f.fileno(), termios.TCSANOW, saved)
sys.exit(rc)
