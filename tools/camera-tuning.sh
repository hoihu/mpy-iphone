#!/bin/sh
# Get the cameras' tuning files (Apple calls them set-files: noise, sharpness,
# colour and lens shading for each sensor) out of Apple's restore image, for
# tools/stage.sh. Without them the cameras work, but the ISP does not know its
# sensors: pictures are noisier, flatter and darker to the corners.
#
# In iOS 12 they are not files of their own but parts of a library inside the
# dyld cache, a file of more than a gigabyte. Orchard's tool knows how to read
# only those parts (about 8 MB); what to look for is tools/camera-tuning (from
# Orchard's own description of the iPhone 6). Tools before 0.4 give up on a
# file of that size: then a newer one, checked against its checksum, is
# fetched for this alone and kept beside the results.
# Prints the directory with the files.
set -eu
. "$(dirname "$0")/env.sh"
sums='393aeccfc7d4f2732bc1f30996eada9d04289a4da3da8ea3fc9da626e1a230e1  isp-s8000-set-1421_01.bin
84504ac2f0ebbdfc6f1312d2f67b2d2de37f927817e1de17b0ddd7673d259642  isp-s8000-set-1422_01.bin
a3c9634202f677019a21044fe498456d9933191d7d99511b976b936eb370e739  isp-s8000-set-8421_01.bin
ad173bd6dc36b33b6a198c126185417a4dcf18c6f31bfe123cd17ad7ffb5ff59  isp-s8000-set-8422_01.bin
886b8658efa35fd4cc224d255235d1a5a6b6c570a4934f6aca14b46a35cac789  isp-s8000-set-8423_01.bin'
sum() { { shasum -a 256 "$1" 2>/dev/null || sha256sum "$1" 2>/dev/null; } | cut -d' ' -f1; }
check() {
    echo "$sums" | while read -r want file; do
        [ "$(sum "$1/$file")" = "$want" ] || exit 1
    done
}
if check "$CAMERA_TUNING"; then echo "$CAMERA_TUNING"; exit; fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
get() { "$1" fw build n61 --type peripheral --data "$repo/tools/camera-tuning" --cache "$tmp/cache" --out "$tmp/out" >"$tmp/log" 2>&1; }
if ! get "$ORCHARD"; then
    case "$(uname -s)-$(uname -m)" in
    Darwin-*) name=orchard-macos want=0c1ff5cd3c57b1fe30b8ab0a15fba22872d683303beb68ba41e109e7bf274914 ;;
    Linux-aarch64) name=orchard-linux-aarch64 want=6e4ec2607d2f67e7de8427752ada2a1ff13a485cc456beb37638ea7a8322cab6 ;;
    Linux-x86_64) name=orchard-linux-x86_64 want=5664d1bffb7d063efcc0c2b4b165ba3861ce79305cf1a88ba74b87afc689b9db ;;
    *) echo "camera-tuning: $ORCHARD cannot do it: $(tail -1 "$tmp/log")" >&2; exit 1 ;;
    esac
    tool=$(dirname "$CAMERA_TUNING")/orchard-0.4.68
    if [ "$(sum "$tool")" != "$want" ]; then
        echo "camera-tuning: fetching Orchard's tool 0.4.68 for this" >&2
        curl -fsSL -o "$tmp/tool" "https://github.com/OrchardLinux/tools/releases/download/v0.4.68/$name"
        if [ "$(sum "$tmp/tool")" != "$want" ]; then
            echo "camera-tuning: the tool is not the one expected" >&2
            exit 1
        fi
        chmod 755 "$tmp/tool"
        mkdir -p "$(dirname "$tool")"
        mv "$tmp/tool" "$tool"
    fi
    rm -rf "$tmp/out"
    get "$tool" || { echo "camera-tuning: $(tail -1 "$tmp/log")" >&2; exit 1; }
fi
check "$tmp/out/lib/firmware/apple" || { echo "camera-tuning: unexpected files" >&2; exit 1; }
mkdir -p "$CAMERA_TUNING"
cp "$tmp"/out/lib/firmware/apple/isp-s8000-set-*.bin "$CAMERA_TUNING/"
echo "$CAMERA_TUNING"
