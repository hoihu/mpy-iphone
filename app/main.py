# mpy-iphone multi-screen UI:
#   Page 0: sleek anti-aliased status screen (clock, battery, Wi-Fi, GPS, system/storage)
#   Page 1: interactive 3-mode fbdev graphics demo
# Swipe left/right to slide smoothly between pages; Home toggles display;
# hold Power 2s for clean shutdown.
import os
import select
import time

import als
import demo
import fbdev
import flashlight
import gps
import hw
import sound_demo
import sysinfo

W, H = 750, 1334
MARGIN = 32
BG_TOP = 0x060A14
BG_BOT = 0x0E182B
BG = 0x090F1D
CARD = 0x131B2B
CARD_HI = 0x22304A
LINE = 0x222D42
FG = 0xF0F4FA
DIM = 0x7E8CA4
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
    # 1px top border highlight + rounded glass card
    fb.rrect(x, y, w, h, 24, CARD_HI)
    fb.rrect(x + 1, y + 1, w - 2, h - 2, 23, CARD)
    # small colored accent pill beside card title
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


class Screen:
    def __init__(self, fb):
        self.fb = fb
        self._build()

    def _build(self):
        fb = self.fb
        fb.gradient(0, 0, W, H, BG_TOP, BG_BOT)
        # Subtle glowing top bar
        fb.rect(0, 0, W, 3, ACCENT)

        # Header strip
        fb.text("mpy-iphone", MARGIN, 24, ACCENT, 1, None, "sans")
        self.top_badge_shown = None

        # Hero Retina Clock area (solid dark-blue rounded backdrop for flicker-free updates)
        fb.rrect(MARGIN, 74, W - 2 * MARGIN, 218, 28, 0x0D1526)
        self.clock_hm = Label(fb, MARGIN + 20, 80, W - 2 * MARGIN - 110, 166, "clock", 0x0D1526, "center")
        self.clock_sec = Label(fb, W - MARGIN - 102, 164, 84, 52, "sans_lg", 0x0D1526, "left")
        self.date = Label(fb, MARGIN + 20, 244, W - 2 * MARGIN - 40, 38, "sans", 0x0D1526, "center")

        # Card 1: BATTERY
        cx, cy, cw = rcard(fb, 312, 192, "BATTERY", GOOD)
        self.bat_main = Label(fb, cx, cy, cw // 2, 52, "sans_lg", CARD, "left")
        self.bat_status = Label(fb, cx + cw // 2, cy + 8, cw // 2, 38, "sans", CARD, "right")
        self.bat_bar = PillBar(fb, cx, cy + 60, cw, 16)
        self.bat_detail = Label(fb, cx, cy + 88, cw, 34, "mono", CARD, "left")

        # Card 2: WI-FI
        cx, cy, cw = rcard(fb, 522, 206, "WI-FI", ACCENT)
        self.wifi_ssid = Label(fb, cx, cy, cw - 170, 52, "sans_lg", CARD, "left")
        self.wifi_state = Label(fb, cx + cw - 170, cy + 8, 170, 38, "sans", CARD, "right")
        self.wifi_bar = PillBar(fb, cx, cy + 62, cw, 14)
        self.wifi_detail = Label(fb, cx, cy + 92, cw, 34, "mono", CARD, "left")

        # Card 3: GPS
        cx, cy, cw = rcard(fb, 746, 206, "GPS", WARN)
        self.gps_state = Label(fb, cx, cy, cw - 160, 52, "sans_lg", CARD, "left")
        self.gps_age = Label(fb, cx + cw - 160, cy + 8, 160, 38, "mono", CARD, "right")
        self.gps_pos = Label(fb, cx, cy + 60, cw, 36, "mono", CARD, "left")
        self.gps_detail = Label(fb, cx, cy + 100, cw, 34, "mono", CARD, "left")

        # Card 4: SYSTEM & STORAGE
        cx, cy, cw = rcard(fb, 970, 206, "SYSTEM", 0xA78BFA)
        self.sys_up = Label(fb, cx, cy, cw, 34, "mono", CARD, "left")
        self.sys_mem = Label(fb, cx, cy + 38, cw, 34, "mono", CARD, "left")
        self.sys_disk = Label(fb, cx, cy + 76, cw, 34, "mono", CARD, "left")
        self.sys_app = Label(fb, cx, cy + 110, cw, 30, "mono", CARD, "right")

        # Footer pill
        self.footer = Label(fb, MARGIN, H - 104, W - 2 * MARGIN, 38, "sans", BG_BOT, "center")
        self.footer.set("<- Flashlight   |   Demo ->", DIM)

    def draw_chrome(self):
        self._build()

    def clock_tick(self):
        t = time.localtime()
        if t[0] < 2025:
            self.clock_hm.set("%02d:%02d" % t[3:5], DIM)
            self.clock_sec.set(":%02d" % t[5], DIM)
            self.date.set("Clock not set yet", DIM)
        else:
            self.clock_hm.set("%02d:%02d" % t[3:5], FG)
            self.clock_sec.set(":%02d" % t[5], DIM)
            self.date.set("%s, %s %d, %d" % (DAYS[t[6]], MONTHS[t[1] - 1], t[2], t[0]), DIM)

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
            badge = (cap, st == "Charging")
            if badge != self.top_badge_shown:
                self.top_badge_shown = badge
                txt = ("%d%% +" % cap) if st == "Charging" else ("%d%%" % cap)
                tw, _ = self.fb.measure(txt, "mono")
                bw = tw + 24
                self.fb.rect(W - MARGIN - 130, 20, 130, 38, BG_TOP)
                self.fb.rrect(W - MARGIN - bw, 20, bw, 38, 12, CARD)
                self.fb.text(txt, W - MARGIN - bw + 12, 25, color, 1, None, "mono")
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
            color = WARN if state in ("searching", "starting") else (DIM if state in ("off", "no ticket", "no modem") else BAD)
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
            self.sys_app.set("%.0f lux   %2d ms" % (lux, frame_ms), DIM)
        else:
            self.sys_app.set("%2d ms" % frame_ms, DIM)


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
# SUSPEND_AFTER_MS: the kernel powers the panel, storage, Wi-Fi and the CPUs
# down, and any hardware button wakes it. /run/sleep-mode overrides when:
#   auto    (default) only on battery, so a tethered phone stays reachable
#   always  also on the charger / USB host
#   never   display off only (SSH keeps working)
SUSPEND_AFTER_MS = 3000


def may_suspend():
    mode = sysinfo.read("/run/sleep-mode", "auto")
    if mode == "never":
        return False
    return mode == "always" or sysinfo.battery()["charger"] is not True


def suspend():
    """Suspend to idle; returns True after a wake-up, False if it didn't sleep."""
    os.system("sync")
    try:
        with open("/sys/power/state", "w") as f:
            f.write("freeze")
    except OSError as e:
        print("suspend failed:", e)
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
    light = hw.Backlight(level=0.4) if not sim_out else None

    buf0 = fbdev.FB(None, W, H)  # Page 0 (left): Flashlight
    buf1 = fbdev.FB(None, W, H)  # Page 1 (home): Status
    buf2 = fbdev.FB(None, W, H)  # Page 2: Graphics Demo
    buf3 = fbdev.FB(None, W, H)  # Page 3: Sound Synth
    bufs = (buf0, buf1, buf2, buf3)

    torch = flashlight.FlashlightScreen(buf0, light)
    torch.draw_chrome()
    screen = Screen(buf1)
    gfx = demo.DemoScreen(buf2)
    gfx.draw_chrome()
    gfx.tick()
    snd = sound_demo.SoundScreen(buf3)
    snd.draw_chrome()

    page = 1  # default home screen is Status (Flashlight is to the left!)
    num_pages = len(bufs)
    drag_offset = None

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

    def wake():
        light.on()
        gps_tracking(True)
        last.update(bat=-1e9, wifi=-1e9, sys=-1e9, gps=-1e9)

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
            screen.system(sysinfo.system(), sysinfo.storage(), als.lux(), frame_ms)

    while True:
        now = time.time()
        if touch is None and not sim_out and now - last.get("touch", -1e9) >= 2:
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
                torch.tick()
                fb.blit(buf0, 0, 0)
                if not torch.on:
                    draw_dots(fb, page, num_pages)
                fb.show()
                frame_ms = time.ticks_diff(time.ticks_ms(), t0)
                timeout = 40 if torch.on else 250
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
            else:
                snd.tick()
                fb.blit(buf3, 0, 0)
                draw_dots(fb, page, num_pages)
                fb.show()
                frame_ms = time.ticks_diff(time.ticks_ms(), t0)
                timeout = max(5, 40 - frame_ms)
        else:
            timeout = -1

        frames += 1
        if sim_out:
            if frames >= 3:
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
        if touch or buttons:
            for obj, _ in poller.poll(timeout):
                if touch and obj == touch.f:
                    for g in touch.read():
                        if light is not None and not light.is_on:
                            continue
                        kind = g[0]
                        if kind == "drag":
                            if drag_offset is None:
                                if page == 0:
                                    torch.leave()
                                    update_status(time.time())
                                elif page == 1:
                                    gfx.tick()
                                elif page == 2:
                                    update_status(time.time())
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
                            page = target
                        elif kind == "tap":
                            x, y = g[1], g[2]
                            if page == 0:
                                torch.on_tap(x, y)
                                fb.blit(buf0, 0, 0)
                                if not torch.on:
                                    draw_dots(fb, page, num_pages)
                                fb.show()
                            elif page == 1 and x is not None and y is not None:
                                screen.footer.set("Tap %d, %d" % (x, y), DIM)
                            elif page == 2:
                                gfx.on_tap(x, y)
                            elif page == 3:
                                snd.on_tap(x, y)
                                fb.blit(buf3, 0, 0)
                                draw_dots(fb, page, num_pages)
                                fb.show()
                elif buttons and obj == buttons.f:
                    for code, val in buttons.read(time.ticks_ms()):
                        name = hw.KEY_NAMES.get(code, str(code))
                        print("button", name, "down" if val else "up")
                        if page == 1:
                            screen.footer.set("%s %s" % (name, "down" if val else "up"), ACCENT if val else DIM)
                        if code == hw.KEY_HOMEPAGE and val == 1 and light:
                            # Home = sleep/wake. Asleep, nothing but the
                            # rear LED (if lit) is left running: backlight
                            # off, GPS tracking stopped, speaker released,
                            # and the system suspends (see may_suspend).
                            torch.leave()
                            if light.is_on:
                                light.off()
                                gps_tracking(False)
                                snd.close()
                                dark_since = time.ticks_ms()
                            else:
                                dark_since = None
                                wake()
                        elif page == 0 and val == 1 and code in (hw.KEY_VOLUMEUP, hw.KEY_VOLUMEDOWN):
                            torch.adjust_brightness(0.1 if code == hw.KEY_VOLUMEUP else -0.1)
                        elif page == 2 and val == 1 and code in (hw.KEY_VOLUMEUP, hw.KEY_VOLUMEDOWN):
                            gfx.next_mode(1 if code == hw.KEY_VOLUMEUP else -1)
                        elif page == 3 and val == 1 and code in (hw.KEY_VOLUMEUP, hw.KEY_VOLUMEDOWN):
                            snd.adjust_volume(0.05 if code == hw.KEY_VOLUMEUP else -0.05)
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
                    dark_since = None
                    wake()
                else:
                    dark_since = None  # stay dark without suspending
        else:
            time.sleep_ms(max(timeout, 50) if timeout >= 0 else 1000)


main()
