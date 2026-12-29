#!/bin/sh
# Get the camera ISP's firmware out of Apple's restore image (apple_fw in
# env.sh, which reads about 1 MB of it): the file adc-athena.bin.gz, unpacked,
# is what the kernel's t8010_isp driver loads as apple/isp-s5l8960x.bin.
# Prints the file's path.
set -eu
. "$(dirname "$0")/env.sh"
apple_fw "$CAMERA_FW" d2775f8db51adbf391a4cacb4da0030917d12dd1c39367963359b4051669ed45 \
    System/Library/PrivateFrameworks/H6ISPServices.framework/adc-athena.bin.gz
echo "$CAMERA_FW"
