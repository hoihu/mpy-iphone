# Kernel

Orchard's apple-4k kernel (OrchardLinux/linux `9f150f524`, its `main` of
the evening of 2026-12-29, Linux 7.4) plus `patches/`:

- `0001` to `0005`, the iPhone 6 (N61) cellular modem work by Tom Ballard
  (tcballard/linux, branch `n61-cellular`, 2026-12-02): HSIC PHY driver,
  MDM9625M (Mav10) power/reset driver, device tree for EHCI2 + baseband,
  QMI WWAN support.
- `0006` and `0007`, the cameras, ours on top of Orchard's `t8010_isp`
  driver (Paul Scalise and others): the flashlight (`system/torch.py`)
  bit-bangs the LED driver on the ISP's I2C pads as GPIOs, so the ISP takes
  them back whenever the cameras power up; and the iPhone 6 gets the 6
  Plus's camera modes, whose sensors it shares (with the table Orchard gives
  it, pictures were cut out of the middle of the sensor, and 8 megapixels
  were out of reach). The ISP runs Apple's firmware,
  `apple/isp-s5l8960x.bin`, which `tools/camera-fw.sh` fetches.
- `0008` to `0010`, the audio: a capture driver for the three built-in
  microphones on the iPhone 6's Cirrus CS42L67 codec, reconstructed from
  iOS 12.5.1's AppleCS42L67Audio (`0008`, `cs42l67-mics`); MCA2 as the
  clock provider of the TDM bus the codec shares with the CS35L19 speaker
  amplifier, with a receive side (`0009`); and the iPhone 6's sound card on
  that bus (`0010`).
- `0011`: Orchard's drivers for the vibrator and the ambient light sensor
  stay off on the iPhone 6. `system/haptic.py` and `system/als.py` drive the two
  chips from userspace and need the vibrator's enable line and the light
  sensor's I2C pads as GPIOs.
- `0012`: Orchard's defconfig without the netfilter TCPMSS target. Its
  source, `xt_TCPMSS.c`, shares its name but for the case with
  `xt_tcpmss.c`, and the Mac's disk keeps one file for the two, so it cannot
  be built from a checkout here. Nothing on the phone uses it.
- `0013`: Orchard's defconfig without modules the iPhone 6 never loads (the
  NFS client, mac80211, NVMe, FUSE, IOSM, and the networking Orchard added
  for containers and VPNs). We took 20 MB for the RAM image's limit then; it is
  40 MB (`tools/boot.sh`), so a module that is wanted can come back, as USB
  audio and exFAT did.
- `0014` and `0015`, mobile data over the modem: Orchard's defconfig asks for
  the `rmnet` driver but never gets it, because the Ethernet menu it is in is
  off; and `qmi_wwan` sets DTR on the modem's control interface, which the
  same modem in the iPhone SE needs before it passes data (found by Yojx21,
  `cellular-mav10`). Both only change modules: the kernel image stays as it is
  (`modem/README.md`, "Mobile data").
- `0016`: `/dev/fb0` gets memory for two screens instead of one (4 MB more),
  so that a frame is drawn where the panel is not reading and the page turned
  at its next refresh (`micropython/modules/fbdev/pages.c`). `fbdev` runs
  without it too: it then waits for the refresh and copies.
- `0017`, for USB host mode through a Lightning to USB camera adapter: log
  lines, once per plug, with the accessory's digital ID and the step at which
  an adapter is turned away, to tell why a third-party one does not work
  (`dmesg | grep -E 'accessory|camera adapter'`).
- `0018`, the motion sensors: how the accelerometer and the gyroscope sit in
  the iPhone 6, measured by Daniele Zotta (linux#701, not merged yet; drop it
  when the base has it). The matrices give the axes Linux desktops expect, x to
  the left and y to the bottom; `system/motion.py` turns them to the phone's. The driver, `apple-oscar`, is Orchard's. It sends
  Apple's firmware to the M8 coprocessor at every boot,
  `apple/n61-oscar.bin`, which `tools/motion-fw.sh` fetches. The compass's
  mounting is not known.
- `0019`: like `0013`, for what Orchard has added since: the drivers of the
  Samsung Exynos and MediaTek boards, the Secure Enclave and Touch ID. The image is at
  19.8 MB with it.
