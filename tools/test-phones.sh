#!/bin/bash
# Check the list of phones and the claims (tools/phones.py, and env.sh's use of
# them) on made-up phones: `orchard` is a stand-in that says what $t/usb says.
# No phone, a few seconds.
set -euo pipefail
cd "$(dirname "$0")/.."
t=$(mktemp -d); trap 'rm -rf "${t:?}"' EXIT
export MPY_PHONES_DIR=$t/list ORCHARD=$t/orchard T3CODE_THREAD_ID=anna MPY_TRANSPORT=serial
unset MPY_PHONE MPY_HOST
cat >"$t/orchard" <<'O'
#!/bin/bash
here=$(dirname "$0")
case "$1" in devices) cat "$here/usb" ;; exec) printf 'SERIALTWO\0' ;; *) echo "$*" >>"$here/calls" ;; esac
O
chmod +x "$t/orchard"
fails=0
ok() { if eval "$2"; then echo "ok    $1"; else echo "FAIL  $1"; sed 's/^/      /' "$t/out" 2>/dev/null; fails=$((fails + 1)); fi; }
p() { tools/phones.py "$@" >"$t/out" 2>&1; }
says() { grep -q -- "$1" "$t/out"; }
unit() { printf 'orchard-%s' "$1" | shasum -a 256 | cut -c1-12; }
linux() { echo "{\"mode\":\"linux\",\"ecid\":null,\"location\":\"$2\",\"serial_port\":\"/dev/cu.$2\",\"unit\":\"$(unit "$1")\"}"; }
dfu() { echo "{\"mode\":\"dfu\",\"ecid\":\"$1\",\"location\":\"$2\",\"unit\":null}"; }
usb() { local IFS=,; echo "{\"devices\":[$*]}" >"$t/usb"; }
later() { python3 - "$MPY_PHONES_DIR/claims.json" "$1" <<'P'
import json, sys
c = json.load(open(sys.argv[1]))
for x in c.values():
    for k in ("since", "used", "until"): x[k] -= int(sys.argv[2]) * 60
json.dump(c, open(sys.argv[1], "w"))
P
}

echo "--- the list"
usb "$(linux SERIALONE 0x1)"
ok "empty list, one phone: taken as ever" 'p pick && says "PHONE_PORT=/dev/cu.0x1" && says "not in the list"'
ok "phones get numbers in turn" '[ "$(tools/phones.py add serial=SERIALONE ecid=0xA1 colour=e1ccb5 gb=64)" = 1 ] && [ "$(tools/phones.py add serial=SERIALTWO ecid=a2 colour=silver)" = 2 ]'
ok "the same phone again keeps its number" '[ "$(tools/phones.py add serial=SERIALTWO gb=128)" = 2 ]'
ok "another serial number under a taken number: refused" '! p add 1 serial=OTHER && says "has another serial"'
ok "one phone's number for another: refused" '! p add 1 serial=SERIALTWO && says "belongs to phone 2"'
ok "notes" 'p note 1 "cracked glass" && p list && says "note 1: cracked glass" && p note 1 --drop 1 && ! { p list && says cracked; }'

echo "--- which phone"
ok "the only one" 'p pick && says "PHONE=1"'
usb "$(linux SERIALONE 0x1)" "$(linux SERIALTWO 0x2)"
ok "two and no name: refused" '! p pick && says "more than one phone"'
ok "by number, by colour, by serial number" 'for n in 2 silver serialtwo; do MPY_PHONE=$n p pick && says "PHONE_LOCATION=0x2" || return 1; done'
ok "a name nobody has: refused" '! MPY_PHONE=7 p pick'
usb "$(linux SERIALTWO 0x2)"
ok "the named one is not there, another is: refused" '! MPY_PHONE=1 p pick && says "phone 1 (gold) does not run Linux"'
usb "$(linux SERIALTWO 0x2)" "$(linux NEW 0x3)"
ok "the new one among the known" 'p pick --unlisted && says "PHONE_LOCATION=0x3"'

ok "whatever is claimed, the only one (provision.sh)" 'usb "$(linux NEW 0x3)"; p claim 1 x; MPY_PHONE=only p pick && says "0x3"; p release'

