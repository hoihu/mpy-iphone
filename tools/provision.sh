#!/bin/bash
# A new iPhone 6, from iOS to mpy-iphone: Orchard's Linux, our system and the
# apps in its flash. THIS ERASES iOS and everything on the phone.
#
#   tools/provision.sh                connect ONE phone in DFU mode, then this
#   tools/provision.sh --prepare      only build what is needed; no phone
#
#   --yes            do not ask before erasing
#   --apps LIST      "released" (default: every app with a release), "none", or
#                    names as tools/app.sh takes them: "fractals pyramid@1.0.0"
#   --no-modem       erase even if the phone's modem files cannot be saved
#                    (they are this one phone's, and exist nowhere else)
#   --ecid ID        this phone and no other
#
# Before erasing, the phone's own calibration, modem firmware and partition
# table are copied to ~/iPhone6-modem-files-ECID and checked there. Keep them,
# and keep them private.
#
# It can be run again at any point: what is done already is not done twice,
# and a phone that has mpy-iphone keeps its data and gets the new system.
# The phone has to be in DFU mode twice: at the start, and for the first start
# from flash at the end.
set -euo pipefail
. "$(dirname "$0")/env.sh"
cd "$repo"
die() { echo "provision: $*" >&2; exit 1; }
step() { printf '\n== %s\n' "$*"; }

yes= apps=released modem=1 ecid= prepare=
while [ $# -gt 0 ]; do
    case "$1" in
    --yes) yes=1 ;;
    --prepare) prepare=1 ;;
    --no-modem) modem= ;;
    --apps) [ $# -gt 1 ] || die "--apps needs a list"; apps=$2; shift ;;
    --ecid) [ $# -gt 1 ] || die "--ecid needs an ID"; ecid=$2; shift ;;
    -h | --help) sed -n '2,23p' "$0" | sed 's/^# \{0,1\}//'; exit ;;
    *) die "what is '$1'? (--help)" ;;
    esac
    shift
done

# Never over Wi-Fi: that could be another phone.
unset MPY_HOST
[ "$MPY_TRANSPORT" != wifi ] || MPY_TRANSPORT=auto
export MPY_TRANSPORT COPYFILE_DISABLE=1
# The one on the cable, whichever phone this thread may have claimed
[ -z "${MPY_PHONE:-}" ] || die "leave out MPY_PHONE; --ecid ID names the phone"
export MPY_PHONE=only
# The modem ticket in secrets/ belongs to another phone.
export UNIT_SECRETS=
work=$repo/build/provision
box=docker.io/library/alpine:3.22
mkdir -p "$work"

# --- the phone on the cable -------------------------------------------------

# "MODE BOARD ECID LOCATION" of the one device there is; empty without one.
device() {
    "$ORCHARD" devices --json 2>/dev/null | python3 -c '
import json, sys
try: d = json.load(sys.stdin).get("devices", [])
except ValueError: d = []
if len(d) > 1: print("many - - -")
elif d: print(*[d[0].get(k) or "-" for k in ("mode", "board", "ecid", "location")])'
}
dfu_steps() {
    cat <<'E'

  Put the phone in DFU mode, on the cable:
    1. Hold Home and Power for 10 seconds.
    2. Let go of Power, keep holding Home for 10 more seconds.
    3. Let go. The screen stays black.
  If the Mac offers to restore or update the phone, click Cancel.

E
}
# Wait for the one phone in DFU mode; sets $ecid.
wait_dfu() {
    local told= i=0 mode board id where
    while [ $i -lt "${DFU_WAIT:-900}" ]; do
        read -r mode board id where <<<"$(device) - - - -"
        case "$mode" in
        many) die "more than one phone is connected; leave only the one to set up" ;;
        dfu)
            [ "$board" = n61 ] || die "this is a '$board'; mpy-iphone runs on the iPhone 6 (n61) only"
            [ -z "$ecid" ] || [ "$(same_id "$ecid")" = "$(same_id "$id")" ] || die "this is phone $id, not $ecid"
            ecid=$(same_id "$id"); return ;;
        esac
        [ -n "$told" ] || { dfu_steps; told=1; }
        sleep 1; i=$((i + 1))
    done
    die "no phone in DFU mode"
}
same_id() { python3 -c 'import sys; print("%016x" % int(sys.argv[1], 16))' "$1"; }
one_linux() {
    local i=0 mode rest
    while [ $i -lt 40 ]; do
        read -r mode rest <<<"$(device) -"
        case "$mode" in linux) return ;; many) die "more than one phone is connected; leave only the one to set up" ;; esac
        sleep 1; i=$((i + 1))
    done
    return 1
}
phone() { phone_run "sh /run/prov/phone.sh $*" | tr -d '\r'; }
value() { sed -n "s/^$1=//p" <<<"$2" | tail -1; }
# phone_push in pieces: over serial a file may have 16 MiB
push_big() {
    local t f; t=$(mktemp -d "$work/push.XXXXXX")
    split -b 15000000 "$1" "$t/x."
    phone_run "rm -f $2.x.*"
    for f in "$t"/x.*; do phone_push "$f" "$2.${f##*/}"; done
    rm -rf "${t:?}"
    phone_run "cat $2.x.* >$2 && rm -f $2.x.*"
    phone_run "echo '$(openssl md5 -r "$1" | cut -d' ' -f1)  $2' | md5sum -c >/dev/null" || die "$1 arrived damaged"
}

