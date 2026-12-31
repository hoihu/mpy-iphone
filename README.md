# mpy-iphone

MicroPython as the whole userspace of an iPhone 6 (`n61`): one static binary
on an [Orchard](https://github.com/OrchardLinux/orchard) Linux kernel and
BusyBox. No distribution, no systemd, no desktop.

## Boot

- The BootROM only starts Apple-signed images, so every cold boot begins
  tethered, from DFU mode over USB (`tools/launch.sh`, about 13 s).
- Once `m1n1` has handed over to Linux, the cable can come out: the phone
  runs from its own flash and battery.

```text
DFU (USB) ─► gaster (checkm8) ─► patched iBSS / iBEC ─► m1n1
               linux + initrd + t7000-n61.dtb from /dev/asp0n1p2 ◄─┘
                                  ▼
             Linux + /init ─► main.py on /dev/fb0 at once, then in parallel:
             /data, Wi-Fi + SSH, modem + GPS, USB serial/network
```

| Partition | Format | Role |
|---|---|---|
| `asp0n1p1` | APFS | Apple's boot container, untouched; a phone set up by `tools/provision.sh` has none |
| `asp0n1p2` | FAT32 | Kernel, initrd, device tree, boot entry (read-only after install) |
| `asp0n1p3` | ext4 | `/data` (56.5 GB): modem firmware, secrets, app data under `/data/var` |

## A new phone

`tools/provision.sh` takes an iPhone 6 (n61, no other model) from iOS to
mpy-iphone. **It erases iOS and everything on the phone.** Connect that one
phone, run the script, and put the phone in DFU mode when it says so: once at
the start, once for the first start from flash.

```sh
tools/wifi.sh SSID_FILE PASSWORD_FILE   # once: Wi-Fi settings for every phone
tools/provision.sh                      # asks for the serial number before erasing
```

1. Builds what is missing: kernel, MicroPython, system, partitioning tools.
2. Starts Linux from RAM; nothing is written yet.
3. Saves what only this phone has (modem calibration and firmware, partition
   table) to `~/iPhone6-modem-files-ECID` and checks the copy. Without it the
   phone would never have GPS or mobile data again, so the script stops if a
   file is missing. Keep the folder, and keep it private.
4. Erases, partitions, installs the modem files, Wi-Fi settings, the apps that
   have a release, and the boot files; reads the boot files back.
5. Starts the phone from its own flash and checks storage and Wi-Fi.

Run it again if it was interrupted: it goes on where it was. On a phone that
has mpy-iphone it keeps the data and renews the system. `--help` lists the
options, among them `--yes` (does not ask) and `--apps`.

A boot partition must be of type `BC13C2FF-…`, and the partition named by
`root=PARTUUID=` of type `B921B045-…` (arm64 root), or `m1n1` refuses to start
the phone.

## Hardware: who drives what

Three kinds of code touch the hardware, and they are easy to mix up:

- **Linux driver, thin MicroPython wrapper.** A kernel driver does the work;
  the MicroPython side only speaks the subsystem's standard interface
  (ioctls or sysfs).
- **Written here from scratch, direct hardware access.** No kernel driver for
  the chip is used: MicroPython itself toggles the pins or writes the
  registers and implements the chip's protocol.
- **Kernel driver written here.** A real Linux driver, in `kernel/patches`.

### Linux driver, thin MicroPython wrapper

| Hardware | Kernel driver (origin) | Linux interface | MicroPython side |
|---|---|---|---|
| Display | display pipe (Orchard) | fbdev, `/dev/fb0` | `fbdev` C module |
| Backlight | DWI backlight (Orchard) | backlight sysfs | `hw.Backlight` |
| Touchscreen | `apple_z2` (Orchard) | evdev, multitouch | `hw.Touch` (gestures of the first finger, and every finger's position) |
| Buttons | `gpio-keys` (Linux) | evdev | `buttons`, `hw.Buttons` |
| Speaker (CS35L19) | ASoC codec (Orchard), audio path in the device tree (ours, `0009`–`0010`) | ALSA PCM | `alsa` C module |
| Microphones (CS42L67) | ASoC codec (**ours**, `0008`) | ALSA PCM | `alsa`, `mic`, `recorder` |
| Cameras | `t8010_isp` + Apple's ISP firmware (Orchard; fixes and more controls ours, `0006`–`0007`, `0020`) | V4L2 | `v4l2` C module, `camera` |
| JPEG codec | `apple_jpeg` (Orchard) | V4L2 memory-to-memory | `v4l2` C module |
| H.264 encoder | `apple-ave` + Apple's firmware (Orchard) | V4L2 memory-to-memory | the Webcam app's own program |
| Battery, charger | bq27540, SN2400 (Orchard) | power_supply sysfs | `sysinfo` |
| PMU (D2186): ADC, RTC, GPIOs | Orchard | IIO, RTC, gpiochip | `pmu` |
| Accelerometer, gyroscope, compass (M8 coprocessor) | `apple-oscar` + Apple's M8 firmware (Orchard) | IIO: sysfs and a buffered `/dev/iio:deviceN` | `motion` |
| Wi-Fi | `brcmfmac` (Linux) + `wpa_supplicant` | netdev | `sysinfo`, `wifi-up` |
| Flash storage | `asp` (Orchard) | block device, ext4 | plain files |
| Modem link | HSIC PHY, baseband power, QMI pairing (Tom Ballard, `0001`–`0005`) | `/dev/ttyUSB0`, `/dev/cdc-wdm0` | see below |

What the wrappers add of their own, in C, with no Linux library underneath:

- `fbdev`: all drawing (shapes, anti-aliased fonts, blits, scaling, flat-shaded
  3D meshes) into a back buffer; the kernel only provides the pixels' memory.
  A frame reaches the glass whole: it is drawn on the hidden one of two
  pages, and the display turns the page at its next refresh (`pages.c`;
  checked on the build machine by `tools/test-pages.sh`).
- `alsa`: the PCM and mixer ioctls directly, without `libasound`. The
  arcade's music and sound effects are synthesized on the phone
  (`music.py`: oscillators, filters, phase modulation and an echo in
  `@micropython.viper`), then mixed and played through it by a process of
  its own, 10 ms at a time (`soundtrack.py`).
- `v4l2`: the capture ioctls directly, plus NV12-to-screen conversion, the
  photo development (a burst lined up, merged and toned, `photo.c`) and a
  JPEG writer and reader for when the chip's codec is not there (checked on
  the build machine by `tools/test-nv12.sh`).

### Written here from scratch, direct hardware access

| Hardware | How it is reached | Code |
|---|---|---|
| Rear LED (LM3564) | I2C bit-banged in Python on two GPIO lines, plus an enable line | `torch.py` |
| Light sensor (CT819 / TSL2581) | I2C bit-banged in Python on two GPIO lines; lux computed from raw counts | `als.py` |
| Haptic motor (DRV2604) | chip registers written from Python over the kernel's I2C bus (`/dev/i2c-1`), plus an enable line | `haptic.py` |
| Display panel sleep, DSI link | SoC registers written through `/dev/mem` | `phone-sleep` |
| Modem firmware load | Qualcomm's Sahara protocol in MicroPython over the USB serial port, with the firmware fetched from Apple and signed by Apple's TSS | `modem/sahara.py`, `fetch_fw.py`, `tss.py`, `personalize.py` |
| GPS | QMI client and position daemon in MicroPython over `/dev/cdc-wdm0` | `modem/qmi.py`, `modem/gpsd.py`, `modem/nmea.py`, `gps.py` |

- The GPIO lines and the modem's two USB devices are still Linux's
  (`gpiochip`, `ttyUSB`, `cdc-wdm`); what is ours is everything the chip
  behind them needs to be told.
- Orchard has since added kernel drivers for the light sensor and the
  haptic motor; this project does not use them, and `0011` keeps them off
  the two chips.

### Kernel patches (`kernel/patches`, on Orchard's `apple-4k` tree)

The base is Orchard's `main` of 2026-12-29 (`9f150f524`, Linux 7.4), which
has the drivers for the cameras, the JPEG and H.264 codecs and the motion
sensors, among much else.

- `0001`–`0005` modem: HSIC PHY, baseband power, QMI (Tom Ballard).
- `0006` ours: hands the ISP's I2C pads back after the flashlight used them.
- `0007` ours: the iPhone 6 has the 6 Plus's sensors and gets its modes
  (full field of view, 8 megapixels).
- `0008` CS42L67 microphone driver, written here from iOS's driver.
- `0009`–`0010` ours: the speaker and the three microphones on one bus, as
  one sound card, in place of the audio Orchard has since written for the
  iPhone 6 (one microphone, headphones, earpiece, jack).
- `0011` ours: Orchard's light sensor and haptic drivers stay off.
- `0012` ours: one netfilter option off, which a checkout on a Mac cannot build.
- `0013` ours: modules the phone never loads left out, for a smaller image.
- `0014`–`0015` ours: the `rmnet` driver, and DTR, for mobile data.
- `0016` ours: `/dev/fb0` has room for two screens, to turn pages without tearing.
- `0017` ours: the kernel log says what is plugged into the Lightning port
  (a camera adapter makes the phone a USB host).
- `0018` how the motion sensors sit in the iPhone 6 (Daniele Zotta, linux#701).
- `0019` ours: more modules left out, for a smaller image.
- `0020` ours: the cameras' exposure, metering, focus, light and colours
  under control; before it a dim room came out dark.
- `0021`–`0023` ours: USB host mode with third-party Lightning adapters too (no
  adapter tried yet).
- `0024` ours: drivers for USB serial adapters and boards.

Details: `kernel/README.md`, `modem/README.md`.

## Examples

The C modules are built into the binary; the Python libraries live in
`/run/app` on the phone. To run a script of your own:

```sh
tools/shell.sh 'mpy-app stop'      # the app holds the screen and the camera
tools/shell.sh 'MICROPYPATH=.frozen:/run/app micropython /run/my.py'
tools/shell.sh 'mpy-app start'
```

A viewfinder and a photo, with the `camera` library:

```python
import fbdev, camera

fb = fbdev.FB()                      # the screen, /dev/fb0
fb.fill(0x000000)
fb.text("hello", 32, 40, 0xFFFFFF, 1, None, "sans_lg")
cam = camera.Camera("rear")          # or "front"
cam.start()
try:
    while cam.frames < 100:          # a few seconds of viewfinder
        if cam.grab(200):            # a new frame within 200 ms?
            cam.draw(fb, 0, 167, 750, 1000)
            fb.dirty(0, 167, 750, 1000)
            fb.show()
    cam.point(0.3, 0.6)              # focus and expose for this spot of the picture
    cam.set(ev=-0.7)                 # darker; also shutter, iso, kelvin, focus, light
    cam.zoom = 2.0                   # the middle of the picture, 1.0 to 4.0
    print(cam.photo())               # JPEG under /data/var/photos (8 MP at 1x)
    print(cam.photo(hdr=True, look="Vivid", aspect=1))
finally:
    cam.stop()                       # powers the camera down
```

The same camera through the `v4l2` module alone:

```python
import fbdev, v4l2

fb = fbdev.FB(None, 750, 1000)       # an off-screen buffer
print(v4l2.sizes("/dev/video0"))     # [(1920, 1080), (1280, 720), ...]
cap = v4l2.Capture("/dev/video0", 1280, 720, 30)   # path, size, fps
cap.start()
while not cap.grab(500):             # wait for the first frame
    pass
cap.draw(fb, 0, 0, 750, 1000, 90, False)       # turned 90 degrees, not mirrored
cap.draw(fb, 0, 0, 750, 1000, 90, False, 2.0)  # the same at 2x zoom
cap.save_jpeg("/run/frame.jpg", 90, 90, False) # quality, turn, mirror
print(cap.luma())                    # mean brightness, 0..255
cap.close()
```

The other modules and libraries, one line each:

```python
import alsa, gpio, i2c               # C modules
pcm = alsa.PCM("/dev/snd/pcmC0D0p", rate=48000, channels=2)
pcm.tone(440, 200, 0.25)             # 440 Hz for 200 ms on the speaker
pin = gpio.Pin(76, out=True, value=1)  # a line of /dev/gpiochip0
bus = i2c.I2C(1); bus.scan()         # /dev/i2c-1

import torch, haptic, als, motion, mic, gps, buttons, pmu   # libraries in system/
torch.on(0.5, mode="dual"); torch.off()   # "dual", "cool", "warm"
haptic.click(); haptic.buzz(ms=150, strength=0.7)
als.lux()                            # ambient light
motion.accel(); motion.gyro()        # (x, y, z) in g, in degrees per second
motion.tilt(); motion.side_up()      # (pitch, roll) in degrees; "top", "left", "front", ...
mic.record_wav("/data/var/note.wav", seconds=5, which="bottom")
gps.position()                       # (lat, lon, alt) once there is a fix
for name, pressed, code in buttons.Buttons().read(): ...
pmu.adc()                            # PMU voltages and temperatures
```

With a USB adapter in the Lightning port (no adapter tried yet):

- A USB sound card or headset is card 1, `alsa.PCM("/dev/snd/pcmC1D0p", ...)`;
  card 0 stays the phone's own (`/etc/modprobe.d/usb-audio.conf`). The apps play
  on card 0.
- A stick is mounted by hand: `mkdir -p /run/usb; mount -t exfat /dev/sda1
  /run/usb` (or `-t vfat`), and `umount /run/usb` before it is pulled out.
- Serial boards are `/dev/ttyACM0` (CDC: Raspberry Pi Pico, newer Arduinos) or
  `/dev/ttyUSB*` (FTDI, CH341, CP210x).

The motion sensors, every sample, for a game steered by tilting:

```python
import motion

with motion.Stream("accel", hz=100) as s:   # or "gyro", "compass"; 1 to 100 Hz
    while playing:
        a = s.latest()               # the newest (x, y, z) in g, without waiting
        if a:                        # None before the first sample
            steer(a[0])              # the right edge raised: positive
    rows = s.read(50)                # or all since the last read: [(t_us, x, y, z), ...]
```

- Axes, the Home button at the bottom: x to the right, y to the top, z out of
  the glass. Flat on a table `accel()` is (0, 0, 1), upright (0, 1, 0).
- Which way the phone points, tilted or not:

```python
with motion.Orientation() as o:
    while looking:
        o.update(50)                 # all three sensors' samples, waits up to 50 ms
        print(o.heading, o.up, o.rate)   # degrees from magnetic north; up; degrees per second
        print(o.q)                       # the whole attitude, a quaternion (w, x, y, z)
        o.to_world((0, 0, 1))            # where the glass faces, as (east, north, up)
        o.to_phone((0, 1, 0))            # where north is, on the phone's axes
```

- `heading` is None until the phone has been turned every way for some seconds
  (`o.state`, `o.progress`): its own magnets are ten times as strong as the
  earth's field at the compass, and are found that way. They are remembered in
  `/data/var/compass.json`.
- The gyroscope turns the attitude, at once; the accelerometer and the compass
  only correct it, slowly. What they keep correcting is the gyroscope's own
  error (up to 3 degrees per second at rest), which is learned from that, also
  while the phone moves. A field too strong, too weak or too steep to be the
  earth's (`o.state == "disturbed"`: a table with a magnet in it, a steel door
  frame) corrects nothing, and `heading` stays None if it began there.
- A sensor is on while a `Stream` is open, or for 3 s after a single reading.
- Each module's source starts with its full API (`micropython/modules/*/*.c`,
  `system/*.py`).
