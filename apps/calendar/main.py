# Calendar. What day it is comes first: the number and the weekday, large, are
# there whatever month is looked at below, and the row and the column of today
# are marked in the month.
#
#   top           the day chosen (at first today), how far away it is.
#                 A tap: back to today
#   month         swipe it for the next one, tap a day; a dot is an event
#   below it      the chosen day's events and what comes after them. In a month
#                 without that day: everything in the month
#   Year          twelve months; tap one, swipe for the next year
#   +             a new event on the chosen day; tap an event to change it
#
# Events are kept in /data/var/calendar.json, see store.py. Everything is drawn
# anew when something changes; a month is a picture of its own (Panel), so that
# a swipe copies two pictures.
import deflate
import io
import time

import appkit
import fbdev
import keyboard
from ui import W, H, FG, DIM, MUTED, CARD, CARD_HI, LINE, ACCENT, BG_TOP

from . import store
from .store import DAYS, MONTHS

BG = 0x070B14
TODAY = 0xF0443A            # today, and nothing else, is red
TODAY_TEXT = 0xFF6F66       # ... as text on the dark ground
PAST = 0x66748F
WEEKEND = 0x8FB8FF
OTHER = 0x2E3A54            # days of the months before and after
GOLD = 0xFFC24B
M = 28                      # margin left and right
BAR_Y, HEAD_Y, GRID_Y = 238, 316, 360
ROW, COL, WK = 80, 96, 58   # a week's height, a day's width, the week numbers' column
CELL = 28                   # a small number's
ITEM, TITLE = 92, 60        # an event's height in the list, a heading's
EDGE = 44                   # a touch from the screen's edge is the shell's
SLOP = 12
FRAME_MS = 16
AWAY_MS = 60000             # away for longer, it opens on today again
UNDO_MS = 6000


