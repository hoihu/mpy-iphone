# PRISM BREAK: a neon breakout for the arcade page (games.py).
#
# Slide the paddle with your finger, lift it to launch. The paddle is elastic:
# it hangs on a spring from the finger (it lags, overshoots and wobbles) and
# its band dents where the ball lands. Move it as the ball hits and the ball
# takes spin: it curves in the air and kicks off the walls. Sixteen hand-made
# levels (then they loop, faster), each with its own music, its own key and
# its own sound of a brick breaking (LEVELS). A game starts at any level
# reached before: the arrows on the first screen.
#
# Bricks: plain ones, tough ones that crack, steel that never breaks, bombs
# that blow up their neighbours (and chain), rainbow prisms that always drop
# a capsule, gold that bursts into gems to catch, lightning that clears its
# row or its column, phantoms that come and go, bumpers that kick the ball,
# and the key that shatters all the steel. Some levels have a wormhole (in
# at one end, out at the other), in some the bricks march or sway or sink.
# A ball that finds nothing for a while gets help: lightning from above.
#
# Capsules: M multi-ball, W wide paddle, L lasers, F fireball (pierces),
# S slow motion, X shield (a floor of light that saves one ball), B blast
# (the ball's hits explode), 2 double score, + extra life; and two to leave
# alone, dark with a red rim: N a small paddle, R a rush.
import math

import fbdev
from array import array
import gamekit
from gamekit import (W, H, Particles, Sparks, Floaters, SINT, clamp, hsv, mix, rnd, scale,
                     text_center, uniform, neon_text)

NAME = "PRISM BREAK"
TAG = "Neon breakout"
ACCENT = 0xFF2B8A
MUSIC = "prism"      # the first level's track (music.py); the others' are "prism.heart" and so on
SCALE = (0, 2, 4, 7, 9, 12, 14, 16, 19, 21, 24)     # semitones: a major pentatonic, on the level's key
REACHED = NAME + " level"       # the best scores' entry for the furthest level seen

COLS = 10
BW, BH = 64, 30
GAP = 6
LEFT = (W - (COLS * BW + (COLS - 1) * GAP)) // 2
TOP = 236
ROW = BH + 8
WALL_L, WALL_R, WALL_T = 18, W - 18, 150
PAD_Y = 1150
SHIELD_Y = PAD_Y + 58
BALL_R = 12
# the elastic paddle: a spring from the finger (about 6 Hz, a little overshoot),
# and a band on it that dents where the ball lands and rings out
PAD_K, PAD_DAMP = 1500.0, 34.0
BAND_K, BAND_DAMP = 1900.0, 10.0
# spin, in radians a second that the ball's path turns (a curve ball)
SPIN_MAX = 1.3
SPIN_PAD = 0.0011       # per px/s that the paddle slides under the ball
SPIN_DECAY = 0.6        # a second, as the air slows it
SPIN_GRIP = 140.0       # px/s of kick off a wall per radian a second of spin
FLING = 0.22            # of the paddle's speed that it gives the ball
MIN_RISE = 0.36         # the ball never flies flatter than about 21 degrees
AUR_W, AUR_H, AUR_Y = W // 4 + 1, 112, WALL_T    # the aurora's buffer, and where it goes

PAL = {
    "a": 0xFF2B8A, "b": 0xFF7A1A, "c": 0xFFD23F, "d": 0x2BFF88,
    "e": 0x22E1FF, "f": 0x4A6BFF, "g": 0xB04BFF,
}

# The levels: name, the backdrop's hue, its music (music.PRISM_SONGS; None is
# the first loop), that music's key in semitones from D, the sound of its
# bricks, the bricks, and how they move:
#   ("march", step, every, range, drop, most)   sideways a step (pixels) every so
#                                               many seconds, as far as range; at
#                                               each turn down by drop, at most `most`
#   ("sway", range, period, sink, most)         to and fro (seconds a round), and
#                                               sinking (pixels a second)
# The bricks: . nothing, a-g plain, T two hits, U three, S steel, B bomb,
# P prism, G gold, H and V lightning along the row and the column,
# X phantom, O bumper, K key, 1 and 2 the wormhole's ends.
LEVELS = (
    ("SPECTRUM", 0.83, None, 0, "chime", (
        "..........",
        "gggggggggg",
        "ffffffffff",
        "eeeePPeeee",
        "dddddddddd",
        "cccccccccc",
        "bbbbbbbbbb",
        "aaaaaaaaaa",
    ), None),
    ("INVADER", 0.36, "invader", 3, "blip", (
        "....dd....",
        "...dddd...",
        "..dddddd..",
        ".ddBddBdd.",
        ".dddddddd.",
        "...d..d...",
        "..d.dd.d..",
        ".d.d..d.d.",
    ), ("march", 14, 0.55, 56, 12, 144)),
    ("HEART", 0.96, "heart", -2, "musicbox", (
        ".aa....aa.",
        "aaaa..aaaa",
        "aaaaaaaaaa",
        "aaaGPPGaaa",
        ".aaaaaaaa.",
        "..aaaaaa..",
        "...aaaa...",
        "....aa....",
    ), None),
    ("PINBALL", 0.75, "pinball", 5, "vibe", (
        "cccccccccc",
        "bPbbbbbbPb",
        "..........",
        "..O....O..",
        "d...GG...d",
        "dd.O..O.dd",
        "d........d",
        "...eeee...",
        "..O....O..",
    ), None),
    ("FORTRESS", 0.62, "fortress", -3, "chime", (
        "S.S.S.S.S.",
        "TTTTTTTTTT",
        "UgggBBgggU",
        "UfffKffffU",
        "UeeePPeeeU",
        "SSSS..SSSS",
        "dddddddddd",
        "cccccccccc",
    ), None),
    ("STORM", 0.58, "storm", 2, "drop", (
        "..ffff.ff.",
        ".fffffHfff",
        "ffHfffffff",
        ".ff.cc..f.",
        "...cc.....",
        "..cVcc....",
        "....cc....",
        "...cc.....",
        "e..c..e..e",
        ".e...e..e.",
    ), None),
    ("DIAMOND", 0.52, "diamond", -5, "glass", (
        "....PP....",
        "...feef...",
        "..feddef..",
        ".fedccdef.",
        "fedcBBcdef",
        ".fedccdef.",
        "..feddef..",
        "...feef...",
        "....GG....",
        "B........B",
    ), None),
    ("WORMHOLE", 0.70, "wormhole", -4, "vibe", (
        "SSSSSSSSSS",
        "SggggggggS",
        "SfPfKKfPfS",
        "S...2....S",
        "SSSSSSSSSS",
        "..........",
        "ee.eeee.ee",
        "dd.d..d.dd",
        "....1.....",
    ), None),
    ("PHANTOM", 0.45, "phantom", 1, "musicbox", (
        "X.X.X.X.X.",
        ".X.X.X.X.X",
        "gggggggggg",
        "X.X.PP.X.X",
        ".X.X..X.X.",
        "ffffffffff",
        "XXXX..XXXX",
    ), None),
    ("REACTOR", 0.08, "reactor", -1, "marimba", (
        "a.b.c.d.e.",
        ".a.b.c.d.e",
        "f.g.a.b.c.",
        ".f.g.a.b.c",
        "BBBBPBBBBB",
        "TTTTTTTTTT",
        "UUUUUUUUUU",
        "S.S.S.S.S.",
    ), None),
    ("PYRAMID", 0.12, "pyramid", 4, "pluck", (
        "....GG....",
        "...cUUc...",
        "..cTccTc..",
        ".cTcBBcTc.",
        "cTccHHccTc",
        "TTTTTTTTTT",
    ), None),
    ("TIDE", 0.55, "tide", -2, "drop", (
        "..ee..ee..",
        ".eeeeeeee.",
        ".ffffffff.",
        ".fGffffGf.",
        ".eeVeeVee.",
        "..dd..dd..",
        "...d..d...",
    ), ("sway", 58, 7.0, 0, 0)),
    ("SMILEY", 0.15, "smiley", 0, "chime", (
        "..cccccc..",
        ".cccccccc.",
        "ccBccccBcc",
        "cccccccccc",
        "cTccccccTc",
        "ccTTTTTTcc",
        ".cccccccc.",
        "..cccccc..",
    ), None),
    ("FUSE", 0.02, "fuse", 5, "marimba", (
        "BBBBBBBBBg",
        "ggggggggBg",
        "gBBBBBBBBg",
        "gBffffffff",
        "gBBBBBBBBf",
        "ffffffffBf",
        "fBBBBBBBBf",
        "fPeeeeeePe",
        "SSSS.SSSS.",
    ), None),
    ("VAULT", 0.78, "vault", -6, "glass", (
        "SSSSSSSSSS",
        "SGGGGGGGGS",
        "SGGPGGPGGS",
        "SSSSSSSSSS",
        "....KK....",
        "UUUU..UUUU",
        "TTTTTTTTTT",
        "cccccccccc",
    ), None),
    ("PRISM CORE", 0.88, "core", -3, "chime", (
        "....PP....",
        "...gPPg...",
        "..gfGGfg..",
        ".gfeBBefg.",
        "gfedHHdefg",
        "X.X.XX.X.X",
        "O..TTTT..O",
        "..........",
        "..UU..UU..",
    ), ("sway", 0, 1.0, 4, 110)),
)

