# mpy-iphone

A standalone MicroPython userspace for the iPhone 6 (`n61`), running directly on
an [Orchard](https://github.com/OrchardLinux/orchard) Linux kernel and BusyBox
with no desktop environment, systemd, or Linux distribution underneath.

## Boot process

The iPhone 6's BootROM only boots Apple-signed images untethered, so every cold
boot starts tethered from DFU mode over USB (`tools/launch.sh`, ~13 s):

```text
DFU (USB) ─► gaster (checkm8) ─► patched iBSS / iBEC ─► m1n1
                                                          │
                     reads /dev/asp0n1p2 (FAT32 boot) ◄───┘
                     linux + initrd + t7000-n61.dtb
                                  │
                                  ▼
                       Linux kernel + /init
                       ├── unblanks /dev/fb0 and starts main.py immediately
                       ├── mounts /dev/asp0n1p3 (ext4) at /data
                       ├── brings up Wi-Fi (wpa_supplicant + udhcpc + SSH)
                       ├── boots MDM9625M modem offline from /data/firmware/mav10
                       │   and starts QMI PDS GPS daemon (gpsd.py)
                       └── starts USB serial/NCM session
```

Once `m1n1` hands off to Linux (~13 s), the USB cable can be unplugged: the
phone finishes booting from internal flash and runs untethered on battery.

### Internal storage layout (`/dev/asp0n1`)

| Partition | Format | Role |
|---|---|---|
| `asp0n1p1` | APFS | Apple boot container (kept read-only) |
| `asp0n1p2` | FAT32 | Boot partition (`mpy-iphone/{linux,initrd,t7000-n61.dtb}`, `loader/entries/mpy-iphone.conf`; kept read-only after install) |
| `asp0n1p3` | ext4 | Persistent `/data` (~56.5 GB): cached Mav10 modem firmware (`/data/firmware/mav10`), Wi-Fi/TSS secrets (`/data/secrets`), and app data (`/data/var`) |

## Layout

| Path | What |
|---|---|
| `app/` | MicroPython UI (`main.py`, `flashlight.py`, `demo.py`, `sound_demo.py`, `games.py`, the three `game_*.py` and `neon_art.py`, `camera_page.py`) and hardware libraries (`hw.py`, `sysinfo.py`, `gps.py`, `buttons.py`, `haptic.py`, `torch.py`, `als.py`, `pmu.py`, `mic.py`, `recorder.py`, `camera.py`). |
| `micropython/` | Builds MicroPython (version in `VERSION`) as one static aarch64 binary with built-in C modules (`fbdev`, `alsa`, `gpio`, `i2c`, `v4l2`) and `patches/` on top: the aarch64 native emitter for `@micropython.native`/`@micropython.viper` (upstream PR #19697). |
| `kernel/` | Kernel patches on top of Orchard's `apple-4k` tree (MDM9625M HSIC/baseband/QMI, iPhone 6 CS35L19 speaker audio and CS42L67 microphones, the cameras' ISP driver from a newer Orchard kernel). |
| `modem/` | Mav10 Sahara loader (`sahara.py`), Apple TSS signing (`tss.py`, `personalize.py`), QMI client (`qmi.py`), and QMI PDS GPS daemon (`gpsd.py`). |
| `payload/` | `/init` (PID 1), `orchard.toml`, and `rootfs/` (`mpy-app`, `storage-up`, `wifi-up`, `modem-up`, `phone-sleep`). |
| `tools/` | Build, flash install, DFU launch, live deploy, shell, and preview scripts. |
| `vendor/m1n1/` | The orchard#589 workaround patch for `m1n1` (binaries are git-ignored; see below). |
| `secrets/` | Git-ignored per-device Wi-Fi and modem TSS files. |

## Workflow

Cold boot from DFU (only needed after a power-off):

```sh
tools/launch.sh            # fastest (~13 s): DFU -> m1n1 -> boot /dev/asp0n1p2 from flash
tools/boot.sh              # (~20 s): build and upload the RAM image over USB instead
```

Day-to-day development on the running phone (no DFU needed):

```sh
tools/deploy.sh            # push app/ to the running phone and restart main.py (~4 s)
tools/deploy.sh --rootfs   # also sync MicroPython and system scripts into RAM
tools/install-boot.sh      # update kernel/initrd/DTB on /dev/asp0n1p2 for tools/launch.sh
tools/shell.sh 'mpy-app log 20'   # run a command on the phone (no arg: interactive SSH)
tools/screenshot.sh        # capture /dev/fb0 to build/phone-screen.png
tools/sleep-current.sh     # battery current asleep, by the phone's fuel gauge (unplug, wait, Home)
tools/sim.sh               # render off-screen preview without the phone: build/screen.png
tools/wifi.sh SSID_FILE PASSWORD_FILE   # configure Wi-Fi
tools/camera-fw.sh         # fetch the camera ISP's firmware from Apple's restore image (stage.sh does it)
```

On the phone, `mpy-app restart|stop|start|reset|log [N]` controls `main.py`
(logs in `/run/app.log`).

### Reaching the phone

The tools pick the first working route (`MPY_TRANSPORT=auto`, see `tools/env.sh`):

| Route | How | Notes |
|---|---|---|
| Wi-Fi SSH | `MPY_HOST=192.168.178.134 tools/deploy.sh` | Works unplugged once Wi-Fi has a lease. |
| USB SSH | default when `172.16.42.1:22` answers | Orchard's USB NCM + Dropbear session. |
| USB serial | fallback, `tools/serial.py 'CMD'` | Root shell on `/dev/ttyGS0`; files via `orchard push/pull --serial`. |

**macOS Local Network permission:** an app without it gets "No route to host"
for LAN/USB addresses; enable it under System Settings → Privacy & Security →
Local Network (and restart), or let the tools fall back to serial.

## UI & MicroPython APIs

`app/main.py` provides a 7-page finger-tracking horizontal pager:

- **Page 0 (left) — Rear LED & Haptics** (`app/flashlight.py`): controls the
  real rear True Tone dual LED (`DUAL`, `COOL`, `WARM`, `SOS` strobe; Volume
  +/- adjusts brightness) and the DRV2604 haptic motor (`CLICK`, `BUZZ`).
- **Page 1 (home) — Status**: Retina anti-aliased clock, battery, Wi-Fi, GPS,
  `/data` disk space, ambient light (`lux`), and system stats.
- **Page 2 — Graphics Demo** (`app/demo.py`): 30 FPS `fbdev` showcase
  (`3D CUBE`, `PLASMA`, `SPARKS`; Volume +/- switches modes).
- **Page 3 — Sound Synth** (`app/sound_demo.py`): live waveform scope, 8
  pentatonic synth pads, `CHORD`/`MELODY`, and Volume +/- control over the
  onboard CS35L19 speaker. `MIC` switches the scope to the bottom
  microphone's live waveform, with a level meter for each of the three
  built-in microphones; `REC` starts and stops the background recorder
  (a WAV file under `/data/var/recordings`, which keeps recording on other
  pages and with the display off) and `PLAY` plays the newest recording
  back on the speaker.
- **Page 4 — Arcade** (`app/games.py`): three games with live previews,
  pause and best scores (on `/data`). While a game runs, the page owns the
  touchscreen (no swipes); the pause button leads back to the menu.
  - **Nebula Strike** (`app/game_nebula.py`): vertical sci-fi shooter
    across three nebula sectors with drifting planets and a warp jump after
    each boss. The ship flies above your finger and fires on its own; the
    bomb button (bottom left) sets off a nova. Saucer swarms, diving darts,
    turrets, laser sentries, chain-reacting mines and splitting asteroids;
    three bosses in turn (Leviathan, Hydra, Overmind) that return stronger
    and recoloured; spread, rapid, shield, homing-missile, wing-drone and
    bomb drops.
  - **Prism Break** (`app/game_prism.py`): neon breakout with six levels,
    each with its own colour theme, drifting lights and a neon grid floor;
    tough, steel, bomb (chain explosions) and prism bricks, and multi-ball,
    wide, laser, fireball, slow-motion and extra-life capsules.
  - **Neon Drive** (`app/game_neon.py`, art in `app/neon_art.py`):
    pseudo-3D racer through four zones per lap (Sunset Beach, Neon City,
    Crystal Desert, Emerald Hills), each with its own sky, horizon, sun,
    ground and roadside. Hold to drive; the car heads for the spot across
    the road under your finger, and slides out of a bend with smoking tyres
    if you take it too fast. The screen edges steer you off the road: the
    verge slows you, and hitting a palm, tree or building wrecks the car
    (it spins out and is put back on the road); bumping traffic knocks you
    aside or slows you to its pace. Detailed pre-rendered cars (an open-top car
    with driver and passenger, coupes, a pickup, a van, a police car),
    traffic and checkpoints against the clock.
- **Page 5 — Viper** (`app/viper_demo.py`): per-pixel effects drawn
  by `@micropython.viper` machine code (`app/viper_kernels.py`) into a
  half-resolution buffer that `fbdev` scales 2x: `JULIA` (a morphing Julia
  set in 64-bit fixed point; a tap picks another shape), `FIRE` (a tap
  throws in heat) and `PLASMA`; Volume +/- switches modes. The readout shows
  the kernel's time per frame.
- **Page 6 (right) — Camera** (`app/camera_page.py`): a live 4:3 viewfinder
  for the rear and the front camera (`FRONT`/`REAR` switches), 15 frames a
  second. The shutter button, or a volume button, saves a JPEG under
  `/data/var/photos` after a short haptic click: the rear camera's at its
  full 8 megapixels (3264x2448), which takes about three seconds (the
  camera changes to that size and back), the front camera's at 1280x960 at
  once. The last photo shows as a thumbnail. The camera runs only while the
  page is in front: swiping away, the status shade or Home power it down.

Hardware controls: **Home** sleeps/wakes the phone: backlight off, GPS
tracking stopped, speaker released and, on battery, suspend-to-idle after 3 s
with the modem off (`phone-sleep`). Home or Power wakes it; GPS is back
some seconds later, and Wi-Fi/SSH are down while suspended. `echo
always|never|auto > /run/sleep-mode` forces or disables the suspend, e.g.
`never` to keep SSH reachable with the screen off. Holding **Power** for
2 s flushes `/data` and cleanly powers off the phone.

### Power

Measured on this phone (battery at 915 cycles, 1460 mAh left of 1751) with
its own fuel gauge, the cable unplugged. Compare by power: the same power
is less current from a full battery than from a half empty one.

| State | Battery current | Power |
|---|---|---|
| Home page, backlight 40 %, GPS searching | 251 mA at 3.83 V | 0.96 W |
| Display off, awake (`sleep-mode never`, or on the charger) | 220 mA at 3.81 V | 0.84 W |
| Suspended, modem left on (before `phone-sleep`) | 172 mA at about 3.7 V | 0.64 W |
| Suspended, modem and its USB host off (`phone-sleep` now) | 154 mA at about 3.7 V | 0.57 W |
| Suspended, panel asleep as well (off by default, see below) | 121 mA at about 4.25 V | 0.51 W |

The last row was taken on a full battery (8 minutes asleep, gauge at the
wake-up and charge counter agree); at 3.7 V it would read about 138 mA.

Asleep, the phone still draws more than half of what it draws awake: on the
A8 Linux can only clock-gate the idle CPUs, and there is no suspend-to-RAM.
`phone-sleep` switches off what the kernel leaves running through a sleep.
What was tried against that floor, each measured on the phone:

- The modem: 18 mA (70 mW), but only together with its USB host controller. Powered
  off alone, the modem made the sleep cost more (about 200 mA) and the
  wake-up 3 s longer.
- The display panel: about 20 mA (70 mW) in sleep-in (DCS `0x28`, `0x10`),
  but waking it is not reliable yet, so `phone-sleep` leaves it alone unless
  `/data/var/panel-sleep` holds 1. What is known, each watched on the phone:
  - Sleep-out alone does not bring it back; it takes a pulse on its reset
    line (GPIO 1) first, then `0x11` and `0x29`. It then reports "on" (power
    mode `0x1C`, the only status it implements) whether the picture is right
    or not.
  - Reset under the running link, or with the host in command mode: the
    picture comes back shifted sideways with wrap-around and the colours
    swapped. The host reports no errors in that state.
  - Link restarted first (host `PWR_UP` off and on, then the PHY's digital
    reset, `PHY_RSTZ` `0xd` then `0xf`), then the panel reset and 0.2 s
    before each of `0x11` and `0x29`: a good picture 5 times out of 5 in
    one run, and on each of three single tries, on a phone that stayed
    awake.
  - The same sequence right after a suspend: a wrong picture 5 times out of
    5. `phone-sleep reset` afterwards puts it right. What the suspend
    changes is not known.
  - Never read from the sleeping panel: it does not answer, and the host
    then waits forever with lane 0 turned around (`PHY_STATUS` bit 1) until
    the link is restarted; that hung the panel until its next reset.
- The panel link is a Synopsys MIPI DSI host (`0x206600000`; commands go out
  through `GEN_HDR` at `+0x6c` while the picture runs). Stopping its clock
  lane, the video stream or the PHY, and cutting the panel's supply rails
  (display PMU register `0x05`) on top of sleep-in, saved nothing more that
  could be told from noise (2 to 5 mA).
- Touch controller: about 15 mA awake; the kernel stops it in suspend. It
  has to start again only after the panel is back: a baseline taken against
  a sleeping panel makes touches out of nothing once the panel runs.
- Bluetooth, Wi-Fi (disconnected by its driver in suspend) and a blanked
  framebuffer: nothing the gauge resolves.
- Power domains: the SoC's power manager shows nothing running that Linux
  does not account for (all 95 entries of Apple's device tree checked).
- Open: with no cable attached, the kernel still treats the USB session as
  alive and keeps the USB PHY powered through the sleep ("keeping the USB
  session over sleep" in the log). `tools/sleep-current.sh` takes commands to
  run around the suspend, to try `soft_connect` there.

`tools/sleep-current.sh` measures the sleep on battery: unplug, wait,
press Home, plug in. `phone-sleep reset` puts a bad or missing picture
right. Apple's device tree, which names all of this, is still in memory on a running phone (the
128 KB reserved block that `/proc/iomem` shows at `0x805549000`).

Awake, what costs power is CPU time, and steeply so: one busy core adds
about 0.2 W at 300 MHz, 0.6 W at 840 MHz and 2.2 W at 1392 MHz, and the
governor picks the top speed once a core is busy about two thirds of the
time. The backlight at 40 % and GPS tracking are each about 0.1 W.
So the pages draw only when something changed: the LED, sound and arcade
pages stand still when idle, the arcade menu stops moving after 20 s
untouched, and a paused or finished game is drawn once.

To measure on the charger: a USB host limits the input to 500 mA, which the
charger then draws in full, so `current_now` of
`/sys/class/power_supply/battery` rises by what the system saves (about
±10 mA of noise). Exact numbers need the cable out and a script on the phone
that logs the gauge. A sleep can only be ended by Home or Power.

### Built-in C modules & Python libraries

- `fbdev`: `/dev/fb0` drawing (`fill`, `rect`, `rrect`, `gradient`, `frame`,
  `blit` (copy, colour-keyed or additive, sub-rectangles), `sblit` (scaled),
  `tri`, `quad`, `line`, `disc`, `ring`, `glow` (additive light), `blend`, `measure`, `text` with `"pixel"`, `"sans"`, `"sans_lg"`, `"mono"`,
  `"clock"` anti-aliased fonts, `show`, `save_ppm`).
- `alsa`: zero-dependency Linux ALSA PCM playback and capture (`alsa.PCM`,
  `write`, `write_mono`, `tone`, `flush`, `readinto`), `alsa.channel` to
  pick one channel out of interleaved frames, and mixer controls (`alsa.ctl`),
  driving the iPhone 6's CS35L19 speaker and CS42L67 microphones.
- `gpio` / `i2c`: Linux `/dev/gpiochip*` (v2) and `/dev/i2c-*` (`I2C_RDWR`) C
  modules.
- `v4l2`: camera capture on the Linux V4L2 ioctls (`v4l2.Capture`: `start`,
  `grab`, `draw` into an `fbdev.FB` scaled and turned, `save_jpeg` with its
  own baseline JPEG writer, `luma`, `readinto`, `ctrl`; `v4l2.sizes`). The
  picture code is checked on the build machine by `tools/test-nv12.sh`.
- `camera` (`app/camera.py`): the two cameras over `v4l2`: `Camera("rear")`
  or `"front"` with `start()`, `grab()`, `draw()`, `photo()`, `stop()`, and
  `camera.snap(path)` for one photo. The frames come from Apple's ISP
  firmware, which does exposure, white balance and the rear autofocus, on
  its default tuning. Rear: 3264x2448, 1920x1080 and smaller, 30 fps;
  front: up to 1280x960. While a camera runs, and for two seconds after,
  the rear LED cannot be switched (shared I2C pads).
- `gps` (`app/gps.py`): sync and `asyncio` API over `gpsd.py` (QMI PDS).
- `buttons` (`app/buttons.py`): sync and `asyncio` API for all 5 `gpio-keys`
  buttons (`mute`, `vol_down`, `vol_up`, `power`, `home`).
- `torch` (`app/torch.py`): rear LM3564 True Tone LED over bit-banged
  `ISP_I2C0` (GPIOs 187/186 + GPIO 8).
- `haptic` (`app/haptic.py`): DRV2604 LRA motor (`i2c-1 @ 0x5a`, GPIO 76).
- `als` (`app/als.py`): CT819 / TSL2581 ambient light sensor (`0x29`, GPIOs
  65/64).
- `mic` (`app/mic.py`): the three built-in microphones (bottom, front,
  back) through the CS42L67 codec: `Mic.read()`, `levels()`, `gain()`,
  `record_wav()`. 48 kHz, 16 bit; the capture device of the speaker's
  sound card (the codec shares the amplifier's TDM bus).
- `recorder` (`app/recorder.py`): background recording of one microphone
  to a WAV file by a separate process: `start()`, `stop()`, `status()`,
  `running()`, `latest()`. The phone does not suspend while it runs.
- `pmu` (`app/pmu.py`): kernel-exposed D2186 PMU ADC, RTC, baseband power, and
  PMU GPIOs.

## m1n1

Orchard 0.3.20's published `m1n1` puts the ECID into its USB serial string,
which hangs USB on the A8 ([orchard#589](https://github.com/OrchardLinux/orchard/issues/589)).
`vendor/m1n1/revert-ec086bf1.diff` reverts that commit on `m1n1` `6dde8683`.
Build it with Orchard's recipe in an Orchard checkout:

```sh
boot/m1n1/build n61 --extra-patch /path/to/vendor/m1n1/revert-ec086bf1.diff
```

and copy `m1n1-idevice.macho` and `m1n1.bin` into `vendor/m1n1/`.
