# High Road: the engine

The arcade's driving game. `main.py` is the game (controls, clock,
weather, points); this directory is the program it starts, which draws
the picture on the phone's GPU, works out the car and makes the sound.

- 750x1334 at 35 to 39 frames a second on an iPhone 6 (A8, PowerVR GX6450).
- Loads in about 3.5 s, takes some 300 MB while the game is open, nothing after.

## Make and install

```sh
sdk/gpu/driver.sh               # once: the Vulkan driver (Orchard's Mesa)
apps/highroad/bake.sh           # once: the world: downloads, path-traced light, one 79 MB file
apps/highroad/card.sh           # once: the picture for the arcade's menu
tools/app.sh install highroad   # the program and all the rest, to the phone
```

- `shots.sh 12:at=1080 9:at=2150:snow` draws pictures on this computer
  (a software Vulkan; no phone): seconds driven, where from, weather.
- `test.sh` tests the physics without pictures; `test.sh people`
  lets simulated people drive (late, shaky, not always looking) and counts
  their crashes and how far they get on the clock. Use it after every change
  to the steering.
- `hear.sh NAME 60 hour=2 crash=20` makes a `.wav` of a drive, without a phone
  or a speaker; `solo=2` is the engine alone (`src/hear.c`, `src/sound.h`).
- On the phone, `echo 85 > /run/drive.bot` lets the engine drive itself and
  writes the frame rate to the app's log, without a sound to be heard (the
  sound's own log: `/run/drive/log`); remove the file afterwards.

## How it works

| File | What |
|---|---|
| `src/car.c`, `drive()` | The car: an arcade car, not a simulation. The thumb asks for a bend and the car takes it; both pedals (or the brake in a bend) start a drift, which holds itself and pays with a turbo. The road, slopes, jumps and springs are felt; the help follows the road's own bend. 600 steps a second |
| `src/car.c`, `tumble()` | Big crashes: up in the air, whole turns over, and down again on the road, the right way round. They cost three seconds and the passenger's mood, nothing breaks. After three of them the passenger takes the wheel: he and she climb over each other as they go (`src/crew.c`, `change()`). She is faster, he holds the road better |
| `src/car.c`, traffic | Cars, lorries, coaches, some of them coming the other way; light ones fly off when hit; `heat` makes it thicker lap by lap |
| `src/crew.c` | The two in the open car: springs for how they lean, look and nod, arms by two-bone reach, her moods (waves, cheers, points, slaps his shoulder, sulks), and hair: 184 locks of five links in the wind |
| `src/world.c` | The land as the car feels it: heights, road, slopes, trees, light |
| `src/scene.c` | The picture: camera, what is in sight and how finely, smoke, flames, marks, rain, the colours of the hour |
| `src/sound.c` | All that is heard, made while it plays, 13 % of a core: a V8 firing unevenly into two exhaust pipes, turbo, tyres, wind, the traffic with its Doppler shift and horns, sheet metal and glass, the passenger's voice, hers or his (four formants that read the speech bubble), and four tunes, one for each hour, that follow the driving. A thread of the engine: it gets a message with every frame and lets go of the speaker when none come |
| `src/gpu.c` | A thin layer over Vulkan |
| `src/main.c` | The talk with the game: two FIFOs and a file with the picture |
| `shaders/` | Light, haze, materials, the lens |
| `bake/` | The world, made on a computer (below) |

What makes it look real is worked out beforehand, once, because the sun
stands still:

- the land: hills around the track, worn down by simulated rain, then cut
  and filled for the road (`land.py`);
- the light on every 0.75 m of ground: hills' shadows with soft edges, the
  shadow of each of 18,000 trees, how much sky it sees (`light.py`);
- trees, bushes and grass: scanned plants, path-traced under the game's own
  sky from up to eight sides (`foliage_blender.py`);
- the traffic: hatchback, estate, SUV, van, pickup, lorry, coach and
  articulated lorry, built from curves in `vehicles_blender.py` (no real makes);
- the cars: a concept car reduced from 213,000 triangles, shaded as the full
  one, with its ambient occlusion and its shadow for 32 directions of the sun
  (`car_blender.py`); the player's with its roof cut off, a cockpit and a new
  tail, and the two people, modelled from distance fields (`cabrio_blender.py`).

## The A8's GPU: what to know

- The tiler works in a pool of fixed size. A frame with too many triangles
  (127,000 did it) empties it, and a later job of that frame faults: "GPU
  MMU fault ... VA 0x0 write". The kernel resets the GPU, the program is
  lost. `main.c` asks for the largest pool; frames stay under 70,000: the
  traffic shares what the rest of the picture leaves (`share_out()`), the
  nearest cars first. `--bench` prints the most it saw; check after changes.
- At most four textures in a fragment shader, none in a vertex shader.
- Whatever changes slowly (haze, headlights) belongs in the vertices, and
  the full-screen pass must be lean: each of its texture reads costs about
  a millisecond.
- The driver keeps the GPU at 365 MHz of its 500.
- Resolution follows the frame time (`Look.target_ms`).

## Sources and licences

- **Car:** "Car Concept", © Darmstadt Graphics Group, CC BY 4.0, from the
  Khronos glTF Sample Assets, after a public-domain model by Unity Fan;
  reduced and recoloured here.
- **Sky, ground, trees, grass:** Poly Haven, CC0.
- **Vulkan driver:** Mesa (MIT), Orchard's fork.
