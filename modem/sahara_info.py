# Ask the MDM9625M boot ROM (Sahara, 05c6:9008 on /dev/ttyUSB0) who it is,
# without sending any firmware. Read-only; power the modem off afterwards.
#
#   micropython sahara_info.py command [/dev/ttyUSB0]
#       Sahara command mode: serial number (BbSNUM), MSM hardware ID, OEM
#       public key hash, SBL version.
#   micropython sahara_info.py apple [/dev/ttyUSB0]
#       Apple's flow (as n61-sahara answers it) up to the ticket request; prints
#       the full bodies of Apple's 0xA0/0xA2 messages, then stops.
import select
import struct
import sys
import termios

HELLO, HELLO_RESP, END_TX = 0x01, 0x02, 0x04
CMD_READY, CMD_SWITCH, CMD_EXEC, CMD_EXEC_RESP, CMD_EXEC_DATA = 0x0B, 0x0C, 0x0D, 0x0E, 0x0F
A_START_REQ, A_START_RSP, A_INFO_REQ = 0xA0, 0xA1, 0xA2
MODE_COMMAND, MODE_IMAGE = 3, 0
CLIENT = {1: "serial", 2: "msm_hw_id", 3: "oem_pk_hash", 6: "sbl_sw_version"}

how = sys.argv[1] if len(sys.argv) > 1 else "command"
dev = sys.argv[2] if len(sys.argv) > 2 else "/dev/ttyUSB0"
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


def show(cmd, body):
    print("RX cmd %#x len %d: %s" % (cmd, 8 + len(body), body.hex()))


try:
    cmd, body = packet(10000)
    show(cmd, body)
    if cmd != HELLO:
        sys.exit(1)
    version, compat, maxlen, mode = struct.unpack_from("<IIII", body)
    print("HELLO version=%d compat=%d max_cmd_len=%d mode=%#x" % (version, compat, maxlen, mode))

    if how == "command":
        send(HELLO_RESP, 0x30, 2, 1, 0, MODE_COMMAND, 0, 0, 0, 0, 0, 0)
        cmd, body = packet()
        show(cmd, body)
        if cmd == CMD_READY:
            for client in (1, 2, 3, 6):
                send(CMD_EXEC, 12, client)
                cmd, body = packet()
                if cmd != CMD_EXEC_RESP:
                    print("%s: refused" % CLIENT[client])
                    show(cmd, body)
                    continue
                _, length = struct.unpack_from("<II", body)
                send(CMD_EXEC_DATA, 12, client)
                data = read_exact(length)
                print("%s (%d bytes): %s" % (CLIENT[client], length, data.hex()))
            send(CMD_SWITCH, 12, MODE_IMAGE)
    else:
        send(HELLO_RESP, 0x30, 2, 1, 0, mode, 0, 0, 0, 0, 0, 0)
        for _ in range(6):
            cmd, body = packet()
            show(cmd, body)
            if cmd == A_START_REQ:
                send(A_START_RSP, 12, 0)
            elif cmd == A_INFO_REQ:
                print("stopping before the ticket")
                break
except OSError as e:
    print("sahara_info:", e)
finally:
    termios.tcsetattr(f.fileno(), termios.TCSANOW, attrs)
