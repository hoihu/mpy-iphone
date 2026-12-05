#!/usr/bin/env python3
"""Convert a raw XRGB8888 framebuffer dump to PNG: fb2png.py RAW[.gz] WIDTH HEIGHT STRIDE OUT.png"""
import gzip
import struct
import sys
import zlib

src, w, h, stride, dst = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
raw = (gzip.open if src.endswith(".gz") else open)(src, "rb").read()
rows = bytearray()
for y in range(h):
    line = raw[y * stride:y * stride + w * 4]
    rgb = bytearray(w * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = line[2::4], line[1::4], line[0::4]
    rows += b"\x00" + rgb


def chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


open(dst, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                      + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b""))
