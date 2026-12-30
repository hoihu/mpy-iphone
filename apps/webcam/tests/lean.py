# Does lean.py say the right side? Movements made up, with the sensors' noise
# and the gyroscope's error, go through motion.Fusion as on the phone.
#   podman run --rm -v $PWD:/r docker.io/library/alpine:3.22 /r/build/micropython /r/apps/webcam/tests/lean.py
import math
import random
import sys

sys.path[:0] = ["/r/apps/webcam", "/r/system"]
sys.argv[1:] = ["/r/system"]
import lean
import motion

DT = 0.04
bad = 0


def up(roll, back):
    """Up on the phone's axes: turned by roll (90: the right side up), then its
    top leaning back (90: flat on its back)."""
    r, b = math.radians(roll), math.radians(back)
    return math.sin(r) * math.cos(b), math.cos(r) * math.cos(b), math.sin(b)


def play(name, path, want, shake=0.0):
    """path: [(seconds, roll, back)], a straight way from one to the next."""
    global bad
    f, last, said, t = motion.Fusion(), None, [], 0.0
    prev = up(*path[0][1:])
    legs = [(path[0][0], path[0], path[0])] + [(b[0], a, b) for a, b in zip(path, path[1:])]
    for secs, a, b in legs:
        n = max(1, int(secs / DT))
        for i in range(1, n + 1):
            u = up(a[1] + (b[1] - a[1]) * i / n, a[2] + (b[2] - a[2]) * i / n)
            # the turn that takes prev to u, seen from the phone
            w = [(u[1] * prev[2] - u[2] * prev[1]), (u[2] * prev[0] - u[0] * prev[2]), (u[0] * prev[1] - u[1] * prev[0])]
            prev, t = u, t + DT
            g = [v / DT * 180 / math.pi + e + random.uniform(-.3, .3) for v, e in zip(w, (-2.2, .3, 0))]
            m = [v + random.uniform(-shake - .01, shake + .01) for v in u]
            us = int(t * 1e6)
            f.feed([(us,) + tuple(m)], [(us,) + tuple(g)])
            s = lean.side(f.up, last)
            if s != last:
                last = s
                said.append(s)
    ok = said == want
    bad += not ok
    print("ok  " if ok else "BAD ", name, said, "" if ok else "want %s" % want)


random.seed(1)
play("upright", [(3, 0, 0)], ["top"])
play("upright, leaning back 60 degrees", [(3, 0, 60)], ["top"])
play("upright, leaning forward 60 degrees", [(3, 0, -60)], ["top"])
play("each side", [(1, 0, 10), (.5, 90, 10), (1, 90, 10), (.5, 180, 10), (1, 180, 10), (.5, 270, 10), (1, 270, 10), (.5, 360, 10), (1, 360, 10)],
     ["top", "right", "bottom", "left", "top"])
play("landscape to portrait, quickly", [(1, 90, 0), (.2, 0, 0), (1, 0, 0)], ["right", "top"])
play("laid flat keeps its side", [(1, 90, 0), (1, 90, 88), (3, 90, 88)], ["right"])
play("flat from the start says nothing", [(3, 0, 89)], [])
play("a hand that wavers about 45 degrees", [(1, 0, 0)] + [(.4, 45 + 8 * (-1) ** i, 5) for i in range(12)], ["top"])
play("walking", [(6, 0, 20)], ["top"], shake=0.5)
sys.exit(1 if bad else 0)
