# The settings: sections to go into, and a search over all of them. What there
# is to set, and what it does, is in system/settings.py; this page only shows
# it, so a new setting needs nothing here.
#
#   Tap the field at the top     search: the settings found can be set right there
#   Tap a section                its settings; "Settings" at the top goes back,
#                                and so does a swipe to the right
APP = {"title": "Settings", "color": 0x8FA3C4, "cpu": "medium"}
ICON = """
tile AEBCD8 46546F
line 12 FFFFFF 50 22 50 78
line 12 FFFFFF 22 50 78 50
line 12 FFFFFF 30.2 30.2 69.8 69.8
line 12 FFFFFF 69.8 30.2 30.2 69.8
disc 50 50 24 FFFFFF
disc 50 50 10.5 7584A2
"""

import math
import time

import appkit
import icons
import keyboard
import settings
import ui
from ui import W, H, MARGIN, CARD, CARD_HI, LINE, FG, DIM, MUTED, ACCENT, GOOD

BG = 0x070D1C
CX, CW = MARGIN + 24, W - 2 * MARGIN - 48       # inside a card
FIELD_Y, FIELD_H = 104, 68                      # the search field
LIST_TOP = FIELD_Y + FIELD_H + 18               # what scrolls begins here
PAGE_TOP = 104                                  # ... in a section
FOOT = 40                                       # room below the end
SLOP = 14
CHIP_H = 56
REFRESH_MS = 5000           # what is only told (the battery, ...) is read again


class Row:
    """One thing in the list: how high it is, and whose card it is on."""

    def __init__(self, kind, h, item=None, card=None, last=True):
        self.kind, self.h, self.item, self.card, self.last = kind, h, item, card, last
        self.y = 0


