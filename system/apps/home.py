# The home screen: a picture, the clock, the open apps as small pictures, and
# at the bottom four apps to have at hand. How it looks is the settings' to say
# (home.*, see look.py), and all of it can be changed right here:
#
#   tap      an app: open it. The clock: the calendar
#   hold     an open app: what happens when it is left, whether it stays open
#            an app at the bottom: pick it up, to move it or to take it away
#            anything else: clock, picture, light, icons
#   an open app upwards      throws it away
#   the open apps sideways   the others, if there are more than fit
# The shell takes what is left: down the status, up all apps.
#
# The shell calls lift(), shot() and take() on this one app (shell.py).
APP = {"title": "Home", "color": 0x4FB3FF}
ICON = """
tile 62C4FF 1C5CD8
line 8 FFFFFF 22 49 50 24 78 49
poly FFFFFF 50 24 78 49 22 49
box 28 44 44 36 5 FFFFFF
box 43 57 14 23 3 2B78E4
"""

import math
import time

import appkit
import fbdev
import haptic
import icons
import letters
import look
import packages
import settings
import sheets
from look import CARD_W, CARD_H
from ui import W, H, mix

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")
SIDE = 48                           # the clock's distance from the edge
CARD_R = 30
PITCH = CARD_W + 32
CARDS_Y, CARDS_LOW = 500, 112       # where the open apps are: under the clock, or over it
BAND = (24, 1146, 702, 164, 56)     # the glass under the four: x, y, w, h, radius
ICON_R = icons.radius(icons.DOCK)
HOLD_MS = 430
SLOP = 14
THROW = 190                         # so far up an open app is gone when it is let go
GLANCE_MS = 2000                    # how often the picture of a working app is taken anew
GOOD = 0x2FC46E
LOW = 15                            # percent of battery that home mentions
FONTS = {"digits": "digits", "thin": "thin", "serif": "serif", "tall": "tall"}

