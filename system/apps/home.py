# The home pane: a phone-style status bar, the clock, the MicroPython emblem
# and a dock of four apps (chosen in the launcher). Everything it shows arrives over the bus (time,
# battery, wifi, gps): it draws when a message comes and stands still
# otherwise.
APP = {"title": "Home", "color": 0x4FB3FF}
ICON = """
tile 62C4FF 1C5CD8
line 8 FFFFFF 22 49 50 24 78 49
poly FFFFFF 50 24 78 49 22 49
box 28 44 44 36 5 FFFFFF
box 43 57 14 23 3 2B78E4
"""

import appkit
import icons
import ui
from ui import W, H, MARGIN, BG_TOP, BG_BOT, CARD, FG, DIM, MUTED, ACCENT, GOOD, WARN, BAD, Label

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def draw_micropython_logo(fb, cx, cy, tile=280):
    """Draw the iconic MicroPython geometric emblem inside a glowing dark-glass squircle."""
    # Soft layered ambient glow behind the squircle
    glow_layers = (
        (tile + 76, 86, 0x0B152C),
        (tile + 44, 74, 0x0F1E3D),
        (tile + 18, 66, 0x152A54),
    )
    for sz, rad, col in glow_layers:
        fb.rrect(cx - sz // 2, cy - sz // 2, sz, sz, rad, col)

    # Outer luminous rim + dark-glass squircle body
    x0 = cx - tile // 2
    y0 = cy - tile // 2
    fb.rrect(x0, y0, tile, tile, 60, 0x355387)
    fb.rrect(x0 + 2, y0 + 2, tile - 4, tile - 4, 58, 0x0C1528)
    # Subtle top-edge specular sheen strictly inside the straight top edge
    fb.rrect(x0 + 58, y0 + 3, tile - 116, 2, 1, 0x4E77B8)

    # Official MicroPython square emblem:
    # Bright square with 3 vertical cutouts (bottom-up, top-down, bottom-up)
    # and the signature small square dot in the bottom-right column.
    s = 172
    lx = cx - s // 2
    ly = cy - s // 2
    cut_w = 14
    cut_h = 132
    logo_bg = 0x0C1528

    fb.rrect(lx, ly, s, s, 20, FG)
    # 3 vertical channels dividing the square into 4 equal columns
    c1 = lx + s // 4 - cut_w // 2
    c2 = lx + s // 2 - cut_w // 2
    c3 = lx + (3 * s) // 4 - cut_w // 2
    # Channel 1 (from bottom up)
    fb.rrect(c1, ly + s - cut_h, cut_w, cut_h + 4, 5, logo_bg)
    # Channel 2 (from top down)
    fb.rrect(c2, ly - 4, cut_w, cut_h + 4, 5, logo_bg)
    # Channel 3 (from bottom up)
    fb.rrect(c3, ly + s - cut_h, cut_w, cut_h + 4, 5, logo_bg)

    # Signature bottom-right square dot in column 4 (accented in MicroPython cyan)
    col4_cx = lx + (7 * s) // 8 + 2
    dot = 18
    fb.rrect(col4_cx - dot // 2, ly + s - 34, dot, dot, 4, ACCENT)


class Main(appkit.App):
    """Clean, modern phone home screen with compact status bar, Retina clock,
    MicroPython centerpiece emblem, and quick-launch dock."""

    def open(self):
        self._wifi_shown = None
        self._gps_shown = None
        self._bat_shown = None
        self.dock = [None] * 4
        self.today = None
        self._build()
        self.subscribe("layout", self.on_layout)
        self.subscribe("time", self.clock_tick)
        self.subscribe("battery", self.update_battery)
        self.subscribe("wifi", self.update_wifi)
        self.subscribe("gps", self.update_gps)

    def _build(self):
        fb = self.fb
        fb.gradient(0, 0, W, H, BG_TOP, BG_BOT)

        # Top phone status bar (y = 0..68)
        fb.rect(0, 0, W, 68, BG_TOP)
        fb.rect(0, 68, W, 1, 0x16233D)

        # Subtle top pull-down handle centered at the very top edge
        fb.rrect((W - 64) // 2, 10, 64, 5, 3, 0x263759)

        # Hero Retina Clock (airy, directly on a smooth backdrop matching gradient)
        clk_bg = 0x070D1B
        self.clock_hm = Label(fb, MARGIN + 24, 114, W - 2 * MARGIN - 116, 154, "clock", clk_bg, "center")
        self.clock_sec = Label(fb, W - MARGIN - 122, 194, 96, 48, "sans_lg", clk_bg, "left")
        self.date = Label(fb, MARGIN + 20, 268, W - 2 * MARGIN - 40, 38, "sans", clk_bg, "center")

        # Centerpiece: Iconic MicroPython emblem
        logo_cy = 576
        draw_micropython_logo(fb, W // 2, logo_cy, tile=280)

        # Wordmark & clean hardware subtitle
        title = "MicroPython"
        tw, _ = fb.measure(title, "sans_lg")
        fb.text(title, (W - tw) // 2, logo_cy + 190, FG, 1, None, "sans_lg")

        sub = "iPhone 6  /  A8  /  Linux"
        sw, _ = fb.measure(sub, "mono")
        fb.text(sub, (W - sw) // 2, logo_cy + 250, DIM, 1, None, "mono")

        # Subtle swipe-down cue pill
        cue = "v  Swipe down for details"
        cw, _ = fb.measure(cue, "mono")
        pill_w = cw + 40
        px = (W - pill_w) // 2
        py = 964
        fb.rrect(px, py, pill_w, 42, 21, 0x101B30)
        fb.text(cue, px + 20, py + 10, DIM, 1, None, "mono")
        self.cue_rect = (px, py, pill_w, 42)

        ui.dock_ground(fb)

    def on_layout(self, layout):
        """The dock: the apps the launcher has put there."""
        fb, apps = self.fb, self.ctx.apps()
        self.dock = layout["dock"]
        for name, (x, y) in zip(self.dock, ui.dock_slots()):
            fb.rect(x, y, ui.DOCK_ICON, ui.DOCK_ICON, CARD)
            if name:
                icons.draw(fb, x, y, ui.DOCK_ICON, apps[name])
            else:
                ui.dock_empty(fb, x, y)
        self.dirty = True

    def clock_tick(self, t):
        if t[0] < 2025:
            self.clock_hm.set("%02d:%02d" % t[3:5], DIM)
            self.clock_sec.set(":%02d" % t[5], DIM)
            self.date.set("Clock syncing...", DIM)
        else:
            self.clock_hm.set("%02d:%02d" % t[3:5], FG)
            self.clock_sec.set(":%02d" % t[5], DIM)
            self.date.set("%s, %s %d, %d" % (DAYS[t[6]], MONTHS[t[1] - 1], t[2], t[0]), DIM)
        if t[:3] != self.today:
            # midnight, or the clock has just been set: an icon may show the day
            self.today = t[:3]
            self.on_layout(self.ctx.layout())
        self.dirty = True

    def update_wifi(self, w):
        state = w["state"]
        dbm = w["dbm"]
        if state == "connected":
            bars = 4 if (dbm is None or dbm >= -55) else (3 if dbm >= -67 else (2 if dbm >= -78 else 1))
            label = w["ssid"] or "Wi-Fi"
            if len(label) > 13:
                label = label[:12] + "…"
            col = FG
        elif state in ("joining", "no address", "starting"):
            bars = 1
            label = "Wi-Fi…"
            col = WARN
        else:
            bars = 0
            label = "No Wi-Fi"
            col = MUTED

        key = (bars, label, col)
        if key == self._wifi_shown:
            return
        self._wifi_shown = key
        self.dirty = True

        fb = self.fb
        fb.rect(MARGIN, 18, 250, 44, BG_TOP)
        # 4 stepped signal bars
        bx = MARGIN
        base_y = 50
        for i in range(4):
            bh = 7 + i * 5
            bc = ACCENT if i < bars else 0x24334F
            fb.rrect(bx + i * 9, base_y - bh, 6, bh, 3, bc)
        fb.text(label, bx + 44, 24, col, 1, None, "mono")

    def update_gps(self, g):
        if g and g.get("fix"):
            sats = g.get("sats_used")
            txt = "GPS %d" % sats if sats else "GPS"
            col = GOOD
        elif g and g.get("state") in ("searching", "starting", "modem booting"):
            txt = "GPS"
            col = WARN
        else:
            txt = "GPS"
            col = MUTED

        key = (txt, col)
        if key == self._gps_shown:
            return
        self._gps_shown = key
        self.dirty = True

        fb = self.fb
        fb.rect(300, 18, 160, 44, BG_TOP)
        # Crisp GPS crosshair icon
        ix, iy = 326, 39
        fb.rrect(ix - 9, iy - 9, 18, 18, 9, col)
        fb.rrect(ix - 5, iy - 5, 10, 10, 5, BG_TOP)
        fb.rrect(ix - 2, iy - 2, 4, 4, 2, col)
        fb.text(txt, ix + 18, 24, col, 1, None, "mono")

    def update_battery(self, b):
        cap = b["capacity"]
        charging = (b["status"] == "Charging")
        key = (cap, charging)
        if key == self._bat_shown:
            return
        self._bat_shown = key
        self.dirty = True

        fb = self.fb
        fb.rect(W - MARGIN - 180, 18, 180, 44, BG_TOP)
        color = GOOD if (charging or (cap or 0) >= 35) else (WARN if (cap or 0) >= 15 else BAD)

        # Authentic phone battery icon on the far right
        bw, bh = 54, 26
        bx = W - MARGIN - bw - 6
        by = 26
        # Outline + terminal nub
        fb.rrect(bx, by, bw, bh, 7, DIM)
        fb.rrect(bx + 2, by + 2, bw - 4, bh - 4, 5, BG_TOP)
        fb.rrect(bx + bw + 2, by + 8, 4, 10, 2, DIM)
        # Proportional inner fill
        if cap is not None:
            fill_max = bw - 8
            fw = max(4, int(fill_max * min(100, max(0, cap)) / 100)) if cap > 0 else 0
            if fw:
                fb.rrect(bx + 4, by + 4, fw, bh - 8, 3, color)
            pct = ("%d%%+" % cap) if charging else ("%d%%" % cap)
        else:
            pct = "--%"
        tw, _ = fb.measure(pct, "mono")
        fb.text(pct, bx - tw - 12, 24, FG if cap is not None else DIM, 1, None, "mono")

    def on_tap(self, x, y):
        if x is None or y is None:
            return
        cx, cy, cw, ch = self.cue_rect
        if y < 80 or (cx <= x <= cx + cw and cy - 12 <= y <= cy + ch + 12):
            self.ctx.open("shade")
            return
        if ui.DOCK_Y <= y < ui.DOCK_Y + ui.DOCK_H and MARGIN <= x < W - MARGIN:
            name = self.dock[(x - MARGIN) * 4 // (W - 2 * MARGIN)]
            self.ctx.open(name or "launcher")   # an empty slot: where it is filled
