# The switches for Wi-Fi, the cellular radio and GPS: files that whoever runs
# the hardware goes by, so a switch works without the app too.
#
#   import switches
#   switches.on("wifi")          # is it on?
#   switches.set("gps", False)
#
#   wifi   on unless wifi.off exists (wifi-up), kept over a restart
#   gps    on unless gps.off exists (gpsd.py), kept over a restart. On, it
#          still tracks only while somebody looks (services.py)
#   cell   off unless /run/cell.radio exists (gpsd.py): the radio is off after
#          every start of the phone. It takes itself off when the modem refuses
import os

import sysinfo

KEPT, RAM = "/data/var/", "/run/"
CELL = "/run/cell.radio"


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _touch(path):
    try:
        open(path, "w").close()
    except OSError as e:
        print("switch %s: %r" % (path, e))


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def on(name):
    if name == "cell":
        return _exists(CELL)
    return not (_exists(KEPT + name + ".off") or _exists(RAM + name + ".off"))


def set(name, want):
    if name == "cell":
        _touch(CELL) if want else _remove(CELL)
        return
    if want:
        _remove(KEPT + name + ".off")
        _remove(RAM + name + ".off")
    else:
        _touch((KEPT if sysinfo.storage()["mounted"] else RAM) + name + ".off")
    if name == "wifi":
        # joining takes seconds: not here
        os.system("(setsid /usr/libexec/wifi-up %s </dev/null >/run/wifi.log 2>&1 &)" % ("on" if want else "off"))
    elif name == "gps":
        import gps
        gps._write_cmd("start" if want else "stop")
