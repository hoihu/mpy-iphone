#!/usr/bin/env python3
"""Prepare this phone's own modem files for the Sahara loader.

    tools/modem/wrap-unit.py EFS1.BIN FACTORYDATA_DIR OUT_DIR

EFS1.BIN is iOS's /bbfs/efs1.bin (volume "Baseband Data"), FACTORYDATA_DIR its
/System/Library/Caches/com.apple.factorydata with one bbcl-* and one bbpv-*.
Writes efs1.bin, bbcl.mbn and bbpv.mbn, which belong in /data/secrets/modem on
the phone. They are personal to one phone: never commit them.

The layout (40-byte header; bbcl whole, bbpv as the bare IM4P payload) is the
one Yojx21 found for the iPhone SE's same modem (OrchardLinux/linux#376).
"""
import glob
import os
import struct
import sys


def tlv(d, o):
    """(tag, start, end) of the DER element at o."""
    tag, ln = d[o], d[o + 1]
    o += 2
    if ln & 0x80:
        n = ln & 0x7F
        ln = int.from_bytes(d[o:o + n], "big")
        o += n
    if o + ln > len(d):
        raise ValueError("truncated DER")
    return tag, o, o + ln


def im4p_payload(d, fourcc):
    _, a, _ = tlv(d, 0)
    _, s, e = tlv(d, a)
    if d[s:e] != b"IMG4":
        raise ValueError("not an IMG4")
    _, a, _ = tlv(d, e)
    _, s, e = tlv(d, a)
    if d[s:e] != b"IM4P":
        raise ValueError("no IM4P")
    _, s, e = tlv(d, e)
    if d[s:e] != fourcc:
        raise ValueError("IM4P of type %r" % d[s:e])
    _, s, e = tlv(d, e)  # version
    tag, s, e = tlv(d, e)
    if tag != 0x04:
        raise ValueError("no payload")
    return d[s:e]


def header(ident, addr, payload):
    return struct.pack("<10I", ident, 3, 0, addr, len(payload), len(payload), 0, 0, 0, 0) + payload


def only(directory, pattern):
    found = glob.glob(os.path.join(directory, pattern))
    if len(found) != 1:
        sys.exit("expected one %s in %s, found %d" % (pattern, directory, len(found)))
    with open(found[0], "rb") as f:
        return f.read()


if len(sys.argv) != 4:
    sys.exit(__doc__)
efs, factory, out = sys.argv[1:]
with open(efs, "rb") as f:
    files = {"efs1.bin": f.read()}
files["bbcl.mbn"] = header(0x43414C00, 0x00500000, only(factory, "bbcl-*"))
files["bbpv.mbn"] = header(0x50524F56, 0x01190000, im4p_payload(only(factory, "bbpv-*"), b"bbpv"))
os.makedirs(out, mode=0o700, exist_ok=True)
for name, data in files.items():
    fd = os.open(os.path.join(out, name), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    print(name, len(data))
