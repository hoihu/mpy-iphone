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