# --- 1. everything that has to be built -------------------------------------

step "Building what the phone needs"
[ -x "$ORCHARD" ] || die "there is no orchard: https://github.com/OrchardLinux/tools"
# Worktrees lack what git ignores: take it from the main checkout.
main=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
[ -f "$M1N1_MACHO" ] || M1N1_MACHO=$main/vendor/m1n1/m1n1-idevice.macho
[ -f "$M1N1_BIN" ] || M1N1_BIN=$main/vendor/m1n1/m1n1.bin
[ -f "$M1N1_MACHO" ] && [ -f "$M1N1_BIN" ] || die "vendor/m1n1 has no m1n1 binaries (README, m1n1)"
export M1N1_MACHO M1N1_BIN
wifi=$repo/secrets/wpa_supplicant.conf
[ -f "$wifi" ] || wifi=$main/secrets/wpa_supplicant.conf
[ -f "$wifi" ] || { wifi=; echo "No Wi-Fi settings (tools/wifi.sh): the phone will have none."; }

started=
podman_up() {
    podman info >/dev/null 2>&1 && return
    podman machine start >/dev/null || die "podman does not start"
    started=1
}
cleanup() { rm -rf "$work"/push.*; [ -z "$started" ] || [ -n "$(podman ps -q 2>/dev/null)" ] || podman machine stop >/dev/null 2>&1 || true; }
trap cleanup EXIT