# How loud each brick sound is played: they differ in how they carry
VOICE = {"chime": 0.5, "glass": 0.5, "marimba": 0.55, "pluck": 0.7, "vibe": 0.4, "musicbox": 0.45,
         "blip": 0.3, "drop": 0.4}

# The capsules: colour, what the screen says, seconds it lasts (0: not timed)
CAPS = {
    "M": (0x22E1FF, "MULTI", 0),
    "W": (0x2BFF88, "WIDE", 12),
    "L": (0xFF2B5A, "LASER", 12),
    "F": (0xFF7A1A, "FIRE", 12),
    "S": (0xB04BFF, "SLOW", 9),
    "+": (0xFFD23F, "1UP", 0),
    "X": (0x7CF7FF, "SHIELD", 0),
    "B": (0xFF5030, "BLAST", 8),
    "2": (0xFFE27A, "x2", 20),
    "N": (0xFF2040, "SMALL", 10),
    "R": (0xFF2040, "RUSH", 8),
}
GOOD = "MMMWWWLLFFSSXXBB22+"    # what falls, as often as it is in here
BAD = "NR"
# The jingle of a capsule caught is a chord going up: moved by these semitones
# it is still one of the key's
JINGLE = {"M": 0, "W": -5, "L": 5, "F": 7, "S": -7, "X": 12, "B": -12, "2": 12}
MARCH = (0, -3, -5, -8)         # the marching bricks' four steps, down the scale

_bg = [None, None]              # the backdrop's buffer, and the hue it shows
_sprites = {}
_last = [None]                  # the level the last game ended in: the next one offers it


