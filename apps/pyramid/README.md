# Lost Pyramid

A labyrinth in a pyramid, seen through your own eyes. Stone jackals bar the
way, each with a bowl before him: give him gold and he moves aside. Behind
the first one a cat is waiting. She comes along, and she knows where things
are hidden. At the end there is daylight.

Nobody dies here, and nothing runs out. What you gave a guardian stays in his
bowl, and before every one there is more gold than he asks for.

The game is a program of its own, in C, drawn by the phone's GPU through
Vulkan. `main.py` starts it from the arcade.

## Playing

| | |
|---|---|
| Walk | hold a thumb anywhere on the left: you walk ahead, and after a moment run. Where the thumb slides makes no difference |
| Look | right thumb, anywhere on the right |
| Hand | a button that is only there when there is something to do: give gold, push a wall, open a chest. Or tap anywhere on the right |
| Hand with a heart | pet the cat, at any time: wherever she is, she comes. Or tap on her |
| Cat | her button, once she is with you: she leads you to what comes next. It glows when she has something to show |
| Jump | flick up on the right (never needed) |
| Map | tap the corner top left; tap on the map to set or remove a red cross |
| Pause | top right, or Home |

- Gold lies about; jars break when you walk into them; golden scarabs run
  away from you, and tire.
- The cat miaows when a hidden room is near, louder the nearer it is. Stand
  still and she sits down with you.
- The map shows you, the cat, the guardians, and the gold still to be had.

## Make and install

```sh
sdk/gpu/driver.sh              # once: the Vulkan driver (Orchard's Mesa)
apps/pyramid/bake.sh           # once: what the game shows, one 370 MB file
tools/app.sh install pyramid   # the program and all the rest, to the phone
```

Needs podman, Blender and uv. To play on the Mac: `brew install molten-vk
sdl2`, `apps/pyramid/bake/sounds.sh` for the sound, then `apps/pyramid/play-mac.sh`.

## Testing without a phone

| | |
|---|---|
| `dev-shots.sh NAME -n 1 -s 8 -at 9.8,11.5 -yaw 70` | one picture: pyramid, seed, cell, direction; `-before 1` to `6` (guardians, secret door, cat, daylight, scarab), `-torch K`, `-map` |
| `tests/touch.sh tests/tour.txt` | scripted fingers through every screen, no window |
| `tests/touch.sh tests/next.txt` | on to another pyramid with a thumb still resting on the glass |
| `build/pyramid/pyramid-mac -pak ... -n 1 -s 1 -until 30 -bot 600 -every .5 -noui` | the machine plays thirty pyramids; says how long each took, and the most triangles in a frame |
| `tests/a8.sh` | the shaders on the A8's own compiler (`sdk/gpu/driver.sh check` first) |
| `tests/maze.sh` | 2400 pyramids: is everything in reach, and enough gold before every guardian? |

On the phone, with the app stopped, `cd /data/apps/pyramid; bin/run.sh -pak
data/pyramid.pak -demo 60` plays by itself and logs the frame rate.

## How it works

| File | What |
|---|---|
| `src/maze.c` | The plan: rooms, passages, loops, torches where it would be dark, guardians, the secret room, gold |
| `src/bake.c` | The light: rays from torches, sun and sky, thrown back twice by the walls, into a light map; and in the air of every cell, for things that move |
| `src/world.c` | Stone by stone geometry, and what is visible from where |
| `src/render.c` | A thin layer over Vulkan |
| `src/scene.c`, `src/actors.c` | The picture |
| `src/things.c` | Coins, jars, scarabs, guardians, the secret door, and which way is next |
| `src/cat.c`, `src/catbody.c` | The cat: what she has in mind; her bones, and her coat |
| `src/game.c` | You and your fingers |
| `src/ui.c` | Letters, the map |
| `src/plat_phone.c`, `src/plat_mac.c` | Screen, glass and sound of each |
| `shaders/`, `bake/` | Materials; and what is made beforehand on a computer |

- The light map keeps four lights apart (torches, sun, gems, bounced
  sun), so torches can flicker, and the main direction of two of them, so
  carved stone is lit from the right side.
- Walls and floors are scans of real stone and plaster, carved and painted
  with real hieroglyphs by `bake/panels.py`; rough walls are bent by the
  scan's own relief, not only shaded. Flames are a gas simulation. Statues are modelled as
  distance fields in `bake/sculpt.py`.

- The cat (`bake/cat.py`) has real hairs: every point of her skin knows which
  way its hair lies and how long it is. Near by, her skin is drawn up to
  seven times over, each time a little further out along the hair, and only
  where a hair reaches so far. The coat lags behind her bones on small
  springs (`swing()` in `src/catbody.c`), so it wobbles when she walks.
- Her body (`cat_draw()`) is worked out anew for every picture: hips and
  shoulders swing with the steps, the back bends into a turn, a run stretches
  and gathers her, and each piece of the tail has its weight and swings after
  the one before.
- She is never far. Leading, she goes on as long as you come after her, at
  your pace, round corners and from one piece of gold to the next; she waits
  only when you stand still, and comes along when you go another way. A small
  arrow on her button says where she is when she is not before your eyes.
  `pyramid-mac -bot 400` prints how far off and how long out of sight she was;
  with `-led` the machine walks behind her and counts how often she halts.
- There are two packs: `pyramid.pak`, large and seldom made, and `more.pak`
  (`bake/more.py`, seconds) with the cat and other small things.

The A8's GPU:

- Its tiler has room for some 70,000 triangles a frame; beyond, the GPU
  faults and the game is lost. From
  56,000 on the scene leaves out detail (`TRI_FULL`), and past 63,000 it
  leaves out things (`TRI_HARD`). When the cat is in view, 10,000 are kept back
  for her; her coat takes what is left.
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
