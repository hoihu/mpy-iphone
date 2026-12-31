# The phone's settings: what there is, what it is set to, and who hears of it.
#
#   import settings
#   settings.get("power.battery_off")        # what it is set to
#   settings.set("power.battery_off", 5)     # keeps it, and tells the topic
#                                            # "setting/power.battery_off"
#
# A new setting is one entry in SECTIONS below: the page (apps/settings.py)
# shows it in its place and its search finds it, and whoever needs the value
# asks for it with get(). What a setting is:
#
#   Switch(key, title, default)
#   Choice(key, title, default, ((value, "as shown"), ...))
#   Slider(key, title, default, low, high, step, show)
#   Info(key, title, read)           nothing to set: read() is what it says
#
# and for all of them: help, a line under the title; words, what else somebody
# may look for ("standby screen timeout"); get and set, for what is kept
# elsewhere (the switches, the volume); when(), whether it is there at all.
import json
import os

import bus
import look
import sysinfo

FILES = ("/data/var/settings.json", "/run/settings.json")


class Setting:
    kind = "info"

    def __init__(self, key, title, default=None, help="", words="", get=None, set=None, when=None):
        self.key, self.title, self.default = key, title, default
        self.help, self.words = help, words
        self.read, self.write = get, set
        self.when = when
        self.section = self.group = None

    def ok(self, v):
        """Whether v is something it can be set to (the file may hold anything)."""
        return True

    def show(self, v):
        return str(v)


class Switch(Setting):
    kind = "switch"

    def ok(self, v):
        return v is True or v is False

    def show(self, v):
        return "on" if v else "off"


class Choice(Setting):
    kind = "choice"

    def __init__(self, key, title, default, options, **more):
        super().__init__(key, title, default, **more)
        self.options = options

    def ok(self, v):
        return any(type(v) is type(o[0]) and v == o[0] for o in self.options)

    def show(self, v):
        for o in self.options:
            if o[0] == v:
                return o[1]
        return str(v)


class Picture(Choice):
    """A choice, or the name of a photo of the album."""

    def ok(self, v):
        return super().ok(v) or isinstance(v, str) and v.endswith(".jpg") and "/" not in v

    def show(self, v):
        return "a photo" if v.endswith(".jpg") else super().show(v)


class Slider(Setting):
    kind = "slider"

    def __init__(self, key, title, default, low, high, step, shown="%d %%", **more):
        super().__init__(key, title, default, **more)
        self.low, self.high, self.step, self.shown = low, high, step, shown

    def ok(self, v):
        return type(v) in (int, float) and self.low <= v <= self.high

    def show(self, v):
        return self.shown % v if v > 0 or "%d" not in self.shown else "off"


class Info(Setting):
    def __init__(self, key, title, read, **more):
        super().__init__(key, title, get=read, **more)


ICONS = {       # as in icons.py
    "power": """tile 5FE39B 158A4B
box 20 34 54 34 9 FFFFFF
box 77 44 6 14 3 FFFFFF
box 26 40 30 22 4 2FB56C""",
    "display": """tile FFCB4A F08A00
disc 50 50 15 FFFFFF
line 6 FFFFFF 50 20 50 27
line 6 FFFFFF 50 73 50 80
line 6 FFFFFF 20 50 27 50
line 6 FFFFFF 73 50 80 50
line 6 FFFFFF 29 29 34 34
line 6 FFFFFF 66 66 71 71
line 6 FFFFFF 29 71 34 66
line 6 FFFFFF 66 34 71 29""",
    "home": """tile FFB08A D9573A
line 8 FFFFFF 22 49 50 24 78 49
poly FFFFFF 50 24 78 49 22 49
box 28 44 44 34 5 FFFFFF
box 43 57 14 21 3 E2694A""",
    "net": """tile 7CC8FF 1F6FD6
disc 50 72 6 FFFFFF
arc 50 72 24 7 225 315 FFFFFF
arc 50 72 42 7 225 315 FFFFFF
arc 50 72 60 7 225 315 FFFFFF""",
    "about": """tile C4AEFF 6A45D8
disc 50 29 7 FFFFFF
box 44 42 12 36 6 FFFFFF""",
}


class Section:
    """A page of its own: what it is about, and its groups of settings."""

    def __init__(self, key, title, color, about, *groups):
        self.key, self.title, self.color, self.about = key, title, color, about
        self.icon = ICONS.get(key)
        self.groups = groups            # (heading, setting, setting, ...)
        for g in groups:
            for s in g[1:]:
                s.section, s.group = self, g[0]


# --- what is kept elsewhere ----------------------------------------------------

def _switch(name):
    """One of switches.py's: get and set."""
    def get():
        import switches
        return switches.on(name)

    def put(on):
        import services
        import switches
        switches.set(name, on)
        services.poke(name)
    return {"get": get, "set": put}


def _battery():
    b = sysinfo.battery()
    if b["capacity"] is None:
        return "not found"
    return "%d %%, %s" % (b["capacity"], (b["status"] or "?").lower())


