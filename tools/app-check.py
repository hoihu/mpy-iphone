#!/usr/bin/env python3
"""app-check.py REPO NAME: is apps/NAME fit to be a package? Says what is
wrong and ends with 1, or says nothing."""
import ast
import glob
import json
import os
import re
import sys

repo, name = sys.argv[1:]
d = os.path.join(repo, "apps", name)
bad = []
system = {os.path.basename(p)[:-3] for p in glob.glob(repo + "/system/*.py") + glob.glob(repo + "/sdk/*.py")}
builtin = set("""alsa array asyncio binascii bluetooth btree cmath collections cryptolib deflate errno fbdev ffi framebuf gc
gpio hashlib heapq i2c io json machine math micropython network os platform random re select socket ssl struct sys termios
time tls uctypes v4l2 vfs websocket _thread""".split())
if not re.fullmatch("[a-z_]+", name):
    bad.append("the name may have small letters and _ only")
if name in system | builtin | {"apps"}:
    bad.append("the system has a module of that name")
info = {}
try:
    info = json.load(open(d + "/app.json"))
except ValueError as e:
    bad.append("app.json: %s" % e)
if info:
    if info.get("name") != name:
        bad.append('app.json: "name" is not %s' % name)
    if info.get("kind") not in ("game", "app"):
        bad.append('app.json: "kind" is game or app')
    if not re.fullmatch(r"\d+\.\d+\.\d+", info.get("version", "")):
        bad.append('app.json: "version" is three numbers, 1.0.0')
    if not re.fullmatch("[0-9A-Fa-f]{6}", info.get("color", "")):
        bad.append('app.json: "color" is six hex digits')
    if not info.get("title"):
        bad.append('app.json: no "title"')
    src = open(repo + "/system/packages.py").read()
    api, oldest = [int(re.search(r"^%s = (\d+)" % v, src, re.M).group(1)) for v in ("API", "OLDEST")]
    if not isinstance(info.get("api"), int) or not oldest <= info["api"] <= api:
        bad.append('app.json: "api" is %s, the system serves %d to %d' % (info.get("api"), oldest, api))
    if "cpu" in info:
        if info["cpu"] not in ("low", "medium", "high", "full"):
            bad.append('app.json: "cpu" is low, medium, high or full')
        if info.get("api") == 1:
            bad.append('app.json: "cpu" needs "api" 2')


def parse(p):
    try:
        return ast.parse(open(p).read())
    except SyntaxError as e:
        bad.append("%s: line %s: %s" % (os.path.basename(p), e.lineno, e.msg))
        return ast.Module([], [])


def keys(tree, var):
    for n in tree.body:
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == var and isinstance(n.value, ast.Dict):
            return {k.value for k in n.value.keys if isinstance(k, ast.Constant)}
    return set()


files = {os.path.basename(p): parse(p) for p in glob.glob(d + "/*.py")}
if "__init__.py" not in files:
    bad.append("no __init__.py (an empty one)")
want = "Game" if info.get("kind") == "game" else "Main"
top = {getattr(n, "name", None) for n in files.get("main.py", ast.Module([], [])).body}
if want not in top:
    bad.append("main.py has no class %s" % want)
if want == "Game" and "preview" not in top:
    bad.append("main.py has no preview()")

# every module it imports has to be there
for f, tree in files.items():
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods = [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom) and n.level:
            mods = []
            for m in [n.module] if n.module else [a.name for a in n.names]:
                if m + ".py" not in files:
                    bad.append("%s: there is no %s.py here" % (f, m))
        elif isinstance(n, ast.ImportFrom):
            mods = [n.module]
        else:
            continue
        for m in mods:
            if m.split(".")[0] not in system | builtin | {name}:
                bad.append("%s: line %d: no module %s on the phone" % (f, n.lineno, m))

# ... and every sound it names
shared = keys(parse(repo + "/sdk/music.py"), "SOUNDS")
own = keys(files.get("sound.py", ast.Module([], [])), "SOUNDS")
listed = info.get("sounds", [])
for s in listed:
    if s not in shared | own:
        bad.append('app.json: no sound "%s" in sound.py or sdk/music.py' % s)
if len(listed) != len(set(listed)):
    bad.append("app.json: a sound is listed twice")
for s in sorted(own - set(listed)):
    bad.append('sound.py: "%s" is not in app.json' % s)
for f, tree in files.items():
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and "kit" in ast.dump(n.func.value)):
            continue
        at = {"fx": 0, "loop": 1}.get(n.func.attr)      # kit.fx(NAME, ...), kit.loop(SLOT, NAME, ...)
        if at is None or len(n.args) <= at:
            continue
        a = n.args[at]
        if isinstance(a, ast.Constant) and a.value not in listed + ["bip"]:
            bad.append('%s: line %d: the sound "%s" is not in app.json' % (f, n.lineno, a.value))

# an app's icon (system/icons.py): what a line has after its name, N a number,
# C a colour, + any more pairs of numbers
SHAPES = {"tile": "CC?", "disc": "NNNC", "ring": "NNNNC", "arc": "NNNNNNC", "line": "NCNN+", "box": "NNNNNC",
          "poly": "CNNNNNN+", "glow": "NNNC", "day": "NNNCC", "weekday": "NNNCC"}
if os.path.exists(d + "/icon.txt"):
    for i, line in enumerate(open(d + "/icon.txt"), 1):
        a = line.split("#")[0].split()
        if not a:
            continue
        form = SHAPES.get(a[0], "-")
        kinds = "".join("C" if re.fullmatch("[0-9A-Fa-f]{6}", v) and form[k:k + 1] != "N" else
                        "N" if re.fullmatch(r"-?\d+(\.\d+)?", v) else "-" for k, v in enumerate(a[1:]))
        if not re.fullmatch(form.replace("+", "(NN)*"), kinds):
            bad.append("icon.txt: line %d: %s" % (i, line.strip()))
elif info.get("kind") == "app":
    bad.append("no icon.txt, its icon in the launcher (system/icons.py)")

for b in bad:
    print("apps/%s: %s" % (name, b), file=sys.stderr)
sys.exit(bool(bad))
