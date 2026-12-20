# The status shade, pulled down from the top edge: battery, Wi-Fi, GPS and
# system details, each from its topic on the bus. The services behind them
# run while the shade is on the screen.
APP = {"title": "Status", "color": 0x3DDC84, "system": True}

import time

import appkit
from ui import (W, H, MARGIN, CARD, CARD_HI, LINE, FG, DIM, ACCENT, GOOD, WARN, BAD,
                Label, PillBar, rcard)


def fmt_uptime(s):
    if s is None:
        return "n/a"
    s = int(s)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return ("%dd %02d:%02d" % (d, h, m)) if d else ("%02d:%02d:%02d" % (h, m, s))


class Main(appkit.App):
    """Pull-down telemetry shade showing full Battery, Wi-Fi, GPS, and System details."""

    def open(self):
        self.g = None           # the GPS state last heard
        self.lux = None
        self.frame_ms = 0
        self._build()
        self.subscribe("time", self.clock_tick)
        self.subscribe("battery", self.battery)
        self.subscribe("wifi", self.wifi)
        self.subscribe("gps", self.gps)
        self.subscribe("system", self.system)
        self.subscribe("storage", self.storage)
        self.subscribe("light", self.light)
        self.subscribe("ui", self.ui)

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
        self.dirty = True

    def gps(self, g):
        self.g = g
        self.dirty = True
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
        self._gps_age()

    def _gps_age(self):
        upd = self.g.get("updated") if self.g else None
        self.gps_age.set(("%ds ago" % max(0, int(time.time() - upd))) if upd else "", DIM)

    def system(self, s):
        self.sys_up.set("up   %s   load %s" % (fmt_uptime(s["uptime"]), s["load"] or "n/a"), FG)
        if s["mem_free_mb"] is not None:
            self.sys_mem.set("ram  %d / %d MB free" % (s["mem_free_mb"], s["mem_total_mb"] or 0), FG)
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

    def on_tap(self, x, y):
        if y is not None and y >= H - 140:
            self.ctx.back()
