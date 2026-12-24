# MicroPython haptic driver for the iPhone 6's TI DRV2604 LRA motor
# (i2c-1 @ 0x5a, enable AP GPIO 76).
#
#   import haptic
#   haptic.click()                    # crisp 30 ms tactile tap
#   haptic.double_click()             # two quick taps
#   haptic.buzz(ms=150, strength=0.7) # custom buzz (strength 0.0..1.0)
import asyncio
import time

try:
    import gpio
    import i2c
except ImportError:
    gpio = None
    i2c = None

ADDR = 0x5A
EN_GPIO = 76


class Haptic:
    def __init__(self, bus_id=1, addr=ADDR, en_pin=EN_GPIO):
        self.ok = False
        self.bus = None
        self.en = None
        if gpio is None or i2c is None:
            return
        try:
            self.en = gpio.Pin(en_pin, out=True, value=1)
            time.sleep_ms(5)
            self.bus = i2c.I2C(bus_id)
            self.addr = addr
            # Configure DRV2604 for LRA open-loop unsigned RTP (0x80 = off, 0xFF = max)
            self.bus.writeto_mem(addr, 0x1A, b"\xB6")  # LRA mode
            self.bus.writeto_mem(addr, 0x1D, b"\x89")  # unsigned RTP + LRA open-loop
            self.bus.writeto_mem(addr, 0x20, b"\x36")  # ~175 Hz LRA open-loop period
            self.bus.writeto_mem(addr, 0x16, b"\x60")  # rated voltage
            self.bus.writeto_mem(addr, 0x17, b"\x90")  # overdrive clamp
            self.bus.writeto_mem(addr, 0x01, b"\x40")  # standby until needed
            self.en.value(0)
            self.ok = True
        except OSError:
            self.close()

    def buzz(self, ms=80, strength=0.85):
        if not self.ok:
            return
        # Unsigned RTP: 0x80 is zero, 0xFF is full forward drive
        val = max(0x88, min(0xFF, 0x80 + int(strength * 0x7F)))
        try:
            self.en.value(1)
            self.bus.writeto_mem(self.addr, 0x01, b"\x05")          # RTP mode
            self.bus.writeto_mem(self.addr, 0x02, bytes([val]))     # drive
            time.sleep_ms(ms)
            self.bus.writeto_mem(self.addr, 0x02, b"\x80")          # stop (zero)
            self.bus.writeto_mem(self.addr, 0x01, b"\x40")          # standby
            self.en.value(0)
        except OSError:
            pass

    async def abuzz(self, ms=80, strength=0.85):
        if not self.ok:
            return
        val = max(0x88, min(0xFF, 0x80 + int(strength * 0x7F)))
        try:
            self.en.value(1)
            self.bus.writeto_mem(self.addr, 0x01, b"\x05")
            self.bus.writeto_mem(self.addr, 0x02, bytes([val]))
            await asyncio.sleep_ms(ms)
            self.bus.writeto_mem(self.addr, 0x02, b"\x80")
            self.bus.writeto_mem(self.addr, 0x01, b"\x40")
            self.en.value(0)
        except OSError:
            pass

    def click(self):
        self.buzz(35, 1.0)

    def double_click(self):
        self.buzz(35, 1.0)
        time.sleep_ms(70)
        self.buzz(35, 1.0)

    def close(self):
        if self.bus:
            try:
                self.bus.close()
            except Exception:
                pass
            self.bus = None
        if self.en:
            try:
                self.en.value(0)
                self.en.close()
            except Exception:
                pass
            self.en = None
        self.ok = False


_default = None


def _get():
    global _default
    if _default is None:
        _default = Haptic()
    return _default


def buzz(ms=80, strength=0.75):
    _get().buzz(ms, strength)


def click():
    _get().click()


def double_click():
    _get().double_click()


async def abuzz(ms=80, strength=0.75):
    await _get().abuzz(ms, strength)
