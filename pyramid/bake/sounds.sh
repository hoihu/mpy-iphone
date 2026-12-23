#!/bin/sh
# The game's sounds as files, to play it on the Mac: build/pyramid/snd/*.wav,
# made by the phone's own synthesizer (app/music.py) with its MicroPython.
set -eu
repo=$(cd "$(dirname "$0")/../.." && pwd)
mpy=$repo/build/micropython
[ -x "$mpy" ] || mpy=$(git -C "$repo" worktree list | head -1 | cut -d" " -f1)/build/micropython
mkdir -p "$repo/build/pyramid/snd"
cat > "$repo/build/pyramid/snd/make.py" <<'P'
import sys, time, struct
sys.path.append("/app")
import music
def wav(name, b):
    with open("/snd/%s.wav" % name, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 36 + len(b)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 48000, 96000, 2, 16) + b"data" + struct.pack("<I", len(b)))
        f.write(b)
for n in music.KITS["tomb"]:
    t = time.ticks_ms(); b = music.sound(n); wav(n, b)
    print(n, len(b) // 96, "ms, made in", time.ticks_diff(time.ticks_ms(), t))
for n in ("tomb", "oasis"):
    t = time.ticks_ms(); wav(n, music.render(n)); print(n, time.ticks_diff(time.ticks_ms(), t))
P
podman run --rm --platform linux/arm64 -v "$repo/app:/app:ro" -v "$repo/build/pyramid/snd:/snd" -v "$mpy:/mpy:ro" docker.io/library/alpine:3.22 /mpy -X heapsize=40M /snd/make.py