- One camera runs at a time. While one runs, and for two seconds after, the
  rear LED cannot be switched: they share I2C pads.
- Rear camera: 3264x2448, 1920x1080 and smaller, 30 fps. Front: up to
  1280x960. Exposure, white balance and rear autofocus are the firmware's
  unless set by hand, on Apple's tuning for the two sensors.
- The rear light also comes with the camera: `cam.set(light=0.5)`.

## The system (`system/`)

A shell and its apps. `main.py` only starts the shell.

| File | What |
|---|---|
| `shell.py` | The one loop: screen, touch, buttons, sleep; decides which app is in front |
| `appkit.py` | What an app is: the `App` class every app follows |
| `packages.py` | The installed apps and games, in `/data/apps` |
| `bus.py` | Messages between apps and services |
| `heat.py` | How fast the CPUs may run: what the app in front needs, less when the chip is hot; the temperature log |
| `settings.py` | Every setting: its name, choices, default and search words; kept in `/data/var/settings.json` |
| `keyboard.py` | The keyboard on the screen, for any app |
| `services.py` | Time, battery, Wi-Fi, GPS, system, storage, light: published on the bus |
| `posture.py` | How the phone is held, for every app at once: the topics `side` and `motion` |
| `place.py` | Where it is and how fast it moves, GPS and motion sensors together: the topic `place` |
| `apps/*.py` | The apps, one module each, loaded when first shown |
| `look.py` | The home screen's picture and what goes with it: colours, the light of the hour, glass, small pictures |
| `letters.py` | Lettering in several faces and sizes, umlauts included (`fonts/`, made by `tools/letters/make.py`) |
| `sheets.py` | What comes up on the home screen: an open app's menu, how the home screen looks |
| `icons.py` | App icons, drawn from a few lines of text |
| `pictures/` | The painted backgrounds, made by `tools/backgrounds/paint.py` |
| `ui.py` | Palette and widgets of the older panes (Settings, Details) |
| `sim.py` | Scripted fingers and buttons for `tools/sim.sh` |

