# Kernel

Orchard's apple-4k kernel (OrchardLinux/linux `0a808a73c`, the source of
the published nightly 2026-11-30) plus `patches/`: the iPhone 6 (N61)
cellular modem work by Tom Ballard (tcballard/linux, branch `n61-cellular`,
2026-12-02): HSIC PHY driver, MDM9625M (Mav10) power/reset driver, device
tree for EHCI2 + baseband, QMI WWAN support; and `0006`, the iPhone 6
CS35L19 speaker audio path. GPL-2.0, as the kernel.

`tools/kernel.sh` prepares the tree in `build/linux`; `tools/build.sh` and
`tools/boot.sh` then build and boot it instead of the published kernel.