[ -x build/micropython ] || { podman_up; micropython/build.sh; }
[ -x build/n61-sahara ] && [ -x build/n61-qmi-probe ] || { podman_up; tools/modem/build-tools.sh; }
KERNEL_OUT=$(KERNEL_OUT='' tools/kernel-build.sh 2>/dev/null) || { podman_up; KERNEL_OUT=$(tools/kernel-build.sh); }
export KERNEL_OUT
key=$(cat tools/provision/*.[ch] | shasum -a 256 | cut -d' ' -f1)
if [ "$(cat "$work/tools.key" 2>/dev/null)" != "$key" ]; then
    podman_up
    mkdir -p "$work/tools/fs"
    podman run --rm --platform linux/arm64 -v "$repo/tools/provision:/src:ro" -v "$work/tools:/o" "$box" sh -euc '
apk add --no-cache build-base linux-headers e2fsprogs dosfstools sfdisk >/dev/null
gcc -std=gnu11 -O2 -static -Wno-unused-function -o /o/apfs-scan /src/apfs-scan.c && strip /o/apfs-scan
for b in mke2fs e2fsck mkfs.fat sfdisk; do
    p=$(command -v $b); cp -L "$p" /o/fs/
    ldd "$p" | grep -oE "/[^ ]+\.so[^ ]*" | sort -u | while read -r l; do cp -L "$l" /o/fs/; done
done
cp /etc/mke2fs.conf /o/fs/'
    echo "$key" >"$work/tools.key"
fi
tar --no-xattrs -C "$work/tools" -czf "$work/tools.tgz" apfs-scan fs
tools/build.sh >"$work/build.log" 2>&1 || { tail -8 "$work/build.log"; die "the image was not built"; }
echo "Kernel, system and tools are ready."
[ -z "$prepare" ] || exit 0

# --- 2. Linux from RAM ------------------------------------------------------

# A phone that an earlier run started is still good: known by its serial number.
running=
read -r mode board id where <<<"$(device) - - - -"
if [ "$mode" = linux ] && [ -f "$work/session" ]; then
    read -r s_ecid s_serial <"$work/session"
    now=$(phone_run "tr -d '\\0' <\${DT:-/proc/device-tree}/serial-number; ! grep -q root=PARTUUID /proc/cmdline || echo -flash" | tr -d '\r\n') || now=
    if [ -n "$now" ] && [ "$now" = "$s_serial" ] && { [ -z "$ecid" ] || [ "$(same_id "$ecid")" = "$s_ecid" ]; }; then
        ecid=$s_ecid running=1
        echo "Going on with phone $ecid, which already runs from RAM."
    fi
fi
if [ -z "$running" ]; then
    step "Starting Linux from RAM (nothing is written yet)"
    rm -f "$work/session"
    wait_dfu
    echo "iPhone 6, ECID $ecid"
    "$repo/tools/boot.sh" --ecid "$ecid" >"$work/boot.log" 2>&1 || { tail -5 "$work/boot.log"; die "Linux did not start; put the phone in DFU mode and run this again"; }
    one_linux || die "Linux does not answer; put the phone in DFU mode and run this again"
fi
claim_phone "tools/provision.sh"
pick_transport
phone_run "rm -rf /run/prov; mkdir -p /run/prov/in"
phone_push "$work/tools.tgz" /run/prov/tools.tgz
phone_push "$repo/tools/provision/phone.sh" /run/prov/phone.sh
phone_run "cd /run/prov && tar xzf tools.tgz && rm tools.tgz"
info=$(phone info) || die "$info"
serial=$(value serial "$info") state=$(value state "$info") gb=$(value gb "$info") battery=$(value battery "$info")
[ "$(value board "$info")" = apple,n61 ] || die "this is no iPhone 6: $(value board "$info")"
[ -n "$serial" ] || die "the phone does not tell its serial number"
echo "$ecid $serial" >"$work/session"
number=$(phones add serial="$serial" ecid="$ecid" gb="$gb" colour="$(phone_colour)")
export MPY_PHONE=$number
claim_phone "tools/provision.sh"        # (a new phone was not in the list before)
echo "$gb GB, serial number $serial, battery ${battery:-?} %, on the flash: $state"
if [ -n "$battery" ] && [ "$battery" -lt 15 ]; then die "charge the phone first (it charges now, while Linux runs); then run this again"; fi

# --- 3. what is this phone's alone ------------------------------------------

backup=${BACKUP_DIR:-$HOME}/iPhone6-modem-files-$ecid
MAV10="acdb.mbn apps.mbn bbcfg.mbn bbticket.der dsp3.mbn mba.mbn qdsp6sw.mbn rpm.mbn sbl1.mbn tz.mbn wdt.mbn"
sums_ok() { (cd "$1" && [ -s all.sha256 ] && shasum -s -c -a 256 all.sha256 2>/dev/null); }
# Is it whole, does it have what the modem needs, and is it this phone's?
has_modem() {
    local f
    for f in $MAV10; do [ -s "$1/unit/mav10/$f" ] || { echo "missing: $f"; return 1; }; done
    [ -s "$1/unit/efs1.bin" ] || { echo "missing: efs1.bin"; return 1; }
    [ "$(ls "$1"/unit/factory/bbcl-* 2>/dev/null | wc -l)" -eq 1 ] && [ "$(ls "$1"/unit/factory/bbpv-* 2>/dev/null | wc -l)" -eq 1 ] || { echo "missing: modem calibration"; return 1; }
    for f in "$1"/unit/factory/scrt-*; do
        [ -e "$f" ] || continue
        [ "$(same_id "${f##*-}")" = "$ecid" ] || { echo "these files belong to phone ${f##*-}"; return 1; }
    done
}
if [ "$state" = apple ]; then
    step "Saving this phone's own files"
    if [ -d "$backup" ] && sums_ok "$backup"; then
        echo "They are saved already."
    else
        [ ! -e "$backup" ] || die "$backup exists but is not whole; look at it and move it away"
        out=$(MPY_TIMEOUT=170 phone backup) || die "$out"
        t=$(mktemp -d "$backup.part.XXXXXX"); chmod 700 "$t"
        i=0; while [ $i -lt "$(value parts "$out")" ]; do phone_pull "/run/prov/part.$(printf %02d $i)" "$t/part.$(printf %02d $i)"; i=$((i + 1)); done
        cat "$t"/part.* >"$t/all.tgz"
        [ "$(shasum -a 256 "$t/all.tgz" | cut -d' ' -f1)" = "$(value sum "$out")" ] || die "the copy arrived damaged; nothing was erased ($t)"
        tar -xzf "$t/all.tgz" -C "$t"; rm -f "$t"/part.* "$t/all.tgz"
        sums_ok "$t" || die "the copy arrived damaged; nothing was erased ($t)"
        chmod -R go-rwx "$t"; mv "$t" "$backup"
        phone_run "rm -f /run/prov/part.*"
        echo "$(wc -l <"$backup/all.sha256" | tr -d ' ') files, checked: $backup"
    fi
    why=$(has_modem "$backup") || {
        [ -z "$modem" ] || die "$why. Without it the phone will never have GPS or mobile data again; nothing was erased. --no-modem goes on regardless"
        echo "Going on without modem files: $why"
    }
    ls "$backup"/unit/factory/FSCl-* >/dev/null 2>&1 || echo "Note: iOS has no Touch ID calibration here (FSCl)."
fi

# --- 4. erase ---------------------------------------------------------------

case "$state" in
apple | half | empty)
    if [ "$state" = apple ]; then
        ios=$(sed -n '/ProductVersion/{n;s/.*<string>\(.*\)<.*/\1/p;}' "$backup/unit/SystemVersion.plist" 2>/dev/null || true)
        used=$(sed -n "s/^volume [0-9]* 'Data' .*files \([0-9]*\) used \([0-9]*\) .*/\1 \2/p" "$backup/scan.txt" | awk '{printf "%d files, %.1f GB", $1, $2 * 4096 / 1e9}')
        step "ERASING iOS ${ios:-} on iPhone 6 $serial ($gb GB)"
        echo "User data on it: ${used:-unknown}. It cannot be brought back."
    else
        step "ERASING iPhone 6 $serial ($gb GB): there is no iOS on it"
    fi
    if [ -z "$yes" ]; then
        [ -t 0 ] || die "nobody here to ask; --yes erases without asking"
        read -r -p "Type the serial number to erase this phone: " answer
        [ "$answer" = "$serial" ] || die "nothing was erased"
    fi
    out=$(MPY_TIMEOUT=170 phone erase "$serial") || die "$out"
    echo "Erased and partitioned." ;;