### On the screen

There is one place, the **home screen**, and the Home button always leads there.
From top to bottom: the clock, the open apps as small pictures, and four apps
to have at hand.

| On the home screen | |
|---|---|
| Tap an open app, or one of the four | it opens |
| Open app: throw it upwards | it is closed |
| Open app: hold it | what happens when it is left (below), close it, keep it open |
| One of the four: hold it | pick it up: put it on another place, or let go above to take it away |
| The clock or the picture: hold it | clock, place, picture, light, icons |
| Swipe up from the bottom | **all apps** from A to Z, games among them. Hold one there to put it on one of the four |
| Swipe down | the **status shade** |

In an app every touch belongs to the app; nothing is swiped away by accident.
Home leads out of it, and pressed twice, to the app that was used before.

An app that is left **pauses** and stays open. One that can do its work out of
sight (Light, Sound while it records, Webcam) **keeps working**, and its small
picture says so. Each can be set to keep working, to pause or to be **closed**
when it is left. Of the paused ones the oldest is closed when there are more
than eight, except those set to stay open.

The clock has six styles (digits, thin, serif, tall, hands, words) and three
places. The picture is one of five painted places (lake, mountain, coast,
meadow, forest) in the light of the hour, dawn, day, dusk or night, or a photo
of one's own. Icons are colourful, or calm: in the colour of the picture. The
line under the date is there only when there is something to say: the next
event of the calendar, or a battery that is nearly empty. All of it is in
Settings, Home Screen, too.

