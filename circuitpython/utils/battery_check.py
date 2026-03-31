# utils/battery_check.py  (CircuitPython)
import asyncio
import analogio
import digitalio

class BatteryChecker:
    ADC_REF_VOLTAGE      = 3.3
    VOLTAGE_DIVIDER_RATIO = 3.0
    CALIBRATION_FACTOR   = 1.22

    VOLTAGE_SAMPLES  = 10
    SAMPLE_DELAY_MS  = 4

    LEDS_FOR_DISPLAY_COUNT = 6
    DISPLAY_BRIGHTNESS     = 10

    LED_FADE_IN_STEPS = 5
    LED_FADE_IN_DELAY = 15    # ms
    STEP_PAUSE_MS     = 100
    FADE_OUT_STEPS    = 15
    FADE_OUT_DELAY    = 30    # ms

    LEVEL_THRESHOLDS = [
        (4.00, 6), (3.80, 5),
        (3.65, 4), (3.50, 3), (3.30, 2),
        (0.00, 1)
    ]

    def __init__(self, tlc_driver, adc_pin):
        # adc_pin is a board pin object (e.g. board.GP26)
        self.adc  = analogio.AnalogIn(adc_pin)
        self.leds = tlc_driver
        self.LEVEL_THRESHOLDS.sort(key=lambda x: x[0], reverse=True)

    async def read_battery_voltage(self):
        total_adc_reading = 0
        for _ in range(self.VOLTAGE_SAMPLES):
            # CircuitPython AnalogIn.value is 16-bit (0-65535)
            total_adc_reading += self.adc.value
            await asyncio.sleep(self.SAMPLE_DELAY_MS / 1000)

        avg_adc_reading    = total_adc_reading / self.VOLTAGE_SAMPLES
        v_adc              = avg_adc_reading * (self.ADC_REF_VOLTAGE / 65535.0)
        v_batt_theoretical = v_adc * self.VOLTAGE_DIVIDER_RATIO
        return v_batt_theoretical * self.CALIBRATION_FACTOR

    def _get_led_count_for_voltage(self, voltage):
        for threshold_voltage, num_leds in self.LEVEL_THRESHOLDS:
            if voltage >= threshold_voltage:
                return num_leds
        return 0

    async def play_animation_once(self):
        """Plays the fill-up animation with smooth fades."""
        current_voltage    = await self.read_battery_voltage()
        num_leds_to_light  = self._get_led_count_for_voltage(current_voltage)

        front_pattern    = [0] * self.LEDS_FOR_DISPLAY_COUNT
        back_pattern_off = [0] * self.LEDS_FOR_DISPLAY_COUNT

        # Fill-up sequence
        for i in range(num_leds_to_light):
            for b in range(self.LED_FADE_IN_STEPS + 1):
                val               = int((b / self.LED_FADE_IN_STEPS) * self.DISPLAY_BRIGHTNESS)
                front_pattern[i]  = val
                await self.leds.set_flame_sides_brightness([front_pattern, back_pattern_off])
                await asyncio.sleep(self.LED_FADE_IN_DELAY / 1000)

            front_pattern[i] = self.DISPLAY_BRIGHTNESS
            await self.leds.set_flame_sides_brightness([front_pattern, back_pattern_off])
            await asyncio.sleep(self.STEP_PAUSE_MS / 1000)

        # Fade-out sequence
        for b in range(self.FADE_OUT_STEPS, -1, -1):
            factor               = b / self.FADE_OUT_STEPS
            current_fade_pattern = [0] * self.LEDS_FOR_DISPLAY_COUNT
            for i in range(num_leds_to_light):
                current_fade_pattern[i] = int(self.DISPLAY_BRIGHTNESS * factor)
            await self.leds.set_flame_sides_brightness([current_fade_pattern, back_pattern_off])
            await asyncio.sleep(self.FADE_OUT_DELAY / 1000)

        await self.leds.set_all_physical_channels(0)

    async def loop_animation_while_held(self, button_pin):
        # button_pin is a digitalio.DigitalInOut; .value is a bool property
        while not button_pin.value:
            await self.play_animation_once()
            await asyncio.sleep(0.15)
