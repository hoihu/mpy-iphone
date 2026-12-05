# Fetch the modem firmware (Mav10 bbfw) straight from Apple's iOS 12.5.8
# restore image over Wi-Fi: one HTTPS range request for the bbfw's compressed
# bytes (offsets in firmware.json), inflated on the fly, checked against the
# SHA-256 recorded there, then its .mbn images unpacked into the firmware
# directory. The pinned hash is the integrity check, so TLS certificates are
# not verified (MicroPython has no CA store here).
#
#   micropython fetch_fw.py [firmware.json] [/lib/firmware/apple/mav10]
import deflate
import hashlib
import json
import os
import socket
import ssl
import struct
import sys

here = sys.argv[0].rsplit("/", 1)[0] if "/" in sys.argv[0] else "."
INFO = sys.argv[1] if len(sys.argv) > 1 else here + "/firmware.json"
DEST = sys.argv[2] if len(sys.argv) > 2 else "/lib/firmware/apple/mav10"
BBFW = "/run/mav10.bbfw"


def mkdirs(path):
    cur = ""
    for part in path.strip("/").split("/"):
        cur += "/" + part
        try:
            os.mkdir(cur)
        except OSError:
            pass


def https_range(url, start, length):
    assert url.startswith("https://")
    host, path = url[8:].split("/", 1)
    addr = socket.getaddrinfo(host, 443, 0, socket.SOCK_STREAM)[0][-1]
    s = socket.socket()
    s.connect(addr)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.verify_mode = ssl.CERT_NONE
    s = ctx.wrap_socket(s, server_hostname=host)
    s.write(("GET /%s HTTP/1.1\r\nHost: %s\r\nRange: bytes=%d-%d\r\nUser-Agent: mpy-iphone\r\n"
             "Connection: close\r\n\r\n" % (path, host, start, start + length - 1)).encode())
    status = s.readline()
    if b" 206 " not in status:
        raise OSError("HTTP: %s" % status)
    while s.readline() not in (b"\r\n", b""):
        pass
    return s


def fetch(info):
    print("fetching %d bytes of %s" % (info["csize"], info["member"]))
    body = https_range(info["url"], info["data_offset"], info["csize"])
    raw = BBFW + ".z"
    buf = bytearray(65536)
    got = 0
    with open(raw, "wb") as out:
        while got < info["csize"]:
            n = body.readinto(buf)
            if not n:
                break
            out.write(memoryview(buf)[:n])
            got += n
            if got % (4 << 20) < n:
                print("  %d MB" % (got >> 20))
    body.close()
    if got != info["csize"]:
        os.remove(raw)
        raise OSError("download cut short: %d of %d bytes" % (got, info["csize"]))
    # inflate from the local file (MicroPython's DeflateIO can't read the TLS socket)
    h = hashlib.sha256()
    total = 0
    with open(raw, "rb") as zf, open(BBFW, "wb") as out:
        src = deflate.DeflateIO(zf, deflate.RAW, 15) if info["method"] == 8 else zf
        while True:
            n = src.readinto(buf)
            if not n:
                break
            chunk = memoryview(buf)[:n]
            h.update(chunk)
            out.write(chunk)
            total += n
    os.remove(raw)
    digest = "".join("%02x" % b for b in h.digest())
    if total != info["usize"] or digest != info["sha256"]:
        os.remove(BBFW)
        raise OSError("bbfw mismatch: %d bytes, sha256 %s" % (total, digest))
    print("bbfw ok (%d bytes, sha256 verified)" % total)


def unzip(path, dest, suffix=".mbn"):
    """Unpack the members ending in suffix from a local zip (stored or deflated)."""
    mkdirs(dest)
    f = open(path, "rb")
    f.seek(0, 2)
    size = f.tell()
    f.seek(max(0, size - 65558))
    tail = f.read()
    eocd = tail.rfind(b"PK\x05\x06")
    count, cd_size, cd_off = struct.unpack_from("<HII", tail, eocd + 10)
    f.seek(cd_off)
    cd = f.read(cd_size)
    i = 0
    for _ in range(count):
        method, = struct.unpack_from("<H", cd, i + 10)
        csize, usize = struct.unpack_from("<II", cd, i + 20)
        nlen, xlen, clen = struct.unpack_from("<HHH", cd, i + 28)
        hoff, = struct.unpack_from("<I", cd, i + 42)
        name = cd[i + 46:i + 46 + nlen].decode()
        i += 46 + nlen + xlen + clen
        if not name.endswith(suffix) or "/" in name:
            continue
        f.seek(hoff)
        lh = f.read(30)
        lnlen, lxlen = struct.unpack_from("<HH", lh, 26)
        f.seek(hoff + 30 + lnlen + lxlen)
        src = deflate.DeflateIO(f, deflate.RAW, 15) if method == 8 else f
        left = usize
        buf = bytearray(65536)
        with open(dest + "/" + name, "wb") as out:
            while left > 0:
                n = src.readinto(memoryview(buf)[:min(len(buf), left)])
                if not n:
                    raise OSError("short member " + name)
                out.write(memoryview(buf)[:n])
                left -= n
        print("  %s (%d bytes)" % (name, usize))
    f.close()


def main():
    info = json.load(open(INFO))
    try:
        os.stat(DEST + "/sbl1.mbn")
        print("firmware already in", DEST)
        return
    except OSError:
        pass
    fetch(info)
    unzip(BBFW, DEST)
    os.remove(BBFW)
    print("firmware ready in", DEST)


main()
