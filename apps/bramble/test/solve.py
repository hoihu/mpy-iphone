#!/usr/bin/env python3
"""solve.py [LEVEL ...] [--path FILE]: play BRAMBLE DEEP's map with the game's own
physics, creatures and all, and say which things cannot be reached. Each state
in the search is a real one, got to by touches from the start, so what it
calls reachable is. Levels run side by side, each from its first beacon; the
next level's first beacon counts as one of its things. --back sets out from
every relic and bird instead, and wants a way on from there. --path writes the
touches that led to each thing, for test/replay.py."""
import copy
import heapq
import json
import multiprocessing
import os
import sys
import time
import types

here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("um")
pkg.__path__ = [here]
sys.modules["um"] = pkg
from um import levels as L, play as P  # noqa: E402

T = P.T
ACTS = [(dx, dy, j) for dx in (-1, 0, 1) for dy in (0, -1, 1) for j in (0, 1)]
HOLD = 9        # frames an action lasts


def goals(w, lv):
    lo, hi = lv * L.LH, (lv + 1) * L.LH
    g = {}
    for kind, l in (("gem", w.gems), ("relic", w.relics), ("bird", w.birds), ("beacon", w.beacons)):
        for i, (x, y) in enumerate(l):
            if lo <= y < hi:
                g[kind, i] = (x * T + 25, y * T + 25)
    if lv == L.N - 1:
        g["heart", 0] = (w.heart[0] * T + 25, w.heart[1] * T + 25)
    else:
        n = next(i for i, b in enumerate(w.beacons) if b[1] >= hi)
        g["next", n] = (w.beacons[n][0] * T + 25, w.beacons[n][1] * T + 25)
    return g


def track(f):
    """The box around all the places a creature gets to, Wren's size added."""
    xs, ys = zip(*[P.foe_at(f, k / 20)[:2] for k in range(400)])
    return min(xs) - 90, min(ys) - 60, max(xs) + 90, max(ys) + 150


def search(job, secs, given=None, origin=None):
    lv, start = job         # start: a thing to set out from, to see that one gets on from there
    w = L.World()
    todo = given if given is not None else goals(w, lv)
    lo, hi = lv * L.LH * T, (lv + 1) * L.LH * T
    first = next(b for b in w.beacons if b[1] >= lv * L.LH)
    foes = [(f,) + track(f) for f in w.foes if lo - 600 < f[2] * T < hi + 600]
    if origin is not None:
        first = w.beacons[origin]
    if start:
        l = {"relic": w.relics, "bird": w.birds}[start[0]]
        first = l[start[1]]
        on = [i for i, b in enumerate(w.beacons) if lv * L.LH <= b[1] < (lv + 1) * L.LH]
        todo = {g: v for g, v in todo.items() if g[0] in ("next", "heart") or (g[0] == "beacon" and g[1] == on[-1])}
        some = len(todo)
    hero = P.Wren(w, first[0] * T + 25, first[1] * T + 50)
    hero.near_carts()
    states = [(hero, 0, None, None)]
    seen = set()
    queue = [(0, 0)]        # where the search has been least comes first
    visits = {}
    paths = {}
    end = time.time() + secs
    while queue and todo and time.time() < end and not (start and len(todo) < some):
        _, i = heapq.heappop(queue)
        h0, n0, _, _ = states[i]
        for act in ACTS:
            if act[1] and h0.mode not in (P.SWIMMING, P.ONLADDER, P.FLOATING, P.HANGING) and not any(
                    h0.tile(h0.x, h0.y + d) == L.LADDER for d in (-30, -6, 6)):
                continue
            h = copy.copy(h0)
            h.gone = dict(h0.gone)
            h.used = dict(h0.used)
            n = n0
            dead = False
            for k in range(HOLD):
                n += 1
                h.step(act[0], act[1], act[2], n / 60)
                near = [P.foe_at(f, n / 60) for f, x0, y0, x1, y1 in foes if x0 < h.x < x1 and y0 < h.y < y1]
                h.pricked(n / 60, near)
                if h.hurt(n / 60, near):
                    dead = True
                    break
            if dead or not lo - 500 < h.y < hi + 500:
                continue
            timed = bool(near) or h.lift >= 0 or bool(h.gone) or any(
                min(l[0], l[2]) * T - 260 < h.x < (max(l[0], l[2]) + l[4]) * T + 260
                and min(l[1], l[3]) * T - 260 < h.y < max(l[1], l[3]) * T + 260 for l in w.lifts)
            key = (int(h.x // 25), int(h.y // 25), h.mode, int(h.vx // 150), int(h.vy // 260), h.held, h.rising,
                   h.lift, h.cart, h.carts, h.pod, int(n / 60 - h.since) // 2 if h.pod >= 0 else 0, (n // 30) % 16 if timed else 0)
            if key in seen:
                continue
            seen.add(key)
            j = len(states)
            states.append((h, n, i, act))
            cell = (int(h.x // T), int(h.y // T), h.lift, h.pod, h.cart)
            v = visits[cell] = visits.get(cell, 0) + 1
            heapq.heappush(queue, (v, j))
            for g, (gx, gy) in list(todo.items()):
                if abs(gx - h.x) < 40 and abs(gy - (h.y - 38)) < (80 if g[0] == "heart" else 55):
                    if g[0] in ("beacon", "next") and h.mode not in (P.STAND, P.SWIMMING):
                        continue
                    del todo[g]
                    acts = []
                    q = j
                    while states[q][3] is not None:
                        acts.append(states[q][3])
                        q = states[q][2]
                    paths["%s %d" % g] = acts[::-1]
    return todo, len(states), paths


def solve(job, secs=50):
    lv, start = job
    todo, n, paths = search(job, secs if start else secs // 2)
    if start:
        return job, {} if paths else {"%s %d" % start: "no way on"}, n, paths
    # what is left, from the other beacons that were reached: one comes back there
    paths = {k: [None, v] for k, v in paths.items()}
    for b in [int(k.split()[1]) for k in paths if k.startswith("beacon")]:
        if todo:
            todo, m, more = search(job, secs // 2, todo, b)
            n += m
            for k in more:
                paths[k] = [b, more[k]]
    return job, {("%s %d" % g): (v[0] // T, v[1] // T - lv * L.LH) for g, v in todo.items()}, n, paths


if __name__ == "__main__":
    args = sys.argv[1:]
    out = args[args.index("--path") + 1] if "--path" in args else None
    which = [int(a) - 1 for a in args if a.isdigit()] or list(range(L.N))
    jobs = [(lv, None) for lv in which]
    if "--back" in args:        # from every relic and bird: is there a way on?
        jobs = [(lv, g) for lv in which for g in goals(L.World(), lv) if g[0] in ("relic", "bird")]
    bad = 0
    found = {}
    with multiprocessing.Pool(min(5, os.cpu_count())) as pool:
        for (lv, start), left, n, paths in pool.imap_unordered(solve, jobs):
            print("level %d %-20s %-9s %7d states, %3d reached, out of reach: %s" % (
                lv + 1, L.NAMES[lv][0], "%s %d" % start if start else "", n, len(paths), left or "nothing"), flush=True)
            bad += bool(left)
            found[lv + 1] = paths
    if out:
        json.dump(found, open(out, "w"))
    sys.exit(bool(bad))
