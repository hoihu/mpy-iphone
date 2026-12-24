#!/bin/sh
# push.sh [program|pak|preview]...: put the game on the phone, in
# /data/pyramid, where it stays (by default: all three). The arcade's part of
# it (app/game_pyramid.py) goes with tools/deploy.sh.
# Files go in pieces: over USB serial orchard takes 16 MiB at a time.
set -eu
. "$(dirname "$0")/../tools/env.sh"
out=$repo/build/pyramid
put() {     # put FILE NAME
    sum=$(openssl md5 -r "$1" | cut -d' ' -f1)
    if phone_run "cd /data/pyramid 2>/dev/null && echo '$sum  $2' | md5sum -c >/dev/null 2>&1 && echo same" | grep -q same; then echo "$2: there already"; return; fi
    t=$(mktemp -d)
    split -b 15000000 "$1" "$t/$2.part."
    phone_run "mkdir -p /data/pyramid; rm -f /data/pyramid/$2.part.*"
    for f in "$t"/*; do phone_push "$f" "/data/pyramid/$(basename "$f")"; done
    rm -rf "${t:?}"
    phone_run "cd /data/pyramid && cat $2.part.* >$2.new && rm -f $2.part.* && echo '$sum  $2.new' | md5sum -c && mv $2.new $2"
}
[ $# -gt 0 ] || set -- program preview pak
for what in "$@"; do
    case "$what" in
    program)
        COPYFILE_DISABLE=1 tar --no-xattrs --uid 0 --gid 0 -C "$out/phone" -czf "$out/program.tgz" .
        put "$out/program.tgz" program.tgz
        # what runs keeps its files until it ends: unpack beside, then change over
        phone_run 'cd /data/pyramid && rm -rf new && mkdir new && tar xzf program.tgz -C new && rm -rf lib && mv new/lib lib && mv new/pyramid pyramid && mv new/run.sh run.sh && rm -rf new && sync && ls -l' ;;
    preview) put "$out/preview.raw" preview.raw ;;
    pak) put "$out/pyramid.pak" pyramid.pak; phone_run sync ;;
    *) echo "push.sh: program, pak or preview?" >&2; exit 2 ;;
    esac
done
