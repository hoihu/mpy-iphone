# NEBULA STRIKE's space (game_nebula.py): for each sector a nebula with its
# stars, and the planets and moons that drift past, all made on the phone by
# the viper kernels of vfx.py (clouds, starfield, sphere, rings).
#
#   sky = nebula_sky.Sky()
#   sky.begin(0); sky.finish(); sky.show()    # the first sector, at once
#   sky.begin(1)                              # the next one, meanwhile:
#   sky.work()                                # ... a few rows a frame,
#   sky.show()                                # and when the jump is made
#   sky.step(dt, boost); sky.draw(fb)         # every frame
#
# A nebula is made at half size and doubled; it repeats from bottom to top
# and scrolls for ever. A sector's planets are sprites (black is left out);
# the light comes from the upper left, as it does for the ships.
import math
from array import array

import fbdev
import gamekit
from gamekit import W, H, SINT, mix, uniform

LW, LH = W // 2, H // 2
LIGHT = (-150, -125, 165)       # toward the sun (Q8): x, y (down), z (toward the viewer)


def ramp(stops):
    """A 256-entry palette through colours at positions 0..255: ((at, colour), ...)."""
    pal = array("I", [0] * 256)
    for i in range(len(stops) - 1):
        a, ca = stops[i]
        b, cb = stops[i + 1]
        for k in range(a, b + 1):
            pal[k] = mix(ca, cb, (k - a) / max(1, b - a))
    return pal


