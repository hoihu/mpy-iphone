# The status shade, pulled down over the home screen: the day, the battery, the
# switches and the two sliders one needs often, in the colours of the picture.
# All the figures are in Details (details.py), everything else in Settings.
APP = {"title": "Status", "color": 0x3DDC84, "system": True}
import time

import appkit
import haptic
import letters
import look
import services
import settings
import switches
from ui import W, H, mix

M, G = 32, 20
TW, TH = (W - 2 * M - G) // 2, 150      # a switch
TILES_Y = 290
BAR_H = 112
BARS = (("display.level", "Brightness"), ("sound.volume", "Volume"))
BARS_Y = TILES_Y + 2 * (TH + G) + 26
FOOT_Y = BARS_Y + 2 * (BAR_H + G) + 26
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")
GOOD = 0x2FC46E


class Main(appkit.App):
    def open(self):
        self.now = time.localtime()
        self.batt = self.net = self.phone = None
        self.grab = None            # the slider under the finger
        self.eat = False
        self.subscribe("time", self.on_time)
        self.subscribe("battery", self.on_battery)
        self.subscribe("wifi", self.on_wifi)
        self.subscribe("cell", self.on_cell)
        self.subscribe("volume", self.on_any)
        self.subscribe("setting/display.level", self.on_any)

    def preview(self):
        self.dirty = True
        self.tick()

    def leave(self):
        self.grab = None

    def on_any(self, _):
        self.dirty = True

    def on_time(self, t):
        if t[:5] != self.now[:5]:
            self.dirty = True
        self.now = t

    def on_battery(self, b):
        self.batt = b
        self.dirty = True

    def on_wifi(self, w):
        self.net = w
        self.dirty = True

    def on_cell(self, c):
        self.phone = c
        self.dirty = True

    # --- what the switches say -------------------------------------------------
    def tiles(self):
        """[(name, title, what it says, whether it is on)]."""
        w, c = self.net or {}, self.phone or {}
        wifi = switches.on("wifi")
        said = {"connected": w.get("ssid") or "Connected", "joining": "Joining…", "no address": "Joining…",
                "starting": "Starting…", "noconfig": "Not set up", "nodev": "Not there"}.get(w.get("state"), "On") if wifi else "Off"
        cell = switches.on("cell")
        if not cell:
            phone = "Off"
        elif c.get("error"):
            phone = "Not possible"
        elif c.get("radio") == "online":
            phone = c.get("net") or ("Connected" if c.get("reg") == "registered" else "No service")
        else:
            phone = "Starting…"
        gps = switches.on("gps")
        shell = self.ctx.shell
        light = "light" in shell.apps and bool(shell.flag("light", "doing"))
        return (("wifi", "Wi-Fi", said, wifi), ("cell", "Cellular", phone, cell),
                ("gps", "Location", "When needed" if gps else "Off", gps), ("light", "Light", "On" if light else "Off", light))

    def tick(self):
        if not self.dirty:
            return False
        self.dirty = False
        fb, p, t = self.fb, look.picture(), self.now
        ink, soft = p.ink, p.soft
        field = mix(p.sheet, ink, 0.09)
        fb.fill(p.sheet)
        if t[0] >= 2025:
            letters.draw(fb, "title", "%02d:%02d" % t[3:5], M + 6, 92, ink)
            letters.draw(fb, "text", "%s, %d %s" % (DAYS[t[6]], t[2], MONTHS[t[1] - 1]), M + 6, 146, soft)
        b = self.batt or {}
        if b.get("capacity") is not None:
            letters.draw(fb, "title", "%d %%" % b["capacity"], W - M - 6, 92, ink, "right")
            say = "Charging" if b["status"] == "Charging" else "Full" if b["status"] == "Full" else "Battery"
            letters.draw(fb, "text", say, W - M - 6, 146, GOOD if say == "Charging" else soft, "right")
        for i, (name, title, say, on) in enumerate(self.tiles()):
            x, y = self.tile_at(i)
            fb.rrect(x, y, TW, TH, 44, p.tint if on else field)
            letters.draw(fb, "list", title, x + 32, y + 68, 0xFFFFFF if on else ink)
            letters.draw(fb, "label", letters.fit("label", say, TW - 56), x + 32, y + 112, mix(p.tint, 0xFFFFFF, 0.78) if on else soft)
        for i, (key, title) in enumerate(BARS):
            y = BARS_Y + i * (BAR_H + G)
            v = settings.get(key)
            w = W - 2 * M
            fb.rrect(M, y, w, BAR_H, 44, field)
            n = int(w * v / 100)
            if n > 0:
                fill = mix(p.tint, 0xFFFFFF, 0.25) if p.dark else p.tint
                fb.rrect(M, y, max(n, 88), BAR_H, 44, fill)
                if n < 88:              # (narrower than its round ends)
                    fb.rect(M + max(n, 44), y, 88 - max(n, 44), BAR_H, field)
            over = n > 200
            letters.draw(fb, "text", title, M + 32 if over else M + max(n, 88 if n else 0) + 24, y + 68, 0xFFFFFF if over else ink)
            letters.draw(fb, "text", "%d %%" % v if v else "Off", W - M - 32, y + 68, 0xFFFFFF if n > w - 40 else ink, "right")
        for i, title in enumerate(("Settings", "Details")):
            x = M + i * (TW + G)
            fb.rrect(x, FOOT_Y, TW, 100, 50, field)
            letters.draw(fb, "text", title, x + TW // 2, FOOT_Y + 62, ink, "center")
        fb.rrect(W // 2 - 60, H - 34, 120, 8, 4, mix(p.sheet, ink, 0.25))
        return True

    def tile_at(self, i):
        return M + i % 2 * (TW + G), TILES_Y + i // 2 * (TH + G)

    # --- fingers -----------------------------------------------------------------
    def slide(self, key, x):
        s = settings.find(key)
        v = min(100, max(0, (x - M) * 100 / (W - 2 * M)))
        v = max(s.low, round(v / s.step) * s.step)
        if v != settings.get(key):
            settings.set(key, v)
            self.dirty = True

    def on_touch(self, touch):
        x, y = touch.x, touch.y
        if not touch.down or x is None or y is None:
            g, self.grab = self.grab, None
            return g is not None and g[1]
        g = self.grab
        if g is None:
            self.eat = False
            i = (y - BARS_Y) // (BAR_H + G) if y >= BARS_Y else -1
            key = BARS[i][0] if 0 <= i < len(BARS) and M <= x < W - M else None
            self.grab = [key, False, x, y]
            return False
        if g[0] and not g[1] and abs(x - g[2]) > 12 and abs(x - g[2]) > abs(y - g[3]):
            g[1] = self.eat = True
        if g[1]:
            self.slide(g[0], x)
        return g[1]

    def on_tap(self, x, y):
        if self.eat or x is None or y is None:
            return
        for i, (name, _, _, on) in enumerate(self.tiles()):
            tx, ty = self.tile_at(i)
            if tx <= x < tx + TW and ty <= y < ty + TH:
                haptic.click()
                self.flip(name, not on)
                return
        for i, (key, _) in enumerate(BARS):
            if 0 <= y - BARS_Y - i * (BAR_H + G) < BAR_H:
                self.slide(key, x)
                return
        if FOOT_Y <= y < FOOT_Y + 100:
            self.ctx.open("settings" if x < W // 2 else "details")
        elif y > H - 80:
            self.ctx.back()

    def flip(self, name, want):
        shell = self.ctx.shell
        self.dirty = True
        if name != "light":
            switches.set(name, want)
            services.poke(name)
        elif want:
            self.ctx.open("light", on=True)
        else:
            shell.call("light", "rest")
            shell.glance("light")