def background(hue):
    """The level's backdrop: tinted gradient, soft lights and a lattice."""
    fb = _bg[0]
    if fb is None:
        fb = _bg[0] = fbdev.FB(None, W, H)
    elif _bg[1] == hue:
        return fb
    _bg[1] = hue
    top = hsv(hue, 0.7, 0.09)
    mid = hsv(hue + 0.08, 0.75, 0.16)
    fb.gradient(0, 0, W, H // 2, top, mid)
    fb.gradient(0, H // 2, W, H - H // 2, mid, hsv(hue, 0.6, 0.05))
    fb.glow(80, 240, 420, hsv(hue, 0.8, 0.28), 120)
    fb.glow(W - 60, H - 360, 460, hsv(hue + 0.5, 0.8, 0.22), 120)
    fb.glow(W // 2, H // 2, 300, hsv(hue + 0.1, 0.8, 0.18), 90)
    lat = hsv(hue, 0.5, 0.16)
    for i in range(-H, W + H, 90):
        fb.line(i, 0, i + H, H, lat, 1)
        fb.line(i, H, i + H, 0, lat, 1)
    # the floor under the paddle line, where the neon grid runs
    fb.gradient(0, PAD_Y + 40, W, H - PAD_Y - 40, hsv(hue, 0.7, 0.07), 0x020106)
    return fb


def brick_sprite(color, kind, hp):
    """A glossy brick, pre-rendered once per look."""
    key = (color, kind, hp)
    s = _sprites.get(key)
    if s is not None:
        return s
    s = fbdev.FB(None, BW, BH)
    if kind == "S":
        s.gradient(0, 0, BW, BH, 0xE4E8F4, 0x5A6274)
        s.line(10, BH, 26, 0, 0xFFFFFF, 6, 120)
        s.line(30, BH, 46, 0, 0xFFFFFF, 3, 90)
        s.frame(0, 0, BW, BH, 0x2A3040, 2)
        for x in (6, BW - 7):
            for y in (6, BH - 7):
                s.disc(x, y, 2.5, 0x2A3040)
    elif kind == "O":
        # a bumper: a pill, drawn without its black corners
        s.rrect(0, 0, BW, BH, 15, 0xFF2B8A)
        s.rrect(3, 3, BW - 6, BH - 6, 12, 0x3A0A2A)
        s.rrect(9, 8, BW - 18, BH - 16, 7, 0xFF8AC0)
        s.rrect(13, 10, BW - 26, 4, 2, 0xFFE0F0)
    elif kind in "HV":
        s.gradient(0, 0, BW, BH, 0x22357A, 0x0A1030)
        s.frame(0, 0, BW, BH, 0x6AA0FF, 2)
        pts = ((8, 15), (22, 8), (30, 20), (42, 9), (56, 16)) if kind == "H" else ((34, 3), (27, 12), (37, 16), (30, 27))
        for i in range(len(pts) - 1):
            s.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], 0xFFE85A, 3)
    elif kind == "K":
        s.gradient(0, 0, BW, BH, 0x8A6A20, 0x3A2A08)
        s.frame(0, 0, BW, BH, 0xFFD23F, 2)
        s.disc(BW // 2, 11, 6, 0xFFD23F)
        s.rect(BW // 2 - 2, 12, 5, 13, 0xFFD23F)
    elif kind == "G":
        s.gradient(0, 0, BW, BH, 0xFFE9A0, 0xC8901A)
        s.blend(3, 3, BW - 6, BH * 2 // 5, 0xFFFFFF, 60)
        s.frame(0, 0, BW, BH, 0x6A4A08, 2)
        s.quad(BW // 2, 5, BW // 2 + 10, 15, BW // 2, 25, BW // 2 - 10, 15, 0xFFFFFF, 230)
        s.quad(BW // 2, 9, BW // 2 + 6, 15, BW // 2, 21, BW // 2 - 6, 15, 0x7CF7FF, 255)
    elif kind == "X":
        s.gradient(0, 0, BW, BH, 0xD8F6FF, 0x6A9AC8)
        s.blend(3, 3, BW - 6, BH * 2 // 5, 0xFFFFFF, 70)
        s.frame(0, 0, BW, BH, 0xFFFFFF, 2)
    else:
        top = mix(color, 0xFFFFFF, 0.18)
        bot = scale(color, 0.6)
        if kind in "TU":
            top = scale(color, 0.7)
            bot = scale(color, 0.32)
        s.gradient(0, 0, BW, BH, top, bot)
        s.blend(3, 3, BW - 6, BH * 2 // 5, 0xFFFFFF, 38)
        s.rect(4, 3, BW - 8, 2, mix(color, 0xFFFFFF, 0.75))
        s.frame(0, 0, BW, BH, scale(color, 0.22), 2)
        s.frame(2, 2, BW - 4, BH - 4, mix(color, 0xFFFFFF, 0.1), 1)
        if kind in "TU":
            s.frame(4, 4, BW - 8, BH - 8, mix(color, 0xFFFFFF, 0.3), 2)
            dmg = (3 if kind == "U" else 2) - hp
            if dmg >= 1:
                s.line(12, 3, 24, 16, 0x080810, 2)
                s.line(24, 16, 20, 27, 0x080810, 2)
                s.line(24, 16, 40, 12, 0x080810, 2)
            if dmg >= 2:
                s.line(44, 3, 52, 18, 0x080810, 2)
                s.line(52, 18, 46, 27, 0x080810, 2)
        if kind == "B":
            s.gradient(0, 0, BW, BH, 0x501020, 0x200408)
            s.frame(0, 0, BW, BH, 0xFF3040, 2)
            for i in range(-BH, BW, 12):
                s.line(i, BH, i + BH, 0, 0x7A1A20, 3)
            s.glow(BW // 2, BH // 2, 20, 0xFF3020, 200)
            s.disc(BW // 2, BH // 2, 6, 0xFFD0A0)
    _sprites[key] = s
    return s


class Game:
    def __init__(self, fb, kit):
        self.fb = fb
        self.kit = kit
        self.reset()

    def reset(self):
        self.best = getattr(self.kit, "best", None)
        # a game may start at any level that was reached before
        seen = self.best.get(REACHED) if self.best else 0
        self.reached = clamp(seen - 1, 0, len(LEVELS) - 1)
        # ... offered: the one the last game ended in, or the furthest so far
        self.level = self.reached if _last[0] is None else min(_last[0], self.reached)
        self.pick = self.reached > 0
        self.loop = 0
        self.score = 0
        self.lives = 3
        self.over = False
        self.t = 0.0
        self.parts = Particles(520)
        self.parts.gravity = 1300
        self.parts.drag = 0.9
        self.sparks = Sparks(600)
        self.sparks.gravity = 1300
        self.sparks.drag = 1.0
        # the aurora behind the bricks: viper paints it at a quarter of the
        # resolution (vfx.aurora), every other frame, and it is scaled up
        # and added onto the backdrop
        self.aur = fbdev.FB(None, AUR_W, AUR_H) if gamekit.vfx else None
        self.aur_pal = array("I", [0] * 64)
        self.frame = 0
        self.text = Floaters()
        self.pad_x = W / 2
        self.pad_to = W / 2   # where the finger pulls it
        self.pad_v = 0.0
        self.pad_w = 170.0
        self.powers = {}      # name -> seconds left
        self.shield = False
        self.start_level()

    def music(self):
        """The track the arcade plays: the level's."""
        return self.track

    @staticmethod
    def track_of(level):
        song = LEVELS[level % len(LEVELS)][2]
        return "prism." + song if song else MUSIC

    def start_level(self):
        n = len(LEVELS)
        name, hue, _, key, voice, rows, motion = LEVELS[self.level % n]
        _last[0] = self.level % n
        if self.best and not self.loop:
            self.best.submit(REACHED, self.level + 1)
        self.level_name = name
        self.track = self.track_of(self.level)
        self.key = key
        self.voice = voice
        self.motion = motion
        self.bg = background(hue)
        self.hue = hue
        c0 = hsv(hue, 0.85, 0.45)
        c1 = hsv(hue + 0.14, 0.55, 0.8)
        for i in range(64):
            f = i / 63.0
            self.aur_pal[i] = mix(0, c0, f * 2) if f < 0.5 else mix(c0, c1, (f - 0.5) * 2)
        self.bokeh = [[uniform(0, W), uniform(WALL_T, PAD_Y), uniform(12, 34), uniform(18, 60), rnd()]
                      for _ in range(16)]
        self.floor_pulse = 0.0
        # a brick: [kind, colour, hits left, a time or a phase of its own, solid]
        self.grid = []
        self.left = 0
        self.phantoms = []
        self.portals = [None, None]
        for r, line in enumerate(rows):
            row = []
            for c, ch in enumerate(line):
                b = None
                if ch in PAL:
                    b = ["n", PAL[ch], 1, 0.0, True]
                elif ch == "T":
                    b = ["T", hsv(r / 9.0, 0.7, 1.0), 2, 0.0, True]
                elif ch == "U":
                    b = ["U", hsv(r / 9.0 + 0.5, 0.7, 1.0), 3, 0.0, True]
                elif ch == "X":
                    b = ["X", 0xD8F6FF, 1, (r * 3 + c) * 0.9, True]
                    self.phantoms.append(b)
                elif ch in "12":
                    self.portals[int(ch) - 1] = (r, c)
                elif ch != ".":
                    b = [ch, {"S": 0xC0C8D8, "B": 0xFF3040, "G": 0xFFD23F, "K": 0xFFD23F, "O": 0xFF2B8A,
                              "H": 0x6AA0FF, "V": 0x6AA0FF}.get(ch, 0xFFFFFF), 1, 0.0, True]
                row.append(b)
                if b is not None and b[0] not in "SO":
                    self.left += 1
            self.grid.append(row)
        if self.portals[0] is None or self.portals[1] is None:
            self.portals = None
        self.ox = self.oy = 0.0   # how far the bricks have moved
        self.gx, self.gy = LEFT, TOP
        self.mt = 0.0
        self.mdir = 1
        self.msteps = 0
        self.balls = []
        self.caps = []
        self.lasers = []
        self.gems = []        # [x, y, vx, vy, phase]
        self.gem_run = 0      # gems caught in a row, and how long that still counts
        self.gem_t = 0.0
        self.blasts = []      # [time, row, col]
        self.zaps = []        # the same for lightning
        self.bolts = []       # lightning to see: [until, kind, row or col or x, row, col]
        self.combo = 0
        self.stall = 0.0      # seconds since a brick went
        self.clean = True     # no ball lost in this level
        self.held = True      # ball rides the paddle until a tap
        self.banner = 2.0
        self.clear_t = 0.0
        self.laser_cd = 0.0
        self.top_flash = 0.0
        self.flash_x = W / 2
        self.dent = 0.0       # the band's dent, px down, where the ball last landed
        self.dent_v = 0.0
        self.dent_x = 0.0
        self.boom_t = -1.0
        self.powers = {}
        self.new_ball()

    def speed(self):
        s = 700 * (1 + 0.02 * (self.level % len(LEVELS)) + 0.15 * self.loop)
        if "S" in self.powers:
            s *= 0.62
        if "R" in self.powers:
            s *= 1.3
        return min(s, 1150)

    def new_ball(self):
        # a ball: x, y, vx, vy, its trail, spin (rad/s the path turns), the spin's angle
        # (drawn), a bumper's kick, seconds until a wormhole takes it again
        self.balls = [[self.pad_x, PAD_Y - BALL_R - 2, 0.0, 0.0, [], 0.0, 0.0, 0.0, 0.0]]
        self.held = True

    def gain(self, pts):
        """Points made: twice as many under the x2 capsule."""
        if "2" in self.powers:
            pts *= 2
        self.score += pts
        return pts

    def centre(self, r, c):
        return self.gx + c * (BW + GAP) + BW / 2, self.gy + r * ROW + BH / 2

    # ---------------------------------------------------------------- update
    def step(self, dt, touch):
        self.rung = 0           # bricks that rang this frame
        self.t += dt
        self.parts.tick(dt)
        self.sparks.tick(dt)
        self.text.tick(dt)
        self.banner = max(0.0, self.banner - dt)
        self.top_flash = max(0.0, self.top_flash - dt * 4)
        self.floor_pulse = max(0.0, self.floor_pulse - dt * 2.5)
        for b in self.bokeh:
            b[1] -= b[3] * dt
            b[0] += math.sin(self.t * 0.7 + b[4] * 6) * 8 * dt
            if b[1] < WALL_T - 40:
                b[1] = PAD_Y + 20
                b[0] = uniform(0, W)
        for k in list(self.powers):
            self.powers[k] -= dt
            if self.powers[k] <= 0:
                del self.powers[k]
        want_w = 260.0 if "W" in self.powers else 110.0 if "N" in self.powers else 170.0
        self.pad_w += (want_w - self.pad_w) * min(1.0, dt * 8)

        lo, hi = WALL_L + self.pad_w / 2, WALL_R - self.pad_w / 2
        if touch.down:
            self.pad_to = touch.x
        self.pad_to = clamp(self.pad_to, lo, hi)
        self.spring(dt, lo, hi)
        if self.held:
            b = self.balls[0]
            b[0] = self.pad_x + 18
            b[1] = PAD_Y - BALL_R - 2
            if touch.released:
                if self.pick and 740 <= touch.y <= 960 and not 200 <= touch.x <= 550:
                    # an arrow of the first screen: another level to start at
                    lv = clamp(self.level + (1 if touch.x > 550 else -1), 0, self.reached)
                    if lv != self.level:
                        self.level = lv
                        self.start_level()
                        self.kit.buzz.pulse(12, 0.5)
                        self.kit.fx("bip", 0.4)
                    return
                self.pick = False
                self.held = False
                sp = self.speed()
                b[2], b[3] = sp * 0.34, -sp * 0.94
                # a flick as you let go sends it off spinning
                b[5] = clamp(-SPIN_PAD * self.pad_v, -SPIN_MAX, SPIN_MAX)
                self.kit.buzz.pulse(15, 0.5)
                self.kit.fx("wall", 0.4, self.key + 5)

        if self.clear_t > 0:
            self.clear_t -= dt
            if self.clear_t < 1.1:
                self.track = self.track_of(self.level + 1)      # its music comes up meanwhile
            if self.clear_t <= 0:
                self.level += 1
                if self.level % len(LEVELS) == 0:
                    self.loop += 1
                self.start_level()
            return

        self.move_bricks(dt)

        # chained bomb blasts, and lightning on its way
        due = [q for q in self.blasts if q[0] <= self.t]
        if due:
            self.blasts = [q for q in self.blasts if q[0] > self.t]
            for _, r, c in due:
                self.explode(r, c)
        due = [q for q in self.zaps if q[0] <= self.t]
        if due:
            self.zaps = [q for q in self.zaps if q[0] > self.t]
            for _, r, c in due:
                nb = self.grid[r][c]
                if nb is not None and nb[0] not in "SO":
                    self.destroy(r, c)
        if self.bolts and self.bolts[0][0] <= self.t:
            self.bolts = [q for q in self.bolts if q[0] > self.t]

        # lasers
        if "L" in self.powers:
            self.laser_cd -= dt
            if self.laser_cd <= 0:
                self.laser_cd = 0.22
                self.kit.fx("pip", 0.12)
                for dx in (-self.pad_w / 2 + 14, self.pad_w / 2 - 14):
                    self.lasers.append([self.pad_x + dx, PAD_Y - 10])
        keep = []
        for l in self.lasers:
            l[1] -= 1600 * dt
            r, c = self.cell(l[0], l[1])
            if r is not None:
                nb = self.grid[r][c]
                if nb is not None and nb[4]:
                    self.hit(r, c, l[0], l[1])
                    continue
            if l[1] > WALL_T:
                keep.append(l)
        self.lasers = keep

        if not self.held:
            fire = "F" in self.powers
            sp = self.speed()
            for b in self.balls:
                if b[7] > 0:
                    b[7] = max(0.0, b[7] - dt * 0.8)
                if b[8] > 0:
                    b[8] -= dt
                s = sp * (1 + b[7])
                v = math.sqrt(b[2] * b[2] + b[3] * b[3]) or 1.0
                b[2] *= s / v
                b[3] *= s / v
                w = b[5]
                if w:
                    # the spin bends the path, and the air slowly takes it
                    ca, sa = math.cos(w * dt), math.sin(w * dt)
                    b[2], b[3] = b[2] * ca - b[3] * sa, b[2] * sa + b[3] * ca
                    b[5] = w * math.exp(-SPIN_DECAY * dt)
                    b[6] += w * 14 * dt
                self.keep_rising(b)
                n = int(s * dt / 7) + 1
                for _ in range(n):
                    self.move(b, dt / n, fire)
                b[4].append((b[0], b[1]))
                if len(b[4]) > 9:
                    b[4].pop(0)
            lost = [b for b in self.balls if b[1] > H + 40]
            if lost:
                self.balls = [b for b in self.balls if b[1] <= H + 40]
                if not self.balls:
                    self.lose_life()
            # nothing broken for a while (the last brick out of reach, the
            # ball in a rut): lightning from above takes one
            self.stall += dt
            if self.stall > 14 and self.left > 0:
                self.stall = 9.0
                self.strike()

        # capsules
        keep = []
        hw = self.pad_w / 2
        for c in self.caps:
            c[1] += 330 * dt
            c[3] += dt
            if PAD_Y - 20 < c[1] < PAD_Y + 30 and abs(c[0] - self.pad_x) < hw + 30:
                self.catch(c[2])
                continue
            if c[1] < H + 40:
                keep.append(c)
        self.caps = keep

        # gems: they hop out of their brick and fall
        if self.gem_t > 0:
            self.gem_t -= dt
            if self.gem_t <= 0:
                self.gem_run = 0
        if self.gems:
            keep = []
            for g in self.gems:
                g[3] += 900 * dt
                g[0] += g[2] * dt
                g[1] += g[3] * dt
                if g[0] < WALL_L + 10 or g[0] > WALL_R - 10:
                    g[0] = clamp(g[0], WALL_L + 10, WALL_R - 10)
                    g[2] = -g[2]
                if g[3] > 0 and PAD_Y - 16 < g[1] < PAD_Y + 34 and abs(g[0] - self.pad_x) < hw + 16:
                    pts = self.gain(200 * (1 + self.loop))
                    self.text.add(g[0], PAD_Y - 50, str(pts), 0xFFE27A, 2, 0.6)
                    self.parts.burst(g[0], PAD_Y, 0xFFE27A, 5, 240, 0.35, 3, 1, 2.4, -1.5708)
                    self.kit.fx("coin", 0.4, self.key + SCALE[min(self.gem_run, 7)])
                    self.kit.buzz.pulse(8, 0.4)
                    self.gem_run += 1
                    self.gem_t = 1.5
                    continue
                if g[1] < H + 30:
                    keep.append(g)
            self.gems = keep

    def spring(self, dt, lo, hi):
        """The paddle on its spring from the finger, and the band's dent."""
        n = 4                   # small steps: a stiff spring and a long frame
        h = dt / n
        for _ in range(n):
            self.pad_v += (PAD_K * (self.pad_to - self.pad_x) - PAD_DAMP * self.pad_v) * h
            self.pad_x += self.pad_v * h
            self.dent_v -= (BAND_K * self.dent + BAND_DAMP * self.dent_v) * h
            self.dent += self.dent_v * h
        if self.pad_x < lo:
            self.pad_x = lo
            self.pad_v = abs(self.pad_v) * 0.3
        elif self.pad_x > hi:
            self.pad_x = hi
            self.pad_v = -abs(self.pad_v) * 0.3
        if abs(self.dent) < 0.3 and abs(self.dent_v) < 15:
            self.dent = self.dent_v = 0.0

    def keep_rising(self, b):
        """No ball flies (nearly) flat: it would cross the screen for ever."""
        sp = math.sqrt(b[2] * b[2] + b[3] * b[3]) or 1.0
        m = sp * MIN_RISE
        if abs(b[3]) < m:
            b[3] = m if b[3] > 0 else -m
            b[2] = math.sqrt(sp * sp - m * m) * (1 if b[2] >= 0 else -1)
            b[5] *= 0.5         # and the spin that turned it so gives up

    def grip(self, b, rx, ry, k=1.0):
        """A spinning ball that strikes a surface (towards rx, ry from its
        centre) grips it: it kicks off sideways along it, and loses spin."""
        s = b[5]
        if s:
            g = SPIN_GRIP * s * k
            b[2] += g * ry
            b[3] -= g * rx
            b[5] = s * (1 - 0.45 * k)
            self.keep_rising(b)

    def move_bricks(self, dt):
        """Marching, swaying, sinking bricks; phantoms coming and going."""
        if self.phantoms:
            ph = self.t * 1.2566        # five seconds a round, solid for two thirds of it
            for b in self.phantoms:
                b[4] = math.sin(ph + b[3]) > -0.45
        m = self.motion
        if m is None or self.held:
            return
        self.mt += dt
        if m[0] == "march":
            if self.mt >= m[2]:
                self.mt -= m[2]
                nx = self.ox + self.mdir * m[1]
                if abs(nx) > m[3]:
                    self.mdir = -self.mdir
                    self.oy = min(m[5], self.oy + m[4])
                else:
                    self.ox = nx
                self.kit.fx("blip", 0.16, self.key - 12 + MARCH[self.msteps % 4])
                self.msteps += 1
        else:
            self.ox = m[1] * math.sin(self.mt * 6.2832 / m[2])
            self.oy = min(m[4], self.oy + m[3] * dt)
        self.gx = LEFT + int(self.ox)
        self.gy = TOP + int(self.oy)

    def move(self, b, dt, fire):
        r = BALL_R
        # x axis
        b[0] += b[2] * dt
        if b[0] < WALL_L + r:
            b[0] = WALL_L + r
            b[2] = abs(b[2])
            self.grip(b, -1, 0)
            self.kit.fx("wall", 0.25, self.key)
        elif b[0] > WALL_R - r:
            b[0] = WALL_R - r
            b[2] = -abs(b[2])
            self.grip(b, 1, 0)
            self.kit.fx("wall", 0.25, self.key)
        hit = self.overlap(b[0], b[1])
        if hit is not None:
            rr, cc = hit
            if not fire or self.grid[rr][cc][0] in "SO":
                b[0] -= b[2] * dt
                b[2] = -b[2]
                self.grip(b, -1 if b[2] > 0 else 1, 0, 0.6)
            self.hit(rr, cc, b[0], b[1], fire, b)
        # y axis
        b[1] += b[3] * dt
        if b[1] < WALL_T + r:
            b[1] = WALL_T + r
            b[3] = abs(b[3])
            self.grip(b, 0, -1)
            self.top_flash = 1.0
            self.flash_x = b[0]
            self.kit.fx("wall", 0.25, self.key + 2)
        hit = self.overlap(b[0], b[1])
        if hit is not None:
            rr, cc = hit
            if not fire or self.grid[rr][cc][0] in "SO":
                b[1] -= b[3] * dt
                b[3] = -b[3]
                self.grip(b, 0, -1 if b[3] > 0 else 1, 0.6)
            self.hit(rr, cc, b[0], b[1], fire, b)
        # the wormhole: in at one end, out at the other, as it flew
        if self.portals is not None and b[8] <= 0:
            for i in (0, 1):
                px, py = self.centre(*self.portals[i])
                if abs(b[0] - px) < 26 and abs(b[1] - py) < 22:
                    qx, qy = self.centre(*self.portals[1 - i])
                    b[0], b[1] = qx, qy
                    b[8] = 0.5
                    del b[4][:]
                    col = hsv(self.hue + 0.5, 0.6, 1.0)
                    self.parts.ring(px, py, col, 80, 0.35, 5)
                    self.parts.ring(qx, qy, col, 110, 0.45, 6)
                    self.sparks.burst(qx, qy, col, 40, 420, 0.5)
                    self.kit.buzz.pulse(18, 0.6)
                    self.kit.fx("portal", 0.45, self.key)
                    break
        # paddle
        hw = self.pad_w / 2
        if b[3] > 0 and PAD_Y - r <= b[1] <= PAD_Y + 14 and abs(b[0] - self.pad_x) <= hw + r:
            rel = clamp((b[0] - self.pad_x) / hw, -1.0, 1.0)
            ang = rel * 1.05
            sp = math.sqrt(b[2] * b[2] + b[3] * b[3])
            vx_in, vy_in = b[2], b[3]
            pv = self.pad_v
            # where it lands aims it; a paddle on the move flings it along
            b[2] = math.sin(ang) * sp + clamp(FLING * pv, -350.0, 350.0)
            b[3] = -math.cos(ang) * sp
            # the spin it brings grips the paddle, then the paddle sliding
            # under it (or it sliding over the paddle) spins it anew
            self.grip(b, 0, 1)
            spin = b[5] * 0.3 + SPIN_PAD * (0.5 * vx_in - pv)
            b[5] = clamp(spin, -SPIN_MAX, SPIN_MAX)
            v = math.sqrt(b[2] * b[2] + b[3] * b[3]) or 1.0
            b[2] *= sp / v
            b[3] *= sp / v
            self.keep_rising(b)
            b[1] = PAD_Y - r
            # the band gives under it, and rings
            self.dent_x = b[0] - self.pad_x
            self.dent_v += vy_in * 0.9
            if abs(b[5]) > 0.75:
                self.text.add(b[0], PAD_Y - 60, "CURVE", 0x22E1FF, 2, 0.6)
            if self.combo >= 4:
                self.text.add(self.pad_x, PAD_Y - 70, "COMBO x%d" % self.combo, 0xFFD23F, 3)
                if self.combo >= 8:
                    self.kit.fx("gems", 0.35, self.key)
            self.combo = 0
            self.parts.burst(b[0], PAD_Y, 0x22E1FF, 8, 260, 0.35, 3, 0, 1.6, -1.5708)
            self.floor_pulse = 1.0
            self.kit.buzz.pulse(10, 0.4)
            self.kit.fx("pad", 0.6, self.key)
        elif self.shield and b[3] > 0 and b[1] >= SHIELD_Y - r:
            # the floor of light: it saves this ball and is gone
            self.shield = False
            b[1] = SHIELD_Y - r
            b[3] = -abs(b[3])
            col = CAPS["X"][0]
            self.parts.ring(b[0], SHIELD_Y, col, 220, 0.5, 8)
            self.sparks.burst(b[0], SHIELD_Y, col, 120, 700, 0.8, 3.0, -1.5708)
            self.text.add(b[0], SHIELD_Y - 80, "SAVED", col, 3, 1.0)
            self.floor_pulse = 1.0
            self.kit.shake.kick(8)
            self.kit.buzz.pulse(50, 0.9)
            self.kit.fx("shield", 0.6, self.key)

    def cell(self, x, y):
        c = int((x - self.gx) // (BW + GAP))
        r = int((y - self.gy) // ROW)
        if 0 <= r < len(self.grid) and 0 <= c < COLS:
            cx = self.gx + c * (BW + GAP)
            cy = self.gy + r * ROW
            if cx <= x <= cx + BW and cy <= y <= cy + BH:
                return r, c
        return None, None

    def overlap(self, x, y):
        r = BALL_R - 2
        g = self.grid
        gx, gy = self.gx, self.gy
        c0 = int((x - r - gx) // (BW + GAP))
        c1 = int((x + r - gx) // (BW + GAP))
        r0 = int((y - r - gy) // ROW)
        r1 = int((y + r - gy) // ROW)
        for rr in range(max(0, r0), min(len(g), r1 + 1)):
            row = g[rr]
            by = gy + rr * ROW
            if y + r < by or y - r > by + BH:
                continue
            for cc in range(max(0, c0), min(COLS, c1 + 1)):
                b = row[cc]
                if b is None or not b[4]:
                    continue
                bx = gx + cc * (BW + GAP)
                if x + r >= bx and x - r <= bx + BW:
                    return rr, cc
        return None

    def hit(self, r, c, x, y, fire=False, ball=None):
        b = self.grid[r][c]
        if b is None:
            return
        cx, cy = self.centre(r, c)
        k = b[0]
        if k == "S":
            if b[3] < self.t:           # not over and over, from a ball caught between steel
                b[3] = self.t + 0.08
                self.parts.burst(x, y, 0xFFFFFF, 6, 300, 0.25, 2, 0)
                self.kit.buzz.pulse(8, 0.3)
                self.kit.fx("tink", 0.35, uniform(-1, 1))
            return
        if k == "O":
            # a bumper: the ball leaves it faster than it came
            if ball is None:
                return                  # a laser: nothing to kick
            ball[7] = 0.45
            if b[3] < self.t - 0.05:
                self.gain(20)
                self.parts.ring(cx, cy, 0xFF8AC0, 70, 0.3, 4)
                self.sparks.burst(cx, cy, 0xFFB0D8, 24, 420, 0.4)
                self.kit.buzz.pulse(14, 0.6)
                self.kit.fx("bumper", 0.45, self.key + SCALE[(r + c) % 5])
            b[3] = self.t + 0.25
            return
        if ball is not None and "B" in self.powers:
            self.blasts.append([self.t + 0.05, r, c])       # the blast capsule: every hit explodes
        b[2] -= 3 if fire else 1
        if b[2] > 0:
            self.parts.burst(cx, cy, b[1], 6, 220, 0.4, 7, 2)
            self.gain(10)
            self.kit.fx("crack", 0.35, 3 - 3 * b[2])
            return
        self.destroy(r, c)

    def destroy(self, r, c):
        b = self.grid[r][c]
        if b is None:
            return
        self.grid[r][c] = None
        self.left -= 1
        self.combo += 1
        self.stall = 0.0
        cx, cy = self.centre(r, c)
        k = b[0]
        col = b[1] if k != "P" else hsv(self.t * 0.5)
        pts = self.gain((50 + 25 * min(self.combo, 12)) * (1 + self.loop))
        p = self.parts
        p.burst(cx, cy, col, 9, 420, 1.1, 9, 2)
        self.sparks.burst(cx, cy, mix(col, 0xFFFFFF, 0.5), 45, 560, 0.6)
        p.add(cx, cy, 0, 0, 0.3, col, 60, 3)
        p.ring(cx, cy, col, 90, 0.4, 3)
        if self.combo >= 3:
            self.text.add(cx, cy, str(pts), mix(col, 0xFFFFFF, 0.5), 2, 0.7)
        self.kit.buzz.pulse(12, 0.45)
        if self.rung < 3:
            # the level's brick sound, a step up the music's scale with every brick since the paddle
            self.kit.fx(self.voice, VOICE[self.voice], self.key + SCALE[min(self.combo, len(SCALE)) - 1])
        self.rung += 1
        if k == "B":
            self.blasts.append([self.t + 0.09, r, c])
        elif k == "H":
            for cc in range(COLS):
                if cc != c:
                    self.zaps.append([self.t + 0.03 * abs(cc - c), r, cc])
            self.bolts.append([self.t + 0.3, "H", r, 0, 0])
            self.kit.fx("zap", 0.5)
            self.kit.shake.kick(6)
        elif k == "V":
            for rr in range(len(self.grid)):
                if rr != r:
                    self.zaps.append([self.t + 0.03 * abs(rr - r), rr, c])
            self.bolts.append([self.t + 0.3, "V", c, 0, 0])
            self.kit.fx("zap", 0.5, 3)
            self.kit.shake.kick(6)
        elif k == "G":
            for _ in range(4):
                if len(self.gems) < 60:
                    self.gems.append([cx + uniform(-20, 20), cy, uniform(-150, 150), uniform(-420, -180), rnd()])
            self.kit.fx("gems", 0.35, self.key)
        elif k == "K":
            self.unlock()
        if k == "P":
            self.drop(cx, cy, GOOD[int(rnd() * (len(GOOD) - 1))])       # never the last: the life
        elif rnd() < 0.1:
            if self.level >= 2 and rnd() < 0.22:
                self.drop(cx, cy, BAD[int(rnd() * len(BAD))])
            else:
                self.drop(cx, cy, GOOD[int(rnd() * len(GOOD))])
        if self.left <= 0 and self.clear_t <= 0:
            self.level_clear()

    def explode(self, r, c):
        cx, cy = self.centre(r, c)
        p = self.parts
        p.ring(cx, cy, 0xFF5030, 170, 0.45, 10)
        p.add(cx, cy, 0, 0, 0.4, 0xFF4020, 150, 3)
        self.sparks.burst(cx, cy, 0xFFB040, 150, 850, 0.8)
        self.kit.shake.kick(16)
        self.kit.buzz.pulse(60, 1.0)
        # a chain of them: the later ones softer, or they drown everything
        self.kit.fx("boom", 0.7 if self.t - self.boom_t > 0.3 else 0.35, uniform(-2, 2))
        self.boom_t = self.t
        for rr in range(r - 1, r + 2):
            for cc in range(c - 1, c + 2):
                if 0 <= rr < len(self.grid) and 0 <= cc < COLS:
                    nb = self.grid[rr][cc]
                    if nb is not None and nb[0] not in "SO":
                        self.destroy(rr, cc)

    def strike(self):
        """Lightning from above takes one of the bricks that are left."""
        cells = []
        for r, row in enumerate(self.grid):
            for c, b in enumerate(row):
                if b is not None and b[0] not in "SO":
                    cells.append((r, c))
        if not cells:
            return
        r, c = cells[int(rnd() * len(cells))]
        self.bolts.append([self.t + 0.35, "Z", uniform(120, W - 120), r, c])
        self.zaps.append([self.t + 0.1, r, c])
        self.kit.fx("zap", 0.5, -4)
        self.kit.buzz.pulse(30, 0.7)

    def unlock(self):
        """The key: every steel brick shatters."""
        n = 0
        for r, row in enumerate(self.grid):
            for c, b in enumerate(row):
                if b is not None and b[0] == "S":
                    row[c] = None
                    cx, cy = self.centre(r, c)
                    if n < 24:
                        self.parts.burst(cx, cy, 0xE4E8F4, 4, 420, 1.0, 8, 2)
                        self.sparks.burst(cx, cy, 0xFFFFFF, 18, 500, 0.7)
                    n += 1
        if n:
            self.text.add(W / 2, self.gy + 200, "UNLOCKED", 0xFFD23F, 4, 1.4)
            self.kit.shake.kick(14)
            self.kit.buzz.pulse(90, 1.0)
            self.kit.fx("shatter", 0.6)

    def drop(self, x, y, k):
        self.caps.append([x, y, k, 0.0])

    def catch(self, k):
        col, label, dur = CAPS[k]
        self.text.add(self.pad_x, PAD_Y - 90, label, col, 3, 1.0)
        self.parts.ring(self.pad_x, PAD_Y, col, 160, 0.4, 6)
        if k in BAD:
            self.kit.shake.kick(7)
            self.kit.buzz.pulse(70, 0.9)
            self.kit.fx("bad", 0.5)
            self.powers.pop("W" if k == "N" else "S", None)
            self.powers[k] = dur
            return
        self.kit.buzz.pulse(25, 0.6)
        self.gain(100)
        if k == "+":
            self.lives = min(6, self.lives + 1)
            self.kit.fx("oneup", 0.55, self.key)
            return
        self.kit.fx("power", 0.5, self.key + JINGLE[k])
        if k == "M":
            extra = []
            for b in self.balls[:3]:
                for a in (-0.5, 0.5):
                    ca, sa = math.cos(a), math.sin(a)
                    extra.append([b[0], b[1], b[2] * ca - b[3] * sa, b[2] * sa + b[3] * ca, [], b[5], b[6], 0.0, 0.0])
            if self.held:
                self.held = False
                self.pick = False
                sp = self.speed()
                b = self.balls[0]
                b[2], b[3] = sp * 0.34, -sp * 0.94
                extra = [[b[0], b[1], -sp * 0.5, -sp * 0.86, [], 0.0, 0.0, 0.0, 0.0],
                         [b[0], b[1], sp * 0.1, -sp * 0.99, [], 0.0, 0.0, 0.0, 0.0]]
            for b in extra:
                self.keep_rising(b)     # turned by half a radian, one could fly flat
            self.balls += extra
        elif k == "X":
            self.shield = True
        else:
            if k == "W":
                self.powers.pop("N", None)      # each undoes its opposite
            elif k == "S":
                self.powers.pop("R", None)
            self.powers[k] = dur

    def lose_life(self):
        self.lives -= 1
        self.combo = 0
        self.clean = False
        self.powers = {}
        self.kit.shake.kick(18)
        self.kit.buzz.pulse(120, 1.0)
        self.kit.fx("lost", 0.6)
        self.sparks.burst(self.pad_x, PAD_Y, 0xFF2B5A, 140, 750, 1.0, 2.6, -1.5708)
        if self.lives <= 0:
            self.over = True
        else:
            self.new_ball()

    def level_clear(self):
        self.clear_t = 2.4
        bonus = 1000 * (1 + self.level)
        if self.gems:
            # the gems still in the air count as caught
            bonus += 200 * (1 + self.loop) * len(self.gems)
            for g in self.gems:
                self.sparks.burst(g[0], g[1], 0xFFE27A, 16, 300, 0.6)
            self.gems = []
        self.text.add(W / 2, H / 2 + 80, "+%d" % self.gain(bonus), 0xFFD23F, 4, 2.0)
        if self.clean:
            self.text.add(W / 2, H / 2 + 170, "PERFECT +%d" % self.gain(2000 * (1 + self.loop)), 0x7CF7FF, 3, 2.0)
        self.kit.buzz.pulse(80, 0.8)
        self.kit.fx("clear", 0.6, self.key)
        for i in range(8):
            self.sparks.burst(uniform(80, W - 80), uniform(250, 700), hsv(i / 8.0), 70, 650, 1.3)

    # ---------------------------------------------------------------- draw
    def draw(self):
        fb = self.fb
        fb.blit(self.bg, 0, 0)
        t = self.t
        self.draw_backdrop(fb, t)
        # neon walls; the top one flashes where the ball strikes it
        fb.rect(WALL_L - 6, WALL_T, 6, PAD_Y + 80 - WALL_T, 0x3A1A6A)
        fb.rect(WALL_R, WALL_T, 6, PAD_Y + 80 - WALL_T, 0x3A1A6A)
        f = self.top_flash
        fb.rect(WALL_L - 6, WALL_T - 6, WALL_R - WALL_L + 12, 6, mix(0x3A1A6A, 0xFFFFFF, f))
        if f > 0:
            fb.glow(self.flash_x, WALL_T - 3, int(70 * f) + 20, 0x8A4BFF, int(255 * f))

        # the wormhole's ends, turning
        if self.portals is not None:
            col = hsv(self.hue + 0.5, 0.6, 1.0)
            for i in (0, 1):
                px, py = self.centre(*self.portals[i])
                fb.glow(px, py, 62, col, 150)
                fb.disc(px, py, 20, 0x05030F)
                fb.ring(px, py, 24, 4, col, 230)
                for j in range(3):
                    a = t * (4 if i else -4) + j * 2.094
                    fb.disc(px + math.cos(a) * 15, py + math.sin(a) * 15, 3.5, 0xFFFFFF)

        # bricks
        g = self.grid
        hue = t * 0.35
        gx, gy = self.gx, self.gy
        for r in range(len(g)):
            row = g[r]
            y = gy + r * ROW
            for c in range(COLS):
                b = row[c]
                if b is None:
                    continue
                x = gx + c * (BW + GAP)
                k = b[0]
                if k == "n":
                    fb.blit(brick_sprite(b[1], k, 1), x, y)
                elif k == "P":
                    c0 = hsv(hue + c * 0.07 + r * 0.05)
                    c1 = hsv(hue + c * 0.07 + r * 0.05 + 0.25)
                    fb.gradient(x, y, BW, BH, c0, c1)
                    fb.blend(x + 2, y + 2, BW - 4, BH // 2 - 2, 0xFFFFFF, 90)
                    fb.glow(x + BW // 2, y + BH // 2, 46, c0, 90)
                elif k == "X":
                    if b[4]:
                        fb.blit(brick_sprite(b[1], k, 1), x, y)
                        fb.glow(x + BW // 2, y + BH // 2, 40, 0x6AC8FF, 60)
                    else:
                        # gone for now: its outline, brighter just before it is back
                        near = math.sin(t * 1.2566 + b[3] + 0.5) > -0.45
                        fb.frame(x, y, BW, BH, 0xD8F6FF if near else 0x4A6A8A, 1)
                elif k == "O":
                    fb.blit(brick_sprite(b[1], k, 1), x, y, 1)
                    if b[3] > t:
                        fb.glow(x + BW // 2, y + BH // 2, 60, 0xFF8AC0, int(900 * (b[3] - t)))
                else:
                    fb.blit(brick_sprite(b[1], k, b[2]), x, y)
                    if k == "B":
                        # its light comes and goes, in a wave across the bombs
                        pul = math.sin(t * 7 + c + r * 1.3)
                        if pul > 0:
                            fb.glow(x + BW // 2, y + BH // 2, int(26 + 10 * pul), 0xFF3020, int(220 * pul))
                    elif k == "G":
                        tw = math.sin(t * 5 + c * 1.7 + r)
                        if tw > 0.6:
                            fb.glow(x + 12 + (c * 13 + r * 7) % 40, y + 9, 16, 0xFFFFFF, int(500 * (tw - 0.6)))
                    elif k in "HV":
                        fb.glow(x + BW // 2, y + BH // 2, 34, 0x6AA0FF, int(70 + 50 * math.sin(t * 9 + c + r)))

        # lightning
        for q in self.bolts:
            a = min(1.0, (q[0] - t) * 5)
            if a <= 0:
                continue
            if q[1] == "H":
                y = gy + q[2] * ROW + BH // 2
                self.draw_bolt(fb, WALL_L, y, WALL_R, y, a)
            elif q[1] == "V":
                x = gx + q[2] * (BW + GAP) + BW // 2
                self.draw_bolt(fb, x, WALL_T, x, gy + len(g) * ROW, a)
            else:
                bx, by = self.centre(q[3], q[4])
                self.draw_bolt(fb, q[2], WALL_T, bx, by, a)

        # capsules: the ones to leave alone are dark, with a red rim that flickers
        for cx, cy, k, ct in self.caps:
            col = CAPS[k][0]
            if k in BAD:
                fl = 0.6 + 0.4 * math.sin(ct * 22)
                fb.glow(cx, cy, 40, 0xFF1020, int(140 * fl))
                fb.rrect(int(cx) - 34, int(cy) - 16, 68, 32, 16, scale(col, fl))
                fb.rrect(int(cx) - 30, int(cy) - 12, 60, 24, 12, 0x18040A)
                fb.text(k, int(cx) - 8, int(cy) - 8, scale(col, fl), 2)
                continue
            fb.glow(cx, cy, 44, col, 150)
            fb.rrect(int(cx) - 34, int(cy) - 16, 68, 32, 16, scale(col, 0.4))
            fb.rrect(int(cx) - 30, int(cy) - 13, 60, 12, 6, mix(col, 0xFFFFFF, 0.4))
            fb.text(k, int(cx) - 8, int(cy) - 8, 0xFFFFFF, 2)

        # gems, turning as they fall
        for x, y, _, _, ph in self.gems:
            w = 4 + 7 * abs(math.sin(t * 6 + ph * 6))
            col = hsv(0.12 + 0.45 * ph, 0.55, 1.0)
            fb.glow(x, y, 22, col, 120)
            fb.quad(x, y - 12, x + w, y, x, y + 12, x - w, y, col)
            fb.quad(x, y - 6, x + w * 0.5, y, x, y + 6, x - w * 0.5, y, 0xFFFFFF)

        for lx, ly in self.lasers:
            fb.glow(lx, ly, 18, 0xFF2040, 200)
            fb.rect(int(lx) - 2, int(ly) - 16, 4, 32, 0xFFD0D8)

        self.parts.draw(fb)
        self.sparks.draw(fb)

        # the shield: a floor of light under the paddle
        if self.shield:
            col = CAPS["X"][0]
            a = 0.5 + 0.5 * math.sin(t * 4)
            fb.blend(WALL_L, SHIELD_Y - 5, WALL_R - WALL_L, 13, col, int(40 + 40 * a))
            fb.rect(WALL_L, SHIELD_Y, WALL_R - WALL_L, 3, mix(col, 0xFFFFFF, a * 0.6))

        # paddle
        px, hw = self.pad_x, self.pad_w / 2
        fb.glow(px - hw + 10, PAD_Y + 12, 50, 0x0A70A0, 200)
        fb.glow(px + hw - 10, PAD_Y + 12, 50, 0x0A70A0, 200)
        if self.dent == 0.0:
            fb.rrect(int(px - hw), PAD_Y, int(self.pad_w), 26, 13, 0x1C2A6A)
            fb.rrect(int(px - hw) + 3, PAD_Y + 3, int(self.pad_w) - 6, 9, 5, 0x6A8CFF)
            fb.rect(int(px - hw) + 16, PAD_Y + 22, int(self.pad_w) - 32, 3, 0x22E1FF)
        else:
            self.draw_band(fb, px, hw)
        if "L" in self.powers:
            for dx in (-hw + 14, hw - 14):
                fb.rect(int(px + dx) - 5, PAD_Y - 14, 10, 18, 0xFF2B5A)
        # reflection
        fb.blend(int(px - hw) + 10, PAD_Y + 40, int(self.pad_w) - 20, 8, 0x22E1FF, 40)

        # balls with glowing trails
        fire = "F" in self.powers
        core = 0xFF8A3A if fire else 0xFF5030 if "B" in self.powers else 0x22E1FF
        for b in self.balls:
            tr = b[4]
            n = len(tr)
            for i in range(n):
                tx, ty = tr[i]
                f = (i + 1) / (n + 1)
                fb.glow(tx, ty, int(8 + 16 * f), core, int(40 + 120 * f))
            fb.glow(b[0], b[1], 40, core, 230)
            fb.disc(b[0], b[1], BALL_R, 0xFFFFFF)
            # its spin, seen: a stripe that turns, and sparks that whirl round
            ca, sa = math.cos(b[6]), math.sin(b[6])
            fb.line(b[0] - ca * 8, b[1] - sa * 8, b[0] + ca * 8, b[1] + sa * 8, core, 3)
            k = abs(b[5]) / SPIN_MAX
            if k > 0.15:
                for j in (0.0, 2.094, 4.189):
                    fb.glow(b[0] + math.cos(b[6] + j) * 21, b[1] + math.sin(b[6] + j) * 21,
                            9, core, int(220 * k))
            if fire:
                fb.glow(b[0], b[1] + 4, 26, 0xFF3000, 200)

        self.text.draw(fb)
        self.draw_hud(fb)

    def draw_band(self, fb, px, hw):
        """The paddle with its band dented: a bump where the ball landed,
        the ends held stiffer."""
        d, dx = self.dent, self.dent_x
        w = self.pad_w * 0.35
        x0, span = px - hw + 13, self.pad_w - 26
        pts = []
        for i in range(9):
            x = x0 + span * i / 8
            u = (x - px - dx) / w
            e = (x - px) / hw
            pts.append((x, PAD_Y + 13 + d * math.exp(-u * u) * (1 - 0.7 * e * e)))
        for width, col, dy in ((26, 0x1C2A6A, 0), (9, 0x6A8CFF, -5.5)):
            r = width / 2
            for i in range(9):
                x, y = pts[i]
                fb.disc(x, y + dy, r, col)
                if i:
                    fb.line(pts[i - 1][0], pts[i - 1][1] + dy, x, y + dy, col, width)
        for i in range(1, 7):
            fb.line(pts[i][0], pts[i][1] + 10.5, pts[i + 1][0], pts[i + 1][1] + 10.5, 0x22E1FF, 3)

    def draw_bolt(self, fb, x0, y0, x1, y1, a):
        """Lightning from one point to another, new at every frame."""
        n = 7
        px, py = x0, y0
        al = int(255 * a)
        for i in range(1, n + 1):
            f = i / n
            x = x0 + (x1 - x0) * f
            y = y0 + (y1 - y0) * f
            if i < n:
                x += uniform(-16, 16)
                y += uniform(-16, 16)
            fb.line(px, py, x, y, 0x9AB8FF, 7, al // 3)
            fb.line(px, py, x, y, 0xFFFFFF, 2.5, al)
            fb.glow(x, y, 30, 0x8AB4FF, al // 2)
            px, py = x, y

    def draw_backdrop(self, fb, t):
        hue = self.hue
        if self.aur is not None:
            # curtains of light, swaying
            self.frame += 1
            if self.frame % 2:
                gamekit.vfx.aurora(0, 0, 0, self.aur, AUR_W, AUR_H, SINT, self.aur_pal, int(t * 40))
            fb.sblit(self.aur, 0, AUR_Y, AUR_W * 4, AUR_H * 4, 2)
        # slow aurora: three big soft lights wandering behind the bricks
        for i in range(0 if self.aur is not None else 3):
            ax = W / 2 + math.sin(t * (0.13 + i * 0.05) + i * 2.1) * 300
            ay = 420 + math.sin(t * (0.09 + i * 0.04) + i * 1.3) * 260
            fb.glow(ax, ay, 210, hsv(hue + i * 0.09, 0.8, 0.34), 115)
        # rising bokeh
        for x, y, r, v, ph in self.bokeh:
            a = 0.5 + 0.5 * math.sin(t * 1.5 + ph * 6)
            fb.glow(x, y, int(r), hsv(hue + ph * 0.3, 0.6, 0.5), int(30 + 50 * a))
        # neon grid floor under the paddle, scrolling toward you
        top, bot = PAD_Y + 44, H
        vx = W / 2
        pulse = self.floor_pulse
        gc = hsv(hue, 0.85, 0.45 + 0.45 * pulse)
        for i in range(-8, 9):
            fb.line(vx + i * 30, top, vx + i * 150, bot, gc, 1.5)
        ph = (t * 0.6) % 1.0
        for k in range(7):
            f = ((k + ph) / 7.0) ** 2
            y = top + f * (bot - top)
            fb.rect(0, int(y), W, 1 + int(f * 2), gc)
        fb.rect(0, top, W, 2, hsv(hue, 0.6, 0.6 + 0.4 * pulse))
        if pulse > 0:
            fb.glow(self.pad_x, top + 30, int(160 + 80 * pulse), hsv(hue, 0.8, 0.6), int(200 * pulse))

    def draw_hud(self, fb):
        fb.text("%07d" % self.score, 28, 30, 0xFFFFFF, 4)
        fb.text("LEVEL %d  %s" % (self.level + 1, self.level_name), 30, 78, 0xFF8AC0, 2)
        for i in range(self.lives):
            fb.disc(W - 140 - i * 30, 98, 9, 0x22E1FF)
        # active capsules, with how long they have left
        x = 264
        for k in sorted(self.powers)[:4]:
            col, label, dur = CAPS[k]
            left = self.powers[k]
            fb.rrect(x, 26, 88, 30, 15, scale(col, 0.3))
            fb.rect(x + 10, 50, int(68 * min(1.0, left / dur)), 3, col)
            fb.text(label, x + 44 - 8 * len(label), 31, col, 2)
            x += 94
        if self.held and self.banner <= 0:
            a = 0.5 + 0.5 * math.sin(self.t * 5)
            text_center(fb, "LIFT TO LAUNCH", PAD_Y + 90, scale(0x22E1FF, 0.4 + 0.6 * a), 3)
        if self.held and self.level == 0 and self.loop == 0:
            text_center(fb, "SWING THE PADDLE AS IT HITS: THE BALL CURVES", PAD_Y + 140,
                        0x6A8CFF, 2)
        if self.pick and self.held:
            # the first screen: the level to start at, and arrows to the others reached
            text_center(fb, "START AT", 770, 0x8A84A8, 2)
            neon_text(fb, "LEVEL %d" % (self.level + 1), 820, 0xFF2B8A, 7)
            text_center(fb, self.level_name, 900, 0xFFFFFF, 4)
            for x, d, on in ((96, -1, self.level > 0), (W - 96, 1, self.level < self.reached)):
                col = 0xFFFFFF if on else 0x3A3450
                fb.tri(x + d * 26, 850, x - d * 20, 816, x - d * 20, 884, col)
        elif self.banner > 0:
            a = min(1.0, self.banner * 2, (2.0 - self.banner) * 4)
            neon_text(fb, "LEVEL %d" % (self.level + 1), 820, scale(0xFF2B8A, a), 7, glow=a > 0.5)
            text_center(fb, self.level_name, 900, scale(0xFFFFFF, a), 4)
        if self.clear_t > 0:
            a = min(1.0, (2.4 - self.clear_t) * 3)
            neon_text(fb, "CLEAR!", 760, scale(0xFFD23F, a), 10)


def preview(fb, x, y, w, h, t):
    fb.gradient(x, y, w, h, 0x0A0618, 0x180A2C)
    bw = (w - 40) // 6
    for r in range(4):
        for c in range(6):
            col = hsv(r / 6.0 + c * 0.03 + t * 0.05, 0.75, 1.0)
            bx = x + 20 + c * bw
            by = y + 24 + r * 26
            if (r * 6 + c + int(t * 2)) % 9 == 0:
                continue
            fb.gradient(bx + 2, by, bw - 4, 20, mix(col, 0xFFFFFF, 0.4), scale(col, 0.45))
    bx = x + w / 2 + math.sin(t * 2.3) * (w / 2 - 40)
    by = y + h - 70 - abs(math.sin(t * 3.1)) * (h - 190)
    for i in range(5):
        fb.glow(bx - i * 6, by + i * 8, 14 - i, 0x22E1FF, 160 - i * 25)
    fb.glow(bx, by, 26, 0x22E1FF, 230)
    fb.disc(bx, by, 8, 0xFFFFFF)
    px = x + w / 2 + math.sin(t * 2.3 - 0.4) * (w / 2 - 70)
    fb.rrect(int(px) - 50, y + h - 40, 100, 14, 7, 0x6A8CFF)
    fb.glow(px, y + h - 30, 40, 0x0A70A0, 180)
