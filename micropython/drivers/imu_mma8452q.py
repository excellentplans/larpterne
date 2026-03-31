# drivers/imu_mma8452q.py

# ---------------------------------------------------------------------------
# Part 1: hardware driver for the MMA8452Q chip
# ---------------------------------------------------------------------------
class MMA8452Q:
    """
    Basic driver for the MMA8452Q accelerometer.
    This sets the device to active mode and provides
    methods to read raw acceleration data.
    """

    WHO_AM_I_REGISTER = 0x0D  # Should read 0x2A for MMA8452Q
    CTRL_REG1 = 0x2A         # Controls active/standby modes, data rate, etc.

    # Data registers for X/Y/Z (MSB/LSB)
    OUT_X_MSB = 0x01
    # ... (other registers)

    def __init__(self, i2c, address=0x1D):
        self.i2c = i2c
        self.address = address

    def initialize(self):
        """
        Check WHO_AM_I, then set the device to active mode.
        Raise an exception if the device ID is incorrect.
        """
        device_id = self.read_byte(self.WHO_AM_I_REGISTER)
        if device_id != 0x2A:
            raise Exception("Unexpected MMA8452Q device ID: 0x{:02X}".format(device_id))

        # Read CTRL_REG1, set it to active mode by setting bit 0 (0x01).
        current_ctrl_reg1 = self.read_byte(self.CTRL_REG1)
        self.write_byte(self.CTRL_REG1, current_ctrl_reg1 | 0x01)

    def read_accel_raw(self):
        """
        Read the 12-bit raw X, Y, Z acceleration values from the MMA8452Q.
        :return: (x, y, z) in signed 12-bit integer form
        """
        x_msb = self.read_byte(self.OUT_X_MSB)
        x_lsb = self.read_byte(0x02) # OUT_X_LSB
        y_msb = self.read_byte(0x03) # OUT_Y_MSB
        y_lsb = self.read_byte(0x04) # OUT_Y_LSB
        z_msb = self.read_byte(0x05) # OUT_Z_MSB
        z_lsb = self.read_byte(0x06) # OUT_Z_LSB

        # Combine MSB and LSB
        x = ((x_msb << 8) | x_lsb) >> 4
        y = ((y_msb << 8) | y_lsb) >> 4
        z = ((z_msb << 8) | z_lsb) >> 4

        # Convert from unsigned 12-bit to signed 12-bit
        if x & 0x0800: x -= 0x1000
        if y & 0x0800: y -= 0x1000
        if z & 0x0800: z -= 0x1000

        return (x, y, z)

    def read_byte(self, register):
        return self.i2c.readfrom_mem(self.address, register, 1)[0]

    def write_byte(self, register, value):
        self.i2c.writeto_mem(self.address, register, bytes([value & 0xFF]))


# ---------------------------------------------------------------------------
# Part 2: The Adapter Class that the application uses.
# This provides the simple interface the rest of the code expects.
# ---------------------------------------------------------------------------
class IMU:
    # In the default +/-2g range, the MMA8452Q's sensitivity at 12-bit
    # resolution is 1024 counts per g. We use this to scale the raw data.
    COUNTS_PER_G = 1024.0

    def __init__(self, i2c, int_pin, address=0x1D):
        """
        Initializes the IMU by wrapping the real MMA8452Q driver.
        """
        print(f"[IMU] Initializing MMA8452Q driver...")
        # Create an instance of the real driver
        self._sensor = MMA8452Q(i2c, address)
        
        try:
            # Call the real driver's initialize method
            self._sensor.initialize()
            print("[IMU] MMA8452Q Initialized successfully.")
            self._initialized = True
        except Exception as e:
            print(f"[IMU] FATAL: Error initializing MMA8452Q: {e}")
            self._initialized = False

    def read_accel(self):
        """
        Reads data from the sensor and returns it in normalized G-forces,
        matching the format required by NormalMode.
        """
        if not self._initialized:
            # Return a default value if the sensor failed to start
            return (0.0, 0.0, -1.0)

        # 1. Read the raw integer values from the real driver
        raw_x, raw_y, raw_z = self._sensor.read_accel_raw()

        # 2. Convert raw values to G's by dividing by the sensor's sensitivity
        g_x = raw_x / self.COUNTS_PER_G
        g_y = raw_y / self.COUNTS_PER_G
        g_z = raw_z / self.COUNTS_PER_G

        # 3. Return the normalized data in the expected format
        return (g_x, g_y, g_z)