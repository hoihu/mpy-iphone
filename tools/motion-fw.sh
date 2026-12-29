#!/bin/sh
# Get the firmware of the motion coprocessor (M8: accelerometer, gyroscope,
# compass) out of Apple's restore image (apple_fw in env.sh). The kernel's
# apple-oscar driver sends it to the M8, which has no flash of its own, as
# apple/n61-oscar.bin (188 KB).
# Prints the file's path.
set -eu
. "$(dirname "$0")/env.sh"
apple_fw "$MOTION_FW" 2ab41485ea4e4ac728f60643c82b9a156c7c35b3347a66937efca1ef2a34d0df \
    usr/standalone/firmware/oscar/coremotion-oscar2-iphone7.image
echo "$MOTION_FW"
