# The status shade, pulled down from the top edge: battery, Wi-Fi, cellular, GPS and
# system details, each from its topic on the bus. The services behind them
# run while the shade is on the screen.
APP = {"title": "Status", "color": 0x3DDC84, "system": True}
ICON = """
tile 9C9DFF 3B2FC0
line 7 FFFFFF 17 53 33 53 43 26 57 76 67 53 83 53
"""

import time

import appkit
import services
import switches
from ui import (W, H, MARGIN, CARD, CARD_HI, LINE, FG, DIM, ACCENT, GOOD, WARN, BAD,
                Label, PillBar, Switch, card_state, rcard, text_center)

GAP = 10                    # between two cards
GEAR = (360, 22, 164, 48)   # the button to the settings


def fmt_uptime(s):
    if s is None:
        return "n/a"
    s = int(s)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return ("%dd %02d:%02d" % (d, h, m)) if d else ("%02d:%02d:%02d" % (h, m, s))


def cell_strength(c):
    """The signal for its bar: 0..1 (None without one) and the colour."""
    if c["radio"] != "online":
        return None, LINE
    if c["rsrp"] is not None:
        q = (c["rsrp"] + 120) / 40      # LTE: -120 dBm is the edge, -80 is good
    elif c["rssi"] is not None:
        q = (c["rssi"] + 110) / 50
    else:
        return None, LINE
    return q, GOOD if q > 0.5 else (WARN if q > 0.2 else BAD)


