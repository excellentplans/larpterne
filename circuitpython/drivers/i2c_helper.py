# drivers/i2c_helper.py
# Wraps CircuitPython's busio.I2C to provide a MicroPython-compatible
# writeto / writeto_mem / readfrom_mem interface with automatic bus locking.

class I2CHelper:
    """Thin compatibility wrapper around CircuitPython busio.I2C."""

    def __init__(self, i2c):
        self._i2c = i2c

    def _lock(self):
        while not self._i2c.try_lock():
            pass

    def _unlock(self):
        self._i2c.unlock()

    def writeto(self, addr, data):
        self._lock()
        try:
            self._i2c.writeto(addr, bytes(data))
        finally:
            self._unlock()

    def writeto_mem(self, addr, reg, data):
        """Write bytes to a register on an I2C device."""
        self._lock()
        try:
            buf = bytes([reg]) + bytes(data)
            self._i2c.writeto(addr, buf)
        finally:
            self._unlock()

    def readfrom_mem(self, addr, reg, nbytes):
        """Read nbytes from a register on an I2C device."""
        self._lock()
        try:
            self._i2c.writeto(addr, bytes([reg]), stop=False)
            buf = bytearray(nbytes)
            self._i2c.readfrom_into(addr, buf)
            return buf
        finally:
            self._unlock()