def stripes(seed, cols, n=22):
    """A gas giant's bands from pole to pole: n stripes of the colours, blurred a little."""
    stops = []
    for i in range(n + 1):
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        stops.append((i * 255 // n, cols[(seed >> 9) % len(cols)]))
    return ramp(stops)


def ring_bands(seed):
    """How bright a planet's rings are from their inner edge out: 256 bytes, gaps among them."""
    b = bytearray(256)
    v = 150
    for i in range(256):
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        if i % 9 == 0:
            v = 90 + (seed >> 10) % 160
        b[i] = v
    for a, n in ((58, 7), (150, 16), (176, 4), (228, 5)):      # the gaps
        for i in range(a, a + n):
            b[i] = 0
    for i in range(10):
        b[i] = b[i] * i // 10 + 1
        b[255 - i] = b[255 - i] * i // 10 + 1
    return b


EARTH = ((0, 0x061A4A), (104, 0x0A3A7A), (124, 0x1A6A9A), (130, 0xC8B880), (140, 0x3A7A32), (176, 0x2A5A22),
         (206, 0x6A5A3A), (232, 0x8A8478), (255, 0xF4F8FF))
LAVA = ((0, 0x0A0606), (110, 0x241410), (128, 0x3A1A10), (150, 0x1E1210), (255, 0x4A3A34))
ICE = ((0, 0x5A7A9A), (100, 0x8AB0CC), (128, 0xC8E0F0), (160, 0x9AC0DC), (255, 0xF4FAFF))
ROCK = ((0, 0x3A3632), (110, 0x6A645C), (128, 0x8A847A), (150, 0x5A554E), (255, 0xA8A298))
RUST = ((0, 0x4A1E10), (110, 0x8A4A26), (128, 0xB06A3A), (160, 0x7A3A1E), (255, 0xD8A070))

# The sectors: name; the nebula (its colours where the plasma runs low,
# middling, high; the sky's own colour; seed, coarsest cells from top to
# bottom, density threshold, gain, brightness; stars, their brightness);
# and what drifts past. A body: kind (vfx.sphere), radius, palette, axis
# tilt, turn, seed, noise cells a radius, octaves, the kind's own number,
# the air's colour, clouds, x on the screen (of its width), where it starts
# (y), pixels a second, and for a ringed one (inner, outer radius, slant,
# colour); a storm for a gas giant (x, y, radius, colour).
SECTORS = (
    ("VIOLET EXPANSE",
     (((0, 0x2030C0), (90, 0x6A28D8), (128, 0xC040C0), (170, 0xE85A90), (255, 0x40A0E0)),
      0x04030C, 11, 3, 126, 200, 130, 1500, 256),
     ({"kind": 1, "r": 200, "pal": EARTH, "tilt": 0.35, "turn": 0.6, "seed": 77, "cells": 2.2, "octs": 5, "k": 126,
       "air": 0x4A9CFF, "clouds": 138, "x": 0.76, "y": 330, "v": 26},
      {"kind": 3, "r": 46, "pal": ROCK, "tilt": 0.0, "turn": 0.0, "seed": 5, "cells": 2.5, "octs": 4, "k": 0,
       "air": 0, "x": 0.2, "y": -500, "v": 40})),
    ("EMERALD DRIFT",
     (((0, 0x0A50A0), (100, 0x0A9A8A), (128, 0x30C878), (170, 0x9AD848), (255, 0x1880A0)),
      0x02080A, 23, 3, 128, 200, 105, 1700, 256),
     ({"kind": 0, "r": 150, "pal": ((0xD8B48A, 0xB88A5A, 0xE8D0A8, 0x9A6A44, 0xC8A070, 0xF0E0C0), 31), "tilt": -0.38,
       "turn": 0.3, "seed": 9, "cells": 2.6, "octs": 4, "k": 44, "air": 0xD8B080, "x": 0.34, "y": 300, "v": 24,
       "ring": (196, 330, 0.36, 0xE8D4B0), "storm": (40, 46, 34, 0xC85A30)},
      {"kind": 3, "r": 34, "pal": ICE, "tilt": 0.0, "turn": 1.0, "seed": 15, "cells": 2.0, "octs": 4, "k": 0,
       "air": 0x8AC8FF, "x": 0.86, "y": -300, "v": 38})),
    ("CRIMSON VOID",
     (((0, 0xA01818), (90, 0xD84A18), (128, 0xE89A30), (170, 0xB02858), (255, 0x601890)),
      0x0A0204, 37, 3, 124, 200, 120, 1300, 256),
     ({"kind": 2, "r": 180, "pal": LAVA, "tilt": 0.2, "turn": 0.0, "seed": 41, "cells": 3.0, "octs": 5, "k": 30,
       "air": 0xFF5A20, "x": 0.72, "y": 360, "v": 26},
      {"kind": 3, "r": 58, "pal": RUST, "tilt": 0.0, "turn": 2.0, "seed": 3, "cells": 2.4, "octs": 5, "k": 0,
       "air": 0xE08040, "x": 0.16, "y": -640, "v": 36})),
    ("THE SILENT DEEP",
     (((0, 0x103C90), (100, 0x1870B8), (128, 0x48B8D8), (170, 0x3058C0), (255, 0x7040B0)),
      0x02040C, 53, 2, 134, 200, 110, 2300, 256),
     ({"kind": 0, "r": 170, "pal": ((0x3A6AC8, 0x4A8AD8, 0x2A52A8, 0x6AA8E8, 0x3260B8), 7), "tilt": 0.5, "turn": 0.0,
       "seed": 19, "cells": 2.0, "octs": 4, "k": 26, "air": 0x8AC8FF, "x": 0.3, "y": 300, "v": 24,
       "ring": (236, 262, 0.2, 0xB0D0F0)},
      {"kind": 3, "r": 64, "pal": ICE, "tilt": 0.3, "turn": 0.4, "seed": 29, "cells": 2.2, "octs": 5, "k": 0,
       "air": 0xA0D8FF, "x": 0.8, "y": -420, "v": 40})),
)


class Sky:
    def __init__(self):
        self.plain = gamekit.vfx is None        # no viper: a sky without clouds or planets
        self.fb = fbdev.FB(None, W, H)          # the nebula in use
        self.lo = fbdev.FB(None, LW, LH)        # one being made, at half size
        self.bodies = []                        # in use: [sprite, x, y, pixels a second, radius, air]
        self.sector = -1
        self.made = None                        # (sector, bodies) ready to show
        self.job = None                         # what is left to make
        self.scroll = 0.0

    def close(self):
        for b in self.bodies:
            b[0].close()
        if self.made:
            for b in self.made[1]:
                b[0].close()
        self.fb.close()
        self.lo.close()
        self.bodies = []
        self.made = None

    # ------------------------------------------------------------ making it
    def begin(self, sector):
        """Start making a sector's sky; work() does it bit by bit."""
        sector %= len(SECTORS)
        _, neb, bodies = SECTORS[sector]
        # a sky begun before and never shown is dropped
        for b in (self.job[3] if self.job else []) + (self.made[1] if self.made else []):
            b[0].close()
        self.job = self.made = None
        if self.plain:
            self.job = None
            self.made = (sector, [])
            return
        stops, base, seed, cells, thr, gain, bright, stars, dim = neb
        self.neb_prm = array("i", [seed, cells, thr, gain, base, bright])
        self.neb_pal = ramp(stops)
        self.neb_stars = (stars, seed * 7919 + 1, dim)
        steps = [("clouds", y, min(LH, y + 3)) for y in range(0, LH, 3)]
        new = []
        for i, b in enumerate(bodies):
            r = b["r"]
            ring = b.get("ring")
            ext = (ring[1] if ring else r) + 3
            size = 2 * ext
            sp = fbdev.FB(None, size, size)
            sp.fill(0)
            tilt = b["tilt"]
            turn = b["turn"]
            storm = b.get("storm", (0, 0, 0, 0))
            pal = b["pal"]
            pal = stripes(pal[1], pal[0]) if b["kind"] == 0 else ramp(pal)
            prm = array("i", [ext, ext, r, int(math.cos(tilt) * 4096), int(math.sin(tilt) * 4096),
                              int(math.cos(turn) * 4096), int(math.sin(turn) * 4096), LIGHT[0], LIGHT[1], LIGHT[2],
                              b["kind"], b["seed"], int(b["cells"] * 4096 / r), b["octs"], b["k"], b["air"],
                              b.get("clouds", 0), storm[0], storm[1], storm[2], storm[3]])
            rows = 4 if r > 100 else 12
            for y in range(ext - r, ext + r + 1, rows):
                steps.append(("sphere", sp, y, min(ext + r + 1, y + rows), prm, pal))
            if ring:
                rp = array("i", [ext, ext, r, ring[0], ring[1], int(math.cos(tilt) * 4096), int(math.sin(tilt) * 4096),
                                 int(256 / math.sin(ring[2])), LIGHT[0], LIGHT[1], ring[3]])
                bands = ring_bands(b["seed"])
                span = int(ring[1] * (abs(math.sin(tilt)) + math.sin(ring[2]) * abs(math.cos(tilt)))) + 4
                for y in range(max(0, ext - span), min(size, ext + span), 8):
                    steps.append(("rings", sp, y, min(size, y + 8), rp, bands))
            new.append([sp, b["x"] * W, float(b["y"]), b["v"], ext, b["air"], r])
        self.job = [sector, steps, 0, new]

    def work(self, n=1):
        """Make a little more (n steps of about a millisecond). True when all is made."""
        job = self.job
        if job is None:
            return True
        steps = job[1]
        i = job[2]
        vfx = gamekit.vfx
        end = min(len(steps), i + n)
        while i < end:
            s = steps[i]
            if s[0] == "clouds":
                vfx.clouds(self.lo, LW, LH, s[1], s[2], self.neb_prm, self.neb_pal, SINT)
            elif s[0] == "sphere":
                vfx.sphere(s[1], s[1].width, s[2], s[3], s[4], s[5])
            else:
                vfx.rings(s[1], s[1].width, s[2], s[3], s[4], s[5])
            i += 1
        job[2] = i
        if i >= len(steps):
            self.made = (job[0], job[3])
            self.job = None
            return True
        return False

    def finish(self):
        while not self.work(64):
            pass

    def show(self):
        """Switch to the sky that was made (finishing it first, if need be)."""
        self.finish()
        if self.made is None:
            return
        sector, bodies = self.made
        self.made = None
        self.sector = sector
        if self.plain:
            base = SECTORS[sector][1][1]
            self.fb.gradient(0, 0, W, H // 2, base, gamekit.scale(base, 2.5))
            self.fb.gradient(0, H // 2, W, H - H // 2, gamekit.scale(base, 2.5), base)
            return
        vfx = gamekit.vfx
        vfx.grow2(self.lo, LW, LH, self.fb, W)
        n, seed, dim = self.neb_stars
        vfx.starfield(self.fb, W, H, n, seed, dim)
        for b in self.bodies:
            b[0].close()
        self.bodies = bodies
        self.sector = sector

    # ------------------------------------------------------------ every frame
    def step(self, dt, boost=1.0):
        self.scroll = (self.scroll + 24 * boost * dt) % H
        for b in self.bodies:
            b[2] += b[3] * boost * dt
            if b[2] > H + b[4] + 40:
                b[2] = -b[4] - uniform(500, 1400)
                b[1] = uniform(0.12, 0.88) * W

    def draw(self, fb):
        off = int(self.scroll)
        fb.blit(self.fb, 0, off - H)
        fb.blit(self.fb, 0, off)
        for sp, x, y, v, ext, air, r in self.bodies:
            if y < -ext or y > H + ext:
                continue
            if air:
                # the lit side's air, glowing past the rim
                fb.glow(x - r * 0.17, y - r * 0.14, int(r * 0.98), gamekit.scale(air, 0.5), 170)
            fb.blit(sp, int(x) - ext, int(y) - ext, 1)