ONES = ("twelve", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven")
FIVES = ("", "five", "ten", "quarter", "twenty", "twenty-five", "half")


def slot_at(i):
    """Where the i-th of the four is: x, y."""
    x, y, w, h, _ = BAND
    return x + (2 * i + 1) * w // 8 - icons.DOCK // 2, y + (h - icons.DOCK) // 2


def in_words(h, m):
    """The time as one says it, to five minutes, in two lines."""
    k = (m + 2) // 5
    h += k > 6
    if k == 12:
        k = 0
    hour = ONES[h % 12]
    if k == 0:
        return hour, "o’clock"
    if k <= 6:
        return FIVES[k] + " past", hour
    return FIVES[12 - k] + " to", hour


class Main(appkit.App):
    def open(self):
        self.pic = look.picture()
        self.still = fbdev.FB(None, W, H)   # all that does not move: picture, clock, the four
        self.stale = True           # that has to be drawn again
        self.now = time.localtime()
        self.line = None            # what is worth knowing: one line under the date
        self.battery = self.wifi = None
        self.layout = self.ctx.layout()
        self.store = None           # the calendar's
        self.names = []             # the open apps on show
        self.shots = {}             # name: its small picture
        self.at = {}                # name: where it is, a pixel of the row
        self.scroll = 0.0
        self.aim = None             # where the row is going
        self.speed = 0.0
        self.gone = None            # the app on its way to or from its place
        self.thrown = None          # [name, how far up, where that is going]
        self.grab = None            # the touch: see on_touch
        self.eat = False            # it was not a tap
        self.hold_at = None         # ticks_ms when it is a hold
        self.carried = None         # [name, the place it was taken from or None, x, y]
        self.sheet = None           # what is up from the bottom: sheets.Sheet
        self.back = None            # the pane without that
        self.ground = None          # ... and what is around the sheet's corners
        self.rise = 0.0
        self.glance_at = 0
        self.t = time.ticks_ms()
        self.subscribe("time", self.on_time)
        self.subscribe("battery", self.on_battery)
        self.subscribe("wifi", self.on_wifi)
        self.subscribe("layout", self.on_layout)
        self.subscribe("open", self.on_open)
        for k in ("clock", "clock_at", "picture", "light", "icons"):
            self.subscribe("setting/home." + k, self.on_look, True)

    def enter(self):
        self.grab = None
        self.t = time.ticks_ms()
        self.look_up()
        self.dirty = True

    def leave(self):
        self.grab = self.hold_at = self.carried = None
        self.thrown = None
        if self.sheet:
            self.drop_sheet()
        self.stale = self.dirty = True

    def close(self):
        for fb in list(self.shots.values()) + [self.still, self.back, self.ground]:
            if fb is not None:
                fb.close()
        self.shots = {}

    @property
    def fullscreen(self):
        return self.sheet is not None or self.carried is not None

    # --- messages -----------------------------------------------------------------
    def on_time(self, t):
        was, self.now = self.now, t
        if t[:5] != was[:5]:
            self.look_up()
            self.stale = self.dirty = True

    def on_battery(self, b):
        k = b["capacity"], b["status"] == "Charging"
        if k != self.battery:
            self.battery = k
            self.look_up()
            self.stale = self.dirty = True

    def on_wifi(self, w):
        k = w["state"]
        if k != self.wifi:
            self.wifi = k
            self.look_up()
            self.stale = self.dirty = True

    def on_layout(self, layout):
        self.layout = layout
        self.stale = self.dirty = True

    def on_look(self, _):
        self.stale = self.dirty = True

    def on_open(self, _):
        """The open apps are others."""
        self.names = [n for n in self.ctx.shell.running]
        for n in list(self.shots):
            if n not in self.names:
                self.shots.pop(n).close()
                self.at.pop(n, None)
        self.scroll = min(self.scroll, self.depth())
        self.dirty = True

    def look_up(self):
        """The line under the date: only what matters now."""
        line = None
        cap, charging = self.battery or (None, False)
        if cap is not None and cap <= LOW and not charging:
            line = "Battery at %d %%" % cap
        else:
            line = self.next_event()
        if line != self.line:
            self.line = line
            self.stale = self.dirty = True

    def next_event(self):
        """What the calendar has for the rest of today, and in the evening for
        tomorrow."""
        t = self.now
        if t[0] < 2025:
            return None
        try:
            if self.store is None:
                p = self.ctx.apps().get("calendar", {}).get("package")
                if p is None:
                    return None
                self.store = (packages.load(p, "store"), None)
                self.store = (self.store[0], self.store[0].Store())
            mod, store = self.store
            store.load()
            today, mins = mod.number(*t[:3]), t[3] * 60 + t[4]
            whole = None
            for n, e in store.between(today, today + (t[3] >= 18)):
                at = e["at"]
                if n == today:
                    if at is None:
                        whole = whole or e["title"]
                    elif at + min(e["mins"], 15) >= mins:
                        return "%s  %s" % (mod.clock(at), e["title"])
                elif whole is None:
                    return "Tomorrow%s  %s" % ("" if at is None else " " + mod.clock(at), e["title"])
            return whole
        except Exception as e:          # the calendar's trouble is not ours
            print("home: calendar:", repr(e))
            self.store = None
            return None

    # --- the still part -----------------------------------------------------------
    @property
    def low(self):
        return settings.get("home.clock_at") == "low"

    def repaint(self):
        self.stale = False
        self.pic = look.picture(self.now)
        fb = self.still
        fb.blit(self.pic.fb, 0, 0)
        self.draw_status(fb)
        self.draw_clock(fb)
        self.draw_four(fb)

    def draw_status(self, fb):
        """Small, at the top right: the battery, and Wi-Fi if it is there."""
        ink = self.pic.ink_at(W - 230, 16, 214, 40)
        x, y = W - 40, 26
        cap, charging = self.battery or (None, False)
        if cap is not None:
            w, h = 46, 23
            fb.rrect(x - 3, y + 7, 3, 9, 1, ink)
            x -= 5 + w
            fb.rrect(x, y, w, h, 7, ink)
            fb.blit(self.pic.fb, x + 2, y + 2, 0, x + 2, y + 2, w - 4, h - 4)
            n = int((w - 8) * cap / 100)
            if n > 0:
                fb.rrect(x + 4, y + 4, n, h - 8, 3, GOOD if charging else 0xF0524F if cap <= LOW else ink)
            x -= 12
            x -= letters.width("small", "%d %%" % cap)
            letters.draw(fb, "small", "%d %%" % cap, x, y + 20, ink)
        if self.wifi == "connected":
            x -= 34
            self.arcs(fb, x, y + 20, ink)
        elif self.wifi in ("joining", "no address", "starting"):
            x -= 34
            self.arcs(fb, x, y + 20, ink, 1)

    def arcs(self, fb, x, y, ink, n=3):
        """Wi-Fi's sign, its dot at x, y."""
        fb.disc(x, y - 2, 3, ink)
        for r in (10, 17)[:n - 1]:
            p = None
            for i in range(9):
                a = math.radians(225 + i * 90 / 8)
                q = x + r * math.cos(a), y - 2 + r * math.sin(a)
                if p:
                    fb.line(p[0], p[1], q[0], q[1], ink, 3.2)
                p = q

    def draw_clock(self, fb):
        t, ink = self.now, self.pic.ink
        set_ = t[0] >= 2025
        style = settings.get("home.clock")
        spot = settings.get("home.clock_at")
        if spot == "low":
            ink = self.pic.ink_at(120, 800, W - 240, 320)
        date = "%s, %d %s" % (DAYS[t[6]], t[2], MONTHS[t[1] - 1]) if set_ else ""
        align, x = ("center", W // 2) if spot != "left" else ("left", SIDE)
        text = "%02d:%02d" % t[3:5] if set_ else "--:--"
        beside = style == "hands" and spot == "left"
        # how high it is, down to the line under the date
        if style == "hands":
            high = 250
        elif style == "words":
            high = letters.up("words") + 96
        else:
            high = letters.up(FONTS[style])
        y = 96 + high
        if spot == "low":
            y = BAND[1] - 58 - (0 if beside else 64 + (44 if self.line else 0))
        self.clock_box = (y - high - 30, y + 130)
        if style == "hands":
            r = high // 2
            cx = x + r if spot == "left" else x
            self.hands(fb, cx, y - r, r, t[3] * 60 + t[4] if set_ else 610, ink)
        elif style == "words":
            a, b = in_words(t[3], t[4]) if set_ else ("the clock", "is not set")
            letters.draw(fb, "words", a, x - (4 if align == "left" else 0), y - 96, ink, align)
            letters.draw(fb, "words", b, x - (4 if align == "left" else 0), y, ink, align)
        elif set_:
            letters.draw(fb, FONTS[style], text, x - (6 if align == "left" else 0), y, ink, align)
        else:
            fb.rrect(x - (0 if align == "left" else 90), y - high // 2, 180, 10, 5, ink)
        if beside:
            x, y = SIDE + 2 * r + 40, y - r - 58
            if set_:
                letters.on_picture(fb, "date", DAYS[t[6]], x, y + 14, ink)
                date = "%d %s" % (t[2], MONTHS[t[1] - 1])
        letters.on_picture(fb, "date", date, x, y + 64, ink, align)
        if self.line:
            letters.on_picture(fb, "text", letters.fit("text", self.line, W - x - SIDE if align == "left" else W - 2 * SIDE),
                         x, y + 110, ink, align)

    def hands(self, fb, cx, cy, r, mins, ink):
        for i in range(12):
            a = math.radians(i * 30)
            s, c = math.sin(a), -math.cos(a)
            k = r - (20 if i % 3 == 0 else 10)
            fb.line(cx + s * k, cy + c * k, cx + s * (r - 4), cy + c * (r - 4), ink, 5 if i % 3 == 0 else 3)
        for turn, long, wide in ((mins / 720, 0.52, 11), (mins % 60 / 60, 0.80, 7)):
            a = 2 * math.pi * turn
            s, c = math.sin(a), -math.cos(a)
            fb.line(cx, cy, cx + s * r * long, cy + c * r * long, ink, wide)
            fb.disc(cx + s * r * long, cy + c * r * long, wide / 2, ink)
        fb.disc(cx, cy, 10, ink)

    def draw_four(self, fb):
        x, y, w, h, r = BAND
        p = self.pic
        look.glass(fb, x, y, w, h, r, p.band, 70 if p.dark and not p.photo else 120)
        apps = self.ctx.apps()
        for i, name in enumerate(self.layout["dock"]):
            sx, sy = slot_at(i)
            if self.carried and self.carried[1] == i:
                name = None
            if name in apps:
                icons.draw(fb, sx, sy, icons.DOCK, apps[name], False, look.tint())
            else:
                look.glass(fb, sx, sy, icons.DOCK, icons.DOCK, ICON_R, p.ink, 26)
                c = icons.DOCK // 2
                look.glass(fb, sx + c - 16, sy + c - 2, 33, 5, 2, p.ink, 130)
                look.glass(fb, sx + c - 2, sy + c - 16, 5, 33, 2, p.ink, 130)

    # --- the open apps --------------------------------------------------------------
    @property
    def cards_y(self):
        return CARDS_LOW if self.low else CARDS_Y

    def place(self, i, n):
        """Where the i-th of n is on the row."""
        if n <= 2:
            return (W - n * PITCH + 32) // 2 + i * PITCH
        return SIDE + i * PITCH

    def depth(self, n=None):
        n = len(self.names) if n is None else n
        return 0 if n <= 2 else SIDE + n * PITCH - 32 + SIDE - W

    def show(self, name):
        """Bring an app of the row into view, at once."""
        i, n = self.names.index(name), len(self.names)
        x = self.place(i, n)
        if not SIDE - 8 <= x - self.scroll <= W - SIDE - CARD_W + 8:
            self.scroll = min(self.depth(), max(0, x - (W - CARD_W) // 2))
        self.aim = None
        self.speed = 0.0

    def shot_of(self, name):
        s = self.shots.get(name)
        if s is None:
            s = self.shots[name] = look.small(self.ctx.shell.splash(name))
        return s

    def draw_open(self, fb):
        p, shell = self.pic, self.ctx.shell
        y0 = self.cards_y
        n = len(self.names)
        for i, name in enumerate(self.names):
            to = self.place(i, n)
            x = self.at.get(name)
            if x is None:
                x = self.at[name] = to
            x = int(x - self.scroll)
            if name == self.gone or x > W + look.SOFT or x < -CARD_W - look.SOFT:
                continue
            up = 0
            if self.thrown and self.thrown[0] == name:
                up = int(self.thrown[1])
            y = y0 + up
            if y + CARD_H + 40 < 0:
                continue
            look.shadow(fb, x, y)
            look.card(fb, self.shot_of(name), x, y, CARD_R)
            if up:
                continue
            title = letters.fit("label", shell.title(name), CARD_W)
            cx = x + CARD_W // 2
            ink = p.ink_at(x, y + CARD_H + 24, CARD_W, 66)
            letters.on_picture(fb, "label", title, cx, y + CARD_H + 48, ink, "center")
            doing = shell.flag(name, "doing") if name in shell.apps else None
            say = doing or ("Stays open" if name in self.layout["locked"] else None)
            if say:
                w = letters.width("small", say)
                if doing:
                    fb.disc(cx - w // 2 - 6, y + CARD_H + 78, 6, GOOD)
                    cx += 8
                letters.on_picture(fb, "small", say, cx, y + CARD_H + 86, ink, "center")

    def compose(self):
        fb = self.fb
        fb.blit(self.still, 0, 0)
        self.draw_open(fb)
        ink = self.pic.ink_at(150, BAND[1] - 56, W - 300, 40)
        if self.carried:
            name, was, x, y = self.carried
            s = icons.DOCK + 24
            letters.on_picture(fb, "label", "Let go up here to take it away" if was is not None and y < BAND[1] - 60 else
                         "Put it on one of the four", W // 2, BAND[1] - 28, ink, "center")
            icons.draw(fb, x - s // 2, y - s // 2 - 20, s, self.ctx.apps()[name], False, look.tint())
        elif not self.layout["seen"] and not self.low:
            letters.on_picture(fb, "label", "Swipe up for all apps", W // 2, BAND[1] - 28, ink, "center")

    # --- for the shell -----------------------------------------------------------------
    def lift(self, name, leaving=False):
        """An app is on its way: its place on the row stays empty until
        lift(None). Returns that place: x, y, w, h and the corners' radius."""
        self.names = [n for n in self.ctx.shell.running if not (leaving and n == name)]
        self.gone = name
        for i, n in enumerate(self.names):
            self.at[n] = self.place(i, len(self.names))
        self.aim = self.thrown = None
        self.scroll = min(self.scroll, self.depth())
        out = None
        if name in self.names:
            self.show(name)
            out = (int(self.at[name] - self.scroll), self.cards_y, CARD_W, CARD_H, CARD_R)
        if self.stale:
            self.repaint()
        self.compose()
        self.dirty = False
        return out

    def shot(self, name, pane):
        """What an app looks like now."""
        self.shots[name] = look.small(pane, self.shots.get(name))
        self.dirty = True

    def take(self, name, x, y):
        """A finger brings an app from the list of all apps."""
        self.carried = [name, None, x, y]
        self.grab = {"what": "carry", "x": x, "y": y, "x0": x, "y0": y, "hit": None}
        self.eat = True
        self.dirty = True

    # --- frames ----------------------------------------------------------------------------
    @property
    def moving(self):
        if self.aim is not None or self.speed or (self.thrown and self.thrown[2] is not None) or (self.sheet and self.rise != 1):
            return True
        n = len(self.names)
        return any([abs(self.at.get(v, 0) - self.place(i, n)) > 0.5 for i, v in enumerate(self.names)])

    def wait_ms(self):
        if self.moving:
            return 16
        now = time.ticks_ms()
        wait = None
        if self.hold_at is not None:
            wait = max(1, time.ticks_diff(self.hold_at, now))
        if self.names and not self.sheet and self.working():
            w = max(1, time.ticks_diff(self.glance_at, now))
            wait = w if wait is None else min(wait, w)
        return wait

    def working(self):
        shell = self.ctx.shell
        return [n for n in self.names if n in shell.apps and shell.flag(n, "doing")]

    def tick(self):
        now = time.ticks_ms()
        dt = min(0.05, max(0.001, time.ticks_diff(now, self.t) / 1000))
        self.t = now
        if self.hold_at is not None and time.ticks_diff(now, self.hold_at) >= 0:
            self.hold_at = None
            self.held()
        if self.names and time.ticks_diff(now, self.glance_at) >= 0 and not self.sheet and self.ctx.shell.active == self.ctx.name:
            self.glance_at = time.ticks_add(now, GLANCE_MS)
            for n in self.working():
                self.ctx.shell.glance(n)
        if self.moving:
            self.move(dt)
            self.dirty = True
        if not self.dirty:
            return False
        self.dirty = False
        if self.stale:
            self.repaint()
            self.compose()
            if self.sheet:
                self.back.blit(self.fb, 0, 0)
                self.sheet.paint(self.pic)
        elif not self.sheet:
            self.compose()
        if self.sheet:
            self.draw_sheet()
        return True

    def move(self, dt):
        k = 1 - math.exp(-15 * dt)
        n = len(self.names)
        for i, v in enumerate(self.names):
            to = self.place(i, n)
            x = self.at.get(v, to)
            x += (to - x) * k
            self.at[v] = to if abs(to - x) < 0.6 else x
        if self.aim is not None:
            self.scroll += (self.aim - self.scroll) * k
            if abs(self.aim - self.scroll) < 0.6:
                self.scroll, self.aim = self.aim, None
        self.speed = 0.0
        t = self.thrown
        if t and t[2] is not None:
            t[1] += (t[2] - t[1]) * k * (1.0 if t[2] else 1.2)
            if t[2] == 0 and t[1] > -2:
                self.thrown = None
            elif t[2] and t[1] < t[2] * 0.93:
                self.thrown = None
                self.names = [v for v in self.names if v != t[0]]
                self.aim = min(self.scroll, self.depth())
                self.ctx.shell.later(self.ctx.shell.close, t[0])
        if self.sheet:
            self.rise = min(1.0, self.rise + dt / 0.18)

    # --- sheets ----------------------------------------------------------------------------
    def put_sheet(self, sheet):
        self.back = self.back or fbdev.FB(None, W, H)
        if self.stale:
            self.repaint()
        self.compose()
        self.back.blit(self.fb, 0, 0)
        self.sheet = sheet
        sheet.paint(self.pic)
        self.rise = 0.0
        self.t = time.ticks_ms()
        self.dirty = True

    def drop_sheet(self):
        self.sheet.close()
        self.sheet = None
        self.dirty = True

    def sheet_y(self):
        """Where the sheet is: at the bottom; at the top if it is about the
        clock and that is at the bottom."""
        h = self.sheet.h
        out = 1 - (1 - self.rise) ** 3
        if self.sheet.about_clock and self.low:
            return int(24 - (1 - out) * (h + 24))
        return int(H - 14 - h + (1 - out) * (h + 14))

    def draw_sheet(self):
        fb, s = self.fb, self.sheet
        y = self.sheet_y()
        fb.blit(self.back, 0, 0)
        if not s.about_clock:
            fb.blend(0, 0, W, H, 0x060A14, int(90 * self.rise))
        self.ground = self.ground or fbdev.FB(None, W, H)
        self.ground.blit(fb, 0, max(0, y), 0, 0, max(0, y), W, s.h)
        fb.blit(s.fb, s.x, y)
        look.corners(fb, self.ground, s.x, y, s.w, s.h, 54)

    # --- fingers ---------------------------------------------------------------------------
    def card_at(self, x, y):
        y0 = self.cards_y
        if y0 <= y < y0 + CARD_H + 90:
            for i, name in enumerate(self.names):
                x0 = self.at.get(name, -9999) - self.scroll
                if x0 - 8 <= x < x0 + CARD_W + 8:
                    return name
        return None

    def slot_under(self, x, y):
        bx, by, bw, bh, _ = BAND
        if by - 50 <= y and bx <= x < bx + bw:
            return int((x - bx) * 4 // bw)
        return None

    def what_is_at(self, x, y):
        name = self.card_at(x, y)
        if name:
            return "card", name
        i = self.slot_under(x, y) if y >= BAND[1] else None
        if i is not None:
            return "slot", i
        return None

    def on_touch(self, touch):
        x, y, now = touch.x, touch.y, time.ticks_ms()
        g = self.grab
        if not touch.down or x is None or y is None:
            self.grab = self.hold_at = None
            if g is None:
                return False
            return self.let_go(g, now)
        if g is None:
            self.eat = False
            self.grab = {"what": None, "x0": x, "y0": y, "x": x, "y": y, "t": now, "v": 0.0, "s0": self.scroll,
                         "hit": None if self.sheet else self.what_is_at(x, y)}
            self.aim = None
            if not self.sheet:
                self.hold_at = time.ticks_add(now, HOLD_MS)
            return self.sheet is not None
        what = g["what"]
        if what is None:
            dx, dy = x - g["x0"], y - g["y0"]
            if abs(dx) < SLOP and abs(dy) < SLOP:
                return self.sheet is not None
            self.hold_at = None
            hit = g["hit"]
            y0 = self.cards_y
            if self.sheet:
                what = "sheet"
            elif abs(dx) > abs(dy):
                what = "row" if y0 - 20 <= g["y0"] < y0 + CARD_H + 110 and len(self.names) > 2 else "none"
            elif dy < 0 and hit and hit[0] == "card" and g["y0"] < y0 + CARD_H:
                what = "throw"
                self.thrown = [hit[1], 0.0, None]
            else:
                what = "shell"
            g["what"] = what
            self.eat = what != "shell"
        if what == "shell":
            return False
        dt = time.ticks_diff(now, g.get("t", now))
        if what == "row":
            to = g["s0"] - (x - g["x0"])
            top = self.depth()
            self.scroll = to / 3 if to < 0 else top + (to - top) / 3 if to > top else to
            if dt > 0:
                g["v"] = 0.6 * g["v"] + 0.4 * (g["x"] - x) * 1000 / dt
            self.dirty = True
        elif what == "throw":
            up = y - g["y0"]
            self.thrown[1] = up if up < 0 else up / 4
            if dt > 0:
                g["v"] = 0.6 * g["v"] + 0.4 * (y - g["y"]) * 1000 / dt
            self.dirty = True
        elif what == "carry":
            self.carried[2:] = [x, y]
            self.dirty = True
        g["x"], g["y"], g["t"] = x, y, now
        return True

    def let_go(self, g, now):
        what = g["what"]
        if what == "row":
            v = g["v"] if time.ticks_diff(now, g["t"]) < 80 else 0.0
            to = min(self.depth(), max(0, self.scroll + v * 0.22))
            near = round(to / PITCH) * PITCH
            self.aim = min(self.depth(), max(0, near if abs(near - to) < PITCH / 2 else to))
            self.t = now
        elif what == "throw":
            v = g["v"] if time.ticks_diff(now, g["t"]) < 80 else 0.0
            away = self.thrown[1] < -THROW or (v < -700 and self.thrown[1] < -40)
            self.thrown[2] = -(self.cards_y + CARD_H + 80) if away else 0
            self.t = now
        elif what == "carry":
            self.put_down()
        elif what is None:
            return self.sheet is not None
        self.dirty = True
        return what != "shell"

    def held(self):
        """The finger has rested where it came down."""
        g = self.grab
        if g is None or g["what"] is not None:
            return
        self.eat = True
        hit = g["hit"]
        haptic.click()
        if hit and hit[0] == "card":
            g["what"] = "sheet"
            self.put_sheet(sheets.Menu(self, hit[1]))
        elif hit and self.layout["dock"][hit[1]]:
            g["what"] = "carry"
            self.carried = [self.layout["dock"][hit[1]], hit[1], g["x"], g["y"]]
            self.stale = self.dirty = True
        elif not hit:
            g["what"] = "sheet"
            self.put_sheet(sheets.Editor(self))

    def put_down(self):
        name, was, x, y = self.carried
        self.carried = None
        self.stale = self.dirty = True
        dock = list(self.layout["dock"])
        i = self.slot_under(x, y)
        if i is not None:
            if name in dock:
                dock[dock.index(name)] = dock[i]    # the two change places
            dock[i] = name
        elif was is not None and y < BAND[1] - 60:
            dock[was] = None
        if dock != self.layout["dock"]:
            self.layout = dict(self.layout, dock=dock)      # (at once: the message comes later)
            self.ctx.set_layout(dock=dock)

    def on_tap(self, x, y):
        if self.eat:
            self.eat = False
            return
        if self.sheet:
            y0 = self.sheet_y()
            s = self.sheet
            if s.x <= x < s.x + s.w and y0 <= y < y0 + s.h:
                self.dirty = True
                s.tap(x - s.x, y - y0)
            else:
                self.drop_sheet()
            return
        hit = self.what_is_at(x, y)
        shell = self.ctx.shell
        if hit and hit[0] == "card":
            self.ctx.open(hit[1])
        elif hit:
            name = self.layout["dock"][hit[1]]
            if name is None:
                self.ctx.open("launcher")
            else:
                sx, sy = slot_at(hit[1])
                known = shell.resolve(name)[0] in shell.running
                shell.later(shell.open, name, {}, None if known else (sx, sy, icons.DOCK, icons.DOCK, ICON_R))
        elif y < 80 and x > W // 2:
            self.ctx.open("shade")
        elif self.clock_box[0] <= y < self.clock_box[1] and "calendar" in self.ctx.apps():
            self.ctx.open("calendar")

    def on_button(self, name, kind):
        if name == "home" and (self.sheet or self.carried):
            if kind == "press":
                self.carried = self.hold_at = None
                if self.grab:
                    self.grab["what"] = "spent"     # the finger still there does nothing more
                if self.sheet:
                    self.drop_sheet()
                self.stale = self.dirty = True
            return True
        return False
