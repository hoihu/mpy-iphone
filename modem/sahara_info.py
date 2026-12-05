# Ask the MDM9625M boot ROM (Sahara, 05c6:9008 on /dev/ttyUSB0) for its
# identity in Sahara command mode: serial number (BbSNUM), MSM hardware ID
# (holds the chip ID) and OEM public key hash. Read-only; power-cycle the
# modem afterwards (echo off/on > /sys/bus/platform/devices/baseband/control).
#
#   micropython sahara_info.py [/dev/ttyUSB0]
import select
import struct
import sys
import termios

HELLO, HELLO_RESP, END_TX = 0x01, 0x02, 0x04
CMD_READY, CMD_SWITCH, CMD_EXEC, CMD_EXEC_RESP, CMD_EXEC_DATA = 0x0B, 0x0C, 0x0D, 0x0E, 0x0F
MODE_COMMAND, MODE_IMAGE = 3, 0
CLIENT = {1: "serial", 2: "msm_hw_id", 3: "oem_pk_hash", 6: "sbl_sw_version"}

dev = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyUSB0"
f = open(dev, "r+b")
attrs = termios.tcgetattr(f.fileno())
termios.setraw(f.fileno())
poller = select.poll()
poller.register(f, select.POLLIN)


def read_exact(n, timeout=3000):
    out = b""
    while len(out) < n:
        if not poller.poll(timeout):
            raise OSError("timeout after %d of %d bytes" % (len(out), n))
        out += f.read(n - len(out))
    return out


def packet(timeout=3000):
    cmd, ln = struct.unpack("<II", read_exact(8, timeout))
    body = read_exact(ln - 8, timeout) if ln > 8 else b""
    return cmd, body


def send(*words):
    f.write(struct.pack("<%dI" % len(words), *words))


cmd, body = packet(10000)
if cmd != HELLO:
    print("expected HELLO, got cmd %#x body %s" % (cmd, body.hex()))
    sys.exit(1)
version, compat, maxlen, mode = struct.unpack_from("<IIII", body)
print("HELLO version=%d compat=%d max_cmd_len=%d mode=%#x" % (version, compat, maxlen, mode))

send(HELLO_RESP, 0x30, 2, 1, 0, MODE_COMMAND, 0, 0, 0, 0, 0, 0)
cmd, body = packet()
if cmd != CMD_READY:
    print("no command mode: got cmd %#x body %s" % (cmd, body.hex()))
    sys.exit(2)
print("command mode ready")

for client in (1, 2, 3, 6):
    send(CMD_EXEC, 12, client)
    cmd, body = packet()
    if cmd != CMD_EXEC_RESP:
        print("%s: refused (cmd %#x body %s)" % (CLIENT[client], cmd, body.hex()))
        continue
    _, length = struct.unpack_from("<II", body)
    send(CMD_EXEC_DATA, 12, client)
    data = read_exact(length)
    print("%s (%d bytes): %s" % (CLIENT[client], length, data.hex()))

send(CMD_SWITCH, 12, MODE_IMAGE)
try:
    cmd, body = packet()
    print("after switch: cmd %#x" % cmd)
except OSError as e:
    print("after switch:", e)
termios.tcsetattr(f.fileno(), termios.TCSANOW, attrs)
