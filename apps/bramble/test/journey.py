"""What the replays leave out: a fall, the way kept and taken up again, a new
journey, the end. Run in the phone's MicroPython: test/replay.sh - journey"""
import os
import sys

sys.path[:0] = ["/apps", "/app"]
import fbdev
import gamekit
from bramble import main as M

M.SAVES = ("/tmp/none/x.sav", "/tmp/bramble.sav")
fb = fbdev.FB(None, 750, 1334)


class Kit:
    def __init__(self):
        self.points = {}
        self.touch = gamekit.Touch()
        self.buzz = gamekit.Buzz()
        self.shake = gamekit.Shake()
        self.fx = self.loop = lambda *a: None


def run(g, secs):
    for _ in range(int(secs * 60)):
        g.kit.touch.frame()
        g.step(1 / 60, g.kit.touch)
        g.draw()


def there(g, x, y):
    g.hero.x, g.hero.y = x * 50 + 25, y * 50 + 50
    g.camera(True)


g = M.Game(fb, Kit())
assert g.state == "title" and not g.saved
g.tap(375, 830)
run(g, .2)
assert g.state == "play" and g.music() == "deep1"
b = g.w.beacons[1]
there(g, *b)
run(g, .3)
assert g.lit == 1 and g.score == M.P_BEACON, (g.lit, g.score)
i, (x, y) = 0, g.w.birds[0]
there(g, x, y)
run(g, .2)
assert g.music() == "deep1.up" and g.birds == {0}, (g.birds, g.state, g.hero.x / 50, g.hero.y / 50)
there(g, 21, 18)                        # spikes
run(g, .3)
assert g.state == "fallen" and g.falls == 1, (g.state, g.falls, g.hero.x / 50, g.hero.y / 50)
run(g, 2.5)
assert 50 <= M.P_BEACON + M.P_BIRD - g.score < 600, g.score
assert g.state == "play" and abs(g.hero.x - b[0] * 50 - 25) < 30, (g.state, g.hero.x / 50, g.lit, b)
score = g.score
g.keep()
g.close()
g = M.Game(fb, Kit())                   # another day
assert g.saved and g.score == score and g.birds == {0} and g.lit == 1
g.draw()
fb.save_ppm("/out/bramble/continue.ppm")
g.tap(375, 790)
assert g.state == "play" and g.score == score
there(g, g.w.heart[0], g.w.heart[1])
run(g, .1)
assert g.state == "won"
run(g, 9.2)
assert g.over and g.score > 10000 + score
g.close()
g = M.Game(fb, Kit())
assert not g.saved and g.score == 0
g.saved = {"v": 1}
g.tap(375, 920)
assert g.state == "play" and g.score == 0 and g.lit == 0
print("journey ok")
