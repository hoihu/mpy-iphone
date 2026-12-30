#!/usr/bin/env python3
"""Which iPhone is which, and who is using it. Standard library only.

tools/phone.sh is the command to type; this is its memory, and what the other
tools ask before they touch a phone. The list, the claims and a log are kept
on this computer, in ~/.config/mpy-iphone (MPY_PHONES_DIR), for all checkouts
together and outside of them: serial numbers do not belong in a repository,
and a phone that is off, in DFU mode or erased can still be told by its ECID.

For the tools (env.sh):
    phones.py pick [--claim WHY] [--serial S] [--unlisted]
                                    the phone to talk to, as shell variables
    phones.py dfu WHY [ARGS...]     the --ecid to start, if ARGS have none
    phones.py identity N            what the phone keeps in /data/identity.json
    phones.py hold PORT CMD...      CMD, once nobody else is on that serial port
"""
import contextlib
import fcntl
import hashlib
import json
import os
import shlex
import subprocess
import sys
import time

DIR = os.environ.get("MPY_PHONES_DIR") or os.path.expanduser("~/.config/mpy-iphone")
ORCHARD = os.environ.get("ORCHARD") or os.path.expanduser("~/.local/bin/orchard")
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEEP = 30 * 60          # a claim ends this long after its owner's last use
KEYS = ("colour", "gb", "serial", "ecid", "imei")
# What Apple's factory data (DClr) says of the case, and what one would call it
COLOURS = {"b4b5b9": "black", "d7d9d8": "silver", "e1ccb5": "gold"}


def die(text):
    sys.exit("phone: " + text)


def note(text):
    print("phone: " + text, file=sys.stderr)


# --- the files ---------------------------------------------------------------

def load(name):
    path = os.path.join(DIR, name + ".json")
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except ValueError as e:
        die("%s is damaged (%s); mend it by hand" % (path, e))


