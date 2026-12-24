# Lost Pyramid

A labyrinth in a pyramid, seen through your own eyes. You have a good map,
but it does not say where you are. Find every diamond and a new, larger
pyramid opens.

The game is a program of its own, in C, drawn by the phone's GPU through
Vulkan. `app/game_pyramid.py` starts it from the arcade.

- 750x1334, held sideways, at about 41 frames a second on an iPhone 6.
- Every pyramid is made up when you enter it: plan, traps, and its light,
  which is worked out on the phone while you read the title card (2.5 seconds
  for the second pyramid, 6.6 for the fifth).

## Playing

| | |
|---|---|
| Walk | hold a thumb anywhere on the left: you walk ahead, and after a moment run. Where the thumb slides makes no difference |
| Look | right thumb, anywhere on the right |
| Jump | flick up on the right, or tap |
| Duck | flick down on the right; hold to stay down; at a run it is a slide |
| Map | tap the corner top left; tap on the map to set or remove a red cross |
| Pause | top right, or Home |

Nothing is drawn for the thumbs but a faint disc where the left one is.
Walking down a passage, the view settles along it by itself, and follows it
round plain bends.

Finding out where you are:

- The rooms are on the map: sarcophagus, cat, jackal, obelisk, pool,
  treasure, columns, and the great halls: oasis, giants, a chasm with a
  bridge, a forest of columns. So are torches, light wells, and where you came in.
- The parts of the pyramid are built differently: hewn blocks, painted
  plaster, red granite with gold, old masonry, bare rock. The map shows each
  in its colour.
- Sunbeams always fall from the north-east, where the map has its sun.
- You leave footprints, and the coins you took are gone (10 points each).
- An Eye of Horus, once found, shows your place for seven seconds.

What to mind, by the pyramid it first appears in:

| From | |
|---|---|
| I | arrows at head height (duck), pits (jump), spiders on the floor and from the ceiling |
| II | arrows at the feet (jump), spikes, scarabs |
| III | swinging blades, arrows down the passage, a rolling stone |
| IV | fire from stone mouths (duck under) |

A stone with a red eye sets something off. A spider lifts its front legs
before it leaps; landing on it is worth 50 points. Five lives; a diamond
gives one back. After the fifth you try another pyramid of the same size.

## Make and install

```sh
pyramid/driver.sh        # once: the Vulkan driver (Orchard's Mesa)
pyramid/bake.sh          # once: what the game shows, one 370 MB file
pyramid/build-phone.sh   # the program, for the phone
pyramid/push.sh          # all of it to /data/pyramid on the phone, where it stays
tools/deploy.sh          # the arcade's side, with the rest of the app
```

Needs podman, Blender and uv. To play on the Mac: `brew install molten-vk
sdl2`, `pyramid/bake/sounds.sh` for the sound, then `pyramid/play-mac.sh`.

## Testing without a phone

| | |
|---|---|
| `dev-shots.sh NAME -n 3 -s 8 -at 9.8,11.5 -yaw 70` | one picture: pyramid, seed, cell, direction; `-trap K`, `-torch K`, `-map` |
| `tests/touch.sh tests/tour.txt` | scripted fingers through every screen, no window |
| `tests/touch.sh tests/next.txt` | on to the next pyramid with a thumb still resting on the glass |
| `build/pyramid/pyramid-mac -pak ... -bot 600` | the machine plays; says how far it got and what it cost |
| `tests/a8.sh` | the shaders on the A8's own compiler (`driver.sh check` first) |
| `tests/maze_test.c` | 1350 pyramids: is everything in reach? |

On the phone, with the app stopped, `/data/pyramid/run.sh -pak
/data/pyramid/pyramid.pak -demo 60` plays by itself and logs the frame rate.

## How it works

| File | What |
|---|---|
| `src/maze.c` | The plan: rooms, passages, loops, torches where it would be dark, traps, diamonds |
| `src/bake.c` | The light: rays from torches, sun and sky, thrown back twice by the walls, into a light map; and in the air of every cell, for things that move |
| `src/world.c` | Stone by stone geometry, and what is visible from where |
| `src/render.c` | A thin layer over Vulkan |
| `src/scene.c`, `src/actors.c` | The picture; spiders with jointed legs |
| `src/game.c` | You, the traps, the spiders, the fingers |
| `src/ui.c` | Letters, the map |
| `src/plat_phone.c`, `src/plat_mac.c` | Screen, glass and sound of each |
| `shaders/`, `bake/` | Materials; and what is made beforehand on a computer |

- The light map keeps four lights apart (torches, sun, diamonds, bounced
  sun), so torches can flicker, and the main direction of two of them, so
  carved stone is lit from the right side.
- Walls and floors are scans of real stone and plaster, carved and painted
  with real hieroglyphs by `bake/panels.py`; rough walls are bent by the
  scan's own relief, not only shaded. Flames are a gas simulation. Statues are modelled as
  distance fields in `bake/sculpt.py`.

The A8's GPU:

- Its tiler has room for some 70,000 triangles a frame; beyond, the GPU
  faults and the game is lost. From
  56,000 on the scene leaves out detail (`TRI_FULL`), and past 63,000 it
  leaves out things (`TRI_HARD`).
- Four textures in a fragment shader, none in a vertex shader, no flat
  varyings.
- Every texture read over the whole screen costs about a millisecond.
- The picture's resolution follows the frame time (`plat_target()`); it
  settles at about 0.78 of the screen's.

## Sources and licences

- Stone, plaster, sand, cat, lion, vases, pot, chest, rubble, skies: Poly Haven, CC0.
- Hieroglyphs: Noto Sans Egyptian Hieroglyphs, OFL (from macOS).
- Letters: Cinzel, OFL.
- Vulkan driver: Mesa (MIT), Orchard's fork.
- Everything else is made here.
