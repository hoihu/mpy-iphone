#!/usr/bin/env python3
"""initrd-swap.py OLD NEW DIR [MICROPYTHON]: a copy of the initramfs OLD in which
/usr/share/mpy-app is what is in DIR, and /usr/bin/micropython the program
MICROPYTHON if that is given. Everything else stays as it was, byte
for byte: the archives in it (gzip, one after the other) are taken apart entry
by entry, nothing is unpacked, so owners, modes and device nodes survive."""
import os
import sys
import zlib

PLACE = "usr/share/mpy-app"
BINARY = "usr/bin/micropython"
old, new, src = sys.argv[1:4]
binary = sys.argv[4] if len(sys.argv) > 4 else None


def members(data):
    """The gzip members, unpacked, each with its own bytes as they were."""
    while data.strip(b"\0"):
        z = zlib.decompressobj(31)
        out = z.decompress(data) + z.flush()
        if not z.eof:
            sys.exit("initrd-swap: the initramfs ends in the middle of an archive")
        yield data[:len(data) - len(z.unused_data)], out
        data = z.unused_data.lstrip(b"\0")


def entries(cpio):
    """(name, the entry's bytes with their padding)."""
    at = 0
    while at < len(cpio):
        if cpio[at:at + 1] == b"\0":        # padding between archives
            at += 1
            continue
        if cpio[at:at + 6] != b"070701":
            sys.exit("initrd-swap: not a newc archive")
        f = [int(cpio[at + 6 + i * 8:at + 14 + i * 8], 16) for i in range(13)]
        size, length = f[6], f[11]
        name = cpio[at + 110:at + 110 + length - 1].decode()
        end = (at + 110 + length + 3) & ~3
        end = (end + size + 3) & ~3
        yield name, cpio[at:end]
        at = end


ino = 900000


def entry(name, mode, body=b""):
    global ino
    ino += 1
    f = [ino, mode, 0, 0, 2 if mode & 0o040000 else 1, 0, len(body), 0, 0, 0, 0, len(name) + 1, 0]
    b = b"070701" + b"".join(b"%08X" % v for v in f) + name.encode() + b"\0"
    b += b"\0" * (-len(b) % 4) + body
    return b + b"\0" * (-len(b) % 4)


out = []
swapped = 0
for raw, cpio in members(open(old, "rb").read()):
    parts = list(entries(cpio))
    clean = [n.removeprefix("./").strip("/") for n, _ in parts]
    if binary and BINARY in clean and PLACE + "/main.py" not in clean:
        sys.exit("initrd-swap: %s is in an archive of its own" % BINARY)
    if PLACE + "/main.py" not in clean:
        out.append(raw)
        continue
    dot = "./" if any(n.startswith("./") for n, _ in parts) else ""
    keep = b""
    for (n, b), c in zip(parts, clean):
        if n == "TRAILER!!!":
            for d, dirs, files in sorted(os.walk(src)):
                rel = os.path.relpath(d, src)
                here = PLACE if rel == "." else PLACE + "/" + rel
                keep += entry(dot + here, 0o040755)
                for f in sorted(files):
                    if f.endswith(".py"):
                        keep += entry(dot + here + "/" + f, 0o100644, open(os.path.join(d, f), "rb").read())
            if binary:
                keep += entry(dot + BINARY, 0o100755, open(binary, "rb").read())
            keep += b
        elif binary and c == BINARY:
            continue
        elif c != PLACE and not c.startswith(PLACE + "/"):
            keep += b
    keep += b"\0" * (-len(keep) % 512)
    z = zlib.compressobj(9, zlib.DEFLATED, 31)
    out.append(z.compress(keep) + z.flush())
    swapped += 1
if swapped != 1:
    sys.exit("initrd-swap: %s is in %d of the archives, not in one" % (PLACE, swapped))
open(new, "wb").write(b"".join(out))
