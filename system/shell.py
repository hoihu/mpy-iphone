# The shell: the one loop of the phone's UI. It owns the screen, the touch
# screen and the buttons, decides which app is in front, and brings that
# app's pane to the screen. Apps (apps/*.py, see appkit.py) draw and react;
# services (services.py) feed them over the bus (bus.py).
#
# There is one place, the home screen (apps/home.py), and the apps are opened
# from it and left to it:
#   Home            leads there from any app; pressed again at once, to the
#                   app that was in front before. The open apps are there, as
#                   small pictures.
#   down, on home   the status shade
#   up, on home     all apps (apps/launcher.py)
# In an app every touch is the app's. The shell takes none of them.
#
# An app that is left stays open and is paused, or goes on working if it can
# (App.works), or is closed: as the layout says for it. Of the paused ones the
# oldest is closed when there are more than "loaded"; never one that is locked.
#
# The layout (DEFAULT_LAYOUT unless /data/var/layout.json says otherwise):
#   dock     the four apps at the bottom of the home screen (null: none)
#   leave    {app: "work", "pause" or "close"}, where it is not as usual
#   locked   the apps that are never closed to make room
#   loaded   how many paused apps stay open
# The home screen writes that file; after editing it by hand:
#   echo 'shell reload' > /run/bus
#
# Buttons, in this order:
#   1. Power is the system's: a press puts the phone to sleep or wakes it,
#      held 2 s it powers off. Home held long always leads home.
#   2. The app in front gets everything else (on_button) and may take it.
#   3. What it leaves: Home, as above; Volume sets the system volume (the
#      "volume" topic). The mute switch's position is published as "mute".
#
# /run/bus takes messages from outside, a line each: "topic value". The
# shell's own topic:
#   shell reload | home | back | open NAME | close NAME
import gc
import json
import os
import select
import sys
import time

import appkit
import bus
import fbdev
import heat
import hw
import icons
import letters
import look
import packages
import recorder
import services
import settings
import sysinfo
import ui
from ui import W, H

HOME, SHADE, LAUNCHER = "home", "shade", "launcher"
EDGES = {"top": SHADE, "bottom": LAUNCHER}      # pulled over the home screen from its edges
SYSTEM = (HOME, SHADE, LAUNCHER)
DEFAULT_LAYOUT = {
    "dock": ["camera", "photos", "calendar", "arcade"],
    "leave": {},
    "locked": [],
    "loaded": 8,
    "seen": False,      # whether all apps have been found once: until then home says how
}
WAYS = ("work", "pause", "close")
# Kept on /data when it is mounted, else in RAM until the next boot.
LAYOUT_FILES = ("/data/var/layout.json", "/run/layout.json")
STATE_FILES = ("/data/var/shell.json", "/run/shell.json")
INLET = "/run/bus"

SLIDE_MS = 200        # how long a pane slides once the finger lets go
ZOOM_MS = 230         # how long an app takes to grow from its place, or back into it
AGAIN_MS = 380        # Home pressed again so soon after it led home: the app before
REFRESH_MS = 17       # the display's: a frame of a slide where nothing keeps time
PULL = 120            # a vertical one this long opens or closes an edge pane
LONG_MS = 700         # a button held this long is a long press
POWER_OFF_MS = 2000   # Power held this long powers off
HUD_MS = 1300         # how long the volume shows after a change

# The display goes off by itself when nobody is at the phone, no finger and no
# button, for so long as the settings say (power.*): soon on battery; plugged in
# only when the battery is low nevertheless, because an app that draws all night
# takes more than a computer's USB port gives. A running recording keeps it on,
# and an app that is in use without being touched (App.busy) for BUSY_MIN.
BUSY_MIN = 30
DIM_MS = 15000              # on battery it is darker for so long before that
DIM = 0.25                  # ... by this much
REST_LOOK_MS = 30000        # how often it looks, at least
REST_MIN = 60000            # (a minute)

# Asleep (Power), the phone suspends to idle once it has been dark for
# SUSPEND_AFTER_MS: the kernel stops the touch controller, Wi-Fi, storage and
# the CPUs' work, and Home or Power wakes it. When, the setting power.sleep says,
# and /run/sleep-mode overrides it:
#   auto    only on battery, so a tethered phone stays reachable
#   always  also on the charger / USB host
#   never   display off only (SSH keeps working)
SUSPEND_AFTER_MS = 3000

# phone-sleep does the suspend, and around it switches off what the kernel
# leaves running through a sleep: the modem (GPS is back some seconds after
# the wake-up and starts its search from scratch) and the display panel. It
# restarts the touch controller, so the touchscreen has to be found again.
PHONE_SLEEP = "/usr/libexec/phone-sleep"


def _load_json(paths):
    for p in paths:
        try:
            with open(p) as f:
                v = json.load(f)
            if isinstance(v, dict):
                return v
        except (OSError, ValueError):
            pass
    return {}


def _save_json(paths, value):
    for p in paths:
        try:
            with open(p + ".tmp", "w") as f:
                json.dump(value, f)
            os.rename(p + ".tmp", p)
            return p
        except OSError:
            pass
    return None


def _saved_volume(default):
    try:
        return min(1.0, max(0.0, float(_load_json(STATE_FILES).get("volume", default))))
    except (TypeError, ValueError):
        return default


def _wrap(text, width):
    """text in lines of at most width characters, broken at spaces."""
    out = []
    for para in text.split("\n"):
        line = ""
        for word in para.split(" "):
            while len(word) > width:
                if line:
                    out.append(line)
                    line = ""
                out.append(word[:width])
                word = word[width:]
            if line and len(line) + 1 + len(word) > width:
                out.append(line)
                line = word
            else:
                line = (line + " " + word) if line else word
        out.append(line)
    return out


