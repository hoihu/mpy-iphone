# NEBULA STRIKE: a vertical sci-fi shooter for the arcade page (games.py).
#
# Your fighter flies just above your finger and fires on its own; tap the
# bomb button (bottom left) for a screen-clearing nova.
#
# The story: the flagship AURORA went silent four sectors out. You fly the
# interceptor KESTREL after her, through the swarm that took the fleet;
# VEGA at command and RIO, a pilot you pick up, talk you through it (STORY).
# Each sector is four waves and a boss, then a warp jump with a trail of
# sparks to collect; the fourth boss is the AURORA herself. After her the
# war goes round again, harder.
#
#   enemies   saucer swarms, diving darts, turrets, laser sentries that
#             charge a beam, space mines that blow up in chains, asteroids
#             that split when shot, carriers that launch saucers until sunk
#   bosses    LEVIATHAN (spinning arms, spirals), HYDRA (a serpent whose
#             armoured body shields its head), OVERMIND (a core behind six
#             orbiting crystal shields), AURORA (a dreadnought: her wing
#             guns first, then the reactor that opens in her back)
#   pods      escape pods of the lost fleet drift through some waves: fly
#             into them; every fourth one saved is an extra life
#   drops     S spread, R rapid, H shield, M homing missiles, D wingmen,
#             B an extra bomb
#
# Everything that flies is a 3D model (nebula_art.py); space, its nebulae
# and planets are made by nebula_sky.py.
import math

from array import array
import gamekit
import nebula_art as art
import nebula_sky
from gamekit import (W, H, Particles, Sparks, Floaters, clamp, hsv, mix, rnd, scale,
                     text_center, uniform, neon_text)

NAME = "NEBULA STRIKE"
TAG = "Sci-fi shooter"
ACCENT = 0x22E1FF
MUSIC = "nebula"     # the arcade plays this track (music.py), see Game.music

CYAN = 0x22E1FF
PINK = 0xFF2BD6
ORANGE = 0xFF7A1A
GREEN = 0x2BFF88
GOLD = 0xFFD23F
RED = 0xFF2040
WHITE = 0xF4F8FF

POWER = {
    "S": (CYAN, "SPREAD"),
    "R": (GOLD, "RAPID"),
    "H": (GREEN, "SHIELD"),
    "M": (ORANGE, "MISSILES"),
    "D": (0x9A7BFF, "WINGMEN"),
    "B": (PINK, "+1 BOMB"),
}
# the jingle of a drop caught is a chord going up: moved by these semitones it stays in the music's key
JINGLE = {"S": 0, "R": 5, "M": -2, "D": -7, "B": 10}

BOMB_BTN = (78, H - 92, 54)     # centre and radius of the bomb button
WARP_T = 5.2                    # seconds a jump takes; the sector changes in the middle
ORBS = 24                       # sparks along a jump's way
STEPS = (0, 2, 4, 7, 9, 12, 14, 16, 19, 21, 24)     # ... and the notes they ring, one after the other

SECTORS = [s[0] for s in nebula_sky.SECTORS]
BOSSES = ("LEVIATHAN", "HYDRA", "OVERMIND", "AURORA")
# per comeback, the bosses change colour: (main, glow, accent)
BOSS_TINTS = ((0xFF2BA0, 0x400828, CYAN), (0x22E1FF, 0x083048, GOLD), (0xFFD23F, 0x403008, PINK),
              (0xFF2B5A, 0x400818, CYAN))
# the saucers' colours, sector by sector: hull, dome, lamps
SAUCERS = ((0x4A2478, 0xFF60F0, 0x22E1FF), (0x145A50, 0xB8FF5A, 0xFFD23F), (0x5A1A14, 0xFF9A30, 0xFFE9A0),
           (0x2A3C6A, 0xE0F0FF, 0xFF2B8A))

# What is said as a wave begins: (who, a line, another)
VOICES = {"VEGA": CYAN, "RIO": GOLD, "OVERMIND": PINK, "AURORA": 0xFF8090}
STORY = {
    1: (("VEGA", "KESTREL, THE FLAGSHIP AURORA WENT SILENT", "FOUR SECTORS OUT. BRING HER HOME."),),
    2: (("VEGA", "SWARM SCOUTS. THEY TOOK OUR FLEET.", "PICK UP ANY ESCAPE POD YOU SEE."),),
    3: (("VEGA", "ASTEROIDS. THERE ARE PODS IN THE FIELD.", ""),),
    4: (("VEGA", "SENTRIES. KEEP OUT OF THE RED LINE.", ""),),
    5: (("VEGA", "SOMETHING BIG. GO FOR ITS EYE.", ""),),
    6: (("RIO", "RIO HERE, FROM A POD YOU SAVED. THANKS!", "THE RINGS AHEAD ARE FULL OF MINES."),),
    7: (("RIO", "THEIR GRID HOLDS STILL. HIT IT FIRST.", ""),),
    8: (("VEGA", "MORE PODS ADRIFT IN THE ROCKS.", ""),),
    9: (("VEGA", "A CARRIER. SINK IT BEFORE IT EMPTIES.", ""),),
    10: (("RIO", "THE HYDRA! ITS BODY IS ARMOUR.", "ONLY THE HEAD CAN BE HURT."),),
    11: (("VEGA", "CRIMSON VOID. THE HIVE MIND IS NEAR.", ""),),
    12: (("OVERMIND", "LITTLE SHIP. YOUR FLAGSHIP SERVES US NOW.", ""),),
    13: (("RIO", "DON'T LISTEN TO IT. KEEP FLYING.", ""),),
    14: (("VEGA", "A CARRIER AND SENTRIES. USE YOUR BOMBS.", ""),),
    15: (("OVERMIND", "I AM MANY. BREAK ONE, I REMAIN.", ""),
         ("VEGA", "SHATTER ITS CRYSTALS, THEN THE CORE.", "")),
    16: (("VEGA", "THE SILENT DEEP. THAT SIGNAL AHEAD...", "IT IS THE AURORA."),),
    17: (("AURORA", "K E S T R E L . . .   H E L P", ""),),
    18: (("RIO", "HER CREW IS IN THOSE PODS. GET THEM!", ""),),
    19: (("VEGA", "SHE IS ARMING HER GUNS. ON US.", ""),),
    20: (("VEGA", "TAKE OUT HER WING GUNS. THEN THE REACTOR", "OPENS. DO NOT MISS."),),
}
FREED = ("AURORA", "REACTOR OFFLINE. I AM MYSELF AGAIN.", "THANK YOU, KESTREL.")
AGAIN = ("VEGA", "THE SWARM IS BACK, AND STRONGER.", "ONE MORE RUN, KESTREL.")
# escape pods adrift, by the wave of a round of twenty
PODS = {2: 1, 3: 2, 6: 1, 8: 2, 11: 1, 13: 2, 16: 1, 17: 2, 18: 3, 19: 1}

_sky = [None]       # space, kept from game to game: making it takes a moment


class Enemy:
    def __init__(self, kind, x, y, hp, score):
        self.kind = kind
        self.x = x
        self.y = y
        self.hp = hp
        self.max_hp = hp
        self.score = score
        self.t = 0.0
        self.r = 30
        self.hit = 0.0      # white flash time
        self.vx = 0.0
        self.vy = 0.0
        self.x0 = x
        self.y0 = y
        self.ph = rnd() * 6.28
        self.state = 0
        self.fire = uniform(0.8, 2.5)
        self.dead = False
        self.spin = 0.0


