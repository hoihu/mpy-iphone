# HIGH ROAD: a mountain road at speed, for the arcade page (games.py).
#
# The picture and the car are not made here. They are the work of a program
# of their own (drive/, in C): it draws the landscape in 3D on the phone's
# GPU and works out the car tyre by tyre. This file is the game around it:
# two thumbs, the clock and its checkpoints, the weather, points, damage,
# the dials, the sounds and the passenger.
#
# The left thumb steers: put it down anywhere on the left and slide it, as
# far as you want to turn; lifted, the wheel centres itself. The right thumb
# has the pedals: GAS outside, BRAKE inside, and between them both at once,
# which locks the back wheels and throws the tail out: a drift.
#
# The sign at the top is a rally co-driver's note: the next bend, how tight
# it is and how far. Green: flat out. Amber: lift. Red: brake now.
#
# A lap is 8.5 km with eight gates. Every gate adds the time a brisk drive
# to the next one takes, less from lap to lap. The weather changes on the
# way: rain takes a third of the grip, snow nearly two thirds.
import math
import os
import select
import struct
import time

import fbdev
from gamekit import W, H, Floaters, clamp, mix, rnd, scale, text_center, text_center_font

NAME = "HIGH ROAD"
TAG = "Mountain driving"
ACCENT = 0xE8432E
MUSIC = "neon"       # the arcade plays this track (music.py) with it

ENGINE = ("/data/drive/engine/run", "/data/drive/drive.pak")     # tools: drive/push.sh
CARD = "/data/drive/card.raw"
RUN = "/run/drive"
BOT = "/run/drive.bot"       # for tests: with a number in it (85) the engine drives itself, that well,
                             # and the frame rate goes to the log
ASK = "<2I15f4i"
SAY = "<2I16f10i8f"
MAGIC = 0x32565244
FRAME, START, BACK, END = 0, 1, 2, 3
HIT_BUSH = 5

FG, DIM = 0xF2F4F6, 0xA8B0B8
RED, AMBER, GREEN = 0xFF4438, 0xFFB02E, 0x4CD964

DS = 2.0             # metres from one sample of the track to the next
TIGHT = 0.0085       # bends sharper than this (1/m) are announced
# seconds a brisk drive takes from each gate to the next
PAR = (24, 31, 27, 38, 30, 29, 31, 30)
SLACK = (1.30, 1.18, 1.10, 1.05)         # how much more than that a lap gives

# weather by gate, lap after lap: (water on the road, clouds, snow, drops falling)
SUN, DAMP, RAIN, SNOW = (0, 0, 0, 0), (0.75, 0.12, 0, 0), (1, 1, 0, 1), (0, 0.92, 1, 1)
SKY = ((SUN, SUN, SUN, SUN, RAIN, RAIN, DAMP, SUN),
       (SUN, DAMP, RAIN, SNOW, SNOW, SNOW, RAIN, DAMP),
       (RAIN, RAIN, SNOW, SNOW, SUN, SUN, DAMP, RAIN))

