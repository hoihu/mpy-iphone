# Apps and games as packages

Every app and game is a directory in `apps/` and installs by itself. On the
phone it lies in `/data/apps`, stays there through restarts and system
updates, and has its own version.

```sh
tools/app.sh new comet "COMET CHASE"   # apps/comet, a small game that runs
tools/sim.sh SCRIPT                    # the arcade without a phone, apps/ as it stands
tools/app.sh check comet               # is it fit to be a package?
tools/app.sh install comet             # to the phone; nothing else is touched
tools/app.sh list                      # versions here and on the phone
tools/app.sh remove comet              # scores stay
tools/app.sh release comet             # tag and publish: comet-v0.1.0
tools/app.sh install comet@0.1.0       # from there, nothing to build
```

## What is in it

| File | |
|---|---|
| `app.json` | what it is, see below |
| `__init__.py` | empty |
| `main.py` | `class Game` and `preview()`, or for an app `class Main` |
| `icon.txt` | an app's icon, see [An icon](#an-icon); a game has its card instead |
| `sound.py` | its own music and effects: `TRACKS`, `SOUNDS` (optional) |
| other `.py` | its own modules: `from . import art` |
| `package.sh DIR` | puts what has to be built into the package: programs, assets (optional) |
| `LICENSES` | whose work is in it (goes into the package) |
| everything else | stays in the repository: sources, bake scripts, tests |

`app.json`:

| Key | |
|---|---|
| `name` | the directory's name: small letters, not a module of the system |
| `title`, `tag`, `color` | for its card, and for the icon of an app that brings none; scores are kept by `title` |
| `kind` | `game`: in the Arcade, and among all apps. `app`: among all apps |
| `version` | three numbers; raise it before a release |
| `api` | what it was written for: `API` in `system/packages.py` |
| `cpu` | how fast the CPUs may have to run while it is played: `low` (600 MHz), `medium` (840), `high` (1128), `full` (1392, the default). `medium` can go on for ever; `full` with both CPUs busy gets too hot within a minute and is then slowed down (`system/heat.py`). Try the lowest that stays smooth. Needs `api` 2 |
| `sounds` | every effect it uses, its own and those of `sdk/music.py` |

## A game

```python
MUSIC = "main"                      # the track to play, from sound.py

class Game:
    def __init__(self, fb, kit): ...
    def step(self, dt, touch): ...  # dt in seconds
    def draw(self): ...             # all of fb, 750 x 1334
    score = 0
    over = False                    # True: the arcade shows the score

def preview(fb, x, y, w, h, t): ... # on its card
```

It may also have `music()` (the track right now, instead of `MUSIC`),
`tap(x, y)`, `pause()` and `close()` (let go of files and processes).

| `kit.` | |
|---|---|
| `touch` | the finger that plays: `down`, `x`, `y`, `pressed`, `released` |
| `points` | every finger on the glass, `{slot: [x, y]}` |
| `fx(name, loud, pitch)` | an effect now; pitch in semitones |
| `loop(slot, name, loud, pitch)` | a sound that goes on, slot 1 to 3; say it every frame |
| `buzz.pulse(ms, strength)`, `shake` | the vibrator, the picture |
| `best` | `get(name)`, `submit(name, score)`: kept on `/data` |

`gamekit`, `vfx`, `mesh` and `music` in `sdk/` have the rest: particles, text,
clouds and planets, 3D models, the synthesizer.

A game that raises an exception, in its preview or in play, loses its card
and nothing else. The card says what happened.

## A program of its own

Python draws some 750x1334 at 60 frames a second as long as `fbdev` does the
work. For 3D, High Road and Lost Pyramid bring a program in C that
uses the GPU through Vulkan. `sdk/gpu/driver.sh` builds the driver once for
all; `package.sh` puts program, libraries and driver into `bin/`. Two ways to
join it to the arcade:

- High Road's program draws into a file, and `main.py` shows it and draws the
  dials on top.
