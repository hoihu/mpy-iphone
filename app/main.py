# mpy-iphone multi-screen UI:
#   Page 0 (left):  Rear True Tone LED & DRV2604 Haptics
#   Page 1 (home):  Phone-style status bar, Retina clock, MicroPython emblem, dock
#   Page 2:         Interactive 3-mode fbdev graphics demo
#   Page 3:         CS35L19 speaker sound synthesizer
#   Page 4:         Arcade: three games (games.py)
#   Page 5:         Fractals: an explorer computed in @micropython.viper (fractals.py)
#   Page 6 (right): Camera: viewfinder and photos, rear and front (camera_page.py)
# Swipe down from any page to pull down the detailed Battery / Wi-Fi / GPS / System shade.
# Swipe left/right to slide between pages; Home toggles display; hold Power 2s to power off.
import os
import select
import sys
import time

import als
import camera_page
import demo
import fbdev
import games
import flashlight
import fractals
import gps
import hw
import recorder
import sound_demo
import sysinfo

W, H = 750, 1334
MARGIN = 32
BG_TOP = 0x050914
BG_MID = 0x0A1326
BG_BOT = 0x0D1930
CARD = 0x121B2E
CARD_HI = 0x243454
LINE = 0x1E2A42
FG = 0xF2F6FC
DIM = 0x7D8DA8
MUTED = 0x4A5A78
ACCENT = 0x4FB3FF
GOOD = 0x3DDC84
WARN = 0xFFB020
BAD = 0xFF5A5F

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class Label:
    """Anti-aliased text field inside a solid-background rectangle."""

    def __init__(self, fb, x, y, w, h, font, bg, align="left"):
        self.fb, self.x, self.y, self.w, self.h = fb, x, y, w, h
        self.font, self.bg, self.align = font, bg, align
        self.shown = None

    def set(self, text, color=FG):
        text = str(text)
        if (text, color) == self.shown:
            return
        self.shown = (text, color)
        if self.bg is not None:
            self.fb.rect(self.x, self.y, self.w, self.h, self.bg)
        if not text:
            return
        tw, th = self.fb.measure(text, self.font)
        if self.align == "center":
            tx = self.x + (self.w - tw) // 2
        elif self.align == "right":
            tx = self.x + self.w - tw
        else:
            tx = self.x
        ty = self.y + (self.h - th) // 2
        self.fb.text(text, tx, ty, color, 1, None, self.font)


class PillBar:
    """Rounded horizontal progress bar, 0..1."""

    def __init__(self, fb, x, y, w, h, bg=CARD):
        self.fb, self.x, self.y, self.w, self.h, self.bg = fb, x, y, w, h, bg
        self.shown = None

    def set(self, frac, color):
        filled = 0 if frac is None else int(self.w * min(1.0, max(0.0, frac)))
        if (filled, color) == self.shown:
            return
        self.shown = (filled, color)
        r = self.h // 2
        self.fb.rect(self.x, self.y, self.w, self.h, self.bg)
        self.fb.rrect(self.x, self.y, self.w, self.h, r, LINE)
        if filled >= self.h:
            self.fb.rrect(self.x, self.y, filled, self.h, r, color)
        elif filled > 0:
            self.fb.rrect(self.x, self.y, self.h, self.h, r, color)


def rcard(fb, y, h, title, accent=ACCENT):
    x = MARGIN
    w = W - 2 * MARGIN
    fb.rrect(x, y, w, h, 24, CARD_HI)
    fb.rrect(x + 1, y + 1, w - 2, h - 2, 23, CARD)
    fb.rrect(x + 22, y + 24, 6, 22, 3, accent)
    fb.text(title, x + 38, y + 18, DIM, 1, None, "sans")
    return x + 24, y + 60, w - 48


def fmt_uptime(s):
    if s is None:
        return "n/a"
    s = int(s)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return ("%dd %02d:%02d" % (d, h, m)) if d else ("%02d:%02d:%02d" % (h, m, s))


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