mpy) step "mpy-iphone is on this phone already: its data stays, the system is renewed" ;;
*) die "there is something else on this flash (another Linux?); nothing was changed" ;;
esac

# --- 5. install -------------------------------------------------------------

step "Installing"
in=$(mktemp -d "$work/push.XXXXXX"); chmod 700 "$in"; mkdir "$in/in"
if [ -d "$backup" ] && sums_ok "$backup" && has_modem "$backup" >/dev/null; then
    mkdir "$in/in/mav10"
    for f in $MAV10; do cp "$backup/unit/mav10/$f" "$in/in/mav10/"; done
    python3 tools/modem/wrap-unit.py "$backup/unit/efs1.bin" "$backup/unit/factory" "$in/in/modem" >/dev/null
fi
# /data's Wi-Fi settings win over the image's: do not undo a change made there
[ -z "$wifi" ] || [ "$state" = mpy ] || cp "$wifi" "$in/in/wpa_supplicant.conf"
(cd "$in/in" && find . -type f ! -name files.md5 | while read -r f; do openssl md5 -r "$f"; done | sed 's/ \*/  /' >files.md5)
[ -s "$in/in/files.md5" ] || echo "$(openssl md5 -r /dev/null | cut -d' ' -f1)  /dev/null" >"$in/in/files.md5"
tar --no-xattrs --uid 0 --gid 0 -C "$in" -czf "$in/in.tgz" in
push_big "$in/in.tgz" /run/prov/in.tgz
phone_run "cd /run/prov && rm -rf in && tar xzf in.tgz && rm in.tgz"
out=$(MPY_TIMEOUT=60 phone data) || die "$out"
echo "$out"
# A phone that lay around empty has lost the time, and nothing else sets it.
phone_run "date -u -s @$(date +%s) >/dev/null && hwclock -u -w" || echo "Note: the clock could not be set."

