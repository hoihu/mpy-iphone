# The camera over Wi-Fi, for a browser on the computer or another phone, and for
# VLC, OBS or Home Assistant (RTSP). The program in src/ does it all; this is its
# switch, its address and its settings.
#
# It starts switched off. Switched on it goes on in the background and with the
# display dark, and keeps the phone awake; the camera itself runs only while
# somebody watches, or while this pane shows its picture. The address has a code in it, and who does not have the
# address sees nothing. "New address" makes another and sends the viewers away.
# Sound has a switch of its own, off at first, here and on the page; with it on,
# the microphones run while a viewer listens, and the button is lit then.
import json
import os
import struct
import time

import appkit
import bus
import fbdev
from . import icons, qr

W, H = appkit.W, appkit.H
M = 32
BG = 0x0B0E14
CARD = 0x171C26
EDGE = 0x2A3240
FG = 0xF2F6FC
DIM = 0x98A3B5
OFF = 0x4A5568
LIVE = 0xFF9F5A
INK = 0x1A1008

RUN = "/run/webcam"
FILE = "/data/var/webcam.json"
HERE = __file__.rsplit("/", 1)[0] if "/" in __file__ else "."
LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"     # none that looks like another

CAMERAS = (("rear", "Back"), ("front", "Front"))
QUALITIES = {"rear": (("low", "360p"), ("medium", "720p"), ("high", "1080p")),      # as in src/main.c
             "front": (("low", "360p"), ("medium", "720p"), ("high", "960p"))}

POWER = (M, 32, W - 2 * M, 124)
VIEW = (W - M - 304, 180, 304, 540)             # the camera's picture (src/preview.h)
VIEW_MS = 66
HINT_MS = 2500                                  # on the whole screen: how to leave it
QR_SIZE = 366
LEFT = VIEW[0] - 16                             # what is beside it ends here
LINE_Y = VIEW[1] + VIEW[3] + 28
ROW1, ROW2, ROW_H = 860, 960, 84
HALF = W // 2 - M - 8                           # two things in a row
RIGHT = W // 2 + 8
CORNER = [20 - int((400 - (19.5 - i) ** 2) ** 0.5 + 0.5) for i in range(20)]     # what a round corner cuts off


def new_code():
    return "".join([LETTERS[b % len(LETTERS)] for b in os.urandom(32) if b < 256 - 256 % len(LETTERS)][:8])


def load():
    try:
        with open(FILE) as f:
            c = json.load(f)
        if isinstance(c, dict):
            return c
    except (OSError, ValueError):
        pass
    return {}


class Server:
    """The program that streams, and the talk with it."""

    def __init__(self, conf):
        os.system("killall webcam 2>/dev/null; mkdir -p -m 700 %s; cd %s && rm -f ask state state.new preview log; mkfifo -m 600 ask" % (RUN, RUN))
        # It ends when nobody has `ask` open for writing any more. So it starts
        # before that is open here: it would inherit it.
        os.system("%s/bin/webcam -c %s -s %s/state -v %s/preview <%s/ask >%s/log 2>&1 &" % (HERE, conf["code"], RUN, RUN, RUN, RUN))
        self.ask = open(RUN + "/ask", "r+b")
        self.since = time.ticks_ms()
        self.say("camera", conf["camera"])
        self.say("quality", conf["quality"])
        self.say("sound", "on" if conf["sound"] else "off")

    def say(self, what, value=""):
        try:
            self.ask.write(("%s %s\n" % (what, value)).encode())
        except OSError:
            pass

    def state(self):
        """What it last said, {} while it starts, None if it is not there."""
        age = time.ticks_diff(time.ticks_ms(), self.since)
        try:
            if age > 4000 and time.time() - os.stat(RUN + "/state")[8] > 5:
                return None
            with open(RUN + "/state") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {} if age < 4000 else None

    def end(self):
        self.say("quit")
        self.ask.close()
        os.system("rm -f %s/state %s/preview" % (RUN, RUN))


class View:
    """The small pictures that the server makes of the camera's."""

    def __init__(self):
        self.f = None
        self.n = 0
        self.fb = None

    def next(self):
        """The newest picture, None if it was already here."""
        try:
            if self.f is None:
                self.f = open(RUN + "/preview", "rb")
            self.f.seek(0)
            n, w, h, _ = struct.unpack("<4I", self.f.read(16))
            if n == self.n or not 0 < w <= W or not 0 < h <= H:
                return None
            if self.fb is None or (self.fb.width, self.fb.height) != (w, h):
                self.fb = fbdev.FB(None, w, h)
            self.f.seek(16 + n % 2 * W * H * 4)
            self.f.readinto(self.fb)
            self.n = n
            return self.fb
        except (OSError, ValueError):
            return None

    def close(self):
        if self.f:
            self.f.close()
        self.f = self.fb = None