class Crashed(appkit.App):
    """The pane of an app that failed: what happened, and a tap starts it again."""

    def __init__(self, ctx, error):
        super().__init__(ctx)
        self.error = error

    def open(self):
        fb = self.fb
        info = self.ctx.info
        fb.gradient(0, 0, W, H, ui.BG_TOP, ui.BG_BOT)
        icons.draw(fb, (W - 132) // 2, 300, 132, info, dim=True)
        ui.text_center(fb, info["title"], 470, ui.FG, "sans_lg")
        ui.text_center(fb, "stopped working", 536, ui.BAD, "sans")
        y = 640
        for line in _wrap(self.error, 40)[:9]:
            fb.text(line, ui.MARGIN + 16, y, ui.DIM, 1, None, "mono")
            y += 38
        ui.text_center(fb, "Tap to start it again", 1090, ui.DIM, "sans")

    def on_tap(self, x, y):
        self.ctx.shell.later(self.ctx.shell.restart, self.ctx.name)


class Shell:
    def __init__(self, sim=None):
        self.sim = sim
        self.screen = hw.open_screen(sim=sim is not None)
        self.light = hw.Backlight(level=settings.get("display.level") / 100)
        self.installed = appkit.installed()
        self.icons_due = []
        self.layout = {}
        self.base = HOME        # what is in front: the home screen or an app
        self.over = None        # the edge pane that is open over it: "top" or "bottom"
        self.running = []       # the open apps, in the order they were opened
        self.recent = []        # the same, the last one used first
        self.came = {}          # name -> the app that opened it, for back()
        self.home_at = None     # ticks_ms when Home led home, for the second press
        self.left = None        # ... and from where
        self.changes = 0        # counts what the topic "open" tells
        self.apps = {}          # name -> the loaded app (or its error pane)
        self.ctxs = {}          # name -> its Context
        self.used = {}          # name -> ticks_ms when it was last in front
        self.args = {}          # name -> what open() passed, until it enters
        self.active = None      # the app that has been told enter()
        self.vdrag = None       # a vertical drag in progress: (edge, pixels revealed)
        self.slid = False       # that drag has moved on: frame() draws it
        self.peeks = set()      # apps not in front whose panes that drag shows
        self.spare = fbdev.FB(None, W, H)   # stands in for a pane not loaded
        self.spare_for = None
        self.fresh = False      # the screen shows the front pane as it is
        self.due = None         # ticks_ms of the front app's next tick
        self.todo = []          # (fn, args) asked for by apps: run between events
        self.holds = set()      # apps that keep the phone from suspending
        self.volume = 0.5
        self.hud_until = None
        self.frame_ms = 0
        self.alive = True
        self.dark_since = None  # ticks_ms when the display went off; None once suspend was tried
        self.used_at = time.ticks_ms()      # somebody was at the phone: the last finger or button
        self.rest_at = self.used_at         # when to look whether to rest
        self.dimmed = False
        self.own = False        # on its own battery, at the last look
        self.armed = set()      # buttons pressed while awake: their release counts
        self.longed = set()     # buttons whose long press has been reported
        self.taken = set()      # buttons whose press the app took
        self.scans = 0          # how often reload() has looked for apps
        self.touch = None
        self.touch_tried = -100000
        self.buttons = None
        self.inlet = None
        self.poller = sim if sim is not None else select.poll()

    # --- start -----------------------------------------------------------------
    def start(self):
        services.setup()
        services.add("ui", 3000, lambda: {"frame_ms": self.frame_ms})
        services.add("heat", 3000, heat.state)
        if self.sim is None:
            heat.start()
        bus.on_error = self.sub_failed
        bus.subscribe("shell", self.on_command, "shell")
        settings.bind("sound.volume", lambda: round(self.volume * 100), lambda v: self.set_volume(v / 100, False))
        bus.subscribe("setting/display.level", lambda v: self.light.set_level(v / 100), "shell")
        for k in ("battery_off", "low_off", "low", "dim", "battery_cpu"):
            bus.subscribe("setting/power." + k, self.on_power_setting, "shell")
        self.volume = _saved_volume(0.5)
        bus.publish("volume", self.volume)
        self.load_layout()
        if not sysinfo.storage()["mounted"]:
            # booting: /data comes a moment later, and the layout with it
            self.storage_sub = bus.subscribe("storage", self.on_storage, "shell")
        if self.sim is not None:
            self.touch = self.sim.touch
            self.buttons = self.sim.buttons
            self.sim.shell = self
        else:
            self.buttons = hw.Buttons.find()
            if self.buttons:
                self.poller.register(self.buttons.f, select.POLLIN)
                print("buttons", self.buttons.path)
            self.open_inlet()
        print("screen %dx%d %dbpp" % (self.screen.width, self.screen.height, self.screen.bpp))

    def open_inlet(self):
        try:
            try:
                os.stat(INLET)
            except OSError:
                os.system("mkfifo " + INLET)
            # read and write: the pipe then never reports that its writer left
            self.inlet = open(INLET, "r+b")
            self.poller.register(self.inlet, select.POLLIN)
        except OSError as e:
            print("no", INLET, e)
            self.inlet = None

    def on_storage(self, st):
        if st and st.get("mounted"):
            bus.unsubscribe(self.storage_sub)
            settings.reload()
            self.volume = _saved_volume(self.volume)
            bus.publish("volume", self.volume)
            self.reload()       # the packages are on /data too

    # --- the layout ------------------------------------------------------------
    def load_layout(self):
        lay = dict(DEFAULT_LAYOUT)
        lay.update(_load_json(LAYOUT_FILES))
        self.apply_layout(lay)

    def apply_layout(self, lay):
        """Take a layout as far as it makes sense: unknown apps are left out."""
        inst = self.installed
        try:
            loaded = max(1, int(lay.get("loaded", DEFAULT_LAYOUT["loaded"])))
        except (TypeError, ValueError):
            loaded = DEFAULT_LAYOUT["loaded"]
        dock = lay.get("dock")
        dock = [n if n in inst and n not in SYSTEM else None for n in (dock if isinstance(dock, list) else ())]
        dock = (dock + [None] * 4)[:4]      # None: an empty slot
        leave = lay.get("leave")
        leave = {n: w for n, w in leave.items() if w in WAYS} if isinstance(leave, dict) else {}
        locked = lay.get("locked")
        locked = [n for n in locked if isinstance(n, str)] if isinstance(locked, list) else []
        self.layout = {"dock": dock, "leave": leave, "locked": locked, "loaded": loaded, "seen": bool(lay.get("seen"))}
        self.icons_due = self.all_icons()
        self.fresh = False
        bus.publish("layout", self.layout)

    def set_layout(self, changes):
        lay = dict(self.layout)
        lay.update(changes)
        self.apply_layout(lay)
        paths = LAYOUT_FILES if sysinfo.storage()["mounted"] else LAYOUT_FILES[1:]
        print("layout saved:", _save_json(paths, self.layout))

    def reload(self):
        """Look again at which apps are installed and what the layout file says."""
        self.installed = appkit.installed()
        for name in list(self.apps):
            old = self.ctxs[name].info.get("package")
            new = self.info(name).get("package")
            if old is new:
                continue
            if new is not None:
                self.restart(name)      # it was installed anew
            else:
                self.close(name)        # it is gone
        self.load_layout()
        self.scans += 1
        bus.publish("packages", self.scans)

    # --- apps: loading, entering, failing ------------------------------------------
    @property
    def lit(self):
        return self.light.is_on

    @property
    def front(self):
        """The app that is in front and gets the input."""
        return EDGES[self.over] if self.over else self.base

    def info(self, name):
        return self.installed.get(name) or {"title": name, "color": ui.BAD}

    def title(self, name):
        """What an open app is called now: a game by its own name."""
        return self.flag(name, "card") or self.info(name)["title"]

    def way(self, name):
        """What becomes of an app that is left: "work", "pause" or "close"."""
        way = self.layout["leave"].get(name)
        works = self.flag(name, "works")
        if way is None or way == "work" and not works:
            way = "work" if works else "pause"
        return way

    def all_icons(self):
        """The icons home and the list of all apps will want: made one at a
        time while nothing else goes on (step), so that they are there at once."""
        due = [(n, icons.DOCK) for n in self.layout["dock"] if n]
        due += [(n, icons.SMALL) for n in self.installed if n not in SYSTEM]
        return [(self.installed[n], size) for n, size in due]

    def load(self, name):
        """Import and open the app. A broken one becomes an error pane."""
        if name in self.apps:
            return self.apps[name]
        t0 = time.ticks_ms()
        ctx = appkit.Context(self, name, self.info(name), fbdev.FB(None, W, H))
        self.ctxs[name] = ctx
        try:
            if name not in self.installed:
                raise OSError("no such app: %s" % name)
            try:
                self.begin(name, ctx)
            except MemoryError:
                # the heap is full or in pieces: the apps nobody sees go, the
                # others let go of what they can make again
                print("no memory for", name)
                ctx.drop()
                self.apps.pop(name, None)
                for n in self.idle():
                    self.close(n)
                for n in list(self.apps):
                    self.call(n, "spare")
                gc.collect()
                self.begin(name, ctx)
        except Exception as e:
            self.apps[name] = None
            self.crash(name, e)
        print("loaded %s in %d ms" % (name, time.ticks_diff(time.ticks_ms(), t0)))
        return self.apps[name]

    def begin(self, name, ctx):
        p = self.info(name).get("package")
        mod = packages.load(p) if p else __import__("apps." + name, None, None, ("Main",))
        self.apps[name] = app = mod.Main(ctx)
        app.open()

    def unload(self, name):
        app = self.apps.get(name)
        if app is None:
            return
        if self.active == name:
            self.set_active(None)
        try:
            app.close()
        except Exception as e:
            sys.print_exception(e)
        ctx = self.ctxs.pop(name)
        ctx.drop()
        ctx.fb.close()
        del self.apps[name]
        self.holds.discard(name)
        self.used.pop(name, None)
        self.peeks.discard(name)
        if self.spare_for == name:
            self.spare_for = None
        gc.collect()
        print("unloaded", name)

    def restart(self, name):
        """Start an app afresh (its error pane was tapped)."""
        was_active = self.active == name
        self.unload(name)
        packages.forget("apps." + name)     # its source may have been replaced
        if self.info(name).get("package"):
            packages.forget(name)
        if was_active or self.front == name:
            self.set_active(name)
        elif name in self.running:
            self.running.remove(name)       # its small picture is of what is gone
            self.changed()

    def close(self, name):
        """The app is closed: by its picture thrown away, by its own setting,
        to make room, or because it is no longer installed."""
        if name in SYSTEM:
            return
        if name == self.base:
            self.go_home(fast=True)
        if self.flag(name, "doing"):
            self.call(name, "rest")
        self.unload(name)
        for l in (self.running, self.recent):
            if name in l:
                l.remove(name)
        self.came.pop(name, None)
        self.changed()

    def changed(self):
        """Tell the home screen that the open apps are others now."""
        self.changes += 1
        bus.publish("open", self.changes)

    def crash(self, name, exc):
        """An app raised: its pane says so, everything else goes on."""
        print("app %s failed:" % name)
        sys.print_exception(exc)
        old = self.apps.get(name)
        ctx = self.ctxs[name]
        if old is not None and not isinstance(old, Crashed):
            try:
                old.close()
            except Exception:
                pass
        ctx.drop()
        self.holds.discard(name)
        gc.collect()
        app = Crashed(ctx, "%s: %s" % (type(exc).__name__, exc))
        app.open()
        self.apps[name] = app
        self.fresh = False
        self.due = None

    def sub_failed(self, sub, exc):
        """A message's callback raised."""
        if sub.owner in self.apps:
            self.crash(sub.owner, exc)
        else:
            sys.print_exception(exc)

    def call(self, name, method, *args):
        """Call an app's method; an exception costs the app, not the shell."""
        try:
            return getattr(self.apps[name], method)(*args)
        except Exception as e:
            self.crash(name, e)
            return None

    def flag(self, name, attr):
        if name not in self.apps:
            return getattr(appkit.App, attr)
        try:
            return getattr(self.apps[name], attr)
        except Exception as e:
            self.crash(name, e)
            return False

    def set_active(self, name):
        """Tell the app that was in front to leave and this one to enter
        (loading it first). None: nobody is in front (the display is off)."""
        old = self.active
        if old == name:
            return
        if old is not None and old in self.apps:
            self.call(old, "leave")
            self.ctxs[old].pause()
        self.active = name
        self.pace()
        if name is None:
            return
        if name not in self.apps:
            if name not in SYSTEM:
                self.screen.begin()
                self.screen.blit(self.splash(name), 0, 0)
                self.screen.show()
            self.load(name)
        self.apps[name].args = self.args.pop(name, {})
        self.ctxs[name].resume()
        services.run()      # what it subscribes to, before its first frame
        bus.pump()
        self.used[name] = time.ticks_ms()
        self.call(name, "enter")
        self.fresh = False
        self.due = None

    def pace(self):
        """Tell heat.py what the CPUs have to do: what the app in front says it
        needs, all there is while panes slide, and the least in the dark."""
        if not self.lit:
            heat.want("least", heat.DARK)
        elif self.active is None or self.vdrag is not None:
            heat.want("full", self.active or "slide")
        else:
            ctx = self.ctxs.get(self.active)
            level = ctx.level if ctx else heat.DEFAULT
            if self.own:
                most = settings.get("power.battery_cpu")
                if heat.LEVELS[most] < heat.LEVELS.get(level, 9999):
                    level = most
            heat.want(level, self.active)

    def carry(self, name, x, y):
        """All apps' list lets go of an app that a finger picked up there: the
        home screen has it now, to put it at the bottom."""
        self.close_edge()
        self.call(HOME, "take", name, x, y)

    def glance(self, name):
        """A new small picture of an open app that goes on working out of sight."""
        if name not in self.apps or name == self.active:
            return
        self.peek(name)
        self.call(HOME, "shot", name, self.apps[name].fb)
        self.peeks.discard(name)
        self.ctxs[name].pause()

    def idle(self):
        """The open apps that may be closed to make room, those longest out of
        sight first: not one that works, holds something or is locked."""
        idle = [n for n in self.apps if n not in SYSTEM and n != self.base and n != self.active
                and n not in self.layout["locked"] and not self.flag(n, "keep") and not self.flag(n, "doing")]
        idle.sort(key=lambda n: time.ticks_diff(self.used.get(n, 0), time.ticks_ms()))
        return idle

    def trim(self):
        idle = self.idle()
        while len(idle) > self.layout["loaded"]:
            name = idle.pop(0)
            print("closed", name, "to make room")
            self.close(name)

    def hold(self, name, on):
        if on:
            self.holds.add(name)
        else:
            self.holds.discard(name)

    def later(self, fn, *args):
        """Do it once the current event has been dealt with: an app asked from
        inside one of its own methods."""
        self.todo.append((fn, args))

    # --- what the screen shows -------------------------------------------------
    def splash(self, name):
        """A pane for an app that is not loaded: its icon and its name."""
        if self.spare_for != name:
            self.spare_for = name
            fb = self.spare
            info = self.info(name)
            c = info["color"]
            fb.gradient(0, 0, W, H, ui.mix(c, 0x0A0E18, 0.62), ui.mix(c, 0x0A0E18, 0.88))
            icons.draw(fb, (W - 168) // 2, 500, 168, info)
            letters.draw(fb, "date", info["title"], W // 2, 744, ui.FG, "center")
        return self.spare

    def peek(self, name):
        """A loaded app's pane is about to be seen, though the app is not in
        front: its topics go live, so that it shows the present, and it
        draws once (preview)."""
        if name in self.peeks or name not in self.apps:
            return
        self.peeks.add(name)
        self.ctxs[name].resume()
        services.run()
        bus.pump()
        self.call(name, "preview")

    def unpeek(self):
        """The drag is over: who did not come to the front stops listening."""
        for name in self.peeks:
            if name != self.active and name in self.ctxs:
                self.ctxs[name].pause()
        self.peeks = set()

    def pane(self, name):
        """The buffer to show for an app about to come to the front."""
        if name not in self.apps:
            return self.splash(name)
        self.peek(name)
        return self.apps[name].fb

    def draw_hud(self):
        """The volume, for a moment after it changed."""
        if self.hud_until is None:
            return
        fb = self.screen
        w, h = 460, 80
        x, y = (W - w) // 2, 84
        fb.rrect(x, y, w, h, 40, 0x10141E)
        letters.draw(fb, "small", "Volume", x + 34, y + 49, 0xB9C2D2)
        bx, bw = x + 146, w - 146 - 36
        fb.rrect(bx, y + 33, bw, 14, 7, 0x353D4E)
        fill = int(bw * self.volume)
        if fill >= 14:
            fb.rrect(bx, y + 33, fill, 14, 7, 0xFFFFFF)

    def draw_pane(self, name):
        app = self.apps[name]
        self.call(name, "present", self.screen)
        if self.apps[name] is not app:      # it failed at that: its error pane
            self.call(name, "present", self.screen)

    def show_base(self):
        """What is in front, an edge pane aside, on the screen, not yet shown."""
        name = self.base
        if name not in self.apps:
            self.screen.blit(self.splash(name), 0, 0)
            return
        self.draw_pane(name)

    # Every frame is drawn from edge to edge, straight into the page of the
    # screen that is hidden (begin), and appears as a whole (show).
    def present(self):
        """The front pane on the screen. Returns the milliseconds of it that
        went by waiting for the display."""
        name = self.front
        if self.flag(name, "external"):
            self.screen.lend()      # (again: it may have been paused, and we drew)
            return 0
        waited = self.screen.begin()
        if self.over:
            self.draw_pane(name)
        else:
            self.show_base()
        self.draw_hud()
        return waited + self.screen.show()

    def composite_h(self, cur, other, offset):
        """Two panes side by side: cur moved by offset, other following it."""
        s = self.screen
        s.begin()
        s.blit(cur, offset, 0)
        if offset:
            s.blit(other, offset + W if offset < 0 else offset - W, 0)
        s.show()

    def composite_zoom(self, pane, under, place, u):
        """An app on its way between its place on the pane under it (u = 0)
        and the whole screen (u = 1)."""
        x0, y0, w0, h0, r0 = place
        x, y = int(x0 * (1 - u)), int(y0 * (1 - u))
        w, h = int(w0 + (W - w0) * u), int(h0 + (H - h0) * u)
        s = self.screen
        s.begin()
        if y > 0:
            s.blit(under, 0, 0, 0, 0, 0, W, y)
        if y + h < H:
            s.blit(under, 0, y + h, 0, 0, y + h, W, H - y - h)
        if x > 0:
            s.blit(under, 0, y, 0, 0, y, x, h)
        if x + w < W:
            s.blit(under, x + w, y, 0, x + w, y, W - x - w, h)
        s.sblit(pane, x, y, w, h, 0)
        look.corners(s, under, x, y, w, h, int(r0 + (36 - r0) * min(1, u * 2) if u < 0.93 else 36 * (1 - u) / 0.07))
        s.show()

    def composite_v(self, which, reveal):
        """The edge pane pulled reveal pixels over the pane in front."""
        s = self.screen
        s.begin()
        if reveal < H:
            self.show_base()
        over = self.apps[EDGES[which]].fb
        if reveal >= H:
            s.blit(over, 0, 0)
        elif reveal > 0:
            if which == "top":
                s.blit(over, 0, reveal - H)
            else:
                s.blit(over, 0, H - reveal)
        s.show()

    def animate(self, start, end, draw, ms=SLIDE_MS):
        """Ease-out cubic from start to end in ms, a frame per
        draw(position), as many as the display takes: a slow frame costs
        frames, not time."""
        dist = end - start
        if not dist:
            draw(end)
            return
        self.screen.wait()
        t0 = time.ticks_add(time.ticks_ms(), -REFRESH_MS)    # the first frame moves already
        while True:
            now = time.ticks_ms()
            u = min(1.0, time.ticks_diff(now, t0) / ms)
            draw(start + dist * (1.0 - (1.0 - u) ** 3))
            if u >= 1.0:
                return
            self.screen.wait()
            if not self.screen.synced:
                time.sleep_ms(max(0, REFRESH_MS - time.ticks_diff(time.ticks_ms(), now)))

    # --- between the home screen and the apps -------------------------------------
    def resolve(self, name, args=None):
        """A game is opened by the app that runs it: (that app, args)."""
        via = self.info(name).get("via")
        if via:
            args = dict(args or {}, game=name)
            name = via
        return name, args or {}

    def open(self, name, args=None, place=None):
        """Bring an app to the front. It grows out of place (x, y, w, h, its
        corners' radius), or else out of its picture on the home screen."""
        if name not in self.installed:
            print("open: no app", name)
            return
        name, args = self.resolve(name, args)
        if args:
            self.args[name] = args
        if name == HOME:
            self.go_home()
            return
        if name in EDGES.values():
            if self.base != HOME:
                self.go_home()
            self.open_edge("top" if name == SHADE else "bottom")
            return
        if name == self.base:
            if self.active == name and args:
                self.apps[name].args = self.args.pop(name)
                self.call(name, "enter")
            return
        old = self.base
        home = self.load(HOME)
        self.set_active(None)
        quick = self.info(name).get("quick")
        if quick and name not in self.apps:
            self.load(name).args = self.args.get(name, {})      # it comes as it will be, not as an icon
        if old == HOME:
            if self.over:
                under = self.apps[EDGES[self.over]].fb
            else:
                if place is None and name in self.running:
                    place = self.call(HOME, "lift", name)      # its picture leaves its place
                under = home.fb
            game = args.get("game")
            pane = self.splash(game) if game and self.title(name) != self.info(game)["title"] else self.pane(name)
            place = place or ((W - 300) // 2, (H - 534) // 2, 300, 534, 36)
            self.over = None
            self.animate(0.0, 1.0, lambda u: self.composite_zoom(pane, under, place, u), ZOOM_MS)
            self.call(HOME, "lift", None)
        else:
            back = self.came.get(old) == name
            old_fb = self.apps[old].fb if old in self.apps else self.splash(old)
            new_fb = self.pane(name)
            to = W if back else -W
            self.animate(0, to, lambda x: self.composite_h(old_fb, new_fb, int(x)))
            if back:
                self.came.pop(old, None)
            else:
                self.came[name] = old
            self.call(HOME, "shot", old, old_fb)
        self.base = name
        if old != HOME:
            self.settle(old)
        if name not in self.running:
            self.running.append(name)
        if name in self.recent:
            self.recent.remove(name)
        self.recent.insert(0, name)
        self.home_at = None
        self.load(name)             # (now, while the screen still shows where it came from)
        self.set_active(name)
        self.unpeek()
        self.trim()
        self.changed()

    def settle(self, name):
        """An app has been left: what its setting says becomes of it."""
        if name not in self.apps:
            return
        way = self.way(name)
        if way != "work" and self.flag(name, "doing"):
            self.call(name, "rest")
            if way == "pause":
                self.glance(name)       # its picture says that it has stopped
        if way == "close":
            self.close(name)

    def back(self):
        """Leave: to the app that opened this one, or home."""
        if self.over:
            self.close_edge()
        elif self.base != HOME:
            came = self.came.get(self.base)
            if came in self.running:
                self.open(came)
            else:
                self.go_home()

    def go_home(self, fast=False):
        """The app in front shrinks into its place among the open ones."""
        if self.over:
            self.close_edge()
        name = self.base
        if name == HOME:
            return
        self.came = {}
        pane = self.apps[name].fb if name in self.apps else self.splash(name)
        closing = fast or self.way(name) == "close"
        self.set_active(None)
        self.base = HOME
        self.load(HOME)
        self.peek(HOME)
        place = self.call(HOME, "lift", name, closing)  # room for it, and it is not there yet
        if not place:
            place = (W // 2 - 20, H // 2 - 36, 40, 72, 8)
        if not fast:
            under = self.apps[HOME].fb
            self.animate(1.0, 0.0, lambda u: self.composite_zoom(pane, under, place, u), ZOOM_MS)
        if not closing:
            self.call(HOME, "shot", name, pane)
        self.call(HOME, "lift", None)
        if not fast:
            self.settle(name)
        self.set_active(HOME)
        self.unpeek()
        self.changed()
        self.fresh = False

    def home_button(self):
        """Home: the home screen. Pressed again at once, the app used before
        this one, or at home the last one."""
        now = time.ticks_ms()
        at, self.home_at = self.home_at, None
        if self.base == HOME and not self.over and at is not None and time.ticks_diff(now, at) < AGAIN_MS:
            others = [n for n in self.recent if n != self.left]
            if others:
                self.open(others[0])
            return
        self.left = self.base if self.base != HOME else None
        if self.over:
            self.close_edge()
        self.go_home()
        self.home_at = time.ticks_ms()

    # --- the edge panes --------------------------------------------------------------
    def ready_edge(self, which):
        """Get an edge's app ready to be pulled in: loaded, up to date."""
        name = EDGES[which]
        self.load(name)
        self.peek(name)

    def set_edge(self, which):
        """An edge pane is open (which) or closed (None), the slide is over."""
        self.vdrag = None
        self.over = which
        self.set_active(self.front)
        self.unpeek()

    def open_edge(self, which):
        if self.over == which or self.base != HOME:
            return
        if self.over:
            self.close_edge()
        self.ready_edge(which)
        self.animate(0, H, lambda r: self.composite_v(which, int(r)))
        self.set_edge(which)

    def close_edge(self):
        which = self.over
        if not which:
            return
        self.animate(H, 0, lambda r: self.composite_v(which, int(r)))
        self.set_edge(None)

    def cancel_drags(self):
        """Forget a swipe in progress (a button, the display going off)."""
        self.vdrag = None
        self.slid = False
        self.unpeek()
        self.fresh = False

    # --- touch ------------------------------------------------------------------------
    def find_touch(self, now):
        if self.touch is not None or self.sim is not None:
            return
        if time.ticks_diff(now, self.touch_tried) < 500:
            return
        self.touch_tried = now
        self.touch = hw.Touch.find()
        if self.touch:
            self.poller.register(self.touch.f, select.POLLIN)
            print("touch", self.touch.path)

    def drop_touch(self):
        # The touchscreen went away (its driver restarts around a sleep):
        # let go of it; find_touch() finds the new one.
        t, self.touch = self.touch, None
        if t is None or self.sim is not None:
            return
        self.cancel_drags()     # a swipe in progress will not end
        try:
            self.poller.unregister(t.f)
        except (OSError, KeyError, ValueError):
            pass
        try:
            t.f.close()
        except OSError:
            pass
        self.touch_tried = -100000

    def on_touch(self):
        touch = self.touch
        self.used_at = time.ticks_ms()
        try:
            gestures = touch.read()
        except OSError:
            self.drop_touch()
            return
        if not self.lit:
            return
        dragging = self.vdrag is not None
        name = self.front
        owned = False
        if not dragging:
            # the app first: it may keep the touch for itself
            owned = bool(self.call(name, "on_touch", touch))
            if not self.flag(name, "steady"):
                self.fresh = False
        for g in gestures:
            kind = g[0]
            name = self.front
            if kind == "tap":
                self.call(name, "on_tap", g[1], g[2])
                self.fresh = False
            elif owned or self.base != HOME or self.flag(name, "fullscreen"):
                pass
            elif kind == "vdrag":
                self.on_vdrag(g[1])
            elif kind == "vdrag_end":
                self.on_vdrag_end(g[1])
        if dragging and not touch.down and self.front in self.apps:
            # the swipe is over: the app in front hears that the finger is up
            self.call(self.front, "on_touch", touch)

    def _pull(self, dy):
        """What a vertical drag of dy means: (edge, pixels revealed)."""
        if self.over == "top":
            return "top", H + dy
        if self.over == "bottom":
            return "bottom", H - dy
        return ("top", dy) if dy > 0 else ("bottom", -dy)

    def on_vdrag(self, dy):
        which, reveal = self._pull(dy)
        self.ready_edge(which)
        self.vdrag = (which, min(H, max(0, reveal)))
        self.slid = True

    def draw_drag(self):
        """The panes where the finger has them, once per refresh however often
        the finger reports. Returns when that is on the glass, so that the
        next frame starts from where the finger is then."""
        self.slid = False
        self.composite_v(*self.vdrag)
        self.screen.wait()

    def on_vdrag_end(self, dy):
        which, reveal = self._pull(dy)
        self.ready_edge(which)
        if self.over:
            want = (H - reveal) < PULL
        else:
            want = reveal >= PULL
        cur = self.vdrag[1] if self.vdrag else min(H, max(0, reveal))
        self.animate(cur, H if want else 0, lambda r: self.composite_v(which, int(r)))
        self.set_edge(which if want else None)

    # --- buttons -------------------------------------------------------------------------
    def on_buttons(self):
        now = time.ticks_ms()
        for code, val in self.buttons.read(now):
            name = hw.KEY_NAMES.get(code, str(code))
            print("button", name, "down" if val else "up")
            self.used_at = now
            if val == 1:
                self.on_press(name)
            elif val == 0:
                self.on_release(name)

    def on_press(self, name):
        self.longed.discard(name)
        if name == "mute":
            bus.publish("mute", True)
        if not self.lit:
            self.armed.discard(name)
            if name in ("home", "power"):
                self.wake()             # the press that wakes does nothing else
            return
        self.armed.add(name)
        if name != "power":
            self.button(name, "press")

    def on_release(self, name):
        if name == "mute":
            bus.publish("mute", False)
        if name not in self.armed:
            return
        self.armed.discard(name)
        if not self.lit:
            return
        if name == "power":
            self.sleep()
        else:
            self.button(name, "release")

    def held(self, now):
        """Long presses. Returns the milliseconds until the next one is due,
        or None. Power held POWER_OFF_MS powers off, lit or not."""
        wait = None
        for code, t0 in self.buttons.pressed.items():
            name = hw.KEY_NAMES.get(code, str(code))
            ms = time.ticks_diff(now, t0)
            if name == "power":
                if ms >= POWER_OFF_MS:
                    self.power_off()
                    return None
                w = POWER_OFF_MS - ms
            elif name == "mute" or name in self.longed or name not in self.armed:
                continue
            elif ms >= LONG_MS:
                self.longed.add(name)
                if self.lit:
                    self.button(name, "long")
                continue
            else:
                w = LONG_MS - ms
            if wait is None or w < wait:
                wait = w
        return wait

    def button(self, name, kind):
        """A button on its way: the system's own, then the app, then the default."""
        if self.vdrag is not None:
            self.cancel_drags()
        if name == "home" and kind == "long":
            # never the app's: the way out of anything
            self.go_home()
            return
        if kind == "press":
            self.taken.discard(name)
        if not (name == "home" and self.over):      # Home closes an edge pane, whatever is on it
            front = self.front
            if self.call(front, "on_button", name, kind):
                if kind == "press":
                    self.taken.add(name)
                if not self.flag(front, "steady"):
                    self.fresh = False
                return
        # the defaults. Home acts when it is let go, so that a long press
        # is not also a short one.
        if name == "home":
            if kind == "release" and name not in self.taken and name not in self.longed:
                self.home_button()
        elif kind == "press":
            if name == "vol_up":
                self.set_volume(self.volume + 0.1)
            elif name == "vol_down":
                self.set_volume(self.volume - 0.1)

    def set_volume(self, v, hud=True):
        self.volume = round(min(1.0, max(0.0, v)), 1)
        bus.publish("volume", self.volume)
        if hud:
            self.hud_until = time.ticks_add(time.ticks_ms(), HUD_MS)
        self.fresh = False
        paths = STATE_FILES if sysinfo.storage()["mounted"] else STATE_FILES[1:]
        _save_json(paths, {"volume": self.volume})

    # --- messages from outside ---------------------------------------------------------------
    def on_inlet(self):
        try:
            line = self.inlet.readline()
        except OSError:
            line = b""
        if not line:
            # not a pipe any more (somebody replaced it by a file): let go
            self.poller.unregister(self.inlet)
            self.inlet.close()
            self.inlet = None
            return
        try:
            text = line.decode().strip()
        except UnicodeError:
            return
        if not text:
            return
        topic, _, rest = text.partition(" ")
        rest = rest.strip()
        try:
            value = json.loads(rest) if rest else None
        except ValueError:
            value = rest
        bus.publish(topic, value)

    def on_command(self, cmd):
        """The "shell" topic: reload, home, back, open NAME, close NAME."""
        if not isinstance(cmd, str):
            return
        word, _, arg = cmd.partition(" ")
        if word == "reload":
            self.later(self.reload)
        elif word == "home":
            self.later(self.go_home)
        elif word == "back":
            self.later(self.back)
        elif word == "open" and arg:
            self.later(self.open, arg.strip())
        elif word == "close" and arg:
            self.later(self.close, arg.strip())

    # --- sleep ------------------------------------------------------------------------------------
    def sleep(self):
        """Display off. Nothing but what an app keeps going (the rear LED, a
        recording) is left running, and the system suspends (see may_suspend)."""
        self.cancel_drags()
        self.set_active(None)
        self.light.off()
        self.pace()
        services.flush()
        self.dark_since = time.ticks_ms()

    def wake(self):
        self.used_at = time.ticks_ms()
        self.dimmed = False
        self.light.on()
        self.dark_since = None
        self.fresh = False

    def rest(self, now):
        """Display off if nobody is here (see the settings). Returns the
        milliseconds until that has to be looked at again."""
        idle = time.ticks_diff(now, self.used_at)
        if self.dimmed and idle < DIM_MS:
            self.dimmed = False         # somebody came
            self.light.on()
        left = time.ticks_diff(self.rest_at, now)
        if left > 0:
            return left
        b = sysinfo.battery()
        own = b["charger"] is not True
        if own != self.own:
            self.own = own
            self.used_at = now          # somebody plugged it in or pulled it out
            idle = 0
            self.pace()
        if own:
            limit = settings.get("power.battery_off")
        else:
            cap = b["capacity"]
            limit = settings.get("power.low_off") if cap is not None and cap <= settings.get("power.low") else 0
        wait = REST_LOOK_MS
        if limit and not recorder.running():
            if self.flag(self.front, "busy"):
                limit = max(limit, BUSY_MIN)
            left = limit * REST_MIN - idle
            if left <= 0:
                print("nobody here for %d min, %s: display off" % (limit, "on battery" if own else "battery low"))
                self.sleep()
                return wait
            if own and settings.get("power.dim"):
                if left > DIM_MS:
                    left -= DIM_MS
                elif not self.dimmed:
                    self.dimmed = True
                    self.light.dim(DIM)
            wait = min(wait, left)
        elif self.dimmed:
            self.dimmed = False         # plugged in meanwhile
            self.light.on()
        if idle > 1 << 28:
            self.used_at = time.ticks_add(now, -(1 << 27))      # (ticks wrap after some days)
        self.rest_at = time.ticks_add(now, wait)
        return wait

    def on_power_setting(self, _):
        self.rest_at = time.ticks_ms()      # it may be time already
        self.pace()

    def may_suspend(self):
        mode = sysinfo.read("/run/sleep-mode") or settings.get("power.sleep")
        if mode == "never" or self.holds:
            return False
        if recorder.running():
            # a recording is a process of its own and outlives the app that
            # started it: it keeps the phone awake whoever is loaded
            return False
        return mode == "always" or sysinfo.battery()["charger"] is not True

    def suspend(self):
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

    def try_suspend(self, now):
        if (self.dark_since is None or self.lit or self.sim is not None
                or time.ticks_diff(now, self.dark_since) < SUSPEND_AFTER_MS):
            return
        if self.buttons and (hw.KEY_HOMEPAGE in self.buttons.pressed or hw.KEY_POWER in self.buttons.pressed):
            return
        if not self.may_suspend():
            self.dark_since = None      # stay dark without suspending
            return
        print("suspending")
        if self.suspend():
            print("woke up")
            # The button that woke us only wakes: drop its event so Power
            # doesn't put the phone straight back to sleep.
            time.sleep_ms(100)
            if self.buttons:
                self.buttons.read(time.ticks_ms())
            self.armed.clear()
            self.drop_touch()
            self.wake()
        else:
            self.dark_since = None

    def power_off(self):
        print("power button held %d s: powering off" % (POWER_OFF_MS // 1000))
        self.alive = False
        for name in list(self.apps):
            self.unload(name)           # the rear LED goes out here
        self.light.on()
        fb = self.screen
        fb.gradient(0, 0, W, H, ui.BG_TOP, ui.BG_BOT)
        ui.text_center(fb, "Powering off...", H // 2 - 24, ui.WARN, "sans_lg")
        fb.show(True)
        if self.sim is None:
            os.system("sync; umount /data 2>/dev/null; poweroff -f")

    # --- the loop -----------------------------------------------------------------------------------
    def frame(self, t0):
        """Bring the screen up to date. Returns how long that holds, in
        milliseconds (-1: until something happens)."""
        self.pace()
        if self.vdrag is not None:
            if self.slid:
                self.draw_drag()
            return 12
        if self.active != self.front:
            self.set_active(self.front)
        name = self.front
        if (self.fresh and self.due is not None and time.ticks_diff(self.due, t0) > 0
                and self.flag(name, "steady")):
            # woken early by a touch: take the input, keep the frame rate
            return time.ticks_diff(self.due, t0)
        if self.hud_until is not None and time.ticks_diff(t0, self.hud_until) >= 0:
            self.hud_until = None
            self.fresh = False
        if self.call(name, "tick") or not self.fresh:
            waited = self.present()
            self.frame_ms = max(0, time.ticks_diff(time.ticks_ms(), t0) - waited)
        self.fresh = True
        name = self.front
        wait = self.call(name, "wait_ms")
        if wait is None:
            self.due = None
            wait = -1
        else:
            self.due = time.ticks_add(t0, wait)
            wait = max(1, time.ticks_diff(self.due, time.ticks_ms()))
        if self.hud_until is not None:
            w = max(1, time.ticks_diff(self.hud_until, time.ticks_ms()))
            wait = w if wait < 0 else min(wait, w)
        return wait

    def step(self):
        now = time.ticks_ms()
        self.find_touch(now)
        timeout = -1
        if self.lit:
            # services first, then their messages, then the frame they changed
            services.run()
            bus.pump()
            self.run_todo()
            timeout = self.frame(now)
            w = services.run()      # again: the frame may have started one
            if w is not None:
                timeout = max(1, w) if timeout < 0 else min(timeout, max(1, w))
            w = max(1, self.rest(time.ticks_ms()))
            timeout = w if timeout < 0 else min(timeout, w)
            if self.touch is None and self.sim is None:
                timeout = 500 if timeout < 0 else min(timeout, 500)   # look for it again soon
        else:
            if self.holds:
                # dark, but an app is at work: its background subscriptions go on
                w = services.run()
                bus.pump()
                timeout = 0 if bus.pending() else -1 if w is None else max(1, w)
            if self.dark_since is not None:
                timeout = SUSPEND_AFTER_MS if timeout < 0 else min(timeout, SUSPEND_AFTER_MS)
        if self.buttons:
            w = self.held(time.ticks_ms())
            if not self.alive:
                return
            if w is not None:
                timeout = w if timeout < 0 else min(timeout, w)
        if self.lit and (bus.pending() or self.todo):
            timeout = 0
        elif self.lit and self.icons_due and (timeout < 0 or timeout > 60) and self.vdrag is None:
            info, size = self.icons_due.pop(0)
            icons.tile(info, size, False, look.tint())
            timeout = 1
        if not (self.touch or self.buttons or self.inlet):
            time.sleep_ms(max(timeout, 50) if timeout >= 0 else 1000)
            return
        for obj, _ in self.poller.poll(timeout):
            if self.touch and obj == self.touch.f:
                self.on_touch()
            elif self.buttons and obj == self.buttons.f:
                self.on_buttons()
            elif self.inlet and obj == self.inlet:
                self.on_inlet()
            if not self.alive:
                return
        if self.lit:
            bus.pump()
            self.run_todo()
        if self.buttons:
            self.held(time.ticks_ms())
        self.try_suspend(time.ticks_ms())

    def run_todo(self):
        while self.todo:
            fn, args = self.todo.pop(0)
            fn(*args)

    def run(self):
        self.start()
        while self.alive:
            self.step()


def main():
    sim = None
    if os.getenv("MPY_SIM"):
        import sim as simulator
        sim = simulator.Sim(os.getenv("MPY_SIM"), os.getenv("MPY_SIM_SCRIPT"))
    Shell(sim).run()
