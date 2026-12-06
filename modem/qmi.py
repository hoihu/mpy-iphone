# Minimal QMI client for MicroPython (unix port): QMUX framing over a cdc-wdm
# character device, CTL client allocation, requests with TLVs, indications.
#
#   q = Qmi("/dev/cdc-wdm0")
#   cid = q.alloc(LOC)
#   tlvs = q.request(LOC, cid, 0x0021, {1: struct.pack("<Q", mask)})
#   for svc, cid, msgid, tlvs in q.indications(timeout_ms): ...
import select
import struct

CTL, WDS, DMS, NAS, PDS, UIM, LOC = 0x00, 0x01, 0x02, 0x03, 0x06, 0x0B, 0x10


class QmiError(Exception):
    pass


def pack_tlvs(tlvs):
    out = b""
    for t in sorted(tlvs):
        v = tlvs[t]
        out += struct.pack("<BH", t, len(v)) + v
    return out


def unpack_tlvs(buf):
    tlvs, i = {}, 0
    while i + 3 <= len(buf):
        t, ln = struct.unpack_from("<BH", buf, i)
        tlvs[t] = buf[i + 3:i + 3 + ln]
        i += 3 + ln
    return tlvs


def result(tlvs):
    """(result, error) from the mandatory result TLV 0x02; (0, 0) is success."""
    r = tlvs.get(0x02)
    if r is None or len(r) < 4:
        return (None, None)
    return struct.unpack("<HH", r[:4])


class Qmi:
    def __init__(self, path="/dev/cdc-wdm0", log=None):
        self.f = open(path, "r+b")
        self.poll = select.poll()
        self.poll.register(self.f, select.POLLIN)
        self.ctl_tx = 1
        self.tx = 1
        self.pending = []  # indications that arrived while waiting for a response
        self.log = log
        self.cids = {}

    def close(self):
        for svc, cid in list(self.cids.items()):
            try:
                self.release(svc, cid)
            except Exception:
                pass
        self.f.close()

    # --- framing
    def _send(self, svc, cid, sdu):
        # QMUX: 0x01, length (excluding the 0x01), flags 0x00 (from host), service, client
        self.f.write(struct.pack("<BHBBB", 0x01, 5 + len(sdu), 0x00, svc, cid) + sdu)

    def _recv(self, timeout_ms):
        if not self.poll.poll(timeout_ms):
            return None
        # MicroPython's FileIO.read(n) loops until n bytes arrive, which would
        # block on cdc-wdm after a single short QMUX packet. Read the 3-byte
        # QMUX prefix (0x01, u16 len) first, then the exact remaining bytes.
        hdr = self.f.read(3)
        if not hdr or len(hdr) < 3 or hdr[0] != 0x01:
            return None
        ln, = struct.unpack_from("<H", hdr, 1)
        if ln < 5:
            return None
        rest = self.f.read(ln - 2)
        if not rest or len(rest) < ln - 2:
            return None
        data = hdr + rest
        _, ln, flags, svc, cid = struct.unpack_from("<BHBBB", data)
        sdu = data[6:1 + ln]
        if svc == CTL:
            sflags, tx, msgid, tlen = struct.unpack_from("<BBHH", sdu)
            body = sdu[6:6 + tlen]
        else:
            sflags, tx, msgid, tlen = struct.unpack_from("<BHHH", sdu)
            body = sdu[7:7 + tlen]
        return svc, cid, sflags, tx, msgid, unpack_tlvs(body)

    # --- requests
    def request(self, svc, cid, msgid, tlvs=None, timeout_ms=5000, check=True):
        body = pack_tlvs(tlvs or {})
        if svc == CTL:
            tx = self.ctl_tx = (self.ctl_tx % 255) + 1
            self._send(CTL, 0, struct.pack("<BBHH", 0x00, tx, msgid, len(body)) + body)
        else:
            tx = self.tx = (self.tx % 65535) + 1
            self._send(svc, cid, struct.pack("<BHHH", 0x00, tx, msgid, len(body)) + body)
        while True:
            m = self._recv(timeout_ms)
            if m is None:
                raise QmiError("timeout: svc %#x msg %#06x" % (svc, msgid))
            rsvc, rcid, sflags, rtx, rmsg, rtlvs = m
            is_ind = (sflags & 0x04) if rsvc != CTL else (sflags & 0x02)
            if is_ind:
                self.pending.append((rsvc, rcid, rmsg, rtlvs))
                continue
            if rsvc == svc and rtx == tx and rmsg == msgid:
                if check:
                    res, err = result(rtlvs)
                    if res != 0:
                        raise QmiError("svc %#x msg %#06x failed: error %s" % (svc, msgid, err))
                return rtlvs
            if self.log:
                self.log("stray message svc %#x msg %#06x" % (rsvc, rmsg))

    def alloc(self, svc):
        tlvs = self.request(CTL, 0, 0x0022, {0x01: bytes([svc])})
        s, cid = tlvs[0x01][0], tlvs[0x01][1]
        self.cids[s] = cid
        return cid

    def release(self, svc, cid):
        self.request(CTL, 0, 0x0023, {0x01: bytes([svc, cid])}, check=False)
        self.cids.pop(svc, None)

    def indications(self, timeout_ms):
        """Yield (svc, cid, msgid, tlvs) for indications until timeout_ms passes without one."""
        while self.pending:
            yield self.pending.pop(0)
        while True:
            m = self._recv(timeout_ms)
            if m is None:
                return
            svc, cid, sflags, tx, msgid, tlvs = m
            yield svc, cid, msgid, tlvs
