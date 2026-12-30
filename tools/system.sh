#!/bin/sh
# system.sh DIR: what runs in /run/app on the phone, put together in DIR: the
# system (system/) and what apps and games share (sdk/). For deploy.sh,
# stage.sh and sim.sh.
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
d=${1:?}
mkdir -p "$d/apps"
rm -f "${d:?}"/*.py "${d:?}"/apps/*.py          # (emptied, not removed: see sim.sh)
cp "$repo"/system/*.py "$repo"/sdk/*.py "$d/"
cp "$repo"/system/apps/*.py "$d/apps/"
for sub in fonts pictures; do                   # lettering, and what is behind the home screen
    mkdir -p "$d/$sub"
    rm -f "${d:?}/$sub"/*
    cp "$repo/system/$sub"/* "$d/$sub/"
done
