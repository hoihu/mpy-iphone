#!/usr/bin/env python3
"""Run a command on the phone over its USB serial root shell (/dev/ttyGS0 on
the phone), independent of USB networking. Standard library only.

    tools/serial.py 'uname -a; mpy-app log 5'      run, print output, exit with its status
    tools/serial.py --port /dev/cu.usbmodemXXXX ...
    tools/serial.py --timeout 60 ...

The port defaults to the one `orchard devices` lists for the phone.
"""
import argparse
import json
import os
import re
import select
import subprocess
import sys
import termios
import time
import tty

ORCHARD = os.environ.get("ORCHARD") or os.path.expanduser("~/.local/bin/orchard")


def find_port():
    try:
        out = subprocess.run([ORCHARD, "devices", "--json"], capture_output=True, text=True, timeout=30).stdout
        data = json.loads(out)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        data = None
    found = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if isinstance(v, str) and v.startswith("/dev/cu."):
                    found.append(v)
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(data)
    if found:
        return found[0]
    sys.exit("no phone serial port found (is it booted? see `orchard devices`)")


def open_port(path):
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    tty.setraw(fd)
    attrs = termios.tcgetattr(fd)
    attrs[4] = attrs[5] = termios.B115200
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    return fd


def read_until(fd, pattern, timeout):
    buf = b""
    end = time.time() + timeout
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], 0.2)
        if r:
            try:
                chunk = os.read(fd, 65536)
            except BlockingIOError:
                continue
            buf += chunk
            m = pattern.search(buf)
            if m:
                return buf, m
    return buf, None


def run(fd, command, timeout):
    tag = "%x" % int(time.time() * 1000)
    # The markers are split in the command line so the shell's echo of the
    # line never matches; only the output of `echo` does.
    line = "echo __MPY""B_%s__; ( %s ) 2>&1; echo __MPY""E_%s_$?__\n" % (tag, command, tag)
    os.write(fd, b"\x03\n")  # drop any half-typed line
    time.sleep(0.2)
    read_until(fd, re.compile(b"$^"), 0.3)  # drain
    os.write(fd, line.encode())
    pat = re.compile(("__MPYB_%s__\r?\n(.*?)__MPYE_%s_(\\d+)__" % (tag, tag)).encode(), re.S)
    buf, m = read_until(fd, pat, timeout)
    if not m:
        sys.stderr.write("serial: no complete answer within %ss; got:\n%s\n" % (timeout, buf.decode(errors="replace")[-2000:]))
        return 124
    sys.stdout.write(m.group(1).decode(errors="replace").replace("\r\n", "\n"))
    sys.stdout.flush()
    return int(m.group(2))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--timeout", type=float, default=30)
    ap.add_argument("command", nargs="+")
    a = ap.parse_args()
    fd = open_port(a.port or find_port())
    try:
        sys.exit(run(fd, " ".join(a.command), a.timeout))
    finally:
        os.close(fd)


if __name__ == "__main__":
    main()
