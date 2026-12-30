# HIGH ROAD: an open car, two people in it, and a road along the sea, for
# the arcade page.
#
# The picture and the car are not made here. They are the work of a program
# of their own (src/, in C): it draws the landscape in 3D on the phone's GPU,
# moves the car and the two in it. This file is the game around it: two
# thumbs, the clock and its gates, the weather, the hour, points, hearts,
# the dials, the sounds and what the passenger says.
#
# The left thumb steers: put it down anywhere on the left and slide it, as
# far as you want to turn. The right thumb has the pedals: GAS outside, BRAKE
# inside, and between them both at once. Both of them in a bend (or the brake
# alone) start a drift; it lasts while the thumb holds the bend, goes round
# tighter than the car could otherwise, and ends in a turbo. The longer it
# was, the longer that lasts: the sparks turn blue, orange, pink.
#
# The sign at the top is a rally co-driver's note: the next bend, how tight
# it is and how far. Green: flat out. Amber: drift. Red: brake now.
#
# Nothing breaks. A big crash throws the car into the air, over and over, and
# back onto the road; it costs seconds and her good mood. That has five
# hearts: drifts, close calls and jumps fill them, and points count double
# while they are full. Only the clock ends the game.
#
# A lap is 8.5 km with eight gates. Every gate adds time, less from lap to
# lap, and the day goes on: noon, gold, a pink evening, night.
import math
import os
import select
import struct
import time

import fbdev
import soundtrack
from gamekit import W, H, Floaters, clamp, mix, rnd, scale, text_center, text_center_font


HERE = __file__.rsplit("/", 1)[0]
ENGINE = (HERE + "/bin/run", HERE + "/data/drive.pak")
CARD = HERE + "/card.raw"
RUN = "/run/drive"
BOT = "/run/drive.bot"       # for tests: with a number in it (85) the engine drives itself, that well,
                             # and the frame rate goes to the log
ASK = "<2I19f5i3f7i40s"
SAY = "<2I16f13i10f"
MAGIC = 0x36565244
FRAME, START, BACK, END = 0, 1, 2, 3
HIT_BUSH = 5

FG, DIM = 0xF2F4F6, 0xA8B0B8
# the engine makes the sound, too (src/sound.h): what begins now, how a line is said
BIP, GO, GATE, LOVE, LOST, THUNDER, RUSTLE, SWAP = 1, 2, 3, 4, 5, 6, 7, 8
CALM, ANGRY, SCREAM, HAPPY, HIM = 0, 1, 2, 3, 4      # + HIM: he says it
HOW = {"scream": SCREAM, "crash": ANGRY, "again": ANGRY, "car": ANGRY, "scrape": ANGRY, "dirt": ANGRY, "near": ANGRY, "warn": ANGRY, "swap": ANGRY,
       "drift": HAPPY, "air": HAPPY, "love": HAPPY, "sun": HAPPY, "gate": HAPPY}
QUIET = (0.0, 0.6, 0.0, 0, 0, 0, 0, 0, 0, 0, b"")

RED, AMBER, GREEN = 0xFF4438, 0xFFB02E, 0x4CD964

DS = 2.0             # metres from one sample of the track to the next
TIGHT = 0.0085       # bends sharper than this (1/m) are announced
# seconds a brisk drive takes from each gate to the next
PAR = (18, 17, 21, 16, 24, 21, 20, 23)
def slack(lap):                                # how much more than that a lap gives: less every time
    return max(0.6, SLACK[aid[0]] * 0.85 ** lap)

def heat(lap):                                 # how thick the traffic is, 0..1: more every time
    return min(1.0, HEAT[aid[0]] + 0.25 * lap)

# weather by gate, lap after lap: (water on the road, clouds, snow, drops falling)
SUN, DAMP, RAIN, SNOW = (0, 0, 0, 0), (0.75, 0.12, 0, 0), (1, 1, 0, 1), (0, 0.92, 1, 1)
SKY = ((SUN, SUN, SUN, SUN, SUN, SUN, DAMP, SUN),
       (SUN, SUN, SUN, SNOW, SNOW, SUN, SUN, SUN),
       (SUN, RAIN, DAMP, SUN, SUN, SNOW, SUN, SUN))

