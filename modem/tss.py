# Ask Apple's signing server (TSS) for the modem's ticket, bound to the nonce
# the modem just sent (Apple's Sahara 0xA2 message). The request itself
# (ECID, BbSNUM, firmware digests) is prepared on the Mac by
# tools/modem/bbticket.py --template; this only swaps in the nonce.
#
#   import tss; ticket = tss.ticket("/usr/share/mpy-modem/tss-request.plist", nonce)
#   micropython tss.py <template> <nonce hex> <out.der>      (by hand)
import binascii
import socket
import sys

HOST = "gs.apple.com"
PLACEHOLDER = b"QmJOb25jZSBwbGFjZWhvbGRlciE="  # base64 of b"BbNonce placeholder!"


def b64(data):
    return binascii.b2a_base64(data).strip()


def _data_after(text, key):
    k = text.find(b"<key>" + key + b"</key>")
    if k < 0:
        return None
    a = text.find(b"<data>", k) + 6
    b = text.find(b"</data>", a)
    return binascii.a2b_base64(b"".join(text[a:b].split()))


def ticket(template, nonce, timeout=30):
    body = open(template, "rb").read()
    if PLACEHOLDER not in body or len(nonce) != 20:
        raise ValueError("tss: bad template or nonce")
    body = body.replace(PLACEHOLDER, b64(nonce))
    addr = socket.getaddrinfo(HOST, 80, 0, socket.SOCK_STREAM)[0][-1]
    s = socket.socket()
    s.settimeout(timeout)
    s.connect(addr)
    s.write(b"POST /TSS/controller?action=2 HTTP/1.1\r\nHost: %s\r\n"
            b"Content-Type: text/xml; charset=\"utf-8\"\r\nUser-Agent: InetURL/1.0\r\n"
            b"Cache-Control: no-cache\r\nConnection: close\r\nContent-Length: %d\r\n\r\n"
            % (HOST.encode(), len(body)))
    s.write(body)
    resp = b""
    while True:
        chunk = s.read(4096)
        if not chunk:
            break
        resp += chunk
    s.close()
    text = resp.split(b"\r\n\r\n", 1)[-1]
    if b"STATUS=0&" not in text[:40]:
        raise OSError("tss: %s" % text[:120])
    t = _data_after(text, b"BBTicket")
    if not t:
        raise OSError("tss: no BBTicket in the response")
    return t


if __name__ == "__main__":
    t = ticket(sys.argv[1], binascii.unhexlify(sys.argv[2]))
    open(sys.argv[3], "wb").write(t)
    print("tss: %s (%d bytes)" % (sys.argv[3], len(t)))