The apps:

- **Light** (`light`): dual/cool/warm/SOS light, haptic click and buzz.
  Volume sets the brightness. The LED stays on with the display off.
- **Graphics** (`graphics`): cube, plasma, sparks at 30 fps. Volume changes
  the mode.
- **Sound** (`sound`): synth pads, chord, melody, waveform scope;
  microphone levels, background recording to `/data/var/recordings`,
  playback.
- **Compass** (`compass`): a compass rose, the speed, the phone's attitude as a
  small 3D model that stands as the phone does, seen from the south with north
  marked, and the gyroscope as bars and a graph of the last three seconds. The
  green mark on the rose is where the phone moves to; a tap on the speed changes
  the unit (km/h, mph, knots). The
  first time it asks to be turned every way, to find the phone's own magnets;
  a tap on the rose starts that over. The pill says how strong the field is
  (the earth's: 25 to 65 uT), or that a magnet is near.
- **Arcade** (`arcade`): the installed games, with live previews and best
  scores (kept on `/data`). A running game takes the whole screen; Home
  pauses it and leads out. A game can be opened from the list of all apps too. Music and effects play at the system volume: ten steps of 3 dB,
  down to off. The games are packages, see below.
- **Calendar** (`calendar`, a package): today's date and weekday, large, a
  month to swipe, a year, and events of its own; `apps/calendar/README.md`
- **Webcam** (`webcam`, a package): the camera over Wi-Fi as H.264, for a
  browser (scan the code on the phone). Off until switched on; see
  `apps/webcam/README.md`
- **Fractals** (`fractals`, a package): flights into the Mandelbrot set, over
  the whole display. It flies by itself, slowly, to eight places and shows
  their names (Seahorse Valley, Double Hook, ...); each flight ends where the
  whole set is there again, tiny, up to 6 x 10^29 times enlarged, turns once
  around there and goes all the way back out in 5 to 11 seconds. The zoom
  counts along at the top right (2.4k, 85 mio, 1.2 mia, 3.2 bio). A tap:
  another place. A held finger takes over and dives in there, two held back
  out, dragging and pinching work too (down to 10^-280); left alone, it backs
  out by itself, slowly, then faster, and the flights go on. The
  sound is made as it flies: a melody in which every fourth note is the same
  melody again, slower (Per Nørgård's infinity series), and the zoom moves
  along its levels. Volume sets it, the mute switch silences it. Pictures and
  sound come from two C programs of its own (`apps/fractals/src`);
  `apps/fractals/tests/check.sh` checks the pictures' arithmetic against exact
  numbers.
- **Camera** (`camera`): viewfinder and photos.
  - A tap focuses and exposes for that spot, a drag beside it makes it
    brighter or darker, a held finger locks it all. Two fingers zoom up to
    4x; a zoomed photo is the middle of the full picture (rear at 2x:
    1632x1224).
  - The shutter or a volume button saves a JPEG under `/data/var/photos`:
    rear 8 megapixels, front 1280x960. It is merged from 3 to 12 frames and
    develops in the background.
  - Top row: FLASH (for the front camera, the screen), HDR, NIGHT, TIMER.
  - MORE, STYLE: seven looks, live; 4:3, 1:1 or 16:9; a grid, a level, a
    histogram; whether photos carry the GPS position (off unless asked).
  - MORE, PRO: brightness, exposure time, ISO, white balance and focus by
    hand. A tap on a name makes it automatic again.
  - The picture at the bottom left opens Photos at the last one.
  - The camera runs only while the pane is in front.
- **Photos** (`photos`): the saved photos by day.
  - A tap opens one. Swipe for the next, pinch or tap twice to zoom, pull it
    down to go back, tap to hide the bars.
  - Below a photo: a heart, what is known about it (time, size, exposure,
    place), delete. Undo is offered for 6 seconds.
  - A held finger selects several, for hearts or to delete them. The heart at
    the top shows only those with one.
  - Previews are kept in `/data/var/thumbs` (490 kB a photo, made when they
    are missing), hearts in `/data/var/photos.json`.
- **Status** (`shade`, pulled down on the home screen): switches for Wi-Fi, the
  cellular radio, location and the light, sliders for brightness and volume.
  Wi-Fi and GPS stay off over a restart, the radio is off after every start
  (`switches.py`).
- **Details** (`details`): battery, Wi-Fi, cellular, GPS, memory, storage and
  ambient light in figures.
- **Settings** (`settings`): power and battery, display and sound, the home
  screen, connections, about the phone.
  The search field finds a setting by its name, by words that mean the same
  (`standby`, `wlan`) and with a typing mistake in it, and the setting can be
  changed right there in the list.

### Buttons

A button goes to the system first, then to the app in front, then to its
default:

| Button | System | The app may take it | Default |
|---|---|---|---|
| Power | a press: sleep and wake; held 2 s: clean power-off | never | |
| Home | held 0.7 s: the home screen, from anywhere | a press | the home screen; twice: the app used before |
| Volume | | yes (LED brightness, shutter, ...) | the system volume, 0 to 100 % |
| Mute switch | | yes | none; its position is the `mute` topic |

- Asleep: display off; on battery the phone suspends 3 s later, with the
  modem off. Home or Power wakes it. Wi-Fi and SSH are down while it sleeps.
- The display goes off by itself when nobody has touched the phone for a
  while: on battery after 5 minutes, dimmed for the last 15 seconds; plugged in
  only when the battery is down to 20 %, after 30 minutes. All of it can be
  changed in Settings, Power & Battery. A running game (an app that says it is
  `busy`) gets 30 minutes at least, a recording keeps the display on.
- Settings also say whether the phone suspends (on battery, always, never);
  `echo always|never|auto > /run/sleep-mode` overrides that until a restart.
- The rear LED and a running recording keep the phone from suspending.

### Packages

Apps and games that are not part of the system are directories in `apps/`.
Each installs by itself into `/data/apps` on the phone, where it survives
restarts and system updates, and has its own version and releases.

```sh
tools/app.sh list                  # versions, here and on the phone
tools/app.sh install prism         # build and install one (or: all)
tools/app.sh install pyramid@1.0.0   # a release: nothing to build
```

| Package | |
|---|---|
| `pyramid` | Lost Pyramid: a labyrinth in 3D, on the GPU |
| `highroad` | High Road: mountain driving in 3D, on the GPU |
| `nebula` | Nebula Strike: a shooter with a story |
| `prism` | Prism Break: a breakout, sixteen levels |
| `orchard` | Fruit Munch: pick fruit, feed the mouth |
| `fractals` | Fractals, to dive into |
| `calendar` | Calendar |
| `webcam` | Webcam, the camera over Wi-Fi |

`docs/games.md` says how to make one; `tools/app.sh new NAME "TITLE"` starts it.

### Layout

What the home screen keeps about the apps. Built in (`DEFAULT_LAYOUT` in `shell.py`):

```json
{"dock": ["camera", "photos", "calendar", "arcade"],
 "leave": {}, "locked": [], "loaded": 8, "seen": false}
```

- `/data/var/layout.json` replaces any of these keys. The home screen writes
  it. After editing it by hand, tell the shell; no restart is needed:

```sh
tools/shell.sh 'echo "shell reload" > /run/bus'
```

- `dock`: the four at the bottom; `null` for an empty place.
- `leave`: `{"light": "pause"}`: what happens to an app when it is left, where it
  is not as usual: `work`, `pause` or `close`.
- `locked`: apps that are never closed to make room.
- `loaded`: how many paused apps stay open besides the one in front. One with a
  game in progress or at work out of sight does not count.
- `seen`: whether all apps have been found once; until then home says how.
- Unknown apps are left out. How the home screen looks is in the settings
  (`home.*`).

### Messages

Apps and services talk over the bus (`bus.py`): topics that keep their last
value, so an app loaded late knows at once where things stand.

| Topic | Value | From |
|---|---|---|
| `time` | `time.localtime()`, every second | service |
| `battery`, `wifi`, `system`, `storage` | the dicts of `sysinfo.py` | services |
| `gps` | the GPS daemon's state | service |
| `cell` | SIM, operator, signal (`modem/cell.py`) | service |
| `light` | lux | service |
| `side` | the side of the phone that points up: `"top"`, `"right"`, `"bottom"`, `"left"` | service (`posture.py`) |
| `motion` | where up is, heading, turn rate, attitude, 30 times a second | service (`posture.py`) |
| `place` | speed, course and position, from the GPS and the motion sensors together, 10 times a second | service (`place.py`) |
| `heat` | the chip's temperature, the clock's limit, whether it is throttled | service (`heat.py`) |
| `volume` | 0.0 to 1.0 | shell (Volume buttons) |
| `mute` | the switch's key state | shell |
| `layout` | the layout in use | shell |
| `setting/KEY` | a setting's value, e.g. `setting/power.dim` | `settings.py` |
| `photo` | path of a photo just taken (an event, not kept) | camera |
| `shell` | `reload`, `home`, `back`, `open NAME`, `close NAME` | you |

- A service reads only while somebody subscribes, and an app's
  subscriptions are on only while its pane is on the screen. So GPS tracks
  while Details is up, and for two minutes after. An app
  that keeps the phone awake (`ctx.stay_awake`) hears its background
  subscriptions with the display dark too.
- The motion sensors are shared: any number of apps hear `side` and `motion`.
  One that opens a `motion.Stream` of its own gets the sensor, and the service
  goes on with single readings.
- `/run/bus` takes messages from outside, one a line, the topic and then
  JSON or plain text:

```sh
tools/shell.sh 'echo "shell open camera" > /run/bus'
```

### Writing an app

For an app that installs by itself see `docs/games.md`. One that belongs to
the system is a module in `system/apps/` with a manifest line and a class
`Main`, and its icon as a small drawing (`system/icons.py`); it shows up among all apps
after `shell reload` (or a deploy).

```python
# system/apps/hello.py
APP = {"title": "Hello", "color": 0x4FB3FF}
ICON = """
tile 62C4FF 1C5CD8
disc 50 50 30 FFFFFF
"""
import appkit


class Main(appkit.App):
    def open(self):                      # once, after loading
        self.fb.fill(0x000000)           # the pane: a 750x1334 buffer
        self.subscribe("time", self.on_time)

    def on_time(self, t):                # only while the pane is on the screen
        self.fb.rect(0, 600, 750, 80, 0x000000)
        self.fb.text("%02d:%02d:%02d" % t[3:6], 40, 600, 0xFFFFFF, 1, None, "sans_lg")
        self.dirty = True                # show it

    def on_tap(self, x, y):
        self.ctx.open("camera")          # another app; ctx.back() returns

    def on_button(self, name, kind):     # home, vol_up, vol_down, mute
        if name == "vol_up" and kind == "press":
            self.publish("hello", "up")
            return True                  # taken: the volume stays as it is
```

- `enter()` and `leave()`: the pane came to the front, or left it (Home,
  another app, display off). Hardware belongs between the
  two.
- `tick()` draws and returns True if the pane changed; `wait_ms()` says
  when the next one is due (None: when something happens). A pane that
  stands still costs nothing.
- Every touch is the app's: `on_touch(touch)` hears all fingers, `on_tap(x, y)`
  a tap. `ctx.stay_awake()` forbids the suspend.
- `works = True`: the app can go on working out of sight. `doing` says what it does
  at the moment (`"Recording"`), and `rest()` stops it when its user has set
  it to pause.
- `busy`: True while something goes on that needs no finger (a game); the
  display then stays on longer. `import settings` and
  `settings.get("power.dim")` read a setting; a new one is an entry in
  `SECTIONS` in `settings.py`, and the page and its search show it.
- An exception puts an error pane in the app's place; a tap starts the app
  again. The other apps go on.
- `"cpu": "low"`, `"medium"`, `"high"` or `"full"` (the default) in the manifest says
  how fast the CPUs may have to run; `ctx.cpu(level)` changes it on the way.
- The whole interface, with its defaults, is in `appkit.py`.

## Workflow

```sh
tools/launch.sh            # cold boot from DFU, system from flash (13 s)
tools/boot.sh              # cold boot from DFU, build and upload a RAM image (20 s)
tools/phone.sh             # which phone is which, and who is using it ("Several phones")
tools/deploy.sh            # push the system to the running phone, restart it (4 s)
tools/app.sh               # apps and games: install, list, remove, release
tools/deploy.sh --rootfs   # also MicroPython and the system scripts
tools/install-boot.sh      # write kernel, initrd and device tree to flash
tools/flash-system.sh      # only the system, into the image in flash (`undo` takes it back)
tools/flash-system.sh --micropython   # ... and MicroPython with it
tools/shell.sh 'CMD'       # run a command on the phone (no argument: SSH shell)
tools/screenshot.sh        # the phone's screen to build/phone-screen.png
tools/sim.sh               # render the app without a phone: build/screen.png
tools/sim.sh tools/sim/tour.txt   # play a script of taps, swipes and buttons: pictures in build/sim/
tools/provision.sh         # a new iPhone 6, from iOS to mpy-iphone (erases it)
tools/kernel.sh            # prepare build/linux: Orchard's kernel plus kernel/patches
tools/kernel-build.sh      # build that kernel from the patches, into build/kernel (3 min)
tools/camera-fw.sh         # fetch the camera firmware from Apple's restore image
tools/camera-tuning.sh     # the same for the sensors' tuning (without it: duller pictures)
tools/motion-fw.sh         # the same for the motion coprocessor's
tools/encoder-fw.sh        # the same for the video encoder's
tools/test-nv12.sh         # check the camera module's picture code on this computer
tools/test-pages.sh        # check how fbdev brings frames to the glass, on a made-up screen
tools/test-phones.sh       # check the list of phones and the claims, on made-up phones
tools/test-provision.sh    # try provision.sh on a made-up phone (Mac with podman)
tools/test-motion.sh       # check the motion sensors' library and topics, on made-up sensors
tools/test-place.sh        # check speed and position (GPS and motion sensors), on made-up trips
tools/wifi.sh SSID_FILE PASSWORD_FILE
tools/sleep-current.sh     # battery current asleep (unplug, wait, Home)
tools/heat.sh [2h]         # the temperature log: how hot each app makes the chip
tools/test-heat.sh         # check the heat control on a made-up chip
```

- On the phone: `mpy-app restart|stop|start|reset|log [N]`; the app's
  output is in `/run/app.log`.
- A RAM image must stay under 40 MB (`tools/boot.sh` refuses more, and says
  why); it is at 20.2 MB.

Reaching the phone (`MPY_TRANSPORT=auto` takes the first that works):

| Route | How | Notes |
|---|---|---|
| Wi-Fi SSH | `MPY_HOST=192.168.178.134 tools/deploy.sh` | works unplugged |
| USB SSH | when `172.16.42.1:22` answers | needs macOS's Local Network permission |
| USB serial | fallback, `tools/serial.py 'CMD'` | needs no network |

### Several phones

Each phone has a number: the one on its label, given in turn. `tools/phone.sh`
lists them with colour, storage, serial number, ECID, notes ("streaks on the
screen are a hardware defect"), where they are on USB and who is using them.

```sh
tools/phone.sh claim 2 'camera colours'   # take one; this thread's tools now go to it
MPY_PHONE=2 tools/shell.sh uptime         # or name it for one command
tools/phone.sh release                    # done
tools/phone.sh show 2                     # its number on its screen for 5 seconds
tools/phone.sh add                        # a phone that is not in the list yet
```

- With several phones connected and none named or claimed, the tools stop and
  say which there are. They never take just any.
- What changes a phone (`deploy.sh`, `app.sh install`, `flash-system.sh`,
  `boot.sh`, ...) claims it, and refuses one that somebody else has. What only
  looks says so and goes on; `shell.sh` cannot know what its command does, so
  mind its warning.
- A claim ends half an hour after the last use, or as `--for 3h` says. It
  outlives a restart of the phone. `claim N 'WHAT FOR' --force 'WHY'` takes over
  one that is abandoned; the other side is told why.
- Over USB serial one tool at a time talks to a phone; the next one waits.
- The list and the claims are on the computer, in `~/.config/mpy-iphone`, not
  in this repository. `deploy.sh` leaves a phone its own entry in
  `/data/identity.json`, which Settings, About shows.
- All this binds only what goes through `tools/`; `orchard` itself asks nobody.

## Layout

| Path | What |
|---|---|
| `system/` | The shell, its apps (`apps/`) and the hardware libraries |
| `sdk/` | What apps and games share: `gamekit`, `vfx`, `mesh`, the synthesizer (`music`) and its player (`soundtrack`), the GPU's driver (`gpu/`), a game to start from (`template/`) |
| `apps/` | Apps and games, a package each |
| `micropython/` | Builds MicroPython (`VERSION`) with the C modules in `modules/`, the aarch64 native emitter in `patches/` (upstream PR #19697), host tests in `tests/` |
| `kernel/` | Patches on Orchard's kernel |
| `modem/` | Modem firmware loading, Apple TSS signing, QMI, GPS daemon |
| `payload/` | `/init` and the system scripts (`mpy-app`, `storage-up`, `wifi-up`, `modem-up`, `phone-sleep`) |
| `tools/` | Build, boot, deploy and test scripts |
| `vendor/m1n1/` | Patch for `m1n1` (binaries are git-ignored) |
| `secrets/` | Git-ignored Wi-Fi and modem files of this phone |

## Power

Measured with the phone's own fuel gauge, cable out (battery at 915 cycles).
Compare by power, not current: the same power is less current from a full
battery.

| State | Current | Power |
|---|---|---|
| Home page, backlight 40 %, GPS searching | 251 mA at 3.83 V | 0.96 W |
| Display off, awake | 220 mA at 3.81 V | 0.84 W |
| Suspended, modem on | 172 mA at 3.7 V | 0.64 W |
| Suspended, modem and its USB host off | 154 mA at 3.7 V | 0.57 W |
| Suspended, panel asleep too (off by default) | 121 mA at 4.25 V | 0.51 W |
| Suspended, modem off, kernel of 2026-12-20 | 121 mA at 4.08 V | 0.49 W |
| The same with the second core offline (the default) | 111 mA at 4.08 V | 0.45 W |

The last two rows are on Orchard's kernel of 2026-12-20, one sleep each (11
and 5 minutes); the rows above them were measured on the kernel before it.

Awake:

- CPU time is what costs: one busy core adds 0.2 W at 300 MHz, 0.6 W at
  840 MHz, 2.2 W at 1392 MHz. The governor goes to the top once a core is
  busy two thirds of the time, or as far as the app's `cpu` level allows.
- Backlight at 40 % and GPS tracking: about 0.1 W each.
- So pages draw only when something changed, and idle pages stand still.
- Camera viewfinder: about 28 % of one core. Its battery draw is not
  measured yet.

Heat:

- Nothing in the kernel protects the A8. With both CPUs busy at 1392 MHz the
  chip gains a degree a second and draws more current the hotter it is:
  1.1 A at first, 3.6 A a minute later, then the voltage breaks down and the
  phone resets (twice on 2026-12-29).
- So `system/heat.py` limits the clock. It is a process of its own and goes on
  without the shell. Limits by level, and what both CPUs busy gave, on the
  cable (which adds up to 490 mA at 4.8 V):

| Level | Clock | Chip | From the battery |
|---|---|---|---|
| `medium` | 840 MHz | 55 to 57 °C, steady | 0.1 A |
| `high` | 1128 MHz | 70 to 72 °C, steady | 0.5 A |
| `full` | 1392 MHz | 80 °C after 32 s; throttled from there | 1.2 A at 80 °C |

- From 80 °C the limit goes down a step every 2 s, below 70 °C up again; at
  90 °C at once to 600 MHz, at 95 °C to 300 MHz.
- With the display off the limit is 300 MHz, also into the sleep. What that
  saves asleep is not measured yet.
- The temperature is that of two sensors on the chip (`0x20e02b000`, Apple's
  alarm is at 100 °C). The log is `/data/var/heat.csv`; `tools/heat.sh` sums it
  up by app.

Asleep:

- The floor is high because the A8 under Linux only clock-gates idle CPUs;
  there is no suspend-to-RAM.
- Second core: 40 mW. Since the kernel of 2026-12-20 a core that is taken
  offline is powered down, and comes back in a few milliseconds;
  `phone-sleep` does that around the suspend, which by itself leaves the
  core clock-gated. Awake and idle, on the cable, the core offline was worth
  about 70 mW (17 to 20 mA, with 10 mA of noise); nothing uses that yet.
- Modem: 70 mW, but only together with its USB host controller. Off alone
  it cost more (about 200 mA) and woke 3 s slower.
- Display panel in sleep-in (DCS `0x28`, `0x10`): 70 mW, but off by default
  (`/data/var/panel-sleep` holds 1 to enable), because waking is unreliable:
  - It needs a reset pulse (GPIO 1), then `0x11` and `0x29`; sleep-out alone
    does nothing.
  - Reset under a running link gives a shifted picture with swapped colours.
  - Restarting the link first (`PWR_UP` off and on, `PHY_RSTZ` `0xd` then
    `0xf`) gave a good picture every time on an awake phone, and a bad one
    5 times out of 5 right after a suspend. `phone-sleep reset` repairs it.
  - Never read from the sleeping panel: the host hangs until the link is
    restarted.
- Stopping the DSI clock lane, video stream or PHY, or cutting the panel's
  rails: nothing beyond noise (2 to 5 mA).
- Touch controller: 15 mA awake, stopped by the kernel in suspend. It must
  restart only after the panel is back, or it reports phantom touches.
- Bluetooth, Wi-Fi and a blanked framebuffer: nothing measurable.
- Power domains: nothing runs that Linux does not account for (all 95
  entries of Apple's device tree checked).
- Open: without a cable the kernel still keeps the USB PHY powered through
  the sleep.
- Since the kernel of 2026-12-20 USB wakes the phone: plugging the cable in,
  or traffic from the computer it is plugged into.
- Not tested: sleep with the camera driver loaded.

Measuring:

- `tools/sleep-current.sh` measures a sleep on battery and can run commands
  around the suspend.
- On the charger, a USB host's 500 mA is drawn in full, so the battery's
  `current_now` rises by what the system saves (±10 mA of noise).
- Apple's device tree is still in memory on a running phone (the 128 KB
  reserved block at `0x805549000` in `/proc/iomem`).

## m1n1

- Orchard 0.3.20's `m1n1` hangs USB on the A8
  ([orchard#589](https://github.com/OrchardLinux/orchard/issues/589)).
- `vendor/m1n1/revert-ec086bf1.diff` reverts the commit at fault on `m1n1`
  `6dde8683`. Build it in an Orchard checkout and copy
  `m1n1-idevice.macho` and `m1n1.bin` into `vendor/m1n1/`:

```sh
boot/m1n1/build n61 --extra-patch /path/to/vendor/m1n1/revert-ec086bf1.diff
```

## Licence

MIT (`LICENSE`), except for what is not ours to license:

- `kernel/patches/`: GPL-2.0, as the kernel. `0001` to `0005` are Tom
  Ballard's.
- `modem/n61-sahara.c`, `modem/n61-qmi-probe.c` and `modem/n61-baseband-boot`
  come unchanged from tcballard/omarchy-a, whose licence applies.
- `tools/provision/apfs*`: GPL-2.0 (`LICENSE` beside them), the APFS reader of
  Yojx21/cellular-mav10 with fixes.
- `micropython/patches/`: MicroPython's MIT licence.
- `micropython/modules/fbdev/fonts_data.h` holds glyphs drawn from Nunito Sans
  (SIL Open Font License) and DejaVu Sans Mono (Bitstream Vera licence); see
  `fonts-LICENSE` beside it.
- What the games show and use from elsewhere is listed in their READMEs.
