#!/bin/sh
# Build the server (src/) as one static aarch64 Linux program, build/webcam/webcam,
# and the program that measures the camera and the network (build/webcam/bench).
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$(cd "$here/../.." && pwd)/build/webcam
mkdir -p "$out"
podman build -q -t webcam-build - >/dev/null <<'EOT'
FROM docker.io/library/alpine:3.22
RUN apk add --no-cache build-base linux-headers python3
EOT
podman run --rm --platform linux/arm64 -v "$here:/src:ro" -v "$here/../../micropython/modules/v4l2:/nv12:ro" -v "$out:/out" webcam-build sh -euc '
F="-O2 -march=armv8-a -static -Wall -Wextra -I/tmp -I/src/src -I/nv12"
python3 -c "
d = open(\"/src/src/page.html\", \"rb\").read()
print(\"static const unsigned char page_html[] = {%s};\" % \",\".join(map(str, d)))
print(\"static const unsigned page_html_len = %d;\" % len(d))" >/tmp/page.h
cd /src/src
cc $F -o /out/webcam main.c pack.c video.c preview.c /nv12/nv12.c -lm
strip /out/webcam
cc $F -o /out/bench ../tests/bench.c video.c
'
ls -l "$out/webcam"