echo "--- claims"
usb "$(linux SERIALONE 0x1)" "$(linux SERIALTWO 0x2)"
ok "claim" 'p claim 2 trying the camera && says "is yours"'
ok "  the thread's tools then go there unasked" 'p pick && says "PHONE=2"'
bert() { T3CODE_THREAD_ID=bert MPY_PHONE=2 "$@"; }
# (this test's worktree is one and the same: take that likeness away)
other() { sed -i '' 's#"tree": ".*"#"tree": "/elsewhere"#' "$MPY_PHONES_DIR/claims.json"; }
other
ok "another thread: no change, told by whom and what for" '! bert p pick --claim x && says "trying the camera" && says "thread anna"'
ok "  but may look, and is told" 'bert p pick && says "PHONE=2" && says "in use by somebody else"'
ok "  cannot release it" '! bert p release 2'
later 20
ok "use makes it last" 'p pick && later 20 && ! bert p pick --claim x'
later 11
ok "unused for half an hour: free" 'bert p pick --claim x && p list && says "thread bert"'
other
ok "by force: told, logged, and the other is told why" 'p claim 2 mine --force "the phone reset" && says "taken over" && grep -q "BY FORCE" "$MPY_PHONES_DIR/log" && other && ! bert p pick --claim x && says "the phone reset"'
ok "a long one" 'p claim 2 night --for 3h && later 170 && ! bert p pick --claim x'
ok "release" 'p release && bert p pick --claim x && T3CODE_THREAD_ID=bert p release'
ok "ten at once: one gets it" '[ "$(for i in 1 2 3 4 5 6 7 8 9 10; do (T3CODE_THREAD_ID=t$i python3 - "$i" 2>/dev/null <<P
import sys; sys.path.insert(0, "tools"); import phones; phones.REPO = "/r" + sys.argv[1]
phones.claim({"1": {}}, "1", "race"); print("got")
P
) & done; wait)" = got ]'
rm -f "$MPY_PHONES_DIR/claims.json"

echo "--- starting from DFU mode"
usb "$(linux SERIALONE 0x1)" "$(dfu 00000000000000A2 0x2)"
ok "the one in DFU mode, and it is claimed" '[ "$(tools/phones.py dfu launch 2>/dev/null)" = "--ecid 00000000000000a2" ] && p list && says "YOURS: launch"'
p release
usb
ok "none there and no name: refused" '! p dfu launch && says "which phone"'
ok "by name" '[ "$(MPY_PHONE=1 tools/phones.py dfu launch 2>/dev/null)" = "--ecid 00000000000000a1" ]'
ok "--ecid given: kept, its claim respected" '[ -z "$(tools/phones.py dfu launch --ecid a1 2>/dev/null)" ] && other && ! T3CODE_THREAD_ID=bert p dfu launch --ecid a1'
rm -f "$MPY_PHONES_DIR/claims.json"

echo "--- the tools"
usb "$(linux SERIALONE 0x1)" "$(linux SERIALTWO 0x2)"
env() { sh -c 'set -eu; . "$0"; '"$1" "$PWD/tools/env.sh" >"$t/out" 2>&1; }
ok "a push goes to the phone meant" 'MPY_PHONE=2 env "phone_push a b" && grep -q "^push --location 0x2 --serial a b" "$t/calls"'
ok "two on one serial port: the second waits" 'tools/phones.py hold /dev/cu.0x2 sh -c "sleep 3; echo first" >"$t/order" & sleep 0.5; p hold /dev/cu.0x2 sh -c "echo second >>$t/order"; wait; [ "$(tr "\n" " " <"$t/order")" = "first second " ] && says "waiting for another tool"'
ok "no name: the script ends before it does anything" 'rm "$t/calls"; ! env "phone_push a b; echo went on" && ! says "went on" && [ ! -e "$t/calls" ]'
ok "over Wi-Fi: the phone that answers" 'MPY_HOST=x MPY_TRANSPORT=wifi env "claim_phone t; echo is \$PHONE" && says "is 2"'
ok "  not the one named: refused" '! MPY_PHONE=1 MPY_HOST=x MPY_TRANSPORT=wifi env "claim_phone t" && says "not 1"'
rm -f "$MPY_PHONES_DIR/claims.json"; p claim 1 tests; other
ok "deploy to somebody else's phone: refused" '! T3CODE_THREAD_ID=bert MPY_PHONE=1 tools/deploy.sh >"$t/out" 2>&1 && says "is in use" && [ ! -e "$t/calls" ]'
echo; [ $fails = 0 ] && echo "all good" || { echo "$fails failed"; exit 1; }
