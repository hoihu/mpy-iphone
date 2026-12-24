#!/bin/sh
# Run the UI off-screen with the phone's MicroPython binary (arm64 Linux
# container): a preview, or a test, without the phone.
#   tools/sim.sh           the first pane, as build/screen.png
#   tools/sim.sh SCRIPT    play a script of taps, swipes and buttons (the
#                          steps are listed in system/sim.py); every `shot NAME`
#                          in it becomes build/sim/NAME.png
# The packages are apps/ as it stands; MPY_PACKAGES=build/apps takes the ones
# built by tools/app.sh instead.
# The app's output (what it prints, and any traceback) goes to the terminal.
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
[ -x "$repo/build/micropython" ] || "$repo/micropython/build.sh"
"$repo/tools/system.sh" "$repo/build/system"
run() {
    podman run --rm --platform linux/arm64 \
        -v "$repo/build/system:/app:ro" -v "$repo/build:/out" -w /app \
        -v "$(cd "$repo/${MPY_PACKAGES:-apps}" && pwd):/apps:ro" -e MPY_APPS=/apps \
        -e TZ="${TZ:-CET-1CEST,M3.5.0,M10.5.0/3}" "$@" \
        docker.io/library/alpine:3.22 /out/micropython -X heapsize="${MPY_HEAP:-16M}" main.py
}
if [ $# -eq 0 ]; then
    run -e MPY_SIM=/out/screen.ppm
    python3 "$repo/tools/ppm2png.py" "$repo/build/screen.ppm" "$repo/build/screen.png"
    echo "$repo/build/screen.png"
    exit 0
fi
script=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
# Emptied, not removed: the container's view of a directory made anew can lag.
mkdir -p "$repo/build/sim"
rm -f "$repo"/build/sim/*.ppm "$repo"/build/sim/*.png
run -e MPY_SIM=/out/sim/screen.ppm -e MPY_SIM_SCRIPT=/script -v "$script:/script:ro"
for f in "$repo"/build/sim/*.ppm; do
    [ -e "$f" ] || continue
    python3 "$repo/tools/ppm2png.py" "$f" "${f%.ppm}.png"
    rm -f "$f"
    echo "${f%.ppm}.png"
done
