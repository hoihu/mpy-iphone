#!/usr/bin/env python3
"""Made-up files where iOS 12 keeps a phone's own: files.py DIR ECID"""
import os
import random
import sys

out, ecid = sys.argv[1], sys.argv[2].upper()
rnd = random.Random(ecid)


def put(path, data):
    path = os.path.join(out, path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def der(tag, *parts):
    body = b"".join(parts)
    return bytes([tag, 0x82]) + len(body).to_bytes(2, "big") + body


def text(s):
    return der(0x16, s)


put("baseband/bbfs/efs1.bin", rnd.randbytes(786432))
F = "system/System/Library/Caches/com.apple.factorydata/"
bbpv = der(0x30, text(b"IMG4"), der(0x30, text(b"IM4P"), text(b"bbpv"), text(b"1"), der(0x04, rnd.randbytes(800))))
put(F + "bbpv-TEST", bbpv)
put(F + "bbcl-TEST", rnd.randbytes(163456))
put(F + "FSCl-TEST", rnd.randbytes(53557))
put(F + "scrt-00007000-" + ecid, rnd.randbytes(5352))
M = "system/usr/local/standalone/firmware/Baseband/Mav10/"
for name in "acdb.mbn apps.mbn bbcfg.mbn bbticket.der dsp3.mbn mba.mbn rpm.mbn sbl1.mbn tz.mbn wdt.mbn".split():
    put(M + name, rnd.randbytes(rnd.randrange(2000, 300000)))
put(M + "qdsp6sw.mbn", rnd.randbytes(46688801))     # the real one's size: it goes over in pieces
put("system/System/Library/CoreServices/SystemVersion.plist",
    b"<plist><dict>\n<key>ProductVersion</key>\n<string>12.5.5</string>\n</dict></plist>\n")