# How much the car helps, chosen by a tap while the start counts down, and
# kept. EASY: it follows the road and lines itself up, the thumb only says how
# far across the road; it brakes a little for a bend taken too fast, and in
# time for what stands in the way. NORMAL: some of the first, none of the
# second, the last only just. PRO: nothing, and half as many points again.
# (Test drivers, drive/test.sh people: half of them get to gate 8, 6 and 2.)
HELP = ("PRO", "NORMAL", "EASY")
AID = (0.0, 0.6, 1.0)
POINTS = (1.5, 1.0, 0.7)
HELP_FILE = "/data/var/drive.help"
HELP_BOX = (W // 2 - 150, 560, 300, 76)
aid = [1]

# the passenger
LINES = {
    "crash": ("MY HAIR!", "ARE YOU INSANE?!", "WHO GAVE YOU A LICENSE?", "I'M TELLING YOUR MOTHER!",
              "THE CAR WAS NEW!", "I WANT TO GO HOME!"),
    "tree": ("YOU HIT A TREE. A TREE!", "THAT TREE WAS THERE THE WHOLE TIME!"),
    "car": ("HEY!", "WATCH IT!", "SORRY! SORRY!", "EYES ON THE ROAD!"),
    "scrape": ("THE PAINT!", "THAT IS WHAT THE RAIL IS FOR?"),
    "dirt": ("THIS IS NOT A ROAD!", "THE ROAD IS OVER THERE!", "UGH, DUST!"),
    "bush": ("THERE ARE LEAVES IN MY COFFEE!", "WAS THAT A HEDGEHOG?"),
    "drift": ("WHEEE!", "AGAIN! AGAIN!", "SHOW-OFF...", "OK, THAT WAS COOL"),
    "near": ("EEK!", "TOO CLOSE!", "I SAW HIS FACE!"),
    "air": ("WE'RE FLYING!", "MY BACK!"),
    "rain": ("IT'S RAINING. SLOW DOWN!", "IS THE ROAD SUPPOSED TO SHINE?"),
    "snow": ("SNOW?! WITH THESE TYRES?!", "BRRR!"),
    "sun": ("OH, LOOK AT THAT VIEW!", "SUN! FINALLY."),
    "gate": ("NICE!", "KEEP GOING!", "WE MADE IT!"),
    "hurry": ("STEP ON IT!", "WE'RE GOING TO BE LATE!"),
    "slow": ("MY GRANDMA DRIVES FASTER", "ARE WE THERE YET?"),
    "wrong": ("WE CAME FROM THERE!",),
    "smoke": ("IS THAT SMOKE?!", "WHAT IS THAT SMELL?"),
    "end": ("I'M CALLING A TAXI.", "NEVER AGAIN."),
}


class Engine:
    """The program that draws and drives, and the talk with it."""

    def __init__(self):
        self.ok = False
        self.why = ""
        self.pic = self.ask_f = self.say_f = None
        self.say_buf = bytearray(struct.calcsize(SAY))
        self.have = False
        for p in ENGINE:
            try:
                os.stat(p)
            except OSError:
                self.why = "NOT INSTALLED"
                return
        # the FIFOs are opened both ways, so that neither side waits for the other here
        os.system("mkdir -p %s && rm -f %s/* && mkfifo -m 600 %s/ask %s/say" % (RUN, RUN, RUN, RUN))
        self.say_f = open(RUN + "/say", "r+b")
        self.ask_f = open(RUN + "/ask", "r+b")
        self.poll = select.poll()
        self.poll.register(self.say_f, select.POLLIN)
        # it must not outlive the game: it ends when `ask` has no writer left
        os.system("setsid %s %s --serve %s >%s/log 2>&1 </dev/null &" % (ENGINE[0], ENGINE[1], RUN, RUN))
        self.ok = True

    def frame(self, cmd, dt, steer, gas, brake, sky, lamps, flash, fade, view, paint, bot, station, wait=3000):
        """Ask for a frame; returns what the car is doing (a tuple, SAY), or None."""
        if not self.ok:
            return None
        self.ask_f.write(struct.pack(ASK, MAGIC, cmd, dt, steer, gas, brake, sky[0], sky[1], sky[2], sky[3], lamps, flash,
                                     fade[0], fade[1], fade[2], fade[3], AID[aid[0]], view, paint, bot, station))
        if not self.poll.poll(wait):
            self.fail()
            return None
        self.say_f.readinto(self.say_buf)
        s = struct.unpack(SAY, self.say_buf)
        if s[0] != MAGIC:
            self.fail()
            return None
        self.have = bool(s[1])
        return s

    def fail(self):
        self.ok = False
        self.why = "THE ENGINE STOPPED"
        try:
            with open(RUN + "/log") as f:
                print("drive:", f.read()[-600:])
        except OSError:
            pass
        self.end()

    def picture(self, fb):
        if self.have:
            if self.pic is None:
                self.pic = open(RUN + "/picture", "rb")
            self.pic.seek(0)
            self.pic.readinto(fb)
            fb.dirty(0, 0, W, H)

    def end(self):
        if self.ask_f is None:
            return
        try:
            self.ask_f.write(struct.pack(ASK, MAGIC, END, *([0.0] * 15 + [0] * 4)))
        except OSError:
            pass
        for f in (self.pic, self.ask_f, self.say_f):
            if f:
                f.close()
        self.pic = self.ask_f = self.say_f = None


_engine = None


def load_help():
    try:
        with open(HELP_FILE) as f:
            aid[0] = clamp(int(f.read()), 0, 2)
    except (OSError, ValueError):
        pass


class Hands:
    """Two thumbs on the glass: a wheel on the left, pedals on the right."""

    PAD = 335            # left of this a finger steers
    REACH = 105          # pixels from the middle to full lock
    BRAKE, BOTH, GAS = 385, 535, 590     # where the pedals begin

    def __init__(self):
        self.steer = self.gas = self.brake = 0.0
        self.who = None      # the finger that steers
        self.x0 = 0
        self.role = {}       # finger: "w" wheel, "p" pedal
        self.choosing = self.tapped = False

    def over_box(self, p):
        """A tap on HELP, while it is shown."""
        x, y, w, h = HELP_BOX
        if not self.choosing or not (x <= p[0] <= x + w and y <= p[1] <= y + h):
            return False
        self.tapped = True
        return True

    def read(self, points):
        role = self.role
        for s in list(role):
            if s not in points:
                del role[s]
                if s == self.who:
                    self.who = None
        gas = brake = 0.0
        for s, p in points.items():
            if s not in role:
                if p[1] < 170 or self.over_box(p):
                    role[s] = "-"            # the pause button, or the help's
                elif p[0] < self.PAD and self.who is None:
                    role[s] = "w"
                    self.who, self.x0 = s, p[0]
                else:
                    role[s] = "p"
            r = role[s]
            if r == "w":
                d = p[0] - self.x0
                # past full lock the middle comes along: turning back works at once
                if d > self.REACH:
                    self.x0 = p[0] - self.REACH
                elif d < -self.REACH:
                    self.x0 = p[0] + self.REACH
                u = clamp(d / self.REACH, -1.0, 1.0)
                a = abs(u)
                a = 0.0 if a < 0.03 else a * (0.55 + 0.45 * a)      # fine in the middle
                self.steer = a if u >= 0 else -a
            elif r == "p":
                if p[0] >= self.BOTH:
                    gas = 1.0
                if p[0] < self.GAS:
                    brake = 1.0
        if self.who is None:
            self.steer = 0.0
        self.gas, self.brake = gas, brake


class Game:
    def __init__(self, fb, kit):
        self.fb = fb
        self.kit = kit
        global _engine
        if _engine is None or not _engine.ok:
            _engine = Engine()       # loading the world takes some seconds; another round keeps it
        self.engine = _engine
        load_help()
        self.hands = Hands()
        self.over = False
        self.score = 0
        self.text = Floaters()
        self.t = 0.0
        self.count = 3.4             # to the start
        self.time_left = 10.0 + PAR[0] * SLACK[0]
        self.lap = 0
        self.gate = 1                # the next one
        self.lap_t = 0.0
        self.best_lap = 0.0
        self.sky = [0.0, 0.0, 0.0, 0.0]
        self.sky_to = SUN
        self.lamps = 0.0
        self.fade = 1.0              # black: the picture comes up from it
        self.flash = 0.0
        self.bolt = 6.0
        self.combo = 1
        self.combo_t = 0.0
        self.drift = 0.0
        self.stuck = 0.0
        self.back = 0.0              # being put back on the road
        self.ending = 0.0
        self.end_text = ""
        self.off = 0.0
        self.rumble = 0.0
        self.slow = 0.0
        self.said = {}
        self.line = None             # [text, seconds left, how important]
        self.banner = None           # [big, small, seconds left, colour]
        self.dist = 0.0
        self.air = 0.0
        self.scraping = 0.0
        self.warned = False
        self.repair = 0
        self.s = None
        self.bot = 0
        self.frames = [0, time.ticks_ms(), 0]
        try:
            with open(BOT) as f:
                self.bot = int(f.read())
        except (OSError, ValueError):
            pass
        if self.engine.ok:
            # the first answer comes when the world is loaded
            self.s = self.engine.frame(START, 0.0, 0, 0, 0, self.sky, 0, 0, (0, 0, 0, 1), 0, 0, 0, 2, 15000)

    def close(self):
        """The game is left for good: the engine and its memory go."""
        global _engine
        self.engine.end()
        _engine = None

    # ---------------------------------------------------------------- talk
    def say(self, kind, prio=1, chance=1.0):
        if chance < 1.0 and rnd() > chance:
            return
        if self.line and self.line[2] > prio and self.line[1] > 0.6:
            return
        if prio < 3 and self.t - self.said.get(kind, -99.0) < 9.0:
            return
        self.said[kind] = self.t
        a = LINES[kind]
        self.line = [a[int(rnd() * len(a))], 2.0 + 0.4 * prio, prio]

    def award(self, pts, label, col):
        pts *= self.combo
        self.score += pts
        self.text.add(W / 2, 500, "%s +%d" % (label, pts), col, 3, 1.1)
        self.combo = min(9, self.combo + 1)
        self.combo_t = 6.0

    # ---------------------------------------------------------------- a frame
    def step(self, dt, touch):
        self.t += dt
        self.text.tick(dt)
        for k in ("line", "banner"):
            v = getattr(self, k)
            if v:
                v[1 if k == "line" else 2] -= dt
                if v[1 if k == "line" else 2] <= 0:
                    setattr(self, k, None)
        if not self.engine.ok:
            if touch.pressed and self.t > 0.5:
                self.over = True
            return
        hands = self.hands
        hands.choosing = self.count > 0
        if hands.tapped:
            hands.tapped = False
            aid[0] = (aid[0] - 1) % 3
            self.count = max(self.count, 2.95)       # time to read it, and to tap again
            self.kit.fx("bip", 0.4, 7)
            self.kit.buzz.pulse(12, 0.4)
            try:
                with open(HELP_FILE, "w") as f:
                    f.write("%d\n" % aid[0])
            except OSError:
                pass
        hands.read(getattr(self.kit, "points", None) or {})
        gas, brake, steer = hands.gas, hands.brake, hands.steer
        if self.count > 0:
            n = int(self.count)
            self.count -= dt
            if int(self.count) != n and self.count > 0:
                self.kit.fx("bip", 0.5)
                self.kit.buzz.pulse(20, 0.4)
            elif self.count <= 0:
                self.kit.fx("bip", 0.6, 12)
                self.banner = ["GO!", "", 1.0, GREEN]
            gas = brake = 0.0
        if self.ending > 0:
            gas, brake, steer = 0.0, 0.6 if self.s and self.s[2] > 1.5 else 0.0, 0.0
        cmd = FRAME
        if self.back > 0:
            b = self.back
            self.back -= dt
            gas = brake = 0.0
            if b > 0.4 >= self.back:
                cmd = BACK
        self.weather(dt)
        f = max(self.fade, 0.0)
        if self.back > 0:
            f = max(f, 1 - abs(self.back - 0.4) / 0.4)
        self.fade = max(0.0, self.fade - dt * 1.6)
        self.flash = max(0.0, self.flash - dt * 3.5)
        s = self.engine.frame(cmd, dt, -steer, gas, brake, self.sky, self.lamps, self.flash * 0.45, (0.0, 0.0, 0.0, min(1.0, f)), 0, 0,
                              self.bot if self.count <= 0 and self.ending <= 0 else 0, self.repair)
        self.repair = 0
        if self.bot:
            self.measure(dt)
        if s is None:
            return
        self.s = s
        self.sounds(s, dt)
        if self.ending > 0:
            self.ending -= dt
            if self.ending <= 0:
                self.over = True
            return
        if self.count <= 0:
            self.rules(s, dt, gas)

    def measure(self, dt):
        n = self.frames
        n[0] += 1
        n[2] = max(n[2], dt)
        now = time.ticks_ms()
        t = time.ticks_diff(now, n[1])
        if t >= 5000:
            print("drive: %.1f fps, slowest %d ms, engine %.0f ms, gate %d, %s" % (
                n[0] * 1000 / t, n[2] * 1000, self.s[35] if self.s else 0, self.gate, self.sky))
            self.frames = [0, now, 0]

    def weather(self, dt):
        want = SKY[min(self.lap, len(SKY) - 1)][(self.gate - 1) % 8]
        if want is not self.sky_to:
            if want[2] and not self.sky_to[2]:
                self.say("snow", 2)
            elif want[3] and not self.sky_to[3]:
                self.say("rain", 2)
            elif not want[1] and self.sky_to[1]:
                self.say("sun", 2)
            self.sky_to = want
        k = self.sky
        # clouds come first, then the drops, then the road gets wet; it dries slowly
        for i, up, down in ((1, 0.16, 0.12), (3, 0.14, 0.25), (0, 0.10, 0.05), (2, 0.08, 0.07)):
            k[i] += clamp(want[i] - k[i], -down * dt, up * dt)
        self.lamps += clamp((1.0 if k[1] > 0.5 else 0.0) - self.lamps, -dt, dt)
        if want is RAIN and k[3] > 0.7:
            self.bolt -= dt
            if self.bolt <= 0:
                self.bolt = 7 + rnd() * 10
                self.flash = 1.0
                self.kit.fx("thunder", 0.7)

    def sounds(self, s, dt):
        kit = self.kit
        speed, rpm, thr = abs(s[2]), s[3], s[4]
        if self.ending > 0:
            thr = 0.0
        kit.loop(1, "engine", 0.13 + 0.10 * thr + 0.05 * rpm / 8000, -5 + 9.6 * math.log(max(rpm, 900) / 1100, 2))
        slip = max(s[9], s[10])
        wet = max(self.sky[0], self.sky[2])
        sq = clamp((slip - 0.95) * 0.35, 0.0, 0.34) if speed > 5 and s[12] <= 0 and s[24] == 0 else 0.0
        kit.loop(2, "skid", sq * (1 - 0.7 * wet), -4 + min(speed, 50) * 0.12)
        # what the hands feel: kerb and grass, the tyres letting go, the gears
        self.rumble -= dt
        if self.rumble <= 0 and speed > 4 and s[12] <= 0:
            if s[24] > 0:
                self.rumble = 0.085
                kit.buzz.pulse(24, min(0.9, 0.25 + speed / 60 + 0.15 * s[24]))
                kit.fx("hit", min(0.3, 0.06 + speed / 180), -13)
            elif slip > 1.1 and wet < 0.5:
                self.rumble = 0.11
                kit.buzz.pulse(12, 0.25)
        if s[22]:
            kit.buzz.pulse(10, 0.3)
            if s[22] > 0:
                kit.fx("hit", 0.16, -8)

    def rules(self, s, dt, gas):
        speed, damage = s[2], s[11]
        kit = self.kit
        self.time_left -= dt
        self.lap_t += dt
        self.dist += max(0.0, speed) * dt
        self.score += int(max(0.0, speed) * dt * 2.2 + rnd())
        if self.combo_t > 0:
            self.combo_t -= dt
            if self.combo_t <= 0:
                self.combo = 1
        # gates
        if s[19] >= 0 and s[19] == self.gate % 8:
            self.passed_gate(s)
        # passing others
        if s[20]:
            kit.fx("whoosh", 0.5, 4)
            self.award(500, "CLOSE CALL", 0x5AC8FA)
            self.say("near", 1, 0.5)
        elif s[21]:
            kit.fx("whoosh", 0.3)
            self.award(150, "OVERTAKE", FG)
        # a drift: the tail out, on the road, at speed
        if s[10] > 1.25 and speed > 12 and s[24] < 2 and abs(s[8]) > 3 and s[12] <= 0:
            self.drift += dt
        elif self.drift > 0:
            d, self.drift = self.drift, self.drift - dt * 4
            if self.drift <= 0 and d > 0:
                self.drift = 0.0
            if d > 0.9 and self.drift < 0.9 and s[24] == 0:
                self.award(int(d * 300), "DRIFT", 0xFF7AE0)
                self.say("drift", 1, 0.6)
                self.drift = 0.0
        # in the air, and down again
        if s[12] > 0:
            self.air = max(self.air, s[12])
        elif self.air > 0:
            if self.air > 0.35:
                self.award(int(self.air * 800), "AIR", 0x5AC8FA)
                self.say("air", 1, 0.6)
            self.air = 0.0
        if s[17] > 1.5:
            kit.fx("bump", min(0.8, s[17] / 6), -4)
            kit.buzz.pulse(60, 0.9)
        # what it ran into
        hit, what = s[15], s[23]
        if what == HIT_BUSH:
            if hit > 0 and self.said.get("rustle", -9) < self.t - 0.4:
                self.said["rustle"] = self.t
                kit.fx("whoosh", 0.25, -9)
                self.say("bush", 1, 0.3)
        elif hit > 1.2:
            hard = hit > 6
            kit.fx("crash" if hard else "bump", min(1.0, 0.3 + hit / 12), 0 if hard else 3)
            kit.buzz.pulse(60 + int(min(hit, 14) * 12), 1.0)
            self.combo = 1
            self.drift = 0.0
            if hard:
                self.text.add(W / 2, 470, "CRASH!", RED, 5, 1.2)
            self.say("tree" if what == 2 else "car" if what == 3 else "crash" if hard else "scrape", 3 if hard else 2)
        if s[16] > 0.1:
            self.scraping -= dt
            if self.scraping <= 0:
                self.scraping = 0.12
                kit.buzz.pulse(30, 0.7)
                kit.fx("hit", 0.3, -4 + rnd() * 6)
        if damage > 0.5 and not self.warned:
            self.warned = True
            self.say("smoke", 2)
        if damage >= 1:
            self.finish("WRECKED")
            return
        # lost: put back on the road
        if s[24] == 2 and speed > 3:
            self.off += dt
            if self.off > 0.8:
                self.say("dirt", 1)
        else:
            self.off = 0.0
        lost = abs(s[14]) > 45 or (abs(speed) < 1.2 and (abs(s[14]) > 7 or gas > 0))
        self.stuck = self.stuck + dt if lost else 0.0
        if self.stuck > (0.4 if abs(s[14]) > 45 else 2.2) and self.back <= 0:
            self.back = 0.8
            self.stuck = 0.0
        if s[26]:
            self.banner = ["WRONG WAY", "", 0.3, RED]
            self.say("wrong", 1)
        self.slow = self.slow + dt if 1 < speed < 14 and s[24] == 0 else 0.0
        if self.slow > 5:
            self.slow = 0.0
            self.say("slow", 1)
        if self.time_left < 8:
            self.say("hurry", 1, 0.02)
            if int(self.time_left) != int(self.time_left + dt) and self.time_left > 0:
                kit.fx("bip", 0.4, 5)
        if self.time_left <= 0:
            self.time_left = 0.0
            self.finish("TIME UP")

    def passed_gate(self, s):
        kit = self.kit
        g = self.gate % 8
        more = PAR[g] * SLACK[min(self.lap + (1 if g == 0 else 0), len(SLACK) - 1)]
        keep = min(self.time_left, 14.0)         # what was saved counts, up to a point
        self.score += int(self.time_left * 60)
        self.time_left = keep + more
        self.gate += 1
        kit.fx("gate", 0.5)
        kit.buzz.pulse(40, 0.7)
        if g == 0:
            self.lap += 1
            t, self.lap_t = self.lap_t, 0.0
            best = not self.best_lap or t < self.best_lap
            if best:
                self.best_lap = t
            self.score += 5000
            self.banner = ["LAP %d" % (self.lap + 1), "%d:%04.1f%s" % (t // 60, t % 60, "  BEST" if best and self.lap > 1 else ""), 2.6, FG]
        else:
            self.banner = ["+%d s" % int(more + 0.5), "GATE %d OF 8" % g, 1.8, GREEN]
            self.say("gate", 1, 0.3)
        self.repair = 120                        # thousandths of the damage scale: a patch at every gate
        self.warned = self.warned and s[11] > 0.6

    def finish(self, why):
        self.end_text = why
        self.score = int(self.score * POINTS[aid[0]])
        self.ending = 2.6
        self.banner = [why, "%.1f KM" % (self.dist / 1000), 9.0, RED]
        self.kit.fx("lost", 0.6)
        self.kit.buzz.pulse(150, 1.0)
        self.say("end", 3)

    # ---------------------------------------------------------------- the dials
    def draw(self):
        fb = self.fb
        if not self.engine.ok:
            fb.gradient(0, 0, W, H, 0x10151C, 0x2A3440)
            text_center_font(fb, self.engine.why, 560, FG, "sans_lg")
            if self.engine.why == "NOT INSTALLED":
                text_center_font(fb, "Run drive/push.sh on the computer", 640, DIM)
            text_center_font(fb, "Tap to go back", 720, DIM)
            return
        self.engine.picture(fb)
        s = self.s
        if s is None:
            return
        self.draw_clock(fb)
        self.draw_note(fb, s)
        self.draw_speed(fb, s)
        self.draw_hands(fb)
        self.text.draw(fb)
        b = self.banner
        if b:
            a = min(1.0, b[2] * 3)
            y = 330
            w = max(fb.measure(b[0], "sans_lg")[0], fb.measure(b[1], "sans")[0]) + 56
            fb.blend((W - w) // 2, y - 14, w, 126 if b[1] else 82, 0x000000, int(105 * a))
            middle(fb, b[0], y, b[3], "sans_lg")
            if b[1]:
                middle(fb, b[1], y + 62, FG, "sans")
        elif 0 < self.count < 3:
            middle(fb, str(int(self.count) + 1), 330, FG, "clock")
        if self.line:
            w, h = fb.measure(self.line[0], "sans")
            fb.blend((W - w) // 2 - 18, 1010, w + 36, h + 16, 0x000000, 120)
            text_center_font(fb, self.line[0], 1018, 0xFFE9A8)

    def draw_clock(self, fb):
        t = self.time_left
        col = FG if t > 8 or int(self.t * 4) % 2 else RED
        put(fb, "%d" % int(math.ceil(t)), 34, 26, col, "sans_lg")
        put(fb, "LAP %d   %d / 8" % (self.lap + 1, (self.gate - 1) % 8), 34, 84, FG)
        w = put(fb, "%d" % self.score, 34, 120, DIM)
        if self.combo > 1:
            put(fb, "x%d" % self.combo, w + 14, 120, AMBER)
        d = self.s[11]
        if d > 0.02:                             # damage
            fb.blend(34, 164, 130, 7, 0x000000, 130)
            fb.rect(34, 164, int(130 * min(1.0, d)), 7, GREEN if d < 0.35 else AMBER if d < 0.7 else RED)

    def draw_note(self, fb, s):
        """The co-driver's sign: the next bend."""
        k, far = s[30], s[31]
        if abs(k) < TIGHT or far > 230 or self.ending > 0:
            return
        v = max(s[2], 0.0)
        g = 1.15 * (1 - 0.30 * self.sky[0]) * (1 - 0.50 * self.sky[2]) * 9.8
        ok = math.sqrt(g / abs(k))                        # the speed it can be taken at
        need = max(0.0, v * v - ok * ok) / (2 * g * 0.8)  # metres of braking to get there
        if v <= ok * 1.02:
            col = GREEN
        elif need < far * 0.55:
            col = AMBER
        else:
            col = RED
        x, y, r = W // 2, 86, 50
        fb.disc(x, y, r + 8, 0x000000, 110)
        fb.ring(x, y, r + 8, 5, col)
        # an arrow that turns as far as the bend does
        turn = clamp(abs(k) * 62, 0.55, 1.75) * (1 if k > 0 else -1)
        px, py, a = x, y + 32, 0.0
        for i in range(7):
            nx, ny = px - math.sin(a) * 11, py - math.cos(a) * 11
            fb.line(px, py, nx, ny, FG, 11)
            fb.disc(nx, ny, 5.5, FG)
            px, py = nx, ny
            a += turn / 6 if i > 0 else 0
        dx, dy = -math.sin(a), -math.cos(a)
        fb.tri(px + dx * 20, py + dy * 20, px + dy * 16, py - dx * 16, px - dy * 16, py + dx * 16, FG)
        m = "%d m" % (int(far / 10) * 10) if far > 12 else "NOW"
        w, _ = fb.measure(m, "sans")
        put(fb, m, x - w // 2, y + 64, col)

    def draw_speed(self, fb, s):
        t = "%d" % int(abs(s[2]) * 3.6 + 0.5)
        w, _ = fb.measure(t, "sans_lg")
        put(fb, t, W - 34 - w, 118, FG, "sans_lg")
        put(fb, "km/h", W - 34 - fb.measure("km/h", "sans")[0], 170, DIM)
        put(fb, "R" if s[18] == 0 else str(s[18]), W - 190, 118, AMBER, "sans_lg")
        rev = int(clamp(s[3] / 7900, 0.0, 1.0) * 14 + 0.5)
        for i in range(14):
            if i < rev:
                fb.rect(W - 190 + i * 11, 212, 8, 9, RED if i > 11 else AMBER if i > 9 else FG)
            else:
                fb.blend(W - 190 + i * 11, 212, 8, 9, 0x000000, 90)

    def draw_hands(self, fb):
        h = self.hands
        # the wheel: a line with the thumb's place on it
        y = H - 130
        x0 = clamp(h.x0 if h.who is not None else 170, 120, 260)
        fb.blend(int(x0) - 105, y - 2, 210, 4, 0xFFFFFF, 80)
        fb.blend(int(x0) - 1, y - 12, 2, 24, 0xFFFFFF, 80)
        x = x0 + h.steer * 105
        fb.disc(x, y, 34, 0xFFFFFF, 110 if h.who is not None else 45)
        fb.ring(x, y, 35, 3, 0xFFFFFF, 190)
        for x0, x1, name, on, col in ((h.BRAKE, 556, "BRAKE", h.brake, RED), (568, W - 14, "GAS", h.gas, GREEN)):
            on = on > 0
            fb.blend(x0, H - 214, x1 - x0, 172, col if on else 0xFFFFFF, 105 if on else 26)
            fb.blend(x0, H - 46, x1 - x0, 5, col, 255 if on else 150)
            w, _ = fb.measure(name, "sans")
            put(fb, name, (x0 + x1 - w) // 2, H - 94, FG)
        if self.count > 0:
            x, y, w, h = HELP_BOX
            fb.blend(x, y, w, h, 0x000000, 130)
            fb.blend(x, y + h - 5, w, 5, (RED, AMBER, GREEN)[aid[0]], 255)
            t = "TAP: " + HELP[aid[0]]
            put(fb, t, W // 2 - fb.measure(t, "sans")[0] // 2, y + 18, FG)
            for name, x in (("SLIDE TO STEER", 180), ("BOTH: DRIFT", 562)):
                w, _ = fb.measure(name, "sans")
                put(fb, name, x - w // 2, H - 262, FG)


def put(fb, text, x, y, color, font="sans"):
    """Text on a photograph: a soft dark edge keeps it readable. Returns where it ends."""
    x, y = int(x), int(y)
    fb.text(text, x + 2, y + 2, 0x14181C, 1, None, font)
    return fb.text(text, x, y, color, 1, None, font)


def middle(fb, text, y, color, font):
    w, _ = fb.measure(text, font)
    x = (W - w) // 2
    put(fb, text, x, y, color, font)


_card = None


def preview(fb, x, y, w, h, t):
    """The menu's card: a photograph from the game, the view gliding over it."""
    global _card
    if _card is None:
        _card = False
        try:
            with open(CARD, "rb") as f:
                cw, ch = struct.unpack("<2I", f.read(8))
                c = fbdev.FB(None, cw, ch)
                f.readinto(c)
                _card = c
        except (OSError, ValueError, MemoryError):
            pass
    if _card:
        k = 0.5 - 0.5 * math.cos(t * 0.35)
        fb.blit(_card, x, y, 0, int((_card.width - w) * k), max(0, (_card.height - h) // 2), w, min(h, _card.height))
        return
    fb.gradient(x, y, w, h * 2 // 3, 0x4A6A8C, 0xE8C8A0)
    fb.gradient(x, y + h * 2 // 3, w, h - h * 2 // 3, 0x4A4C50, 0x24262A)
    fb.tri(x, y + h * 2 // 3, x + w * 0.3, y + 30, x + w * 0.6, y + h * 2 // 3, 0x5A6858)
    fb.tri(x + w * 0.4, y + h * 2 // 3, x + w * 0.75, y + 50, x + w, y + h * 2 // 3, 0x48564A)
