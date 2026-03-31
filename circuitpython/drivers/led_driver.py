# drivers/led_driver.py  (CircuitPython)
import asyncio
import busio
from drivers.i2c_helper import I2CHelper

class TLC59116:
    # ───── Register map constants
    _MODE1       = 0x00
    _MODE2       = 0x01
    _PWM_BASE    = 0x02   # 0x02 .. 0x11  (16 × PWM)
    _LEDOUT_BASE = 0x14   # 0x14 .. 0x17  (4 × LEDOUT)

    NUM_FLAME_LEDS = 12
    NUM_SIDES      = 2
    LEDS_PER_SIDE  = NUM_FLAME_LEDS // NUM_SIDES  # 6

    def __init__(self, i2c, addr=0x60):
        # Accept either a raw busio.I2C or a pre-wrapped I2CHelper
        self.i2c  = i2c if isinstance(i2c, I2CHelper) else I2CHelper(i2c)
        self.addr = addr
        self._channel_brightness = [0] * 16
        self._write_buffer = bytearray(17)  # Pre-allocated for performance

        # Logical Flame LED index → Physical TLC59116 channel
        # Front (logical 0-5)  bottom-to-top: physical 0..5
        # Back  (logical 6-11) bottom-to-top: physical 15..10
        self.flame_led_to_channel = [0, 1, 2, 3, 4, 5, 15, 14, 13, 12, 11, 10]

    async def init(self):
        # MODE1: Normal operation
        self.i2c.writeto_mem(self.addr, self._MODE1, b'\x00')
        # MODE2: Totem-pole output structure
        self.i2c.writeto_mem(self.addr, self._MODE2, b'\x00')
        # LEDOUT0..3: All LED channels individually controlled by their PWMx register
        for reg_offset in range(4):
            self.i2c.writeto_mem(self.addr, self._LEDOUT_BASE + reg_offset, b'\xAA')
        await self.set_all_physical_channels(0)
        await asyncio.sleep(0.001)

    async def set_physical_channel(self, channel_index: int, brightness: int):
        """Sets the brightness of a single physical TLC59116 channel."""
        if not 0 <= channel_index <= 15:
            raise ValueError("Physical channel index must be 0-15")
        brightness = max(0, min(255, int(brightness)))

        if self._channel_brightness[channel_index] != brightness:
            self._channel_brightness[channel_index] = brightness
            self.i2c.writeto_mem(self.addr, self._PWM_BASE + channel_index, bytes([brightness]))
        await asyncio.sleep(0)  # Yield to scheduler

    async def set_all_physical_channels(self, brightness: int):
        """Sets all 16 physical channels to the same brightness in a single bulk write."""
        brightness = max(0, min(255, int(brightness)))

        for i in range(16):
            self._channel_brightness[i] = brightness

        # Auto-increment bit set in the register address byte
        self._write_buffer[0] = 0x80 | self._PWM_BASE
        for i in range(16):
            self._write_buffer[i + 1] = brightness

        self.i2c.writeto(self.addr, self._write_buffer)
        await asyncio.sleep(0)

    async def set_flame_led(self, flame_led_index: int, brightness: int):
        """Sets a single flame LED's brightness by its logical index (0-11)."""
        if not 0 <= flame_led_index < self.NUM_FLAME_LEDS:
            raise ValueError(f"Flame LED index must be 0-{self.NUM_FLAME_LEDS - 1}")

        physical_channel = self.flame_led_to_channel[flame_led_index]
        await self.set_physical_channel(physical_channel, brightness)

    async def set_flame_sides_brightness(self, brightness_sides_array: list):
        """
        Sets the brightness for all flame LEDs using a single efficient bulk
        I2C write instead of 12 separate transactions.
        """
        if not isinstance(brightness_sides_array, (list, tuple)) or len(brightness_sides_array) != self.NUM_SIDES:
            raise ValueError(f"Input must be a list/tuple of {self.NUM_SIDES} elements (sides).")

        for side_index, side_brightness_list in enumerate(brightness_sides_array):
            if not isinstance(side_brightness_list, (list, tuple)) or len(side_brightness_list) != self.LEDS_PER_SIDE:
                raise ValueError(f"Side {side_index} must have {self.LEDS_PER_SIDE} brightness values.")

            for led_on_side_index, brightness in enumerate(side_brightness_list):
                logical_flame_index = (side_index * self.LEDS_PER_SIDE) + led_on_side_index
                physical_channel = self.flame_led_to_channel[logical_flame_index]
                self._channel_brightness[physical_channel] = max(0, min(255, int(brightness)))

        self._write_buffer[0] = 0x80 | self._PWM_BASE
        for i in range(16):
            self._write_buffer[i + 1] = self._channel_brightness[i]

        self.i2c.writeto(self.addr, self._write_buffer)
        await asyncio.sleep(0)

    async def flash_all_physical(self, high: int = 255, low: int = 20, duration_ms: int = 300):
        await self.set_all_physical_channels(high)
        await asyncio.sleep(duration_ms / 1000)
        await self.set_all_physical_channels(low)

    async def fade_all_physical(self, start: int, end: int, steps: int = 20, step_ms: int = 30):
        delta = (end - start) / steps
        level = float(start)
        for _ in range(steps):
            await self.set_all_physical_channels(round(level))
            level += delta
            await asyncio.sleep(step_ms / 1000)
        await self.set_all_physical_channels(end)
