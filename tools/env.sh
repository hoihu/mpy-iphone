# Shared settings and helpers for the tools (sourced).
repo=$(cd "$(dirname "$0")/.." && pwd)
ORCHARD=${ORCHARD:-$(command -v orchard || echo "$HOME/.local/bin/orchard")}
# m1n1 6dde868 with ec086bf1 reverted (orchard#589: the published m1n1 hangs
# USB on the A8). Mach-O for the ibss route, plain build as the payload loader.
M1N1_MACHO=${M1N1_MACHO:-$repo/vendor/m1n1/m1n1-idevice.macho}
M1N1_BIN=${M1N1_BIN:-$repo/vendor/m1n1/m1n1.bin}
# Our kernel: Orchard's published kernel source plus kernel/patches (the iPhone
# 6 modem). tools/kernel.sh prepares it in build/linux; without it the build
# uses Orchard's published kernel.
KERNEL_DIR=${KERNEL_DIR:-$repo/build/linux}
# The camera ISP's firmware, fetched by tools/camera-fw.sh (shared by all
# checkouts of this repository).
CAMERA_FW=${CAMERA_FW:-$HOME/Library/Caches/mpy-iphone/isp-s5l8960x.bin}
# The same for the motion coprocessor's, by tools/motion-fw.sh.
MOTION_FW=${MOTION_FW:-$HOME/Library/Caches/mpy-iphone/n61-oscar.bin}
# The same for the video encoder's, by tools/encoder-fw.sh.
ENCODER_FW=${ENCODER_FW:-$HOME/Library/Caches/mpy-iphone/ave-t7001.bin}
# The camera sensors' tuning files, a directory: tools/camera-tuning.sh.
CAMERA_TUNING=${CAMERA_TUNING:-$HOME/Library/Caches/mpy-iphone/camera-tuning}

# apple_fw FILE SHA256 MEMBER: a file out of Apple's restore image for the
# iPhone 6 (iOS 12.5.1, the one Orchard takes the other firmware from), once,
# to FILE; a .gz is unpacked. Apple's files are not ours to hand out, so they
# are fetched (only their part of the image is read) and kept outside the
# repository; tools/stage.sh puts them into the image.
apple_fw() {
    _sum() { { shasum -a 256 "$1" 2>/dev/null || sha256sum "$1"; } | cut -d' ' -f1; }
    if [ -f "$1" ] && [ "$(_sum "$1")" = "$2" ]; then return 0; fi
    mkdir -p "$(dirname "$1")"
    _tmp=$(mktemp -d)
    trap 'rm -rf "$_tmp"' EXIT
    "$ORCHARD" fw cat "https://updates.cdn-apple.com/2021WinterFCS/fullrestores/001-90777/D1E46A9D-8C08-41DA-AA56-013C1D118A57/iPhone_4.7_12.5.1_16H22_Restore.ipsw" \
        --image OS --board n61ap "$3" > "$_tmp/fw"
    case "$3" in *.gz) mv "$_tmp/fw" "$_tmp/fw.gz"; gunzip "$_tmp/fw.gz" ;; esac
    _got=$(_sum "$_tmp/fw")
    if [ "$_got" != "$2" ]; then
        echo "$(basename "$1"): unexpected firmware (sha256 $_got)" >&2
        return 1
    fi
    mv "$_tmp/fw" "$1"
}

# A kernel that tools/kernel-build.sh has built already goes in as it is, when
# KERNEL_OUT names it (tools/provision.sh does that).
kernel_args() {
    if [ -n "${KERNEL_OUT:-}" ]; then echo --kernel-dir "$KERNEL_OUT"
    elif [ -e "$KERNEL_DIR/.git" ]; then echo --kernel "$KERNEL_DIR"; fi
}

# How to reach the running phone:
#   MPY_TRANSPORT=usb     SSH over the USB network (orchard's default)
#   MPY_TRANSPORT=wifi    SSH over Wi-Fi to MPY_HOST (the phone's Wi-Fi address);
#                         works with the cable unplugged
#   MPY_TRANSPORT=serial  the USB serial root shell; needs no network at all
#   MPY_TRANSPORT=auto    (default) wifi if MPY_HOST is set, else usb if it
#                         answers, else serial
# macOS only lets apps with the Local Network permission reach the phone's
# network addresses; without it, auto falls back to serial.
MPY_TRANSPORT=${MPY_TRANSPORT:-auto}

pick_transport() {
    [ "$MPY_TRANSPORT" = auto ] || return 0
    if [ -n "${MPY_HOST:-}" ]; then
        MPY_TRANSPORT=wifi
    elif nc -z -G 2 172.16.42.1 22 >/dev/null 2>&1 && "$ORCHARD" exec -- true >/dev/null 2>&1; then
        MPY_TRANSPORT=usb
    else
        MPY_TRANSPORT=serial
    fi
    echo "transport: $MPY_TRANSPORT" >&2
}

# phone_push LOCAL REMOTE
phone_push() {
    pick_transport
    case "$MPY_TRANSPORT" in
    usb) "$ORCHARD" push "$1" "$2" >/dev/null ;;
    wifi) "$ORCHARD" push --host "$MPY_HOST" --ram "$1" "$2" >/dev/null ;;
    serial) "$ORCHARD" push --serial "$1" "$2" >/dev/null ;;
    *) echo "unknown MPY_TRANSPORT=$MPY_TRANSPORT" >&2; return 2 ;;
    esac
}

# phone_pull REMOTE LOCAL (over serial at most 16 MiB)
phone_pull() {
    pick_transport
    case "$MPY_TRANSPORT" in
    usb) "$ORCHARD" pull "$1" "$2" >/dev/null ;;
    wifi) "$ORCHARD" pull --host "$MPY_HOST" --ram "$1" "$2" >/dev/null ;;
    serial) "$ORCHARD" pull --serial "$1" "$2" >/dev/null ;;
    *) echo "unknown MPY_TRANSPORT=$MPY_TRANSPORT" >&2; return 2 ;;
    esac
}

# phone_run 'SHELL SCRIPT' — runs it with sh on the phone; output and status come back.
phone_run() {
    pick_transport
    if [ "$MPY_TRANSPORT" = serial ]; then
        "$repo/tools/serial.py" --timeout "${MPY_TIMEOUT:-120}" "$1"
        return
    fi
    # Over SSH the command line is re-split by the remote shell; a pushed
    # script file keeps any quoting intact.
    tmp=$(mktemp)
    printf '%s\n' "$1" > "$tmp"
    phone_push "$tmp" /run/mpy-cmd.sh
    rm -f "$tmp"
    if [ "$MPY_TRANSPORT" = wifi ]; then
        "$ORCHARD" exec --host "$MPY_HOST" --ram -- sh /run/mpy-cmd.sh
    else
        "$ORCHARD" exec -- sh /run/mpy-cmd.sh
    fi
}
