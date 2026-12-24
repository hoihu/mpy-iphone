# MicroPython driver for the iPhone 6 rear True Tone dual-LED flashlight
# (TI LM3564 @ 0x63 on ISP_I2C0 AP GPIOs 187=SCL, 186=SDA, HWEN=GPIO 8).
#
#   import torch
#   torch.on(0.5, mode="dual")   # "dual" | "cool" | "warm"
#   torch.set(cool=0.6, warm=0.3)
#   torch.off()
import time

try:
    import gpio
except ImportError:
    gpio = None

ADDR = 0x63
PIN_EN = 8
PIN_SCL = 187
PIN_SDA = 186
MAX_REG = 0x50  # safe continuous torch current cap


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

    def write_reg(self, addr, reg, val):
        self.start()
        ok = self.write_byte(addr << 1) and self.write_byte(reg) and self.write_byte(val)
        self.stop()
        return ok

    def close(self):
        if self.scl_p:
            self.scl_p.close()
            self.scl_p = None
        if self.sda_p:
            self.sda_p.close()
            self.sda_p = None


class Torch:
    def __init__(self):
        self.en = None
        self.is_on = False

    def set(self, cool=0.0, warm=0.0):
        """Set cool (LED1) and warm (LED2) torch brightness in 0.0..1.0."""
        if gpio is None:
            return
        cool = min(1.0, max(0.0, cool))
        warm = min(1.0, max(0.0, warm))
        if cool <= 0.0 and warm <= 0.0:
            self.off()
            return
        try:
            if self.en is None:
                self.en = gpio.Pin(PIN_EN, out=True, value=1)
                time.sleep_ms(6)
            else:
                self.en.value(1)
            bus = _SoftI2C()
            try:
                en_bits = 0xE2  # bits[7:5]=111, mode=10 (Torch)
                if cool > 0.0:
                    bus.write_reg(ADDR, 0x05, max(1, int(cool * MAX_REG)))
                    en_bits |= 0x04
                if warm > 0.0:
                    bus.write_reg(ADDR, 0x06, max(1, int(warm * MAX_REG)))
                    en_bits |= 0x08
                bus.write_reg(ADDR, 0x01, en_bits)
                self.is_on = True
            finally:
                bus.close()
        except OSError:
            pass

    def on(self, brightness=0.5, mode="dual"):
        if mode == "cool":
            self.set(cool=brightness, warm=0.0)
        elif mode == "warm":
            self.set(cool=0.0, warm=brightness)
        else:
            self.set(cool=brightness, warm=brightness)

    def off(self):
        if gpio is None:
            return
        try:
            if self.en is not None:
                bus = _SoftI2C()
                try:
                    bus.write_reg(ADDR, 0x01, 0xE0)
                finally:
                    bus.close()
                self.en.value(0)
                self.en.close()
                self.en = None
        except OSError:
            pass
        self.is_on = False


_default = None


def _get():
    global _default
    if _default is None:
        _default = Torch()
    return _default


def set(cool=0.0, warm=0.0):
    _get().set(cool=cool, warm=warm)


def on(brightness=0.5, mode="dual"):
    _get().on(brightness=brightness, mode=mode)


def off():
    _get().off()
