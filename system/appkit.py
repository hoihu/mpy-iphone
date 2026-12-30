# What an app is. An app is one module in apps/ with a manifest line, or a
# package (packages.py) whose main.py has it all but that line, and a
# class Main(appkit.App); the shell (shell.py) loads it when it is first
# shown, gives it a pane (a 750x1334 buffer) and calls the methods below.
#
#   # apps/hello.py
#   APP = {"title": "Hello", "color": 0x4FB3FF}
#   ICON = """
#   tile 62C4FF 1C5CD8
#   disc 50 50 30 FFFFFF
#   """
#   import appkit
#
#   class Main(appkit.App):
#       def open(self):
#           self.fb.fill(0x000000)
#           self.subscribe("time", self.on_time)
#
#       def on_time(self, t):
#           self.fb.rect(0, 600, 750, 80, 0x000000)
#           self.fb.text("%02d:%02d:%02d" % t[3:6], 40, 600, 0xFFFFFF, 1, None, "sans_lg")
#           self.dirty = True
#
#       def on_button(self, name, kind):
#           if name == "vol_up" and kind == "press":
#               self.ctx.open("camera")
#               return True          # taken: the default (the volume) does not run
#
# The manifest is one line, a literal the shell can read without importing
# the module: title, color (the app's own, and of its icon if it brings none), cpu (how fast the CPUs may
# have to run: "low", "medium", "high" or "full", see heat.py), system=True
# for the panes at the home screen's edges, which are not listed among all apps, and
# quick=True for an app that opens so fast that it is loaded before it grows
# into view: self.args are there for preview() already. ICON, on the very next line,
# is what the home screen shows: a drawing in a few lines, see icons.py.
#
# The life of an app:
#   open()    once, after loading: draw what never changes, subscribe
#   enter()   its pane is in front and lit
#   tick()    draw; True if the pane changed. wait_ms() says when to tick again
#   leave()   left by the Home button, covered by an edge pane, display off:
#             stop hardware
#   rest()    left for good, and its user wants it to pause then: stop what it
#             does out of sight too (App.doing)
#   close()   closed (thrown away on the home screen, or to make room): let go
#             of everything
#
# In front, every touch is the app's: there are no swipes that lead elsewhere.
# The Home button does, and ctx.back().
#
# An exception in any of them puts an error pane in the app's place; the
# other apps and the shell go on.
import os

import bus
import heat
import packages

W, H = 750, 1334


class App:
    # What the shell asks before it decides for itself. Each may be a plain
    # attribute or a property.
    fullscreen = False   # (home and the panes of its edges:) no edge pane is to be pulled in now
    works = False        # it can go on working out of sight. What happens when it is left is its
                         # user's to say, on its picture on the home screen: work on, pause, close
    doing = None         # what it does out of sight at the moment, in a word or two ("Recording")
    card = None          # what its picture on the home screen is called, if not by its title
    steady = False       # frames come on the app's own clock (a running game):
                         # input alone asks for no frame
    keep = False         # holds something worth keeping: not unloaded to make room
    busy = False         # in use though nobody touches it (steered by tilting): the
                         # display stays on longer
    external = False     # a program of the app's own draws on /dev/fb0 now: the
                         # shell shows nothing. Before starting one: ctx.screen.lend()

    def __init__(self, ctx):
        self.ctx = ctx
        self.fb = ctx.fb     # the pane: draw here, the shell brings it to the screen
        self.args = {}       # what ctx.open(name, **args) passed along, for enter()
        self.dirty = True    # for apps that draw in callbacks: see tick()

    # --- life ---------------------------------------------------------------
    def open(self):
        pass

    def enter(self):
        pass

    def leave(self):
        pass

    def close(self):
        pass

    def rest(self):
        """Left, and to pause: stop what goes on out of sight (doing)."""

    def spare(self):
        """Memory is short: let go of what can be made again."""

    # --- frames -------------------------------------------------------------
    def tick(self):
        """Advance and draw into self.fb. True if the pane changed. This one
        serves apps that draw when something happens (a message, a tap) and
        set self.dirty."""
        dirty, self.dirty = self.dirty, False
        return dirty

    def wait_ms(self):
        """Milliseconds from the start of this frame to the next tick(), or
        None: not before something happens (input, a message)."""
        return None

    def present(self, screen):
        """Copy the pane to the screen (a game shakes it here). Cover all of
        it: what was there is an older frame, or older still."""
        screen.blit(self.fb, 0, 0)

    def preview(self):
        """The pane is about to slide into view, the app not yet in front
        (its topics are live already): bring the pane up to date. One tick()
        does for most; an app whose tick() starts hardware draws here instead."""
        self.tick()

    # --- input --------------------------------------------------------------
    def on_tap(self, x, y):
        pass

    def on_touch(self, touch):
        """Every change of the fingers on the glass: touch.points is
        {slot: [x, y]}, touch.down, touch.x and touch.y are the first finger.
        Return True to keep the touch (taps still arrive). It matters only on
        the home screen, where the shell pulls panes in from the edges."""
        return False

    def on_button(self, name, kind):
        """A button: name is home, vol_up, vol_down or mute, kind is press,
        release or long. Return True if the app took it; otherwise the
        default runs (Home: the home screen, Volume: the system volume).
        Power, and Home held long, never get here."""
        return False

    # --- shortcuts ----------------------------------------------------------
    def subscribe(self, topic, cb, background=False):
        return self.ctx.subscribe(topic, cb, background)

    def publish(self, topic, value=None, retain=True):
        bus.publish(topic, value, retain)


