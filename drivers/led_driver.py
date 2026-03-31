# drivers/led_driver.py
import uasyncio as asyncio
import machine

class TLC59116:
    # ───── Register map constants
    _MODE1 = 0x00
    _MODE2 = 0x01
    _PWM_BASE = 0x02  # 0x02 .. 0x11   (16 × PWM)
    _LEDOUT_BASE = 0x14  # 0x14 .. 0x17   (4 × LEDOUT)
    _ALLCALL = 0x70  # All-call I2C address (not used here)

    NUM_FLAME_LEDS = 12
    NUM_SIDES = 2 # Front and Back
    LEDS_PER_SIDE = NUM_FLAME_LEDS // NUM_SIDES # Should be 6

    def __init__(self, i2c, addr=0x60):
        self.i2c = i2c
        self.addr = addr
        self._channel_brightness = [0] * 16
        self._write_buffer = bytearray(17) # Pre-allocate buffer for performance
        
        # Logical Flame LED index to Physical TLC59116 Channel index
        # Front (logical 0-5) bottom-to-top: Physical 0, 1, 2, 3, 4, 5
        # Back  (logical 6-11) bottom-to-top: Physical 15, 14, 13, 12, 11, 10
        self.flame_led_to_channel = [0, 1, 2, 3, 4, 5, 15, 14, 13, 12, 11, 10]

    async def init(self):
        # MODE1: Normal operation
        self.i2c.writeto_mem(self.addr, self._MODE1, b'\x00')
        # MODE2: Totem-pole output structure
        self.i2c.writeto_mem(self.addr, self._MODE2, b'\x00')
        # LEDOUT0..3: Set all LED channels to be individually controlled by their PWMx register
        for reg_offset in range(4):
            self.i2c.writeto_mem(self.addr, self._LEDOUT_BASE + reg_offset, b'\xAA')
        await self.set_all_physical_channels(0) # Initialize all LEDs to off
        await asyncio.sleep_ms(1)

    async def set_physical_channel(self, channel_index: int, brightness: int):
        """Sets the brightness of a single physical TLC59116 channel."""
        if not 0 <= channel_index <= 15:
            raise ValueError("Physical channel index must be 0-15")
        brightness = max(0, min(255, int(brightness)))
        
        if self._channel_brightness[channel_index] != brightness: # Only write if value changed
            self._channel_brightness[channel_index] = brightness
            self.i2c.writeto_mem(self.addr, self._PWM_BASE + channel_index, bytes([brightness]))
        await asyncio.sleep_ms(0) # Yield control

    async def set_all_physical_channels(self, brightness: int):
        """Sets all 16 physical TLC59116 channels to the same brightness using a single bulk write."""
        brightness = max(0, min(255, int(brightness)))
        
        for i in range(16):
            self._channel_brightness[i] = brightness
        
        # Set the register address with the auto-increment bit (MSB) set
        self._write_buffer[0] = 0x80 | self._PWM_BASE 
        for i in range(16):
            self._write_buffer[i+1] = brightness
            
        self.i2c.writeto(self.addr, self._write_buffer)
        await asyncio.sleep_ms(0)

    async def set_flame_led(self, flame_led_index: int, brightness: int):
        """Sets a single flame LED's brightness by its logical index (0-11)."""
        if not 0 <= flame_led_index < self.NUM_FLAME_LEDS:
            raise ValueError(f"Flame LED index must be 0-{self.NUM_FLAME_LEDS-1}")
        
        physical_channel = self.flame_led_to_channel[flame_led_index]
        await self.set_physical_channel(physical_channel, brightness)

    async def set_flame_sides_brightness(self, brightness_sides_array: list):
        """
        --- REWRITTEN FOR PERFORMANCE ---
        Sets the brightness for all flame LEDs using a SINGLE, highly efficient
        bulk I2C write command instead of 12 separate ones.
        """
        if not isinstance(brightness_sides_array, (list, tuple)) or len(brightness_sides_array) != self.NUM_SIDES:
            raise ValueError(f"Input must be a list/tuple of {self.NUM_SIDES} elements (sides).")

        # 1. Update the internal state array with the new brightness values
        for side_index, side_brightness_list in enumerate(brightness_sides_array):
            if not isinstance(side_brightness_list, (list, tuple)) or len(side_brightness_list) != self.LEDS_PER_SIDE:
                raise ValueError(f"Side {side_index} must have {self.LEDS_PER_SIDE} brightness values.")

            for led_on_side_index, brightness in enumerate(side_brightness_list):
                logical_flame_index = (side_index * self.LEDS_PER_SIDE) + led_on_side_index
                physical_channel_to_set = self.flame_led_to_channel[logical_flame_index]
                self._channel_brightness[physical_channel_to_set] = max(0, min(255, int(brightness)))

        # 2. Prepare the single write buffer
        # Set the starting register address with the auto-increment bit set
        self._write_buffer[0] = 0x80 | self._PWM_BASE
        # Populate the buffer with all 16 channel values from our state array
        for i in range(16):
            self._write_buffer[i+1] = self._channel_brightness[i]
            
        # 3. Perform the single, efficient I2C transaction
        self.i2c.writeto(self.addr, self._write_buffer)
        
        # 4. Yield control to the asyncio scheduler
        await asyncio.sleep_ms(0)


    async def flash_all_physical(self, high: int = 255, low: int = 20, duration_ms: int = 300):
        await self.set_all_physical_channels(high)
        await asyncio.sleep_ms(duration_ms)
        await self.set_all_physical_channels(low)

    async def fade_all_physical(self, start: int, end: int, steps: int = 20, step_ms: int = 30):
        # This function would also benefit from a bulk-write approach, but is not critical now.
        delta = (end - start) / steps
        level = float(start)
        for _ in range(steps):
            await self.set_all_physical_channels(round(level))
            level += delta
            await asyncio.sleep_ms(step_ms)
        await self.set_all_physical_channels(end)

# (Demo code for direct execution remains unchanged)
if __name__ == "__main__":
    async def demo():
        i2c = machine.I2C(0, sda=machine.Pin(20), scl=machine.Pin(21), freq=400_000)    
        tlc = TLC59116(i2c)
        await tlc.init()
        print("Init OK")
        await asyncio.sleep_ms(1000)

        print("Testing set_flame_sides_brightness...")
        # This will now use the new, fast bulk-write method
        await tlc.set_flame_sides_brightness([[100,80,60,40,20,10], [10,20,40,60,80,100]])
        await asyncio.sleep_ms(2000)
        
        await tlc.set_all_physical_channels(0)
        print("Demo finished.")

    try:
        asyncio.run(demo())
    finally:
        asyncio.new_event_loop()