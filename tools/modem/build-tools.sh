#!/bin/sh
# Build the modem's userspace tools (modem/*.c) as static aarch64 binaries into build/.
set -eu
. "$(dirname "$0")/../env.sh"
podman run --rm --platform linux/arm64 -v "$repo/modem:/src:ro" -v "$repo/build:/out" \
    docker.io/library/alpine:3.22 sh -euc 'apk add --no-cache build-base linux-headers >/dev/null
for p in n61-sahara n61-qmi-probe; do gcc -O2 -static -Wall -o /out/$p /src/$p.c && strip /out/$p; done'
