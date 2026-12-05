#!/bin/sh
# Fetch the iPhone 6 modem firmware (Mav10 bbfw) and the BuildManifest from
# Apple's iOS 12.5.8 restore image, by range requests (about 26 MB).
set -eu
. "$(dirname "$0")/../env.sh"
url=https://updates.cdn-apple.com/2026WinterFCS/fullrestores/047-28352/B80B4A86-C206-4C4F-8D35-65579694AEE9/iPhone_4.7_12.5.8_16H88_Restore.ipsw
python3 "$repo/tools/modem/ipsw-extract.py" "$url" "$repo/build/ipsw-12.5.8" 'Firmware/Mav10*' BuildManifest.plist
