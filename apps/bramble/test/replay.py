"""Plays the touches that test/solve.py --path found through the real game in
the phone's MicroPython, off-screen: every thing the solver got must be got
here too, and each frame is drawn. Pictures go to /out/bramble. Run it with
test/replay.sh."""
import gc
import json
import sys
import time

sys.path[:0] = ["/apps", "/app"]
import fbdev
import gamekit
from bramble import main as M
from bramble.levels import LH

shots = len(sys.argv) > 3
paths = json.load(open(sys.argv[1]))
only = sys.argv[2].split(",")


class Kit:
    def __init__(self):
        self.points = {}
        self.buzz = gamekit.Buzz()
        self.shake = gamekit.Shake()
        self.fx = lambda *a: None
        self.loop = lambda *a: None


M.load = lambda: None
M.store = lambda s: None
fb = fbdev.FB(None, 750, 1334)
t0 = time.ticks_ms()
g = M.Game(fb, Kit())
print("made in", time.ticks_diff(time.ticks_ms(), t0), "ms; heap", gc.mem_alloc())
g.draw()
fb.save_ppm("/out/bramble/title.ppm")
bad = 0
worst = 0
for lv in only:
    first = next(i for i, b in enumerate(g.w.beacons) if b[1] >= (int(lv) - 1) * LH)
    got = 0
    for name in sorted(paths[lv]):
        frm, acts = paths[lv][name]
        kind, i = name.split()
        i = int(i)
        g.fresh()
        g.state = "play"
        g.n = 0
        g.lit = first if frm is None else frm
        g.begin()
        g.hero.mode = 1
        g.camera(True)
        g.back_to(g.level)
        take = kind in ("relic", "bird", "heart", "next")
        f = 0
        for a in acts:
            for k in range(9):
                if g.state != "play":
                    break
                g.dx, g.dy, g.jump = a
                g.move(*a)
                g.t += 1 / 60
                g.banner = max(0, g.banner - 1 / 60)
                g.floats.tick(1 / 60)
                g.parts.tick(1 / 60)
                g.sparks.tick(1 / 60)
                g.camera()
                g.paint_ahead()
                f += 1
                if take and f % 10 == 0:
                    g.draw()
                if take and shots and f % 330 == 200:
                    g.draw()
                    fb.save_ppm("/out/bramble/L%s-%s%d-%04d.ppm" % (lv, kind, i, f))
        ok = {"gem": g.gems, "relic": g.relics, "bird": g.birds, "beacon": {g.lit}, "next": {g.lit},
              "heart": {0} if g.state == "won" else ()}[kind]
        if i in ok or (kind == "gem" and g.state == "play"):
            got += 1
        else:
            bad += 1
            print("level", lv, name, "missed:", g.state, g.hero.x / 50, g.hero.y / 50 - (int(lv) - 1) * LH)
        if kind == "heart":
            for k in range(200):
                g.wait += 1 / 60
                g.t += 1 / 60
            g.draw()
            fb.save_ppm("/out/bramble/won.ppm")
        elif take and shots:
            g.draw()
            fb.save_ppm("/out/bramble/L%s-%s%d-end.ppm" % (lv, kind, i))
    print("level", lv, got, "of", len(paths[lv]))
sys.exit(bad > 0)