class Context:
    """An app's side of the shell."""

    def __init__(self, shell, name, info, fb):
        self.shell = shell
        self.name = name        # the app's id: its module's name
        self.info = info        # its manifest
        self.fb = fb
        self.screen = shell.screen   # the real screen, for a frame shown at once
        self.subs = []          # [topic, cb, background, Sub or None]
        self.live = False       # the subscriptions are on
        self.level = info.get("cpu", heat.DEFAULT)      # what it needs, see cpu()

    # --- messages -----------------------------------------------------------
    def subscribe(self, topic, cb, background=False):
        """Hear a topic while the app is on the screen; with background=True
        also while it is not (that keeps the topic's service running), and with
        the display dark if the app keeps the phone awake (stay_awake)."""
        entry = [topic, cb, background, None]
        self.subs.append(entry)
        if background or self.live:
            entry[3] = bus.subscribe(topic, cb, self.name)
        return entry

    def publish(self, topic, value=None, retain=True):
        bus.publish(topic, value, retain)

    def last(self, topic, default=None):
        return bus.last(topic, default)

    def resume(self):
        self.live = True
        for entry in self.subs:
            if entry[3] is None:
                entry[3] = bus.subscribe(entry[0], entry[1], self.name)

    def pause(self):
        self.live = False
        for entry in self.subs:
            if entry[3] is not None and not entry[2]:
                bus.unsubscribe(entry[3])
                entry[3] = None

    def drop(self):
        for entry in self.subs:
            if entry[3] is not None:
                bus.unsubscribe(entry[3])
        self.subs = []
        self.live = False

    # --- the shell ------------------------------------------------------------
    # Requests are carried out once the method that made them has returned.
    def open(self, name, **args):
        """Bring another app to the front; args reach it as self.args."""
        self.shell.later(self.shell.open, name, args)

    def back(self):
        """Leave: an edge pane closes; an app goes back to the one that opened
        it, or home."""
        self.shell.later(self.shell.back)

    def cpu(self, level=None):
        """How fast the CPUs may have to run while this app is in front: "low",
        "medium", "high" or "full" (heat.py). None: as the manifest says."""
        self.level = level or self.info.get("cpu", heat.DEFAULT)
        self.shell.pace()

    def stay_awake(self, on=True):
        """While on, the phone does not suspend with the display off."""
        self.shell.hold(self.name, on)

    def apps(self):
        """Every installed app: {name: manifest}."""
        return self.shell.installed

    def layout(self):
        return self.shell.layout

    def set_layout(self, **changes):
        """Change the layout (dock=[...], leave={...}, see shell.py), apply it
        and save it."""
        self.shell.later(self.shell.set_layout, changes)


# --- installed apps ------------------------------------------------------------

def app_dir():
    here = __file__.rsplit("/", 1)[0] if "/" in __file__ else "."
    return here + "/apps"


def manifest(path):
    """The APP = {...} line of an app's source, read without importing it, and
    the ICON right below it."""
    try:
        with open(path) as f:
            for _ in range(60):
                line = f.readline()
                if not line:
                    break
                if line.startswith("APP = "):
                    info = eval(line[6:])
                    if not isinstance(info, dict):
                        return None
                    if f.readline().startswith('ICON = """'):
                        info["icon"] = _until_quotes(f)
                    return info
    except (OSError, SyntaxError, NameError, ValueError):
        pass
    return None


def _until_quotes(f):
    out = []
    for line in f:
        if line.startswith('"""'):
            break
        out.append(line)
    return "".join(out)


def spoken(title):
    """A game's title as it is written elsewhere: LOST PYRAMID, Lost Pyramid."""
    if title != title.upper():
        return title
    return " ".join([w[:1] + w[1:].lower() for w in title.split(" ")])


def installed():
    """{name: manifest} of the modules in apps/ that have a manifest, and of
    the packages. A game's says "via": the app that runs it."""
    out = {}
    packages.scan()
    for p in packages.installed("game"):
        out[p.name] = {"title": spoken(p.title), "color": p.color, "icon": p.info.get("icon"), "via": "arcade"}
    for p in packages.installed("app"):
        out[p.name] = {"title": p.title, "color": p.color, "icon": p.info.get("icon"), "package": p,
                       "cpu": p.info.get("cpu", heat.DEFAULT)}
    d = app_dir()
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return out
    for n in names:
        if not n.endswith(".py") or n.startswith("_"):
            continue
        info = manifest(d + "/" + n)
        if info is not None:
            info.setdefault("title", n[:-3])
            info.setdefault("color", 0x4FB3FF)
            out[n[:-3]] = info
    return out
