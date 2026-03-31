# drivers/imu_mma8452q.py  (CircuitPython)
from drivers.i2c_helper import I2CHelper

# ---------------------------------------------------------------------------
# Part 1: Hardware driver for the MMA8452Q chip
# ---------------------------------------------------------------------------
class MMA8452Q:
    """Basic driver for the MMA8452Q accelerometer."""

    WHO_AM_I_REGISTER = 0x0D  # Should read 0x2A for MMA8452Q
    CTRL_REG1         = 0x2A  # Controls active/standby modes, data rate, etc.
    OUT_X_MSB         = 0x01

    def __init__(self, i2c, address=0x1D):
        # Accept either a raw busio.I2C or a pre-wrapped I2CHelper
        self.i2c     = i2c if isinstance(i2c, I2CHelper) else I2CHelper(i2c)
        self.address = address

    def initialize(self):
        """Check WHO_AM_I, then set the device to active mode."""
        device_id = self.read_byte(self.WHO_AM_I_REGISTER)
        if device_id != 0x2A:
            raise Exception("Unexpected MMA8452Q device ID: 0x{:02X}".format(device_id))

        current_ctrl_reg1 = self.read_byte(self.CTRL_REG1)
        self.write_byte(self.CTRL_REG1, current_ctrl_reg1 | 0x01)

    def read_accel_raw(self):
        """Read the 12-bit raw X, Y, Z acceleration values."""
        x_msb = self.read_byte(self.OUT_X_MSB)
        x_lsb = self.read_byte(0x02)
        y_msb = self.read_byte(0x03)
        y_lsb = self.read_byte(0x04)
        z_msb = self.read_byte(0x05)
        z_lsb = self.read_byte(0x06)

        x = ((x_msb << 8) | x_lsb) >> 4
        y = ((y_msb << 8) | y_lsb) >> 4
        z = ((z_msb << 8) | z_lsb) >> 4

        # Convert unsigned 12-bit to signed 12-bit
        if x & 0x0800: x -= 0x1000
        if y & 0x0800: y -= 0x1000
        if z & 0x0800: z -= 0x1000

        return (x, y, z)

    def read_byte(self, register):
        return self.i2c.readfrom_mem(self.address, register, 1)[0]

    def write_byte(self, register, value):
        self.i2c.writeto_mem(self.address, register, bytes([value & 0xFF]))


# ---------------------------------------------------------------------------
# Part 2: Adapter class used by the application
# ---------------------------------------------------------------------------
class IMU:
    # In the default +/-2g range, sensitivity is 1024 counts/g at 12-bit resolution
    COUNTS_PER_G = 1024.0

    def __init__(self, i2c, int_pin, address=0x1D):
        print("[IMU] Initializing MMA8452Q driver...")
        self._sensor = MMA8452Q(i2c if isinstance(i2c, I2CHelper) else I2CHelper(i2c), address)

        try:
            self._sensor.initialize()
            print("[IMU] MMA8452Q Initialized successfully.")
            self._initialized = True
        except Exception as e:
            print(f"[IMU] FATAL: Error initializing MMA8452Q: {e}")
            self._initialized = False

    def read_accel(self):
        """Returns normalized G-forces as (gx, gy, gz)."""
        if not self._initialized:
            return (0.0, 0.0, -1.0)

        raw_x, raw_y, raw_z = self._sensor.read_accel_raw()
        return (raw_x / self.COUNTS_PER_G,
                raw_y / self.COUNTS_PER_G,
                raw_z / self.COUNTS_PER_G)
