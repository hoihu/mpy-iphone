#!/bin/sh
# Play on this Mac: a mouse button is a finger; or W A S D and the arrow keys
# (right click: look with the mouse), Space jumps, C ducks, M is the map.
set -eu
cd "$(dirname "$0")/../.."
[ -x build/magnetar/magnetar-mac ] || apps/magnetar/build-mac.sh
exec build/magnetar/magnetar-mac -pak build/magnetar/magnetar.pak "$@"