- `0020`, ours: more controls of `t8010_isp` for the iPhone 6. Orchard has
  the basic ones for the A8 by now (exposure, gain, white balance, focus);
  this adds exposures longer than 1/16 s (the
  automatic one may slow down to 1 frame a second, by hand up to 0.8 s),
  windows to meter and focus in, saturation, sharpness, mains flicker, the
  rear LED as a torch, full-range colours and the metadata of every frame.
  Exposure, gain and colour temperature of the light are read from the
  latter. The firmware finds the LED driver chip only if its enable line
  (GPIO 8) is high when the camera starts; `system/camera.py` sees to it.
- `0021` to `0023`, ours, for third-party Lightning to USB adapters. They
  report the ID of Apple's camera adapter, `11 f0`, and the driver asks them
  what iOS asks Apple's. `0021`: when an adapter leaves some of that
  unanswered, it is used all the same from the third try on, about four
  seconds later. `0022`: an adapter without a charger on it gets a power
  handshake too, as on the iPhone XR. `0023`: a charger on the adapter gives
  the phone 500 mA, not 2.1 A. Written without an adapter at hand: checked
  against a simulated port chip; a phone boots with them, no adapter was
  tried.
- `0024`: USB serial drivers for boards on such an adapter, `/dev/ttyACM0`
  (Raspberry Pi Pico) and `/dev/ttyUSB*` (CH341, CP210x, FTDI). As linux#556;
  drop it when the base has that. The modem starts on a `ttyUSB` port too, and
  `modem-up` finds it by its USB host, whatever number it got.

The JPEG codec (`apple_jpeg`) and the H.264 encoder (`apple-ave`) are
Orchard's, without patches. The encoder runs Apple's firmware,
`apple/ave-t7001.bin`, which `tools/encoder-fw.sh` fetches; it takes the
camera's buffers as they are (dma-buf), so video costs the CPU next to
nothing. On an iPhone 6, camera to H.264 at 30 frames a second, none lost:
1920x1080 in 11 ms a frame, 1280x720 in 6.5 ms, 1 % of a core.

A new base with another kernel version means a new kernel, new modules in the
initrd and a new device tree, all three: `tools/install-boot.sh` writes them
together. Build the device tree with `DTC_FLAGS=-@`, as Orchard does (its
build does it by itself).

GPL-2.0, as the kernel.

## Where we differ from Orchard on purpose

Orchard's `main` has its own audio for the iPhone 6 and 6 Plus
(`t7000-6.dtsi`): two sound cards, the speaker on MCA2 with the amplifier
clocking the bus, and `sound/soc/codecs/cs42l67.c` on MCA0 over the codec's
other serial port, with one built-in microphone, the headphones, the
earpiece and the jack (tested on the 5s and the 6 Plus). `0010` replaces
that on the iPhone 6 by the card the app was written for: "iPhone 6
Speaker", card 0, playback device 0 and an eight-slot capture device with
the microphones in slots 4 (bottom), 5 (front) and 6 (back). Both codec
drivers are built; the device tree picks ours by its compatible,
`cirrus,cs42l67-xsp-mics`. Dropping `0008` to `0010` gives Orchard's audio,
and then `system/mic.py`, the sound page and the recorder need rewriting for
one microphone, and the speaker is no longer sure to be card 0, device 0.

## History

Until 2026-12-30 the base was `ce692f892`, 168 commits older, with 22 patches; the
two for the JPEG codec went, as `main` has it now.

Until 2026-12-20 the base was `0a808a73c`, the source of the published
nightly 2026-11-30, with 14 patches. Orchard's `main` was 2,879 commits
ahead by then and had taken in what five of them backported from it (the
`t8010_isp` driver and its binding, the DART's runtime PM and SMMU
interrupt, the rear camera's autofocus supply, the A8's ISP and the iPhone
6's sensors in the device tree, the driver in the defconfig), so the rebase
dropped those. The speaker's device tree patch and the microphone driver
became `0008` to `0010`, as Orchard had by then written its own for the
same chips.

From 2026-12-20 to 2026-12-29 the base was `b2dfb67a1` (7.3.0-rc1) with 18
patches. Orchard's `main` then moved to Linux 7.4 and got the motion
coprocessor's driver. The rebase dropped the fix for the revision of the
iPhone 6's Lightning port chip (linux#550), which `main` has.

`tools/kernel.sh` prepares the tree in `build/linux`; `tools/build.sh` and
`tools/boot.sh` then build and boot it instead of the published kernel.
