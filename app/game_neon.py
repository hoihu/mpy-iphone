# NEON DRIVE: a pseudo-3D racer for the arcade page (games.py).
#
# Hold a finger on the screen to drive, let go to brake: where your finger is
# across the screen is where the car heads for across the road (middle =
# middle of the road, edges = road edges), and it keeps heading there while
# you brake. On a straight, that is. In a bend the car runs wide of the
# finger, by the bend and the square of the speed: the finger has to lead it
# to the inside, a finger left in the middle ends in the scenery, and the
# tightest bends want the brake first. The clock runs down; every arch and checkpoint adds what the
# next stretch takes at a fair pace, and the pace asked for rises every lap.
#
# The car has grip, and only so much of it: a bend taken too fast pushes the
# car wide, more so in the wet, far more on snow, ice or a puddle. Swipe
# your finger into a bend at speed and the tail steps out into a drift; keep
# the finger on the inside to hold it, let it straighten and a drift of a
# second or more gives a turbo boost. Flick too hard on a slippery road and
# the car spins. Crests throw the car into the air at speed.
#
# Off the road the sand, gravel or grass grabs the wheels and shakes the car,
# a fast arrival bottoms it out, and it fishtails. Hitting something hurts,
# by how fast: a thud, a spin, or (flat out) a tumble through the air with
# the wheel bouncing off down the road. Damage costs top speed and grip and
# makes the car smoke; at 100% the engine blows. Checkpoints patch it up.
# Traffic changes lanes (it signals first), brakes for the car in front, and
# honks when you hit it; hit a police car, or pass one flat out, and it
# chases you until you lose it, or it pulls you over.
#
# The weather comes and goes with the zones and gets worse every lap: rain
# (wet road, puddles, spray, reflections, storms with lightning) and snow
# (white road with tyre tracks, ice patches, gusts of wind). The passenger
# has opinions about all of it.
#
# The road itself is painted in C (fbdev's road(): the classic segment
# projection with hidden-surface clipping by hills), as are rain and snow
# (precip()); roadside sprites and traffic are drawn back to front over it,
# clipped to the hill in front of them. The artwork is in neon_art.py.
import math
from array import array
from micropython import const

from gamekit import (W, H, Particles, Sparks, Floaters, SINT, clamp, mix, rnd, scale,
                     text_center, uniform, neon_text)
import gamekit
import neon_art
from neon_art import ZONES, TRAFFIC, LIGHTS, PROP_SIZE, PROP_OFFSET, HY
import neon_car

NAME = "NEON DRIVE"
TAG = "Synthwave racer"
MUSIC = "neon"       # the arcade plays this track (music.py) with it
ACCENT = 0xFF8A3D

SEG = 200            # segment length (world units)
RW = 1100            # road half width
CAM_H = 1000         # camera height
DEPTH = 0.84         # camera depth (field of view ~100 degrees)
DRAW = 130           # segments drawn
RUMBLE = 3           # segments per rumble strip
PS = 620             # projection scale (pixels per unit at depth 1)
MAXV = SEG * 60      # top speed: 60 segments a second
PLAYER_Z = CAM_H * DEPTH
CAR_WORLD = 451      # traffic sprite width in world units
PX_AT_CAR = DEPTH / PLAYER_Z * PS    # screen pixels per world unit at the car
FOG = 16

GRAV = 9000.0        # arcade gravity (world units/s²; a car is ~450 wide)
CF_K = 0.6           # how hard a bend pushes the car outward, times speed²
UNDER = 0.45         # how far a bend carries the car wide of the finger at top
                     # speed, in road half widths per unit of bend
KERB = 1.14          # the rumble strip runs from the road edge to here
SHIFT = (0.2, 0.4, 0.6, 0.8)         # upshift points, share of top speed
PULL = (0.34, 0.25, 0.19, 0.14, 0.10)  # pull in each gear, top speeds a second

CLEAR, RAIN, SNOW = 0, 1, 2

# The verge in each zone: what it is, its grip, how much of the speed it
# eats a second, and the colour of what the wheels throw up
VERGE = (("SAND", 0.5, 1.25, 0xF0C090), ("GRAVEL", 0.55, 0.95, 0x9A88B0),
         ("SAND", 0.45, 1.35, 0xF0A060), ("GRASS", 0.5, 0.85, 0x5AB048))

# How far each roadside thing reaches across, in road half widths (trunks
# and posts, not canopies); SOFT things are knocked flying, not hit
HIT_W = {"palm": 0.12, "tree": 0.16, "tower": 0.55, "hut": 0.45, "mill": 0.12, "lamp": 0.06,
         "cactus": 0.14, "crystal": 0.2, "board": 0.12, "pyramid": 1.4, "flowers": 0.3, "umbrella": 0.25}
SOFT = ("flowers", "umbrella")
# what flies off a thing you hit
CHIPS = {"palm": (0x8A5A3A, 0x3CC060), "tree": (0x7A4A2A, 0x34B058), "tower": (0x2E1E5E, 0xFFD27A),
         "hut": (0xC08A5A, 0xF0C878), "mill": (0xF0F0F4, 0xFF3A3A), "lamp": (0x5A4A80, 0xFFE8C0),
         "cactus": (0x2A9A4A, 0x5ADA7A), "crystal": (0x40E0FF, 0x9A7AFF), "board": (0x05D9E8, 0xFF2A9A),
         "pyramid": (0xF0B060, 0xB06A3A)}

# What the passenger has to say about it
SAY = {
    "crash": ("MY HAIR!", "ARE YOU INSANE?!", "WHO GAVE YOU A LICENSE?", "I JUST HAD MY NAILS DONE!",
              "I'M TELLING YOUR MOTHER!", "THE CAR WAS NEW!", "I WANT TO GO HOME!", "YOU HIT A TREE. A TREE!"),
    "thud": ("OUCH!", "WAS THAT NECESSARY?", "SMOOTH. VERY SMOOTH."),
    "bump": ("HEY!", "WATCH IT!", "EYES ON THE ROAD!", "SORRY! SORRY!", "HE SAW THAT."),
    "dirt": ("THIS IS NOT A ROAD!", "SAND IN MY SHOES!", "UGH, DUST!", "THE ROAD IS OVER THERE!",
             "MY DRESS!"),
    "drift": ("WHEEE!", "AGAIN! AGAIN!", "SHOW-OFF...", "OK, THAT WAS COOL", "WOOHOO!"),
    "near": ("EEK!", "TOO CLOSE!", "I SAW HIS FACE!", "DID YOU SEE THAT?!"),
    "air": ("WE'RE FLYING!", "AAAAH!", "WHEEE!"),
    "land": ("MY BACK!", "OUCH!", "MY COFFEE!"),
    "rain": ("PUT THE TOP UP!", "MY HAIR IS GETTING WET!", "I JUST DID MY HAIR!", "IT'S RAINING!"),
    "storm": ("WAS THAT LIGHTNING?!", "EEK! THUNDER!", "I WANT MY MOMMY"),
    "snow": ("IT'S FREEZING!", "SNOW?! IN A CONVERTIBLE?!", "BRRR!", "WHERE IS MY SCARF?"),
    "sandsnow": ("SNOW IN THE DESERT?!",),
    "slide": ("EEK! ICE!", "WE'RE SLIDING!", "CAREFUL!"),
    "splash": ("SPLASH!", "MY SHOES ARE WET!", "THAT WAS A PUDDLE"),
    "spin": ("AAAAAH!", "I'M GOING TO BE SICK", "STOP THE CAR!"),
    "check": ("NICE!", "KEEP GOING!", "WE MADE IT!", "FASTER!"),
    "hurry": ("HURRY UP!", "WE'RE GOING TO BE LATE!", "STEP ON IT!"),
    "cop": ("COPS!", "THE POLICE!", "LOSE THEM!"),
    "busted": ("HE WAS DRIVING, OFFICER!", "I DON'T EVEN KNOW HIM!"),
    "lost": ("WE LOST THEM!", "BYE, OFFICER!"),
    "boost": ("WOOHOO!", "FASTER!"),
    "slow": ("MY GRANDMA DRIVES FASTER", "ARE WE THERE YET?"),
    "smoke": ("IS THAT SMOKE?!", "WHAT IS THAT SMELL?"),
    "wreck": ("I'M CALLING A TAXI.", "NEVER AGAIN."),
    "umbrella": ("SORRY!", "WAS THAT AN UMBRELLA?", "OOPS, SORRY!"),
    "flowers": ("MY FLOWERS!", "NOT THE TULIPS!"),
}

# The weather in each zone, by lap; from the third lap on it is drawn at
# random, and rougher
FORECAST = (
    ((CLEAR, 0.0), (RAIN, 0.6), (CLEAR, 0.0), (SNOW, 0.6)),
    ((RAIN, 1.0), (RAIN, 0.8), (CLEAR, 0.0), (SNOW, 1.0)),
)

# a traffic car: [z, lane x, speed, style, phase, lane wanted, blinker time,
# honk time, screen x, screen y, screen width, braking, cruising speed,
# hazard lights time]
_Z = const(0)
_LX = const(1)
_V = const(2)
_ST = const(3)
_PH = const(4)
_TG = const(5)
_BL = const(6)
_HK = const(7)
_SX = const(8)
_SY = const(9)
_SW = const(10)
_BR = const(11)
_VB = const(12)
_HZ = const(13)

LANES = (-0.66, 0.0, 0.66)
DROPS = 240          # rain or snow particles at full strength


def ease_in(a, b, p):
    return a + (b - a) * p * p


def ease_io(a, b, p):
    return a + (b - a) * (-math.cos(p * math.pi) / 2 + 0.5)


# ---------------------------------------------------------------- colours
FOGF = [(i / (FOG - 1)) ** 1.5 for i in range(FOG)]


def _weathered(z, kind, k):
    """Zone z's colours under rain or snow of strength k (0..1): ground and
    road stripes, rumble, lane marks, grid, tyre tracks and haze."""
    g, r, rb = list(z["ground"]), list(z["road"]), list(z["rumble"])
    lane, grid, haze = z["lane"], z["grid"] or 0, z["haze"]
    tracks = r[0]
    if kind == RAIN:
        g = [mix(c, mix(scale(c, 0.5), 0x3A4250, 0.4), k) for c in g]
        r = [mix(c, mix(scale(c, 0.62), 0x2A3040, 0.35), k) for c in r]
        rb = [mix(c, scale(c, 0.7), k) for c in rb]
        tracks = mix(r[0], 0x8A9AB4, 0.3)      # water standing in the ruts
        haze = mix(haze, 0x5E6878, 0.75 * k)
    elif kind == SNOW:
        g = [mix(c, w, 0.9 * k) for c, w in zip(g, (0xF2F6FA, 0xDDE5EE))]
        r = [mix(c, w, 0.78 * k) for c, w in zip(r, (0xC6CCD6, 0xBAC1CC))]
        rb = [mix(c, 0xFFFFFF, 0.55 * k) for c in rb]
        lane = mix(lane, 0xDDE4EC, 0.6 * k)
        grid = scale(grid, 1 - 0.5 * k)
        tracks = mix(r[0], 0x4A4C58, 0.6)      # dark ruts in the snow
        haze = mix(haze, 0xE2E8EE, 0.8 * k)
    return g, r, rb, lane, grid, tracks, haze


def _palettes():
    """PAL[variant][zone whose haze we see] = the road colours fbdev.road()
    takes: per zone of the segment, 9 colours by 16 steps of fog. Variants:
    clear, rain in three strengths, snow in three."""
    out = []
    for kind, levels in ((CLEAR, 1), (RAIN, 3), (SNOW, 3)):
        for lv in range(levels):
            k = (lv + 1) / 3.0
            zs = [_weathered(z, kind, k) for z in ZONES]
            row = []
            for v in range(len(ZONES)):
                hz = zs[v][6]
                a = array("I")
                for g, r, rb, lane, grid, tracks, _ in zs:
                    for c in (g[0], g[1], r[0], r[1], rb[0], rb[1], lane, grid, tracks):
                        a.extend([mix(c, hz, f) for f in FOGF])
                row.append(a)
            out.append(row)
    return out