def save(name, data):
    path = os.path.join(DIR, name + ".json")
    with open(path + ".new", "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(path + ".new", path)


@contextlib.contextmanager
def locked():
    """One tool at a time reads and changes the files."""
    os.makedirs(DIR, mode=0o700, exist_ok=True)
    with open(os.path.join(DIR, "lock"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def hold(port, wait=600):
    """Wait until no other tool is on this serial port, then keep it for this
    process. Two at once break each other: a command begins with a Ctrl-C,
    which ends whatever the other one had running on the phone."""
    os.makedirs(DIR, mode=0o700, exist_ok=True)
    fd = os.open(os.path.join(DIR, "port-" + os.path.basename(port)), os.O_RDWR | os.O_CREAT, 0o600)
    start, told = time.time(), False
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if time.time() - start > wait:
                die("another tool has been on %s for %s" % (port, span(wait)))
            if not told and time.time() - start > 2:
                told = True
                note("waiting for another tool that is on %s" % port)
            time.sleep(0.1)
    os.set_inheritable(fd, True)
    return fd


def log(text):
    with open(os.path.join(DIR, "log"), "a") as f:
        f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M"), text))


# --- which phone -------------------------------------------------------------

def ecid_of(text):
    try:
        return "%016x" % int(text, 16)
    except (TypeError, ValueError):
        return None


def unit_of(serial):
    """The ID Orchard's Linux shows on USB in place of the serial number."""
    return hashlib.sha256(("orchard-" + serial).encode()).hexdigest()[:12]


def find(phones, name):
    """A phone's number, from that or its colour, serial number or ECID."""
    if name in phones:
        return name
    hits = [n for n, p in phones.items()
            if name.lower() in (p.get("colour", "").lower(), p.get("serial", "").lower())
            or p.get("ecid") and ecid_of(name) == p["ecid"]]
    if len(hits) == 1:
        return hits[0]
    die("%s phone is called '%s' (tools/phone.sh list)" % ("more than one" if hits else "no", name))


def who(phones, n):
    colour = phones.get(n, {}).get("colour")
    return "phone %s%s" % (n, " (%s)" % colour if colour else "")


def devices(phones):
    """What is on USB, each with "n", its number in the list (None: not in it)."""
    try:
        out = subprocess.run([ORCHARD, "devices", "--json"], capture_output=True, text=True, timeout=30).stdout
        found = json.loads(out).get("devices", [])
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []
    for d in found:
        ecid, unit = ecid_of(d.get("ecid")), d.get("unit")
        d["n"] = next((n for n, p in phones.items() if ecid and p.get("ecid") == ecid
                       or unit and p.get("serial") and unit_of(p["serial"]) == unit), None)
    return found


def seen(phones, found):
    return ", ".join("%s at %s" % (who(phones, d["n"]) if d["n"] else "one that is not in the list", d.get("location"))
                     for d in found)


# --- claims ------------------------------------------------------------------

def me():
    def git(*args):
        return subprocess.run(["git", "-C", REPO, *args], capture_output=True, text=True).stdout.strip()
    return {"thread": os.environ.get("T3CODE_THREAD_ID", ""), "tree": REPO, "branch": git("branch", "--show-current")}


def mine(claim):
    """The same thread, whatever its checkout; or the same worktree, which a
    thread shares only with its own helpers. The main checkout is everybody's."""
    o, thread = claim["owner"], os.environ.get("T3CODE_THREAD_ID", "")
    if thread and o["thread"] == thread:
        return True
    return o["tree"] == REPO and (os.path.isfile(os.path.join(REPO, ".git")) or not (thread and o["thread"]))


def live(claims):
    return {n: c for n, c in claims.items() if c["until"] > time.time()}


def span(s):
    s = max(0, int(s))
    return "%d min" % (s // 60) if s < 7200 else "%.1f h" % (s / 3600)


def owner(c):
    o = c["owner"]
    return "%s%s" % (o["branch"] or o["tree"], ", thread " + o["thread"] if o["thread"] else "")


def about(c):
    now = time.time()
    return "%s; by %s; since %s, last used %s ago, ends in %s" % (
        c["why"], owner(c), time.strftime("%H:%M", time.localtime(c["since"])), span(now - c["used"]), span(c["until"] - now))


def claim(phones, n, why, keep=KEEP, force=None, rename=False):
    """Take phone n or go on with it; ends the program if it is another's."""
    with locked():
        claims, now = load("claims"), time.time()
        old = claims.get(n)
        busy = old if n in live(claims) else None
        if busy and not mine(busy) and not force:
            taken = busy.get("took")
            die("%s is in use: %s\n" % (who(phones, n), about(busy))
                + ("  It was taken over from %s: %s\n" % (taken["from"], taken["reason"]) if taken else "")
                + "  Use another phone, wait, or ask that thread. Only if it is abandoned:\n"
                + "  tools/phone.sh claim %s 'WHAT FOR' --force 'WHY IT IS ABANDONED'" % n)
        if busy and mine(busy):
            busy.update(used=now, until=max(busy["until"], now + keep))
            if rename:
                busy["why"] = why
        else:
            claims[n] = {"owner": me(), "why": why, "since": now, "used": now, "until": now + keep}
            if busy:
                claims[n]["took"] = {"from": owner(busy), "reason": force}
                note("%s taken over from %s" % (who(phones, n), owner(busy)))
            log("%s claimed by %s: %s%s" % (n, owner(claims[n]), why,
                " (BY FORCE from %s: %s)" % (owner(busy), force) if busy else ""))
        save("claims", claims)


def wanted(phones):
    """The phone that was named, or else the one this thread has claimed.
    "only" (provision.sh): neither, the one that is connected."""
    name = os.environ.get("MPY_PHONE")
    if name == "only":
        return None
    if name:
        return find(phones, name)
    held = [n for n, c in live(load("claims")).items() if mine(c) and n in phones]
    return held[0] if len(held) == 1 else None


# --- commands ----------------------------------------------------------------

def option(args, name, value=True):
    """Take --name [VALUE] out of args."""
    if name not in args:
        return None
    i = args.index(name)
    if not value:
        args.pop(i)
        return True
    if i + 1 >= len(args) or not args[i + 1].strip():
        die("%s needs a value" % name)
    v = args[i + 1]
    del args[i:i + 2]
    return v


def cmd_pick(phones, args):
    why, serial, unlisted = option(args, "--claim"), option(args, "--serial"), option(args, "--unlisted", False)
    d = {}
    if serial:                          # over Wi-Fi: the phone has said it
        n = next((n for n, p in phones.items() if p.get("serial") == serial), None)
        if os.environ.get("MPY_PHONE") and find(phones, os.environ["MPY_PHONE"]) != n:
            die("the phone at that address is %s, not %s" % (who(phones, n) if n else "not in the list", os.environ["MPY_PHONE"]))
    else:
        everything = devices(phones)
        found = [d for d in everything if d.get("mode") == "linux"]
        n = None if unlisted else wanted(phones)
        if unlisted:
            found = [d for d in found if d["n"] is None]
        elif n:
            here = [d for d in found if d["n"] == n]
            if not here:
                other = [d.get("mode") for d in everything if d["n"] == n]
                die("%s does not run Linux on USB%s. %s" % (who(phones, n), " (it is in %s mode)" % other[0] if other else "",
                    "There is: %s. MPY_PHONE=N names another" % seen(phones, found) if found else "Is it on, and on the cable?"))
            found = here
        if not found:
            die("no %sphone runs Linux on USB (is it booted? see `orchard devices`)" % ("new " if unlisted else ""))
        if len(found) > 1:
            die("more than one phone is connected: %s.\n  Say which: MPY_PHONE=N before the command, or first tools/phone.sh claim N 'WHAT FOR'" % seen(phones, found))
        d = found[0]
        n = d["n"]
    if n is None:
        if not unlisted:
            note("this phone is not in the list yet: tools/phone.sh add")
    elif why:
        claim(phones, n, why)
    else:
        c = live(load("claims")).get(n)
        if c and mine(c):
            claim(phones, n, c["why"])
        elif c:
            note("%s is in use by somebody else, change nothing on it: %s" % (who(phones, n), about(c)))
    for k, v in (("PHONE", n), ("PHONE_LOCATION", d.get("location")), ("PHONE_PORT", d.get("serial_port"))):
        print("%s=%s" % (k, shlex.quote(v or "")))


def cmd_dfu(phones, args):
    why, args = args[0], args[1:]
    given = next((a[7:] or None for a in args if a.startswith("--ecid=")), None)
    if "--ecid" in args[:-1]:
        given = args[args.index("--ecid") + 1]
    waiting = [d for d in devices(phones) if d.get("mode") == "dfu"]
    ecid = ecid_of(given)
    if not given:
        n = wanted(phones)
        if n:
            ecid = phones[n].get("ecid") or die("the ECID of %s is not known; give it with --ecid" % who(phones, n))
        elif len(waiting) == 1:
            ecid = ecid_of(waiting[0].get("ecid"))
        elif len(phones) > 1:
            die("which phone is to start? MPY_PHONE=N before the command, or first tools/phone.sh claim N 'WHAT FOR'")
    n = next((n for n, p in phones.items() if ecid and p.get("ecid") == ecid), None)
    if n:
        claim(phones, n, why)
        note("starting %s" % who(phones, n))
    for d in waiting:
        if ecid and ecid_of(d.get("ecid")) != ecid:
            note("%s is in DFU mode, but is not the one to start" % (who(phones, d["n"]) if d["n"] else "a phone with ECID %s" % d.get("ecid")))
    if ecid and not given:
        print("--ecid " + ecid)


def cmd_list(phones, args):
    claims, found = live(load("claims")), devices(phones)
    if "--json" in args:
        return print(json.dumps({"phones": phones, "claims": claims, "devices": found}, indent=1, ensure_ascii=False))
    if not phones:
        print("The list is empty: tools/phone.sh add, with a phone on USB.")
    for n in sorted(phones, key=lambda n: (len(n), n)):
        p = phones[n]
        d = next((d for d in found if d["n"] == n), None)
        print("%s  %s, %s GB, %s" % (n, p.get("colour", "colour?"), p.get("gb", "?"),
              "%s on USB at %s" % ({"linux": "running", "dfu": "in DFU mode"}.get(d["mode"], d["mode"]), d.get("location")) if d else "not on USB"))
        print("   serial %s, ECID %s%s" % (p.get("serial", "?"), p.get("ecid", "?"), ", IMEI " + p["imei"] if p.get("imei") else ""))
        for i, t in enumerate(p.get("notes", []), 1):
            print("   note %d: %s" % (i, t))
        c = claims.get(n)
        print("   " + (("YOURS: " if mine(c) else "IN USE: ") + about(c) if c else "free"))
    for d in found:
        if d["n"] is None:
            print("?  not in the list, %s at %s%s" % (d.get("mode"), d.get("location"),
                  ": tools/phone.sh add" if d.get("mode") == "linux" else ", ECID %s" % d["ecid"] if d.get("ecid") else ""))


def cmd_claim(phones, args):
    keep, force = option(args, "--for"), option(args, "--force")
    if len(args) < 2:
        die("claim N 'WHAT FOR' [--for 3h] [--force 'WHY']")
    seconds = KEEP
    if keep:
        try:
            seconds = float(keep[:-1]) * {"m": 60, "h": 3600}[keep[-1]]
        except (KeyError, ValueError):
            die("--for takes 45m or 3h, not '%s'" % keep)
    n = find(phones, args[0])
    claim(phones, n, " ".join(args[1:]), seconds, force, rename=True)
    print("%s is yours; without use it is free again in %s" % (who(phones, n), span(seconds)))
    for i, t in enumerate(phones[n].get("notes", []), 1):
        print("   note %d: %s" % (i, t))


def cmd_release(phones, args):
    with locked():
        claims = load("claims")
        for n in [find(phones, a) for a in args] or [n for n, c in claims.items() if mine(c)]:
            c = live(claims).get(n)
            if c and not mine(c):
                die("%s is not yours: %s" % (who(phones, n), about(c)))
            if claims.pop(n, None):
                log("%s released" % n)
                print("%s is free" % who(phones, n))
        save("claims", claims)


def values(args):
    out = {}
    for a in args:
        k, eq, v = a.partition("=")
        if not eq or k not in KEYS:
            die("'%s': it takes %s" % (a, ", ".join(k + "=..." for k in KEYS)))
        if k == "ecid" and v:
            v = ecid_of(v) or die("'%s' is no ECID" % v)
        if k == "colour":
            v = COLOURS.get(v, v)
        out[k] = v
    return out


def change(n, new):
    """Write facts about phone n (None: the one they fit, or a new one)."""
    with locked():
        phones = load("phones")
        for k in ("serial", "ecid"):
            same = [m for m, p in phones.items() if new.get(k) and p.get(k) == new[k]]
            if same and n not in (None, same[0]):
                die("that %s belongs to %s" % (k, who(phones, same[0])))
            n = n or (same[0] if same else None)
        if n is None:
            n = str(max([int(m) for m in phones if m.isdigit()] or [0]) + 1)
        p = phones.setdefault(n, {"notes": []})
        for k in ("serial", "ecid"):
            if new.get(k) and p.get(k) and p[k] != new[k]:
                die("%s has another %s: %s" % (who(phones, n), k, p[k]))
        p.update({k: v for k, v in new.items() if v})
        save("phones", phones)
    return n


def cmd_add(phones, args):              # prints the number
    n = args.pop(0) if args and "=" not in args[0] else None
    if n and not n.isdigit():
        die("a new phone's name is a number, as on its label")
    print(change(n, values(args)))


def cmd_set(phones, args):
    if len(args) < 2:
        die("set N colour=... (%s)" % ", ".join(KEYS))
    change(find(phones, args[0]), values(args[1:]))


def cmd_note(phones, args):
    drop = option(args, "--drop")
    if not args or not (drop or args[1:]):
        die("note N 'TEXT', or note N --drop 1")
    n = find(phones, args[0])
    with locked():
        phones = load("phones")
        notes = phones[n].setdefault("notes", [])
        if drop:
            if not (drop.isdigit() and 0 < int(drop) <= len(notes)):
                die("%s has no note %s" % (who(phones, n), drop))
            print("dropped: " + notes.pop(int(drop) - 1))
        else:
            notes.append(" ".join(args[1:]))
        save("phones", phones)


def cmd_hold(phones, args):
    hold(args[0])
    os.execvp(args[1], args[1:])


def cmd_identity(phones, args):
    n = find(phones, args[0])
    print(json.dumps(dict(phones[n], number=n), ensure_ascii=False))


def main():
    cmd, args = (sys.argv[1:2] or ["list"])[0], sys.argv[2:]
    run = globals().get("cmd_" + cmd)
    if not run:
        die("what is '%s'? (tools/phone.sh help)" % cmd)
    run(load("phones"), args)


if __name__ == "__main__":
    main()
