#!/bin/sh
# card.sh [SPEC]: the picture on the game's card in the arcade menu, made by
# the game itself: build/highroad/card.raw (width, height, pixels). package.sh
# puts it on the phone.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$(cd "$here/../.." && pwd)/build/highroad
mkdir -p "$out/card"
podman run --rm --platform linux/arm64 -v "$out:/out" drive-build /out/drive-card /out/drive.pak --shots /out/card "${1:-3.4:orbit:at=60}"
python3 - "$out/card/00.ppm" "$out/card.raw" <<'EOT'
import struct, sys
from PIL import Image
im = Image.open(sys.argv[1]).convert("RGB").resize((1000, 200), Image.LANCZOS)
im.save(sys.argv[2][:-4] + ".png")
b = bytearray(1000 * 200 * 4)
r, g, bl = (c.tobytes() for c in im.split())
b[0::4], b[1::4], b[2::4], b[3::4] = bl, g, r, b"\xff" * len(r)
open(sys.argv[2], "wb").write(struct.pack("<2I", 1000, 200) + b)
EOT
rm "$out/card/00.ppm"