class Main(appkit.App):
    def open(self):
        self.page = None            # a Section, or None: all of them
        self.query = ""
        self.keys = None            # the keyboard, while it is up
        self.kb = keyboard.Keyboard(self.fb, "Done")
        self.scroll = 0.0
        self.speed = 0.0            # px/s, once the finger has let go
        self.grab = None            # [x, y, the scroll then, what it does, last y, when]
        self.taken = False          # this touch was a key, a slider or a scroll: its tap is none
        self.fingers = ()           # on the keyboard: two thumbs may overlap
        self.told = {}              # the Infos' texts
        self.told_at = 0
        self.tail = {}              # (section, query) -> where its list was
        self._t = time.ticks_ms()
        self.fill()
        self.subscribe("volume", self.changed)
        self.subscribe("wifi", self.changed)

    def enter(self):
        self.told = {}
        self.grab = None
        self.speed = 0.0
        want = self.args.get("section") if self.args else None
        for s in settings.SECTIONS:
            if s.key == want:
                self.go(s)
        self.dirty = True

    def leave(self):
        self.keys = None
        self.grab = None
        self.fill()

    def changed(self, _):
        self.dirty = True

    # --- what is in the list ------------------------------------------------------
    @property
    def top(self):
        return PAGE_TOP if self.page else LIST_TOP

    @property
    def bottom(self):
        return self.kb.y if self.keys else H

    def fill(self):
        rows = []
        if self.query and self.page is None:
            found = settings.search(self.query)
            for s in found:
                rows.append(self.row(s, True, True))
            if not found:
                rows.append(Row("none", 200))
        elif self.page is None:
            for i, s in enumerate(settings.SECTIONS):
                rows.append(Row("section", 124, s, "all", i == len(settings.SECTIONS) - 1))
        else:
            for g in self.page.groups:
                items = [s for s in g[1:] if s.when is None or s.when()]
                if items:
                    rows.append(Row("heading", 62, g[0]))
                    for i, s in enumerate(items):
                        rows.append(self.row(s, False, i == len(items) - 1))
            if self.page.key == "about":
                rows.append(Row("emblem", 330))
        y = 0
        for r in rows:
            r.y = y
            y += r.h + (14 if r.kind == "setting" and r.card == "alone" else 0)
        self.rows = rows
        self.length = y + FOOT
        self.scroll = min(self.scroll, self.depth)
        self.dirty = True

    def row(self, s, alone, last):
        h = 34 if alone else 0
        h += 18 + 38 + (34 if s.help else 0) + 18
        if s.kind == "choice":
            h += self.chips(s)[1]
        elif s.kind == "slider":
            h += 56
        return Row("setting", h, s, "alone" if alone else "group", last)

    def chips(self, s):
        """A choice's buttons: [(value, text, x, y, w)] from its own corner, and their height."""
        out, x, y = [], 0, 6
        for v, text in s.options:
            w = max(72, self.fb.measure(text, "sans")[0] + 40)
            if x + w > CW:
                x, y = 0, y + CHIP_H + 10
            out.append((v, text, x, y, w))
            x += w + 10
        return out, y + CHIP_H

    @property
    def depth(self):
        return max(0, self.length - (self.bottom - self.top))

    def go(self, page, query=""):
        self.tail[self.page.key if self.page else "", self.query] = self.scroll
        self.page, self.query = page, query
        self.scroll = self.tail.get((page.key if page else "", query), 0.0) if page is None else 0.0
        self.speed = 0.0
        self.keys = None
        self.fill()

    # --- drawing ---------------------------------------------------------------------
    def tell(self, s):
        """What an Info says; read now and then, not for every frame."""
        t = self.told.get(s.key)
        if t is None:
            try:
                t = s.read()
            except Exception as e:
                print("setting %s: %r" % (s.key, e))
                t = "not known"
            self.told[s.key] = t
        return t

    def draw(self):
        fb = self.fb
        fb.rect(0, 0, W, H, BG)
        top, bottom = self.top, self.bottom
        off = top - int(self.scroll)
        rows = self.rows
        # the cards first: a card is as long as the rows on it
        i = 0
        while i < len(rows):
            r = rows[i]
            j = i
            if r.card:
                while not rows[j].last:
                    j += 1
                y0, y1 = off + r.y, off + rows[j].y + rows[j].h
                if y1 > top and y0 < bottom:
                    # (not further out of sight than its corners are round)
                    y0, y1 = max(y0, top - 60), min(y1, bottom + 60)
                    fb.rrect(MARGIN, y0, W - 2 * MARGIN, y1 - y0, 20, CARD_HI)
                    fb.rrect(MARGIN + 1, y0 + 1, W - 2 * MARGIN - 2, y1 - y0 - 2, 19, CARD)
            i = j + 1
        for r in rows:
            y = off + r.y
            if y + r.h > top and y < bottom:
                getattr(self, "draw_" + r.kind)(r, y)
                if r.card and not r.last:
                    fb.rect(CX, y + r.h - 1, CW, 1, LINE)
        # the end of the list says that there is more
        if self.depth > 4:
            h = bottom - top
            n = max(60, h * h // self.length)
            fb.rrect(W - 12, top + int((h - n) * self.scroll / self.depth), 5, n, 2, MUTED)
        fb.rect(0, 0, W, top - 6, BG)
        if self.scroll > 0:
            fb.rect(0, top - 6, W, 1, LINE)
        if self.page:
            self.chevron(MARGIN + 4, 56, -1, ACCENT)
            fb.text("Settings", MARGIN + 28, 38, ACCENT, 1, None, "sans")
            ui.text_center(fb, self.page.title, 28, FG, "sans_lg", W // 2 + 40)
        else:
            fb.text("Settings", MARGIN, 32, FG, 1, None, "sans_lg")
            self.draw_field()
        if self.keys:
            self.kb.draw()

    def chevron(self, x, y, way, col):
        """A small arrow head: < or >."""
        for i in range(12):
            dx = i if way < 0 else 11 - i
            self.fb.rect(x + dx, y - i, 3, 2, col)
            self.fb.rect(x + dx, y + i, 3, 2, col)

    def draw_field(self):
        fb = self.fb
        on = self.keys or self.query
        fb.rrect(MARGIN, FIELD_Y, W - 2 * MARGIN, FIELD_H, FIELD_H // 2, ACCENT if self.keys else CARD_HI)
        fb.rrect(MARGIN + 2, FIELD_Y + 2, W - 2 * MARGIN - 4, FIELD_H - 4, FIELD_H // 2 - 2, 0x0D1526)
        # the glass
        x, y = MARGIN + 38, FIELD_Y + 30
        fb.disc(x, y, 12, DIM)
        fb.disc(x, y, 9, 0x0D1526)
        for i in range(9):
            fb.rect(x + 8 + i, y + 8 + i, 4, 3, DIM)
        text = self.query or ("" if self.keys else "Search")
        x = MARGIN + 72
        fb.text(text, x, FIELD_Y + 16, FG if on else DIM, 1, None, "sans")
        if self.keys:
            tw = fb.measure(text, "sans")[0] if text else 0
            fb.rect(x + tw + 3, FIELD_Y + 17, 3, 34, ACCENT)
        if self.query:
            x, y = W - MARGIN - 38, FIELD_Y + FIELD_H // 2
            fb.disc(x, y, 17, CARD_HI)
            for i in range(-6, 7):
                fb.rect(x + i - 1, y + i - 1, 3, 3, FG)
                fb.rect(x + i - 1, y - i - 1, 3, 3, FG)

    def draw_none(self, r, y):
        ui.text_center(self.fb, "Nothing found", y + 60, FG, "sans_lg")
        ui.text_center(self.fb, "Try another word", y + 122, DIM, "sans")

    def draw_emblem(self, r, y):
        """What all of it is made of: MicroPython's sign."""
        fb, s, x = self.fb, 132, (W - 132) // 2
        y += 70
        fb.rrect(x, y, s, s, 16, FG)
        for i, down in ((1, True), (2, False), (3, True)):      # three slits, from below or from above
            fb.rrect(x + s * i // 4 - 5, y + 30 if down else y - 4, 10, s - 26, 4, BG)
        fb.rrect(x + s * 7 // 8 - 5, y + s - 26, 14, 14, 3, ACCENT)
        ui.text_center(fb, "Made with MicroPython, on Linux", y + s + 34, DIM, "sans")

    def draw_section(self, r, y):
        s, fb = r.item, self.fb
        icons.draw(fb, CX - 2, y + 24, 76, {"title": s.title, "color": s.color, "icon": s.icon})
        fb.text(s.title, CX + 98, y + 24, FG, 1, None, "sans")
        fb.text(s.about, CX + 98, y + 62, DIM, 1, None, "sans")
        self.chevron(CX + CW - 16, y + r.h // 2, 1, MUTED)

    def draw_heading(self, r, y):
        self.fb.text(r.item, MARGIN + 8, y + 20, DIM, 1, None, "sans")

    def draw_setting(self, r, y):
        s, fb = r.item, self.fb
        color = s.section.color
        if r.card == "alone":
            fb.text("%s  /  %s" % (s.section.title, s.group[0] + s.group[1:].lower()), CX, y + 14, color, 1, None, "sans")
            y += 34
        y += 18
        fb.text(s.title, CX, y, FG, 1, None, "sans")
        if s.help:
            fb.text(s.help, CX, y + 34, DIM, 1, None, "sans")
        v = self.tell(s) if s.kind == "info" else settings.get(s.key)
        below = y + 38 + (34 if s.help else 0)
        if s.kind == "switch":
            w, h = 76, 42
            x, y = CX + CW - w, y + (r.h - 36 - (34 if r.card == "alone" else 0) - h) // 2
            fb.rrect(x, y, w, h, h // 2, color if v else CARD_HI)
            d = h - 8
            fb.rrect(x + w - d - 4 if v else x + 4, y + 4, d, d, d // 2, FG if v else DIM)
        elif s.kind == "choice":
            for o, text, x, dy, w in self.chips(s)[0]:
                on = o == v
                fb.rrect(CX + x, below + dy, w, CHIP_H, 16, color if on else CARD_HI)
                tw, th = fb.measure(text, "sans")
                fb.text(text, CX + x + (w - tw) // 2, below + dy + (CHIP_H - th) // 2, 0x08101C if on else FG, 1, None, "sans")
        elif s.kind == "slider":
            text = s.show(v)
            tw, _ = fb.measure(text, "sans")
            fb.text(text, CX + CW - tw, y, color, 1, None, "sans")
            t = below + 24
            fb.rrect(CX, t, CW, 12, 6, CARD_HI)
            x = int((CW - 40) * (v - s.low) / (s.high - s.low)) + 20
            if x > 24:
                fb.rrect(CX, t, x, 12, 6, color)
            fb.disc(CX + x, t + 6, 20, FG)
        else:
            tw, _ = fb.measure(v, "sans")
            fb.text(v, CX + CW - tw, y, DIM, 1, None, "sans")

    # --- input ------------------------------------------------------------------------
    def under(self, y):
        """The row there, and where it begins on the screen."""
        if self.top <= y < self.bottom:
            for r in self.rows:
                y0 = self.top - int(self.scroll) + r.y
                if y0 <= y < y0 + r.h:
                    return r, y0
        return None, 0

    def slide(self, s, x):
        f = min(1.0, max(0.0, (x - CX - 20) / (CW - 40)))
        v = s.low + round(f * (s.high - s.low) / s.step) * s.step
        if v != settings.get(s.key):
            settings.set(s.key, v)
            self.dirty = True

    def on_touch(self, touch):
        x, y, now = touch.x or 0, touch.y or 0, time.ticks_ms()
        g = self.grab
        if g is not None and g[3] == "key":
            for k, p in touch.points.items():
                if k not in self.fingers and p[1] is not None and self.keys and p[1] >= self.kb.y:
                    self.type(self.kb.press(p[0], p[1]))
        self.fingers = tuple(touch.points)
        if not touch.down:
            self.grab = None
            if g is None:
                return False
            if g[3] == "key":
                self.kb.release()
                self.dirty = True
            elif g[3] == "scroll":
                if time.ticks_diff(now, g[5]) > 80:
                    self.speed = 0.0        # it rested before it left
            return self.taken
        if g is None:
            self.grab = g = [x, y, self.scroll, None, y, now]
            self.taken = abs(self.speed) > 60       # a finger that stops the list opens nothing
            self.speed = 0.0
            if self.keys and y >= self.kb.y:
                g[3] = "key"
                self.taken = True
                self.type(self.kb.press(x, y))
                return True
            r, y0 = self.under(y)
            if r and r.kind == "setting" and r.item.kind == "slider" and y >= y0 + r.h - 90:
                g[3] = r.item
                self.taken = True
                self.slide(r.item, x)
            return self.taken
        if g[3] == "key":
            return True
        if isinstance(g[3], settings.Slider):
            self.slide(g[3], x)
            return True
        dx, dy = x - g[0], y - g[1]
        if g[3] is None and max(abs(dx), abs(dy)) > SLOP:
            if abs(dx) > abs(dy):
                g[3] = "back" if dx > 0 and (self.page or self.query) else "shell"
            elif self.depth and g[1] >= self.top and not (dy > 0 and self.scroll <= 0) and not (dy < 0 and self.scroll >= self.depth):
                g[3] = "scroll"
                g[1], g[2] = y, self.scroll
                dy = 0
            else:
                g[3] = "shell"
            self.taken = g[3] != "shell"
        if g[3] == "back" and dx > 110:
            g[3] = "done"
            self.go(None)
        elif g[3] == "scroll":
            dt = time.ticks_diff(now, g[5])
            if dt > 0:
                self.speed = 0.6 * self.speed + 0.4 * (g[4] - y) * 1000 / dt
            g[4], g[5] = y, now
            self.scroll = min(float(self.depth), max(0.0, g[2] - dy))
            self.dirty = True
        return self.taken

    def type(self, key):
        if key is None:
            return
        if key == "done":
            self.keys = None
        elif key == "back":
            self.query = self.query[:-1]
        elif len(self.query) < 28 and not (key == " " and (not self.query or self.query[-1] == " ")):
            self.query += key
        self.scroll = 0.0
        self.fill()

    def on_tap(self, x, y):
        if self.taken or x is None or y is None:
            return
        if y < self.top:
            if self.page:
                if x < W // 2:
                    self.go(None)
            elif y >= FIELD_Y - 10:
                if self.query and x > W - MARGIN - 90:
                    self.query = ""
                    self.scroll = 0.0
                self.keys = True
                self.fill()
            return
        r, y0 = self.under(y)
        if r is None:
            if self.keys:
                self.keys = None
                self.fill()
            return
        if r.kind == "section":
            self.go(r.item)
        elif r.kind == "setting":
            s = r.item
            if s.kind == "switch":
                settings.set(s.key, not settings.get(s.key))
            elif s.kind == "choice":
                chips, h = self.chips(s)
                cy = y0 + r.h - 18 - h
                for v, _, cx, dy, w in chips:
                    if CX + cx - 5 <= x < CX + cx + w + 5 and cy + dy - 5 <= y < cy + dy + CHIP_H + 5:
                        settings.set(s.key, v)
            self.dirty = True

    # --- frames ------------------------------------------------------------------------
    def tick(self):
        now = time.ticks_ms()
        dt = min(50, time.ticks_diff(now, self._t)) / 1000
        self._t = now
        if self.speed and self.grab is None:
            self.scroll += self.speed * dt
            self.speed *= math.exp(-3.5 * dt)
            if not 0 < self.scroll < self.depth or abs(self.speed) < 20:
                self.scroll = min(float(self.depth), max(0.0, self.scroll))
                self.speed = 0.0
            self.dirty = True
        if time.ticks_diff(now, self.told_at) >= REFRESH_MS:
            self.told_at = now
            if self.told:
                self.told = {}
                self.dirty = True
        if not self.dirty:
            return False
        self.dirty = False
        self.draw()
        return True

    def wait_ms(self):
        if self.speed and self.grab is None:
            return 16
        return REFRESH_MS if self.told else None
