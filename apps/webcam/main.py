# The camera over Wi-Fi, for a browser on the computer or another phone, and for
# VLC, OBS or Home Assistant (RTSP). The program in src/ does it all; this is its
# switch, its address and its settings.
#
# It starts switched off. Switched on it goes on in the background and with the
# display dark, and keeps the phone awake; the camera itself runs only while
# somebody watches, or while this pane shows its picture. The address has a code
# in it, and who does not have the address sees nothing. The round arrow makes
# another and sends the viewers away.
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
EDGE = 0x323C4D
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

VIEW_MS = 66
BAR = 88                                        # the bars' height
TOP, BOTTOM = 32, H - 32 - BAR
WIDE = W - 2 * M
MID = (BAR - 40) // 2                           # an icon of 40 in a bar
SWITCH_X = W - M - 24 - 88                      # in the bar above
QR_X = SWITCH_X - 84                            # these are 76 wide, to the finger
NEW_X = QR_X - 76
CAM_W, QUAL_X, QUAL_W, MIC_X = 226, M + 240, 332, M + 586       # in the bar below
MIC_W = W - M - MIC_X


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
    """The pictures for the screen that the server makes of the camera's."""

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
        self.front = False          # this pane is on the screen
        self.view = None            # View, while it is on
        self.picture = None         # its last one
        self.bars = True            # a tap on the picture takes them away
        self.code = False           # the QR code is up
        self.shown = None           # what the screen shows

    # --- life ---------------------------------------------------------------
    @property
    def keep(self):
        return self.server is not None

    def open(self):
        self.draw()
        self.subscribe("wifi", self.on_wifi)

    def enter(self):
        self.front = True
        self.look()
        self.dirty = self.draw() or self.dirty

    def leave(self):
        self.front = self.code = False
        self.look()

    def look(self):
        if self.server:
            self.server.say("preview", "on" if self.front and not self.code else "off")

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
        self.bars = True
        self.look()
        # wherever the user is, and with the display dark
        self.subs = [bus.subscribe("time", self.on_time, "webcam"), bus.subscribe("side", self.on_side, "webcam")]
        self.ctx.stay_awake(True)

    def stop(self):
        if self.server:
            self.server.end()
            self.server = None
            self.view.close()
            self.view = self.picture = None
            self.code = False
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
        if x is None or y is None:
            return
        above, below = y < TOP + BAR + 16, y >= BOTTOM - 16
        if self.code:
            self.code = False
            self.look()
        elif self.server and not self.bars:
            self.bars = True
        elif above and x >= SWITCH_X - 8:
            if self.server:
                self.stop()
            else:
                self.start()
        elif above and self.server and self.ip and x >= QR_X:
            self.code = True
            self.look()
        elif above and self.server and self.ip and x >= NEW_X:
            self.conf["code"] = new_code()
            self.save()
            self.server.say("code", self.conf["code"])
        elif below and x < M + CAM_W + 7:
            self.choose("camera", CAMERAS, x - M, CAM_W)
        elif below and x < MIC_X - 7:
            self.choose("quality", QUALITIES[self.conf["camera"]], x - QUAL_X, QUAL_W)
        elif below:
            self.change("sound", not self.conf["sound"])
        elif not above:
            if self.server:
                self.bars = False
            else:
                self.start()
        self.dirty = self.draw() or self.dirty

    def choose(self, what, options, x, w):
        self.change(what, options[max(0, min(len(options) - 1, x * len(options) // w))][0])

    def change(self, what, to):
        self.conf[what] = to
        self.save()
        if self.server:
            self.told = time.ticks_ms()
            self.server.say(what, {True: "on", False: "off"}.get(to, to))

    def wait_ms(self):
        return VIEW_MS if self.view and not self.code else None

    def tick(self):
        if self.view and self.front and not self.code:
            p = self.view.next()
            if p:
                self.picture = p
                self.shown = None
                self.dirty = self.draw() or self.dirty
        return super().tick()

    # --- the pane ---------------------------------------------------------------
    def address(self, scheme="http"):
        usual = 80 if scheme == "http" else 554
        port = self.state.get(scheme, usual)
        return "%s%s/%s" % (self.ip, "" if port == usual else ":%d" % port, self.conf["code"])

    def draw(self):
        """Draw it if it differs from what is there; True if it did."""
        c, s, on = self.conf, self.state, self.server is not None
        link = self.address() if on and self.ip else "No Wi-Fi" if on else None
        below = (c["camera"], c["quality"], c["sound"], c["sound"] and s.get("mic") is True)
        viewers = s.get("viewers", 0)
        trouble = s.get("trouble") or self.trouble
        now = (link, self.ip, below, viewers, trouble, self.bars, self.code)
        if now == self.shown:
            return False
        self.shown = now
        fb, p = self.fb, self.picture
        if p and not trouble:
            y = (H - p.height) // 2
            if y > 0:
                fb.rect(0, 0, W, y, BG)
                fb.rect(0, y + p.height, W, H - y - p.height, BG)
            fb.blit(p, 0, y)
        else:
            fb.fill(BG)
            if not on:
                icons.draw(fb, "camera", W // 2 - 72, H // 2 - 90, 144, OFF, BG)
            if trouble:
                self.centred(trouble[:1].upper() + trouble[1:], H // 2 + 80, FG)
        if self.code:
            self.draw_code()
            return True
        if self.bars or not on:
            self.draw_above(link, self.ip is not None)
            self.draw_below(*below)
        if viewers:                             # somebody sees this
            self.draw_viewers(viewers, TOP + BAR + 16 if self.bars else TOP)
        return True

    def centred(self, text, y, color, font="sans", x=W // 2):
        w, _ = self.fb.measure(text, font)
        self.fb.text(text, x - w // 2, y, color, 1, None, font)

    def draw_above(self, link, wifi):
        fb, y = self.fb, TOP
        fb.rrect(M, y, WIDE, BAR, 24, CARD)
        on, font = link is not None, "sans" if link else "sans_lg"
        _, th = fb.measure("W", font)
        fb.text(link or "Webcam", M + 28, y + (BAR - th) // 2, FG, 1, None, font)
        if on and wifi:
            icons.draw(fb, "again", NEW_X + 18, y + MID, 40, FG, CARD)
            icons.draw(fb, "code", QR_X + 18, y + MID, 40, FG, CARD)
        fb.rrect(SWITCH_X, y + 20, 88, 48, 24, LIVE if on else EDGE)
        fb.rrect(SWITCH_X + (46 if on else 6), y + 26, 36, 36, 18, INK if on else DIM)

    def draw_below(self, camera, quality, sound, heard):
        self.draw_choice(M, CAM_W, CAMERAS, camera)
        self.draw_choice(QUAL_X, QUAL_W, QUALITIES[camera], quality)
        back = LIVE if heard else CARD
        self.fb.rrect(MIC_X, BOTTOM, MIC_W, BAR, 24, back)
        icons.draw(self.fb, "mic" if sound else "mic off", MIC_X + (MIC_W - 48) // 2, BOTTOM + (BAR - 48) // 2, 48,
                   INK if heard else LIVE if sound else FG, back)

    def draw_choice(self, x, w, options, chosen):
        fb, y = self.fb, BOTTOM
        fb.rrect(x, y, w, BAR, 24, CARD)
        for i, (name, title) in enumerate(options):
            x0, x1 = x + 4 + (w - 8) * i // len(options), x + 4 + (w - 8) * (i + 1) // len(options)
            if name == chosen:
                fb.rrect(x0 + 4, y + 8, x1 - x0 - 8, BAR - 16, 18, FG)
            tw, th = fb.measure(title, "sans")
            fb.text(title, (x0 + x1 - tw) // 2, y + (BAR - th) // 2, INK if name == chosen else DIM, 1, None, "sans")

    def draw_viewers(self, n, y):
        fb, x = self.fb, W - M - 112
        fb.rrect(x, y, 112, 56, 28, LIVE)
        icons.draw(fb, "eye", x + 20, y + 10, 36, INK, LIVE)
        _, th = fb.measure("1", "sans")
        fb.text(str(n), x + 68, y + (56 - th) // 2, INK, 1, None, "sans")

    def draw_code(self):
        fb = self.fb
        fb.blend(0, 0, W, H, BG, 215)
        rows = qr.make("http://" + self.address() + "/")
        k = WIDE // (len(rows) + 8)
        size = k * (len(rows) + 8)
        x0, y0 = (W - size) // 2, (H - size) // 2 - 70
        fb.rrect(x0, y0, size, size, 32, 0xFFFFFF)
        for j, row in enumerate(rows):
            i = 0
            while i < len(row):
                n = i
                while n < len(row) and row[n]:
                    n += 1
                if n > i:
                    fb.rect(x0 + (i + 4) * k, y0 + (j + 4) * k, (n - i) * k, k, 0x000000)
                i = n + 1
        y = y0 + size + 24
        fb.rrect(x0, y, size, 144, 32, CARD)
        y += 28
        for icon, text, color in (("globe", "http://" + self.address() + "/", FG), ("play", "rtsp://" + self.address("rtsp"), DIM)):
            w, th = fb.measure(text, "sans")
            x = (W - w - 48) // 2
            icons.draw(fb, icon, x, y + th // 2 - 16, 32, color, CARD)
            fb.text(text, x + 48, y, color, 1, None, "sans")
            y += 50