class Main(appkit.App):
    """Pull-down telemetry shade showing full Battery, Wi-Fi, Cellular, GPS, and System details."""

    def open(self):
        self.sw = {}            # name: Switch
        self.g = None           # the GPS state last heard
        self.lux = None
        self.frame_ms = 0
        self._build()
        self.subscribe("time", self.clock_tick)
        self.subscribe("battery", self.battery)
        self.subscribe("wifi", self.wifi)
        self.subscribe("cell", self.cell)
        self.subscribe("gps", self.gps)
        self.subscribe("system", self.system)
        self.subscribe("heat", self.heat)
        self.subscribe("storage", self.storage)
        self.subscribe("light", self.light)
        self.subscribe("ui", self.ui)

    def _build(self):
        fb = self.fb
        fb.gradient(0, 0, W, H, 0x070D1C, 0x0E1B33)
        fb.rect(0, 0, W, 3, ACCENT)

        # Header
        fb.text("System Details", MARGIN, 20, FG, 1, None, "sans_lg")
        fb.rrect(*GEAR, 24, CARD_HI)
        text_center(fb, "Settings", GEAR[1] + 6, FG, "sans", GEAR[0] + GEAR[2] // 2)
        self.shade_clock = Label(fb, W - MARGIN - 160, 26, 160, 40, "mono", 0x070D1C, "right")

        # Each card: title and state on one line, the main value with the
        # figures beside it, a bar, and lines of detail.
        y = 88
        cx, cy, cw = rcard(fb, y, 122, "BATTERY", GOOD)
        self.bat_status = card_state(fb, y)
        self.bat_main = Label(fb, cx, cy, 150, 48, "sans_lg", CARD, "left")
        self.bat_detail = Label(fb, cx + 150, cy + 8, cw - 150, 34, "mono", CARD, "right")
        self.bat_bar = PillBar(fb, cx, cy + 54, cw, 10)

        y += 122 + GAP
        cx, cy, cw = rcard(fb, y, 156, "WI-FI", ACCENT)
        self.wifi_state = card_state(fb, y, switch=True)
        self.sw["wifi"] = Switch(fb, y)
        self.wifi_ssid = Label(fb, cx, cy, cw, 48, "sans_lg", CARD, "left")
        self.wifi_bar = PillBar(fb, cx, cy + 54, cw, 10)
        self.wifi_detail = Label(fb, cx, cy + 70, cw, 32, "mono", CARD, "left")

        y += 156 + GAP
        cx, cy, cw = rcard(fb, y, 188, "CELLULAR", 0x2DD4BF)
        self.cell_state = card_state(fb, y, switch=True)
        self.sw["cell"] = Switch(fb, y)
        self.cell_net = Label(fb, cx, cy, cw, 48, "sans_lg", CARD, "left")
        self.cell_bar = PillBar(fb, cx, cy + 54, cw, 10)
        self.cell_signal = Label(fb, cx, cy + 70, cw, 32, "mono", CARD, "left")
        self.cell_detail = Label(fb, cx, cy + 102, cw, 32, "mono", CARD, "left")

        y += 188 + GAP
        cx, cy, cw = rcard(fb, y, 168, "GPS", WARN)
        self.gps_age = card_state(fb, y, "mono", switch=True)
        self.sw["gps"] = Switch(fb, y)
        self.gps_state = Label(fb, cx, cy, cw, 48, "sans_lg", CARD, "left")
        self.gps_pos = Label(fb, cx, cy + 52, cw, 32, "mono", CARD, "left")
        self.gps_detail = Label(fb, cx, cy + 84, cw, 32, "mono", CARD, "left")

        y += 168 + GAP
        cx, cy, cw = rcard(fb, y, 184, "SYSTEM & SENSORS", 0xA78BFA)
        self.sys_up = Label(fb, cx, cy, cw, 32, "mono", CARD, "left")
        self.sys_ram = self.sys_heat = ""
        self.sys_mem = Label(fb, cx, cy + 32, cw, 32, "mono", CARD, "left")
        self.sys_disk = Label(fb, cx, cy + 64, cw, 32, "mono", CARD, "left")
        self.sys_app = Label(fb, cx, cy + 96, cw, 32, "mono", CARD, "left")

        # Bottom swipe-up grabber + hint
        hint = "^  Swipe up to close"
        hw_px, _ = fb.measure(hint, "mono")
        fb.text(hint, (W - hw_px) // 2, H - 96, DIM, 1, None, "mono")
        fb.rrect((W - 104) // 2, H - 36, 104, 8, 4, 0x3A5078)
        # Subtle bottom accent border when sliding
        fb.rect(0, H - 3, W, 3, CARD_HI)

    def clock_tick(self, t):
        self.shade_clock.set("%02d:%02d:%02d" % t[3:6], DIM)
        self._gps_age()
        self.dirty = True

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
        self.dirty = True

    def wifi(self, w):
        state = w["state"]
        self.sw["wifi"].set(switches.on("wifi"))
        labels = {"off": ("Off", DIM), "nodev": ("No Wi-Fi", BAD), "noconfig": ("Not set", WARN),
                  "joining": ("Joining...", WARN), "starting": ("Starting", DIM),
                  "connected": ("Connected", GOOD), "no address": ("DHCP...", WARN)}
        text, color = labels.get(state, (state, WARN))
        self.wifi_state.set(text if state != "off" else "", color)
        self.wifi_ssid.set(w["ssid"] or (text if state != "connected" else "Wi-Fi"), FG if w["ssid"] else DIM)
        dbm = w["dbm"]
        if dbm is None:
            self.wifi_bar.set(None, LINE)
        else:
            q = (dbm + 90) / 50
            self.wifi_bar.set(q, GOOD if q > 0.5 else (WARN if q > 0.2 else BAD))
        parts = [p for p in (w["ip"], ("%d dBm" % dbm) if dbm is not None else None, w["bitrate"]) if p]
        self.wifi_detail.set("  ".join(parts), DIM)
        self.dirty = True

    def cell(self, c):
        self.dirty = True
        radio = c["radio"]
        want = switches.on("cell")
        self.sw["cell"].set(want)
        self.cell_bar.set(*cell_strength(c))
        if radio is None:
            text = {"on": "Reading...", "booting": "Starting", "off": "Modem off"}.get(c["modem"], "No modem")
            self.cell_net.set(text, DIM)
            for label in (self.cell_state, self.cell_signal, self.cell_detail):
                label.set("", DIM)
            return
        if radio == "online":
            reg = c["reg"] or "?"
            good = reg == "registered"
            self.cell_net.set(c["net"] or (reg[0].upper() + reg[1:]), FG if good else WARN)
            state = "Roaming" if c["roaming"] else "Connected" if good else "No service"
            self.cell_state.set(state, GOOD if state == "Connected" else WARN)
        else:
            self.cell_net.set("Turning on..." if want else "Radio off" if radio == "low power" else "Radio: " + radio, DIM)
            self.cell_state.set("", DIM)
        parts = []
        if c["tech"]:
            parts.append(c["tech"] + (" B%d" % c["band"] if c["band"] else ""))
        dbm = c["rsrp"] if c["rsrp"] is not None else c["rssi"]
        if dbm is not None:
            parts.append("%d dBm" % dbm)
        if c["rsrq"] is not None:
            parts.append("RSRQ %d" % c["rsrq"])
        if c["snr"] is not None:
            parts.append("SNR %.0f" % c["snr"])
        if not parts:
            parts.append("Modem calibrated" if c["calibrated"] else "Modem not calibrated")
        if c.get("error"):
            self.cell_signal.set(c["error"], BAD)
        else:
            self.cell_signal.set("  ".join(parts), FG if dbm is not None else DIM)
        parts = [c["sim"]]
        if c["cell"] is not None:
            parts.append("cell %d" % c["cell"])
        parts.append(c["data"] or "data off")
        self.cell_detail.set("  ".join(parts), DIM)

    def gps(self, g):
        self.g = g
        on = switches.on("gps")
        self.sw["gps"].set(on)
        self.dirty = True
        if g is None:
            self.gps_state.set("No daemon", DIM)
            self.gps_pos.set("", DIM)
            self.gps_detail.set("", DIM)
            self.gps_age.set("", DIM)
            return
        if not on:
            g = {"state": "off"}
        state = g.get("state") or "?"
        if g.get("fix") and g.get("lat") is not None:
            self.gps_state.set("Fix (%s sats)" % (g.get("sats_used") or "?"), GOOD)
            lat, lon = g["lat"], g["lon"]
            self.gps_pos.set("%.5f %s   %.5f %s" % (abs(lat), "N" if lat >= 0 else "S",
                                                    abs(lon), "E" if lon >= 0 else "W"), FG)
        else:
            color = WARN if state in ("searching", "starting", "modem booting") else (DIM if state in ("off", "no ticket", "no modem") else BAD)
            self.gps_state.set((state[0].upper() + state[1:]) if state else "?", color)
            self.gps_pos.set("Waiting for satellites..." if on else "", DIM)
        parts = []
        if g.get("sats_seen") is not None:
            parts.append("%d in view" % g["sats_seen"])
        if g.get("acc") is not None:
            parts.append("+/-%dm" % g["acc"])
        if g.get("alt") is not None:
            parts.append("%dm alt" % g["alt"])
        self.gps_detail.set("   ".join(parts), DIM)
        self._gps_age()

    def _gps_age(self):
        upd = self.g.get("updated") if self.g and self.sw["gps"].on else None
        self.gps_age.set(("%ds ago" % max(0, int(time.time() - upd))) if upd else "", DIM)

    def system(self, s):
        self.sys_up.set("up   %s   load %s" % (fmt_uptime(s["uptime"]), s["load"] or "n/a"), FG)
        if s["mem_free_mb"] is not None:
            self.sys_ram = "ram  %d / %d MB free" % (s["mem_free_mb"], s["mem_total_mb"] or 0)
        self.memory()

    def heat(self, h):
        t = h and h["chip"]
        self.sys_heat = "" if t is None else "   chip %dC%s" % (t, " slowed" if h["throttled"] else "")
        self.memory()

    def memory(self):
        self.sys_mem.set(self.sys_ram + self.sys_heat, WARN if "slowed" in self.sys_heat else FG)
        self.dirty = True

    def storage(self, st):
        if st and st.get("mounted") and st.get("free_gb") is not None:
            self.sys_disk.set("disk %.1f / %.1f GB free" % (st["free_gb"], st["total_gb"]), GOOD)
        else:
            self.sys_disk.set("disk /data not mounted", DIM)
        self.dirty = True

    def light(self, lux):
        self.lux = lux
        self._app_line()

    def ui(self, u):
        self.frame_ms = u["frame_ms"]
        self._app_line()

    def _app_line(self):
        if self.lux is not None:
            self.sys_app.set("als  %.1f lux   ui %d ms" % (self.lux, self.frame_ms), ACCENT)
        else:
            self.sys_app.set("ui   %d ms" % self.frame_ms, DIM)
        self.dirty = True

    def flip(self, name):
        want = not self.sw[name].on
        switches.set(name, want)
        self.sw[name].set(want)
        self.dirty = True
        services.poke(name)

    def on_tap(self, x, y):
        if x is None or y is None:
            return
        if y < 88 and GEAR[0] - 10 <= x < GEAR[0] + GEAR[2] + 10:
            self.ctx.open("settings")
            return
        for name, sw in self.sw.items():
            if sw.hit(x, y):
                self.flip(name)
                return
        if y >= H - 140:
            self.ctx.back()
