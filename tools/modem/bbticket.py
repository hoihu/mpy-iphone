#!/usr/bin/env python3
"""Ask Apple's signing server (TSS) for the iPhone 6 modem's ticket
(bbticket.der), as a restore does. Needs the phone's ECID and the modem's
serial number (BbSNUM, from modem/sahara_info.py). The request goes to
gs.apple.com and carries those two identifiers.

    bbticket.py --ecid 0x... --snum 0x........ [--gcid N] [--manifest build/ipsw-12.5.8/BuildManifest.plist]
                [--out secrets/bbticket.der] [--nonce HEX] [--dry-run] [--template FILE]

BbSNUM is the Sahara serial as big-endian bytes (serial 0x0637e31c -> 0637e31c).
The modem asks for a ticket bound to a fresh 20-byte nonce on every boot
(Apple's 0xA2 message), so the phone requests it itself at boot: --template
writes the request with a placeholder nonce for modem/tss.py.
"""
import argparse
import plistlib
import sys
import urllib.request
import uuid

TSS_URL = "http://gs.apple.com/TSS/controller?action=2"
# Apple's gold certificate ID for the iPhone 6's Mav10 modem, as restore tools
# list it for iPhone7,2 (3554301762, the iPhone 5s value, gets STATUS=94).
DEFAULT_GCID = 3840149528
# 20 bytes; tss.py swaps its base64 for the modem's nonce
PLACEHOLDER = b"BbNonce placeholder!"


def identity(manifest, board="n61ap"):
    m = plistlib.load(open(manifest, "rb"))
    for bi in m["BuildIdentities"]:
        info = bi.get("Info", {})
        if info.get("DeviceClass") == board and info.get("RestoreBehavior") == "Erase":
            return bi
    sys.exit("no %s Erase identity in %s" % (board, manifest))


def request(bi, ecid, snum, gcid, nonce):
    req = {
        "@HostPlatformInfo": "mac",
        "@VersionInfo": "libauthinstall-850.0.2",
        "@UUID": str(uuid.uuid4()).upper(),
        "@BBTicket": True,
        "ApECID": ecid,
        "ApChipID": int(bi["ApChipID"], 16),
        "ApBoardID": int(bi["ApBoardID"], 16),
        "ApSecurityDomain": int(bi["ApSecurityDomain"], 16),
        "ApProductionMode": True,
        "UniqueBuildID": bi["UniqueBuildID"],
        "BbChipID": int(bi["BbChipID"], 16),
        "BbGoldCertId": gcid,
        "BbSNUM": snum,
    }
    for k in ("BbProvisioningManifestKeyHash", "BbActivationManifestKeyHash", "BbCalibrationManifestKeyHash",
              "BbFactoryActivationManifestKeyHash", "BbFDRSecurityKeyHash", "BbSkeyId"):
        # Keep empty data (e.g. BbFDRSecurityKeyHash on n61): TSS still needs the
        # key present to emit tag 345, which sbl1/restoresbl1 require.
        if k in bi:
            req[k] = bi[k]
    if nonce:
        req["BbNonce"] = nonce
    fw = dict(bi["Manifest"]["BasebandFirmware"])
    fw.pop("Info", None)
    req["BasebandFirmware"] = fw
    return req


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ecid", required=True, type=lambda s: int(s, 16))
    ap.add_argument("--snum", required=True, help="BbSNUM as hex bytes, as the modem reports them")
    ap.add_argument("--gcid", type=int, default=DEFAULT_GCID)
    ap.add_argument("--nonce", help="BbNonce as hex (optional)")
    ap.add_argument("--manifest", default="build/ipsw-12.5.8/BuildManifest.plist")
    ap.add_argument("--out", default="secrets/bbticket.der")
    ap.add_argument("--dry-run", action="store_true", help="print the request, send nothing")
    ap.add_argument("--template", help="write the request with a nonce placeholder to this file (for modem/tss.py on the phone), send nothing")
    a = ap.parse_args()

    bi = identity(a.manifest)
    nonce = PLACEHOLDER if a.template else (bytes.fromhex(a.nonce) if a.nonce else None)
    req = request(bi, a.ecid, bytes.fromhex(a.snum.replace("0x", "")), a.gcid, nonce)
    body = plistlib.dumps(req)
    if a.template:
        with open(a.template, "wb") as f:
            f.write(body)
        print("wrote %s (%d bytes, BbNonce placeholder)" % (a.template, len(body)))
        return
    if a.dry_run:
        shown = dict(req, BasebandFirmware="(%d digests)" % len(req["BasebandFirmware"]))
        for k, v in shown.items():
            print("%s: %s" % (k, v.hex() if isinstance(v, bytes) else v))
        return
    r = urllib.request.Request(TSS_URL, data=body, headers={
        "Content-Type": 'text/xml; charset="utf-8"', "User-Agent": "InetURL/1.0", "Cache-Control": "no-cache"})
    text = urllib.request.urlopen(r, timeout=60).read().decode("utf-8", "replace")
    # STATUS=0&MESSAGE=SUCCESS&REQUEST_STRING=<plist>
    fields = dict(p.split("=", 1) for p in text.split("&", 2) if "=" in p)
    if fields.get("STATUS") != "0":
        sys.exit("TSS refused: %s" % text[:300])
    resp = plistlib.loads(fields["REQUEST_STRING"].encode())
    ticket = resp.get("BBTicket")
    if not ticket:
        sys.exit("no BBTicket in the response; keys: %s" % sorted(resp))
    with open(a.out, "wb") as f:
        f.write(ticket)
    print("wrote %s (%d bytes)" % (a.out, len(ticket)))
    # the per-device signature blobs for the firmware images (<name>-Blob),
    # stitched into the .mbn files by modem/personalize.py
    blobs = {k: v for k, v in resp.get("BasebandFirmware", {}).items() if isinstance(v, bytes)}
    side = a.out.rsplit(".", 1)[0] + ".plist"
    with open(side, "wb") as f:
        plistlib.dump(resp, f)
    print("wrote %s: %s" % (side, ", ".join("%s (%d)" % (k, len(v)) for k, v in sorted(blobs.items()))))


if __name__ == "__main__":
    main()
