# High Road: the engine

The arcade's driving game. `app/game_drive.py` is the game (controls, clock,
weather, points, sound); this directory is the program it starts, which draws
the picture on the phone's GPU and works out the car.

- 750x1334 at 35 to 39 frames a second on an iPhone 6 (A8, PowerVR GX6450).
- Loads in about 3.5 s, takes some 300 MB while the game is open, nothing after.

## Make and install

```sh
drive/mesa.sh       # once: the Vulkan driver (Orchard's Mesa)
drive/bake.sh       # the world: downloads, path-traced light, one 78 MB file
drive/build.sh      # the program, for the phone
drive/card.sh       # the picture for the arcade's menu
drive/push.sh       # all of it to /data/drive on the phone, where it stays
tools/deploy.sh     # the game itself, with the rest of the app
```

- `drive/shots.sh 12:at=1080 9:at=2150:snow` draws pictures on this computer
  (a software Vulkan; no phone): seconds driven, where from, weather.
- `drive/test.sh` tests the physics without pictures; `drive/test.sh people`
  lets simulated people drive (late, shaky, not always looking) and counts
  their crashes and how far they get on the clock. Use it after every change
  to the steering.
- On the phone, `echo 85 > /run/drive.bot` lets the engine drive itself and
  writes the frame rate to the app's log; remove the file afterwards.

## How it works

| File | What |
|---|---|
| `src/car.c` | The car: four tyres with combined slip (Pacejka's curve), load shifting on springs, dampers and anti-roll bars, engine with a torque curve, six gears, differential, downforce; crashes as impulses; the traffic. 600 steps a second |
| `src/car.c`, steering | The thumb asks for a bend, not for a wheel angle; the car finds the angle from geometry, tyre slip and how it really turns. The help follows the road's own bend and lines the car up |
| `src/world.c` | The land as the car feels it: heights, road, slopes, trees, light |
| `src/scene.c` | The picture: camera, what is in sight and how finely, smoke, marks, rain |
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
- the car: reduced from 213,000 triangles to 13,000, shaded as the full one,
  with its ambient occlusion and its shadow for 32 directions of the sun
  (`car_blender.py`).

## The A8's GPU: what to know

- The tiler works in a pool of fixed size. A frame with too many triangles
  (127,000 did it) empties it, and a later job of that frame faults: "GPU
  MMU fault ... VA 0x0 write". The kernel resets the GPU, the program is
  lost. `main.c` asks for the largest pool; frames stay under 70,000.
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
