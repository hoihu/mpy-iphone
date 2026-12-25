# Magnetar

A shooter seen through your own eyes. A station falls towards a magnetar, a
dead star with a monstrous magnetic field, and its machines have taken it
over. All that is made of iron obeys the magnet on your gun.

The game is a program of its own, in C, drawn by the phone's GPU through
Vulkan. `main.py` starts it from the arcade.

## Playing

| | |
|---|---|
| Walk | left thumb, anywhere on the left; the stick follows it |
| Look | right thumb, anywhere on the right |
| Shoot | the gun fires by itself while a machine is under the cross. A tap on the right is a single shot: for lamps, windows, fuel cells |
| Magnet | hold the button at the lower right, and aim with the same thumb. Let go to throw |
| Dash | a flick with the left thumb |
| Pause | top right, or Home |

What is not usual:

- **Their shells are yours.** While the magnet is on, shells, mines and
  wreckage in front of you fly to you and circle there, up to twelve. Let go
  and they all fly at what is under the cross. Switched on when a shell is
  almost there, the magnet slows time down for a moment.
- **Armour comes off.** Hold the magnet on a walker's side plates, a warden's
  shield or the plates of ATLAS until they tear; then throw them.
- **Light is a weapon.** The machines see by the station's lamps. Shoot all of
  a hall's lamps out, and it is really dark: they lose you, look for you with
  searchlights, and what does not know where you are takes twice the harm.
  Shots can be heard.
- **The star's pulse.** Every half minute the magnetar floods the station:
  machines stop, wreckage rises from the floor, and the magnet reaches further
  and costs nothing.
- **Windows break.** What is loose goes out: wreckage, watchers, and you, if
  you stand too near. A shutter falls after five seconds.
- Wrecks fly apart in pieces you can use, fuel cells can be thrown, and
  explosions set each other off.

Four halls, four waves each, then ATLAS in the reactor. Then the next orbit:
the same station, more and faster machines. A hall once reached can be
started from the title.

## Make and install

```sh
sdk/gpu/driver.sh                # once: the Vulkan driver
apps/magnetar/bake.sh            # once: what the game shows, one 220 MB file
tools/app.sh install magnetar    # to the phone
```

On a Mac: `brew install molten-vk sdl2`, `bake/sounds.sh` for the sound, then
`play-mac.sh`. Click, and the mouse looks; left button shoots, right button is
the magnet; W A S D, Shift dashes.

## Testing without a phone

| | |
|---|---|
| `shots.sh NAME -n 2 -at -4,-58 -yaw 20 -foes 2,1,1` | one picture: hall, place, watchers, walkers, wardens, ATLAS; `-dark`, `-surge`, `-boom 4`, `-held 8` |
| `build/magnetar/magnetar-mac -pak ... -bot 900 -human` | the machine plays through, late and shaky; says how long it took and where it died. Use it after every change to the fighting |
| `tests/touch.sh tests/tour.txt` | scripted fingers through every screen, no window |
| `tests/a8.sh` | the shaders on the A8's own compiler (`sdk/gpu/driver.sh check` first) |

On the phone, both without a sound:

| | |
|---|---|
| `tests/demo.sh 240` | the machine plays on the phone's screen; frame rate, size of the picture, triangles |
| `tests/bench.sh` | what a frame costs, with sprites, lights, things left out in turn |

## How it works

| File | What |
|---|---|
| `src/level.c` | The station: a grid of 25 cm to walk and see on, lamps, doors, windows, ways |
| `src/scene.c` | The picture: halls, light, mirrors, sprites |
| `src/fx.c` | Fire, smoke, sparks, scars, pressure waves; iron that flies, falls and is caught |
| `src/foes.c` | The machines: what they see and hear, how they move and break |
| `src/game.c` | You, the gun, the magnet, the star's pulse, the waves |
| `src/render.c` | A thin layer over Vulkan (from Lost Pyramid) |
| `bake/station.py` | The plan of the halls, and every wall, beam and crate |
| `bake/robots.py`, `bake/kit.py` | The machines, and the building blocks for both |

- **Light** is worked out beforehand by Cycles, with all its bounces, in four
  parts: two banks of lamps, the star, the emergency lamps. The game mixes them
  as the lamps burn, so a dead lamp takes its bounced light along. Probes in the
  air (`light_blender.py`: tiny cubes on the same light map) light what moves.
- **Metal** mirrors a picture of the hall it stands in, bent to the hall's
  walls, one for each state of the lamps; sharp or blurred by how rough it is.
- Two lights move: muzzle, explosions, magnet, searchlights, whichever are
  the brightest. Each costs 2 ms a frame, so there are shaders for none, one and
  two.
- **Explosions** are gas simulations (`boom_blender.py`), 64 frames of light and
  soot. The last pass bends the picture where the pressure goes.

What the A8's GPU can bear is in Lost Pyramid's README. New here: its compiler
takes no texture level of the shader's choosing (`textureLod`), so the blurred
mirrors lie side by side in one picture; and arithmetic costs more than
textures, so whatever changes slowly is worked out in the vertices. A fight has up to
52,000 triangles; the game runs at 40 frames a second, with a
picture between 0.6 and 1 times the screen's size (0.72 on average).

## Sources and licences

- Wear and scratches of the metal: Poly Haven, CC0. Letters: Rajdhani, OFL.
- Vulkan driver: Mesa (MIT), Orchard's fork.
- Everything else is made here.
