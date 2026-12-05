# Shared settings for the tools (sourced).
repo=$(cd "$(dirname "$0")/.." && pwd)
ORCHARD=${ORCHARD:-$(command -v orchard || echo "$HOME/.local/bin/orchard")}
# m1n1 6dde868 with ec086bf1 reverted (orchard#589: the published m1n1 hangs
# USB on the A8). Mach-O for the ibss route, plain build as the payload loader.
M1N1_MACHO=${M1N1_MACHO:-$repo/vendor/m1n1/m1n1-idevice.macho}
M1N1_BIN=${M1N1_BIN:-$repo/vendor/m1n1/m1n1.bin}