# How much the car helps, chosen by a tap while the start counts down, and
# kept. It goes round the road's bends by itself, more or less, and gives way
# a little to a car it would just clip. EASY also lifts and brakes in time.
# (test.sh people: how far simulated people get with each.)
HELP = ("PRO", "NORMAL", "EASY")
AID = (0.10, 0.32, 0.90)
SLACK = (1.45, 1.45, 1.50)
HEAT = (0.60, 0.40, 0.15)
KEEP = 12.0          # so many of the seconds saved count at a gate
COST = 3             # seconds a big crash costs
PATIENCE = 3         # big crashes until the passenger has had enough and they swap seats
POINTS = (1.5, 1.0, 0.7)
HELP_FILE = "/data/var/drive.help"
HELP_BOX = (W // 2 - 150, 950, 300, 76)
aid = [1]

# the passenger: she, and after they have swapped seats, he
HERS = {
    "scream": ("AAAAAAAH!", "NOOOOOO!", "NOT AGAAAAIN!"),
    "crash": ("MY HAIR!", "ARE YOU INSANE?!", "WHO GAVE YOU A LICENSE?", "I'M TELLING YOUR MOTHER!",
              "I JUST HAD IT DONE!", "MY SUNGLASSES!", "I SAID LEFT! LEFT!"),
    "again": ("SERIOUSLY?!", "ARE YOU DOING THIS ON PURPOSE?", "I'M NOT TALKING TO YOU.", "NEXT TIME I TAKE THE BUS.", "WE ARE OVER."),
    "car": ("HEY!", "WATCH IT!", "SORRY! SORRY!", "EYES ON THE ROAD!", "HE HAD RIGHT OF WAY!"),
    "scrape": ("THE PAINT!", "THAT IS WHAT THE RAIL IS FOR?", "ROAD. MIDDLE. PLEASE."),
    "dirt": ("THIS IS NOT A ROAD!", "THE ROAD IS OVER THERE!", "UGH, DUST!"),
    "bush": ("THERE ARE LEAVES IN MY HAIR!", "WAS THAT A HEDGEHOG?"),
    "drift": ("WHEEE!", "AGAIN! AGAIN!", "SHOW-OFF...", "OK, THAT WAS COOL"),
    "near": ("EEK!", "TOO CLOSE!", "I SAW HIS FACE!"),
    "air": ("WE'RE FLYING!", "WOOOHOOO!"),
    "love": ("I LOVE THIS CAR!", "BEST DAY EVER!", "FASTER! FASTER!"),
    "rain": ("THE ROOF! CLOSE THE ROOF!", "IT'S RAINING. INSIDE!"),
    "snow": ("SNOW?! WITHOUT A ROOF?!", "BRRR! I CAN'T FEEL MY EARS!"),
    "sun": ("OH, LOOK AT THAT VIEW!", "SUN! FINALLY."),
    "gate": ("NICE!", "KEEP GOING!", "WE MADE IT!"),
    "hurry": ("STEP ON IT!", "WE'RE GOING TO BE LATE!"),
    "slow": ("MY GRANDMA DRIVES FASTER", "ARE WE THERE YET?"),
    "wrong": ("WE CAME FROM THERE!",),
    "end": ("I'M CALLING A TAXI.", "SAME TIME TOMORROW?"),
    "warn": ("DO THAT AGAIN AND I DRIVE.", "ONE MORE AND I TAKE THE WHEEL!"),
    "swap": ("THAT'S IT. MOVE OVER!", "OUT! I'M DRIVING!", "GIVE ME THAT WHEEL!"),
    "reply": ("YOU WERE WORSE!", "FINE. MORE TIME TO WAVE.", "RUDE."),
}
HIS = {
    "scream": ("WAAAAAH!", "MAMAAAA!", "NOOOOOO!"),
    "crash": ("MY CAR!", "IT WAS NEW!", "AND I WAS THE BAD DRIVER?!", "MY BEAUTIFUL CAR!", "THAT WAS A TREE. WAS.", "THE INSURANCE! OH NO."),
    "again": ("I CAN'T LOOK.", "IS THAT HOW YOU PARK, TOO?", "I WANT TO GET OUT."),
    "car": ("BRAKE! BRAKE!", "THE OTHER PEDAL!", "OH NO. OH NO.", "MIRROR! MIRROR!"),
    "scrape": ("THE PAINT! THE PAINT!", "THAT WAS THE RAIL.", "LEFT. YOUR OTHER LEFT."),
    "dirt": ("THE ROAD! WHERE IS THE ROAD?", "IT IS NOT A TRACTOR!", "I JUST WASHED IT!"),
    "bush": ("I SWALLOWED A LEAF.", "HELLO, BUSH."),
    "drift": ("OK. RESPECT.", "MY TYRES!", "HOW DO YOU DO THAT?"),
    "near": ("MOMMY!", "TOO CLOSE! TOO CLOSE!", "I CLOSED MY EYES."),
    "air": ("PUT IT DOWN! DOWN!", "WE HAVE LEFT THE ROAD!"),
    "love": ("OK, YOU ARE GOOD!", "GO! GO! GO!", "I SHOULD SIT HERE MORE OFTEN!"),
    "rain": ("MY SEATS! THE LEATHER!", "WHERE IS THE ROOF BUTTON?"),
    "snow": ("I'M WEARING A T-SHIRT!", "MY HAIR IS FROZEN!"),
    "sun": ("AH. MUCH BETTER.", "NICE DAY TO BE ALIVE. STILL."),
    "gate": ("NOT BAD!", "WE ARE STILL ALIVE!", "KEEP IT UP!"),
    "hurry": ("FASTER! WAIT. NO. YES!", "THE CLOCK! THE CLOCK!"),
    "slow": ("EVEN I WAS FASTER.", "THERE IS A SIXTH GEAR."),
    "wrong": ("TURN AROUND. PLEASE.",),
    "end": ("NEXT TIME WE TAKE THE TRAIN.", "CAN I HAVE MY CAR BACK?"),
    "warn": ("ONCE MORE AND I TAKE OVER.", "LAST CHANCE, MY LOVE."),
    "swap": ("OK. MY TURN. PLEASE!", "MOVE OVER, MY LOVE!", "STOP! LET ME DRIVE!"),
    "reply": ("FINE. YOU TRY IT.", "I HAD IT UNDER CONTROL!", "BUT IT'S MY CAR!"),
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

    def frame(self, cmd, dt, steer, gas, brake, sky, lamps, flash, fade, mood, talk, grade, bot, station, wait=3000, lap=0, hear=QUIET, she=False):
        """Ask for a frame; returns what the car is doing (a tuple, SAY), or None."""
        if not self.ok:
            return None
        self.ask_f.write(struct.pack(ASK, MAGIC, cmd, dt, steer, gas, brake, sky[0], sky[1], sky[2], sky[3], lamps, flash,
                                     fade[0], fade[1], fade[2], fade[3], AID[aid[0]], heat(lap), mood, talk, grade, 0, 0, bot, station, int(she), *hear))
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
            self.ask_f.write(struct.pack(ASK, MAGIC, END, *([0.0] * 19 + [0] * 5), *QUIET))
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
        self.time_left = 9.0 + PAR[0] * slack(0)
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
        self.begins = []             # sounds: (which, how many semitones up)
        self.aloud = (CALM, "")      # what she says next, and how
        self.line = None             # [text, seconds left, how important]
        self.banner = None           # [big, small, seconds left, colour]
        self.dist = 0.0
        self.air = 0.0
        self.scraping = 0.0
        self.mood = 0.6              # hers, 0..1: five hearts
        self.fever = False
        self.scold = 0               # big crashes she has not commented on yet
        self.crashes = 0
        self.she = False             # who drives: he, or she
        self.strikes = 0             # this driver's big crashes
        self.swap = 0.0              # seconds left of changing seats
        self.beat = 0.0
        self.grade = 0.0             # the hour
        self.charged = 0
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
            self.s = self.engine.frame(START, 0.0, 0, 0, 0, self.sky, 0, 0, (0, 0, 0, 1), 0.6, 0, 0, 0, 2, 15000)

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
        a = (HIS if self.she else HERS)[kind]
        self.line = [a[int(rnd() * len(a))], 2.0 + 0.4 * prio, prio]
        self.aloud = (HOW.get(kind, CALM) + (HIM if self.she else 0), self.line[0])

    def fx(self, what, pitch=0):
        self.begins.append((what, pitch))

    def hear(self):
        """What the engine should be heard with, for this frame."""
        q = self.begins
        a = q.pop(0) if q else (0, 0)
        b = q.pop(0) if q else (0, 0)
        how, line = self.aloud
        self.aloud = (CALM, "")
        loud = 1e-6 if self.bot else soundtrack.gain() / 4096      # a test drive plays, too, but nobody hears it
        return (loud, self.mood, self.grade, 0 if self.count > 0 else 2 if self.ending > 0 else 1, int(self.fever),
                a[0], b[0], a[1], b[1], how, line.encode())

    def award(self, pts, label, col):
        pts *= self.combo * (2 if self.fever else 1)
        self.score += pts
        self.text.add(W / 2, 500, "%s +%d" % (label, pts), col, 3, 1.1)
        self.combo = min(9, self.combo + 1)
        self.combo_t = 6.0

    def feel(self, by):
        """Something the passenger likes, or does not."""
        self.mood = clamp(self.mood + by, 0.0, 1.0)
        self.beat = 0.5
        if self.mood >= 0.99 and not self.fever:
            self.fever = True
            self.text.add(W / 2, 420, "%s LOVES IT!  X2" % ("HE" if self.she else "SHE"), 0xFF5FA2, 5, 1.6)
            self.fx(LOVE)
            self.say("love", 2)
        elif self.mood < 0.75:
            self.fever = False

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
            self.fx(BIP, 7)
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
                self.fx(BIP)
                self.kit.buzz.pulse(20, 0.4)
            elif self.count <= 0:
                self.fx(GO)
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
        if self.swap > 0 and self.ending <= 0:
            gas = self.seats(dt, gas)
        self.weather(dt)
        f = max(self.fade, 0.0)
        if self.back > 0:
            f = max(f, 1 - abs(self.back - 0.4) / 0.4)
        self.fade = max(0.0, self.fade - dt * 1.6)
        self.flash = max(0.0, self.flash - dt * 3.5)
        s = self.engine.frame(cmd, dt, -steer, gas, brake, self.sky, self.lamps, self.flash * 0.45, (0.0, 0.0, 0.0, min(1.0, f)),
                              self.mood, 1.0 if self.line and self.line[1] > 0.5 else 0.0, self.grade,
                              self.bot if self.count <= 0 and self.ending <= 0 else 0, 0, lap=self.lap, hear=self.hear(), she=self.she)
        if self.bot:
            self.measure(dt)
        if s is None:
            return
        self.s = s
        self.hands_feel(s, dt)
        if self.ending > 0:
            self.ending -= dt
            if self.ending <= 0:
                self.over = True
            return
        if self.count <= 0:
            self.rules(s, dt, gas)

    def seats(self, dt, gas):
        """Three big crashes: the passenger takes the wheel, as they go."""
        t = self.swap
        self.swap -= dt
        if t > 1.7 >= self.swap:
            self.she = not self.she
            self.strikes = 0
            self.mood = max(self.mood, 0.45)
            self.fever = False
            self.fx(SWAP)
            self.kit.buzz.pulse(40, 0.6)
            self.banner = ["SHE DRIVES", "FASTER, BUT LOOSER", 2.4, 0xFF5FA2] if self.she else ["HE DRIVES", "SLOWER, BUT STEADY", 2.4, 0x5AC8FA]
        elif self.swap <= 0:
            self.line = None
            self.say("reply", 3)
        return 0.0 if 0.75 < self.swap <= 1.7 else gas       # nobody is at the pedals

    def measure(self, dt):
        n = self.frames
        n[0] += 1
        n[2] = max(n[2], dt)
        now = time.ticks_ms()
        t = time.ticks_diff(now, n[1])
        if t >= 5000:
            print("drive: %.1f fps, slowest %d ms, engine %.0f ms, gate %d, %s" % (
                n[0] * 1000 / t, n[2] * 1000, self.s[38] if self.s else 0, self.gate, self.sky))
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
        # the hour: four gates from one to the next, and back again after the night
        q = ((self.gate - 1) / 4) % 6
        self.grade += clamp((q if q <= 3 else 6 - q) - self.grade, -0.06 * dt, 0.06 * dt)
        self.lamps += clamp((1.0 if k[1] > 0.5 or self.grade > 2.1 else 0.0) - self.lamps, -dt, dt)
        if want is RAIN and k[3] > 0.7:
            self.bolt -= dt
            if self.bolt <= 0:
                self.bolt = 7 + rnd() * 10
                self.flash = 1.0
                self.fx(THUNDER)

    def hands_feel(self, s, dt):
        kit = self.kit
        speed, slip = abs(s[2]), max(s[9], s[10])
        wet = max(self.sky[0], self.sky[2])
        # kerb and grass, the tyres letting go, the gears
        self.rumble -= dt
        if self.rumble <= 0 and speed > 4 and s[12] <= 0:
            if s[24] > 0:
                self.rumble = 0.085
                kit.buzz.pulse(24, min(0.9, 0.25 + speed / 60 + 0.15 * s[24]))
            elif slip > 1.1 and wet < 0.5:
                self.rumble = 0.11
                kit.buzz.pulse(12, 0.25)
        if s[22]:
            kit.buzz.pulse(10, 0.3)

    def rules(self, s, dt, gas):
        speed = s[2]
        kit = self.kit
        self.time_left -= dt
        self.lap_t += dt
        self.dist += max(0.0, speed) * dt
        self.score += int(max(0.0, speed) * dt * 2.2 + rnd())
        if self.combo_t > 0:
            self.combo_t -= dt
            if self.combo_t <= 0:
                self.combo = 1
        # her mood goes back to the middle by itself, slowly
        self.mood += clamp(0.45 - self.mood, -0.010 * dt, 0.012 * dt)
        self.beat = max(0.0, self.beat - dt)
        # gates
        if s[19] >= 0 and s[19] == self.gate % 8:
            self.passed_gate(s)
        # passing others
        if s[20]:
            self.award(500, "CLOSE CALL", 0x5AC8FA)
            self.feel(0.07)
            self.say("near", 1, 0.5)
        elif s[21]:
            self.award(150, "OVERTAKE", FG)
            self.feel(0.012)
        # a drift: how long decides about the turbo after it
        if s[40] > 0:
            self.drift = s[40]
            n = 3 if s[40] > 2.2 else 2 if s[40] > 1.3 else 1 if s[40] > 0.75 else 0
            if n > self.charged:
                kit.buzz.pulse(14, 0.4)
            self.charged = n
        elif self.drift > 0:
            if s[28]:
                self.award(int(self.drift * 400), ("DRIFT", "DRIFT", "SUPER DRIFT", "MEGA DRIFT")[self.charged], (FG, 0x5AC8FA, AMBER, 0xFF5FA2)[self.charged])
                self.feel(0.05 + 0.04 * self.charged)
                self.say("drift", 1, 0.6)
            self.drift = 0.0
            self.charged = 0
        if s[28]:
            kit.buzz.pulse(70, 0.8)
        # in the air, and down again
        if s[12] > 0:
            self.air = max(self.air, s[12])
        elif self.air > 0:
            if self.air > 0.35:
                self.award(int(self.air * 800), "AIR", 0x5AC8FA)
                self.feel(0.05)
                self.say("air", 1, 0.6)
            self.air = 0.0
        if s[17] > 1.5:
            kit.buzz.pulse(60, 0.9)
        # what it ran into
        hit, what = s[15], s[23]
        if what == HIT_BUSH:
            if hit > 0 and self.said.get("rustle", -9) < self.t - 0.4:
                self.said["rustle"] = self.t
                self.fx(RUSTLE)
                self.say("bush", 1, 0.3)
        elif s[29]:                                  # a big one: into the air
            kit.buzz.pulse(230, 1.0)
            self.combo = 1
            self.crashes += 1
            self.strikes += 1
            self.time_left = max(1.0, self.time_left - COST)
            self.text.add(W / 2, 560, "-%d s" % COST, RED, 5, 1.6)
            self.scold = 1
            self.feel(-0.34)
            self.text.add(W / 2, 470, ("CRASH!", "BOOM!", "KA-POW!")[self.crashes % 3], RED, 6, 1.6)
            self.line = None
            self.say("scream", 3)
        elif hit > 1.2:
            kit.buzz.pulse(60 + int(min(hit, 14) * 8), 1.0)
            self.combo = 1
            self.feel(-0.05 if hit < 4 else -0.10)
            self.say("car" if what == 3 else "scrape", 2)
        if self.scold and not s[30]:                 # down again: now he hears it
            self.scold = 0
            self.line = None
            if self.strikes >= PATIENCE and self.swap <= 0:
                self.say("swap", 3)
                self.swap = 3.2
            else:
                self.say("warn" if self.strikes == PATIENCE - 1 else "again" if self.crashes % 4 == 0 else "crash", 3)
        if s[16] > 0.1:
            self.scraping -= dt
            if self.scraping <= 0:
                self.scraping = 0.12
                kit.buzz.pulse(30, 0.7)
        # lost: put back on the road
        if s[24] == 2 and speed > 3:
            self.off += dt
            self.mood = max(0.0, self.mood - 0.03 * dt)
            if self.off > 0.8:
                self.say("dirt", 1)
        else:
            self.off = 0.0
        lost = not s[30] and (abs(s[14]) > 45 or (abs(speed) < 1.2 and (abs(s[14]) > 7 or gas > 0)))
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
                self.fx(BIP, 5)
        if self.time_left <= 0:
            self.time_left = 0.0
            self.finish("TIME UP")

    def passed_gate(self, s):
        kit = self.kit
        g = self.gate % 8
        more = PAR[g] * slack(self.lap + (1 if g == 0 else 0))
        keep = min(self.time_left, KEEP)         # what was saved counts, up to a point
        self.score += int(self.time_left * 60)
        self.time_left = keep + more
        self.gate += 1
        self.fx(GATE)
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
        self.feel(0.06)
        self.score += 200 * int(self.mood * 5 + 0.5)

    def finish(self, why):
        self.end_text = why
        self.score = int(self.score * POINTS[aid[0]])
        self.ending = 2.6
        self.banner = [why, "%.1f KM" % (self.dist / 1000), 9.0, RED]
        self.fx(LOST)
        self.kit.buzz.pulse(150, 1.0)
        self.say("end", 3)

    # ---------------------------------------------------------------- the dials
    def draw(self):
        fb = self.fb
        if not self.engine.ok:
            fb.gradient(0, 0, W, H, 0x10151C, 0x2A3440)
            text_center_font(fb, self.engine.why, 560, FG, "sans_lg")
            if self.engine.why == "NOT INSTALLED":
                text_center_font(fb, "Run tools/app.sh install highroad", 640, DIM)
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
            # a speech bubble, its tail towards her
            w, h = fb.measure(self.line[0], "sans")
            x, y, hot = (W - w) // 2 - 24, 1004, self.line[2] >= 3
            col = 0xFFE14A if hot else 0xFFFFFF
            fb.tri(W // 2 + 40, y + 4, W // 2 + 84, y + 4, W // 2 + 74, y - 30, col)
            fb.rect(x + 8, y, w + 32, h + 24, col)
            fb.rect(x, y + 8, w + 48, h + 8, col)
            for cx, cy in ((x + 8, y + 8), (x + w + 39, y + 8), (x + 8, y + h + 15), (x + w + 39, y + h + 15)):
                fb.disc(cx, cy, 8, col)
            fb.text(self.line[0], x + 24, y + 12, 0xC01818 if hot else 0x181C22, 1, None, "sans")

    def draw_clock(self, fb):
        t = self.time_left
        col = FG if t > 8 or int(self.t * 4) % 2 else RED
        put(fb, "%d" % int(math.ceil(t)), 34, 26, col, "sans_lg")
        put(fb, "LAP %d   %d / 8" % (self.lap + 1, (self.gate - 1) % 8), 34, 84, FG)
        w = put(fb, "%d" % self.score, 34, 120, DIM)
        if self.combo > 1:
            put(fb, "x%d" % self.combo, w + 14, 120, AMBER)
        # the passenger's patience with whoever drives
        w = put(fb, "SHE DRIVES" if self.she else "HE DRIVES", 34, 200, DIM)
        for i in range(PATIENCE):
            x, y = w + 24 + i * 28, 215
            if i < self.strikes:
                fb.line(x - 7, y - 7, x + 7, y + 7, RED, 5)
                fb.line(x - 7, y + 7, x + 7, y - 7, RED, 5)
            else:
                fb.disc(x, y, 4, 0xFFFFFF, 120)
        # and mood: five hearts
        full = self.mood * 5
        for i in range(5):
            k = clamp(full - i, 0.0, 1.0)
            r = 10 + (2.5 * math.sin(self.t * 9 - i) if self.fever else 5 * self.beat if k > 0 else 0)
            heart(fb, 48 + i * 34, 178, r + 2, 0x20262E)
            if k > 0.15:
                heart(fb, 48 + i * 34, 178, r * (0.55 + 0.45 * k), 0xFF3B6B)

    def draw_note(self, fb, s):
        """The co-driver's sign: the next bend."""
        k, far = s[33], s[34]
        if abs(k) < TIGHT or far > 230 or self.ending > 0:
            return
        v = max(s[2], 0.0)
        g = 30.0 * (1 - 0.10 * self.sky[0]) * (1 - 0.18 * self.sky[2])
        ok = math.sqrt(g / abs(k))                        # the speed it can be taken at
        need = max(0.0, v * v - ok * ok * 1.4) / 44       # metres of braking to where a drift will do
        if v <= ok * 1.03:
            col, what = GREEN, ""
        elif need < far * 0.7:
            col, what = AMBER, "DRIFT"
        else:
            col, what = RED, "BRAKE"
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
        m = what or ("%d m" % (int(far / 10) * 10) if far > 12 else "NOW")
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

        if s[40] > 0 or s[39] > 0:               # a drift filling up, a turbo running out
            col = (0xFFFFFF, 0x5AC8FA, AMBER, 0xFF5FA2)[self.charged] if s[40] > 0 else 0xFF7A2E
            fb.blend(W - 190, 230, 152, 12, 0x000000, 110)
            fb.rect(W - 190, 230, int(152 * min(1.0, (s[40] if s[40] > 0 else s[39]) / 2.6)), 12, col)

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


def heart(fb, x, y, r, col):
    fb.disc(x - r * 0.52, y - r * 0.30, r * 0.60, col)
    fb.disc(x + r * 0.52, y - r * 0.30, r * 0.60, col)
    fb.tri(x - r * 1.05, y - r * 0.02, x + r * 1.05, y - r * 0.02, x, y + r * 1.10, col)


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
