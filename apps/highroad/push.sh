#!/bin/sh
# push.sh [engine|pak|card]...: put the racer's engine and its assets on the
# phone, in /data/drive, where they stay (by default: all).
# Over USB serial files go in pieces: orchard takes 16 MiB at a time.
set -eu
. "$(dirname "$0")/../tools/env.sh"
out=$repo/build/drive
put() {     # put FILE NAME
    t=$(mktemp -d)
    split -b 15000000 "$1" "$t/$2.part."
    phone_run "mkdir -p /data/drive && rm -f /data/drive/$2.part.*"
    for f in "$t"/*; do
        phone_push "$f" "/data/drive/$(basename "$f")"
    done
    rm -rf "$t"
    sum=$(openssl md5 -r "$1" | cut -d' ' -f1)
    phone_run "cd /data/drive && cat $2.part.* >$2.new && rm $2.part.* && echo '$sum  $2.new' | md5sum -c && mv $2.new $2"
}
[ $# -gt 0 ] || set -- engine pak card
for what in "$@"; do
    case "$what" in
    engine)
        COPYFILE_DISABLE=1 tar --no-xattrs -C "$out" -czf "$out/engine.tgz" engine
        put "$out/engine.tgz" engine.tgz
        phone_run 'cd /data/drive && rm -rf engine.new && mkdir engine.new && tar xzf engine.tgz -C engine.new && rm -rf engine engine.tgz && mv engine.new/engine engine && rm -rf engine.new && sync' ;;
    card) put "$out/card.raw" card.raw ;;
    pak) put "$out/drive.pak" drive.pak; phone_run sync ;;
    *) echo "push.sh: engine, pak or card?" >&2; exit 2 ;;
    esac
done
