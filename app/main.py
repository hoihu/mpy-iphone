# mpy-iphone status screen: clock, battery, Wi-Fi and system, redrawn only
# where something changed. A tap switches the display off and on; while it is
# off the app only waits for the next tap.
#
# Runs under /usr/libexec/mpy-app, which restarts it whenever it exits.
# MPY_SIM=path.ppm renders a few frames off-screen, saves them and exits.
import os
import select
import time

import demo
import fbdev
import hw
import sysinfo

W, H = 750, 1334
MARGIN = 40
BG = 0x0B0E14
CARD = 0x151A24
LINE = 0x2A3242
FG = 0xE8ECF2
DIM = 0x8A94A6
ACCENT = 0x4FB3FF
GOOD = 0x3DDC84
WARN = 0xFFB020
BAD = 0xFF5A5F

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class Field:
    """A fixed-width text cell: draws only when its text or colour changes."""

    def __init__(self, fb, x, y, chars, scale, bg):
        self.fb, self.x, self.y, self.chars, self.scale, self.bg = fb, x, y, chars, scale, bg
        self.shown = None

    def set(self, text, color=FG):
        text = str(text)[: self.chars]
        if (text, color) == self.shown:
            return
        self.shown = (text, color)
        self.fb.text(text + " " * (self.chars - len(text)), self.x, self.y, color, self.scale, self.bg)


class Bar:
    """A horizontal level bar, 0..1."""

    def __init__(self, fb, x, y, w, h):
        self.fb, self.x, self.y, self.w, self.h = fb, x, y, w, h
        self.shown = None

    def set(self, frac, color):
        filled = 0 if frac is None else int(self.w * min(1.0, max(0.0, frac)))
        if (filled, color) == self.shown:
            return
        self.shown = (filled, color)
        self.fb.rect(self.x, self.y, filled, self.h, color)
        self.fb.rect(self.x + filled, self.y, self.w - filled, self.h, LINE)


def card(fb, y, h, title):
    fb.rect(MARGIN - 16, y, W - 2 * (MARGIN - 16), h, CARD)
    fb.text(title, MARGIN, y + 20, DIM, 3, CARD)
    return y + 64


def fmt_uptime(s):
    if s is None:
        return "n/a"
    s = int(s)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return ("%dd %02d:%02d" % (d, h, m)) if d else ("%02d:%02d:%02d" % (h, m, s))


