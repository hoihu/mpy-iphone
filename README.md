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
| `asp0n1p1` | APFS | Apple's boot container, untouched |
| `asp0n1p2` | FAT32 | Kernel, initrd, device tree, boot entry (read-only after install) |
| `asp0n1p3` | ext4 | `/data` (56.5 GB): modem firmware, secrets, app data under `/data/var` |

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
| Cameras | `t8010_isp` + Apple's ISP firmware (Orchard; fixes ours, `0006`–`0007`) | V4L2 | `v4l2` C module, `camera` |
| Battery, charger | bq27540, SN2400 (Orchard) | power_supply sysfs | `sysinfo` |
| PMU (D2186): ADC, RTC, GPIOs | Orchard | IIO, RTC, gpiochip | `pmu` |
| Wi-Fi | `brcmfmac` (Linux) + `wpa_supplicant` | netdev | `sysinfo`, `wifi-up` |
| Flash storage | `asp` (Orchard) | block device, ext4 | plain files |
| Modem link | HSIC PHY, baseband power, QMI pairing (Tom Ballard, `0001`–`0005`) | `/dev/ttyUSB0`, `/dev/cdc-wdm0` | see below |

What the wrappers add of their own, in C, with no Linux library underneath:

- `fbdev`: all drawing (shapes, anti-aliased fonts, blits, scaling, flat-shaded
  3D meshes) into a back buffer; the kernel only provides the pixels' memory.
- `alsa`: the PCM and mixer ioctls directly, without `libasound`. The
  arcade's music and sound effects are synthesized on the phone
  (`music.py`: oscillators, filters, phase modulation and an echo in
  `@micropython.viper`), then mixed and played through it by a process of
  its own, 10 ms at a time (`soundtrack.py`).
- `v4l2`: the capture ioctls directly, plus NV12-to-screen conversion and a
  baseline JPEG writer (checked on the build machine by `tools/test-nv12.sh`).

### Written here from scratch, direct hardware access

| Hardware | How it is reached | Code |
|---|---|---|
| Rear LED (LM3564) | I2C bit-banged in Python on two GPIO lines, plus an enable line | `torch.py` |
| Light sensor (CT819 / TSL2581) | I2C bit-banged in Python on two GPIO lines; lux computed from raw counts | `als.py` |
| Haptic motor (DRV2604) | chip registers written from Python over the kernel's I2C bus (`/dev/i2c-1`), plus an enable line | `haptic.py` |
| Display panel sleep, DSI link | SoC registers written through `/dev/mem` | `phone-sleep` |
| Modem firmware load | Qualcomm's Sahara protocol in MicroPython over the USB serial port, with the firmware fetched from Apple and signed by Apple's TSS | `modem/sahara.py`, `fetch_fw.py`, `tss.py`, `personalize.py` |
| GPS | QMI client and position daemon in MicroPython over `/dev/cdc-wdm0` | `modem/qmi.py`, `modem/gpsd.py`, `gps.py` |

- The GPIO lines and the modem's two USB devices are still Linux's
  (`gpiochip`, `ttyUSB`, `cdc-wdm`); what is ours is everything the chip
  behind them needs to be told.
- Orchard has since added kernel drivers for the light sensor and the
  haptic motor; this project does not use them, and `0011` keeps them off
  the two chips.

### Kernel patches (`kernel/patches`, on Orchard's `apple-4k` tree)

The base is Orchard's `main` of 2026-12-20 (`b2dfb67a1`), which has the
camera driver, among much else.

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
- `0013` ours: modules the phone never loads left out, for the 20 MB limit.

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
    cam.zoom = 2.0                   # the middle of the picture, 1.0 to 4.0
    print(cam.photo())               # JPEG under /data/var/photos (8 MP at 1x)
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

import torch, haptic, als, mic, gps, buttons, pmu   # libraries in app/
torch.on(0.5, mode="dual"); torch.off()   # "dual", "cool", "warm"
haptic.click(); haptic.buzz(ms=150, strength=0.7)
als.lux()                            # ambient light
mic.record_wav("/data/var/note.wav", seconds=5, which="bottom")
import soundtrack; soundtrack.play("prism")   # the arcade's music: neon, prism, nebula, boss,
                                              # prism.heart and the breakout's other levels, orchard;
                                              # again every 2 s, or it fades out
