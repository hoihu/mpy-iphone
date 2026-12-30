# What comes up on the home screen (apps/home.py) when something is held: the
# menu of an open app, and how the home screen looks. Everything they change
# is seen at once.
import camera
import fbdev
import icons
import letters
import look
import settings
from ui import W, H, mix

GOOD = 0x2FC46E
BAD = 0xE5484D


class Sheet:
    x, w = 12, W - 24
    h = 600
    about_clock = False     # the clock is to be seen while it is up

    def __init__(self, home):
        self.home = home
        self.fb = fbdev.FB(None, self.w, self.h)
        self.places = []        # where a tap does something: (x, y, w, h, fn, args)

    def close(self):
        self.fb.close()

    def paint(self, p):
        """Draw it all, in the colours of the picture p."""
        self.p = p
        self.places = []
        self.fb.fill(p.sheet)
        self.field = mix(p.sheet, p.ink, 0.08)
        self.draw(p)

    def on(self, x, y, w, h, fn, *args):
        self.places.append((x, y, w, h, fn, args))

    def tap(self, x, y):
        for px, py, pw, ph, fn, args in reversed(self.places):
            if px <= x < px + pw and py <= y < py + ph:
                fn(*args)
                return

    def segments(self, x, y, w, h, options, value, fn):
        """One of a few, side by side."""
        fb, p = self.fb, self.p
        fb.rrect(x, y, w, h, h // 2, self.field)
        n = len(options)
        for i, (v, text) in enumerate(options):
            x0, x1 = x + w * i // n, x + w * (i + 1) // n
            on = v == value
            if on:
                fb.rrect(x0 + 4, y + 4, x1 - x0 - 8, h - 8, h // 2 - 4, p.ink)
            letters.draw(fb, "label", text, (x0 + x1) // 2, y + h // 2 + 11, p.sheet if on else p.ink, "center")
            self.on(x0, y - 6, x1 - x0, h + 12, fn, v)


class Menu(Sheet):
    """An open app: what happens when it is left, and whether it stays."""

    def __init__(self, home, name):
        self.name = name
        self.works = home.ctx.shell.flag(name, "works")
        self.h = 172 + (3 if self.works else 2) * 96 + 24 + 100 + 128
        super().__init__(home)

    def draw(self, p):
        fb, shell, name = self.fb, self.home.ctx.shell, self.name
        layout = self.home.layout
        icons.draw(fb, 36, 34, icons.SMALL, shell.info(name), False, look.tint())
        letters.draw(fb, "date", letters.fit("date", shell.title(name), self.w - 180), 136, 88, p.ink)
        letters.draw(fb, "label", "When I leave it", 38, 158, p.soft)
        y = 172
        usual = "work" if self.works else "pause"
        way = layout["leave"].get(name, usual)
        if way == "work" and not self.works:
            way = usual
        for v, title, text in (("work", "Keep working", "It goes on out of sight"),
                               ("pause", "Pause", "It waits as it is"),
                               ("close", "Close", "It starts afresh next time")):
            if v == "work" and not self.works:
                continue
            fb.disc(56, y + 48, 17, p.ink if v == way else p.line)
            fb.disc(56, y + 48, 8 if v == way else 14, p.sheet)
            letters.draw(fb, "text", title, 100, y + 42, p.ink)
            letters.draw(fb, "small", text, 100, y + 76, p.soft)
            self.on(0, y, self.w, 96, self.leave, v, usual)
            y += 96
        fb.rect(38, y + 12, self.w - 76, 2, p.line)
        y += 24
        on = name in layout["locked"]
        letters.draw(fb, "text", "Stays open", 38, y + 42, p.ink)
        letters.draw(fb, "small", "Never closed to make room for others", 38, y + 76, p.soft)
        sx, sy = self.w - 38 - 84, y + 26
        fb.rrect(sx, sy, 84, 48, 24, GOOD if on else p.line)
        fb.disc(sx + (60 if on else 24), sy + 24, 19, 0xFFFFFF)
        self.on(0, y, self.w, 100, self.lock, not on)
        y += 100
        fb.rrect(30, y + 14, self.w - 60, 84, 42, self.field)
        letters.draw(fb, "text", "Close now", self.w // 2, y + 14 + 53, mix(BAD, 0xFFFFFF, 0.25) if p.dark else BAD, "center")
        self.on(30, y + 14, self.w - 60, 84, self.shut)

    def change(self, **what):
        self.home.layout = dict(self.home.layout, **what)
        self.home.ctx.set_layout(**what)
        self.paint(self.p)

    def leave(self, way, usual):
        d = dict(self.home.layout["leave"])
        d.pop(self.name, None)
        if way != usual:
            d[self.name] = way
        self.change(leave=d)

    def lock(self, on):
        locked = [n for n in self.home.layout["locked"] if n != self.name]
        self.change(locked=locked + [self.name] if on else locked)

    def shut(self):
        shell = self.home.ctx.shell
        self.home.drop_sheet()
        shell.later(shell.close, self.name)


class Editor(Sheet):
    """How the home screen looks."""
    h = 716
    about_clock = True
    M, GAP = 30, 12
    TILE = (W - 24 - 2 * 30 - 5 * 12) // 6
    COLS, ROWS = 4, 3                       # of photos on a page

    def __init__(self, home):
        super().__init__(home)
        self.flat = fbdev.FB(None, self.w, self.h)
        self.thumbs = {}
        self.clocks = {}
        self.page = None        # of the photos, or None: the settings
        self.photos = []

    def close(self):
        super().close()
        self.flat.close()
        for fb in list(self.thumbs.values()) + list(self.clocks.values()):
            fb.close()
        self.thumbs, self.clocks = {}, {}

    def draw(self, p):
        self.flat.fill(p.sheet)
        if self.page is None:
            self.draw_choices(p)
        else:
            self.draw_photos(p)

    def head(self, y, text):
        letters.draw(self.fb, "label", text, self.M + 8, y, self.p.soft)

    def picture(self, fb, x, y, on, r=20):
        """A small picture with round corners, and a ring if it is the one."""
        w, h = fb.width, fb.height
        if on:
            self.fb.rrect(x - 6, y - 6, w + 12, h + 12, r + 6, self.p.ink)
            self.fb.rrect(x - 2, y - 2, w + 4, h + 4, r + 2, self.p.sheet)
        look.card(self.fb, fb, x, y, r)

    def draw_choices(self, p):
        fb, get = self.fb, settings.get
        M, T, G = self.M, self.TILE, self.GAP
        self.head(54, "Clock")
        letters.draw(fb, "label", "Done", self.w - M - 8, 54, p.ink, "right")
        self.on(self.w - 170, 0, 170, 76, self.home.drop_sheet)
        for i, (v, _) in enumerate(look.CLOCKS):
            x = M + i * (T + G)
            self.picture(self.clock(v, p), x, 74, v == get("home.clock"))
            self.on(x - 6, 68, T + 12, 100, self.set, "home.clock", v)
        self.segments(M, 184, self.w - 2 * M, 64, look.SPOTS, get("home.clock_at"), lambda v: self.set("home.clock_at", v))
        self.head(300, "Picture")
        what, light = look.wanted(self.home.now)
        for i, (v, name) in enumerate(look.PLACES):
            x = M + i * (T + G)
            path = "%s/pictures/%s-%s.jpg" % (look.here(), v, light or look.hour_light(self.home.now))
            self.picture(self.thumb(path, T, 140), x, 320, v == what)
            self.on(x - 6, 314, T + 12, 152, self.set, "home.picture", v)
        x = M + 5 * (T + G)
        if light is None:
            self.picture(self.thumb(camera.PHOTO_DIR + "/" + what, T, 140), x, 320, True)
        else:
            fb.rrect(x, 320, T, 140, 20, self.field)
            letters.draw(fb, "small", "Photo", x + T // 2, 398, p.ink, "center")
        self.on(x - 6, 314, T + 12, 152, self.turn, 0)
        if light is None:
            letters.draw(fb, "small", "A photo has the light it was taken in", self.w // 2, 518, p.soft, "center")
        else:
            self.segments(M, 480, self.w - 2 * M, 64, (("auto", "Auto"), ("dawn", "Dawn"), ("day", "Day"), ("dusk", "Dusk"), ("night", "Night")),
                          get("home.light"), lambda v: self.set("home.light", v))
        self.head(596, "Icons")
        self.segments(M, 616, self.w - 2 * M, 64, (("colour", "Colourful"), ("calm", "Calm")), get("home.icons"),
                      lambda v: self.set("home.icons", v))

    def set(self, key, v):
        settings.set(key, v)        # the home screen hears of it, and draws us too

    def clock(self, v, p):
        """What a style looks like, in small."""
        key = v, p.sheet
        out = self.clocks.get(key)
        if out is None:
            k = 3 if v == "words" else 4
            big = fbdev.FB(None, self.TILE * k, 88 * k)
            big.fill(self.field)
            if v == "hands":
                self.home.hands(big, big.width // 2, big.height // 2, 130, 610, p.ink)
            elif v == "words":
                letters.draw(big, "words", "ten", big.width // 2, 160, p.ink, "center")
            else:
                letters.draw(big, v, "12", big.width // 2, (big.height + letters.up(v)) // 2, p.ink, "center")
            out = self.clocks[key] = icons.shrink(big, k)
            big.close()
        return out

    def thumb(self, path, w, h):
        out = self.thumbs.get((path, w))
        if out is None:
            out = self.thumbs[path, w] = fbdev.FB(None, w, h)
            if not look.jpeg(path, out, 4):
                out.fill(self.field)
        return out

    # --- the photos ---------------------------------------------------------------
    def turn(self, page):
        """To a page of the photos, or back to the settings (None)."""
        if page == 0:
            try:
                import os
                self.photos = sorted([n for n in os.listdir(camera.PHOTO_DIR) if n.endswith(".jpg")])[::-1]
            except OSError:
                self.photos = []
        self.page = page
        self.paint(self.p)

    def draw_photos(self, p):
        fb, M, G = self.fb, self.M, self.GAP
        letters.draw(fb, "label", "Back", M + 8, 54, p.ink)
        self.on(0, 0, 170, 76, self.turn, None)
        n = self.COLS * self.ROWS
        pages = (len(self.photos) + n - 1) // n
        if not pages:
            letters.draw(fb, "text", "There is no photo yet", self.w // 2, self.h // 2, p.soft, "center")
            return
        if pages > 1:
            letters.draw(fb, "label", "%d of %d" % (max(0, self.page) + 1, pages), self.w // 2, 54, p.soft, "center")
            letters.draw(fb, "label", "Next", self.w - M - 8, 54, p.ink, "right")
            self.on(self.w - 170, 0, 170, 76, self.turn, (max(0, self.page) + 1) % pages or -1)
        page = max(0, self.page)
        w = (self.w - 2 * M - (self.COLS - 1) * G) // self.COLS
        h = (self.h - 76 - M - (self.ROWS - 1) * G) // self.ROWS
        now = settings.get("home.picture")
        for i, name in enumerate(self.photos[page * n:page * n + n]):
            x, y = M + i % self.COLS * (w + G), 76 + i // self.COLS * (h + G)
            self.picture(self.thumb(camera.PHOTO_DIR + "/" + name, w, h), x, y, name == now)
            self.on(x, y, w, h, self.choose, name)

    def choose(self, name):
        self.page = None
        settings.set("home.picture", name)