class Screen:
    def __init__(self, fb):
        self.fb = fb
        self._build()

    def _build(self):
        fb = self.fb
        fb.fill(BG)
        fb.text("mpy-iphone", MARGIN, 40, ACCENT, 4, BG)
        self.top_right = Field(fb, W - MARGIN - 6 * 8 * 3, 46, 6, 3, BG)
        # 8 chars at scale 11 = 704 px: the widest that fits 750 px.
        self.clock = Field(fb, (W - 8 * 8 * 11) // 2, 120, 8, 11, BG)
        self.date = Field(fb, MARGIN, 240, 20, 4, BG)

        y = card(fb, 296, 196, "BATTERY")
        self.bat_main = Field(fb, MARGIN, y, 16, 5, CARD)
        self.bat_bar = Bar(fb, MARGIN, y + 52, W - 2 * MARGIN, 24)
        self.bat_detail = Field(fb, MARGIN, y + 90, 26, 3, CARD)

        y = card(fb, 508, 222, "WI-FI")
        self.wifi_state = Field(fb, MARGIN, y, 20, 4, CARD)
        self.wifi_ssid = Field(fb, MARGIN, y + 44, 20, 4, CARD)
        self.wifi_bar = Bar(fb, MARGIN, y + 88, W - 2 * MARGIN, 16)
        self.wifi_detail = Field(fb, MARGIN, y + 116, 26, 3, CARD)

        y = card(fb, 746, 222, "GPS")
        self.gps_state = Field(fb, MARGIN, y, 20, 4, CARD)
        self.gps_pos = Field(fb, MARGIN, y + 44, 26, 3, CARD)
        self.gps_detail = Field(fb, MARGIN, y + 80, 26, 3, CARD)
        self.gps_age = Field(fb, MARGIN, y + 116, 26, 3, CARD)

        y = card(fb, 984, 180, "SYSTEM")
        self.sys_up = Field(fb, MARGIN, y, 26, 3, CARD)
        self.sys_load = Field(fb, MARGIN, y + 36, 26, 3, CARD)
        self.sys_mem = Field(fb, MARGIN, y + 72, 26, 3, CARD)
        self.sys_app = Field(fb, W - MARGIN - 9 * 8 * 3, H - 96, 9, 3, BG)

        self.footer = Field(fb, MARGIN, H - 96, 18, 3, BG)
        self.footer.set("swipe -> demo", DIM)

    def draw_chrome(self):
        self._build()

    def clock_tick(self):
        t = time.localtime()
        if t[0] < 2025:
            self.clock.set("%02d:%02d:%02d" % t[3:6], DIM)
            self.date.set("clock not set yet", DIM)
        else:
            self.clock.set("%02d:%02d:%02d" % t[3:6], FG)
            self.date.set("%s %02d %s %d" % (DAYS[t[6]], t[2], MONTHS[t[1] - 1], t[0]), DIM)

    def battery(self, b):
        cap = b["capacity"]
        if cap is None:
            self.bat_main.set("no battery data", DIM)
            self.bat_bar.set(None, LINE)
            self.top_right.set("", DIM)
        else:
            color = GOOD if cap > 40 else (WARN if cap > 15 else BAD)
            status = (b["status"] or "").lower()
            self.bat_main.set("%d%% %s" % (cap, status), color)
            self.bat_bar.set(cap / 100, color)
            self.top_right.set("%3d%%" % cap, color)
        parts = []
        if b["volts"] is not None:
            parts.append("%.2f V" % b["volts"])
        if b["milliamps"] is not None:
            parts.append("%d mA" % b["milliamps"])
        if b["celsius"] is not None:
            parts.append("%.1f C" % b["celsius"])
        self.bat_detail.set("  ".join(parts) or "", DIM)

    def wifi(self, w):
        state = w["state"]
        labels = {"nodev": ("no Wi-Fi hardware", BAD), "noconfig": ("no network set", WARN),
                  "joining": ("joining...", WARN), "starting": ("starting...", DIM),
                  "connected": ("connected", GOOD), "no address": ("waiting for DHCP", WARN)}
        text, color = labels.get(state, (state, WARN))
        self.wifi_state.set(text, color)
        self.wifi_ssid.set(w["ssid"] or "", FG)
        dbm = w["dbm"]
        if dbm is None:
            self.wifi_bar.set(None, LINE)
        else:
            # -90 dBm (unusable) .. -40 dBm (excellent)
            q = (dbm + 90) / 50
            self.wifi_bar.set(q, GOOD if q > 0.5 else (WARN if q > 0.2 else BAD))
        parts = [p for p in (w["ip"], ("%d dBm" % dbm) if dbm is not None else None, w["bitrate"]) if p]
        self.wifi_detail.set("  ".join(parts), DIM)

    def system(self, s, frame_ms):
        self.sys_up.set("up    " + fmt_uptime(s["uptime"]), FG)
        self.sys_load.set("load  " + (s["load"] or "n/a"), FG)
        if s["mem_free_mb"] is not None:
            self.sys_mem.set("mem   %d / %d MB free" % (s["mem_free_mb"], s["mem_total_mb"] or 0), FG)
        self.sys_app.set("%3d ms" % frame_ms, DIM)

    def gps(self, g, now):
        if g is None:
            self.gps_state.set("no GPS daemon", DIM)
            return
        state = g.get("state") or "?"
        if g.get("fix") and g.get("lat") is not None:
            self.gps_state.set("fix (%s sats)" % (g.get("sats_used") or "?"), GOOD)
            lat, lon = g["lat"], g["lon"]
            self.gps_pos.set("%.5f %s  %.5f %s" % (abs(lat), "N" if lat >= 0 else "S",
                                                   abs(lon), "E" if lon >= 0 else "W"), FG)
        else:
            color = WARN if state in ("searching", "starting") else (DIM if state in ("off", "no ticket", "no modem") else BAD)
            self.gps_state.set(state, color)
            self.gps_pos.set("", FG)
        parts = []
        if g.get("sats_seen") is not None:
            parts.append("%d in view" % g["sats_seen"])
        if g.get("acc") is not None:
            parts.append("+-%dm" % g["acc"])
        if g.get("alt") is not None:
            parts.append("%dm alt" % g["alt"])
        self.gps_detail.set("  ".join(parts), DIM)
        upd = g.get("updated")
        self.gps_age.set(("updated %ds ago" % (now - upd)) if upd else "", DIM)


def power_off(fb, light):
    print("power button held 2s: powering off")
    if light:
        light.on()
    fb.fill(BG)
    fb.text("powering off...", MARGIN, H // 2 - 20, WARN, 5, BG)
    fb.show(True)
    os.system("sync; umount /data 2>/dev/null; poweroff -f")


def draw_dots(fb, page, total):
    """iOS-style page indicator dots at the bottom of the screen."""
    y = H - 42
    fb.rect(0, y - 6, W, 32, BG)
    step = 34
    x0 = (W - (total - 1) * step) // 2
    for i in range(total):
        active = (i == page)
        sz = 16 if active else 10
        col = ACCENT if active else LINE
        fb.rect(x0 + i * step - sz // 2, y + (16 - sz) // 2, sz, sz, col)


def composite_pages(fb, bufs, offset_x, active_page):
    """Composite adjacent off-screen page buffers side by side at offset_x."""
    fb.fill(BG)
    for i, b in enumerate(bufs):
        x = offset_x + i * W
        if -W < x < W:
            fb.blit(b, x, 0)
            if i > 0 and 0 < x < W:
                fb.rect(x - 1, 0, 2, H, LINE)
    draw_dots(fb, active_page, len(bufs))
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


def main():
    sim_out = os.getenv("MPY_SIM")
    fb = hw.open_screen(sim=bool(sim_out))
    buf0 = fbdev.FB(None, W, H)
    buf1 = fbdev.FB(None, W, H)
    bufs = (buf0, buf1)
    screen = Screen(buf0)
    gfx = demo.DemoScreen(buf1)
    gfx.draw_chrome()
    gfx.tick()

    page = 0
    num_pages = len(bufs)
    drag_offset = None  # live horizontal offset while finger is dragging

    light = hw.Backlight(level=0.4) if not sim_out else None
    touch = None
    buttons = hw.Buttons.find() if not sim_out else None
    poller = select.poll()
    if buttons:
        poller.register(buttons.f, select.POLLIN)
        print("buttons", buttons.path)
    print("screen %dx%d %dbpp" % (fb.width, fb.height, fb.bpp))

    last = {"bat": -1e9, "wifi": -1e9, "sys": -1e9, "gps": -1e9}
    frame_ms = 0
    frames = 0

    def update_status(now):
        screen.clock_tick()
        if now - last["bat"] >= 10:
            last["bat"] = now
            screen.battery(sysinfo.battery())
        if now - last["wifi"] >= 3:
            last["wifi"] = now
            screen.wifi(sysinfo.wifi(now))
        if now - last["gps"] >= 2:
            last["gps"] = now
            screen.gps(sysinfo.gps(), now)
        if now - last["sys"] >= 5:
            last["sys"] = now
            screen.system(sysinfo.system(), frame_ms)

    while True:
        now = time.time()
        if touch is None and not sim_out and now - last.get("touch", -1e9) >= 2:
            # the touchscreen's driver loads after its firmware: look again until it is there
            last["touch"] = now
            touch = hw.Touch.find()
            if touch:
                poller.register(touch.f, select.POLLIN)
                print("touch", touch.path)
        if light is None or light.is_on:
            t0 = time.ticks_ms()
            if drag_offset is not None:
                composite_pages(fb, bufs, drag_offset, page)
                frame_ms = time.ticks_diff(time.ticks_ms(), t0)
                timeout = 12
            elif page == 0:
                update_status(now)
                fb.blit(buf0, 0, 0)
                draw_dots(fb, page, num_pages)
                fb.show()
                frame_ms = time.ticks_diff(time.ticks_ms(), t0)
                timeout = 1000 - int((time.time_ns() // 1000000) % 1000)
            else:
                gfx.tick()
                fb.blit(buf1, 0, 0)
                draw_dots(fb, page, num_pages)
                fb.show()
                frame_ms = time.ticks_diff(time.ticks_ms(), t0)
                timeout = max(5, 33 - frame_ms)  # ~30 FPS on demo screen
        else:
            timeout = -1  # display off: sleep until a button

        frames += 1
        if sim_out:
            if frames >= 3:
                fb.save_ppm(sim_out)
                print("saved", sim_out)
                return
            continue

        # Poll frequently while Power is held so 2 s shutdown fires promptly.
        if buttons and hw.KEY_POWER in buttons.pressed:
            held = time.ticks_diff(time.ticks_ms(), buttons.pressed[hw.KEY_POWER])
            if held >= 2000:
                power_off(fb, light)
                return
            rem = 2000 - held
            timeout = rem if timeout < 0 else min(timeout, rem)

        if touch or buttons:
            for obj, _ in poller.poll(timeout):
                if touch and obj == touch.f:
                    for g in touch.read():
                        if light is not None and not light.is_on:
                            continue
                        kind = g[0]
                        if kind == "drag":
                            if drag_offset is None:
                                # Refresh off-screen neighbor before sliding
                                if page == 0:
                                    gfx.tick()
                                else:
                                    update_status(time.time())
                            dx = g[1]
                            raw = -page * W + dx
                            # iOS-style rubber-band resistance past first/last page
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
                            animate_to_page(fb, bufs, cur, target)
                            page = target
                        elif kind == "tap":
                            x, y = g[1], g[2]
                            if page == 0 and x is not None and y is not None:
                                screen.footer.set("tap %d,%d" % (x, y), DIM)
                            elif page == 1:
                                gfx.on_tap(x, y)
                elif buttons and obj == buttons.f:
                    for code, val in buttons.read(time.ticks_ms()):
                        name = hw.KEY_NAMES.get(code, str(code))
                        print("button", name, "down" if val else "up")
                        if page == 0:
                            screen.footer.set("%s %s" % (name, "down" if val else "up"), ACCENT if val else DIM)
                        if code == hw.KEY_HOMEPAGE and val == 1 and light:
                            light.toggle()
                            if light.is_on:
                                last.update(bat=-1e9, wifi=-1e9, sys=-1e9, gps=-1e9)
                        elif page == 1 and val == 1 and code in (hw.KEY_VOLUMEUP, hw.KEY_VOLUMEDOWN):
                            gfx.next_mode(1 if code == hw.KEY_VOLUMEUP else -1)
            if buttons and hw.KEY_POWER in buttons.pressed:
                if time.ticks_diff(time.ticks_ms(), buttons.pressed[hw.KEY_POWER]) >= 2000:
                    power_off(fb, light)
                    return
        else:
            time.sleep_ms(max(timeout, 50) if timeout >= 0 else 1000)


main()