soundtrack.fx("chime", 0.6, 7)                # over it, an effect: loudness, semitones up
gps.position()                       # (lat, lon, alt) once there is a fix
for name, pressed, code in buttons.Buttons().read(): ...
pmu.adc()                            # PMU voltages and temperatures
```

- Each module's source starts with its full API (`micropython/modules/*/*.c`,
  `app/*.py`).
- One camera runs at a time. While one runs, and for two seconds after, the
  rear LED cannot be switched: they share I2C pads.
- Rear camera: 3264x2448, 1920x1080 and smaller, 30 fps. Front: up to
  1280x960. Exposure, white balance and rear autofocus are the firmware's,
  on its default tuning.

## The app (`app/`)

A shell and its apps. `main.py` only starts the shell.

| File | What |
|---|---|
| `shell.py` | The one loop: screen, touch, buttons, sleep; decides which app is in front |
| `appkit.py` | What an app is: the `App` class every app follows |
| `bus.py` | Messages between apps and services |
| `services.py` | Time, battery, Wi-Fi, GPS, system, storage, light: published on the bus |
| `apps/*.py` | The apps, one module each, loaded when first shown |
| `ui.py` | The system panes' palette and widgets |
| `sim.py` | Scripted fingers and buttons for `tools/sim.sh` |

### On the screen

- Swipe sideways through the **strip** of panes; down for the status shade,
  up for the launcher.
- **Launcher**: tap an app to open it. Hold an app and drag it onto the
  strip to make it a pane there, along the strip to move it, off the strip
  to take it away. The change applies at once and is saved.
- An app that is not on the strip opens in front of it and is gone again
  after a sideways swipe or Home.

The apps:

- **Rear LED** (`light`): dual/cool/warm/SOS light, haptic click and buzz.
  Volume sets the brightness. The LED stays on with the display off.
- **Home** (`home`): clock, battery, Wi-Fi, GPS, a dock of shortcuts.
- **Graphics** (`graphics`): cube, plasma, sparks at 30 fps. Volume changes
  the mode.
- **Sound** (`sound`): synth pads, chord, melody, waveform scope;
  microphone levels, background recording to `/data/var/recordings`,
  playback.
- **Arcade** (`arcade`): Nebula Strike (shooter), Prism Break (breakout),
  High Road (driving), Lost Pyramid (3D labyrinth), Fruit Munch (orchard),
  with best scores on `/data`. A running game takes the whole screen; Home pauses it.
  - Nebula Strike tells a story over four sectors of five waves each: the
    flagship Aurora went silent, and command and a rescued pilot talk you
    through the swarm that took her (a radio panel under the score). Every
    ship, saucer, asteroid and boss is a low-poly 3D model drawn by
    `fbdev`'s mesh renderer (`nebula_art.py`); each sector's nebula, stars
    and planets (an earth with clouds and city lights, a ringed giant, a
    lava world, an ice giant, their moons) are computed on the phone in
    `@micropython.viper` (`nebula_sky.py`, `vfx.py`), the next sector's
    during the boss fight. Escape pods drift through some waves: every
    fourth one picked up is an extra life, and all of them count at the
    end. Carriers launch saucers until sunk; a warp jump has a trail of
    sparks to fly through; the fourth boss is the Aurora herself.
  - Prism Break has sixteen levels, and a game starts at any of them that
    was reached before. Besides plain, tough and steel bricks there are
    bombs, gold that bursts into gems to catch, lightning that clears a row
    or a column, phantoms that come and go, bumpers, a key that shatters
    the steel, and a wormhole; in some levels the bricks march, sway or
    sink. Capsules: multi-ball, wide paddle, lasers, fireball, slow motion,
    a shield under the paddle, blast, double score, an extra life, and two
    dark ones to leave alone.
  - Fruit Munch: trees and bushes (nine kinds) come up from below; a
    tapped fruit drops into the mouth at the bottom. Each round the same
    orchard comes again, with one tree more and a little faster. A fruit
    left on its tree is rotten next time round; eaten, a rotten one makes
    the mouth hawk and spit: a gob knocks a good fruit off its tree, more
    spittle sticks to the tree and to the glass (a swipe wipes it off). A
    rotten one left again goes mouldy and costs one of three hearts.
    The trees grow wild shoots every round, and too wild they bear no
    fruit. Shears hang in one of them: tapped, they make the next round one
    for pruning, the shoots cut with a swipe.
    A crow steals fruit (tap it and it drops it), golden fruit count five
    times, a chilli makes the mouth breathe fire that burns what is rotten,
    ten good ones in a row end in a burp. A round with nothing left on the
    trees, or an orchard pruned into shape, gives a heart back.
  - High Road is drawn in 3D on the phone's GPU by a program of its own, with
    a physical model of the car. It needs `drive/push.sh` once (it then stays
    on `/data`); see `drive/README.md`. Left thumb: slide to steer. Right
    thumb: gas and brake; both together are the handbrake.
  - Lost Pyramid is drawn on the phone's GPU by a program of its own. It
    needs `pyramid/push.sh` once (it then stays on `/data`); see
    `pyramid/README.md`.
  - Music: synthwave for the racer, a tranquil loop for each of the
    breakout's levels (its own tune, key and instruments), a driving one
    for the shooter that turns darker while a boss is on the screen, a
    darbuka, claps and an oud for the pyramid, a thumb piano and a flute for
    every second one, a cheerful marimba tune for the orchard.
  - Effects follow the game: the breakout's bricks ring up the music's
    scale with every brick since the paddle, in each level's key and with a
    sound of its own (bells, glass, wood, a string, a music box, drops of
    water); the racer's engine follows revs and gears, its tyres squeal by
    how far they slide, the police siren grows as the car closes in; the
    shooter has guns, hits and explosions by size, a radio's chirps, a beam
    that whines as it gathers, the serpent's breath, pods' beacons.
  - Both play at the system volume: ten steps of 3 dB, down to off.
- **Fractals** (`fractals`): six fractals (Mandelbrot, Burning Ship,
  Tricorn, Celtic, Cubic, Newton) and their Julia sets, computed in
  `@micropython.viper` machine code. On the picture one finger moves, two
  zoom and turn, a held finger dives in. Swipes to other panes start above
  or below the picture. Volume changes the fractal.
- **Camera** (`camera`): 4:3 viewfinder at 15 fps, rear and front. The
  shutter or a volume button saves a JPEG under `/data/var/photos`: rear at
  8 megapixels (about 3 s, the camera changes size and back), front at
  1280x960 at once. Two fingers zoom up to 4x; a zoomed photo is the middle
  of the full picture (rear at 2x: 1632x1224). The camera runs only while
  the pane is in front.
- **Status** (`shade`, top edge): battery, Wi-Fi, GPS, memory, storage,
  ambient light.
- **Apps** (`launcher`, bottom edge).

### Buttons

A button goes to the system first, then to the app in front, then to its
default:

| Button | System | The app may take it | Default |
|---|---|---|---|
| Power | a press: sleep and wake; held 2 s: clean power-off | never | |
| Home | held 0.7 s: the home pane, from anywhere | a press | closes an edge pane; else the home pane; from there the launcher |
| Volume | | yes (LED brightness, shutter, ...) | the system volume, 0 to 100 % |
| Mute switch | | yes | none; its position is the `mute` topic |

- Asleep: display off; on battery the phone suspends 3 s later, with the
  modem off. Home or Power wakes it. Wi-Fi and SSH are down while it sleeps.
- `echo always|never|auto > /run/sleep-mode` forces or forbids the suspend.
- The rear LED and a running recording keep the phone from suspending.

### Layout

Which app is where. Built in (`DEFAULT_LAYOUT` in `shell.py`):

```json
{"strip": ["light", "home", "graphics", "sound", "arcade", "fractals", "camera"],
 "start": "home", "top": "shade", "bottom": "launcher", "loaded": 4}
```

- `/data/var/layout.json` replaces any of these keys, e.g.
  `{"strip": ["home", "camera", "arcade"]}`. The launcher writes it. After
  editing it by hand, tell the shell; no restart is needed:

```sh
tools/shell.sh 'echo "shell reload" > /run/bus'
```

- `start`: the pane shown first, and where Home leads.
- `top`, `bottom`: the apps of the two edges; `null` for none. The launcher
  stays in reach without an edge: Home on the home pane opens it.
- `loaded`: how many apps stay loaded besides the one in front. The ones
  longest out of sight are unloaded; one with a game in progress or the LED
  lit is not.
- Unknown apps are left out; an empty strip falls back to the built-in one.

### Messages

Apps and services talk over the bus (`bus.py`): topics that keep their last
value, so an app loaded late knows at once where things stand.

| Topic | Value | From |
|---|---|---|
| `time` | `time.localtime()`, every second | service |
| `battery`, `wifi`, `system`, `storage` | the dicts of `sysinfo.py` | services |
| `gps` | the GPS daemon's state | service |
| `light` | lux | service |
| `volume` | 0.0 to 1.0 | shell (Volume buttons) |
| `mute` | the switch's key state | shell |
| `layout` | the layout in use | shell |
| `photo` | path of a photo just taken (an event, not kept) | camera |
| `shell` | `reload`, `home`, `back`, `open NAME` | you |

- A service reads only while somebody subscribes, and an app's
  subscriptions are on only while its pane is on the screen. So GPS tracks
  while the home pane or the shade is up, and for two minutes after.
- `/run/bus` takes messages from outside, one a line, the topic and then
  JSON or plain text:

```sh
tools/shell.sh 'echo "shell open camera" > /run/bus'
```

### Writing an app

A module in `app/apps/` with a manifest line and a class `Main`; it shows up
in the launcher after `shell reload` (or a deploy).

```python
# app/apps/hello.py
APP = {"title": "Hello", "color": 0x4FB3FF}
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
        self.ctx.open("camera")          # another app, on the strip or not

    def on_button(self, name, kind):     # home, vol_up, vol_down, mute
        if name == "vol_up" and kind == "press":
            self.publish("hello", "up")
            return True                  # taken: the volume stays as it is
```

- `enter()` and `leave()`: the pane came to the front, or left it (swiped
  away, covered by an edge pane, display off). Hardware belongs between the
  two.
- `tick()` draws and returns True if the pane changed; `wait_ms()` says
  when the next one is due (None: when something happens). A pane that
  stands still costs nothing.
- `fullscreen`: every touch is the app's, no swipes. `on_touch(touch)`
  returning True keeps one touch. `ctx.stay_awake()` forbids the suspend.
- An exception puts an error pane in the app's place; a tap starts the app
  again. The other apps go on.
- The whole interface, with its defaults, is in `appkit.py`.

## Workflow

```sh
tools/launch.sh            # cold boot from DFU, system from flash (13 s)
tools/boot.sh              # cold boot from DFU, build and upload a RAM image (20 s)
tools/deploy.sh            # push app/ to the running phone, restart the app (4 s)
tools/deploy.sh --rootfs   # also MicroPython and the system scripts
tools/install-boot.sh      # write kernel, initrd and device tree to flash
tools/shell.sh 'CMD'       # run a command on the phone (no argument: SSH shell)
tools/screenshot.sh        # the phone's screen to build/phone-screen.png
tools/sim.sh               # render the app without a phone: build/screen.png
tools/sim.sh tools/sim/tour.txt   # play a script of taps, swipes and buttons: pictures in build/sim/
tools/kernel.sh            # prepare build/linux: Orchard's kernel plus kernel/patches
tools/camera-fw.sh         # fetch the camera firmware from Apple's restore image
tools/test-nv12.sh         # check the camera module's picture code on this computer
tools/wifi.sh SSID_FILE PASSWORD_FILE
tools/sleep-current.sh     # battery current asleep (unplug, wait, Home)
```

- On the phone: `mpy-app restart|stop|start|reset|log [N]`; the app's
  output is in `/run/app.log`.
- A RAM image must stay under 20 MB (`tools/boot.sh` refuses more); it is
  at 19.3 MB.

Reaching the phone (`MPY_TRANSPORT=auto` takes the first that works):

| Route | How | Notes |
|---|---|---|
| Wi-Fi SSH | `MPY_HOST=192.168.178.134 tools/deploy.sh` | works unplugged |
| USB SSH | when `172.16.42.1:22` answers | needs macOS's Local Network permission |
| USB serial | fallback, `tools/serial.py 'CMD'` | needs no network |

## Layout

| Path | What |
|---|---|
| `app/` | The shell, its apps (`apps/`) and the hardware libraries |
| `micropython/` | Builds MicroPython (`VERSION`) with the C modules in `modules/`, the aarch64 native emitter in `patches/` (upstream PR #19697), host tests in `tests/` |
| `kernel/` | Patches on Orchard's kernel |
| `drive/` | The driving game's engine: 3D on the GPU, car physics, and the baking of its world |
| `pyramid/` | Lost Pyramid: the 3D labyrinth's program, and the making of its world |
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
  busy two thirds of the time.
- Backlight at 40 % and GPS tracking: about 0.1 W each.
- So pages draw only when something changed, and idle pages stand still.
- Camera viewfinder: about 28 % of one core. Its battery draw is not
  measured yet.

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
- `micropython/patches/`: MicroPython's MIT licence.
- `micropython/modules/fbdev/fonts_data.h` holds glyphs drawn from Apple's
  Avenir Next and Menlo.
- What the games show and use from elsewhere is listed in their READMEs.