def center(fb, text, x, y, color, font="sans"):
    fb.text(text, int(x) - fb.measure(text, font)[0] // 2, int(y), color, 1, None, font)


def fit(fb, text, width, font="sans"):
    """The text, cut where the width ends."""
    if fb.measure(text, font)[0] <= width:
        return text
    while text and fb.measure(text + "...", font)[0] > width:
        text = text[:-1]
    return text.rstrip() + "..."


def button(fb, x, y, w, h, text, color=FG, ground=CARD_HI, font="sans"):
    fb.rrect(x, y, w, h, min(h // 2, 30), ground)
    tw, th = fb.measure(text, font)
    fb.text(text, x + (w - tw) // 2, y + (h - th) // 2, color, 1, None, font)


def tint(e):
    return GOLD if e["repeat"] == "year" else ACCENT


def today():
    return store.number(*time.localtime()[:3])


@micropython.viper
def _stain(dst, stride: int, src, w: int, h: int, fg: int, bg: int):
    """A picture of coverage (a byte a pixel) in a colour on a ground."""
    s = ptr8(src)
    base = ptr8(dst)
    y = 0
    i = 0
    while y < h:
        d = ptr32(int(base) + y * stride)
        x = 0
        while x < w:
            a = s[i]
            a += a >> 7
            b = 256 - a
            d[x] = ((((fg & 0xFF00FF) * a + (bg & 0xFF00FF) * b) >> 8) & 0xFF00FF) | ((((fg & 0xFF00) * a + (bg & 0xFF00) * b) >> 8) & 0xFF00)
            x += 1
            i += 1
        y += 1


def letters(i, fg, bg):
    """A picture out of words.bin (bake/words.py), in these colours: a weekday in
    letters larger than the system's, or, for 7, the numbers 1 to 31 in small
    ones, in cells CELL wide."""
    with open(__file__.rsplit("/", 1)[0] + "/words.bin", "rb") as f:
        for _ in range(i + 1):
            a = f.read(6)
            w, h = a[0] | a[1] << 8, a[2] | a[3] << 8
            z = f.read(a[4] | a[5] << 8)
    fb = fbdev.FB(None, w, h)
    _stain(fb, fb.stride, deflate.DeflateIO(io.BytesIO(z), deflate.ZLIB).read(), w, h, fg, bg)
    return fb


def rows(ym):
    """How many weeks a month reaches into."""
    return (store.weekday(store.number(ym[0], ym[1], 1)) + store.month_days(*ym) + 6) // 7


class Panels:
    """Months as pictures: the one shown and its neighbours."""

    def __init__(self, main):
        self.main = main
        self.made = {}          # (year, month): (FB, what it was drawn from)

    def get(self, ym):
        m = self.main
        key = (m.now, m.day, m.version)
        fb, was = self.made.get(ym, (None, None))
        if was != key:
            if fb is None:
                if len(self.made) >= 3:
                    far = max(self.made, key=lambda k: abs((k[0] - ym[0]) * 12 + k[1] - ym[1]))
                    self.made.pop(far)[0].close()
                fb = fbdev.FB(None, W, rows(ym) * ROW)
            self._draw(fb, ym)
            self.made[ym] = (fb, key)
        return fb

    def ready(self, ym):
        m = self.main
        return ym in self.made and self.made[ym][1] == (m.now, m.day, m.version)

    def _draw(self, fb, ym):
        m = self.main
        fb.fill(BG)
        first = store.number(ym[0], ym[1], 1)
        last = first + store.month_days(*ym) - 1
        n = first - store.weekday(first)
        dots = {}
        for day, e in m.store.between(n, n + rows(ym) * 7 - 1):
            c = dots.setdefault(day, [])
            if len(c) < 3:
                c.append(tint(e))
        for r in range(rows(ym)):
            y = r * ROW
            this = n <= m.now < n + 7
            ground = BG
            if this:
                ground = 0x141D31
                fb.rrect(8, y + 1, W - 16, ROW - 2, 24, ground)
            center(fb, "%d" % store.week(n), WK // 2 + 6, y + 16, TODAY_TEXT if this else 0x3D4B68, "mono")
            for c in range(7):
                x, inside = WK + c * COL + COL // 2, first <= n <= last
                color = OTHER if not inside else PAST if n < m.now else WEEKEND if c > 4 else FG
                if n == m.now or n == m.day:
                    disc = TODAY if n == m.now else FG
                    if n == m.now and n != m.day or not inside:
                        # today while another day is chosen, or a day beside its month: smaller
                        fb.rrect(x - 27, y + 6, 54, 54, 27, disc)
                    else:
                        fb.rrect(x - 31, y + 2, 62, 62, 31, disc)
                    color = FG if n == m.now else BG
                center(fb, "%d" % store.date(n)[2], x, y + 8, color, "sans_lg")
                k = dots.get(n, ())
                for i, dot in enumerate(k):
                    fb.rrect(x - len(k) * 7 + i * 14 + 3, y + 67, 8, 8, 4, dot if inside else OTHER)
                n += 1

    def close(self):
        for fb, _ in self.made.values():
            fb.close()
        self.made = {}


class Main(appkit.App):
    def open(self):
        self.store = store.Store()
        self.version = 0        # of the events: a panel drawn from older ones is no good
        self.now = self.day = today()       # today, and the day chosen
        self.month = store.date(self.now)[:2]       # the month shown
        self.panels = Panels(self)
        self.word = None        # the weekday's picture, and which one it is
        self.page = None        # a Year or an Editor over it
        self.dx = 0.0           # how far the month is swiped
        self.anim = None        # (since, for how many ms, from, to, what then)
        self.items = []         # the list: (y, height, kind, text or day, event)
        self.length = 0
        self.scroll = 0.0
        self.speed = 0.0        # px/s, once the finger has let go
        self.grab = None        # [x, y, dx or scroll then, what it does, last value, when, speed]
        self.eaten = False      # this touch was a swipe: its tap is none
        self.toast = None       # (text, until when, the event that was deleted)
        self.minute = None
        self.left = None        # when it was left
        self._t = time.ticks_ms()
        self.store.load()
        self.fill()
        self.subscribe("time", self.on_time)

    @property
    def keep(self):
        return isinstance(self.page, Editor)

    @property
    def dots(self):
        return self.page is None

    def preview(self):
        self.arrive()
        self.tick()

    def enter(self):
        self.arrive()

    def arrive(self):
        if self.store.load():
            self.version += 1
        self.now = today()
        if self.left is not None and time.ticks_diff(time.ticks_ms(), self.left) > AWAY_MS and not self.keep:
            self.page = None
            self.choose(self.now)
        self.left = None
        self.fill()

    def leave(self):
        self.left = time.ticks_ms()
        self.settle()
        self.grab, self.speed, self.toast = None, 0.0, None
        self.dirty = True

    def close(self):
        self.panels.close()
        if self.word:
            self.word[1].close()
        if self.page:
            self.page.close()

    def spare(self):
        self.panels.close()

    def on_time(self, t):
        if t[3:5] == self.minute:
            return
        self.minute = t[3:5]
        n = store.number(*t[:3])
        if n != self.now:
            # midnight, or the clock has been set: who looked at today still does
            was, self.now = self.now, n
            if self.day == was:
                self.choose(n, self.month == store.date(was)[:2])
        if self.grab is None and self.speed == 0:
            self.fill(False)
        self.dirty = True

    # --- what is shown -------------------------------------------------------------

    def choose(self, day, show=True):
        self.day = day
        if show:
            self.settle()
            self.month = store.date(day)[:2]
        self.fill()

    def changed(self):
        """The events are others than before."""
        self.version += 1
        if not self.store.kept:
            self.toast = ("No storage: gone at a restart", time.ticks_add(time.ticks_ms(), UNDO_MS), None)
        self.fill(False)

    def fill(self, top=True):
        """Make the list."""
        items = []
        if store.date(self.day)[:2] == self.month:
            found = [e for _, e in self.store.between(self.day, self.day)]
            y, m, d = store.date(self.day)
            head = "%s %d %s" % (DAYS[store.weekday(self.day)], d, MONTHS[m - 1])
            items.append((TITLE, "head", "Today" if self.day == self.now else head, None))
            items += [(ITEM, "event", self.day, e) for e in found]
            if not found:
                items.append((ITEM - 20, "none", "Nothing planned", None))
            seen, later = set(), []
            for day, e in self.store.between(self.day + 1, self.day + 366):
                if e["id"] not in seen:         # one that repeats: its next time only
                    seen.add(e["id"])
                    later.append((ITEM, "later", day, e))
            if later:
                items.append((TITLE, "head", "Coming up" if self.day >= self.now else "After that", None))
                items += later[:30]
        else:
            first = store.number(self.month[0], self.month[1], 1)
            found = self.store.between(first, first + store.month_days(*self.month) - 1, 100)
            items.append((TITLE, "head", "In %s" % MONTHS[self.month[1] - 1], None))
            items += [(ITEM, "later", day, e) for day, e in found]
            if not found:
                items.append((ITEM - 20, "none", "Nothing planned", None))
        self.items, y = [], 8
        for h, kind, what, e in items:
            self.items.append((y, h, kind, what, e))
            y += h
        self.length = y + 40        # (the page dots are down there)
        if top:
            self.scroll = self.speed = 0.0
        self.scroll = min(self.scroll, float(self.depth))
        self.dirty = True

    @property
    def list_y(self):
        """Where the list begins: months have four to six rows."""
        n = rows(self.month)
        if self.dx:
            n += (rows(self.beside()) - n) * min(1.0, abs(self.dx) / W)
        return GRID_Y + int(n * ROW) + 4

    @property
    def depth(self):
        return max(0, self.length - (H - self.list_y))

    def beside(self):
        """The month that comes into view while it is swiped."""
        return store.add_months(self.month[0], self.month[1], -1 if self.dx > 0 else 1)

    # --- drawing --------------------------------------------------------------------

    def paint(self):
        fb = self.fb
        ly = self.list_y
        fb.rect(0, ly, W, H - ly, BG)
        self._list(fb, ly)
        # the month lies over what the list has scrolled up there
        a = self.panels.get(self.month)
        h = ly - GRID_Y
        if self.dx:
            b, dx = self.panels.get(self.beside()), int(self.dx)
            fb.rect(0, GRID_Y, W, h, BG)
            fb.blit(a, dx, GRID_Y, 0, 0, 0, W, min(h, a.height))
            fb.blit(b, dx - W if dx > 0 else dx + W, GRID_Y, 0, 0, 0, W, min(h, b.height))
        else:
            fb.blit(a, 0, GRID_Y)
            fb.rect(0, GRID_Y + a.height, W, h - a.height, BG)
        if self.scroll > 0:
            fb.rect(0, ly - 1, W, 1, LINE)
        fb.rect(0, 0, W, GRID_Y, BG)
        self._day(fb)
        self._bar(fb)
        if self.toast:
            text, _, e = self.toast
            fb.rrect(60, H - 144, W - 120, 84, 42, CARD_HI)
            fb.text(fit(fb, text, 440 if e else 560), 100, H - 121, FG, 1, None, "sans")
            if e:
                fb.text("Undo", W - 100 - fb.measure("Undo", "sans")[0], H - 121, ACCENT, 1, None, "sans")

    def _day(self, fb):
        """The day chosen."""
        n, t = self.day, time.localtime()
        y, m, d = store.date(n)
        on = n == self.now
        fb.rrect(M, 30, 216, 184, 44, TODAY if on else CARD_HI)
        center(fb, "%d" % d, M + 108, 34, FG, "clock")
        x = M + 236
        if not self.word or self.word[0] != store.weekday(n):
            if self.word:
                self.word[1].close()
            self.word = store.weekday(n), letters(store.weekday(n), FG, BG)
        fb.blit(self.word[1], x, 30)
        fb.text("%s %d" % (MONTHS[m - 1], y), x + 2, 108, FG, 1, None, "sans_lg")
        if t[0] < 2025:
            fb.text("The clock is not set yet", x + 2, 172, GOLD, 1, None, "sans")
            return
        text = store.distance(n, self.now)
        w = fb.measure(text, "sans")[0] + 36
        button(fb, x, 168, w, 46, text[0].upper() + text[1:] if on else text, FG if on else BG, TODAY if on else FG)
        fb.text("Week %d" % store.week(n), x + w + 20, 173, DIM, 1, None, "sans")

    def _bar(self, fb):
        """The month shown, the buttons, and the names of the weekdays."""
        ym = self.beside() if abs(self.dx) > W / 2 else self.month
        x = fb.text(MONTHS[ym[1] - 1], M, BAR_Y + 14, FG, 1, None, "sans_lg")
        fb.text("%d" % ym[0], x + 14, BAR_Y + 14, DIM, 1, None, "sans_lg")
        button(fb, W - M - 72, BAR_Y + 10, 72, 60, "+", FG, CARD_HI, "sans_lg")
        button(fb, W - M - 188, BAR_Y + 10, 104, 60, "Year")
        if self.away:
            button(fb, W - M - 316, BAR_Y + 10, 116, 60, "Today", FG, TODAY)
        here = ym == store.date(self.now)[:2]
        for c in range(7):
            on = here and c == store.weekday(self.now)
            center(fb, DAYS[c][:3], WK + c * COL + COL // 2, HEAD_Y + 6,
                   TODAY_TEXT if on else 0x5F7BAE if c > 4 else DIM)

    @property
    def away(self):
        return self.day != self.now or self.month != store.date(self.now)[:2]

    def _list(self, fb, ly):
        off = ly - int(self.scroll)
        t = time.localtime()
        mins = t[3] * 60 + t[4]
        for y, h, kind, what, e in self.items:
            y += off
            if y + h <= ly:
                continue
            if y >= H:
                break
            if kind == "head":
                fb.text(what, M, y + 16, DIM, 1, None, "sans")
                continue
            if kind == "none":
                fb.text(what, M, y + 10, MUTED, 1, None, "sans_lg")
                continue
            at, length = e["at"], e["mins"]
            when = "all day" if at is None else store.clock(at)
            color, more = FG, []
            if kind == "event":
                a, b = when, store.clock(at + length) if at is not None and length else ""
                if self.day == self.now and at is not None:
                    if mins >= at + max(length, 1):
                        color = PAST
                        more.append("over")
                    elif mins >= at:
                        more.append("now")
                    else:
                        k = at - mins
                        more.append("in %d min" % k if k < 60 else "in %d h %d min" % (k // 60, k % 60) if k % 60 else "in %d h" % (k // 60))
            else:
                _, m, d = store.date(what)
                a, b = DAYS[store.weekday(what)][:3], "%d %s" % (d, MONTHS[m - 1][:3])
                more += [when, store.distance(what, self.now)]
            if e["repeat"]:
                more.append("every " + e["repeat"])
            if a == "all day":
                fb.text(a, M, y + 25, DIM, 1, None, "sans")
            else:
                fb.text(a, M, y + (8 if b else 25), color, 1, None, "sans")
                fb.text(b, M, y + 43, DIM, 1, None, "sans")
            fb.rrect(148, y + 10, 8, ITEM - 24, 4, tint(e) if color == FG else MUTED)
            fb.text(fit(fb, e["title"], W - 178 - M), 178, y + (8 if more else 25), color, 1, None, "sans")
            fb.text(", ".join(more), 178, y + 43, DIM, 1, None, "sans")

    # --- fingers ---------------------------------------------------------------------

    def on_touch(self, touch):
        if self.page:
            return self.page.on_touch(touch)
        g, now = self.grab, time.ticks_ms()
        if not touch.down:
            self.grab = None
            if g and g[3] == "swipe":
                self._swiped(g[6] if time.ticks_diff(now, g[5]) < 80 else 0.0)
            elif g and g[3] == "scroll":
                self.speed = g[6] if time.ticks_diff(now, g[5]) < 80 else 0.0
                self.dirty = True
            return bool(g and g[3])
        x, y = touch.x, touch.y
        if x is None or y is None:
            return False
        if g is None:
            self.eaten = abs(self.speed) > 60       # it was moving: this finger stops it
            self.speed = 0.0
            self.settle()
            self.grab = [x, y, 0.0, None, 0.0, now, 0.0]
            return False
        dx, dy = x - g[0], y - g[1]
        if g[3] is None and max(abs(dx), abs(dy)) > SLOP:
            if abs(dx) > abs(dy) and HEAD_Y <= g[1] < self.list_y:
                g[3] = "swipe"
            elif abs(dy) >= abs(dx) and self.list_y <= g[1] < H - EDGE and self.depth:
                g[3] = "scroll"
                g[2] = self.scroll
            else:
                g[3] = ""           # the shell's
            if g[3]:
                self.eaten = True
                g[0], g[1] = x, y   # from here on, without a jump
                dx = dy = 0
        if not g[3]:
            return False
        if g[3] == "swipe":
            v = self.dx = float(dx)
        else:
            v = self.scroll = min(float(self.depth), max(0.0, g[2] - dy))
        dt = time.ticks_diff(now, g[5])
        if dt > 0:
            g[6] = 0.4 * g[6] + 0.6 * (v - g[4]) * 1000 / dt
            g[4], g[5] = v, now
        self.dirty = True
        return True

    def _swiped(self, v):
        """The finger let go of the month: on to the next, or back."""
        go = self.dx + v * 0.15
        way = W if go > W * 0.3 and v > -200 else -W if go < -W * 0.3 and v < 200 else 0
        if way * self.dx < 0:
            way = 0
        self.slide(way)

    def slide(self, to):
        ms = int(80 + 160 * min(1.0, abs(to - self.dx) / W))
        self.anim = (time.ticks_ms(), ms, self.dx, to)
        self.dirty = True

    def settle(self):
        """End a slide now."""
        if self.anim:
            _, _, _, to = self.anim
            self.anim = None
            self.dx = float(to)
            if to:
                self.turn(self.beside())
        elif not self.dx:
            return
        self.dx = 0.0
        self.fill()

    def turn(self, ym):
        """Look at another month. The day above is one that is in it, or today."""
        self.month = ym
        if store.date(self.day)[:2] != ym:
            self.day = self.now

    def on_tap(self, x, y):
        if self.page:
            self.page.on_tap(x, y)
            return
        if self.eaten or x is None or y is None:
            return
        if self.toast and H - 160 <= y < H - 44:
            e = self.toast[2]
            self.toast = None
            if e and x > W // 2:
                self.store.put(e)
                self.changed()
            self.dirty = True
            return
        if y < BAR_Y:
            if self.away:
                self.choose(self.now)
        elif y < HEAD_Y + 14:
            if x >= W - M - 78:
                self.edit(None)
            elif x >= W - M - 194:
                self.page = Year(self, self.month[0])
            elif x >= W - M - 322 and self.away:
                self.choose(self.now)
        elif y < self.list_y:
            r, c = (y - GRID_Y) // ROW, (x - WK) // COL
            if 0 <= c < 7 and 0 <= r < rows(self.month):
                first = store.number(self.month[0], self.month[1], 1)
                self.choose(first - store.weekday(first) + r * 7 + c)
        else:
            for iy, h, _, _, e in self.items:
                if e and iy <= y - self.list_y + int(self.scroll) < iy + h:
                    self.edit(e)
                    break
        self.dirty = True

    def edit(self, e):
        self.toast = None
        # on the chosen day; in another month, where it is not to be seen, on the first
        day = self.day if store.date(self.day)[:2] == self.month else store.number(self.month[0], self.month[1], 1)
        self.page = Editor(self, e, day)

    def back(self):
        """The page over it is done."""
        self.page.close()
        self.page = None
        self.eaten = True
        self.fill()

    # --- frames ------------------------------------------------------------------------

    def tick(self):
        now = time.ticks_ms()
        dt = min(0.05, time.ticks_diff(now, self._t) / 1000)
        self._t = now
        if self.page:
            dirty, self.dirty = self.dirty, False
            if dirty:
                self.page.paint(self.fb)
            return dirty
        if self.anim:
            t0, ms, a, b = self.anim
            u = (time.ticks_diff(now, t0) + 12) / ms        # (the first frame moves already)
            if u >= 1:
                self.settle()
            else:
                self.dx = a + (b - a) * (1 - (1 - u) ** 3)
            self.dirty = True
        elif self.speed:
            self.scroll += self.speed * dt
            self.speed *= max(0.0, 1 - 3.5 * dt)
            if not 0 < self.scroll < self.depth or abs(self.speed) < 30:
                self.scroll = min(float(self.depth), max(0.0, self.scroll))
                self.speed = 0.0
            self.dirty = True
        if self.toast and time.ticks_diff(now, self.toast[1]) >= 0:
            self.toast = None
            self.dirty = True
        if self.dirty:
            self.dirty = False
            self.paint()
            return True
        if self.grab is None:
            for by in (1, -1):          # its neighbours, before they are wanted
                ym = store.add_months(self.month[0], self.month[1], by)
                if not self.panels.ready(ym):
                    self.panels.get(ym)
                    break
        return False

    def _idle(self):
        return all(self.panels.ready(store.add_months(self.month[0], self.month[1], by)) for by in (1, -1))

    def wait_ms(self):
        if self.page:
            return None
        if self.anim or self.speed:
            return FRAME_MS
        if self.dirty or self.grab is None and not self._idle():
            return 1
        if self.toast:
            return max(1, time.ticks_diff(self.toast[1], time.ticks_ms()))
        return None


class Year:
    """Twelve months on a page."""
    X, Y, CW, CH = 24, 214, 234, 268

    def __init__(self, main, year):
        self.main = main
        self.year = year
        self.from_ = None
        self.eaten = False
        self.numbers = {}       # (colour, ground): the numbers in it

    def close(self):
        for fb in self.numbers.values():
            fb.close()
        self.numbers = {}

    def number(self, fb, n, x, y, color, ground):
        """A small number around a point."""
        k = (color, ground)
        if k not in self.numbers:
            self.numbers[k] = letters(7, color, ground)
        fb.blit(self.numbers[k], x - CELL // 2, y - 10, 0, (n - 1) * CELL, 0, CELL, 20)

    def paint(self, fb):
        now = store.date(self.main.now)
        fb.fill(BG)
        center(fb, "%d" % self.year, W // 2, 14, FG if self.year != now[0] else TODAY_TEXT, "clock")
        button(fb, M, 66, 84, 84, "<", FG, CARD, "sans_lg")
        button(fb, W - M - 84, 66, 84, 84, ">", FG, CARD, "sans_lg")
        for m in range(12):
            x, y = self.X + m % 3 * self.CW, self.Y + m // 3 * self.CH
            here, ground = (self.year, m + 1) == now[:2], BG
            if here:
                ground = 0x141D31
                fb.rrect(x - 4, y - 6, self.CW - 2, self.CH - 6, 20, ground)
            fb.text(MONTHS[m], x + 8, y, TODAY_TEXT if here else FG, 1, None, "sans")
            first = store.number(self.year, m + 1, 1)
            c = store.weekday(first)
            for d in range(1, store.month_days(self.year, m + 1) + 1):
                dx, dy = x + 18 + (c % 7) * 32, y + 54 + c // 7 * 36
                if here and d == now[2]:
                    fb.rrect(dx - 18, dy - 18, 36, 36, 18, TODAY)
                    self.number(fb, d, dx, dy, FG, TODAY)
                else:
                    self.number(fb, d, dx, dy, 0x7F9FDB if c % 7 > 4 else 0xC4CEE0, ground)
                c += 1

    def turn(self, by):
        self.year = min(2199, max(1900, self.year + by))
        self.main.dirty = True

    def on_touch(self, touch):
        """Sideways it is the next year; up and down is the shell's."""
        if not touch.down:
            f, self.from_ = self.from_, None
            if f and f[2] == "swipe":
                if abs(f[3]) > 90:
                    self.turn(-1 if f[3] > 0 else 1)
                return True
            return False
        if touch.x is None or touch.y is None:
            return False
        if self.from_ is None:
            self.from_ = [touch.x, touch.y, None, 0]
            self.eaten = False
        f = self.from_
        dx, dy = touch.x - f[0], touch.y - f[1]
        if f[2] is None and max(abs(dx), abs(dy)) > SLOP:
            f[2] = "swipe" if abs(dx) > abs(dy) else ""
            self.eaten = True
        f[3] = dx
        return f[2] == "swipe"

    def on_tap(self, x, y):
        if self.eaten or x is None or y is None:
            return
        if y < self.Y - 10:
            if x < 160:
                self.turn(-1)
            elif x > W - 160:
                self.turn(1)
            else:
                self.main.back()
            return
        c, r = min(2, max(0, (x - self.X) // self.CW)), min(3, (y - self.Y) // self.CH)
        self.main.turn((self.year, max(0, r) * 3 + c + 1))
        self.main.back()


class Editor:
    """An event: a new one, or one that is there already."""
    LENGTHS = ((0, "open"), (15, "15 min"), (30, "30 min"), (60, "1 h"), (90, "1.5 h"), (120, "2 h"))
    REPEATS = ((None, "Once"), ("day", "Daily"), ("week", "Weekly"), ("month", "Monthly"), ("year", "Yearly"))

    def __init__(self, main, e, day):
        self.main = main
        self.old = e
        t = time.localtime()
        if e is None:
            hour = min(23, t[3] + 1) if day == main.now else 9
            e = {"id": None, "title": "", "at": hour * 60, "mins": 60, "repeat": None}
        else:
            day = store.parse(e["day"])
        self.title, self.day, self.at, self.mins, self.repeat = e["title"], day, e["at"], e["mins"], e["repeat"]
        self.hour, self.minute = divmod(self.at if self.at is not None else 540, 60)
        self.kb = keyboard.Keyboard(main.fb)
        self.typing = self.old is None
        self.fingers = ()
        self.typed = False          # this touch was on the keyboard: its tap is none
        self.spots = []             # what can be tapped: (x, y, w, h, what, value)

    def close(self):
        pass

    # --- drawing

    def _chip(self, fb, x, y, w, h, text, on, what, value, dim=False):
        fb.rrect(x, y, w, h, 16, ACCENT if on else CARD)
        tw, th = fb.measure(text, "sans")
        fb.text(text, x + (w - tw) // 2, y + (h - th) // 2, BG_TOP if on else MUTED if dim else FG, 1, None, "sans")
        self.spots.append((x, y, w, h, what, value))

    def _row(self, fb, y, h, choices, chosen, what, dim=False):
        n = len(choices)
        w = (W - 2 * M - (n - 1) * 8) // n
        for i, (value, text) in enumerate(choices):
            self._chip(fb, M + i * (w + 8), y, w, h, text, value == chosen and not dim, what, value, dim)

    def paint(self, fb):
        fb.fill(BG)
        self.spots = [(0, 0, 220, 110, "cancel", None), (W - 220, 0, 220, 110, "save", None)]
        fb.text("Cancel", M, 40, DIM, 1, None, "sans")
        center(fb, "New event" if self.old is None else "Event", W // 2, 40, FG)
        fb.text("Save", W - M - fb.measure("Save", "sans")[0], 40, ACCENT if self.title.strip() else MUTED, 1, None, "sans")

        fb.rrect(M, 104, W - 2 * M, 84, 20, CARD)
        self.spots.append((M, 104, W - 2 * M, 84, "title", None))
        shown, room = self.title, W - 2 * M - 60
        while fb.measure(shown, "sans_lg")[0] > room:
            shown = shown[1:]               # the end is where it is typed
        x = M + 24
        if self.title:
            x = fb.text(shown, x, 120, FG, 1, None, "sans_lg")
        elif not self.typing:
            fb.text("What is it?", x, 120, MUTED, 1, None, "sans_lg")
        else:
            fb.text("What is it?", x + 12, 120, MUTED, 1, None, "sans_lg")
        if self.typing:
            fb.rect(x + 3, 124, 4, 44, ACCENT)

        # the day
        y, m, d = store.date(self.day)
        self._chip(fb, M, 208, 96, 96, "<", False, "day", -1)
        self._chip(fb, W - M - 96, 208, 96, 96, ">", False, "day", 1)
        center(fb, "%s, %d %s" % (DAYS[store.weekday(self.day)], d, MONTHS[m - 1]), W // 2, 206, FG, "sans_lg")
        center(fb, "%d, %s" % (y, store.distance(self.day, self.main.now)), W // 2, 264, DIM)

        # the time
        none = self.at is None
        self._row(fb, 324, 68, ((True, "All day"), (False, self._span())), none, "all day")
        step, h = (W - 2 * M + 8) / 8, 62
        for i in range(24):
            self._chip(fb, int(M + i % 8 * step), 416 + i // 8 * (h + 8), int(step) - 8, h, "%d" % i, not none and i == self.hour, "hour", i, none)
        w = (W - 2 * M - 5 * 8) // 6
        for i in range(12):
            self._chip(fb, M + i % 6 * (w + 8), 642 + i // 6 * (h + 8), w, h, ":%02d" % (i * 5), not none and i * 5 == self.minute,
                       "minute", i * 5, none)
        if self.typing:
            self.kb.draw()
            return
        fb.text("How long", M, 794, DIM, 1, None, "sans")
        self._row(fb, 838, 64, self.LENGTHS, self.mins, "mins", none)
        fb.text("How often", M, 922, DIM, 1, None, "sans")
        self._row(fb, 966, 64, self.REPEATS, self.repeat, "repeat")
        if self.old is not None:
            self._chip(fb, M, 1090, W - 2 * M, 80, "Delete" if self.old["repeat"] is None else "Delete, every time it takes place",
                       False, "delete", None)

    def _span(self):
        at = self.hour * 60 + self.minute
        return store.clock(at) + (" to " + store.clock(at + self.mins) if self.mins else "")

    # --- fingers

    def on_touch(self, touch):
        """The whole page takes its touches: a swipe must not lose what was typed."""
        pts = touch.points
        if not self.fingers:
            self.typed = False
        for k, p in pts.items():
            if k not in self.fingers and self.typing and p[1] is not None and p[1] >= self.kb.y:
                self.typed = True
                self._type(self.kb.press(p[0], p[1]))
        if not pts and self.typing and self.kb.release():
            self.main.dirty = True
        self.fingers = tuple(pts)
        return True

    def _type(self, key):
        if key == "done":
            self.typing = False
        elif key == "back":
            self.title = self.title[:-1]
        elif key and len(self.title) < 80:
            self.title += key if self.title else key.strip().upper()
        self.main.dirty = True

    def on_tap(self, x, y):
        if self.typed or x is None or y is None or self.typing and y >= self.kb.y:
            return
        for sx, sy, w, h, what, value in self.spots:
            if sx - 4 <= x < sx + w + 4 and sy - 4 <= y < sy + h + 4:
                break
        else:
            return
        self.main.dirty = True
        if what == "title":
            self.typing = True
            return
        if what == "cancel":
            self.main.back()
        elif what == "save":
            self.save()
        elif what == "delete":
            self.main.store.remove(self.old)
            self.main.back()
            self.main.toast = ("Deleted", time.ticks_add(time.ticks_ms(), UNDO_MS), self.old)
            self.main.changed()
        elif what == "day":
            self.day += value
        elif what == "all day":
            self.at = None if value else 0
        elif what in ("hour", "minute"):
            self.at = 0
            setattr(self, what, value)
        else:
            setattr(self, what, value)

    def save(self):
        title = self.title.strip()
        if not title:
            self.typing = True
            return
        e = {"id": self.old and self.old["id"], "title": title, "day": store.text(self.day), "repeat": self.repeat,
             "at": None if self.at is None else self.hour * 60 + self.minute, "mins": 0 if self.at is None else self.mins}
        self.main.store.put(e)
        self.main.back()
        self.main.version += 1
        self.main.choose(self.day)      # there it is
        self.main.changed()
