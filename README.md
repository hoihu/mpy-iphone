# mpy-iphone

One MicroPython program as the whole user space of an iPhone 6 (n61), booted
from RAM with [Orchard](https://github.com/OrchardLinux/orchard): a Linux
kernel for the drivers (display, touch, Wi-Fi, battery), BusyBox, and
MicroPython's unix port running `app/main.py`. No desktop, nothing else.
The phone's internal storage (and whatever is installed there) is never
mounted; it is set read-only when it appears.

## Layout

| Path | What |
|---|---|
| `app/` | The MicroPython program. `main.py` is started by the supervisor. |
| `micropython/` | Builds MicroPython (version in `VERSION`) as one static aarch64 binary, with the C modules in `modules/` (`fbdev`: fast framebuffer drawing). |
| `payload/` | The Orchard RAM payload: `init` (PID 1), `orchard.toml`, `rootfs/` (supervisor, Wi-Fi bring-up, DHCP script). |
| `tools/` | Build, boot, deploy, preview. |
| `vendor/m1n1/` | The orchard#589 workaround patch for m1n1 (the binaries are not committed; see below). |
| `secrets/` | Git-ignored: the Wi-Fi config `tools/wifi.sh` writes. |

## Workflow

The phone boots tethered: a cold boot needs the Mac and DFU mode, every time
the phone has been off. Everything else happens on the running system, so the
development loop never needs DFU:

```sh
tools/sim.sh          # preview the app without the phone: build/screen.png
tools/deploy.sh       # push app/ to the running phone, restart the app (~3 s)
tools/deploy.sh --rootfs   # also push MicroPython and the system scripts
tools/shell.sh        # root shell on the phone (USB SSH); tools/shell.sh CMD runs one command
tools/wifi.sh SSID_FILE PASSWORD_FILE   # set Wi-Fi (applied live when the phone runs)
```

On the phone, `mpy-app restart|stop|start|reset|log [N]` controls the app.
Its output goes to `/run/app.log`. A crashing app is restarted after 1 s.

Only a new kernel or new kernel modules need a cold boot:

```sh
tools/build.sh        # build the RAM image without touching the phone
tools/boot.sh         # build, then wait up to 15 min for DFU mode and boot
```

`boot.sh` uses Orchard's `ibss` route (the Pongo routes fail for this
phone on this Mac) and a patched m1n1.

## The app

`app/main.py` is a status screen: clock (set over NTP once Wi-Fi is up),
battery (level, status, voltage, current, temperature), Wi-Fi (state, SSID,
signal, address) and system (uptime, load, free memory, draw time). It redraws
only what changed and wakes once a second; a tap switches the backlight off,
and while it is off the app sleeps until the next tap.

Drawing goes through the `fbdev` C module:

```python
import fbdev
fb = fbdev.FB()                  # /dev/fb0; fbdev.FB(None, 750, 1334) off-screen
fb.fill(0x000000)
fb.rect(x, y, w, h, 0xff0000)    # filled
fb.frame(x, y, w, h, 0xffffff, 2)
fb.text("hi", x, y, 0xffffff, 4, 0x000000)   # 8x8 font, scale 4, optional bg
fb.show()                        # copy the changed rectangle to the screen
fb.save_ppm("/run/screen.ppm")
```

## m1n1

Orchard 0.3.20's published m1n1 puts the ECID into its USB serial string,
which hangs USB on the A8 ([orchard#589](https://github.com/OrchardLinux/orchard/issues/589)).
`vendor/m1n1/revert-ec086bf1.diff` reverts that commit on m1n1 `6dde8683`.
Build it with Orchard's recipe in an Orchard checkout:

```sh
boot/m1n1/build n61 --extra-patch /path/to/vendor/m1n1/revert-ec086bf1.diff
```

and copy `m1n1-idevice.macho` and `m1n1.bin` into `vendor/m1n1/`.
