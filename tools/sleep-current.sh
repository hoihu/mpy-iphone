#!/bin/sh
# Measure what the phone draws asleep, on battery, with its own fuel gauge.
#
#   tools/sleep-current.sh                 the sleep as the app does it
#   tools/sleep-current.sh 'PRE' 'POST'    with shell commands (on the phone)
#                                          just before the suspend and just
#                                          after the wake-up, to try a saving
#
# It arms a logger on the phone and then waits. You:
#   1. unplug the cable; one short buzz, about 20 s later, says the phone
#      is asleep now (0.2 s: easy to miss, so go by the clock)
#   2. leave it for five minutes or more (longer is more exact)
#   3. press Home (Home, Power and, since the kernel of 2026-12-20, the
#      cable going back in wake it: Home first); a long buzz says it is done
#   4. plug the cable back in: the result is printed here
#
# The sleep is the app's own (payload/rootfs/usr/libexec/phone-sleep), with
# the app stopped and the backlight off. Two numbers come back: the gauge's
# current right at the wake-up (its average over the last second of the
# sleep) and the average from its charge counter (1 mAh steps: five minutes
# resolve about 12 mA).
set -eu
. "$(dirname "$0")/env.sh"
claim_phone "tools/sleep-current.sh"
pre=${1:-}
post=${2:-}
tmp=$(mktemp)
cat > "$tmp" <<'EOF'
B=/sys/class/power_supply/battery
U=/sys/class/power_supply/usb
BL=$(ls -d /sys/class/backlight/* | head -1)
LOG=/run/sleep-current.txt
log() { echo "$*" >> $LOG; }
cur() { echo $(( $(cat $B/current_now) / 1000 )); }
buzz() { ( cd /run/app && micropython -c "import haptic; haptic.buzz($1, 1.0)" ) >/dev/null 2>&1; }
: > $LOG
# TEST=1 (a dry run on the cable): no waiting, and the kernel wakes up by
# itself after a few seconds (pm_test).
if [ -z "${TEST:-}" ]; then
    while [ "$(cat $U/online)" = 1 ]; do sleep 0.5; done
else
    echo devices > /sys/power/pm_test
fi
/usr/libexec/mpy-app stop
echo stop > /run/gps.cmd
level=$(cat $BL/brightness)
echo 0 > $BL/brightness
sleep 8
s=0
for i in 1 2 3 4 5 6 7 8; do s=$((s + $(cur))); sleep 1; done
log "awake, display off, GPS off: $((s / 8)) mA"
[ -z "$PRE" ] || log "before the suspend: $PRE"
buzz 200
sleep 2
t0=$(date +%s); q0=$(cat $B/charge_now)
/usr/libexec/phone-sleep || log "the suspend failed"
t1=$(date +%s); q1=$(cat $B/charge_now)
[ -z "${TEST:-}" ] || echo none > /sys/power/pm_test
echo "$level" > $BL/brightness
/usr/libexec/mpy-app start
dt=$((t1 - t0)); [ "$dt" -gt 0 ] || dt=1
log "$(cat /run/phone-sleep.last)"
log "average by the charge counter, wake-up included: $(( (q1 - q0) * 36 / dt / 10 )) mA over $dt s"
buzz 1200
log end
EOF
phone_push "$tmp" /run/sleep-current.sh
rm -f "$tmp"
# The quoting survives the trip as a script file, not as a command line.
args=$(mktemp)
printf 'export PRE=%s POST=%s TEST=%s\n' "$(printf '%s' "$pre" | sed "s/'/'\\\\''/g; s/^/'/; s/\$/'/")" \
    "$(printf '%s' "$post" | sed "s/'/'\\\\''/g; s/^/'/; s/\$/'/")" "${TEST:-}" > "$args"
phone_push "$args" /run/sleep-current.env
rm -f "$args"
phone_run '. /run/sleep-current.env; setsid sh /run/sleep-current.sh </dev/null >/run/sleep-current.out 2>&1 & echo armed'
if [ -z "${TEST:-}" ]; then
    echo "Unplug the cable now. Short buzz: asleep. Wait 5 minutes or more, press Home,"
    echo "and after the long buzz plug the cable back in."
fi
# The phone is out of reach while the cable is out: keep asking.
until out=$(phone_run 'grep -q "^end" /run/sleep-current.txt && cat /run/sleep-current.txt' 2>/dev/null) &&
    printf '%s\n' "$out" | grep -q '^end'; do
    sleep 5
done
printf '%s\n' "$out" | grep -v '^end'