class Main(appkit.App):
    def __init__(self, ctx):
        super().__init__(ctx)
        c = load()
        self.conf = {
            "code": c.get("code") or new_code(),
            "camera": "front" if c.get("camera") == "front" else "rear",
            "sound": c.get("sound") is True,
            "quality": c.get("quality") if c.get("quality") in ("low", "medium", "high") else "medium",
        }
        if c.get("code") != self.conf["code"]:
            self.save()
        self.server = None
        self.state = {}
        self.trouble = ""
        self.subs = ()              # while it is on
        self.ip = None
        self.told = 0               # ticks of the last word to it: its state may be older
        self.drawn = {}
        self.front = False          # this pane is on the screen
        self.view = None            # View, while it is on
        self.full = 0               # the picture fills the screen: since then (ticks)

    # --- life ---------------------------------------------------------------
    @property
    def keep(self):
        return self.server is not None

    def open(self):
        self.frame()
        self.draw()
        self.subscribe("wifi", self.on_wifi)

    def enter(self):
        self.front = True
        self.look()
        self.dirty = self.draw() or self.dirty

    def leave(self):
        self.front = False
        self.fill(False)
        self.look()

    def look(self):
        if self.server:
            self.server.say("preview", "off" if not self.front else "full" if self.full else "small")

    def fill(self, on):
        """The picture on the whole screen, or beside the code again."""
        if bool(self.full) == on:
            return
        self.full = (time.ticks_ms() or 1) if on else 0
        self.look()
        if not on:
            self.drawn = {}
            self.frame()
            self.draw()
            self.dirty = True

    def close(self):
        self.stop()

    def save(self):
        try:
            with open(FILE + ".tmp", "w") as f:
                json.dump(self.conf, f)
            os.rename(FILE + ".tmp", FILE)
        except OSError:
            pass                    # no /data: a new code next time

    def start(self):
        self.trouble = ""
        self.state = {}
        self.server = Server(self.conf)
        self.told = time.ticks_ms()
        self.view = View()
        self.look()
        # wherever the user is, and with the display dark
        self.subs = [bus.subscribe("time", self.on_time, "webcam"), bus.subscribe("side", self.on_side, "webcam")]
        self.ctx.stay_awake(True)

    def stop(self):
        if self.server:
            self.server.end()
            self.server = None
            self.view.close()
            self.view = None
            self.fill(False)
            for s in self.subs:
                bus.unsubscribe(s)
            self.subs = ()
            self.ctx.stay_awake(False)
        self.state = {}

    # --- what happens ---------------------------------------------------------
    def on_wifi(self, w):
        self.ip = w.get("ip") if w and w.get("state") == "connected" else None
        self.dirty = self.draw() or self.dirty

    def on_side(self, side):
        if self.server and side:
            self.server.say("side", side)       # for a picture that stands upright

    def on_time(self, _):
        if not self.server:
            return
        s = self.server.state()
        if s is None:
            self.stop()
            self.trouble = "The stream stopped"
            try:
                with open(RUN + "/log") as f:
                    print("webcam:", f.read()[-600:])
            except OSError:
                pass
        else:
            self.state = s
            # the page can change them too
            if s and time.ticks_diff(time.ticks_ms(), self.told) > 2500:
                now = {k: s[k] for k in ("camera", "quality", "sound")}
                if any(self.conf[k] != now[k] for k in now):
                    self.conf.update(now)
                    self.save()
        self.dirty = self.draw() or self.dirty

    def on_tap(self, x, y):
        if self.full:
            self.fill(False)
            return
        if x is None or y is None:
            return
        if self.view and x >= VIEW[0] and VIEW[1] <= y < VIEW[1] + VIEW[3]:
            if self.view.n:
                self.fill(True)
            return
        if POWER[1] <= y < POWER[1] + POWER[3]:
            if self.server:
                self.stop()
            else:
                self.start()
        elif ROW1 <= y < ROW1 + ROW_H and x < W // 2:
            self.choose("camera", CAMERAS, x - M)
        elif ROW1 <= y < ROW1 + ROW_H:
            self.choose("quality", QUALITIES[self.conf["camera"]], x - RIGHT)
        elif ROW2 <= y < ROW2 + ROW_H and x < W // 2:
            self.conf["sound"] = not self.conf["sound"]
            self.save()
            if self.server:
                self.told = time.ticks_ms()
                self.server.say("sound", "on" if self.conf["sound"] else "off")
        elif ROW2 <= y < ROW2 + ROW_H:
            self.conf["code"] = new_code()
            self.save()
            if self.server:
                self.server.say("code", self.conf["code"])
        self.dirty = self.draw() or self.dirty

    def choose(self, what, options, x):
        i = max(0, min(len(options) - 1, x * len(options) // HALF))
        self.conf[what] = options[i][0]
        self.save()
        if self.server:
            self.told = time.ticks_ms()
            self.server.say(what, self.conf[what])

    def wait_ms(self):
        return VIEW_MS if self.view else None

    def tick(self):
        picture = self.view.next() if self.view and self.front else None
        if self.full and self.state.get("trouble"):
            self.fill(False)            # that is where it says so
        elif picture and not self.state.get("trouble"):
            small = picture.width <= VIEW[2] and picture.height <= VIEW[3]
            if small != bool(self.full):        # (else it was made before the change)
                self.draw_view(picture) if small else self.draw_full(picture)
                self.dirty = True
        return super().tick()

    # --- the pane ---------------------------------------------------------------
    def address(self, scheme="http"):
        port = self.state.get(scheme, 80 if scheme == "http" else 554)
        usual = 80 if scheme == "http" else 554
        return "%s://%s%s/%s%s" % (scheme, self.ip, "" if port == usual else ":%d" % port, self.conf["code"],
                                   "/" if scheme == "http" else "")

    def draw(self):
        """Draw what differs from what is there; True if anything did."""
        if self.full:
            return False
        on, s = self.server is not None, self.state
        viewers = s.get("viewers", 0)
        if not on:
            words = self.trouble or "The camera over Wi-Fi"
        elif s.get("trouble"):
            words = s["trouble"][:1].upper() + s["trouble"][1:]
        elif viewers:
            words = "%d watching, %d fps, %.1f Mbit/s" % (viewers, int(s["fps"] + 0.5), s["kbit"] / 1000)
        else:
            words = "Nobody is watching"
        changed = self.part("power", (words, on, bool(viewers)), self.draw_power)
        changed |= self.part("address", (on, self.ip, self.conf["code"], s.get("http"), s.get("rtsp")), self.draw_address)
        changed |= self.part("view", (on, bool(s.get("trouble"))), self.draw_no_view)
        c = self.conf
        changed |= self.part("camera", c["camera"], lambda v: self.draw_choice(M, CAMERAS, v))
        changed |= self.part("quality", (c["camera"], c["quality"]), lambda v: self.draw_choice(RIGHT, QUALITIES[v[0]], v[1]))
        changed |= self.part("sound", (self.conf["sound"], self.conf["sound"] and s.get("mic") is True), self.draw_sound)
        changed |= self.part("new", True, self.draw_new)
        return changed

    def part(self, name, value, draw):
        if self.drawn.get(name) == value:
            return False
        self.drawn[name] = value
        draw(value)
        return True

    def centred(self, text, y, color, font="sans", x=W // 2):
        w, _ = self.fb.measure(text, font)
        self.fb.text(text, x - w // 2, y, color, 1, None, font)

    def box(self, x, y, w, h, body, edge=EDGE):
        self.fb.rect(x, y, w, h, BG)        # or the corners keep a rim of what was there
        self.fb.rrect(x, y, w, h, 24, edge)
        self.fb.rrect(x + 2, y + 2, w - 4, h - 4, 22, body)

    def frame(self):
        self.fb.fill(BG)

    def draw_power(self, v):
        line, on, live = v
        fb = self.fb
        x, y, w, h = POWER
        body = LIVE if live else CARD
        self.box(x, y, w, h, body, LIVE if on else EDGE)
        fb.text("Webcam", x + 28, y + 16, INK if live else FG, 1, None, "sans_lg")
        fb.text(line, x + 28, y + 74, INK if live else DIM, 1, None, "sans")
        self.switch(x + w - 96 - 28, y + 20, 96, 52, on, live)

    def draw_address(self, v):
        on, ip = v[:2]
        fb = self.fb
        fb.rect(0, VIEW[1], VIEW[0], VIEW[3], BG)
        fb.rect(0, VIEW[1] + VIEW[3], W, ROW1 - VIEW[1] - VIEW[3] - 8, BG)
        if not on:
            fb.rect(VIEW[0], VIEW[1], W - VIEW[0], VIEW[3], BG)
            self.centred("Shows on any browser in the same Wi-Fi.", 410, DIM)
            self.centred("Only people with the address can watch.", 454, DIM)
            return
        if not ip:
            self.centred("No Wi-Fi", 390, FG, "sans_lg", (M + LEFT) // 2)
            self.centred("The address comes", 460, DIM, "sans", (M + LEFT) // 2)
            self.centred("with the connection.", 500, DIM, "sans", (M + LEFT) // 2)
            return
        rows = qr.make(self.address())
        k = QR_SIZE // (len(rows) + 8)
        size = k * (len(rows) + 8)
        x0, y0 = (M + LEFT - size) // 2, VIEW[1] + (VIEW[3] - size) // 2
        fb.rrect(x0, y0, size, size, 20, 0xFFFFFF)
        for j, row in enumerate(rows):
            i = 0
            while i < len(row):
                n = i
                while n < len(row) and row[n]:
                    n += 1
                if n > i:
                    fb.rect(x0 + (i + 4) * k, y0 + (j + 4) * k, (n - i) * k, k, 0x000000)
                i = n + 1
        for y, icon, text, color in ((LINE_Y, "globe", self.address(), FG), (LINE_Y + 44, "play", self.address("rtsp"), DIM)):
            w, th = fb.measure(text, "sans")
            x = (W - w - 44) // 2
            icons.draw(fb, icon, x, y + th // 2 - 15, 30, color)
            fb.text(text, x + 44, y, color, 1, None, "sans")

    def draw_no_view(self, v):
        if v[0]:
            self.fb.rect(*VIEW, BG)
            self.fb.rrect(*VIEW, 20, CARD)

    def draw_view(self, p):
        fb = self.fb
        x, y, w, h = VIEW
        if self.part("size", (p.width, p.height), lambda _: None):      # another shape than the last one
            self.draw_no_view((True,))
        x += (w - p.width) // 2
        y += (h - p.height) // 2
        fb.blit(p, x, y)
        for i, n in enumerate(CORNER):
            for yy in (y + i, y + p.height - 1 - i):
                fb.rect(x, yy, n, 1, BG)
                fb.rect(x + p.width - n, yy, n, 1, BG)

    def draw_full(self, p):
        fb = self.fb
        y = (H - p.height) // 2
        if p.height < H:
            fb.rect(0, 0, W, y, 0)
            fb.rect(0, y + p.height, W, H - y - p.height, 0)
        fb.blit(p, 0, y)
        if time.ticks_diff(time.ticks_ms(), self.full) < HINT_MS:
            w, th = fb.measure("Tap to go back", "sans")
            fb.rrect((W - w) // 2 - 28, H - 150, w + 56, 64, 32, CARD)
            self.centred("Tap to go back", H - 150 + (64 - th) // 2, FG)

    def draw_choice(self, x, options, chosen):
        self.box(x, ROW1, HALF, ROW_H, CARD)
        for i, (name, title) in enumerate(options):
            x0, x1 = x + HALF * i // len(options), x + HALF * (i + 1) // len(options)
            if name == chosen:
                self.fb.rrect(x0 + 8, ROW1 + 8, x1 - x0 - 16, ROW_H - 16, 18, FG)
            tw, th = self.fb.measure(title, "sans")
            self.fb.text(title, (x0 + x1 - tw) // 2, ROW1 + (ROW_H - th) // 2, INK if name == chosen else DIM, 1, None, "sans")

    def draw_new(self, _):
        fb = self.fb
        self.box(RIGHT, ROW2, HALF, ROW_H, CARD)
        w, th = fb.measure("New address", "sans")
        x = RIGHT + (HALF - w - 48) // 2
        icons.draw(fb, "again", x, ROW2 + ROW_H // 2 - 17, 34, FG)
        fb.text("New address", x + 48, ROW2 + (ROW_H - th) // 2, FG, 1, None, "sans")

    def draw_sound(self, v):
        on, heard = v
        self.box(M, ROW2, HALF, ROW_H, LIVE if heard else CARD, LIVE if on else EDGE)
        icons.draw(self.fb, "mic" if on else "mic off", M + 28, ROW2 + ROW_H // 2 - 22, 44, INK if heard else LIVE if on else FG)
        self.switch(M + HALF - 28 - 74, ROW2 + (ROW_H - 40) // 2, 74, 40, on, heard)

    def switch(self, x, y, w, h, on, live):
        """`live`: on the bright card of something that is going on."""
        self.fb.rrect(x, y, w, h, h // 2, INK if live else LIVE if on else EDGE)
        d = h - 12
        self.fb.rrect(x + w - d - 6 if on else x + 6, y + 6, d, d, d // 2, LIVE if live else INK if on else DIM)
