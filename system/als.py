# MicroPython driver for the iPhone 6 CT819 (ams TSL2581) Ambient Light Sensor
# at I2C address 0x29 on i2c-2 pins (AP GPIOs 65=SCL, 64=SDA).
#
#   import als
#   lux = als.lux()          # float lux or None
#   ch0, ch1 = als.raw()     # (broadband, ir) 16-bit counts
import time

try:
    import gpio
except ImportError:
    gpio = None

ADDR = 0x29
PIN_SCL = 65
PIN_SDA = 64
CMD = 0x80


class _SoftI2C:
    def __init__(self, scl=PIN_SCL, sda=PIN_SDA):
        self.scl_n, self.sda_n = scl, sda
        self.scl_p = self.sda_p = None

    def _set(self, attr, pin_n, high):
        p = getattr(self, attr)
        if p:
            p.close()
        setattr(self, attr, gpio.Pin(pin_n, out=False) if high else gpio.Pin(pin_n, out=True, value=0))

    def scl_hi(self): self._set("scl_p", self.scl_n, True)
    def scl_lo(self): self._set("scl_p", self.scl_n, False)
    def sda_hi(self): self._set("sda_p", self.sda_n, True)
    def sda_lo(self): self._set("sda_p", self.sda_n, False)

    def start(self):
        self.sda_hi(); self.scl_hi(); self.sda_lo(); self.scl_lo()

    def stop(self):
        self.sda_lo(); self.scl_hi(); self.sda_hi()

    def write_byte(self, b):
        for i in range(7, -1, -1):
            if (b >> i) & 1:
                self.sda_hi()
            else:
                self.sda_lo()
            self.scl_hi(); self.scl_lo()
        self.sda_hi(); self.scl_hi()
        ack = (self.sda_p.value() == 0)
        self.scl_lo()
        return ack

    def read_byte(self, ack_out):
        self.sda_hi()
        v = 0
        for _ in range(8):
            self.scl_hi()
            v = (v << 1) | self.sda_p.value()
            self.scl_lo()
        if ack_out:
            self.sda_lo()
        else:
            self.sda_hi()
        self.scl_hi(); self.scl_lo()
        self.sda_hi()
        return v

    def read_reg(self, addr, reg):
        self.start()
        if not self.write_byte(addr << 1):
            self.stop(); return None
        if not self.write_byte(reg):
            self.stop(); return None
        self.start()
        if not self.write_byte((addr << 1) | 1):
            self.stop(); return None
        v = self.read_byte(False)
        self.stop()
        return v

    def write_reg(self, addr, reg, val):
        self.start()
        ok = self.write_byte(addr << 1) and self.write_byte(reg) and self.write_byte(val)
        self.stop()
        return ok

    def close(self):
        if self.scl_p:
            self.scl_p.close(); self.scl_p = None
        if self.sda_p:
            self.sda_p.close(); self.sda_p = None


class ALS:
    def __init__(self):
        self.ready = False
        self.chip_id = None
        if gpio is None:
            return
        bus = _SoftI2C()
        try:
            cid = bus.read_reg(ADDR, CMD | 0x12)
            if cid is not None:
                self.chip_id = cid
                bus.write_reg(ADDR, CMD | 0x00, 0x03)  # power on + ADC enable
                bus.write_reg(ADDR, CMD | 0x01, 0xDB)  # ~100 ms integration
                bus.write_reg(ADDR, CMD | 0x07, 0x01)  # 8x gain
                self.ready = True
        except OSError:
            pass
        finally:
            bus.close()

    def raw(self):
        if not self.ready:
            return None
        bus = _SoftI2C()
        try:
            l0 = bus.read_reg(ADDR, CMD | 0x14)
            h0 = bus.read_reg(ADDR, CMD | 0x15)
            l1 = bus.read_reg(ADDR, CMD | 0x16)
            h1 = bus.read_reg(ADDR, CMD | 0x17)
            if None in (l0, h0, l1, h1):
                return None
            return (l0 | (h0 << 8), l1 | (h1 << 8))
        except OSError:
            return None
        finally:
            bus.close()

    def lux(self):
        r = self.raw()
        if r is None:
            return None
        ch0, ch1 = r
        if ch0 == 0:
            return 0.0
        # TSL2581 piecewise lux approximation (8x gain, 100 ms integration)
        ratio = ch1 / ch0
        if ratio <= 0.30:
            val = 0.0304 * ch0 - 0.062 * ch0 * (ratio ** 1.4)
        elif ratio <= 0.38:
            val = 0.0224 * ch0 - 0.031 * ch1
        elif ratio <= 0.45:
            val = 0.0128 * ch0 - 0.0153 * ch1
        elif ratio <= 0.54:
            val = 0.00146 * ch0 - 0.00112 * ch1
        else:
            val = 0.0
        return max(0.0, val)


_default = None


def _get():
    global _default
    if _default is None:
        _default = ALS()
    return _default


def raw():
    return _get().raw()


def lux():
    return _get().lux()
