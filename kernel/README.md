# Kernel

Orchard's apple-4k kernel (OrchardLinux/linux `0a808a73c`, the source of
the published nightly 2026-11-30) plus `patches/`: the iPhone 6 (N61)
cellular modem work by Tom Ballard (tcballard/linux, branch `n61-cellular`,
2026-12-02): HSIC PHY driver, MDM9625M (Mav10) power/reset driver, device
tree for EHCI2 + baseband, QMI WWAN support; and `0006`, the iPhone 6
CS35L19 speaker audio path; and `0007`, a capture driver for the iPhone 6's
Cirrus CS42L67 codec (built-in microphones), reconstructed from iOS 12.5.1's
AppleCS42L67Audio; and `0008` to `0014`, the cameras, most of it taken from
Orchard's kernel as of 2026-12-20 (OrchardLinux/linux `b2dfb67a1`), which is 2,879
commits ahead of our base: the `t8010_isp` driver (Paul Scalise and
others) with its binding (`0009`), the DART changes it needs, runtime PM
and an SMMU on the DART's interrupt (`0008`), the rear camera's autofocus
supply (`0010`, Tom Ballard), the A8's ISP and the iPhone 6's sensors in
the device tree (`0011`) and the driver in the defconfig (`0012`). `0013`
and `0014` are ours: the flashlight (`app/torch.py`) bit-bangs the LED
driver on the ISP's I2C pads as GPIOs, so the ISP takes them back whenever
the cameras power up; and the iPhone 6 gets the 6 Plus's camera modes,
whose sensors it shares (with the table Orchard gives it, pictures were
cut out of the middle of the sensor, and 8 megapixels were out of reach).
The ISP runs Apple's firmware, `apple/isp-s5l8960x.bin`, which
`tools/camera-fw.sh` fetches. GPL-2.0, as the kernel.

`tools/kernel.sh` prepares the tree in `build/linux`; `tools/build.sh` and
`tools/boot.sh` then build and boot it instead of the published kernel.
