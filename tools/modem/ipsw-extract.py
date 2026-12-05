#!/usr/bin/env python3
"""Extract single files from a remote IPSW (a zip) with HTTP range requests,
without downloading the whole image.

    ipsw-extract.py URL OUTDIR PATTERN...      e.g. 'Firmware/Mav10-*.bbfw' BuildManifest.plist
"""
import fnmatch
import os
import struct
import sys
import urllib.request
import zlib


def fetch(url, start, end):
    req = urllib.request.Request(url, headers={"Range": "bytes=%d-%d" % (start, end - 1), "User-Agent": "mpy-iphone"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def size_of(url):
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "mpy-iphone"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return int(r.headers["Content-Length"])


def central_directory(url):
    total = size_of(url)
    tail = fetch(url, max(0, total - 65536 - 22), total)
    eocd = tail.rfind(b"PK\x05\x06")
    cd_size, cd_off = struct.unpack_from("<II", tail, eocd + 12)
    loc = tail.rfind(b"PK\x06\x07")  # zip64 locator
    if loc >= 0:
        z64_off = struct.unpack_from("<Q", tail, loc + 8)[0]
        z64 = fetch(url, z64_off, z64_off + 56)
        cd_size, cd_off = struct.unpack_from("<QQ", z64, 40)
    cd = fetch(url, cd_off, cd_off + cd_size)
    entries, i = [], 0
    while cd[i:i + 4] == b"PK\x01\x02":
        method, = struct.unpack_from("<H", cd, i + 10)
        csize, usize = struct.unpack_from("<II", cd, i + 20)
        nlen, xlen, clen = struct.unpack_from("<HHH", cd, i + 28)
        hoff, = struct.unpack_from("<I", cd, i + 42)
        name = cd[i + 46:i + 46 + nlen].decode()
        extra = cd[i + 46 + nlen:i + 46 + nlen + xlen]
        j = 0
        while j + 4 <= len(extra):  # zip64 extra field
            tag, ln = struct.unpack_from("<HH", extra, j)
            if tag == 1:
                vals, k = [], j + 4
                for field in ("u", "c", "o"):
                    cur = {"u": usize, "c": csize, "o": hoff}[field]
                    if cur == 0xFFFFFFFF:
                        vals.append((field, struct.unpack_from("<Q", extra, k)[0])); k += 8
                for field, v in vals:
                    if field == "u": usize = v
                    elif field == "c": csize = v
                    else: hoff = v
            j += 4 + ln
        entries.append((name, method, csize, usize, hoff))
        i += 46 + nlen + xlen + clen
    return entries


def extract(url, entry, out):
    name, method, csize, usize, hoff = entry
    hdr = fetch(url, hoff, hoff + 30)
    nlen, xlen = struct.unpack_from("<HH", hdr, 26)
    start = hoff + 30 + nlen + xlen
    data = fetch(url, start, start + csize)
    if method == 8:
        data = zlib.decompress(data, -15)
    assert len(data) == usize, (name, len(data), usize)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "wb") as f:
        f.write(data)


def main():
    url, outdir, patterns = sys.argv[1], sys.argv[2], sys.argv[3:]
    for e in central_directory(url):
        if any(fnmatch.fnmatch(e[0], p) for p in patterns):
            out = os.path.join(outdir, os.path.basename(e[0]))
            extract(url, e, out)
            print("%s -> %s (%d bytes)" % (e[0], out, e[3]))


if __name__ == "__main__":
    main()
