# Bramble Deep

From the wood down through an old mine and what lies under it: eight levels in
one unbroken world of 75 by 320 tiles. The mine's eight canaries flew off into
the dark, and Wren goes after them. The story, the map, the pictures and the
music are this game's own; all of it is made by the code here.

- Left thumb: walk, climb, swim, steer. It works wherever it lands on the left
  half. Right thumb: jump, a swimming stroke, let go of a pod.
- Mine carts start when you walk into them; jumping makes them hop.
- Seed pods carry you up for nine seconds, or until a creature bursts them.
  Round caps throw you.
- After a find the music turns glad for a while.
- No lives and no clock: a fall leads back to the last lantern and costs 10
  points for each tile of the way. The way so far is kept in
  `/data/var/bramble.sav`.
- The arrow between the thumbs points to the level's canary, then to the way down.

| Points | |
|---|---|
| crystal | 100 |
| lantern lit | 250 |
| relic (20) | 1000 |
| canary (8) | 5000 |
| the mountain's heart | 10000, and up to 10000 for being quick |

| File | |
|---|---|
| `levels.py` | the map, level by level |
| `play.py` | how Wren, the carts, the lifts and the creatures move; no graphics |
| `art.py`, `main.py`, `sound.py` | the pictures, the game, the music |

After a change to the map or to how things move:

```sh
python3 test/solve.py --path /tmp/paths.json   # can everything be reached?
python3 test/solve.py --back                   # ... and left again?
test/replay.sh /tmp/paths.json 1,2             # the same touches in the real game
test/replay.sh - journey                       # falling, keeping, the end
```

`solve.py` takes about two minutes for all levels, or numbers for some of
them. A frame takes the phone 7 to 10 ms.