class Game:
    def __init__(self, fb, kit):
        self.fb = fb
        self.kit = kit
        if _sky[0] is None:
            _sky[0] = nebula_sky.Sky()
        self.sky = _sky[0]
        self.reset()

    # ---------------------------------------------------------------- setup
    def reset(self):
        sky = self.sky
        if sky.sector != 0:
            sky.begin(0)
            sky.show()
        for b, spec in zip(sky.bodies, nebula_sky.SECTORS[0][2]):
            b[1], b[2] = spec["x"] * W, float(spec["y"])
        self.px, self.py = W / 2, H - 300.0
        self.pvx = 0.0
        self.bank = 0.0
        self.lives = 3
        self.bombs = 2
        self.bomb_touch = False
        self.shield = False
        self.invul = 1.5
        self.spread = 0
        self.rapid = 0.0
        self.missiles = 0.0
        self.drones = 0.0
        self.fire_cd = 0.0
        self.pew_t = 0.0        # when the guns were last heard
        self.tick_t = 0.0       # ... a shot landing
        self.shot_t = 0.0       # ... and theirs
        self.missile_cd = 0.0
        self.drone_cd = 0.0
        self.score = 0
        self.kills = 0
        self.mult = 1
        self.wave = 0
        self.wave_t = 0.0
        self.banner = 0.0
        self.queue = []         # [time, kind, args]
        self.enemies = []
        self.newborn = []       # enemies spawned mid-update (asteroid halves, a carrier's saucers)
        self.shots = []         # [x, y, vx, vy, damage]
        self.homing = []        # [x, y, vx, vy, life]
        self.bullets = []       # [x, y, vx, vy, r, color]
        self.drops = []         # [x, y, kind, t]
        self.pods = []          # escape pods: [x, y, vy, t, phase]
        self.saved = 0          # ... taken aboard
        self.orbs = []          # the sparks of a jump: [x, y]
        self.orb_n = 0          # ... caught in this one
        self.comms = []         # what is still to be said: (who, line, line)
        self.comm = None        # ... and what is being said, since comm_t
        self.comm_t = 0.0
        self.finale = 0.0       # seconds of the ending left
        self.bonus = 0
        self.loops = [False, False]     # the sounds that go on: a beam, a flame
        self.parts = Particles(520)
        self.sparks = Sparks(700)
        self.sparks.drag = 1.6
        self.parts.drag = 1.8
        self.text = Floaters()
        self.flash = 0.0
        self.flash_col = WHITE
        self.t = 0.0
        self.over = False
        self.dying = 0.0
        self.boss = None
        self.bosses = 0         # bosses met so far
        self.sector = 0
        self.warp = 0.0         # seconds of warp jump left
        self.stars = []
        self.vstars = None
        self.star_dt = 0.0
        self.star_boost = 1.0
        if gamekit.vfx:
            # viper moves and draws them (vfx.stars_step): so there can be
            # many, in layers of depth, over the stars the sky has of its own
            layers = ((120, 50, 1, 90), (90, 110, 1, 150), (50, 200, 2, 190), (16, 420, 3, 235))
            n = sum(k[0] for k in layers)
            st = array("i", [0] * (n * 4))
            i = 0
            for cnt, spd, size, b in layers:
                for _ in range(cnt):
                    st[i] = int(uniform(0, W - 2)) << 8
                    st[i + 1] = int(uniform(0, H - 1)) << 8
                    st[i + 2] = int(spd * uniform(0.8, 1.2) * 256)
                    st[i + 3] = (size << 8) | int(b * uniform(0.75, 1.0))
                    i += 4
            self.vstars = st
            self.nstars = n
            self.star_rng = array("I", [0x2545F491])
        else:
            for n, spd, size, b in ((70, 60, 1, 110), (40, 160, 2, 170), (18, 420, 3, 235)):
                for _ in range(n):
                    self.stars.append([uniform(0, W), uniform(0, H), spd * uniform(0.8, 1.2), size, b])
        self.dust = [[uniform(0, W), uniform(0, H), uniform(900, 1400), uniform(30, 70)] for _ in range(5)]
        self.prepare()
        self.next_wave()

    def prepare(self, boss=False):
        """Build the models that are about to be seen: a sector's, or the
        coming boss's. A model is built when it is first asked for, and
        that should not be in the middle of a fight."""
        if not boss:
            for name in ("fighter", "wingman", "dart", "turret", "mine", "sentry", "carrier", "pod"):
                art.get(name)
            for i in range(1, 5):
                art.get("rock", i)
            art.get("saucer", *SAUCERS[self.sector])
            return
        b = self.bosses % 4
        tier = self.bosses // 4
        c0, _, c1 = BOSS_TINTS[(b + tier) % 4]
        if b == 0:
            art.get("leviathan", 4 + min(2, tier), c0, c1)
        elif b == 1:
            art.get("hydra_seg", c0, c1)
            art.get("hydra_head", c0, c1)
        elif b == 2:
            art.get("overmind", c0, c1)
            art.get("crystal", c1)
        else:
            art.get("aurora", c0, c1)

    def music(self):
        """The track to play: the bosses have their own, from the warning
        until they blow up."""
        if self.boss is not None or (self.wave % 5 == 0 and self.queue):
            return "boss"
        return MUSIC

    def say(self, who, a, b=""):
        self.comms.append((who, a, b))

    # ---------------------------------------------------------------- waves
    def next_wave(self):
        self.wave += 1
        self.wave_t = 0.0
        self.banner = 2.2
        n = self.wave
        q = self.queue
        if n <= 20:
            for line in STORY.get(n, ()):
                self.say(*line)
        elif n % 20 == 1:
            self.say(*AGAIN)
        for i in range(PODS.get((n - 1) % 20 + 1, 0)):
            q.append([2.5 + i * 3.5 + uniform(0, 1.5), "pod", (uniform(110, W - 110),)])
        if n % 5 == 0:
            q.append([1.6, "boss", ()])
            self.kit.fx("alarm", 0.4)
            self.sky.begin(self.sector + 1)     # the next sector's space is made during the fight
            self.prepare(True)
            return
        d = 1 + 0.12 * n
        pat = n % 5
        if pat == 1:
            # two weaving saucer snakes, mines drifting between them
            for i in range(8 + n):
                q.append([0.5 + i * 0.32, "drone", (150, -40, 110, 1.6, 230 * min(1.6, d))])
                q.append([0.66 + i * 0.32, "drone", (W - 150, -40, 110, 1.6, 230 * min(1.6, d))])
            for i in range(2 + n // 4):
                q.append([1.5 + i * 1.7, "mine", (uniform(200, W - 200),)])
        elif pat == 2:
            # saucer grid that hovers and fires, then a dart strike
            cols = 5
            for r in range(2 + n // 4):
                for c in range(cols):
                    q.append([0.4 + r * 0.5 + c * 0.08, "grid", (110 + c * (W - 220) / (cols - 1), 170 + r * 110)])
            for i in range(3 + n // 2):
                q.append([4.5 + i * 0.45, "dart", (uniform(90, W - 90),)])
        elif pat == 3:
            # an asteroid field with darts hiding in it
            for i in range(4 + n // 2):
                q.append([0.3 + i * 0.9, "rock", (uniform(80, W - 80), 3)])
            for i in range(4 + n // 3):
                q.append([2.0 + i * 0.8, "dart", (uniform(90, W - 90),)])
        else:
            # laser sentries, turrets and a minefield; from the second sector on, a carrier
            for i in range(1 + n // 5):
                q.append([0.6 + i * 2.2, "sentry", (i % 2,)])
            for i in range(1 + n // 6):
                q.append([1.2 + i * 1.6, "turret", (uniform(140, W - 140),)])
            for i in range(4 + n // 3):
                q.append([1.0 + i * 0.7, "mine", (uniform(80, W - 80),)])
            if n > 5:
                q.append([3.0, "carrier", ()])

    def spawn(self, kind, args):
        n = self.wave
        if kind == "pod":
            self.pods.append([args[0], -40.0, uniform(70, 100), 0.0, rnd() * 6.28])
            self.kit.fx("sos", 0.3)
            return
        if kind == "drone":
            x, y, amp, w, vy = args
            e = Enemy("drone", x, y, 2 + n // 6, 100)
            e.vy = vy
            e.amp = amp
            e.w = w
        elif kind == "grid":
            x, y = args
            e = Enemy("drone", x, -40, 3 + n // 6, 120)
            e.state = 1        # flying to its slot
            e.tx, e.ty = x, y
        elif kind == "dart":
            (x,) = args
            e = Enemy("dart", x, -50, 2 + n // 8, 150)
            e.ty = uniform(180, 420)
            e.r = 28
        elif kind == "turret":
            (x,) = args
            e = Enemy("turret", x, -70, 10 + n, 400)
            e.ty = uniform(230, 400)
            e.r = 48
            e.fire = 1.2
        elif kind == "mine":
            (x,) = args
            e = Enemy("mine", x, -50, 3, 200)
            e.vy = uniform(70, 120)
            e.r = 26
        elif kind == "rock":
            x, size = args
            e = self.make_rock(x, -80, size, uniform(-60, 60), uniform(110, 190))
        elif kind == "sentry":
            (side,) = args
            e = Enemy("sentry", -60 if side == 0 else W + 60, uniform(240, 380), 7 + n // 3, 350)
            e.r = 36
            e.fire = 1.4
        elif kind == "carrier":
            e = Enemy("carrier", W / 2, -130, 36 + 3 * n, 1500)
            e.r = 62
            e.fire = 2.0
            e.sent = 0
        else:
            btype = self.bosses % 4
            tier = self.bosses // 4
            hp = 170 + 45 * self.bosses
            e = Enemy("boss", W / 2, -260, hp, 5000 * (1 + self.bosses))
            e.btype = btype
            e.tint = BOSS_TINTS[(btype + tier) % 4]
            e.tier = tier
            e.ang = 0.0
            e.fire = 1.0
            e.fire2 = 2.0
            e.r = (120, 64, 80, 70)[btype]
            if btype == 1:
                e.trail = [(W / 2, -260 - i * 4) for i in range(240)]
                e.body = []
                e.breath = 0.0
            elif btype == 2:
                e.shields = [[i * 1.0472, 14 + 4 * tier] for i in range(6)]
            elif btype == 3:
                # the flagship: two wing guns, which are enemies of their own
                e.y = -330
                e.guns = []
                e.open = 0.0        # how far the reactor has opened
                e.beam = 0          # the bow's beam: 0 off, 1 gathering, 2 firing
                e.beam_t = 5.0
                for side in (-1, 1):
                    g = Enemy("gun", e.x - side * 180, e.y - 118, 24 + 8 * tier + n // 2, 800)
                    g.side = side
                    g.r = 36
                    g.fire = 2.0 + 0.5 * side
                    e.guns.append(g)
                    self.enemies.append(g)
            self.bosses += 1
            self.boss = e
            self.kit.fx("roar", 0.6)
        self.enemies.append(e)

    def make_rock(self, x, y, size, vx, vy):
        r = (22, 38, 62)[size - 1]
        e = Enemy("rock", x, y, (1, 3, 7)[size - 1], (60, 90, 140)[size - 1])
        e.size = size
        e.r = r
        e.vx, e.vy = vx, vy
        e.spin = uniform(0, 6)
        e.turn = uniform(-2.0, 2.0)
        e.var = int(rnd() * 4)      # which of the boulders' shapes
        return e

    # ---------------------------------------------------------------- update
    def step(self, dt, touch):
        self.t += dt
        warp = self.warp
        if warp > 0:
            self.warp = max(0.0, warp - dt)
            # switch sectors in the white flash at the middle of the jump
            if warp > WARP_T / 2 >= self.warp:
                self.sector = (self.sector + 1) % len(SECTORS)
                self.sky.show()
                self.prepare()
                self.flash = 1.0
                self.flash_col = WHITE
                self.banner = 2.2
            if self.warp <= 0:
                if self.orb_n >= ORBS:
                    self.bombs = min(5, self.bombs + 1)
                    self.text.add(W / 2, H / 2 + 60, "PERFECT JUMP  +1 BOMB", GOLD, 3, 2.0)
                    self.kit.fx("gems", 0.4, 2)
                self.orbs = []
        boost = 1.0 + 14.0 * min(1.0, self.warp, WARP_T - self.warp) if self.warp > 0 else 1.0
        self.sky.step(dt, boost)
        self.sky.work(1)
        self.star_dt += dt
        self.star_boost = boost
        for s in self.stars:
            s[1] += s[2] * boost * dt
            if s[1] > H:
                s[1] -= H
                s[0] = uniform(0, W)
        for d in self.dust:
            d[1] += d[2] * dt
            if d[1] > H + 100:
                d[1] = -100
                d[0] = uniform(0, W)
        self.parts.tick(dt)
        self.sparks.tick(dt)
        self.text.tick(dt)
        self.flash = max(0.0, self.flash - dt * 2.5)
        self.banner = max(0.0, self.banner - dt)
        # the radio: one message after the other
        if self.comm is not None:
            self.comm_t += dt
            if self.comm_t > 4.6:
                self.comm = None
        if self.comm is None and self.comms and self.banner < 1.2:
            self.comm = self.comms.pop(0)
            self.comm_t = 0.0
            self.kit.fx("comm", 0.3, 4 if self.comm[0] in ("OVERMIND", "AURORA") else 0)

        if self.dying > 0:
            self.dying -= dt
            if self.dying <= 0:
                self.over = True
            self._move_world(dt)
            self._sounds()
            return

        # the bomb button; a touch that starts on it does not move the ship
        bx, by, br = BOMB_BTN
        if touch.pressed and (touch.x - bx) ** 2 + (touch.y - by) ** 2 <= (br + 20) ** 2:
            self.bomb_touch = True
            if self.bombs > 0:
                self.bombs -= 1
                self.nova()
        if not touch.down:
            self.bomb_touch = False

        # the ship flies above the finger, eased
        if touch.down and not self.bomb_touch:
            tx, ty = touch.x, touch.y - 170
        else:
            tx, ty = self.px, self.py
        k = min(1.0, dt * 16)
        nx = self.px + (clamp(tx, 40, W - 40) - self.px) * k
        ny = self.py + (clamp(ty, 160, H - 90) - self.py) * k
        self.pvx = (nx - self.px) / max(dt, 1e-3)
        self.px, self.py = nx, ny
        self.bank += (clamp(self.pvx / 900, -1, 1) - self.bank) * min(1.0, dt * 10)
        self.invul = max(0.0, self.invul - dt)
        self.rapid = max(0.0, self.rapid - dt)
        self.missiles = max(0.0, self.missiles - dt)
        self.drones = max(0.0, self.drones - dt)

        if self.warp <= 0:
            self._guns(dt)

        if self.finale > 0:
            # the ending: the flagship is free; then the jump home, and round again
            self.finale -= dt
            if self.finale <= 0:
                self.jump()
        # spawn queue and wave progress
        self.wave_t += dt
        due = [q for q in self.queue if q[0] <= self.wave_t]
        if due:
            self.queue = [q for q in self.queue if q[0] > self.wave_t]
            for q in due:
                self.spawn(q[1], q[2])
        if (not self.queue and not self.enemies and not self.pods and self.wave_t > 1.0 and self.warp <= 0
                and self.finale <= 0):
            self.next_wave()

        self._move_world(dt)
        self._collide()
        if self.newborn:
            self.enemies += self.newborn
            self.newborn = []
        self._sounds()

    def jump(self):
        """The warp to the next sector: a trail of sparks to fly through on the way."""
        self.warp = WARP_T
        self.kit.fx("warp", 0.5)
        self.orb_n = 0
        ph = rnd() * 6.28
        self.orbs = [[W / 2 + math.sin(ph + i * 0.42) * 250, -80.0 - i * 78] for i in range(ORBS)]

    def _sounds(self):
        """The sounds that go on while something lasts: a beam gathering or firing, the Hydra's breath."""
        charge = 0.0
        beam = False
        flame = False
        for e in self.enemies:
            if e.kind == "sentry":
                if e.state == 2:
                    charge = max(charge, 0.2 + e.fire)
                elif e.state == 3:
                    beam = True
            elif e.kind == "boss":
                if e.btype == 1 and e.breath > 0:
                    flame = True
                elif e.btype == 3:
                    if e.beam == 1:
                        charge = max(charge, 0.2 + (1.4 - e.beam_t) * 0.7)
                    elif e.beam == 2:
                        beam = True
        loop = self.kit.loop
        on = self.loops
        if self.dying > 0:
            beam = flame = False
            charge = 0.0
        if beam:
            loop(1, "beam", 0.5, 0)
        elif charge > 0:
            loop(1, "charge", 0.32, min(14.0, charge * 13))
        elif on[0]:
            loop(1, "beam", 0.0)
        on[0] = beam or charge > 0
        if flame:
            loop(2, "flame", 0.45, 0)
        elif on[1]:
            loop(2, "flame", 0.0)
        on[1] = flame

    def _guns(self, dt):
        self.fire_cd -= dt
        if self.fire_cd <= 0:
            self.fire_cd += 0.075 if self.rapid > 0 else 0.13
            self.fire_cd = max(self.fire_cd, 0.02)
            if self.t - self.pew_t >= 0.11:
                self.pew_t = self.t
                self.kit.fx("pew", 0.1, (3 if self.rapid > 0 else 0) + uniform(-0.7, 0.7))
            y = self.py - 56
            self.shots.append([self.px, y, 0.0, -1500.0, 1])
            if self.spread >= 1:
                self.shots.append([self.px - 22, y + 18, -190.0, -1450.0, 1])
                self.shots.append([self.px + 22, y + 18, 190.0, -1450.0, 1])
            if self.spread >= 2:
                self.shots.append([self.px - 34, y + 30, -420.0, -1350.0, 1])
                self.shots.append([self.px + 34, y + 30, 420.0, -1350.0, 1])
        if self.missiles > 0:
            self.missile_cd -= dt
            if self.missile_cd <= 0:
                self.missile_cd = 0.45
                self.kit.fx("missile", 0.3)
                for side in (-1, 1):
                    self.homing.append([self.px + side * 46, self.py + 10, side * 260.0, -260.0, 3.0])
        if self.drones > 0:
            self.drone_cd -= dt
            if self.drone_cd <= 0:
                self.drone_cd = 0.16
                for dx, dy in self.drone_pos():
                    self.shots.append([dx, dy - 20, 0.0, -1400.0, 1])

    def drone_pos(self):
        a = self.t * 3.2
        return [(self.px + math.cos(a + k) * 74, self.py + 10 + math.sin(a + k) * 26) for k in (0.0, math.pi)]

    def _move_world(self, dt):
        # player shots
        keep = []
        for s in self.shots:
            s[0] += s[2] * dt
            s[1] += s[3] * dt
            if -40 < s[1] and -20 < s[0] < W + 20:
                keep.append(s)
        self.shots = keep
        # homing missiles turn toward the nearest enemy
        keep = []
        for m in self.homing:
            m[4] -= dt
            best, bd = None, 1e12
            for e in self.enemies:
                d = (e.x - m[0]) ** 2 + (e.y - m[1]) ** 2
                if d < bd:
                    best, bd = e, d
            sp = math.sqrt(m[2] * m[2] + m[3] * m[3]) or 1.0
            if best is not None:
                ax, ay = best.x - m[0], best.y - m[1]
                al = math.sqrt(ax * ax + ay * ay) or 1.0
                turn = min(1.0, dt * 6)
                m[2] += (ax / al * sp - m[2]) * turn
                m[3] += (ay / al * sp - m[3]) * turn
            sp2 = min(1100.0, sp + 1400 * dt)
            v = math.sqrt(m[2] * m[2] + m[3] * m[3]) or 1.0
            m[2] *= sp2 / v
            m[3] *= sp2 / v
            m[0] += m[2] * dt
            m[1] += m[3] * dt
            if rnd() < 0.8:
                self.parts.add(m[0], m[1], uniform(-40, 40), uniform(-40, 40), 0.35, 0x8A8A9A, 4, 1)
            if m[4] > 0 and -60 < m[0] < W + 60 and -60 < m[1] < H + 60:
                keep.append(m)
        self.homing = keep
        # enemy bullets
        keep = []
        for b in self.bullets:
            b[0] += b[2] * dt
            b[1] += b[3] * dt
            if -40 < b[0] < W + 40 and -40 < b[1] < H + 40:
                keep.append(b)
        self.bullets = keep
        px, py = self.px, self.py
        alive = self.dying <= 0
        # drops drift down, and are pulled in when close
        keep = []
        for d in self.drops:
            d[3] += dt
            dx, dy = px - d[0], py - d[1]
            dist2 = dx * dx + dy * dy
            if dist2 < 220 * 220 and alive:
                k = 900 * dt / max(1.0, math.sqrt(dist2))
                d[0] += dx * k
                d[1] += dy * k
            else:
                d[1] += 150 * dt
            if d[1] < H + 40:
                keep.append(d)
        self.drops = keep
        # escape pods tumble down; flying into one takes it aboard
        if self.pods:
            keep = []
            for q in self.pods:
                q[3] += dt
                dx, dy = px - q[0], py - q[1]
                dist2 = dx * dx + dy * dy
                if alive and dist2 < 72 * 72:
                    self.rescue(q)
                    continue
                if alive and dist2 < 190 * 190:
                    k = 420 * dt / max(1.0, math.sqrt(dist2))
                    q[0] += dx * k
                    q[1] += dy * k
                else:
                    q[1] += q[2] * dt
                    q[0] = clamp(q[0] + math.sin(q[3] * 1.3 + q[4]) * 34 * dt, 40, W - 40)
                if q[1] > H + 50:
                    self.text.add(clamp(q[0], 90, W - 90), H - 150, "POD LOST", 0xFF8090, 2, 1.2)
                    continue
                keep.append(q)
            self.pods = keep
        # the sparks along a jump: they ring up a scale, one after the other
        if self.orbs:
            keep = []
            for o in self.orbs:
                o[1] += 640 * dt
                if alive and (o[0] - px) ** 2 + (o[1] - py) ** 2 < 66 * 66:
                    self.orb_n += 1
                    self.score += 100 * self.mult
                    self.parts.ring(o[0], o[1], GOLD, 70, 0.3, 4)
                    self.kit.fx("coin", 0.35, 2 + STEPS[min(self.orb_n, len(STEPS)) - 1])
                    self.kit.buzz.pulse(8, 0.4)
                    continue
                if o[1] < H + 40:
                    keep.append(o)
            self.orbs = keep
        # enemies
        keep = []
        for e in self.enemies:
            e.t += dt
            e.hit = max(0.0, e.hit - dt)
            k = e.kind
            if k == "drone":
                if e.state == 1:    # grid drone flying to its slot
                    e.x += (e.tx - e.x) * min(1.0, dt * 3)
                    e.y += (e.ty - e.y) * min(1.0, dt * 3)
                    if abs(e.ty - e.y) < 4:
                        e.state = 2
                        e.t = 0
                elif e.state == 2:  # hovering, swaying, firing
                    e.x = e.tx + math.sin(self.t * 1.3 + e.ty * 0.02) * 50
                    e.y = e.ty + math.sin(self.t * 2.1 + e.tx * 0.01) * 12
                    e.fire -= dt
                    if e.fire <= 0:
                        e.fire = uniform(1.6, 3.4) / (1 + 0.06 * self.wave)
                        self.aimed(e.x, e.y + 20, 330 + 12 * self.wave, PINK)
                    if e.t > 13:
                        e.state = 3
                else:
                    if e.state == 3:  # leaving
                        e.y += 260 * dt
                    else:
                        e.y += e.vy * dt
                        e.x = e.x0 + math.sin(e.t * e.w * 2 + e.ph * 0.2) * e.amp
            elif k == "dart":
                if e.state == 0:
                    e.y += (e.ty - e.y) * min(1.0, dt * 4)
                    if e.t > 0.9:
                        e.state = 1
                        ang = math.atan2(py - e.y, px - e.x)
                        e.vx = math.cos(ang) * 80
                        e.vy = math.sin(ang) * 80
                        self.kit.fx("dive", 0.22, uniform(-2, 2))
                else:
                    sp = math.sqrt(e.vx * e.vx + e.vy * e.vy)
                    acc = 1900 * dt
                    e.vx += e.vx / sp * acc
                    e.vy += e.vy / sp * acc
                    e.x += e.vx * dt
                    e.y += e.vy * dt
                    if rnd() < 0.7:
                        self.parts.add(e.x - e.vx * 0.03, e.y - e.vy * 0.03, -e.vx * 0.2 + uniform(-60, 60),
                                       -e.vy * 0.2 + uniform(-60, 60), 0.35, ORANGE, 3, 1)
            elif k == "turret":
                if e.y < e.ty and e.t < 12:
                    e.y += (e.ty - e.y) * min(1.0, dt * 2) + 20 * dt
                elif e.t > 12:
                    e.y += 160 * dt
                e.fire -= dt
                if e.fire <= 0 and e.y > 60:
                    e.fire = max(0.8, 1.9 - 0.05 * self.wave)
                    for i in (-1, 0, 1):
                        self.aimed(e.x, e.y, 360 + 10 * self.wave, GREEN, i * 0.16)
            elif k == "mine":
                e.y += e.vy * dt
                e.x += math.sin(e.t * 1.7 + e.ph) * 40 * dt
                e.spin += dt * (1.2 + 5 * e.state)
                if e.state == 0 and (e.x - px) ** 2 + (e.y - py) ** 2 < 170 * 170:
                    e.state = 1      # armed: it goes off shortly
                    e.fire = 0.7
                    self.kit.fx("arm", 0.4)
                if e.state == 1:
                    e.fire -= dt
                    if e.fire <= 0:
                        e.hp = 0
                        self.kill(e)
                        continue
            elif k == "rock":
                e.x += e.vx * dt
                e.y += e.vy * dt
                e.spin += e.turn * dt
                if e.x < e.r and e.vx < 0 or e.x > W - e.r and e.vx > 0:
                    e.vx = -e.vx
            elif k == "sentry":
                self._sentry(e, dt)
            elif k == "carrier":
                # it comes in, holds, and lets saucers go until it is sunk or has had enough
                if e.t < 26:
                    e.y += (250 - e.y) * min(1.0, dt * 1.2)
                    e.x = W / 2 + math.sin(e.t * 0.5) * 190
                    e.fire -= dt
                    if e.fire <= 0 and e.y > 150:
                        e.fire = max(1.1, 2.3 - 0.04 * self.wave)
                        d = Enemy("drone", e.x, e.y + 60, 2 + self.wave // 6, 100)
                        d.vy = 250
                        d.amp = 120
                        d.w = 1.4
                        d.x0 = e.x
                        self.newborn.append(d)
                        e.sent += 1
                        self.kit.fx("launch", 0.3)
                else:
                    e.y -= 150 * dt
                    if e.y < -160:
                        e.y = H + 999       # gone
            elif k == "gun":
                # a wing gun of the flagship: it rides along and fires bursts
                b = self.boss
                if b is None:
                    e.hp = 0
                    self.kill(e)
                    continue
                e.x = b.x - e.side * 180
                e.y = b.y - 118
                e.fire -= dt
                if e.fire <= 0 and b.state == 1:
                    e.fire = max(0.9, 1.7 - 0.2 * b.tier)
                    for i in (-1, 0, 1):
                        self.aimed(e.x, e.y + 20, 380 + 8 * self.wave, b.tint[2], i * 0.14)
            else:
                self._boss(e, dt)
            if e.y > H + 120 or e.x < -220 or e.x > W + 220:
                if e.kind == "boss":
                    keep.append(e)
                continue
            keep.append(e)
        self.enemies = keep

    def _sentry(self, e, dt):
        # glide in, then hunt the player's column, charge a beam and fire it
        tx = clamp(self.px, 60, W - 60) if e.state in (0, 1) else e.x
        if e.state == 0:
            e.x += (tx - e.x) * min(1.0, dt * 2.5)
            if e.t > 1.4:
                e.state = 1
                e.fire = 0.0
        elif e.state == 1:          # tracking, slowly
            e.x += (tx - e.x) * min(1.0, dt * 1.2)
            e.fire += dt
            if e.fire > 1.6:
                e.state = 2
                e.fire = 0.0
        elif e.state == 2:          # charging: the beam is telegraphed
            e.fire += dt
            if e.fire > 0.9:
                e.state = 3
                e.fire = 0.0
                self.kit.shake.kick(6)
                self.kit.fx("pew", 0.5, -14)
        else:                       # firing
            e.fire += dt
            if e.fire > 0.75:
                e.state = 1
                e.fire = 0.0
        if e.t > 16:
            e.y -= 200 * dt
            if e.y < -80:
                e.y = H + 999       # gone

    def _boss(self, e, dt):
        if e.state == 0:
            e.y += (230 - e.y) * min(1.0, dt * 1.2)
            if e.btype == 1:
                e.trail.insert(0, (e.x, e.y))
                e.trail.pop()
                self._hydra_body(e)
            if e.y > 220:
                e.state = 1
            return
        if e.btype == 0:
            self._leviathan(e, dt)
        elif e.btype == 1:
            self._hydra(e, dt)
        elif e.btype == 2:
            self._overmind(e, dt)
        else:
            self._aurora(e, dt)

    def _aurora(self, e, dt):
        """The flagship. While a wing gun lives her hull takes everything;
        then the reactor in her back opens, and she fights for her life."""
        e.x = W / 2 + math.sin(e.t * 0.35) * 90
        e.y = 240 + math.sin(e.t * 0.6) * 24
        spd = 300 + 8 * self.wave
        c0, _, c1 = e.tint
        armed = False
        for g in e.guns:
            if not g.dead:
                armed = True
        bow = e.y + 214
        e.fire -= dt
        e.fire2 -= dt
        if armed:
            if e.fire <= 0:
                # a broadside from the bow
                e.fire = 2.6
                for i in range(-4, 5):
                    a = 1.5708 + i * 0.2
                    self.bullets.append([e.x, bow - 30, math.cos(a) * spd * 0.8, math.sin(a) * spd * 0.8, 11, c0])
                self.kit.fx("shot", 0.3, -9)
            if e.fire2 <= 0:
                e.fire2 = 6.0
                for side in (-1, 1):
                    self.queue.append([self.wave_t + 0.1, "dart", (clamp(e.x + side * 240, 60, W - 60),)])
            return
        if e.open < 1.0:
            if e.open == 0.0:
                self.say("VEGA", "HER REACTOR IS OPEN. NOW!")
                self.kit.fx("shatter", 0.5)
                self.kit.shake.kick(14)
            e.open = min(1.0, e.open + dt * 0.8)
        low = e.hp < e.max_hp * 0.35
        e.ang += dt * (2.6 if low else 1.7)
        if e.fire <= 0:
            e.fire = 0.085 if low else 0.11
            arms = (0, 2.094, 4.189) if low else (0, 3.1416)
            for k in arms:
                a = e.ang * 2.3 + k
                self.bullets.append([e.x, e.y + 30, math.cos(a) * spd, math.sin(a) * spd, 10, c1])
        if e.fire2 <= 0:
            e.fire2 = 1.0 if low else 1.5
            for i in (-1, 0, 1):
                self.aimed(e.x, bow - 20, spd + 120, c0, i * 0.12)
        # the bow's beam: it gathers (and shows where), then fires
        e.beam_t -= dt
        if e.beam_t <= 0:
            if e.beam == 0:
                e.beam = 1
                e.beam_t = 1.4
            elif e.beam == 1:
                e.beam = 2
                e.beam_t = 1.0
                self.kit.shake.kick(8)
            else:
                e.beam = 0
                e.beam_t = 4.5 if low else 6.0

    def _leviathan(self, e, dt):
        e.x = W / 2 + math.sin(e.t * 0.55) * 200
        e.y = 230 + math.sin(e.t * 0.9) * 30
        e.ang += dt * (1.2 if e.hp > e.max_hp * 0.4 else 2.0)
        e.fire -= dt
        spd = 300 + 10 * self.wave
        c0, _, c1 = e.tint
        if e.fire <= 0:
            phase = int(e.t / 6) % 3
            if e.hp < e.max_hp * 0.4:
                phase = 2 + int(e.t / 4) % 2
            if phase == 0:      # double spiral
                e.fire = 0.085
                for k in (0, math.pi):
                    a = e.ang * 2.2 + k
                    self.bullets.append([e.x + math.cos(a) * 60, e.y + math.sin(a) * 60,
                                         math.cos(a) * spd, math.sin(a) * spd, 10, c0])
            elif phase == 1:    # aimed fans
                e.fire = 0.8
                for i in range(-3, 4):
                    self.aimed(e.x, e.y + 60, spd + 40, GOLD, i * 0.13)
            elif phase == 2:    # rings
                e.fire = 1.3
                self.kit.fx("zap", 0.22, -6)
                n = 22
                off = rnd()
                for i in range(n):
                    a = (i + off) * 6.2832 / n
                    self.bullets.append([e.x, e.y, math.cos(a) * spd * 0.8, math.sin(a) * spd * 0.8, 11, c1])
            else:               # spiral + aimed
                e.fire = 0.12
                a = e.ang * 3.1
                for k in (0, 2.094, 4.189):
                    self.bullets.append([e.x, e.y, math.cos(a + k) * spd, math.sin(a + k) * spd, 10, c0])
                if rnd() < 0.15:
                    self.aimed(e.x, e.y + 60, spd + 120, GOLD)

    def _hydra_body(self, e):
        # the body follows the head's path: every 18th recorded position
        e.body = [e.trail[k] for k in range(18, len(e.trail), 18)][:12]

    def _hydra(self, e, dt):
        # the head swims a figure eight; the body follows its trail
        e.x = W / 2 + math.sin(e.t * 0.7) * 250
        e.y = 330 + math.sin(e.t * 1.4) * 150
        e.trail.insert(0, (e.x, e.y))
        e.trail.pop()
        self._hydra_body(e)
        spd = 320 + 10 * self.wave
        c0, _, c1 = e.tint
        e.fire -= dt
        if e.fire <= 0 and e.body:
            # a random body segment spits an aimed shot
            e.fire = max(0.35, 0.9 - 0.04 * self.wave)
            bx, by = e.body[int(rnd() * len(e.body))]
            self.aimed(bx, by, spd * 0.9, c1)
        e.fire2 -= dt
        if e.breath > 0:
            # fire breath: a stream that sweeps across the screen
            e.breath -= dt
            e.ang += dt
            if int(e.breath * 20) != int((e.breath + dt) * 20):
                a = 1.5708 + math.sin(e.ang * 1.8) * 1.0
                self.bullets.append([e.x, e.y + 30, math.cos(a) * spd * 1.2, math.sin(a) * spd * 1.2, 12, ORANGE])
        elif e.fire2 <= 0:
            if e.hp < e.max_hp * 0.55 and rnd() < 0.5:
                e.breath = 2.4
                e.ang = 0.0
                e.fire2 = 4.0
            else:
                e.fire2 = 1.5
                for i in range(-2, 3):
                    self.aimed(e.x, e.y + 40, spd + 60, c0, i * 0.2)

    def shield_pos(self, e):
        out = []
        for s in e.shields:
            a = s[0] + e.ang
            out.append((e.x + math.cos(a) * 170, e.y + math.sin(a) * 110))
        return out

    def _overmind(self, e, dt):
        e.x = W / 2 + math.sin(e.t * 0.4) * 140
        e.y = 300 + math.sin(e.t * 0.8) * 40
        bare = not e.shields
        e.ang += dt * (2.2 if bare else 0.9)
        spd = 300 + 10 * self.wave
        c0, _, c1 = e.tint
        e.fire -= dt
        if e.fire <= 0:
            if bare:
                # exposed: a three-armed spiral and aimed bursts
                e.fire = 0.07
                a = e.ang * 2.6
                for k in (0, 2.094, 4.189):
                    self.bullets.append([e.x, e.y, math.cos(a + k) * spd, math.sin(a + k) * spd, 10, c0])
            else:
                e.fire = 1.7
                n = 16
                off = e.ang
                for i in range(n):
                    a = off + i * 6.2832 / n
                    self.bullets.append([e.x, e.y, math.cos(a) * spd * 0.75, math.sin(a) * spd * 0.75, 11, c0])
        e.fire2 -= dt
        if e.fire2 <= 0:
            e.fire2 = 0.9 if bare else 1.3
            if bare:
                for i in (-1, 0, 1):
                    self.aimed(e.x, e.y, spd + 140, c1, i * 0.1)
            else:
                for sx, sy in self.shield_pos(e):
                    if rnd() < 0.5:
                        self.aimed(sx, sy, spd, c1)

    def aimed(self, x, y, speed, color, off=0.0):
        a = math.atan2(self.py - y, self.px - x) + off
        self.bullets.append([x, y, math.cos(a) * speed, math.sin(a) * speed, 10, color])
        if self.t - self.shot_t >= 0.14:
            self.shot_t = self.t
            self.kit.fx("shot", 0.14, uniform(-3, 3))

    # ------------------------------------------------------------ collisions
    def _absorbed(self, x, y, dmg):
        """Shots stopped by boss armour (Hydra's body, Overmind's shields,
        the flagship's hull while her guns live)."""
        b = self.boss
        if b is None or b.state == 0:
            return False
        if b.btype == 1:
            for bx, by in b.body:
                if (x - bx) ** 2 + (y - by) ** 2 < 34 * 34:
                    self.parts.add(x, y, uniform(-160, 160), uniform(40, 200), 0.2, b.tint[2], 2, 0)
                    return True
        elif b.btype == 3:
            if b.open <= 0 and abs(x - b.x) < 96 and -200 < y - b.y < 214:
                self.parts.add(x, y, uniform(-160, 160), uniform(40, 200), 0.2, WHITE, 2, 0)
                if self.t - self.tick_t >= 0.07:
                    self.tick_t = self.t
                    self.kit.fx("tink", 0.2)
                return True
        elif b.btype == 2:
            for i, (sx, sy) in enumerate(self.shield_pos(b)):
                if (x - sx) ** 2 + (y - sy) ** 2 < 40 * 40:
                    s = b.shields[i]
                    s[1] -= dmg
                    if s[1] <= 0:
                        b.shields.pop(i)
                        col = b.tint[2]
                        self.parts.burst(sx, sy, col, 14, 520, 1.0, 10, 2)
                        self.parts.ring(sx, sy, col, 120, 0.4, 6)
                        self.parts.add(sx, sy, 0, 0, 0.3, col, 90, 3)
                        self.kit.shake.kick(9)
                        self.kit.buzz.pulse(40, 0.8)
                        self.kit.fx("shatter", 0.45, uniform(-2, 2))
                        self.score += 500
                        self.text.add(sx, sy, "500", col, 2, 0.8)
                    else:
                        self.parts.add(x, y, uniform(-160, 160), uniform(40, 200), 0.2, WHITE, 2, 0)
                        if self.t - self.tick_t >= 0.07:
                            self.tick_t = self.t
                            self.kit.fx("tink", 0.2)
                    return True
        return False

    def _collide(self):
        # shots and missiles vs enemies
        for name in ("shots", "homing"):
            group = getattr(self, name)
            keep = []
            missile = name == "homing"
            for s in group:
                dmg = 3 if missile else s[4]
                if self._absorbed(s[0], s[1], dmg):
                    if missile:
                        self.parts.ring(s[0], s[1], ORANGE, 60, 0.3, 4)
                    continue
                hit = None
                for e in self.enemies:
                    dx, dy = s[0] - e.x, s[1] - e.y
                    if dx * dx + dy * dy < (e.r + 8) * (e.r + 8):
                        hit = e
                        break
                if hit is None:
                    keep.append(s)
                    continue
                hit.hp -= dmg
                hit.hit = 0.06
                if self.t - self.tick_t >= 0.07:
                    self.tick_t = self.t
                    self.kit.fx("hit", 0.22, 6 if missile else 0)
                if missile:
                    self.parts.ring(s[0], s[1], ORANGE, 70, 0.3, 4)
                    self.parts.add(s[0], s[1], 0, 0, 0.25, ORANGE, 50, 3)
                else:
                    self.parts.add(s[0], s[1], uniform(-200, 200), uniform(80, 260), 0.25, WHITE, 2, 0)
                if hit.hp <= 0 and not hit.dead:
                    self.kill(hit)
            setattr(self, name, keep)
        self.enemies = [e for e in self.enemies if not e.dead]
        if self.invul > 0:
            return
        px, py = self.px, self.py
        # bullets
        for b in self.bullets:
            dx, dy = b[0] - px, b[1] - py
            if dx * dx + dy * dy < (b[4] + 12) ** 2:
                self.bullets.remove(b)
                self.hurt()
                return
        for e in self.enemies:
            # sentry beams
            if e.kind == "sentry" and e.state == 3 and py > e.y and abs(px - e.x) < 34:
                self.hurt()
                return
            dx, dy = e.x - px, e.y - py
            if e.kind == "boss" and e.btype == 3:
                # the flagship: her beam, and a hull longer than it is wide
                if e.beam == 2 and py > e.y + 200 and abs(px - e.x) < 46:
                    self.hurt()
                    return
                if abs(dx) < 100 and -230 < dy < 200:
                    self.hurt()
                    return
                continue
            if dx * dx + dy * dy < (e.r + 18) ** 2:
                if e.kind not in ("boss", "gun", "carrier"):
                    e.hp = 0
                    self.kill(e)
                    self.enemies = [q for q in self.enemies if not q.dead]
                self.hurt()
                return
        b = self.boss
        if b is not None and b.btype == 1:
            for bx, by in b.body:
                if (bx - px) ** 2 + (by - py) ** 2 < 44 * 44:
                    self.hurt()
                    return
        for d in self.drops:
            dx, dy = d[0] - px, d[1] - py
            if dx * dx + dy * dy < 60 * 60:
                self.drops.remove(d)
                self.pickup(d[2])
                return

    def rescue(self, q):
        """An escape pod is taken aboard."""
        self.saved += 1
        pts = 500 * self.mult
        self.score += pts
        self.parts.ring(q[0], q[1], GREEN, 110, 0.4, 5)
        self.sparks.burst(q[0], q[1], 0xC0FFE0, 40, 420, 0.6)
        self.kit.buzz.pulse(30, 0.6)
        self.kit.fx("rescue", 0.45)
        if self.saved % 4 == 0 and self.lives < 5:
            self.lives += 1
            self.text.add(self.px, self.py - 90, "CREW OF FOUR: EXTRA LIFE", GREEN, 3, 1.6)
            self.kit.fx("oneup", 0.5, 2)
        else:
            self.text.add(self.px, self.py - 90, "SAVED  +%d" % pts, GREEN, 3, 1.0)

    def kill(self, e):
        if e.dead:
            return
        e.dead = True
        self.kills += 1
        mult = 1 + min(7, self.kills // 10)
        if mult > self.mult:
            self.kit.fx("mult", 0.3, 2 * mult)
        self.mult = mult
        pts = e.score * self.mult
        self.score += pts
        k = e.kind
        big = k in ("turret", "boss", "sentry", "carrier", "gun") or (k == "rock" and e.size == 3)
        col = {"drone": SAUCERS[self.sector][1], "dart": ORANGE, "turret": GREEN, "boss": PINK, "mine": RED,
               "rock": 0xB0A0C8, "sentry": GOLD, "carrier": 0x8AA0D0, "gun": CYAN}[k]
        if k == "boss":
            col = e.tint[0]
        p = self.parts
        if k == "rock":
            self.sparks.burst(e.x, e.y, 0xC8B8E0, 20 + 15 * e.size, 420, 0.7)
            p.burst(e.x, e.y, 0x8A7FA0, 8 + 4 * e.size, 380, 1.0, 6 + 3 * e.size, 2)
            p.burst(e.x, e.y, 0xD0C8E8, 10, 300, 0.5, 2, 1)
            p.burst(e.x, e.y, 0x4A4458, 2 + e.size, 90, 0.9, 10 + 6 * e.size, 5)
            if e.size > 1:
                for side in (-1, 1):
                    self.newborn.append(self.make_rock(e.x + side * e.r * 0.4, e.y, e.size - 1,
                                                       e.vx + side * uniform(80, 160), e.vy * uniform(0.9, 1.2)))
            self.kit.buzz.pulse(12, 0.4)
            self.kit.fx("rock", 0.3 + 0.1 * e.size, 6 - 4 * e.size)
        else:
            self.sparks.burst(e.x, e.y, mix(col, WHITE, 0.3), 160 if big else 70, 900 if big else 650, 0.9)
            p.burst(e.x, e.y, col, 20 if big else 10, 700 if big else 520, 0.8, 4, 0)
            p.burst(e.x, e.y, WHITE, 10, 300, 0.4, 3, 1)
            p.burst(e.x, e.y, scale(col, 0.7), 10 if big else 5, 380, 1.0, 12 if big else 8, 2)
            p.add(e.x, e.y, 0, 0, 0.18, WHITE, 150 if big else 80, 3)      # the flash, then the fire
            p.add(e.x, e.y, 0, 0, 0.4, col, 120 if big else 70, 3)
            p.ring(e.x, e.y, col, 160 if big else 90, 0.45, 8 if big else 5)
            if big:
                p.burst(e.x, e.y, 0x3A3440, 7, 120, 1.3, 30, 5)             # smoke
            self.kit.shake.kick(14 if big else 5)
            self.kit.buzz.pulse(45 if big else 18, 0.9 if big else 0.6)
            if k == "boss":
                self.kit.fx("kaboom", 1.0)
            elif k == "mine":
                self.kit.fx("boom", 0.7)
            elif big:
                self.kit.fx("blast", 0.7, -3 if k == "carrier" else 0)
            else:
                self.kit.fx("pop", 0.45, uniform(-2, 2))
        self.text.add(e.x, e.y - 30, str(pts), mix(col, WHITE, 0.4), 3 if big else 2, 0.8)
        if k == "mine":
            # the blast hurts everything near it, chains into other mines,
            # and throws out a ring of shrapnel
            p.ring(e.x, e.y, RED, 200, 0.5, 12)
            p.add(e.x, e.y, 0, 0, 0.4, 0xFF6030, 170, 3)
            self.kit.shake.kick(16)
            for o in self.enemies:
                if not o.dead and o.kind not in ("boss", "gun") and (o.x - e.x) ** 2 + (o.y - e.y) ** 2 < 190 * 190:
                    o.hp -= 6
                    o.hit = 0.1
                    if o.hp <= 0:
                        self.kill(o)
            for i in range(10):
                a = i * 0.6283 + rnd() * 0.3
                self.bullets.append([e.x, e.y, math.cos(a) * 240, math.sin(a) * 240, 9, 0xFF6040])
            if self.invul <= 0 and (self.px - e.x) ** 2 + (self.py - e.y) ** 2 < 150 * 150:
                self.hurt()
        if k == "boss":
            self.boss = None
            self.flash = 1.0
            self.flash_col = col
            for i in range(8):
                a = i * 0.785
                x, y = e.x + math.cos(a) * 110, e.y + math.sin(a) * 80
                self.sparks.burst(x, y, hsv(i / 8.0), 90, 800, 1.3)
                p.burst(x, y, hsv(i / 8.0), 12, 620, 1.1, 5, 0)
                p.ring(x, y, hsv(i / 8.0), 220, 0.7, 8)
            if e.btype == 1:
                for bx, by in e.body:
                    p.burst(bx, by, e.tint[2], 10, 400, 0.9, 8, 2)
            self.bullets = []
            self.kit.shake.kick(30)
            for k2 in "SRMDHB":
                self.drops.append([e.x + uniform(-120, 120), e.y + uniform(-40, 40), k2, 0.0])
            if e.btype == 3:
                # the flagship is free: the ending, and what the pods were worth
                for g in e.guns:
                    g.dead = True
                self.finale = 8.0
                self.bonus = 2000 * self.saved
                self.score += self.bonus
                self.say(*FREED)
                self.kit.fx("fanfare", 0.7)
            else:
                self.text.add(W / 2, H / 2, "SECTOR CLEAR", GOLD, 5, 2.4)
                self.jump()
        elif k == "carrier" or k == "gun":
            for kk in ("H", "SRMDB"[int(rnd() * 5)]):
                self.drops.append([e.x + uniform(-50, 50), e.y, kk, 0.0])
        elif k != "rock" and rnd() < (0.35 if k in ("turret", "sentry") else 0.07):
            kk = "SRHMDB"[int(rnd() * 6)]
            self.drops.append([e.x, e.y, kk, 0.0])

    def nova(self):
        """The bomb: wipes enemy fire and hits everything on screen hard."""
        self.flash = 0.9
        self.flash_col = PINK
        for b in self.bullets:
            self.parts.add(b[0], b[1], 0, 0, 0.3, b[5], 24, 3)
        self.bullets = []
        self.parts.ring(self.px, self.py, PINK, 900, 0.8, 18)
        self.parts.ring(self.px, self.py, CYAN, 600, 0.6, 10)
        for e in list(self.enemies):
            e.hp -= 12 if e.kind != "boss" else e.max_hp * 0.08
            e.hit = 0.1
            if e.hp <= 0:
                self.kill(e)
        self.enemies = [e for e in self.enemies if not e.dead]
        self.kit.shake.kick(18)
        self.kit.buzz.pulse(80, 1.0)
        self.kit.fx("nova", 0.9)
        self.invul = max(self.invul, 0.6)

    def pickup(self, k):
        col, label = POWER[k]
        self.kit.buzz.pulse(25, 0.5)
        if k == "H":
            self.kit.fx("shieldup", 0.45)
        else:
            self.kit.fx("power", 0.45, JINGLE[k])
        self.parts.ring(self.px, self.py, col, 120, 0.4, 5)
        self.text.add(self.px, self.py - 80, label, col, 3, 1.0)
        self.score += 250
        if k == "S":
            self.spread = min(2, self.spread + 1)
        elif k == "R":
            self.rapid = 9.0
        elif k == "H":
            self.shield = True
        elif k == "M":
            self.missiles = 12.0
        elif k == "D":
            self.drones = 15.0
        else:
            self.bombs = min(5, self.bombs + 1)

    def hurt(self):
        p = self.parts
        if self.shield:
            self.shield = False
            self.invul = 1.0
            p.ring(self.px, self.py, GREEN, 140, 0.5, 8)
            self.sparks.burst(self.px, self.py, 0xA0FFD0, 60, 520, 0.6)
            self.kit.buzz.pulse(40, 0.7)
            self.kit.fx("shatter", 0.4, 5)
            self.kit.shake.kick(8)
            return
        self.lives -= 1
        self.kills = 0
        self.mult = 1
        self.spread = max(0, self.spread - 1)
        self.drones = 0.0
        self.sparks.burst(self.px, self.py, 0x80F0FF, 220, 900, 1.2)
        p.burst(self.px, self.py, CYAN, 20, 700, 1.0, 4, 0)
        p.burst(self.px, self.py, WHITE, 16, 400, 0.6, 9, 2)
        p.ring(self.px, self.py, CYAN, 220, 0.6, 10)
        p.add(self.px, self.py, 0, 0, 0.5, CYAN, 140, 3)
        self.kit.shake.kick(22)
        self.kit.buzz.pulse(120, 1.0)
        self.kit.fx("hurt", 0.8)
        self.flash = 0.7
        self.flash_col = 0xFF2040
        # clear the air around the wreck
        self.bullets = [b for b in self.bullets if (b[0] - self.px) ** 2 + (b[1] - self.py) ** 2 > 300 * 300]
        if self.lives <= 0:
            self.dying = 1.6
            self.kit.fx("lost", 0.6)
            self.invul = 99
        else:
            self.invul = 2.2

    # ---------------------------------------------------------------- draw
    def draw(self):
        fb = self.fb
        self.sky.draw(fb)
        streak = 0
        if self.warp > 0:
            streak = int(220 * min(1.0, self.warp, WARP_T - self.warp))
        if self.vstars:
            gamekit.vfx.stars_step(self.nstars, 0, 0, self.vstars, fb, W, H, int(self.star_dt * 1000),
                                   int(self.star_boost * 256), streak * 2, self.star_rng)
            self.star_dt = 0.0
        for x, y, spd, size, b in self.stars:
            c = (b << 16) | (b << 8) | min(255, b + 30)
            if streak:
                ln = int(streak * spd / 420) + 4
                fb.rect(int(x), int(y) - ln, max(1, size - 1), ln, c)
            elif size >= 3:
                fb.rect(int(x), int(y), 2, 14, c)
            else:
                fb.rect(int(x), int(y), size, size, c)

        t = self.t
        for o in self.orbs:
            fb.glow(o[0], o[1], 30, 0xC08A10, 210)
            fb.disc(o[0], o[1], 7, 0xFFF4C0)
        for q in self.pods:
            self.draw_pod(fb, q, t)
        for e in self.enemies:
            self.draw_enemy(fb, e, t)
        for d in self.drops:
            self.draw_drop(fb, d)
        for s in self.shots:
            x, y = s[0], s[1]
            fb.glow(x, y, 20, 0x0090C0, 170)
            fb.rect(int(x) - 2, int(y) - 14, 5, 28, WHITE)
        for m in self.homing:
            a = math.atan2(m[3], m[2])
            ca, sa = math.cos(a), math.sin(a)
            fb.glow(m[0] - ca * 12, m[1] - sa * 12, 22, 0xC05000, 220)
            fb.tri(m[0] + ca * 14, m[1] + sa * 14, m[0] - ca * 10 - sa * 6, m[1] - sa * 10 + ca * 6,
                   m[0] - ca * 10 + sa * 6, m[1] - sa * 10 - ca * 6, 0xFFE0C0)
        if self.dying <= 0 and not (self.invul > 0 and int(self.t * 14) % 2):
            self.draw_ship(fb, self.px, self.py, self.bank, t)
            if self.drones > 0:
                wm = art.get("wingman")
                wm.put(0, art.rot(0.0, 0.0, -self.bank * 0.9))
                for dx, dy in self.drone_pos():
                    fb.glow(dx, dy + 16, 22, 0x5A3AFF, 200)
                    wm.draw(fb, dx, dy)
        self.parts.draw(fb)
        self.sparks.draw(fb)
        for b in self.bullets:
            fb.glow(b[0], b[1], b[4] * 2 + 6, b[5], 200)
            fb.disc(b[0], b[1], b[4] * 0.7, mix(b[5], WHITE, 0.75))
        # fast foreground dust for depth
        for x, y, spd, r in self.dust:
            fb.glow(x, y, int(r), 0x303050, 70)
        self.text.draw(fb)
        if self.flash > 0:
            fb.blend(0, 0, W, H, self.flash_col, int(120 * self.flash))
        self.draw_hud(fb)

    def draw_ship(self, fb, x, y, bank, t):
        fl = 0.6 + 0.4 * math.sin(t * 40) * math.sin(t * 23)
        # the engines' fire, under the hull
        for dx in (-9, 9):
            fb.glow(x + dx, y + 58, int(30 + 10 * fl), 0x2050FF, 220)
            fb.tri(x + dx - 6, y + 50, x + dx + 6, y + 50, x + dx, y + 70 + 24 * fl, 0xA8E4FF)
            fb.tri(x + dx - 3, y + 50, x + dx + 3, y + 50, x + dx, y + 60 + 12 * fl, WHITE)
        m = art.get("fighter")
        m.put(0, art.rot(-bank * 0.2, 0.0, -bank * 0.9))       # it rolls into its turns
        m.draw(fb, x, y)
        lx, ly = m.at("tipL")
        rx, ry = m.at("tipR")
        if self.missiles > 0:
            fb.rect(int(lx) + 14, int(ly) - 4, 7, 20, ORANGE)
            fb.rect(int(rx) - 21, int(ry) - 4, 7, 20, ORANGE)
        blink = int(t * 3) % 2
        fb.glow(lx, ly, 14, 0xFF2050 if blink else 0x601020, 200)
        fb.glow(rx, ry, 14, 0x20FF80 if not blink else 0x106030, 200)
        if self.shield:
            r = 70 + 3 * math.sin(t * 6)
            fb.ring(x, y, r, 4, GREEN, 170)
            fb.glow(x, y, int(r + 20), 0x0A5A2A, 120)

    def draw_pod(self, fb, q, t):
        x, y = q[0], q[1]
        fb.glow(x, y, 46, 0x0A6A3A, 150)
        m = art.get("pod")
        m.put(0, art.rot(q[3] * 1.3 + q[4], 0.5, q[3] * 0.9))
        m.draw(fb, x, y)
        k = (q[3] * 1.4) % 1.0          # its beacon: a ring going out, and the call
        fb.ring(x, y, 26 + 44 * k, 2, GREEN, int(220 * (1 - k)))
        if int(q[3] * 3) % 2:
            fb.glow(x, y, 20, GREEN, 220)
            fb.text("SOS", int(x) - 24, int(y) - 62, GREEN, 2)

    def draw_enemy(self, fb, e, t):
        x, y = e.x, e.y
        hit = e.hit > 0
        k = e.kind
        if k == "drone":
            hull, dome, lamp = SAUCERS[self.sector]
            fb.glow(x, y, 50, scale(dome, 0.4), 120)
            m = art.get("saucer", hull, dome, lamp)
            m.put(0, art.spin(t * 2.6 + e.ph, 0.5 + 0.12 * math.sin(t * 3 + e.ph)))
            m.draw(fb, x, y, hit)
            fb.glow(x, y - 6, int(13 + 5 * math.sin(t * 8 + e.ph)), dome, 170)
        elif k == "dart":
            if e.state == 1:
                sp = math.sqrt(e.vx * e.vx + e.vy * e.vy) or 1.0
                ux, uy = e.vx / sp, e.vy / sp
                yaw = art.heading(e.vx, e.vy)
            else:
                ux, uy, yaw = 0.0, 1.0, 3.1416
            fb.glow(x - ux * 24, y - uy * 24, 26, 0xC04000, 210)
            m = art.get("dart")
            m.put(0, art.rot(yaw, 0.3, 0.3 * math.sin(t * 6 + e.ph)))
            m.draw(fb, x, y, hit)
        elif k == "turret" or k == "gun":
            col = GREEN if k == "turret" else CYAN
            fb.glow(x, y, 80, scale(col, 0.35), 140)
            m = art.get("turret")
            m.put(0, art.spin(t * 0.4 if k == "turret" else 0.0, 0.3))
            m.put(1, art.spin(art.heading(self.px - x, self.py - y), 0.3))
            m.draw(fb, x, y, hit)
            fb.glow(x, y - 6, 22, col, 110 + int(90 * (0.5 + 0.5 * math.sin(t * 6))))
            self.hp_bar(fb, e, col)
        elif k == "mine":
            armed = e.state == 1
            blink = armed and int(t * 16) % 2
            fb.glow(x, y, 50 if armed else 36, RED, 230 if blink else 110)
            m = art.get("mine")
            m.put(0, art.rot(e.spin, e.spin * 0.7 + e.ph, e.spin * 1.3))
            m.draw(fb, x, y, hit or blink)
            fb.disc(x, y, 6, WHITE if blink else RED)
        elif k == "rock":
            m = art.get("rock", e.var + 1)
            m.put(0, art.rot(e.spin, e.spin * 0.7 + e.ph, e.spin * 1.1), e.r * 1.1)
            m.draw(fb, x, y, hit)
        elif k == "sentry":
            if e.state in (2, 3):
                if e.state == 2:
                    k2 = e.fire / 0.9
                    if int(t * 20) % 2:
                        fb.line(x, y + 36, x, H, RED, 2, int(120 + 120 * k2))
                    fb.glow(x, y + 40, int(20 + 30 * k2), RED, 255)
                else:
                    fb.blend(int(x) - 26, int(y) + 36, 52, H, 0xFF3040, 120)
                    fb.rect(int(x) - 9, int(y) + 36, 18, H, 0xFFE0E8)
                    fb.glow(x, y + 44, 70, RED, 255)
                    if int(t * 30) % 2:
                        fb.glow(x, min(self.py + 40, H - 10), 50, 0xFF6040, 200)
            fb.glow(x, y, 62, 0x604000, 150)
            m = art.get("sentry")
            m.put(0, art.rot(3.1416, 0.25, 0.12 * math.sin(t * 2 + e.ph)))
            m.draw(fb, x, y, hit)
            self.hp_bar(fb, e, GOLD)
        elif k == "carrier":
            fl = 0.6 + 0.4 * math.sin(t * 30 + e.ph)
            for dx in (-30, 30):
                fb.glow(x + dx, y - 92, int(26 + 10 * fl), 0xFF8030, 220)
            m = art.get("carrier")
            m.put(0, art.rot(3.1416, 0.2, 0.06 * math.sin(t)))
            m.draw(fb, x, y, hit)
            mx, my = m.at("mouth")
            fb.glow(mx, my, int(30 + 30 * max(0.0, 1 - e.fire)), 0xFF9A30, 200)     # brighter before it lets one go
            self.hp_bar(fb, e, 0x8AA0D0)
        else:
            self.draw_boss(fb, e, t, hit)

    def hp_bar(self, fb, e, col):
        if e.hp < e.max_hp:
            w = int(80 * max(0, e.hp) / e.max_hp)
            fb.rect(int(e.x) - 40, int(e.y) - e.r - 26, 80, 6, 0x10241C)
            fb.rect(int(e.x) - 40, int(e.y) - e.r - 26, w, 6, col)

    def draw_boss(self, fb, e, t, hit):
        if e.btype == 0:
            self.draw_leviathan(fb, e, t, hit)
        elif e.btype == 1:
            self.draw_hydra(fb, e, t, hit)
        elif e.btype == 2:
            self.draw_overmind(fb, e, t, hit)
        else:
            self.draw_aurora(fb, e, t, hit)

    def draw_leviathan(self, fb, e, t, hit):
        x, y = e.x, e.y
        c0, glow, c1 = e.tint
        arms = 4 + min(2, e.tier)
        fb.glow(x, y, 240, glow, 200)
        m = art.get("leviathan", arms, c0, c1)
        tilt = 0.3 + 0.06 * math.sin(t * 0.8)
        m.put(0, art.spin(-e.ang * 0.3, tilt))
        m.put(1, art.spin(e.ang, tilt))
        m.draw(fb, x, y, hit)
        for i in range(arms):
            px, py = m.at("pod%d" % i)
            fb.glow(px, py, 32, c0, 200)
        pul = 0.5 + 0.5 * math.sin(t * 5)
        fb.glow(x, y - 10, int(64 + 22 * pul), mix(c0, 0xFF1040, 0.5), 240)
        fb.disc(x, y - 12, 9, WHITE)

    def draw_hydra(self, fb, e, t, hit):
        c0, glow, c1 = e.tint
        body = e.body
        seg = art.get("hydra_seg", c0, c1)
        # tail to head, each segment smaller toward the tail, each facing the one before it
        for i in range(len(body) - 1, -1, -1):
            bx, by = body[i]
            tx, ty = body[i - 1] if i else (e.x, e.y)
            r = 34 - i * 1.6
            fb.glow(bx, by, int(r * 2.0), glow, 150)
            seg.put(0, art.rot(art.heading(tx - bx, ty - by + 0.01), 0.25, 0.5 * math.sin(t * 3 + i * 0.7)), r)
            seg.draw(fb, bx, by)
        x, y = e.x, e.y
        fb.glow(x, y, 130, glow, 220)
        head = art.get("hydra_head", c0, c1)
        px, py = e.trail[8]
        yaw = 3.1416 + clamp((x - px) / 60.0, -0.6, 0.6)    # it leans the way it swims
        jaw = 0.55 if e.breath > 0 else 0.16 + 0.1 * math.sin(t * 4)
        head.put(0, art.rot(yaw, 0.3))
        head.put(1, art.rot(yaw, 0.3 - jaw))
        head.draw(fb, x, y, hit)
        for name in ("eyeL", "eyeR"):
            ex, ey = head.at(name)
            fb.glow(ex, ey, 22, RED, 255)
        if e.breath > 0:
            mx, my = head.at("mouth")
            fb.glow(mx, my, 70, ORANGE, 255)

    def draw_overmind(self, fb, e, t, hit):
        c0, glow, c1 = e.tint
        x, y = e.x, e.y
        fb.glow(x, y, 260, glow, 200)
        sp = self.shield_pos(e)
        for sx, sy in sp:
            fb.line(x, y, sx, sy, c1, 3, 90)
        bare = not e.shields
        # the core, its eye on the player, and two rings turning about it like a gyroscope
        m = art.get("overmind", c0, c1)
        m.put(0, art.rot(0.0, clamp((self.py - y) / 1800.0, -0.4, 0.4), clamp((self.px - x) / 900.0, -0.4, 0.4)))
        m.put(1, art.rot(e.ang, 1.0 + 0.3 * math.sin(t * 0.7), e.ang * 0.6))
        m.put(2, art.rot(-e.ang * 1.4, 0.5, e.ang))
        m.draw(fb, x, y, hit)
        pul = 0.5 + 0.5 * math.sin(t * (9 if bare else 4))
        fb.glow(x, y, int(50 + 28 * pul), WHITE if bare else c0, 255)
        a = math.atan2(self.py - y, self.px - x)
        fb.disc(x + math.cos(a) * 9, y + math.sin(a) * 9, 9, 0x100010)
        # crystal shields, dimmer as they crack
        cm = art.get("crystal", c1)
        full = 14 + 4 * e.tier
        for (sx, sy), s in zip(sp, e.shields):
            fb.glow(sx, sy, 52, scale(c1, 0.5), int(90 + 130 * s[1] / full))
            cm.put(0, art.rot(t * 1.5 + s[0], 0.5, t * 0.9 + s[0]))
            cm.draw(fb, sx, sy)

    def draw_aurora(self, fb, e, t, hit):
        c0, glow, c1 = e.tint
        x, y = e.x, e.y
        fb.glow(x, y - 40, 300, glow, 170)
        fl = 0.6 + 0.4 * math.sin(t * 30)
        for dx in (-60, -20, 20, 60):
            fb.glow(x + dx, y - 224, int(30 + 10 * fl), 0xFF8030, 220)
        m = art.get("aurora", c0, c1)
        R = art.rot(3.1416, 0.1 + 0.02 * math.sin(t * 0.7), 0.04 * math.sin(t * 0.5))
        m.put(0, R)
        m.put(1, R, max(0.02, e.open))       # the reactor comes out of her back
        m.draw(fb, x, y, hit)
        if e.open > 0:
            cx, cy = m.at("core")
            pul = 0.5 + 0.5 * math.sin(t * 9)
            fb.glow(cx, cy, int(46 + 30 * pul), c1, int(255 * e.open))
            fb.disc(cx, cy, 8, WHITE)
        bx, by = m.at("bow")
        if e.beam == 1:
            k = 1.0 - e.beam_t / 1.4
            if int(t * 20) % 2:
                fb.line(bx, by, bx, H, RED, 3, int(110 + 140 * k))
            fb.glow(bx, by, int(24 + 50 * k), RED, 255)
        elif e.beam == 2:
            fb.blend(int(bx) - 40, int(by), 80, H, 0xFF3040, 120)
            fb.rect(int(bx) - 14, int(by), 28, H, 0xFFE0E8)
            fb.glow(bx, by + 6, 90, RED, 255)

    def draw_drop(self, fb, d):
        x, y, k, t = d
        col, _ = POWER[k]
        a = t * 3
        r = 26
        pts = []
        for i in range(4):
            pts.append(x + math.cos(a + i * 1.5708) * r)
            pts.append(y + math.sin(a + i * 1.5708) * r)
        fb.glow(x, y, 46, col, 170)
        fb.quad(pts[0], pts[1], pts[2], pts[3], pts[4], pts[5], pts[6], pts[7], scale(col, 0.35))
        fb.ring(x, y, 30, 3, col)
        fb.text(k, int(x) - 8, int(y) - 8, WHITE, 2)

    def draw_hud(self, fb):
        fb.blend(0, 0, W, 118, 0x000000, 110)
        fb.text("%07d" % self.score, 28, 28, WHITE, 4)
        if self.mult > 1:
            fb.text("x%d" % self.mult, 28 + 7 * 32 + 16, 36, GOLD, 3)
        if self.saved:
            fb.ring(376, 46, 10, 2, GREEN)
            fb.disc(376, 46, 4, GREEN)
            fb.text("%d" % self.saved, 394, 36, GREEN, 3)
        fb.text("WAVE %d" % self.wave, 30, 76, scale(CYAN, 0.8), 2)
        for i in range(min(self.lives, 5)):
            cx, cy = 236 + i * 34, 84
            fb.tri(cx, cy - 12, cx + 11, cy + 9, cx - 11, cy + 9, CYAN)
        x = 420
        for label, left, col in (("RAPID", self.rapid, GOLD), ("MSL", self.missiles, ORANGE), ("WING", self.drones, 0x9A7BFF)):
            if left > 0 and x < W - 180:
                fb.text(label, x, 76, col, 2)
                x += len(label) * 16 + 16
        # bomb button
        bx, by, br = BOMB_BTN
        ready = self.bombs > 0
        fb.disc(bx, by, br, 0x000000, 140)
        fb.ring(bx, by, br, 4, PINK if ready else 0x5A4060)
        if ready:
            fb.glow(bx, by, br + 20, 0x600A40, int(120 + 80 * math.sin(self.t * 4)))
        fb.disc(bx, by + 6, 20, 0xE0D0F0 if ready else 0x5A4A6A)
        fb.rect(bx - 5, by - 24, 10, 12, 0xE0D0F0 if ready else 0x5A4A6A)
        fb.glow(bx + 6, by - 28, 12, GOLD, 220 if ready else 60)
        fb.text("x%d" % self.bombs, bx + br - 6, by + br - 26, PINK if ready else 0x7A6080, 3)
        y0 = 132
        if self.boss is not None:
            b = self.boss
            name = BOSSES[b.btype] + (" MK %d" % (b.tier + 1) if b.tier else "")
            fb.rect(60, 132, W - 120, 12, 0x2A0A1E)
            fb.rect(60, 132, int((W - 120) * max(0, b.hp) / b.max_hp), 12, b.tint[0])
            text_center(fb, name, 150, mix(b.tint[0], WHITE, 0.5), 2)
            y0 = 178
        c = self.comm
        if c is not None:
            # the radio: who speaks, and the words as they come in
            who, a, b = c
            k = min(1.0, self.comm_t * 5, (4.6 - self.comm_t) * 3)
            col = scale(VOICES.get(who, WHITE), k)
            hgt = 88 if b else 64
            fb.blend(14, y0, W - 28, hgt, 0x020814, int(200 * k))
            fb.rect(14, y0, 4, hgt, col)
            fb.text(who, 30, y0 + 8, col, 2)
            n = int(self.comm_t * 44)
            fb.text(a[:n], 30, y0 + 34, scale(WHITE, k), 2)
            if b and n > len(a):
                fb.text(b[:n - len(a)], 30, y0 + 58, scale(WHITE, k), 2)
        if self.finale > 0:
            a = min(1.0, (8.0 - self.finale) * 2, self.finale)
            neon_text(fb, "AURORA IS FREE", H // 2 - 190, scale(GOLD, a), 6, glow=a > 0.5)
            text_center(fb, "SURVIVORS ABOARD  %d" % self.saved, H // 2 - 90, scale(GREEN, a), 3)
            text_center(fb, "RESCUE BONUS  +%d" % self.bonus, H // 2 - 46, scale(WHITE, a), 3)
        elif self.banner > 0:
            a = min(1.0, self.banner * 2, (2.2 - self.banner) * 4)
            if self.warp > 0:
                neon_text(fb, "SECTOR %d" % (self.sector + 1), H // 2 - 120, scale(GOLD, a), 7, glow=a > 0.5)
                text_center(fb, SECTORS[self.sector], H // 2 - 20, scale(WHITE, a), 3)
            else:
                boss = self.wave % 5 == 0
                col = scale(PINK if boss else CYAN, a)
                label = "WARNING" if boss else "WAVE %d" % self.wave
                neon_text(fb, label, H // 2 - 120, col, 8, glow=a > 0.5)
                if boss:
                    text_center(fb, BOSSES[self.bosses % 4] + " APPROACHING", H // 2, scale(WHITE, a), 3)


def preview(fb, x, y, w, h, t):
    """Small animated preview for the arcade menu card."""
    fb.gradient(x, y, w, h, 0x04030C, 0x140628)
    for i in range(26):
        sx = x + (i * 97) % w
        sy = y + int((i * 53 + t * (40 + i % 3 * 60)) % h)
        fb.rect(sx, sy, 2, 2 + (i % 3) * 3, 0x8080C0)
    fb.glow(x + w * 0.3, y + h * 0.4, int(h * 0.7), 0x5A1890, 110)
    # a planet on the right: lit from the upper left, with its air
    fb.glow(x + w - 78, y + 62, 62, 0x2A5CB0, 150)
    fb.disc(x + w - 70, y + 66, 46, 0x06142E)
    fb.disc(x + w - 76, y + 60, 40, 0x1A4A9A)
    fb.disc(x + w - 84, y + 52, 26, 0x3A7AC8)
    fb.disc(x + w - 92, y + 44, 9, 0xC8E0F8)
    cx = x + w // 2 + int(math.sin(t * 1.4) * w * 0.25)
    cy = y + h - 62
    bank = math.cos(t * 1.4)
    fb.glow(cx, cy + 34, 26, 0x2050FF, 230)
    m = art.get("fighter")
    m.put(0, art.rot(-bank * 0.2, 0.0, -bank * 0.8), 0.62)
    m.draw(fb, cx, cy)
    for i in range(4):
        sy = cy - 50 - ((t * 600 + i * 70) % (h - 90))
        if sy > y + 4:
            fb.glow(cx, sy, 12, 0x0090C0, 170)
            fb.rect(cx - 1, int(sy) - 8, 3, 16, WHITE)
    m = art.get("saucer", *SAUCERS[0])
    for i in range(3):
        ex = x + 60 + i * (w - 120) // 2
        ey = y + 56 + int(math.sin(t * 2 + i) * 14)
        fb.glow(ex, ey, 32, 0x5A00C0, 130)
        m.put(0, art.spin(t * 2.6 + i, 0.5), 0.62)
        m.draw(fb, ex, ey)
