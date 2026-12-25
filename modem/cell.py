# What the modem says about the cellular side, for gpsd.py (which writes it to
# /run/cell.json for the app), and the radio's switch. Reading only asks: it
# changes nothing in the modem, starts no scan, and turns no radio on.
#
#   {"radio": "online" | "low power" | ..., "calibrated": bool, "sim": str,
#    "reg": str, "roaming": bool, "net": operator's name or number, "tech": "LTE" | "UMTS" | "GSM",
#    "band": LTE band, "channel":, "rssi":, "rsrp":, "rsrq":, "snr":,
#    "cell": cell id, "tac":, "data": IP address of the data call,
#    "error": why the switch failed, "updated": unix time}
#
# What the modem doesn't tell is None. The phone's own numbers (IMEI, IMSI,
# phone number) stay out of it.
import json
import struct
import time

import cellular
from cellular import DMS, NAS, OP_MODES, REG, name
from qmi import QmiError, result

RADIO = {4: "GSM", 5: "UMTS", 8: "LTE"}
SIM = {1: "SIM locked: PIN", 2: "SIM locked: PIN", 3: "SIM locked: PUK", 4: "SIM checking", 5: "SIM blocked",
       6: "SIM refused", 7: "SIM ready"}

# LTE: band, first and last downlink channel (3GPP 36.101)
BANDS = ((1, 0, 599), (2, 600, 1199), (3, 1200, 1949), (4, 1950, 2399), (5, 2400, 2649), (7, 2750, 3449),
         (8, 3450, 3799), (12, 5010, 5179), (13, 5180, 5279), (17, 5730, 5849), (18, 5850, 5999),
         (19, 6000, 6149), (20, 6150, 6449), (25, 8040, 8689), (26, 8690, 9039), (28, 9210, 9659),
         (38, 37750, 38249), (39, 38250, 38649), (40, 38650, 39649), (41, 39650, 41589))


def lte_band(channel):
    for band, first, last in BANDS:
        if first <= channel <= last:
            return band
    return None


def signal(tlvs):
    """The strength of the best radio in NAS signal info."""
    if 0x14 in tlvs:
        rssi, rsrq, rsrp, snr = struct.unpack("<bbhh", tlvs[0x14][:6])
        return {"tech": "LTE", "rssi": rssi, "rsrq": rsrq, "rsrp": rsrp, "snr": snr / 10}
    if 0x13 in tlvs:
        return {"tech": "UMTS", "rssi": struct.unpack("<b", tlvs[0x13][:1])[0]}
    if 0x12 in tlvs:
        return {"tech": "GSM", "rssi": struct.unpack("<b", tlvs[0x12][:1])[0]}
    return {}


def channel(tlvs):
    """Radio and channel in use, from NAS RF band info."""
    v = tlvs.get(0x01, b"\0")
    if v[0] and len(v) >= 6:
        radio, _, ch = struct.unpack_from("<BHH", v, 1)
        out = {"channel": ch}
        if radio in RADIO:
            out["tech"] = RADIO[radio]
        if radio == 8:
            out["band"] = lte_band(ch)
        return out
    return {}


def lte_cell(tlvs):
    """The serving LTE cell, from NAS cell location info."""
    v = tlvs.get(0x13, b"")
    if len(v) < 12:
        return {}
    # idle, operator (3), tracking area, cell id, channel, ...
    tac, cell, ch = struct.unpack_from("<HIH", v, 4)
    return {"tac": tac, "cell": cell, "channel": ch, "band": lte_band(ch)}


class Cell:
    """The questions, with QMI clients that live as long as the connection."""

    def __init__(self, q):
        self.q = q
        self.dms = q.alloc(DMS)
        self.nas = q.alloc(NAS)
        self.calibrated = None

    def switch(self, on):
        """Turn the radio on or off. Returns None, or why it stays off."""
        q = self.q
        try:
            if not on:
                if cellular.op_mode(q, self.dms) == cellular.ONLINE:
                    cellular.down(q, self.dms)
            elif not cellular.calibrated(q):
                return "Modem not calibrated"
            else:
                cellular.set_op_mode(q, self.dms, cellular.ONLINE)
        except QmiError as e:
            if on:
                cellular.attempt(cellular.set_op_mode, q, self.dms, cellular.LOW_POWER)
            return "Modem refused (%s)" % str(e).split()[-1]
        return None

    def _ask(self, msgid, parse):
        t = self.q.request(NAS, self.nas, msgid, timeout_ms=2000, check=False)
        return parse(t) if result(t)[0] == 0 else {}

    def read(self):
        q = self.q
        if self.calibrated is None:
            self.calibrated = cellular.calibrated(q)
        out = {"calibrated": self.calibrated, "roaming": False, "net": None, "tech": None, "band": None,
               "channel": None, "rssi": None, "rsrp": None, "rsrq": None, "snr": None, "cell": None,
               "tac": None, "data": cellular.address(), "reg": None}
        mode = cellular.op_mode(q, self.dms)
        out["radio"] = name(OP_MODES, mode)
        card, app = cellular.sim(q)
        out["sim"] = "No SIM" if card != 1 else SIM.get(app, "SIM unknown")
        if mode == cellular.ONLINE:
            reg, _, roaming, net = cellular.serving(q, self.nas)
            out.update(reg=name(REG, reg), roaming=reg == 1 and roaming, net=net.split(" ", 1)[-1] or None)
            for msgid, parse in ((0x004F, signal), (0x0031, channel), (0x0043, lte_cell)):
                out.update(self._ask(msgid, parse))
        out["updated"] = time.time()
        return out


def save(state, path="/run/cell.json"):
    import os
    with open(path + ".tmp", "w") as f:
        json.dump(state, f)
    os.rename(path + ".tmp", path)