def _health():
    for n in sysinfo.listdir(sysinfo.POWER):
        p = sysinfo.POWER + "/" + n + "/"
        full, new = sysinfo.read_int(p + "charge_full"), sysinfo.read_int(p + "charge_full_design")
        if full and new:
            n = sysinfo.read_int(p + "cycle_count")
            return "%d %% of new%s" % (full * 100 // new, "" if n is None else ", %d cycles" % n)
    return "not known"


def _disk():
    s = sysinfo.storage()
    if not s["mounted"] or s["free_gb"] is None:
        return "not there"
    return "%.1f of %.1f GB free" % (s["free_gb"], s["total_gb"])


def _which():
    """Its number and colour, as the computer's list has them (tools/phone.sh)."""
    try:
        with open("/data/identity.json") as f:
            p = json.load(f)
        return "%s, %s" % (p["number"], p["colour"]) if p.get("colour") else p["number"]
    except (OSError, ValueError, KeyError):
        return None


def _up():
    s = sysinfo.system()["uptime"]
    if s is None:
        return "not known"
    m = int(s) // 60
    return "%d d %d h" % (m // 1440, m // 60 % 24) if m >= 1440 else "%d h %02d min" % (m // 60, m % 60)


def _python():
    import sys
    return "MicroPython %d.%d.%d" % tuple(sys.implementation[1][:3])


def _kernel():
    v = (sysinfo.read("/proc/version") or "").split()
    return "Linux " + v[2] if len(v) > 2 else "not known"


def _apps():
    import packages
    return "%d" % len(packages.installed())


NEVER = 0
SPEEDS = (("low", "600"), ("medium", "840"), ("high", "1128"), ("full", "1392"))

SECTIONS = (
    Section("power", "Power & Battery", 0x3DDC84, "Display off, sleep, processor",
            ("ON BATTERY",
             Choice("power.battery_off", "Display off after", 5,
                    ((1, "1"), (2, "2"), (5, "5"), (10, "10"), (30, "30"), (NEVER, "never")),
                    help="minutes that nobody touched the phone",
                    words="standby screen timeout idle auto lock sleep power save saving inactivity minutes"),
             Switch("power.dim", "Dim first", True,
                    help="darker for 15 seconds before it goes off",
                    words="display screen brightness warning fade"),
             Choice("power.battery_cpu", "Processor at most", "full", SPEEDS,
                    help="MHz. Less saves power, but games may stutter",
                    words="cpu speed clock mhz performance power save heat")),
            ("PLUGGED IN",
             Choice("power.low_off", "Display off after", 30,
                    ((5, "5"), (10, "10"), (30, "30"), (60, "60"), (NEVER, "never")),
                    help="the same, but only if the battery is low",
                    words="standby screen timeout idle charger usb charging sleep power save inactivity minutes"),
             Choice("power.low", "The battery is low at", 20, ((10, "10"), (20, "20"), (30, "30"), (50, "50")),
                    help="percent", words="percent level empty warning charge")),
            ("WITH THE DISPLAY OFF",
             Choice("power.sleep", "Deep sleep", "auto",
                    (("auto", "on battery"), ("always", "always"), ("never", "never")),
                    help="Wi-Fi and modem are off in it",
                    words="suspend standby ram wake hibernate power save"))),
    Section("display", "Display & Sound", 0xFFB020, "Brightness, volume",
            ("DISPLAY",
             Slider("display.level", "Brightness", 40, 10, 100, 10,
                    words="backlight screen dark bright light level")),
            ("SOUND",
             Slider("sound.volume", "Volume", 50, 0, 100, 10,
                    help="the buttons at the side set it too",
                    words="loud quiet speaker music mute silent audio"))),
    Section("home", "Home Screen", 0xF08A5D, "Clock, picture, light, icons",
            ("CLOCK",
             Choice("home.clock", "Style", "digits", look.CLOCKS,
                    words="time clock face font watch analog digital style"),
             Choice("home.clock_at", "Place", "left", look.SPOTS,
                    words="position clock top bottom left center")),
            ("PICTURE",
             Picture("home.picture", "Picture", "lake", look.PLACES,
                    help="or a photo: hold the home screen, tap Photo",
                    words="background wallpaper photo image nature painting"),
             Choice("home.light", "Light", "auto", (("auto", "as outside"),) + tuple([(v, v[0].upper() + v[1:]) for v in look.LIGHTS]),
                    help="the painted pictures follow the hour of the day",
                    words="background wallpaper day night dusk dawn dark bright")),
            ("ICONS",
             Choice("home.icons", "Colours", "colour", (("colour", "Colourful"), ("calm", "Calm")),
                    help="calm: in the colours of the picture",
                    words="icons apps theme color monochrome tint"))),
    Section("net", "Connections", 0x4FB3FF, "Wi-Fi, cellular, GPS",
            ("RADIOS",
             Switch("net.wifi", "Wi-Fi", True, words="wlan wireless internet network radio", **_switch("wifi")),
             Switch("net.cell", "Cellular", False, help="off after every start of the phone",
                    words="mobile phone modem lte sim network radio data", **_switch("cell")),
             Switch("net.gps", "GPS", True, help="searches only while an app needs it",
                    words="location position satellites navigation", **_switch("gps"))),
            ("SPEED",
             Choice("net.speed", "Shown in", "km/h", (("km/h", "km/h"), ("mph", "mph"), ("kn", "knots")),
                    help="on the Compass page",
                    words="unit units velocity kilometers miles knots metric imperial gps"))),
    Section("about", "About", 0xA78BFA, "Battery health, storage, versions",
            ("BATTERY",
             Info("about.battery", "Charge", _battery, words="level percent power"),
             Info("about.health", "Health", _health, words="battery capacity wear age cycles")),
            ("PHONE",
             Info("about.which", "This phone", _which, words="number label name colour which identity", when=lambda: _which() is not None),
             Info("about.disk", "Storage", _disk, words="disk memory flash space free gb data"),
             Info("about.up", "Running for", _up, words="uptime since start boot")),
            ("SOFTWARE",
             Info("about.kernel", "System", _kernel, words="linux kernel version orchard"),
             Info("about.python", "Language", _python, words="micropython version python"),
             Info("about.apps", "Apps added", _apps, words="packages games installed"))),
)

_all = {}
for _s in SECTIONS:
    for _g in _s.groups:
        for _x in _g[1:]:
            _all[_x.key] = _x
_kept = None        # what the file says: only what differs from the default


def _load():
    global _kept
    _kept = {}
    for p in FILES:
        try:
            with open(p) as f:
                v = json.load(f)
            if isinstance(v, dict):
                _kept = v
                return
        except (OSError, ValueError):
            pass


def reload():
    """Read the file again: /data has come."""
    was = {k: get(k) for k, s in _all.items() if s.read is None}
    _load()
    for k, v in was.items():
        if get(k) != v:
            bus.publish("setting/" + k, get(k))


def bind(key, get, set):
    """Where a value is kept that belongs to somebody else."""
    s = _all[key]
    s.read, s.write = get, set


def find(key):
    return _all[key]


def get(key):
    s = _all[key]
    if s.read is not None:
        return s.read()
    if _kept is None:
        _load()
    v = _kept.get(key, s.default)
    return v if s.ok(v) else s.default


def set(key, v):
    s = _all[key]
    if not s.ok(v):
        raise ValueError("%s: %r" % (key, v))
    if s.write is not None:
        s.write(v)
    else:
        if _kept is None:
            _load()
        if v == s.default:
            _kept.pop(key, None)
        else:
            _kept[key] = v
        _save()
    bus.publish("setting/" + key, v)


def _save():
    for p in FILES if sysinfo.storage()["mounted"] else FILES[1:]:
        try:
            with open(p + ".tmp", "w") as f:
                json.dump(_kept, f)
            os.rename(p + ".tmp", p)
            return
        except OSError:
            pass


# --- the search ----------------------------------------------------------------

def _near(a, b):
    """Whether two words differ by one slip: a letter wrong, missing, too
    many, or two swapped."""
    if abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < len(a) and i < len(b) and a[i] == b[i]:
        i += 1
    return (a[i + 1:] == b[i + 1:] or a[i:] == b[i + 1:] or a[i + 1:] == b[i:]
            or (a[i:i + 2] == b[i + 1:i + 2] + b[i:i + 1] and a[i + 2:] == b[i + 2:]))


def _plain(text):
    return "".join([c if c.isalpha() or c.isdigit() else " " for c in text.lower().replace("wi-fi", "wifi")]).split()


def search(text):
    """The settings that fit, the best first. Every word has to be found: at
    the beginning of a word of the title (best), of the section or heading, of
    what the setting can be, of its help or of its other words; a longer word
    may have one slip."""
    asked = _plain(text)
    if not asked:
        return []
    found = []
    for sec in SECTIONS:
        for g in sec.groups:
            for s in g[1:]:
                if s.when is not None and not s.when():
                    continue
                places = ((_plain(s.title), 0), (_plain(sec.title + " " + g[0]), 2), (_plain(s.words), 3), (_plain(s.help), 4),
                          (_plain(" ".join([o[1] for o in s.options])) if s.kind == "choice" else (), 5))
                total = 0
                for q in asked:
                    best = None
                    for words, cost in places:
                        for w in words:
                            c = cost if w.startswith(q) else cost + 6 if len(q) > 3 and _near(q, w[:len(q)]) or len(q) > 3 and _near(q, w) else None
                            if c is not None and (best is None or c < best):
                                best = c
                    if best is None:
                        break
                    total += best
                else:
                    found.append((total, len(found), s))
    found.sort(key=lambda f: f[:2])
    return [f[2] for f in found]
