# The installed packages: apps and games that are not part of the system. Each
# is a directory in /data/apps, put there by tools/app.sh, and stays through
# a restart of the phone:
#
#   /data/apps/pyramid/
#       app.json        what it is (below)
#       __init__.py     empty: the directory is the Python package `pyramid`
#       main.py         class Main (an app, see appkit.py) or class Game (see
#                       docs/games.md)
#       icon.txt        an app's icon, a drawing in a few lines, see icons.py
#       sound.py        its music and effects, if it has any of its own
#       bin/, data/     programs and assets, if it has any
#
#   {"name": "pyramid", "title": "LOST PYRAMID", "tag": "3D labyrinth",
#    "kind": "game", "version": "1.1.0", "api": 1, "color": "FFB43C",
#    "cpu": "full", "sounds": ["tick", "paper"]}
#
# kind: "game" is started from the Arcade or the list of all apps, an "app" from there.
# api: the version of what the system offers that the package was written for.
#   2: "cpu" and ctx.cpu()
#   3: the topics "side" and "motion"; background subscriptions in the dark
# cpu: how fast the CPUs may have to run, "low" to "full" (heat.py); without it
#   "full".
#
# /data is mounted a moment after the start, so there may be nothing at first:
# the shell looks again when it has come, and publishes "packages".
import json
import os
import sys

API = 3                     # what this system offers (appkit, gamekit, soundtrack, music)
OLDEST = 1                  # ... and the oldest it still serves
DIR = os.getenv("MPY_APPS") or "/data/apps"      # the simulator has its own

_found = {}                 # name: Package, as of the last scan()


class Package:
    def __init__(self, name, path, info, stamp):
        self.name = name
        self.path = path        # its directory
        self.info = info        # app.json
        self.stamp = stamp      # changes when it is installed anew
        self.title = info.get("title") or name
        self.kind = info.get("kind", "app")
        self.version = info.get("version", "?")
        self.color = info["color"]
        self.error = None       # why it cannot be used, for its card
        api = info.get("api", 0)
        if api > API:
            self.error = "NEEDS A NEWER SYSTEM"
        elif api < OLDEST:
            self.error = "NEEDS AN UPDATE"

    def file(self, name):
        return self.path + "/" + name


def _color(v):
    try:
        return int(v, 16) if isinstance(v, str) else int(v)
    except (TypeError, ValueError):
        return 0x4FB3FF


def _read(name):
    path = DIR + "/" + name
    f = path + "/app.json"
    try:
        st = os.stat(f)
        try:
            with open(f) as h:
                info = json.load(h)
            if not isinstance(info, dict):
                raise ValueError
        except ValueError:
            info = {"kind": "game"}
            bad = "ITS APP.JSON IS BROKEN"
        else:
            bad = None
    except OSError:
        return None             # not a package
    info["color"] = _color(info.get("color"))
    try:
        with open(path + "/icon.txt") as h:
            info["icon"] = h.read()
    except (OSError, ValueError):
        info["icon"] = None
    p = Package(name, path, info, (st[1], st[6], st[8]))
    if bad:
        p.error = bad
    return p


def scan():
    """Look at what is installed: {name: Package}. One that has not changed
    is the same object as before."""
    global _found
    try:
        names = os.listdir(DIR)
    except OSError:
        names = ()
    found = {}
    for n in sorted(names):
        if n.startswith(".") or not n.replace("_", "").isalpha() or n != n.lower():
            continue
        p = _read(n)
        if p is None:
            continue
        old = _found.get(n)
        if old is not None and old.stamp == p.stamp:
            p = old
        else:
            forget(n)           # its modules are the old ones
        found[n] = p
    for n in _found:
        if n not in found:
            forget(n)
    _found = found
    return found


def installed(kind=None):
    """The packages of the last scan(), of one kind or all."""
    return [p for p in _found.values() if kind is None or p.kind == kind]


def load(p, module="main"):
    """Import a package's module (it stays imported)."""
    if p.error:
        raise ValueError(p.error)
    if DIR not in sys.path:
        sys.path.append(DIR)    # last: the system's modules come first
    return __import__(p.name + "." + module, None, None, ("*",))


def forget(name):
    """Let go of a package's modules: the next load() reads them again."""
    for m in list(sys.modules):
        if m == name or m.startswith(name + "."):
            del sys.modules[m]
