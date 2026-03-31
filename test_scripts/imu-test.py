# imu_test.py
import machine
import time
import math
import random

from drivers.imu_mma8452q import MMA8452Q

# Setup I2C on I2C bus 0 with your SDA & SCL pins.
i2c = machine.I2C(0, scl=machine.Pin(21), sda=machine.Pin(20), freq=100000)

# Scan for I2C devices.
print("Scanning I2C devices...")
devices = i2c.scan()
if devices:
    print("I2C devices found:")
    for device in devices:
        print(" - 0x{:02X}".format(device))
else:
    print("No I2C devices found!")

# Instantiate the IMU driver and initialize the device.
imu = MMA8452Q(i2c, address=0x1D)
print("Initializing IMU...")
try:
    imu.initialize()
    print("IMU successfully initialized.")
except Exception as e:
    print("IMU initialization failed:", e)
    raise

# Create buffers to smooth the data and compute variance.
accel_buffer = [0] * 100   # Long-term buffer for variance calculation.
smooth_buffer = [0] * 50   # Short-term smoothing buffer.
buffer_index = 0           # Index for accel_buffer.
smooth_index = 0           # Index for smooth_buffer.
flicker_value = 0          # Holds the "memory" of recent max movement.

print("Starting IMU test loop. Press Ctrl-C to stop.")

while True:
    try:
        # 1. Read acceleration values using the new MMA8452Q driver.
        x, y, z = imu.read_accel_raw()

        # 2. Calculate the raw magnitude deviation.
        #     (Subtracting 1024 simulates a gravity offset from your old code.)
        raw_mag_accel = abs(math.sqrt(x*x + y*y + z*z) - 1024)

        # 3. Smooth out short-term variations.
        smooth_buffer[smooth_index] = raw_mag_accel
        smooth_index = (smooth_index + 1) % len(smooth_buffer)
        mag_accel = sum(smooth_buffer) / len(smooth_buffer)

        # 4. Update the long-term buffer for variance calculation.
        accel_buffer[buffer_index] = mag_accel
        buffer_index = (buffer_index + 1) % len(accel_buffer)
        mean = sum(accel_buffer) / len(accel_buffer)
        variance = sum((v - mean) ** 2 for v in accel_buffer) / len(accel_buffer)

        # 5. Calculate a combined value to simulate "flicker" intensity.
        combined_value = (mag_accel * 100 + variance) / 100
        combined_value = 150 * (combined_value / (combined_value + 50))
        # Debug print to trace combined value:
        print("Combined value:", combined_value)

        # 6. Update flicker value with some memory decay.
        flicker_value = max(flicker_value * 0.95, combined_value)

        # 7. Add a random component.
        random_flicker = random.uniform(0, flicker_value)

        # 8. Convert the flicker value to a brightness percentage (0-100).
        brightness_percent = 100 - random_flicker
        brightness_percent = max(0, min(100, brightness_percent))

        # 9. Print out the IMU and brightness data.
        print("Accel: x={} y={} z={}; brightness_percent={:.2f}"
              .format(x, y, z, brightness_percent))

        time.sleep(0.1)

    except KeyboardInterrupt:
        print("IMU test stopped by user.")
        break
    except Exception as e:
        print("Error reading IMU:", e)
        time.sleep(0.5)