if [ "$apps" = released ]; then
    tags=$(git ls-remote --tags origin 2>/dev/null) || die "GitHub does not answer; --apps none goes on without apps"
    apps=
    for f in apps/*/app.json; do
        n=$(basename "$(dirname "$f")")
        v=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$f")
        if grep -q "refs/tags/$n-v$v\$" <<<"$tags"; then apps="$apps $n@$v"; else echo "$n $v has no release: left out (tools/app.sh install $n)"; fi
    done
fi
# shellcheck disable=SC2086
[ "$apps" = none ] || [ -z "$apps" ] || tools/app.sh install $apps

tools/install-boot.sh >"$work/install.log" 2>&1 || { tail -5 "$work/install.log"; die "the boot files were not written"; }
out=$(MPY_TIMEOUT=90 phone check) || die "$out"
[ "$(value check "$out")" = ok ] || die "$out"
[ "$(value linux "$out")" = "$(openssl md5 -r "$KERNEL_OUT/Image.gz" | cut -d' ' -f1)" ] || die "the kernel does not read back as written"
[ "$(value devicetree "$out")" = "$(openssl md5 -r "$KERNEL_OUT/dtbs/t7000-n61.dtb" | cut -d' ' -f1)" ] || die "the device tree does not read back as written"
echo "Kernel, system and boot entry are in the flash, and read back right."

# --- 6. the first start from flash ------------------------------------------

step "First start from the phone's own flash"
rm -f "$work/session"
phone_run "sync; (sleep 1; poweroff -f) >/dev/null 2>&1 &" || true
i=0; while [ $i -lt 20 ]; do read -r mode rest <<<"$(device) -"; [ "$mode" = linux ] || break; sleep 1; i=$((i + 1)); done
wait_dfu
again="tools/launch.sh --ecid $ecid"
"$ORCHARD" launch --ibss --m1n1 "$M1N1_MACHO" --ecid "$ecid" --wait 60 >"$work/launch.log" 2>&1 || {
    tail -5 "$work/launch.log"; die "it did not start. Everything is installed; the phone's screen says why. Again: DFU mode, then $again"; }
one_linux || die "it started, but does not answer over USB"
out=$(MPY_TIMEOUT=170 phone_run 'i=0; while [ "$(cat /run/storage.state 2>/dev/null)" != ready ] && [ $i -lt 20 ]; do sleep 1; i=$((i+1)); done
i=0; while [ -f /data/secrets/wpa_supplicant.conf ] && [ "$(cat /run/net/wifi-state 2>/dev/null)" != connected ] && [ $i -lt 60 ]; do sleep 1; i=$((i+1)); done
i=0; while [ -f /data/firmware/mav10/bbticket.der ] && [ ! -e /run/modem.state ] && ! grep -q failed /run/gps.json 2>/dev/null && [ $i -lt 80 ]; do sleep 1; i=$((i+1)); done
grep -q root=PARTUUID /proc/cmdline && echo flash=yes; echo "storage=$(cat /run/storage.state)"; echo "wifi=$(cat /run/net/wifi-state 2>/dev/null)"; if [ -e /run/modem.state ]; then echo "modem=$(cat /run/modem.state)"; elif [ -f /data/firmware/mav10/bbticket.der ]; then echo "modem=did not start (/run/modem.log)"; else echo "modem=no files for it"; fi' | tr -d '\r')
[ "$(value flash "$out")" = yes ] && [ "$(value storage "$out")" = ready ] || die "it runs, but not as it should: $out"
tag_phone || true
cat <<E

Done: iPhone 6 $serial (ECID $ecid) runs mpy-iphone from its own flash.
  Wi-Fi: $(value wifi "$out"); modem: $(value modem "$out")
  It is phone $number in tools/phone.sh list: put a label on it.
  After it was off or empty: DFU mode, then  $again
E
[ ! -d "$backup" ] || echo "  Its own files, to keep and keep private: $backup"
