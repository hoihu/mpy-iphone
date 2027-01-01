#!/bin/sh
# 2400 pyramids, eight hundred-packs at a time, and a few with every check the
# compiler knows (not AddressSanitizer: it hangs at the start on macOS 26): is each of them whole, and can it be won?
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/pyramid; b=build/pyramid
f="-g -std=gnu11 -Wall -Wno-missing-field-initializers apps/pyramid/tests/maze_test.c apps/pyramid/src/maze.c -lm"
cc -O2 $f -o $b/maze_test & cc -O1 -fsanitize=undefined,bounds -fno-sanitize-recover=all $f -o $b/maze_san & wait
for i in 0 1 2 3 4 5 6 7; do $b/maze_test $((i * 300 + 1)) $((i * 300 + 300)) >$b/maze.$i 2>&1 & done
$b/maze_san 1 20 >$b/maze.san 2>&1 &
wait
cat $b/maze.[0-7] $b/maze.san | sed 's/seed [0-9]*: //' | sort | uniq -c | sort -rn | head -40
[ "$(cat $b/maze.[0-7] $b/maze.san | grep -c 'maze_test: ok')" = 9 ]
