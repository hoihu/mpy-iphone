#!/bin/bash
# The machine plays on the phone's own screen, silently: demo.sh [SECONDS [HALL]].
# Says how fast it ran, and whether the GPU complained. The app stops meanwhile.
set -euo pipefail
cd "$(dirname "$0")/../../.."; . tools/env.sh; repo=$PWD
s=${1:-120}; h=${2:-0}
MPY_TIMEOUT=$((s + 60)) phone_run "A=/data/apps/magnetar; /usr/libexec/mpy-app stop; sleep 1; n=\$(dmesg | wc -l)
timeout $((s + 30)) \$A/bin/run.sh -pak \$A/data/magnetar.pak -demo $s -n $h >/run/magnetar.demolog 2>&1 </dev/null; echo \"end: \$?\"
/usr/libexec/mpy-app start; grep magnetar: /run/magnetar.demolog; dmesg | tail -n +\$((n + 1)) | grep -vE 'doorbell|MESA' | tail -5"
