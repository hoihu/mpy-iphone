#!/bin/sh
# Which iPhone is which, and who is using it. A phone's name is the number on
# its label.
#
#   tools/phone.sh                    the phones: looks, numbers, notes, claims
#   tools/phone.sh claim N 'WHAT FOR' take it; from then on this thread's tools
#                                     go to it without being told
#        --for 3h                     free again after 3 hours without use (30m)
#        --force 'WHY'                although somebody else has it: abandoned
#   tools/phone.sh release [N]        done with it
#   tools/phone.sh show [N]           its number on its screen for 5 seconds; the
#                                     app there waits and goes on after it
#   tools/phone.sh note N 'TEXT'      what others should know (note N --drop 1)
#   tools/phone.sh set N colour=...   also gb, serial, ecid, imei
#   tools/phone.sh add [N]            the connected phone that is not in the list
#   tools/phone.sh tag [N]            write N's entry to the phone itself, for
#                                     Settings, About (tools/deploy.sh does too)
#
# For one command: MPY_PHONE=N tools/deploy.sh. Tools that change a phone claim
# it themselves, and refuse one that is somebody else's; those that only look
# say so and go on. The claim is on this computer, so a phone that restarts
# keeps it. The list: phones.py.
set -eu
. "$(dirname "$0")/env.sh"
cmd=${1:-list}; [ $# -eq 0 ] || shift
case "$cmd" in
list | claim | release | note | set) phones "$cmd" "$@" ;;
add)
    [ -z "${MPY_HOST:-}" ] || { echo "phone: add works over USB" >&2; exit 1; }
    _is=$(phones pick --unlisted); eval "$_is"
    PHONE_AT="--location $PHONE_LOCATION" PHONE_PICKED=1
    serial=$(phone_run 'tr -d "\0" </proc/device-tree/serial-number' | tr -d '\r\n')
    [ -n "$serial" ] || { echo "phone: it does not tell its serial number" >&2; exit 1; }
    gb=$(phone_run "awk '\$4 == \"asp0n1\" {printf \"%d\", \$3 * 1024 / 1e9}' /proc/partitions" | tr -d '\r\n')
    PHONE=$(phones add "$@" serial="$serial" gb="$gb" colour="$(phone_colour)")
    tag_phone
    phones list ;;
tag)
    [ -z "${1:-}" ] || export MPY_PHONE="$1"
    claim_phone "tools/phone.sh tag"
    tag_phone ;;
show)
    [ -z "${1:-}" ] || export MPY_PHONE="$1"
    claim_phone "tools/phone.sh show"
    [ -n "$PHONE" ] || { echo "phone: it has no number yet: tools/phone.sh add" >&2; exit 1; }
    phone_push "$repo/tools/phone-show.py" /run/phone-show.py
    # The app is halted, not ended, and its picture put back.
    phone_run "p=\$(cat /run/app.pid 2>/dev/null); trap '[ -z \"\$p\" ] || kill -CONT \$p' EXIT; trap 'exit 1' INT TERM HUP
[ -z \"\$p\" ] || kill -STOP \$p
micropython -X heapsize=24M /run/phone-show.py $PHONE 5; s=\$?; rm -f /run/phone-show.py; exit \$s" ;;
help | -h | --help) sed -n '2,26p' "$0" | sed 's/^# \{0,1\}//' ;;
*) echo "phone: what is '$cmd'? (tools/phone.sh help)" >&2; exit 2 ;;
esac