PAL = _palettes()
GRIDMASK = sum(1 << i for i, z in enumerate(ZONES) if z["grid"])
TRACKS = 0x100
ROADK = array("f", [SEG, RW, DEPTH, PS, HY, RUMBLE, DRAW, 0.028, 0.14])


class Game:
    def __init__(self, fb, kit):
        self.fb = fb
        self.kit = kit
        self.art = neon_art.art()
        self.car3d = neon_car.Car3D()
        self.build_track()
        self.reset()

    # ---------------------------------------------------------------- track
    def build_track(self):
        curve = []
        ys = [0.0]
        zone = []
        starts = []
        cur = [0]

        def add(enter, hold, leave, c, hill):
            y0 = ys[-1]
            y1 = y0 + hill * SEG
            total = enter + hold + leave
            for i in range(enter):
                curve.append(ease_in(0, c, i / enter))
            for i in range(hold):
                curve.append(c)
            for i in range(leave):
                curve.append(ease_io(c, 0, i / leave))
            for k in range(total):
                ys.append(ease_io(y0, y1, (k + 1) / total))
                zone.append(cur[0])

        def to_zone(z):
            cur[0] = z
            starts.append(len(curve))

        # Sunset Beach: sweepers along the sea, a crest to fly off, esses
        to_zone(0)
        add(40, 60, 30, 0, 0)
        add(25, 50, 25, 2.0, 0)
        add(20, 30, 20, 0, 12)
        add(12, 8, 30, 0, -12)
        add(25, 40, 25, -3.0, 0)
        add(20, 20, 20, 3.6, 4)
        add(20, 20, 20, -3.6, -4)
        add(25, 30, 25, 4.6, 0)
        # Neon City: blocks with square corners, a chicane, an overpass
        to_zone(1)
        add(30, 70, 30, 0, 0)
        add(10, 20, 10, 5.5, 0)
        add(20, 30, 20, 0, 0)
        add(10, 20, 10, -5.5, 0)
        add(15, 10, 15, 3.0, 0)
        add(15, 10, 15, -3.0, 0)
        add(30, 60, 30, 0, 8)
        add(14, 8, 26, 0, -8)
        add(20, 40, 20, -2.5, 0)
        # Crystal Desert: fast sweepers, dunes to jump, a hairpin
        to_zone(2)
        add(30, 80, 30, 1.6, 0)
        add(20, 20, 20, 0, 14)
        add(10, 6, 24, 0, -14)
        add(20, 20, 20, 0, 10)
        add(10, 6, 24, 0, -10)
        add(30, 60, 30, -2.2, 0)
        add(15, 25, 15, 6.0, 0)
        add(30, 40, 30, 0, 0)
        # Emerald Hills: up and down through the bends, one last jump home
        to_zone(3)
        add(25, 30, 25, -3.2, 10)
        add(25, 30, 25, 3.2, 6)
        add(20, 20, 20, 0, -8)
        add(20, 30, 20, -4.4, -8)
        add(20, 20, 20, 4.4, 0)
        add(25, 40, 25, 0, 14)
        add(12, 8, 30, 0, -14)
        add(25, 30, 25, -2.8, 0)
        add(30, 50, 40, 0, 0)
        ys[-1] = ys[0]

        N = self.N = len(curve)
        self.track_len = N * SEG
        self.curve = array("f", curve)
        self.ys = array("f", ys)
        self.zones = bytearray(zone)
        self.zone_start = starts
        self.proj = array("f", [0.0] * (DRAW * 4))
        # segment -> sprites there: [kind, offset, zone, image (None once
        # knocked over), width on screen at depth 1, height / width, anchor,
        # extras: 1 lamp light, 2 gate light, 4 takes snow]
        spr = self.spr = {}
        art = self.art

        def put(i, s):
            kind = s[0]
            if kind == "gate":
                img = art.gates[s[2]]
            elif kind == "check":
                img = art.check
            else:
                img = art.props[kind]
            extra = 1 if kind == "lamp" else (2 if kind in ("gate", "check") else 0)
            if kind in ("palm", "tree", "cactus", "hut", "mill"):
                extra |= 4
            s += [img, PROP_SIZE[kind] * PS, img.height / img.width, 0.55 if kind == "palm" else 0.5, extra]
            spr.setdefault(i, []).append(s)

        nz = len(ZONES)
        ends = starts[1:] + [N]
        # gates: a welcome arch at each zone, a checkpoint half way through
        self.gates = []
        for z in range(nz):
            a = starts[z] + (6 if z == 0 else 0)
            b = (starts[z] + ends[z]) // 2
            put(a, ["gate", 0.0, z])
            put(b, ["check", 0.0, z])
            self.gates += [a, b]
        # puddles (rain) or ice (snow) on the road, and oil in the city
        self.hazards = []                # [first segment, x, half width, length, oil]
        for z in range(nz):
            span = ends[z] - starts[z]
            for f in (0.22, 0.5, 0.78):
                i = starts[z] + int(span * f) + int(uniform(-12, 12))
                self.hazards.append([i, LANES[int(rnd() * 3)] + uniform(-0.15, 0.15), uniform(0.22, 0.36),
                                     int(uniform(5, 9)), False])
        for f in (0.35, 0.65):
            i = starts[1] + int((ends[1] - starts[1]) * f)
            self.hazards.append([i, LANES[int(rnd() * 3)], 0.24, 4, True])
        # roadside props, in each zone's style
        for z in range(nz):
            props = ZONES[z]["props"]
            k = 0
            for i in range(starts[z] + 10, ends[z] - 4, 5):
                if any(g - 2 <= i <= g + 3 for g in self.gates):
                    continue
                kind = props[k % len(props)]
                k += 1
                side = 1 if k % 2 else -1
                if kind == "pyramid" and k % 3:
                    kind = "cactus"
                a, b = PROP_OFFSET[kind]
                put(i, [kind, side * uniform(a, b), z])
                if rnd() < 0.5:
                    other = props[(k + 1) % len(props)]
                    a, b = PROP_OFFSET[other]
                    put(i, [other, -side * uniform(a, b), z])

    # ---------------------------------------------------------------- state
    def reset(self):
        self.pos = 0.0
        self.x = 0.0
        self.speed = 0.0
        self.t = 0.0
        self.count = 3.2           # countdown before the start
        self.score = 0
        self.dist = 0.0
        self.lap = 0
        self.lap_t = 0.0
        self.best_lap = 0.0
        self.lap_banner = 0.0
        self.gate_i = 1            # the start arch counts as passed
        self.time_left = self.gate_bonus(0) + 9.0
        self.over = False
        self.ending = 0.0
        self.end_text = "TIME UP"
        self.sky_x = 0.0
        self.lean = 0.0
        self.vx = 0.0
        self.cf = 0.0
        self.target = 0.0
        self.touching = False
        self.gear = 0
        self.shift = 0.0
        self.pop = 0.0             # exhaust backfire flash
        self.boost = 0.0
        self.da = 0.0              # slip angle: how far the nose points off the way the car goes
        self.dav = 0.0
        self.drift_t = 0.0
        self.drift_pts = 0.0
        self.slide = 0.0
        self.off_t = 0.0
        self.kerb_t = 0.0
        self.in_hz = False
        self.car_y = 0.0           # height of the car (world), and its climb
        self.air = False
        self.air_v = 0.0
        self.air_t = 0.0
        self.bump = 0.0
        self.hit_cd = 0.0
        self.wreck = 0.0
        self.wreck_from = 0.0
        self.tumble = False
        self.spin_a = 0.0
        self.spin_v = 0.0
        self.roll = 0.0
        self.roll_v = 0.0
        self.dmg = 0.0
        self.smoke_said = False
        self.combo = 1
        self.combo_t = 0.0
        self.gate_flash = 0.0
        self.zone = 0
        self.zone_banner = 2.5
        self.slow_t = 0.0
        # the passenger
        self.bubble = None         # [text, time left, priority]
        self.said = {}
        self.cheer = 0.0
        self.scared = 0.0
        self.mess = 0.0
        self.dizzy = 0.0
        self.snowpile = 0.0
        self.knocked = []
        # weather
        self.wkind = CLEAR
        self.wint = 0.0
        self.wet = 0.0             # how wet / snowy the road is, 0..1
        self.snowy = 0.0
        self.wind = 0.0
        self.wind_to = 0.0
        self.gust_t = 0.0
        self.wx_banner = 0.0
        self.wx_text = ""
        self.wx_say = 0.0
        self.bolt_cd = 4.0
        self.flash = 0.0
        self.bolt = None
        self.thunder = 0.0
        self.lap_wx = None
        self.drops = array("f", [0.0] * (DROPS * 4))
        self.marks = []            # skid marks: (z, x, new streak, dark)
        self.dt = 1 / 60
        self.head = (W / 2 + 60, H - 300)
        self.mark_z = -1e9
        self.flyers = []           # umbrellas in the air: [x, y, vx, vy, size, life]
        self.cop = None            # chase: [distance behind, speed, time, time lost, car]
        self.parts = Particles(300)
        self.parts.drag = 2.5
        self.sparks = Sparks(600)
        self.sparks.gravity = 1500
        self.sparks.drag = 1.0
        self.debris = Particles(160)
        self.debris.gravity = 1700
        self.debris.drag = 0.6
        self.text = Floaters()
        self.cars = []
        self.add_traffic(20)

    def add_traffic(self, n):
        tl = self.track_len
        for i in range(n):
            z = (self.pos + PLAYER_Z + SEG * 30 + rnd() * (tl - SEG * 60)) % tl
            lane = LANES[int(rnd() * 3)]
            v = MAXV * uniform(0.3, 0.58)
            self.cars.append([z, lane, v, int(rnd() * len(TRAFFIC)), rnd(), lane, 0.0, 0.0,
                              0.0, 0.0, 0.0, 0, v, 0.0])

    def seg_at(self, z):
        return int(z // SEG) % self.N

    def road_y(self, z):
        i = int(z // SEG) % self.N
        f = (z % SEG) / SEG
        ys = self.ys
        return ys[i] + (ys[i + 1] - ys[i]) * f

    def gate_bonus(self, gi):
        """Seconds to the gate after gate gi, at the pace this lap asks for."""
        g = self.gates
        a = g[gi % len(g)]
        b = g[(gi + 1) % len(g)]
        segs = (b - a) % self.N
        pace = min(0.92, 0.68 + 0.05 * self.lap)
        return segs * SEG / (MAXV * pace) + 1.0

    def forecast(self, zone):
        if self.lap < len(FORECAST):
            return FORECAST[self.lap][zone]
        if self.lap_wx is None:
            pick = (RAIN, SNOW, RAIN, SNOW, CLEAR)
            self.lap_wx = [(pick[int(rnd() * 5)], uniform(0.65, 1.0)) for _ in ZONES]
        return self.lap_wx[zone]

    def say(self, kind, prio=1, chance=1.0):
        """The passenger speaks up, unless she is busy saying something
        more important, or said the same a moment ago."""
        if chance < 1.0 and rnd() > chance:
            return
        b = self.bubble
        if b and b[2] > prio and b[1] > 0.6:
            return
        if prio < 3 and self.t - self.said.get(kind, -99.0) < 6.0:
            return
        lines = SAY[kind]
        self.said[kind] = self.t
        self.bubble = [lines[int(rnd() * len(lines))], 2.2 + 0.4 * prio, prio]

    def add_combo(self):
        self.combo = min(9, self.combo + 1)
        self.combo_t = 4.0

    def award(self, pts, label, col, y=None):
        pts *= self.combo
        self.score += pts
        self.text.add(W / 2, H - 470 if y is None else y, "%s +%d" % (label, pts), col, 3, 0.9)

    # ---------------------------------------------------------------- update
    def step(self, dt, touch):
        self.t += dt
        self.parts.tick(dt)
        self.sparks.tick(dt)
        self.debris.tick(dt)
        self.text.tick(dt)
        for k in ("gate_flash", "zone_banner", "bump", "lap_banner", "wx_banner", "cheer", "scared",
                  "dizzy", "pop", "flash"):
            v = getattr(self, k)
            if v > 0:
                setattr(self, k, max(0.0, v - dt))
        if self.bubble:
            self.bubble[1] -= dt
            if self.bubble[1] <= 0:
                self.bubble = None
        self.step_flyers(dt)
        self.car_sounds()
        self.spring(dt)
        if self.count > 0:
            prev = int(self.count)
            self.count -= dt
            if int(self.count) != prev and self.count > 0:
                self.kit.buzz.pulse(20, 0.4)
                self.kit.fx("bip", 0.5)
            elif prev == 0 and self.count <= 0:
                self.kit.fx("bip", 0.6, 12)        # go
            if self.count > 0.2:
                return
        tl = self.track_len
        if self.ending > 0:
            self.ending -= dt
            self.speed = max(0.0, self.speed - MAXV * dt * 0.8)
            self.pos = (self.pos + self.speed * dt) % tl
            if self.dmg >= 100 and rnd() < 0.6:
                self.engine_smoke(1.0)
            if self.ending <= 0:
                self.over = True
            return
        self.update_weather(dt)
        self.hit_cd = max(0.0, self.hit_cd - dt)
        self.combo_t -= dt
        if self.combo_t <= 0:
            self.combo = 1
        self.dt = dt
        pos_old = self.pos
        pz_old = (self.pos + PLAYER_Z) % tl
        if self.wreck > 0:
            self.step_wreck(dt)
        else:
            self.drive(dt, touch)
            if self.ending > 0:
                return
        pz = (self.pos + PLAYER_Z) % tl
        if self.pos < pos_old:
            self.new_lap()
        self.step_traffic(dt, pz_old, pz)
        self.step_cop(dt)
        self.dist += self.speed * dt
        self.score += int(self.speed * dt / 40)
        sp = self.speed / MAXV
        self.sky_x += self.curve[self.seg_at(pz)] * sp * dt * 60
        self.time_left -= dt
        self.lap_t += dt
        if self.dmg > 45:
            self.engine_smoke(self.dmg / 100.0)
            if not self.smoke_said:
                self.smoke_said = True
                self.say("smoke", 2)
        self.check_gates()
        if 0 < self.time_left < 8:
            self.say("hurry", 1, 0.01)
        if sp < 0.35 and self.wreck <= 0:
            self.slow_t += dt
            if self.slow_t > 4:
                self.say("slow", 1)
                self.slow_t = 0.0
        else:
            self.slow_t = 0.0
        if self.time_left <= 0:
            self.time_left = 0
            self.finish("TIME UP")

    def car_sounds(self):
        """The sounds that go on: the engine by its revs, the tyres by how
        far they slide, the siren by how near the police car is."""
        kit = self.kit
        sp = self.speed / MAXV
        g = self.gear
        lo = SHIFT[g - 1] if g > 0 else 0.0
        hi = SHIFT[g] if g < 4 else 1.1
        rev = clamp((sp - lo) / (hi - lo), 0.0, 1.0)      # how far up this gear
        if self.wreck > 0 or self.ending > 0:
            rev *= 0.3
        # semitones over the idle; every gear starts a little higher than the last
        kit.loop(1, "engine", 0.14 + 0.1 * rev + (0.05 if self.boost > 0 else 0.0), 2 + 10 * rev + 1.5 * g)
        slide = 0.0
        if not self.air and sp > 0.3 and self.ending <= 0:
            slide = max(0.0, abs(self.da) - 0.2) * 1.2 + max(0.0, self.slide - 1.0) * 0.25
            if self.wreck > 0:
                slide = max(slide, sp)                    # spinning
            slide *= 1 - 0.6 * max(self.wet, self.snowy)  # wet tyres hiss, they do not squeal
        kit.loop(2, "skid", min(0.3, slide * 0.4), -3 + 5 * sp)
        if self.cop is not None:
            kit.loop(3, "siren", clamp(0.3 - self.cop[0] / (SEG * 60.0), 0.05, 0.28))

    def finish(self, why):
        self.end_text = why
        self.ending = 2.4
        self.wreck = 0.0
        self.kit.buzz.pulse(150, 1.0)
        self.kit.fx("lost", 0.6)
        self.say("wreck", 3)

    def new_lap(self):
        if self.lap_t > 5 and (self.best_lap == 0 or self.lap_t < self.best_lap):
            self.best_lap = self.lap_t
        self.lap += 1
        self.lap_t = 0.0
        self.lap_banner = 2.5
        self.lap_wx = None
        self.score += 5000 * self.lap
        if len(self.cars) < 34:
            self.add_traffic(5)
        for s in self.knocked:
            s[3] = s.pop()
        self.knocked = []

    def check_gates(self):
        cur = self.seg_at(self.pos + PLAYER_Z)
        z = self.zones[cur]
        if z != self.zone:
            self.zone = z
            self.zone_banner = 2.5
        gate = self.gates[self.gate_i]
        if gate <= cur < gate + 40:
            bonus = self.gate_bonus(self.gate_i)
            self.gate_i = (self.gate_i + 1) % len(self.gates)
            self.time_left += bonus
            self.gate_flash = 1.2
            self.score += 1000
            self.text.add(W / 2, 700, "+%ds" % int(bonus + 0.5), 0xFFD23F, 6, 1.4)
            if self.dmg > 0:
                fix = min(self.dmg, 15.0)
                self.dmg -= fix
                if fix >= 3:
                    self.text.add(W / 2, 790, "REPAIR -%d%%" % int(fix), 0x2BFF88, 3, 1.4)
                if self.dmg < 40:
                    self.smoke_said = False
            if self.mess > 0:
                self.mess = max(0.0, self.mess - 0.5)
            self.kit.buzz.pulse(40, 0.7)
            self.kit.fx("gate", 0.5)
            self.say("check", 1, 0.35)

    # ---------------------------------------------------------------- weather
    def update_weather(self, dt):
        kind, k = self.forecast(self.zone)
        if kind == self.wkind:
            self.wint += clamp(k - self.wint, -dt * 0.25, dt * 0.25)
        else:
            self.wint -= dt * 0.35
            if self.wint <= 0:
                self.wint = 0.0
                self.wkind = kind
                if kind != CLEAR:
                    if kind == RAIN:
                        self.wx_text = "STORM" if k > 0.85 else "RAIN"
                    else:
                        self.wx_text = "BLIZZARD" if k > 0.85 else "SNOWFALL"
                    self.wx_banner = 2.5
                    self.wx_say = 2.5
        rain = self.wint if self.wkind == RAIN else 0.0
        snow = self.wint if self.wkind == SNOW else 0.0
        self.wet += clamp(rain - self.wet, -dt * 0.08, dt * 0.3)     # dries slowly
        self.snowy += clamp(snow - self.snowy, -dt * 0.1, dt * 0.25)
        if self.wx_say > 0:
            self.wx_say -= dt
            if self.wx_say <= 0:
                if self.wkind == SNOW and self.zone == 2:
                    self.say("sandsnow", 2)
                else:
                    self.say("rain" if self.wkind == RAIN else "snow", 2)
        # wind comes in gusts in the snow
        self.gust_t -= dt
        if self.gust_t <= 0:
            self.gust_t = uniform(2.5, 6.0)
            self.wind_to = uniform(-1.0, 1.0) * snow + uniform(-0.3, 0.3) * rain
        self.wind += (self.wind_to - self.wind) * min(1.0, dt * 1.5)
        if snow > 0.2:
            self.snowpile = min(1.0, self.snowpile + dt * 0.04 * snow)
        elif self.snowpile > 0:
            self.snowpile = max(0.0, self.snowpile - dt * 0.05)
        # thunderstorms
        if rain > 0.75:
            self.bolt_cd -= dt
            if self.bolt_cd <= 0:
                self.bolt_cd = uniform(5.0, 12.0)
                self.flash = 0.35
                x = uniform(80, W - 80)
                pts = [(x, 0.0)]
                y = 0.0
                while y < HY - 160:
                    y += uniform(30, 60)
                    x += uniform(-50, 50)
                    pts.append((x, y))
                self.bolt = pts
                self.thunder = uniform(0.5, 1.4)
        if self.thunder > 0:
            self.thunder -= dt
            if self.thunder <= 0:
                self.kit.buzz.pulse(260, 1.0)
                self.kit.fx("thunder", 0.8)
                self.kit.shake.kick(5)
                self.scared = max(self.scared, 0.8)
                self.say("storm", 2, 0.6)

    def hazard_at(self, i, x):
        """The puddle, ice or oil under the car, if any (and if the weather
        makes it one): 1 puddle, 2 ice, 3 oil."""
        N = self.N
        for h in self.hazards:
            if (i - h[0]) % N < h[3] and abs(x - h[1]) < h[2] + 0.12:
                if h[4]:
                    return 3
                if self.snowy > 0.35:
                    return 2
                if self.wet > 0.35:
                    return 1
        return 0

    # ---------------------------------------------------------------- driving
    def drive(self, dt, touch):
        tl = self.track_len
        v = self.speed
        sp = v / MAXV
        pz = self.pos + PLAYER_Z
        i = self.seg_at(pz)
        curve = self.curve[i]
        zone = self.zones[i]
        ax = abs(self.x)
        off = ax > KERB
        kerb = 1.0 < ax <= KERB
        vname, vgrip, vdrag, vcol = VERGE[zone]
        if self.snowy > 0.4:
            vdrag += 0.5 * self.snowy
            vcol = 0xF4F8FF
        # grip: tyres on dry asphalt are 1
        if off:
            G = vgrip * (1 - 0.35 * self.wet) * (1 - 0.2 * self.snowy)
        else:
            G = 1.0 - 0.32 * self.wet - 0.5 * self.snowy
        hz = 0 if off else self.hazard_at(i, self.x)
        if hz:
            G = min(G, (0.15, 0.1, 0.2)[hz - 1])
        G *= 1 - 0.15 * self.dmg / 100
        if G < 0.08:
            G = 0.08

        # up and down: the car follows the road unless the road falls away
        # faster than gravity can pull it down (a crest at speed)
        ys = self.ys
        N = self.N
        ry = self.road_y(pz)
        slope = (ys[i + 1] - ys[i]) / SEG
        if self.air:
            self.air_t += dt
            self.air_v -= GRAV * dt
            self.car_y += self.air_v * dt
            if self.car_y <= ry:
                self.land(slope * v - self.air_v)
        else:
            j0 = (i - 1) % N
            j2 = (i + 1) % N
            kappa = ((ys[j2 + 1] - ys[j2]) - (ys[j0 + 1] - ys[j0])) / (2 * SEG * SEG)
            self.car_y = ry
            if v * v * kappa < -GRAV and sp > 0.3:
                self.air = True
                self.air_t = 0.0
                self.air_v = slope * v
                self.cheer = 1.0
                self.say("air", 1, 0.5)
        air = self.air

        # the finger: where across the road to go, and gas or brake
        down = touch.down
        flick = 0.0
        if down:
            u = clamp((touch.x - W / 2) / (W / 2), -1.0, 1.0)
            au = abs(u)
            tgt = au * 1.15 if au < 0.8 else 0.92 + (au - 0.8) * 6.5
            tgt = tgt if u >= 0 else -tgt
            if self.touching:
                flick = (tgt - self.target) / dt
            self.target = tgt
        self.touching = down

        # engine, gears and brakes
        top = MAXV * (1 - 0.22 * self.dmg / 100) * (1.15 if self.boost > 0 else 1.0)
        if off:
            top = min(top, MAXV * 0.55)
        if self.boost > 0:
            self.boost -= dt
        gear = self.gear
        while gear < 4 and sp >= SHIFT[gear]:
            gear += 1
        while gear > 0 and sp < SHIFT[gear - 1] - 0.06:
            gear -= 1
        if gear > self.gear and down:
            self.shift = 0.12
            self.pop = 0.18
            self.car3d.kick(pitch=-0.5)
            self.kit.buzz.pulse(12, 0.3)
            self.kit.fx("hit", 0.3, -7)
        self.gear = gear
        if not air:
            if down:
                if self.shift > 0:
                    self.shift -= dt
                elif v < top:
                    pull = PULL[gear] * MAXV * (0.45 + 0.55 * min(1.0, G * 1.4))
                    if self.boost > 0:
                        pull += 0.3 * MAXV
                    v += pull * dt
                else:
                    v -= (v - top) * 2.0 * dt
            else:
                v -= MAXV * (0.22 + 0.38 * (0.35 + 0.65 * G)) * dt
            v -= v * 0.05 * dt
            if off:
                v -= v * vdrag * dt
        v = clamp(v, 0.0, MAXV * 1.2)
        sp = v / MAXV

        # across the road: the tyres give what grip allows, the bend pushes
        # the car out with the square of the speed, the rest is a slide
        cf = sp * sp * curve * CF_K
        self.cf = cf
        short = 0.0
        if not air:
            # the car does not take a bend by itself: it runs wide of where
            # the finger points, less so with the tail out into the bend
            wide = UNDER * curve * sp * sp
            if self.da * curve > 0:
                wide *= 1 - min(0.5, abs(self.da))
            want = clamp((self.target - wide - self.x) * 5.0, -2.6, 2.6) * (0.35 + 0.65 * sp) * min(1.0, sp * 5)
            need = want + cf
            cap = G * (4.0 - 2.0 * sp) * (1 + 0.6 * min(0.7, abs(self.da)))
            got = clamp(need, -cap, cap)
            self.vx += (got - self.vx) * min(1.0, dt * (2 + 7 * G))
            short = need - got
        self.x += (self.vx - cf) * dt
        self.x += self.wind * 0.12 * self.snowy * sp * dt

        # the slip angle: a bend taken too fast and a flick of the finger
        # swing the tail out; the driver catches it (less so on low grip,
        # and not while the finger holds the car into the slide)
        dav = self.dav
        # the bend being driven into: this segment's, or the one just ahead
        bend = self.curve[(i + 10) % N]
        if abs(curve) > abs(bend):
            bend = curve
        if not air and sp > 0.3:
            dav += short * 4.0 * sp * dt
            if abs(flick) > 5 and sp > 0.5 and flick * bend > 0 and abs(bend) > 0.8:
                # a swipe into the bend throws the tail out (a swipe back
                # out of it is just steering)
                dav += clamp(flick * 0.06, -2.5, 2.5) * sp * (1.5 - 0.6 * G)
            noise = (9.0 if off else 0.0) + 3.0 * self.snowy + (12.0 if hz else 0.0)
            if noise:
                dav += uniform(-1, 1) * noise * sp * dt
        # holding the finger on the inside of a bend holds a drift into it
        da = self.da
        aim = 0.0
        if (down and not air and sp > 0.45 and abs(bend) > 0.8 and da * bend > 0 and abs(da) > 0.15
                and (self.target - self.x) * da > -0.3 * abs(da)):
            aim = (0.3 + 0.08 * abs(bend)) * (1 if da > 0 else -1)
            spring = 4.0 * G + 1.0
        else:
            spring = 11.0 * G + 1.0
        dav -= (spring * (da - aim) + 5.0 * dav) * dt
        self.dav = dav
        self.da += dav * dt
        if abs(self.da) > 1.2 and sp > 0.3 and not air:
            self.speed = v
            self.start_spin()
            return

        drifting = abs(self.da) > 0.3 and sp > 0.4 and not air and not off
        if drifting:
            self.drift_t += dt
            self.drift_pts += dt * sp * 700
            v -= v * 0.10 * abs(self.da) * dt
        elif self.drift_t > 0 and (abs(self.da) < 0.18 or off or air):
            self.end_drift(not off)
        self.speed = v

        # the look of it: the nose points into the bend and the slide
        yaw = clamp(self.vx * 0.3 + curve * sp * 0.13 + self.da * 0.9, -1.0, 1.0)
        self.lean += (yaw - self.lean) * min(1.0, dt * 8)
        self.slide = abs(short) + abs(self.da) * 2.5
        if not air:
            if (drifting or self.slide > 1.0) and sp > 0.35:
                self.smoke(min(1.0, abs(self.da) + self.slide * 0.3))
            if (drifting or not down and sp > 0.5 and G < 0.7) and self.snowy < 0.3 and self.wet < 0.5:
                self.lay_mark(pz, True)
            elif self.snowy > 0.3:
                self.lay_mark(pz, False)
            if self.wet > 0.3 and sp > 0.3 and rnd() < self.wet * 0.5:
                # spray off the back wheels
                cx = self.car_x()
                side = 1 if rnd() < 0.5 else -1
                self.parts.add(cx + side * 160 + uniform(-20, 20), H - 96, side * uniform(40, 160), uniform(-90, -20),
                               0.45, 0xB8C4D4, uniform(20, 34), 5)

        # puddles and ice
        if hz and sp > 0.4 and not air:
            if not self.in_hz:
                self.dav += (1 if rnd() < 0.5 else -1) * 0.7 * sp
                cx = self.car_x()
                self.car3d.kick(roll=uniform(-1.0, 1.0), bounce=-40)
                if hz == 1:
                    self.debris.burst(cx, H - 120, 0xB8D0F0, 26, 700, 0.8, 5, 1, 2.4, -1.5708)
                    self.kit.shake.kick(5)
                    self.say("splash", 2)
                else:
                    self.say("slide", 2)
                self.kit.buzz.pulse(40, 0.5)
                self.kit.fx("whoosh", 0.45, -5)
            self.in_hz = True
        else:
            self.in_hz = False

        # kerbs rumble, the verge grabs and throws things
        self.surface(dt, sp, off, kerb, air, vcol)

        self.x = clamp(self.x, -2.6, 2.6)
        pz_old = pz % tl
        self.pos = (self.pos + self.speed * dt) % tl
        pz = (self.pos + PLAYER_Z) % tl
        if ax > 1.0 and not (air and self.car_y - ry > 250):
            self.check_props(pz_old, pz)

    def surface(self, dt, sp, off, kerb, air, col):
        if air or sp < 0.05:
            self.off_t = 0.0
            return
        if kerb and sp > 0.2:
            self.kerb_t -= dt
            if self.kerb_t <= 0:
                self.kerb_t = 0.07
                self.kit.buzz.pulse(14, 0.3)
                self.kit.fx("hit", 0.2, -10)
                self.car3d.kick(roll=uniform(-0.5, 0.5) * sp, bounce=uniform(-25, 25) * sp)
            self.kit.shake.kick(1.5)
        if not off:
            self.off_t = 0.0
            return
        if self.off_t == 0 and sp > 0.7:
            # arriving fast: the car bottoms out
            self.dmg = min(100.0, self.dmg + 2)
            self.car3d.kick(pitch=-2.0, bounce=-220)
            self.kit.shake.kick(14)
            self.kit.buzz.pulse(60, 0.9)
            self.kit.fx("bump", 0.6)
            self.bump = 0.3
            self.sparks.burst(self.car_x(), H - 110, 0xFFC040, 70, 700, 0.6, 1.6, -1.5708)
            self.text.add(self.car_x(), H - 430, "CLONK!", 0xFFFFFF, 3, 0.6)
        self.off_t += dt
        cx = self.car_x()
        for _ in range(1 + int(sp * 3)):
            side = 1 if rnd() < 0.5 else -1
            self.debris.add(cx + side * 150 + uniform(-30, 30), H - 110, side * uniform(60, 320),
                            uniform(-900, -300) * (0.4 + sp), uniform(0.4, 0.8), scale(col, uniform(0.6, 1.0)),
                            uniform(4, 9), 1)
        if rnd() < 0.2 + 0.6 * sp:
            self.parts.add(cx + uniform(-170, 170), H - 120, uniform(-90, 90), uniform(-170, -60),
                           uniform(0.5, 0.9), scale(col, 0.85), uniform(26, 46), 5)
        self.kit.shake.kick(2 + 7 * sp)
        if rnd() < 0.3:
            self.car3d.kick(uniform(-1.2, 1.2) * sp, uniform(-1.4, 1.4) * sp, uniform(-70, 70) * sp)
        self.kerb_t -= dt
        if self.kerb_t <= 0:
            self.kerb_t = 0.09
            self.kit.buzz.pulse(25, 0.3 + 0.5 * sp)
            self.kit.fx("hit", 0.15 + 0.15 * sp, -14)
        if self.off_t > 0.5:
            self.say("dirt", 1)

    def land(self, impact):
        self.air = False
        self.car_y = self.road_y(self.pos + PLAYER_Z)
        t = self.air_t
        self.air_v = 0.0
        if t > 0.35:
            pts = int(t * 1500)
            self.award(pts, "AIR %.1fs" % t, 0x22E1FF)
            self.add_combo()
        self.bump = 0.25
        self.car3d.kick(pitch=-min(3.0, impact / 1500), bounce=-min(260.0, 40 + impact / 20))
        if impact > 2500:
            self.kit.shake.kick(10 + impact / 600)
            self.kit.buzz.pulse(70, 1.0)
            self.kit.fx("bump", 0.8, -4)
            self.sparks.burst(self.car_x(), H - 110, 0xFFC040, 90, 800, 0.6, 1.4, -1.5708)
            self.dmg = min(100.0, self.dmg + impact / 1500)
            self.snowpile *= 0.3
            self.say("land", 1, 0.6)
        else:
            self.kit.shake.kick(4)
            self.kit.buzz.pulse(30, 0.5)
            self.kit.fx("bump", 0.45)

    def end_drift(self, ok):
        t = self.drift_t
        if ok and t > 0.8:
            self.boost = min(1.8, 0.5 + t * 0.5)
            self.award(int(self.drift_pts), "DRIFT", 0xFF2BD6)
            self.text.add(W / 2, H - 520, "BOOST!", 0x22E1FF, 4, 0.8)
            self.add_combo()
            self.cheer = 1.2
            self.say("drift", 1, 0.6)
            self.kit.buzz.pulse(40, 0.6)
            self.kit.fx("power", 0.45, -5)
        self.drift_t = 0.0
        self.drift_pts = 0.0

    def lay_mark(self, pz, dark):
        if pz - self.mark_z < SEG * 0.5 and pz >= self.mark_z:
            return
        new = pz - self.mark_z > SEG * 1.6 or pz < self.mark_z
        self.mark_z = pz
        m = self.marks
        if len(m) >= 90:
            m.pop(0)
        m.append((pz, self.x, new, dark))

    def smoke(self, k):
        """Tyre smoke from both rear wheels while the car slides."""
        if rnd() > 0.35 + 0.6 * k:
            return
        if self.air:
            return
        out = -1 if self.da > 0 else 1      # the tail swings out of the bend
        x = self.car_x()
        col = 0xE8ECF2 if self.snowy > 0.3 else 0xC8C4D0
        for side in (-1, 1):
            self.parts.add(x + side * 175 + uniform(-14, 14), H - 112, out * uniform(80, 260) + side * 30,
                           uniform(-150, -40), uniform(0.5, 0.8), col, uniform(18, 30) * (0.6 + k), 5)
        if rnd() < 0.08:
            self.kit.buzz.pulse(15, 0.35)

    def engine_smoke(self, k):
        if rnd() > 0.15 + 0.5 * k:
            return
        x = self.car_x() + uniform(-30, 30)
        y = H - 104 - self.lift() - 250
        col = 0x8A8A90 if k < 0.75 else 0x2A2A30
        self.parts.add(x, y, uniform(-40, 40) + self.cf * 60, uniform(-220, -120), uniform(0.7, 1.2),
                       col, uniform(10, 18) * (0.6 + k), 5)

    # ---------------------------------------------------------------- crashes
    def check_props(self, pz_old, pz):
        """Roadside things: check every segment passed this frame, so
        nothing is skipped at speed."""
        a = int(pz_old // SEG)
        b = int(pz // SEG)
        if b < a:
            b += self.N
        for i in range(a, b + 1):
            for spr in self.spr.get(i % self.N, ()):
                hw = HIT_W.get(spr[0])
                if hw and spr[3] is not None and abs(self.x - spr[1]) < hw + 0.18:
                    if spr[0] in SOFT:
                        self.knock(spr)
                    else:
                        self.crash(spr)
                        return

    def knock(self, spr):
        """Flowers and beach umbrellas: no harm done (to the car)."""
        kind = spr[0]
        spr.append(spr[3])
        spr[3] = None
        self.knocked.append(spr)
        cx = self.car_x()
        if kind == "umbrella":
            self.flyers.append([cx + uniform(-60, 60), H - 330, uniform(-300, 300), -1300, 1.0, 2.0])
        else:
            for c in (0xFF4A8A, 0xFFE040, 0xFFFFFF, 0xC060FF):
                self.debris.burst(cx, H - 150, c, 8, 650, 1.0, 5, 1, 2.6, -1.5708)
        self.speed *= 0.94
        self.say(kind, 1)

    def crash(self, spr):
        """Hit something solid; how hard depends on how fast."""
        kind, ox = spr[0], spr[1]
        sp = self.speed / MAXV
        side = -1 if self.x < ox else 1        # which way the car bounces off
        cx = self.car_x()
        c0, c1 = CHIPS.get(kind, (0xFFD23F, 0xFFFFFF))
        d = self.debris
        d.burst(cx, H - 260, c0, int(10 + 16 * sp), 900 * (0.4 + sp), 1.0, 9, 2, 2.6, -1.5708)
        d.burst(cx, H - 300, c1, int(6 + 10 * sp), 800 * (0.4 + sp), 1.0, 6, 1, 2.4, -1.5708)
        if kind == "palm":
            d.burst(cx, H - 400, 0x6A3A1A, 3, 500, 1.4, 12, 1, 1.4, -1.5708)   # coconuts
        if kind in ("lamp", "crystal"):
            self.sparks.burst(cx, H - 260, 0xFFF0C0, 90, 900, 0.7)
        self.combo = 1
        self.drift_t = 0.0
        self.drift_pts = 0.0
        self.mess = min(1.0, self.mess + 0.5)
        self.snowpile = 0.0
        self.scared = 1.6
        if sp < 0.28:
            # a thud: the car bounces back toward the road
            self.car3d.kick(pitch=-3.0, roll=side * 1.5, bounce=-160)
            self.speed *= 0.2
            self.vx = side * 1.6
            self.x = ox + side * (HIT_W[kind] + 0.2)
            self.dmg = min(100.0, self.dmg + 4)
            self.kit.shake.kick(10)
            self.kit.buzz.pulse(60, 0.8)
            self.kit.fx("bump", 0.7, 3)
            self.text.add(cx, H - 470, "THUD!", 0xFFD23F, 4, 0.7)
            self.say("thud", 2)
            self.hit_cd = 0.6
            self.check_wrecked()
            return
        big = sp > 0.68
        self.wreck = 2.6 if big else 1.7
        self.wreck_from = self.x
        self.tumble = big
        self.spin_v = side * (8.0 + 6.0 * sp)
        self.roll_v = (9.0 + 6.0 * sp) * side if big else 0.0
        self.speed = min(self.speed, MAXV * (0.5 if big else 0.4))
        self.vx = side * 0.5
        self.da = 0.0
        self.dav = 0.0
        if big:
            self.air = True
            self.air_v = 2600 + 2400 * sp
            self.air_t = 0.0
            self.dizzy = 3.5
            # a wheel comes off and bounces away down the road
            self.debris.add(cx + side * 160, H - 200, side * uniform(200, 420), -1100, 2.2, 0x18181E, 34, 1)
            self.debris.add(cx - side * 120, H - 240, -side * uniform(100, 300), -900, 1.6, 0xC8CCD8, 22, 2, 9.0)
        self.dmg = min(100.0, self.dmg + (20 + 30 * sp if big else 10 + 18 * sp))
        self.kit.shake.kick(30 if big else 22)
        self.kit.buzz.pulse(220 if big else 140, 1.0)
        self.kit.fx("crash", 1.0 if big else 0.8, -3 if big else 0)
        p = self.parts
        self.sparks.burst(cx, H - 200, 0xFFC040, 160 if big else 110, 950, 0.9, 2.8, -1.5708)
        p.burst(cx, H - 200, 0xE0203C, 14, 560, 1.1, 10, 2, 2.6, -1.5708)
        p.add(cx, H - 180, 0, 0, 0.4, 0xFFF0C0, 200 if big else 160, 3)
        self.text.add(cx, H - 470, "WIPEOUT!" if big else "CRASH!", 0xFF3050, 5, 1.0)
        self.say("crash", 3)
        self.check_wrecked()

    def check_wrecked(self):
        if self.dmg >= 100:
            self.dmg = 100.0
            cx = self.car_x()
            self.parts.burst(cx, H - 300, 0xFF7A1A, 40, 700, 1.0, 6, 1, 6.28)
            self.parts.add(cx, H - 260, 0, 0, 0.8, 0xFF9A40, 260, 3)
            self.text.add(W / 2, 760, "ENGINE BLOWN", 0xFF7A1A, 5, 2.0)
            self.finish("WRECKED")

    def start_spin(self):
        """Lost it: the car spins to a stop where it is. No harm done, but
        the time is gone."""
        self.wreck = 1.5
        self.wreck_from = self.x
        self.tumble = False
        self.spin_v = (1 if self.da > 0 else -1) * (7.0 + 6.0 * self.speed / MAXV)
        self.roll_v = 0.0
        self.da = 0.0
        self.dav = 0.0
        self.drift_t = 0.0
        self.drift_pts = 0.0
        self.combo = 1
        self.scared = 1.5
        self.kit.buzz.pulse(90, 0.8)
        self.kit.fx("whoosh", 0.5, -8)
        self.text.add(self.car_x(), H - 470, "SPIN!", 0xFF8A3D, 4, 0.8)
        self.say("spin", 2)

    def step_wreck(self, dt):
        tl = self.track_len
        self.wreck -= dt
        self.speed *= math.exp(-dt * 2.6)
        self.pos = (self.pos + self.speed * dt) % tl
        self.x += self.vx * dt
        self.vx *= math.exp(-dt * 2)
        self.spin_a += self.spin_v * dt
        self.spin_v *= math.exp(-dt * 1.4)
        self.roll += self.roll_v * dt
        ry = self.road_y(self.pos + PLAYER_Z)
        if self.air:
            self.air_v -= GRAV * dt
            self.car_y += self.air_v * dt
            if self.car_y <= ry:
                # hits the ground and bounces once, a little
                self.car_y = ry
                if self.air_v < -1500:
                    self.air_v = -self.air_v * 0.35
                    self.roll_v *= 0.4
                    self.car3d.kick(pitch=-2.0, bounce=-200)
                    self.kit.shake.kick(16)
                    self.kit.buzz.pulse(80, 1.0)
                    self.kit.fx("bump", 0.7, -5)
                    cx = self.car_x()
                    self.sparks.burst(cx, H - 110, 0xFFC040, 80, 750, 0.6, 1.4, -1.5708)
                    self.debris.burst(cx, H - 150, 0xE0203C, 8, 500, 1.0, 8, 2, 2.4, -1.5708)
                else:
                    self.air = False
                    self.air_v = 0.0
        else:
            self.car_y = ry
            # roll back onto the wheels
            r = round(self.roll / 6.2832) * 6.2832
            self.roll += (r - self.roll) * min(1.0, dt * 8)
            self.roll_v = 0.0
        if rnd() < 0.6:
            self.smoke(0.8)
        if not self.air and self.car3d.upright() < 0.6 and self.speed > MAXV * 0.05:
            # sliding on its roof or its side: metal on the road
            self.sparks.burst(self.car_x() + uniform(-120, 120), H - 120, 0xFFB040, 12, 500, 0.5, 2.0, -1.5708)
        # in the last 0.6 s the car is put back on the road, facing ahead
        if self.wreck < 0.6:
            dest = clamp(self.wreck_from, -0.7, 0.7)
            self.x += (dest - self.x) * min(1.0, dt * 6)
            a = round(self.spin_a / 6.2832) * 6.2832
            self.spin_a += (a - self.spin_a) * min(1.0, dt * 10)
            self.spin_v = 0.0
        self.time_left -= dt
        if self.wreck <= 0:
            self.wreck = 0.0
            self.spin_a = 0.0
            self.roll = 0.0
            self.lean = 0.0
            self.vx = 0.0
            self.hit_cd = 1.0
            self.air = False
            self.car_y = ry
            self.tumble = False
        if self.time_left <= 0:
            self.time_left = 0
            self.finish("TIME UP")

    def step_flyers(self, dt):
        keep = []
        for f in self.flyers:
            f[3] += 1600 * dt
            f[0] += f[2] * dt
            f[1] += f[3] * dt
            f[4] *= math.exp(-dt * 0.9)
            f[5] -= dt
            if f[5] > 0:
                keep.append(f)
        self.flyers = keep

    # ---------------------------------------------------------------- traffic
    def step_traffic(self, dt, pz_old, pz):
        tl = self.track_len
        near = []
        chase = None
        lane_rate = 0.05 + 0.03 * self.lap
        for c in self.cars:
            before = (c[_Z] - pz_old) % tl
            # signal, then change lanes
            if c[_BL] > 0:
                c[_BL] -= dt
                if c[_BL] < 1.0:
                    d = c[_TG] - c[_LX]
                    c[_LX] += clamp(d, -0.8 * dt, 0.8 * dt)
            elif rnd() < dt * lane_rate:
                k = LANES.index(c[_TG]) if c[_TG] in LANES else 1
                k = clamp(k + (1 if rnd() < 0.5 else -1), 0, 2)
                if LANES[k] != c[_TG]:
                    c[_TG] = LANES[k]
                    c[_BL] = 1.8
            if c[_HK] > 0:
                c[_HK] -= dt
            want = c[_VB]
            if c[_HZ] > 0:
                c[_HZ] -= dt
                want *= 0.35
            c[_V] += (want - c[_V]) * min(1.0, dt * 0.8)
            c[_BR] = 1 if c[_V] > want + 200 else 0
            c[_Z] = (c[_Z] + c[_V] * dt) % tl
            gap = (c[_Z] - pz) % tl
            if gap < DRAW * SEG:
                near.append(c)
            if before < tl / 4 and gap > tl * 3 / 4:
                if self.passed(c):
                    chase = (c, "SPEEDING!")
            elif (gap < SEG * 1.2 and abs(self.x - c[_LX]) < 0.5 and self.speed > c[_V]
                  and self.hit_cd <= 0 and self.wreck <= 0
                  and not (self.air and self.car_y - self.road_y(pz) > 300)):
                self.bump_car(c)
                if TRAFFIC[c[_ST]][0] == "police":
                    chase = (c, "POLICE!")
        # in view, a car brakes for the one in front in its lane
        for a in near:
            for b in near:
                if a is not b and (b[_Z] - a[_Z]) % tl < SEG * 4 and abs(a[_LX] - b[_LX]) < 0.45:
                    if a[_V] > b[_V]:
                        a[_V] = b[_V]
                        a[_BR] = 1
        if chase and self.cop is None and self.ending <= 0:
            self.start_chase(*chase)

    def passed(self, c):
        self.score += 100
        sp = self.speed / MAXV
        close = abs(self.x - c[_LX]) < 0.62 and sp > 0.55
        self.kit.fx("whoosh", 0.5 if close else 0.3, 4 if close else 0)
        if close:
            self.award(250, "CLOSE CALL", 0x22E1FF, H - 440)
            self.add_combo()
            self.scared = 0.6
            self.say("near", 1, 0.5)
        else:
            self.text.add(W / 2, H - 440, "OVERTAKE", 0x05D9E8, 3, 0.7)
        # flat out past a police car: now and then it comes after you
        return TRAFFIC[c[_ST]][0] == "police" and sp > 0.9 and rnd() < 0.5

    def bump_car(self, c):
        """Contact with traffic: a glancing touch knocks the car sideways and
        grinds sparks; running into the back of one is a proper hit."""
        side = 1 if self.x >= c[_LX] else -1
        glancing = abs(self.x - c[_LX]) > 0.28
        rel = (self.speed - c[_V]) / MAXV
        cx = self.car_x()
        c[_HK] = 1.4
        if glancing:
            self.car3d.kick(roll=-side * 1.6, bounce=-40)
            self.vx = side * 2.4
            self.speed *= 0.9
            self.dmg = min(100.0, self.dmg + 2 + 6 * rel)
            self.kit.shake.kick(6)
            self.kit.buzz.pulse(30, 0.6)
            self.kit.fx("bump", 0.6, 4)
            sx = cx - side * 170
            self.sparks.burst(sx, H - 170, 0xFFC040, 80, 760, 0.55, 1.4, 3.1416 if side > 0 else 0.0)
            c[_TG] = clamp(c[_LX] - side * 0.66, -0.66, 0.66)
            c[_BL] = 1.0
            self.say("bump", 2)
        else:
            self.speed = min(self.speed, c[_V] * 0.8)
            c[_V] = min(MAXV * 0.8, c[_V] + rel * MAXV * 0.6)
            c[_HZ] = 3.0
            self.car3d.kick(pitch=-2.5, bounce=-120)
            self.vx = side * 1.2
            self.bump = 0.25
            self.dmg = min(100.0, self.dmg + 6 + 30 * rel)
            self.kit.shake.kick(11 + 14 * rel)
            self.kit.buzz.pulse(60, 0.9)
            self.kit.fx("crash", 0.55, 4)
            self.sparks.burst(cx, H - 250, 0xFFC040, 70, 650, 0.55, 1.8, -1.5708)
            self.debris.burst(cx, H - 260, TRAFFIC[c[_ST]][1], 8, 500, 0.9, 7, 2, 2.4, -1.5708)
            self.scared = 1.0
            self.say("crash" if rel > 0.4 else "bump", 3 if rel > 0.4 else 2)
            if rel > 0.45:
                self.combo = 1
                self.da = 0.9 * side
                self.dav = 3.0 * side
        self.hit_cd = 0.6
        self.text.add(cx, H - 470, "BUMP!", 0xFFD23F, 3, 0.5)
        self.check_wrecked()

    def start_chase(self, c, why):
        if c in self.cars:
            self.cars.remove(c)
        self.cop = [SEG * 10.0, self.speed * 0.85, 0.0, 0.0, c]
        self.text.add(W / 2, 330, why, 0xFF3050, 5, 1.4)
        self.say("cop", 2)
        self.kit.buzz.pulse(40, 0.6)

    def step_cop(self, dt):
        cop = self.cop
        if cop is None:
            return
        cop[2] += dt
        want = MAXV * min(0.95, 0.87 + 0.02 * self.lap)
        cop[1] += clamp(want - cop[1], -MAXV * dt, MAXV * 0.3 * dt)
        cop[0] += (self.speed - cop[1]) * dt
        if cop[0] < SEG * 0.8:
            # pulled over
            self.time_left = max(0.5, self.time_left - 5)
            self.speed *= 0.3
            self.text.add(W / 2, 640, "BUSTED! -5s", 0xFF3050, 6, 1.6)
            self.say("busted", 3)
            self.kit.buzz.pulse(120, 1.0)
            self.kit.fx("lost", 0.5, 5)
            self.end_chase()
        elif cop[0] > SEG * 35 or cop[2] > 25:
            cop[3] += dt
            if cop[3] > 1.0:
                if cop[2] <= 25:
                    self.award(2500, "LOST THEM", 0x2BFF88, 330)
                    self.add_combo()
                    self.say("lost", 2)
                self.end_chase()
        else:
            cop[3] = 0.0

    def end_chase(self):
        c = self.cop[4]
        self.cop = None
        c[_Z] = (self.pos + PLAYER_Z + self.track_len / 2) % self.track_len
        c[_V] = c[_VB]
        self.cars.append(c)

    # ---------------------------------------------------------------- draw
    def draw(self):
        fb = self.fb
        a = self.art
        z = self.zone
        N = self.N
        base = int(self.pos // SEG)
        pct = (self.pos % SEG) / SEG
        ys = self.ys
        bi = base % N
        wk = self.wint
        rainy = wk if self.wkind == RAIN else 0.0

        # sky, the sun (it pans as you turn and dips over crests), horizon
        fb.blit(a.sky[z], 0, 0)
        sun_x = W / 2 - 250 * math.sin(self.sky_x / 900.0)
        slope = (ys[bi + 1] - ys[bi]) / SEG
        sun_y = HY - 150 + clamp(slope * 90, -60, 60)
        if wk < 0.5 or self.wkind == CLEAR:
            fb.blit(a.sun_glow[z], int(sun_x) - 230, int(sun_y) - 230, 2)
            fb.blit(a.sun[z], int(sun_x) - 170, int(sun_y) - 170, 1)
        mx = -int(self.sky_x) % (W * 2)
        fb.blit(a.back[z], mx - W * 2, HY - 228, 1)
        fb.blit(a.back[z], mx, HY - 228, 1)
        if z == 0 and wk < 0.3:
            # the sun's reflection glittering on the sea
            for i in range(9):
                gy = HY - 40 + i * 4
                gw = int((26 + 9 * i) * (0.6 + 0.4 * math.sin(self.t * 7 + i * 1.7)))
                fb.rect(int(sun_x) - gw // 2, gy, gw, 2, 0xFFE0B0)
        if wk > 0.02 and self.wkind != CLEAR:
            # overcast: the sky greys over, the clouds come down
            fb.blend(0, 0, W, HY, 0x2A3040 if rainy else 0xB4BCC8, int((175 if rainy else 205) * wk))
            if wk > 0.25:
                cl = a.rain_clouds if rainy else a.snow_clouds
                cy = int(-300 + 300 * min(1.0, (wk - 0.25) * 2))
                cx = -int(self.sky_x * 1.3) % (W * 2)
                fb.blit(cl, cx - W * 2, cy, 1)
                fb.blit(cl, cx, cy, 1)
        if self.flash > 0.2 and self.bolt:
            pts = self.bolt
            for i in range(len(pts) - 1):
                fb.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], 0xE0E8FF, 4)
            fb.glow(pts[-1][0], pts[-1][1], 120, 0x8090FF, 200)

        # the road
        lift = self.car_y - self.road_y(self.pos + PLAYER_Z)
        cam_y = CAM_H + ys[bi] + (ys[bi + 1] - ys[bi]) * pct + 0.55 * max(0.0, lift)
        v = self.variant()
        flags = GRIDMASK | (TRACKS if v else 0)
        fogk = 1.0 + 1.4 * wk if self.wkind != CLEAR else 1.0
        top = fb.road(self.curve, ys, self.zones, PAL[v][z], flags, self.proj, self.pos,
                      self.x * RW, cam_y, fogk, ROADK)
        if top > HY:
            # beyond the last stretch of road: haze up to the horizon
            fb.rect(0, HY, W, top - HY, PAL_HAZE[v][z])
            fb.blend(0, HY - 4, W, 4, 0xFFFFFF, 60)
        self.draw_hazards(fb, base)
        self.draw_marks(fb, base)

        # sprites and traffic, far to near
        proj = self.proj
        by_seg = {}
        tl = self.track_len
        for c in self.cars:
            d = (c[_Z] - self.pos) % tl
            n = int(d // SEG)
            if n < DRAW:
                by_seg.setdefault(n, []).append(c)
            else:
                c[_SW] = 0
        spr = self.spr
        sblit = fb.sblit
        K = RW * PS
        for n in range(DRAW - 1, 0, -1):
            o = n * 4
            s1 = proj[o]
            sx = proj[o + 1]
            sy = proj[o + 2]
            clip = proj[o + 3]
            ss = spr.get((base + n) % N)
            if ss:
                for s in ss:
                    w = s1 * s[4]
                    img = s[3]
                    if w < 3 or img is None:
                        continue
                    h = w * s[5]
                    if sy - h >= clip:
                        continue
                    x = sx + s1 * s[1] * K
                    sblit(img, int(x - w * s[6]), int(sy - h), int(w), int(h), 1, int(clip))
                    if s[7]:
                        self.sprite_extra(fb, s, x, sy, w, h, clip)
            cs = by_seg.get(n)
            if cs:
                for c in cs:
                    self.draw_traffic(fb, c, s1, sx, sy, clip)

        if z == 2 and self.wkind == CLEAR and gamekit.vfx:
            # heat haze over the desert road toward the horizon
            gamekit.vfx.shimmer(HY - 150, HY + 40, 0, fb, W, SINT, int(self.t * 90) & 255, 4)
        self.draw_speedlines(fb)
        self.draw_player(fb)
        self.debris.draw(fb)
        self.parts.draw(fb)
        self.sparks.draw(fb)
        for f in self.flyers:
            img = a.props["umbrella"]
            w = int(300 * f[4] * 0.8)
            h = int(260 * f[4] * 0.8)
            fb.sblit(img, int(f[0] - w / 2), int(f[1] - h / 2), w if int(self.t * 8) % 2 else -w, h, 1)
        if wk > 0.02 and self.wkind != CLEAR:
            sp = self.speed / MAXV
            n = int(DROPS * wk)
            if rainy:
                fb.precip(self.drops, 0, self.dt, sp, self.wind * 160, W / 2, HY, n, 0xA8B8D8, 150)
                if rnd() < rainy:
                    self.parts.ring(uniform(0, W), uniform(HY + 80, H), 0x8898B8, uniform(10, 22), 0.25, 2)
            else:
                fb.precip(self.drops, 1, self.dt, sp, self.wind * 220, W / 2, HY, n, 0xF4F8FF, 230)
        self.text.draw(fb)
        self.draw_bubble(fb)
        if self.gate_flash > 0:
            k = min(1.0, self.gate_flash)
            fb.frame(0, 0, W, H, scale(0xFFD23F, k), int(6 + 18 * k))
        if self.flash > 0:
            f = self.flash
            if f > 0.25 or 0.08 < f < 0.15:
                fb.blend(0, 0, W, H, 0xE8F0FF, 120)
        self.draw_cop(fb)
        self.draw_hud(fb)

    def variant(self):
        """Which road colours: clear, or rain or snow in one of 3 strengths."""
        if self.snowy >= self.wet:
            lv = int(self.snowy * 3 + 0.5)
            return 3 + lv if lv else 0
        lv = int(self.wet * 3 + 0.5)
        return lv

    def at(self, base, z):
        """Screen x of the road centre, y, scale and clip of world z, or None
        when it is out of view or behind a hill."""
        rel = (z - base * SEG) % self.track_len
        n = int(rel // SEG)
        if n < 1 or n >= DRAW - 1:
            return None
        f = (rel - n * SEG) / SEG
        P = self.proj
        o = n * 4
        y = P[o + 2] + (P[o + 6] - P[o + 2]) * f
        if y > P[o + 3] + 1:
            return None
        return (P[o + 1] + (P[o + 5] - P[o + 1]) * f, y, P[o] + (P[o + 4] - P[o]) * f)

    def draw_hazards(self, fb, base):
        wet, snowy = self.wet > 0.35, self.snowy > 0.35
        N = self.N
        K = RW * PS
        for h in self.hazards:
            if not (h[4] or wet or snowy):
                continue
            n0 = (h[0] - base) % N
            if n0 >= DRAW - 2:
                continue
            if h[4]:
                col, a, hi = 0x1A1024, 230, 0x6A3AA0
            elif snowy:
                col, a, hi = 0xCFF4FF, 170, 0xFFFFFF
            else:
                col, a, hi = 0x2A3650, 210, 0x8090B0
            L = h[3]
            prev = None
            for k in range(L + 1):
                p = self.at(base, (h[0] + k) * SEG)
                e = math.sin(math.pi * k / L) ** 0.5
                if p is None:
                    prev = None
                    continue
                cx = p[0] + p[2] * h[1] * K
                hw = p[2] * h[2] * K * e
                if prev:
                    px, py, phw = prev
                    fb.quad(px - phw, py, px + phw, py, cx + hw, p[1], cx - hw, p[1], col, a)
                    if k == L // 2:
                        fb.line(px - phw * 0.5, py, cx - hw * 0.2, p[1], hi, max(1.0, hw * 0.08), 160)
                prev = (cx, p[1], hw)

    def draw_marks(self, fb, base):
        """Skid marks (and tracks in the snow), laid oldest first: each is
        joined to the one before unless it starts a new streak."""
        K = RW * PS
        prev = None
        for z, x, new, dark in self.marks:
            p = self.at(base, z)
            if p is None:
                prev = None
                continue
            if prev and not new and prev[1] > p[1]:
                qx, qy, qs, qlx = prev
                col = 0x18141A if dark else 0x6A6E7C
                for off in (-0.17, 0.17):
                    x0 = qx + qs * (qlx + off) * K
                    x1 = p[0] + p[2] * (x + off) * K
                    w0 = qs * 0.035 * K
                    w1 = p[2] * 0.035 * K
                    fb.quad(x0 - w0, qy, x0 + w0, qy, x1 + w1, p[1], x1 - w1, p[1], col, 150 if dark else 120)
            prev = (p[0], p[1], p[2], x)

    def sprite_extra(self, fb, s, x, y, w, h, clip):
        """Lamp light, the glow under a gate's sign, snow on top."""
        e = s[7]
        if e & 1:
            gy = y - h * 0.92
            if gy < clip:
                fb.glow(x + w * 0.35, gy, int(max(6, w * 1.4)), 0xFFB060, 170)
        elif e & 2 and w > 40:
            fb.glow(x, y - h * 0.9, int(w * 0.3), 0x806010, 140)
        if e & 4 and self.snowy > 0.5 and w > 30 and y - h * 0.97 < clip:
            fb.disc(x, y - h * 0.97, w * 0.16, 0xF4F8FF)

    def draw_traffic(self, fb, c, s1, sx, sy, clip):
        idx = c[_ST]
        img = self.art.cars[idx]
        cw = s1 * CAR_WORLD * PS
        if cw < 4:
            c[_SW] = 0
            return
        ch = cw * img.height / img.width
        cx = sx + s1 * c[_LX] * RW * PS
        top = sy - ch
        c[_SX] = cx
        c[_SY] = top
        c[_SW] = cw
        if top >= clip:
            return
        fb.sblit(img, int(cx - cw / 2), int(top), int(cw), int(ch), 1, int(clip))
        if cw > 36:
            style = TRAFFIC[idx][0]
            wet = self.wet
            br = c[_BR] or c[_HZ] > 0
            haz = c[_HZ] > 0 and int(self.t * 3) % 2
            blink = c[_BL] > 0 and int(self.t * 3) % 2
            side = 1 if c[_TG] > c[_LX] else -1
            for k, (fx, fy) in enumerate(LIGHTS[style]):
                lx = cx - cw / 2 + (30 + fx * 320) / 380 * cw
                ly = top + (10 + fy * 210) / 224 * ch
                if ly < clip:
                    fb.glow(lx, ly, int(cw * (0.22 if br else 0.16)), 0xFF2040, 230 if br else 150)
                    if (blink and (k == 1) == (side > 0)) or haz:
                        fb.glow(lx + (k * 2 - 1) * cw * 0.06, ly, int(cw * 0.2), 0xFFA020, 255)
                    if wet > 0.3:
                        # the lights mirrored in the wet road
                        fb.line(lx, sy + 2, lx, min(clip, sy + ch * 0.7), 0xFF2040, max(1.0, cw * 0.05),
                                int(90 * wet))
            if wet > 0.3 and cw > 60 and c[_V] > MAXV * 0.2:
                # spray off the back wheels
                fb.glow(cx - cw * 0.35, sy - ch * 0.08, int(cw * 0.35), 0x404858, int(110 * wet))
                fb.glow(cx + cw * 0.35, sy - ch * 0.08, int(cw * 0.35), 0x404858, int(110 * wet))
            if style == "police":
                on = int(self.t * 6 + c[_PH] * 6) % 2
                ly = top + 8 / 224 * ch
                if ly < clip:
                    fb.glow(cx - cw * 0.08, ly, int(cw * 0.22), 0xFF2030 if on else 0x2040FF, 230)
            if c[_HK] > 0 and cw > 50:
                k = c[_HK]
                fb.text("HONK!" if int(k * 4) % 2 else "BEEP!", int(cx - 40), int(top - 40 - (1.4 - k) * 30),
                        0xFFD23F, 2)

    def draw_speedlines(self, fb):
        sp = self.speed / MAXV
        if sp < 0.6:
            return
        k = min(1.0, (sp - 0.6) / 0.4)
        if self.boost > 0:
            k = 1.3
        cx, cy = W / 2, HY
        t = self.t
        for i in range(14 if self.boost > 0 else 10):
            a = (i * 2.399 + int(t * 20) * 0.37) % 6.2832
            if -0.4 < math.sin(a) < 0.15:
                continue
            r0 = 520 + ((t * 2600 + i * 173) % 700)
            r1 = r0 + 140 * k
            fb.line(cx + math.cos(a) * r0, cy + math.sin(a) * r0,
                    cx + math.cos(a) * r1, cy + math.sin(a) * r1, 0xFFFFFF, 2, int(min(255, 120 * k)))

    def car_x(self):
        # in a slide the car drifts toward the outside of the bend
        return W / 2 - clamp(self.cf * 26, -32, 32) - self.da * 18

    def lift(self):
        """How high the car is in the air, on the screen. The camera rises
        with it a bit, so it shows less than it is."""
        h = self.car_y - self.road_y(self.pos + PLAYER_Z)
        return max(0.0, h) * 0.45 * PX_AT_CAR

    def pose(self):
        """Steer the car's springs and place it: yaw from the steering, the
        slide and a spin; pitch and roll from the ground, a jump or a
        tumble (the springs add their own)."""
        car = self.car3d
        pz = self.pos + PLAYER_Z
        i = self.seg_at(pz)
        ys = self.ys
        if self.air or self.wreck > 0 and self.tumble:
            pitch = clamp(self.air_v / max(3000.0, self.speed) * 0.7, -0.4, 0.35)
        else:
            # the road under the car climbs or falls more than under the camera
            j = self.seg_at(self.pos)
            pitch = clamp(((ys[i + 1] - ys[i]) - (ys[j + 1] - ys[j])) / SEG * 0.8, -0.2, 0.2)
        yaw = self.lean * 0.38 + self.spin_a
        car.place(self.car_x(), self.lift(), yaw, pitch, self.roll, 12.0 if self.air else 0.0, HY)
        car.set_damage(self.dmg, self.t)

    def spring(self, dt):
        """What the body does on its springs this frame."""
        car = self.car3d
        sp = self.speed / MAXV
        if self.wreck > 0:
            pt, rt, st = 0.0, 0.0, 0.0
        else:
            pt = 0.0
            if self.touching and self.shift <= 0 and sp < 0.95:
                pt = 0.035 * (1 - sp)               # squats as it pulls away
            elif not self.touching and sp > 0.05:
                pt = -0.05                          # dives under braking
            if self.boost > 0:
                pt += 0.03
            rt = clamp(-(self.cf * 0.09 + self.vx * 0.035) - self.da * 0.12, -0.15, 0.15)
            # the front wheels point where the car is steered, and against
            # a slide (counter-steer)
            st = clamp((self.target - self.x) * 0.7 - self.da * 0.9, -0.55, 0.55) if self.touching else 0.0
        car.step(dt, pt, rt, self.speed * 0.665, st)

    def draw_player(self, fb):
        """The 3D convertible on its springs, then what is drawn on top of
        it: lights, exhaust, the people, snow."""
        car = self.car3d
        t = self.t
        sp = self.speed / MAXV
        self.pose()
        car.draw(fb)
        rear = car.rear_shows()
        if rear > 0.25:
            brake = 1.0 if not self.touching or self.slide > 1.25 else 0.5
            for name in ("tail_l", "tail_r"):
                x, y, k = car.at(name)
                if name == "tail_r" and self.dmg > 55:
                    if rnd() < 0.1:
                        fb.glow(x, y, int(40 * k), 0xFF1030, 120)
                    continue
                fb.glow(x, y, int((30 + 22 * brake) * k), 0xFF1030, int(200 * brake * rear))
            for name in ("exh_l", "exh_r"):
                x, y, k = car.at(name)
                if self.boost > 0:
                    ln = (34 + 26 * math.sin(t * 40 + x)) * k
                    fb.tri(x - 8 * k, y, x + 8 * k, y, x, y + ln, 0x80C0FF)
                    fb.glow(x, y + 8 * k, int(40 * k), 0x3080FF, 255)
                elif self.pop > 0:
                    fb.glow(x, y + 5 * k, int((26 + 100 * self.pop) * k), 0xFF8A20, 230)
                elif sp > 0.85 and int(t * 30) % 3:
                    fb.glow(x, y + 5 * k, int(22 * k), 0x3080FF, 220)
            if rear > 0.6:
                x, y, k = car.at("plate")
                sc = 2 if k > 1.0 else 1
                fb.text("MPY", int(x - 12 * sc), int(y - 4 * sc), 0x101030, sc)
        if self.snowpile > 0.05 and car.upright() > 0.5:
            for i in range(6):
                x, y, k = car.at("snow%d" % i)
                fb.disc(x, y, (5 + (i * 7) % 5) * k * self.snowpile, 0xF4F8FF)
        if self.dmg > 90 and int(t * 12) % 3:
            x, y, k = car.at("hood")
            fb.glow(x, y, int(50 * k), 0xFF6A10, 200)
        self.draw_people(fb, car, sp)

    def draw_people(self, fb, car, sp):
        """The passenger's hair, arms and snow hat, the driver's head and his
        stars, at the car's anchors (so they turn, tip and fly with it)."""
        x, y, k = car.at("top")
        self.head = (x, y)
        if car.upright() < 0.4:
            return                  # upside down: they are under the car
        t = self.t
        yaw = self.lean * 0.38 + self.spin_a
        dx, dy, dk = car.at("head_d")
        fb.disc(dx, dy, 20 * dk, 0x1A1A22)
        fb.disc(dx, dy + 6 * dk, 16 * dk, 0x3A2418)
        fb.disc(dx + 4 * dk, dy, 6 * dk, 0x5A3A24)
        hx, hy, k = car.at("head_p")
        self.head = (hx, hy)
        wet = self.wint if self.wkind == RAIN else 0.0
        hair, hair2 = (0xF2C84A, 0xE0A830) if wet < 0.4 else (0xB8902E, 0x9A7420)
        skin = 0xE8B090
        if self.cheer > 0:
            # arms up
            w = math.sin(t * 16) * 6 * k
            for sh, hand in (("shoulder_l", "hand_l"), ("shoulder_r", "hand_r")):
                ax, ay, _ = car.at(sh)
                bx, by, _ = car.at(hand)
                fb.line(ax, ay, bx, by + w, skin, 8 * k)
                fb.disc(bx, by + w, 7 * k, skin)
        if wet >= 0.4:
            # wet hair hangs down
            for i in range(6):
                fb.tri(hx + (-18 + i * 6) * k, hy - 10 * k, hx + (-12 + i * 6) * k, hy - 10 * k,
                       hx + (-16 + i * 7) * k, hy + (26 + (i % 2) * 6) * k, hair if i % 2 else hair2)
        else:
            # streaming in the wind away from the turn
            flow = -1 if math.sin(yaw) > 0.06 else 1
            for i in range(6):
                wave = math.sin(t * 18 + i * 1.3) * (6 + 10 * sp)
                ln = 22 + 30 * sp + i * 5
                fb.tri(hx - 8 * k, hy + (-16 + i * 6) * k, hx + 8 * k, hy + (-8 + i * 6) * k,
                       hx + flow * ln * k, hy + (4 + i * 9 + wave) * k, hair if i % 2 else hair2)
        fb.disc(hx, hy - 4 * k, 20 * k, hair)
        fb.disc(hx - 6 * k, hy - 10 * k, 9 * k, 0xFFE08A if wet < 0.4 else 0xD0A840)
        if self.mess > 0:
            # after a crash her hair is all over the place
            for i in range(int(4 + 6 * self.mess)):
                a = i * 2.4 + 0.7
                r = (22 + 14 * self.mess + (i % 3) * 5) * k
                fb.line(hx, hy - 6 * k, hx + math.cos(a) * r, hy - 6 * k + math.sin(a) * r * 0.8, hair, 4 * k)
        if self.scared > 0 and self.cheer <= 0:
            # hands to her head
            for sh, side in (("shoulder_l", -1), ("shoulder_r", 1)):
                ax, ay, _ = car.at(sh)
                fb.line(ax, ay, hx + side * 18 * k, hy - 10 * k, skin, 8 * k)
                fb.disc(hx + side * 18 * k, hy - 10 * k, 7 * k, skin)
        if self.snowpile > 0.1:
            fb.disc(hx, hy - 20 * k, (6 + 12 * self.snowpile) * k, 0xF4F8FF)
        if self.dizzy > 0:
            sx0, sy0, sk = car.at("stars")
            for i in range(3):
                a = t * 7 + i * 2.094
                sx = sx0 + math.cos(a) * 34 * sk
                sy = sy0 + math.sin(a) * 10 * sk
                fb.tri(sx - 7, sy + 4, sx + 7, sy + 4, sx, sy - 8, 0xFFE040)
                fb.tri(sx - 7, sy - 3, sx + 7, sy - 3, sx, sy + 9, 0xFFE040)

    def draw_bubble(self, fb):
        b = self.bubble
        if b is None or not hasattr(self, "head"):
            return
        text, life, prio = b
        hx, hy = self.head
        w = len(text) * 16 + 32
        h = 46
        bx = int(clamp(hx - w * 0.35, 12, W - w - 12))
        by = int(hy - 130)
        if prio >= 3 and life > 2.0:
            bx += int(uniform(-3, 3))       # she's shouting
            by += int(uniform(-3, 3))
        ink = 0x20142C
        fb.tri(hx - 4, by + h, hx + 22, by + h, hx + 2, hy - 34, ink)
        fb.rrect(bx - 3, by - 3, w + 6, h + 6, 23, ink)
        fb.rrect(bx, by, w, h, 20, 0xFFFFFF)
        fb.tri(hx, by + h - 2, hx + 16, by + h - 2, hx + 3, hy - 42, 0xFFFFFF)
        fb.text(text, bx + 16, by + 15, 0xE0203C if prio >= 3 else ink, 2)

    def draw_cop(self, fb):
        cop = self.cop
        if cop is None:
            return
        d = cop[0]
        k = clamp(1.0 - d / (SEG * 35), 0.0, 1.0)
        on = int(self.t * 6) % 2
        r = int(160 + 200 * k)
        fb.glow(0, H, r, 0xFF2030 if on else 0x2040FF, int(80 + 160 * k))
        fb.glow(W, H, r, 0x2040FF if on else 0xFF2030, int(80 + 160 * k))
        y = 124
        fb.blend(W // 2 - 150, y, 300, 40, 0x000000, 140)
        fb.text("POLICE", W // 2 - 140, y + 12, 0xFF3050 if on else 0x4A70FF, 2)
        fb.rect(W // 2 - 30, y + 14, 170, 12, 0x2A0E1A)
        fb.rect(W // 2 - 30, y + 14, int(170 * k), 12, 0xFF3050)

    def draw_hud(self, fb):
        fb.blend(0, 0, W, 112, 0x000000, 120)
        tl = int(math.ceil(self.time_left))
        col = 0xFF3050 if self.time_left < 10 and int(self.t * 4) % 2 else 0xFFD23F
        fb.text("TIME", 28, 22, scale(col, 0.7), 2)
        fb.text("%2d" % min(tl, 99), 28, 44, col, 6)
        fb.text("SCORE", 190, 22, 0xFF8AC0, 2)
        fb.text("%07d" % self.score, 190, 50, 0xFFFFFF, 4)
        if self.combo > 1:
            fb.text("x%d" % self.combo, 420, 50, 0x22E1FF, 4)
        fb.text("LAP", 520, 22, 0x9AE0FF, 2)
        fb.text("%d" % (self.lap + 1), 520, 44, 0xFFFFFF, 4)
        m = int(self.lap_t) // 60
        fb.text("%d:%04.1f" % (m, self.lap_t - m * 60), 520, 84, 0x9A94B8, 2)
        # speedometer and gear, right of the car
        kmh = int(self.speed / MAXV * 296)
        fb.blend(W - 186, H - 172, 176, 112, 0x000000, 90)
        fb.text("%3d" % kmh, W - 176, H - 162, 0xFFFFFF, 5)
        fb.text("KM/H", W - 120, H - 118, 0x05D9E8, 2)
        fb.text("%d" % (self.gear + 1), W - 176, H - 118, 0xFFD23F, 2)
        bw = int(150 * min(1.0, self.speed / MAXV))
        fb.rect(W - 176, H - 90, 150, 8, 0x2A0E3A)
        fb.gradient(W - 176, H - 90, max(1, bw), 8, 0x05D9E8, 0xFF2A6D)
        if self.boost > 0:
            fb.text("BOOST", W - 176, H - 76, 0x22E1FF if int(self.t * 10) % 2 else 0xFFFFFF, 2)
        # damage and the weather, left of the car
        fb.blend(10, H - 172, 176, 112, 0x000000, 90)
        d = self.dmg / 100.0
        dc = 0x2BFF88 if d < 0.4 else (0xFFD23F if d < 0.7 else 0xFF3050)
        fb.text("CAR", 22, H - 160, 0xFFFFFF, 2)
        fb.text("%3d%%" % int(self.dmg), 92, H - 160, dc, 2)
        fb.rect(22, H - 134, 150, 8, 0x2A0E3A)
        if d > 0:
            fb.rect(22, H - 134, max(1, int(150 * d)), 8, dc)
        self.draw_weather_icon(fb, 50, H - 92)
        if self.drift_t > 0.3:
            text_center(fb, "DRIFT %.1fs  %d" % (self.drift_t, int(self.drift_pts) * self.combo), 380,
                        0xFF2BD6, 3)
        if self.count <= 0:
            if self.lap_banner > 0:
                a = min(1.0, self.lap_banner * 2)
                neon_text(fb, "LAP %d" % (self.lap + 1), 240, scale(0x22E1FF, a), 6, glow=a > 0.5)
            elif self.zone_banner > 0:
                a = min(1.0, self.zone_banner * 2, (2.5 - self.zone_banner) * 4)
                neon_text(fb, ZONES[self.zone]["name"], 170, scale(0xFFFFFF, a), 5, glow=a > 0.5)
            if self.wx_banner > 0:
                a = min(1.0, self.wx_banner * 2, (2.5 - self.wx_banner) * 4)
                text_center(fb, self.wx_text + (" - LESS GRIP" if self.wkind != CLEAR else ""), 250,
                            scale(0x9AE0FF, a), 3)
        if self.count > 0:
            c = int(math.ceil(self.count - 0.2))
            label = str(c) if c > 0 else "GO!"
            k = self.count % 1.0
            neon_text(fb, label, 640, scale(0xFF2A9A if c > 0 else 0x2BFF88, 0.4 + 0.6 * k), 16)
            text_center(fb, "HOLD TO DRIVE, LET GO TO BRAKE", 820, 0xFFFFFF, 2)
            text_center(fb, "STEER INTO THE BENDS, SWIPE TO DRIFT", 856, 0xFFFFFF, 2)
        if self.ending > 0:
            neon_text(fb, self.end_text, 640, 0xFF3050, 10)

    def draw_weather_icon(self, fb, x, y):
        k = self.wkind
        if k == CLEAR or self.wint < 0.1:
            fb.disc(x, y, 12, 0xFFD23F)
            for i in range(8):
                a = i * 0.785
                fb.line(x + math.cos(a) * 16, y + math.sin(a) * 16, x + math.cos(a) * 22, y + math.sin(a) * 22,
                        0xFFD23F, 2)
            label = "DRY"
        else:
            fb.disc(x - 8, y, 10, 0xC8D0DA)
            fb.disc(x + 6, y - 4, 13, 0xC8D0DA)
            fb.rect(x - 18, y, 36, 10, 0xC8D0DA)
            if k == RAIN:
                for i in range(3):
                    fb.line(x - 10 + i * 10, y + 14, x - 14 + i * 10, y + 26, 0x6AA0FF, 2)
                label = "WET" if self.wint < 0.85 else "STORM"
            else:
                for i in range(3):
                    fb.disc(x - 10 + i * 10, y + 20, 3, 0xFFFFFF)
                label = "SNOW" if self.wint < 0.85 else "ICY"
        fb.text(label, x + 34, y - 6, 0xFFFFFF, 2)


# the haze colour each variant shows toward the horizon, per zone
PAL_HAZE = [[a[FOG - 1] for a in row] for row in PAL]


def preview(fb, x, y, w, h, t):
    hy = y + int(h * 0.45)
    fb.gradient(x, y, w, hy - y, 0x3A1A8A, 0xFFB07A)
    cx, r = x + w // 2 + int(math.sin(t * 0.7) * 40), int(h * 0.26)
    for yy in range(hy - r, hy):
        dy = yy + 0.5 - hy
        hw = math.sqrt(max(0.0, r * r - dy * dy))
        if (yy - hy) % 9 < 2 and yy > hy - r * 0.6:
            continue
        fb.rect(int(cx - hw), yy, int(2 * hw), 1, mix(0xFFF07A, 0xFF2E88, (yy - hy + r) / r))
    fb.gradient(x, hy - 10, w, 10, 0x6A4AB0, 0x3A3A8A)
    fb.rect(x, hy, w, y + h - hy, 0xF0A070)
    vx = x + w // 2
    for i in range(9):
        gy = hy + int(((i + (t * 2) % 1.0) / 9.0) ** 2 * (y + h - hy))
        fb.rect(x, gy, w, 2 + i // 3, 0xE08A5A)
    fb.quad(vx - 4, hy, vx + 4, hy, x + w * 0.82, y + h, x + w * 0.18, y + h, 0x544462)
    fb.line(vx - 3, hy, x + w * 0.14, y + h, 0xFF3A5A, 3)
    fb.line(vx + 3, hy, x + w * 0.86, y + h, 0xFF3A5A, 3)
    for i in range(6):
        k = ((i + t * 3) % 6) / 6.0
        yy = hy + (k ** 2) * (y + h - hy)
        fb.rect(vx - 1 - int(k * 4), int(yy), 2 + int(k * 8), 2 + int(k * 14), 0xFFFFFF)
    px = vx + int(math.sin(t * 1.5) * 30)
    py = y + h - 26
    fb.quad(px - 52, py - 24, px + 52, py - 24, px + 56, py, px - 56, py, 0xE0203C)
    fb.quad(px - 40, py - 40, px + 40, py - 40, px + 50, py - 24, px - 50, py - 24, 0xF04A60)
    fb.disc(px - 16, py - 44, 8, 0x3A2418)
    fb.disc(px + 16, py - 44, 8, 0xF2C84A)
    fb.rect(px - 50, py - 20, 100, 8, 0x200810)
    fb.glow(px - 34, py - 16, 18, 0xFF1030, 220)
    fb.glow(px + 34, py - 16, 18, 0xFF1030, 220)
