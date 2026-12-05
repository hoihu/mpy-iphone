#!/bin/sh
# Set the Wi-Fi network: writes secrets/wpa_supplicant.conf (the passphrase is
# stored only as its WPA hash) and, when the phone is running, applies it live.
#   tools/wifi.sh SSID_FILE PASSWORD_FILE   (files keep secrets off the command line)
#   tools/wifi.sh --apply                   (re-push the existing config)
set -eu
. "$(dirname "$0")/env.sh"
conf=$repo/secrets/wpa_supplicant.conf
if [ "${1:-}" != "--apply" ]; then
    python3 - "$1" "$2" "$conf" <<'PY'
import hashlib, os, sys
ssid = open(sys.argv[1]).read().strip("\r\n")
pw = open(sys.argv[2]).read().strip("\r\n")
if not 8 <= len(pw) <= 63:
    sys.exit("WPA passphrase must be 8..63 characters")
psk = hashlib.pbkdf2_hmac("sha1", pw.encode(), ssid.encode(), 4096, 32).hex()
esc = ssid.replace("\\", "\\\\").replace('"', '\\"')
fd = os.open(sys.argv[3], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.write('ctrl_interface=/run/wpa_supplicant\nupdate_config=0\n\n')
    f.write('network={\n\tssid="%s"\n\tpsk=%s\n\tscan_ssid=1\n}\n' % (esc, psk))
print("wrote", sys.argv[3])
PY
fi
if "$ORCHARD" exec -- true >/dev/null 2>&1; then
    "$ORCHARD" push "$conf" /run/wpa_supplicant.conf >/dev/null
    "$ORCHARD" exec -- sh -c 'chmod 600 /run/wpa_supplicant.conf; /usr/libexec/wifi-up >/run/wifi.log 2>&1 &'
    echo "applied on the phone"
fi