class HomeScreen:
    """Clean, modern phone home screen with compact status bar, Retina clock,
    MicroPython centerpiece emblem, and quick-launch dock."""

    def __init__(self, fb):
        self.fb = fb
        self._wifi_shown = None
        self._gps_shown = None
        self._bat_shown = None
        self._build()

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

        # Bottom frosted dock (4 tappable shortcuts: Torch, Details, Demo, Arcade)
        dock_x, dock_y, dock_w, dock_h = MARGIN, 1088, W - 2 * MARGIN, 118
        fb.rrect(dock_x, dock_y, dock_w, dock_h, 34, CARD_HI)
        fb.rrect(dock_x + 1, dock_y + 1, dock_w - 2, dock_h - 2, 33, CARD)

        btn_gap = 18
        btn_w = (dock_w - 5 * btn_gap) // 4
        btn_h = dock_h - 28
        btn_y = dock_y + 14
        items = (
            ("Torch", WARN, "torch"),
            ("Details", ACCENT, "shade"),
            ("Demo", GOOD, "demo"),
            ("Arcade", 0xFF2B8A, "arcade"),
        )
        self.dock_btns = []
        for idx, (label, col, action) in enumerate(items):
            bx = dock_x + btn_gap + idx * (btn_w + btn_gap)
            fb.rrect(bx, btn_y, btn_w, btn_h, 24, 0x18253E)
            # Small glowing indicator dot above label
            fb.rrect(bx + (btn_w - 28) // 2, btn_y + 16, 28, 6, 3, col)
            lw, _ = fb.measure(label, "sans")
            fb.text(label, bx + (btn_w - lw) // 2, btn_y + 38, FG, 1, None, "sans")
            self.dock_btns.append((bx, btn_y, btn_w, btn_h, action))

    def clock_tick(self):
        t = time.localtime()
        if t[0] < 2025:
            self.clock_hm.set("%02d:%02d" % t[3:5], DIM)
            self.clock_sec.set(":%02d" % t[5], DIM)
            self.date.set("Clock syncing...", DIM)
        else:
            self.clock_hm.set("%02d:%02d" % t[3:5], FG)
            self.clock_sec.set(":%02d" % t[5], DIM)
            self.date.set("%s, %s %d, %d" % (DAYS[t[6]], MONTHS[t[1] - 1], t[2], t[0]), DIM)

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
            return None
        if y < 80:
            return "shade"
        cx, cy, cw, ch = self.cue_rect
        if cx <= x <= cx + cw and cy - 12 <= y <= cy + ch + 12:
            return "shade"
        for bx, by, bw, bh, action in self.dock_btns:
            if bx <= x <= bx + bw and by <= y <= by + bh:
                return action
        return None


class StatusShade:
    """Pull-down telemetry shade showing full Battery, Wi-Fi, GPS, and System details."""

    def __init__(self, fb):
        self.fb = fb
        self._build()

    def _build(self):
        fb = self.fb
        fb.gradient(0, 0, W, H, 0x070D1C, 0x0E1B33)
        fb.rect(0, 0, W, 3, ACCENT)

        # Header
        fb.text("System Details", MARGIN, 28, FG, 1, None, "sans_lg")
        self.shade_clock = Label(fb, W - MARGIN - 160, 32, 160, 40, "mono", 0x070D1C, "right")

        # Card 1: BATTERY
        cx, cy, cw = rcard(fb, 108, 200, "BATTERY", GOOD)
        self.bat_main = Label(fb, cx, cy, cw // 2, 52, "sans_lg", CARD, "left")
        self.bat_status = Label(fb, cx + cw // 2, cy + 8, cw // 2, 38, "sans", CARD, "right")
        self.bat_bar = PillBar(fb, cx, cy + 62, cw, 16)
        self.bat_detail = Label(fb, cx, cy + 92, cw, 34, "mono", CARD, "left")

        # Card 2: WI-FI
        cx, cy, cw = rcard(fb, 328, 214, "WI-FI", ACCENT)
        self.wifi_ssid = Label(fb, cx, cy, cw - 170, 52, "sans_lg", CARD, "left")
        self.wifi_state = Label(fb, cx + cw - 170, cy + 8, 170, 38, "sans", CARD, "right")
        self.wifi_bar = PillBar(fb, cx, cy + 64, cw, 14)
        self.wifi_detail = Label(fb, cx, cy + 96, cw, 34, "mono", CARD, "left")

        # Card 3: GPS
        cx, cy, cw = rcard(fb, 562, 214, "GPS", WARN)
        self.gps_state = Label(fb, cx, cy, cw - 160, 52, "sans_lg", CARD, "left")
        self.gps_age = Label(fb, cx + cw - 160, cy + 8, 160, 38, "mono", CARD, "right")
        self.gps_pos = Label(fb, cx, cy + 62, cw, 36, "mono", CARD, "left")
        self.gps_detail = Label(fb, cx, cy + 104, cw, 34, "mono", CARD, "left")

        # Card 4: SYSTEM & SENSORS
        cx, cy, cw = rcard(fb, 796, 224, "SYSTEM & SENSORS", 0xA78BFA)
        self.sys_up = Label(fb, cx, cy, cw, 34, "mono", CARD, "left")
        self.sys_mem = Label(fb, cx, cy + 38, cw, 34, "mono", CARD, "left")
        self.sys_disk = Label(fb, cx, cy + 76, cw, 34, "mono", CARD, "left")
        self.sys_app = Label(fb, cx, cy + 114, cw, 34, "mono", CARD, "left")

        # Bottom swipe-up grabber + hint
        hint = "^  Swipe up to close"
        hw_px, _ = fb.measure(hint, "mono")
        fb.text(hint, (W - hw_px) // 2, H - 96, DIM, 1, None, "mono")
        fb.rrect((W - 104) // 2, H - 36, 104, 8, 4, 0x3A5078)
        # Subtle bottom accent border when sliding
        fb.rect(0, H - 3, W, 3, CARD_HI)

    def clock_tick(self):
        t = time.localtime()
        self.shade_clock.set("%02d:%02d:%02d" % t[3:6], DIM)

    def battery(self, b):
        cap = b["capacity"]
        color = GOOD if (cap or 0) >= 35 else (WARN if (cap or 0) >= 15 else BAD)
        if cap is None:
            self.bat_main.set("n/a", DIM)
            self.bat_status.set("", DIM)
            self.bat_bar.set(None, LINE)
        else:
            self.bat_main.set("%d%%" % cap, FG)
            st = b["status"] or ""
            self.bat_status.set(st, GOOD if st == "Charging" else DIM)
            self.bat_bar.set(cap / 100, color)
        parts = []
        if b["volts"] is not None:
            parts.append("%.2fV" % b["volts"])
        if b["milliamps"] is not None:
            parts.append("%+.0fmA" % b["milliamps"])
        if b["celsius"] is not None:
            parts.append("%.1fC" % b["celsius"])
        self.bat_detail.set("   ".join(parts), DIM)

    def wifi(self, w):
        state = w["state"]
        labels = {"nodev": ("No Wi-Fi", BAD), "noconfig": ("Not set", WARN),
                  "joining": ("Joining...", WARN), "starting": ("Starting", DIM),
                  "connected": ("Connected", GOOD), "no address": ("DHCP...", WARN)}
        text, color = labels.get(state, (state, WARN))
        self.wifi_state.set(text, color)
        self.wifi_ssid.set(w["ssid"] or (text if state != "connected" else "Wi-Fi"), FG if w["ssid"] else DIM)
        dbm = w["dbm"]
        if dbm is None:
            self.wifi_bar.set(None, LINE)
        else:
            q = (dbm + 90) / 50
            self.wifi_bar.set(q, GOOD if q > 0.5 else (WARN if q > 0.2 else BAD))
        parts = [p for p in (w["ip"], ("%d dBm" % dbm) if dbm is not None else None, w["bitrate"]) if p]
        self.wifi_detail.set("  ".join(parts), DIM)

    def gps(self, g, now):
        if g is None:
            self.gps_state.set("No daemon", DIM)
            self.gps_pos.set("", DIM)
            self.gps_detail.set("", DIM)
            self.gps_age.set("", DIM)
            return
        state = g.get("state") or "?"
        if g.get("fix") and g.get("lat") is not None:
            self.gps_state.set("Fix (%s sats)" % (g.get("sats_used") or "?"), GOOD)
            lat, lon = g["lat"], g["lon"]
            self.gps_pos.set("%.5f %s   %.5f %s" % (abs(lat), "N" if lat >= 0 else "S",
                                                    abs(lon), "E" if lon >= 0 else "W"), FG)
        else:
            color = WARN if state in ("searching", "starting", "modem booting") else (DIM if state in ("off", "no ticket", "no modem") else BAD)
            self.gps_state.set((state[0].upper() + state[1:]) if state else "?", color)
            self.gps_pos.set("Waiting for satellites...", DIM)
        parts = []
        if g.get("sats_seen") is not None:
            parts.append("%d in view" % g["sats_seen"])
        if g.get("acc") is not None:
            parts.append("+/-%dm" % g["acc"])
        if g.get("alt") is not None:
            parts.append("%dm alt" % g["alt"])
        self.gps_detail.set("   ".join(parts), DIM)
        upd = g.get("updated")
        self.gps_age.set(("%ds ago" % max(0, int(now - upd))) if upd else "", DIM)

    def system(self, s, st, lux, frame_ms):
        self.sys_up.set("up   %s   load %s" % (fmt_uptime(s["uptime"]), s["load"] or "n/a"), FG)
        if s["mem_free_mb"] is not None:
            self.sys_mem.set("ram  %d / %d MB free" % (s["mem_free_mb"], s["mem_total_mb"] or 0), FG)
        if st and st.get("mounted") and st.get("free_gb") is not None:
            self.sys_disk.set("disk %.1f / %.1f GB free" % (st["free_gb"], st["total_gb"]), GOOD)
        else:
            self.sys_disk.set("disk /data not mounted", DIM)
        if lux is not None:
            self.sys_app.set("als  %.1f lux   ui %d ms" % (lux, frame_ms), ACCENT)
        else:
            self.sys_app.set("ui   %d ms" % frame_ms, DIM)


def power_off(fb, light):
    print("power button held 2s: powering off")
    if light:
        light.on()
    fb.gradient(0, 0, W, H, BG_TOP, BG_BOT)
    tw, th = fb.measure("Powering off...", "sans_lg")
    fb.text("Powering off...", (W - tw) // 2, (H - th) // 2, WARN, 1, None, "sans_lg")
    fb.show(True)
    os.system("sync; umount /data 2>/dev/null; poweroff -f")


def gps_tracking(enable):
    """Ask gpsd.py to start/stop GPS tracking (it picks the command up within 2 s)."""
    try:
        gps._write_cmd("start" if enable else "stop")
    except OSError:
        pass


# Asleep (Home), the phone suspends to idle once it has been dark for
# SUSPEND_AFTER_MS: the kernel stops the touch controller, Wi-Fi, storage and
# the CPUs' work, and Home or Power wakes it. /run/sleep-mode overrides when:
#   auto    (default) only on battery, so a tethered phone stays reachable
#   always  also on the charger / USB host
#   never   display off only (SSH keeps working)
SUSPEND_AFTER_MS = 3000

# phone-sleep does the suspend, and around it switches off what the kernel
# leaves running through a sleep: the modem (GPS is back some seconds after
# the wake-up and starts its search from scratch) and the display panel. It
# restarts the touch controller, so the touchscreen has to be found again.
PHONE_SLEEP = "/usr/libexec/phone-sleep"


def may_suspend():
    mode = sysinfo.read("/run/sleep-mode", "auto")
    if mode == "never" or recorder.running():
        return False  # a background recording keeps the phone awake
    return mode == "always" or sysinfo.battery()["charger"] is not True


def suspend():
    """Suspend to idle; returns True after a wake-up, False if it didn't sleep."""
    try:
        os.stat(PHONE_SLEEP)
    except OSError:
        # a system image from before phone-sleep: the kernel's suspend alone
        os.system("sync")
        try:
            with open("/sys/power/state", "w") as f:
                f.write("freeze")
        except OSError as e:
            print("suspend failed:", e)
            return False
        return True
    if os.system(PHONE_SLEEP) != 0:
        print("suspend failed")
        return False
    return True


def draw_dots(fb, page, total):
    """Modern iOS-style pill page indicator at the bottom of the screen."""
    y = H - 38
    pill_w, dot_w, gap = 36, 10, 14
    total_w = (total - 1) * dot_w + pill_w + (total - 1) * gap
    x = (W - total_w) // 2
    for i in range(total):
        if i == page:
            fb.rrect(x, y, pill_w, 10, 5, ACCENT)
            x += pill_w + gap
        else:
            fb.rrect(x, y, dot_w, 10, 5, CARD_HI)
            x += dot_w + gap


def composite_pages(fb, bufs, offset_x, active_page):
    """Composite adjacent off-screen page buffers side by side at offset_x."""
    fb.fill(BG_TOP)
    for i, b in enumerate(bufs):
        x = offset_x + i * W
        if -W < x < W:
            fb.blit(b, x, 0)
            if i > 0 and 0 < x < W:
                fb.rect(x - 1, 0, 2, H, CARD_HI)
    draw_dots(fb, active_page, len(bufs))
    fb.show()


def composite_shade(fb, base_buf, shade_buf, shade_y, page, num_pages, show_dots=True):
    """Composite the pull-down shade at vertical reveal height shade_y (0..H)."""
    if shade_y <= 0:
        fb.blit(base_buf, 0, 0)
        if show_dots:
            draw_dots(fb, page, num_pages)
    elif shade_y >= H:
        fb.blit(shade_buf, 0, 0)
    else:
        fb.blit(base_buf, 0, 0)
        if show_dots:
            draw_dots(fb, page, num_pages)
        fb.blit(shade_buf, 0, shade_y - H)
        fb.rect(0, shade_y, W, 3, ACCENT)
    fb.show()


def animate_to_page(fb, bufs, start_x, target_page):
    """Smooth ease-out cubic slide from start_x to -target_page * W."""
    end_x = -target_page * W
    dist = end_x - start_x
    if abs(dist) < 2:
        composite_pages(fb, bufs, end_x, target_page)
        return
    steps = 12
    for i in range(1, steps + 1):
        t0 = time.ticks_ms()
        u = i / steps
        ease = 1.0 - (1.0 - u) * (1.0 - u) * (1.0 - u)
        cur = int(start_x + dist * ease)
        composite_pages(fb, bufs, cur, target_page)
        dt = time.ticks_diff(time.ticks_ms(), t0)
        if dt < 15:
            time.sleep_ms(15 - dt)


def animate_shade(fb, base_buf, shade_buf, start_y, target_y, page, num_pages, show_dots=True):
    """Smooth ease-out cubic vertical slide for the pull-down status shade."""
    dist = target_y - start_y
    if abs(dist) < 2:
        composite_shade(fb, base_buf, shade_buf, target_y, page, num_pages, show_dots)
        return
    steps = 12
    for i in range(1, steps + 1):
        t0 = time.ticks_ms()
        u = i / steps
        ease = 1.0 - (1.0 - u) * (1.0 - u) * (1.0 - u)
        cur = int(start_y + dist * ease)
        composite_shade(fb, base_buf, shade_buf, cur, page, num_pages, show_dots)
        dt = time.ticks_diff(time.ticks_ms(), t0)
        if dt < 15:
            time.sleep_ms(15 - dt)


def main():
    sim_out = os.getenv("MPY_SIM")
    fb = hw.open_screen(sim=bool(sim_out))
    light = hw.Backlight(level=0.4) if not sim_out else None

    buf0 = fbdev.FB(None, W, H)   # Page 0 (left): Rear LED & Haptics
    buf1 = fbdev.FB(None, W, H)   # Page 1 (home): MicroPython Home Screen
    buf2 = fbdev.FB(None, W, H)   # Page 2: Graphics Demo
    buf3 = fbdev.FB(None, W, H)   # Page 3: Sound Synth
    buf4 = fbdev.FB(None, W, H)   # Page 4: Arcade
    buf5 = fbdev.FB(None, W, H)   # Page 5: Fractals
    buf6 = fbdev.FB(None, W, H)   # Page 6: Camera
    buf_shade = fbdev.FB(None, W, H)  # Pull-down Status Shade
    bufs = (buf0, buf1, buf2, buf3, buf4, buf5, buf6)

    torch = flashlight.FlashlightScreen(buf0, light)
    torch.draw_chrome()
    home = HomeScreen(buf1)
    shade = StatusShade(buf_shade)
    gfx = demo.DemoScreen(buf2)
    gfx.draw_chrome()
    gfx.tick()
    snd = sound_demo.SoundScreen(buf3)
    snd.draw_chrome()
    arcade = games.ArcadeScreen(buf4)
    arcade.screen = fb
    arcade.tick()
    game_due = time.ticks_ms()   # next game frame (the arcade runs at 60 fps)
    vip = fractals.FractalScreen(buf5)
    vip.draw_chrome()
    vip.tick()
    cam = camera_page.CameraScreen(buf6)
    cam.draw_chrome()

    page = 1  # default home screen
    num_pages = len(bufs)
    drag_offset = None
    shade_open = False
    shade_drag_y = None

    touch = None
    buttons = hw.Buttons.find() if not sim_out else None
    poller = select.poll()
    if buttons:
        poller.register(buttons.f, select.POLLIN)
        print("buttons", buttons.path)
    print("screen %dx%d %dbpp" % (fb.width, fb.height, fb.bpp))

    last = {"bat": -1e9, "wifi": -1e9, "sys": -1e9, "gps": -1e9}
    # A previous run may have gone to sleep (GPS stopped) and been restarted.
    if not sim_out and (sysinfo.gps() or {}).get("state") == "off":
        gps_tracking(True)
    frame_ms = 0
    frames = 0
    dark_since = None  # ticks_ms when the display went off; None once suspend was tried
    # True while the screen shows the current page's buffer as it is. The
    # pages that can stand still (LED, sound, arcade) are then neither copied
    # to the screen again nor woken up for: a frame nobody needs costs power.
    fresh = False

    def wake():
        light.on()
        gps_tracking(True)
        last.update(bat=-1e9, wifi=-1e9, sys=-1e9, gps=-1e9)

    def update_status(now, force_sys=False):
        home.clock_tick()
        shade.clock_tick()
        if now - last["bat"] >= 10:
            last["bat"] = now
            b = sysinfo.battery()
            home.update_battery(b)
            shade.battery(b)
        if now - last["wifi"] >= 3:
            last["wifi"] = now
            w = sysinfo.wifi(now)
            home.update_wifi(w)
            shade.wifi(w)
        if now - last["gps"] >= 2:
            last["gps"] = now
            g = sysinfo.gps()
            home.update_gps(g)
            shade.gps(g, now)
        if force_sys or (shade_open and now - last["sys"] >= 3) or (now - last["sys"] >= 15):
            last["sys"] = now
            shade.system(sysinfo.system(), sysinfo.storage(), als.lux(), frame_ms)

    def drop_touch():
        # The touchscreen went away (its driver restarts around a sleep):
        # let go of it; the loop below finds the new one.
        try:
            poller.unregister(touch.f)
        except (OSError, KeyError, ValueError):
            pass
        try:
            touch.f.close()
        except OSError:
            pass
        last["touch"] = -1e9

    while True:
        now = time.time()
        # The camera runs only while its page is in front and lit.
        if cam.active and (page != 6 or shade_open or (light is not None and not light.is_on)):
            cam.leave()
        if touch is None and not sim_out and now - last.get("touch", -1e9) >= 0.5:
            last["touch"] = now
            touch = hw.Touch.find()
            if touch:
                poller.register(touch.f, select.POLLIN)
                print("touch", touch.path)
        if light is None or light.is_on:
            t0 = time.ticks_ms()
            shown, fresh = fresh, False
            if shade_drag_y is not None:
                composite_shade(fb, bufs[page], buf_shade, shade_drag_y, page, num_pages, not (page == 0 and torch.on))
                frame_ms = time.ticks_diff(time.ticks_ms(), t0)
                timeout = 12
            elif shade_open:
                update_status(now)
                fb.blit(buf_shade, 0, 0)
                fb.show()
                frame_ms = time.ticks_diff(time.ticks_ms(), t0)
                timeout = 1000 - int((time.time_ns() // 1000000) % 1000)
            elif drag_offset is not None:
                composite_pages(fb, bufs, drag_offset, page)
                frame_ms = time.ticks_diff(time.ticks_ms(), t0)
                timeout = 12
            elif page == 0:
                if torch.tick() or not shown:
                    fb.blit(buf0, 0, 0)
                    if not torch.on:
                        draw_dots(fb, page, num_pages)
                    fb.show()
                    frame_ms = time.ticks_diff(time.ticks_ms(), t0)
                fresh = True
                timeout = torch.wait_ms()
            elif page == 1:
                update_status(now)
                fb.blit(buf1, 0, 0)
                draw_dots(fb, page, num_pages)
                fb.show()
                frame_ms = time.ticks_diff(time.ticks_ms(), t0)
                timeout = 1000 - int((time.time_ns() // 1000000) % 1000)
            elif page == 2:
                gfx.tick()
                fb.blit(buf2, 0, 0)
                draw_dots(fb, page, num_pages)
                fb.show()
                frame_ms = time.ticks_diff(time.ticks_ms(), t0)
                timeout = max(5, 33 - frame_ms)
            elif page == 3:
                if snd.tick() or not shown:
                    fb.blit(buf3, 0, 0)
                    draw_dots(fb, page, num_pages)
                    fb.show()
                    frame_ms = time.ticks_diff(time.ticks_ms(), t0)
                    timeout = max(5, 40 - frame_ms)
                else:
                    timeout = 1000 if snd.idle else 100
                fresh = True
            elif page == 5:
                if vip.tick() or not shown:
                    fb.blit(buf5, 0, 0)
                    draw_dots(fb, page, num_pages)
                    fb.show()
                    frame_ms = time.ticks_diff(time.ticks_ms(), t0)
                fresh = True
                # a picture in motion or still sharpening: the next frame at
                # once (60 a second at most); a finished one waits for a finger
                timeout = vip.wait_ms()
                if timeout <= 1:
                    timeout = max(1, 16 - time.ticks_diff(time.ticks_ms(), t0))
            elif page == 6:
                if cam.tick() or not shown:
                    fb.blit(buf6, 0, 0)
                    draw_dots(fb, page, num_pages)
                    fb.show()
                    frame_ms = time.ticks_diff(time.ticks_ms(), t0)
                fresh = True
                timeout = cam.wait_ms()
            elif arcade.active and time.ticks_diff(game_due, t0) > 0:
                # woken early by a touch: take the input, keep the frame rate
                timeout = time.ticks_diff(game_due, t0)
                fresh = shown
            else:
                if arcade.tick() or not shown:
                    arcade.present(fb)
                    if not arcade.capturing:
                        draw_dots(fb, page, num_pages)
                    fb.show()
                    frame_ms = time.ticks_diff(time.ticks_ms(), t0)
                fresh = True
                every = arcade.interval()
                if every is None:
                    timeout = 1000  # a still screen: wait for a touch
                else:
                    game_due = time.ticks_add(t0, every)
                    timeout = max(1, time.ticks_diff(game_due, time.ticks_ms()))
        else:
            timeout = -1

        frames += 1
        if sim_out:
            if frames >= 3:
                if os.getenv("MPY_SIM_SHADE"):
                    update_status(now, force_sys=True)
                    fb.blit(buf_shade, 0, 0)
                    fb.show()
                fb.save_ppm(sim_out)
                print("saved", sim_out)
                return
            continue

        if buttons and hw.KEY_POWER in buttons.pressed:
            held = time.ticks_diff(time.ticks_ms(), buttons.pressed[hw.KEY_POWER])
            if held >= 2000:
                torch.shutdown()
                power_off(fb, light)
                return
            rem = 2000 - held
            timeout = rem if timeout < 0 else min(timeout, rem)

        if dark_since is not None and timeout < 0:
            timeout = SUSPEND_AFTER_MS
        if touch is None and (light is None or light.is_on):
            timeout = 500 if timeout < 0 else min(timeout, 500)  # look for it again soon
        if touch or buttons:
            for obj, _ in poller.poll(timeout):
                fresh = False  # input: it may have drawn, or changed what is shown
                if touch and obj == touch.f:
                    try:
                        gestures = touch.read()
                    except OSError:
                        drop_touch()
                        touch = None
                        continue
                    # The fractal follows the fingers on its picture itself:
                    # a touch that began there is no swipe and pulls no shade.
                    # Nor is a pinch on the camera's viewfinder.
                    owned = False
                    if (not shade_open and shade_drag_y is None and drag_offset is None
                            and (light is None or light.is_on)):
                        if page == 5:
                            owned = vip.set_touch(touch.points)
                        elif page == 6:
                            owned = cam.set_touch(touch.points)
                    for g in gestures:
                        if light is not None and not light.is_on:
                            continue
                        kind = g[0]
                        if owned:
                            if kind == "tap" and page == 5:
                                vip.on_tap(g[1], g[2])
                            continue
                        if page == 4 and arcade.capturing and not shade_open:
                            # a game owns the screen: no swipes, taps go to it
                            if kind == "tap":
                                arcade.on_tap(g[1], g[2])
                            continue
                        if kind == "vdrag":
                            dy = g[1]
                            if shade_drag_y is None:
                                update_status(time.time(), force_sys=True)
                            if shade_open:
                                shade_drag_y = min(H, max(0, H + dy))
                            else:
                                shade_drag_y = min(H, max(0, dy))
                            composite_shade(fb, bufs[page], buf_shade, shade_drag_y, page, num_pages, not (page == 0 and torch.on))
                        elif kind == "vdrag_end":
                            dy = g[1]
                            cur = shade_drag_y if shade_drag_y is not None else (H if shade_open else 0)
                            shade_drag_y = None
                            if shade_open:
                                want_open = not (dy <= -120)
                            else:
                                want_open = (dy >= 120)
                            if want_open:
                                update_status(time.time(), force_sys=True)
                            animate_shade(fb, bufs[page], buf_shade, cur, H if want_open else 0, page, num_pages, not (page == 0 and torch.on))
                            shade_open = want_open
                        elif shade_open:
                            if kind == "tap":
                                _, y = g[1], g[2]
                                if y is not None and y >= H - 140:
                                    animate_shade(fb, bufs[page], buf_shade, H, 0, page, num_pages, not (page == 0 and torch.on))
                                    shade_open = False
                        elif kind == "drag":
                            if drag_offset is None:
                                if page == 0:
                                    torch.leave()
                                    update_status(time.time())
                                elif page == 1:
                                    gfx.tick()
                                elif page == 2:
                                    update_status(time.time())
                                elif page == 3:
                                    arcade.tick()
                                elif page == 4:
                                    vip.tick()
                                elif page == 5:
                                    arcade.tick()
                                elif page == 6:
                                    vip.tick()
                            dx = g[1]
                            raw = -page * W + dx
                            if raw > 0:
                                raw = raw // 3
                            elif raw < -(num_pages - 1) * W:
                                over = raw + (num_pages - 1) * W
                                raw = -(num_pages - 1) * W + over // 3
                            drag_offset = raw
                            composite_pages(fb, bufs, drag_offset, page)
                        elif kind == "drag_end":
                            dx = g[1]
                            cur = drag_offset if drag_offset is not None else (-page * W + dx)
                            drag_offset = None
                            target = page
                            if dx <= -150 and page + 1 < num_pages:
                                target = page + 1
                            elif dx >= 150 and page - 1 >= 0:
                                target = page - 1
                            if target != 0:
                                torch.leave()
                            animate_to_page(fb, bufs, cur, target)
                            if page == 3 and target != 3:
                                snd.close()
                            if page == 4 and target != 4:
                                arcade.leave()
                            if page == 5 and target != 5:
                                vip.leave()
                            page = target
                        elif kind == "tap":
                            x, y = g[1], g[2]
                            if page == 0:
                                torch.on_tap(x, y)
                                fb.blit(buf0, 0, 0)
                                if not torch.on:
                                    draw_dots(fb, page, num_pages)
                                fb.show()
                            elif page == 1:
                                act = home.on_tap(x, y)
                                if act == "shade":
                                    update_status(time.time(), force_sys=True)
                                    animate_shade(fb, bufs[page], buf_shade, 0, H, page, num_pages)
                                    shade_open = True
                                elif act == "torch":
                                    animate_to_page(fb, bufs, -page * W, 0)
                                    page = 0
                                elif act == "demo":
                                    gfx.tick()
                                    animate_to_page(fb, bufs, -page * W, 2)
                                    page = 2
                                elif act == "arcade":
                                    arcade.tick()
                                    animate_to_page(fb, bufs, -page * W, 4)
                                    page = 4
                            elif page == 2:
                                gfx.on_tap(x, y)
                            elif page == 3:
                                snd.on_tap(x, y)
                                fb.blit(buf3, 0, 0)
                                draw_dots(fb, page, num_pages)
                                fb.show()
                            elif page == 4:
                                arcade.on_tap(x, y)
                            elif page == 5:
                                vip.on_tap(x, y)
                            elif page == 6:
                                cam.on_tap(x, y)
                    if page == 4:
                        arcade.set_touch(touch.down, touch.x, touch.y)
                        arcade.poke()
                elif buttons and obj == buttons.f:
                    for code, val in buttons.read(time.ticks_ms()):
                        name = hw.KEY_NAMES.get(code, str(code))
                        print("button", name, "down" if val else "up")
                        if code == hw.KEY_HOMEPAGE and val == 1 and light:
                            if shade_open:
                                animate_shade(fb, bufs[page], buf_shade, H, 0, page, num_pages, not (page == 0 and torch.on))
                                shade_open = False
                            elif light.is_on:
                                # Home = sleep/wake. Asleep, nothing but the
                                # rear LED (if lit) is left running: backlight
                                # off, GPS tracking stopped, speaker released,
                                # and the system suspends (see may_suspend).
                                torch.leave()
                                arcade.leave()
                                light.off()
                                gps_tracking(False)
                                snd.close()
                                dark_since = time.ticks_ms()
                            else:
                                torch.leave()
                                dark_since = None
                                wake()
                        elif not shade_open and page == 0 and val == 1 and code in (hw.KEY_VOLUMEUP, hw.KEY_VOLUMEDOWN):
                            torch.adjust_brightness(0.1 if code == hw.KEY_VOLUMEUP else -0.1)
                        elif not shade_open and page == 2 and val == 1 and code in (hw.KEY_VOLUMEUP, hw.KEY_VOLUMEDOWN):
                            gfx.next_mode(1 if code == hw.KEY_VOLUMEUP else -1)
                        elif not shade_open and page == 5 and val == 1 and code in (hw.KEY_VOLUMEUP, hw.KEY_VOLUMEDOWN):
                            vip.next_mode(1 if code == hw.KEY_VOLUMEUP else -1)
                        elif not shade_open and page == 3 and val == 1 and code in (hw.KEY_VOLUMEUP, hw.KEY_VOLUMEDOWN):
                            snd.adjust_volume(0.05 if code == hw.KEY_VOLUMEUP else -0.05)
                        elif not shade_open and page == 4 and val == 1 and code in (hw.KEY_VOLUMEUP, hw.KEY_VOLUMEDOWN):
                            arcade.volume(0.1 if code == hw.KEY_VOLUMEUP else -0.1)
                        elif not shade_open and page == 6 and val == 1 and code in (hw.KEY_VOLUMEUP, hw.KEY_VOLUMEDOWN):
                            cam.shoot()
            if buttons and hw.KEY_POWER in buttons.pressed:
                if time.ticks_diff(time.ticks_ms(), buttons.pressed[hw.KEY_POWER]) >= 2000:
                    torch.shutdown()
                    power_off(fb, light)
                    return
            if (dark_since is not None and light and not light.is_on and not torch.on
                    and not (buttons and (hw.KEY_HOMEPAGE in buttons.pressed or hw.KEY_POWER in buttons.pressed))
                    and time.ticks_diff(time.ticks_ms(), dark_since) >= SUSPEND_AFTER_MS
                    and may_suspend()):
                print("suspending")
                if suspend():
                    print("woke up")
                    # The button that woke us only wakes: drop its event so
                    # Home doesn't put the phone straight back to sleep.
                    time.sleep_ms(100)
                    if buttons:
                        buttons.read(time.ticks_ms())
                    if touch:
                        drop_touch()
                        touch = None
                    dark_since = None
                    wake()
                else:
                    dark_since = None  # stay dark without suspending
        else:
            time.sleep_ms(max(timeout, 50) if timeout >= 0 else 1000)


main()