- Lost Pyramid sets `external = True` and draws on the screen
  itself. `main.py` starts the program, says every second that it is still
  there, and closes it. `/dev/fb0` may hold two pages: draw on the one in
  front when the program starts (`yoffset`). The arcade makes sure that it is
  the first one and stays in front, and leaves the screen alone.

What the A8's GPU bears is in their READMEs.

A package finds its own files by `__file__.rsplit("/", 1)[0]`.

## An app

`class Main(appkit.App)`, as in `system/apps`, without the `APP = ` line: that
is in `app.json`. `apps/fractals` is one, with a program in C that does its
arithmetic (`src/`, `build.sh`, and `package.sh` that puts it into the package).

### An icon

Every app and game brings one: `icon.txt`, a drawing in a few lines on a square of
100 x 100. It is sharp at every size, and it is shown without loading
the app.

```
tile FFBC82 D4501C          # the ground: a colour, or a gradient to a second one
line 7 FFFFFF 50 66 50 80   # width, colour, points; round ends
disc 50 43 27 FFFFFF        # x, y, radius, colour
disc 50 43 18 1B2338
```

There are also `ring`, `arc`, `box`, `poly` and `glow`, and `day` and `weekday`,
which write today's date (`apps/calendar`), see `system/icons.py`.
One white shape on a bright gradient, between 20 and 80, goes with the others.
With calm icons (a setting) all of it is drawn in one colour and white.
The system rounds the corners. `tools/app.sh build` checks the file; without one
it is a tile in the app's `color` with its initial.

### What the phone tells

An app subscribes to what it wants to know. Its callback gets the last value at
once and then every change:

```python
def open(self):
    self.subscribe("battery", self.on_battery)
    self.subscribe("side", self.on_side)

def on_battery(self, b):
    self.level = b["capacity"]
    self.dirty = True
```

| Topic | Value |
|---|---|
| `time` | `time.localtime()`, every second |
| `battery` | dict: `capacity` in percent, `charger`, ... (`sysinfo.battery()`) |
| `place` | dict, 10 times a second: `speed` in m/s, `course`, `lat`, `lon`, `accuracy`, `state`, ... (`system/place.py`) |
| `gps` | dict: the GPS receiver's state and position, once a second; None without it |
| `wifi` | dict: `state`, `ip`, ... (`sysinfo.wifi()`) |
| `cell` | dict: SIM, operator, signal |
| `light` | the light around the phone, in lux |
| `side` | the side that points up: `"top"`, `"right"`, `"bottom"`, `"left"`. Lying flat it stays what it was |
| `motion` | dict, 30 times a second: `up`, `rate`, `heading`, `state`, `q`, `samples`, ... (`system/posture.py`) |
| `heat`, `system`, `storage` | the chip's temperature; load and memory; space on `/data` |
| `volume`, `mute` | the volume, 0.0 to 1.0; the switch at the side |

- Any of them can be None: no sensor, no signal, or the simulator.
- The hardware runs only while somebody subscribes, and an app's subscriptions
  rest while it is not in front. `self.subscribe(topic, fn, background=True)`
  goes on, also with the display dark if the app called
  `self.ctx.stay_awake(True)`. That costs battery: do it only while needed.
- `side` turns a picture or a layout. `motion` steers: `up` for tilting, `rate`
  for quick turns, `heading` for a compass. It carries every reading of the
  gyroscope since the last message in `samples`. A game that has to react
  within less than 33 ms opens `motion.Stream` instead (`system/motion.py`).
- `place` is for what moves: GPS and motion sensors together, so it follows at
  once and goes on for some seconds in a tunnel. It keeps all of them running;
  who only wants to know where the phone is takes `gps`. A speed of None means
  not known, which is not the same as 0.
- `side`, `motion` and messages in the dark need `"api": 3`, `place` needs 4.
- In the simulator, `pub side "left"` in the script plays the sensor.

## When the system changes

A change to what packages use (`appkit`, `gamekit`, `music`, the arcade's
calls) that breaks them raises `API` in `system/packages.py`; `OLDEST` is the
oldest it still serves. A package that does not fit says so on its card.
