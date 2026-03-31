# laterne/utils/battery_check.py
import uasyncio as asyncio
from machine import ADC, Pin

class BatteryChecker:
    ADC_REF_VOLTAGE = 3.3
    VOLTAGE_DIVIDER_RATIO = 3.0
    CALIBRATION_FACTOR = 1.22
    
    VOLTAGE_SAMPLES = 10
    SAMPLE_DELAY_MS = 4
    
    LEDS_FOR_DISPLAY_COUNT = 6
    DISPLAY_BRIGHTNESS = 10   # <--- Updated to 10 as requested
    
    # Timing configuration for smoother animation
    LED_FADE_IN_STEPS = 5     # How many steps to fade in one LED
    LED_FADE_IN_DELAY = 15    # Delay between fade-in steps
    STEP_PAUSE_MS = 100       # Pause after an LED is fully lit (slower than before)
    
    FADE_OUT_STEPS = 15       # How many steps to fade out the whole bar
    FADE_OUT_DELAY = 30       # Delay for the final fade out

    LEVEL_THRESHOLDS = [
        (4.00, 6), (3.80, 5),
        (3.65, 4), (3.50, 3), (3.30, 2),
        (0.00, 1)
    ]

    def __init__(self, tlc_driver, adc_pin_number=0):
        self.adc = ADC(adc_pin_number)
        self.leds = tlc_driver
        self.LEVEL_THRESHOLDS.sort(key=lambda x: x[0], reverse=True)

    async def read_battery_voltage(self):
        total_adc_reading = 0
        for _ in range(self.VOLTAGE_SAMPLES):
            total_adc_reading += self.adc.read_u16()
            await asyncio.sleep_ms(self.SAMPLE_DELAY_MS)
        
        avg_adc_reading = total_adc_reading / self.VOLTAGE_SAMPLES
        v_adc = avg_adc_reading * (self.ADC_REF_VOLTAGE / 65535.0)
        v_batt_theoretical = v_adc * self.VOLTAGE_DIVIDER_RATIO
        return v_batt_theoretical * self.CALIBRATION_FACTOR

    def _get_led_count_for_voltage(self, voltage):
        for threshold_voltage, num_leds in self.LEVEL_THRESHOLDS:
            if voltage >= threshold_voltage:
                return num_leds
        return 0

    async def play_animation_once(self):
        """
        Plays the "fill up" animation with smooth fades.
        """
        current_voltage = await self.read_battery_voltage()
        num_leds_to_light = self._get_led_count_for_voltage(current_voltage)
        
        # We keep track of the current brightness of all LEDs here
        front_pattern = [0] * self.LEDS_FOR_DISPLAY_COUNT
        back_pattern_off = [0] * self.LEDS_FOR_DISPLAY_COUNT # Back side stays off
        
        # 1. FILL UP SEQUENCE (Smoothly fade in each LED)
        for i in range(num_leds_to_light):
            # Mini-fade for this specific LED
            for b in range(self.LED_FADE_IN_STEPS + 1):
                # Calculate brightness for this step (0 to DISPLAY_BRIGHTNESS)
                val = int((b / self.LED_FADE_IN_STEPS) * self.DISPLAY_BRIGHTNESS)
                front_pattern[i] = val
                
                await self.leds.set_flame_sides_brightness([front_pattern, back_pattern_off])
                await asyncio.sleep_ms(self.LED_FADE_IN_DELAY)
            
            # Ensure it is set to exact target and wait a bit
            front_pattern[i] = self.DISPLAY_BRIGHTNESS
            await self.leds.set_flame_sides_brightness([front_pattern, back_pattern_off])
            await asyncio.sleep_ms(self.STEP_PAUSE_MS)

        # 2. FADE OUT SEQUENCE (Smoothly fade out the active LEDs)
        # We fade from DISPLAY_BRIGHTNESS down to 0
        for b in range(self.FADE_OUT_STEPS, -1, -1):
            factor = b / self.FADE_OUT_STEPS
            
            # Apply this factor to all currently lit LEDs
            current_fade_pattern = [0] * self.LEDS_FOR_DISPLAY_COUNT
            for i in range(num_leds_to_light):
                current_fade_pattern[i] = int(self.DISPLAY_BRIGHTNESS * factor)
            
            await self.leds.set_flame_sides_brightness([current_fade_pattern, back_pattern_off])
            await asyncio.sleep_ms(self.FADE_OUT_DELAY)
            
        # Ensure fully off at the end
        await self.leds.set_all_physical_channels(0)

    async def loop_animation_while_held(self, button_pin: Pin):
        while button_pin.value() == 0:
            await self.play_animation_once()
            # The play_animation_once now ends with a fade-out to black,
            # so we just need a small pause before restarting.
            await asyncio.sleep_ms(150)