# MicroPython wrapper for the iPhone 6's kernel-exposed PMU (D2186) interfaces:
#   - Housekeeping ADC (/sys/bus/iio/devices, the one named apple-d2186-adc)
#   - Baseband power control (/sys/bus/platform/devices/baseband)
#   - PMU GPIOs (/dev/gpiochip1)
#   - RTC (/sys/class/rtc/rtc0) and clean poweroff
#
#   import pmu
#   pmu.adc()                   # dict of ADC readings (raw/scaled)
#   pmu.baseband()              # dict of baseband power/GPIO status
#   pmu.baseband_power(False)   # power down MDM9625M modem/GPS to save battery
#   pmu.gpio(line, out=True)    # open a PMU GPIO on /dev/gpiochip1
#   pmu.poweroff()              # sync, unmount /data, poweroff -f
import os

try:
    import gpio as _gpio
except ImportError:
    _gpio = None

IIO_DIR = "/sys/bus/iio/devices"
ADC_NAME = "apple-d2186-adc"
BB_DIR = "/sys/bus/platform/devices/baseband"
RTC_DIR = "/sys/class/rtc/rtc0"
PMU_GPIOCHIP = "/dev/gpiochip1"


def _read(path, default=None):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def _write(path, text):
    with open(path, "w") as f:
        f.write(text)


def adc():
    """Read all available D2186 ADC channels from /sys/bus/iio/devices/."""
    out = {}
    try:
        devs = sorted(os.listdir(IIO_DIR))
    except OSError:
        return out
    for dev in devs:
        base = IIO_DIR + "/" + dev
        if _read(base + "/name") != ADC_NAME:   # reading a motion sensor starts it
            continue
        try:
            entries = sorted(os.listdir(base))
        except OSError:
            continue
        for name in entries:
            if not name.startswith("in_") or not (name.endswith("_raw") or name.endswith("_input")):
                continue
            val = _read(base + "/" + name)
            if val is None:
                continue
            try:
                num = float(val)
            except ValueError:
                continue
            key = name[3:]
            # Apply scale if present alongside _raw
            if name.endswith("_raw"):
                sc = _read(base + "/" + name[:-4] + "_scale")
                if sc is not None:
                    try:
                        num *= float(sc)
                        key = name[3:-4]
                    except ValueError:
                        pass
            out[key] = num
    return out


def baseband():
    """Return dict of baseband power/GPIO status from apple-baseband sysfs."""
    text = _read(BB_DIR + "/status")
    if not text:
        return None
    out = {}
    for line in text.split("\n"):
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def baseband_power(on):
    """Power the MDM9625M cellular/GPS baseband on (True) or off (False)."""
    _write(BB_DIR + "/control", "on\n" if on else "off\n")


def rtc():
    """Return dict of RTC date/time/since_epoch from /sys/class/rtc/rtc0."""
    out = {}
    for k in ("name", "date", "time", "since_epoch"):
        v = _read(RTC_DIR + "/" + k)
        if v is not None:
            out[k] = v
    return out


def gpio(line, out=True, value=0):
    """Open a PMU GPIO line on /dev/gpiochip1."""
    if _gpio is None:
        raise OSError("gpio module not available")
    return _gpio.Pin(line, out=out, value=value, chip=PMU_GPIOCHIP)


def poweroff():
    """Flush filesystems, unmount /data, and power off the phone cleanly."""
    os.system("sync; umount /data 2>/dev/null; poweroff -f")
