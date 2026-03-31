# larpterne/modes/standby_mode.py  (CircuitPython)
import asyncio
import analogio
import random
from .base_mode import BaseMode

class StandbyMode(BaseMode):
    # --- Configuration Constants ---
    WAIT_FOR_DARK_INTERVAL_S    = 10
    CHECK_INTERVAL_MIN_S        = 5
    CHECK_INTERVAL_MAX_S        = 15
    DARKNESS_THRESHOLD          = 35000
    CALIBRATION_SAFETY_FACTOR   = 0.9
    FALLBACK_CORRELATION_THRESHOLD = 5000

    LIGHT_ON_BRIGHTNESS = 100
    FLICKER_LOW_POINT   = 75

    N_SAMPLES_FOR_ADC = 6

    # --- Internal States ---
    _STATE_WAITING_FOR_DARK = 'STATE_WAITING_FOR_DARK'
    _STATE_CALIBRATING      = 'STATE_CALIBRATING'
    _STATE_LIGHT_ON         = 'STATE_LIGHT_ON'

    def __init__(self, leds, batt_checker, imu, photo_pin):
        super().__init__(leds, batt_checker, imu)
        # photo_pin is a board pin (e.g. board.GP27); wrap in AnalogIn
        self.photo_adc = analogio.AnalogIn(photo_pin)
        self._mode_task = None
        self._state     = self._STATE_WAITING_FOR_DARK
        self._calibrated_light_drop = None

    async def enter_mode(self):
        print("[Standby] Entering Standby Mode.")
        await super().enter_mode()
        await self._signal_mode_entry()
        self._mode_task = asyncio.create_task(self._state_machine_loop())

    async def update(self):
        pass

    async def exit_mode(self):
        print("[Standby] Exiting Standby Mode.")
        if self._mode_task:
            self._mode_task.cancel()
        await super().exit_mode()

    async def _signal_mode_entry(self):
        SIGNAL_BRIGHTNESS = 80
        FADE_STEPS        = 15
        FADE_STEP_MS      = 10

        await self.leds.set_all_physical_channels(0)
        await asyncio.sleep(0.05)

        for _ in range(2):
            await self.leds.fade_all_physical(0, SIGNAL_BRIGHTNESS, steps=FADE_STEPS, step_ms=FADE_STEP_MS)
            await self.leds.fade_all_physical(SIGNAL_BRIGHTNESS, 0, steps=FADE_STEPS, step_ms=FADE_STEP_MS)
            await asyncio.sleep(0.1)

    async def _read_averaged_adc(self):
        total = 0
        for _ in range(self.N_SAMPLES_FOR_ADC):
            # CircuitPython AnalogIn.value is a 16-bit integer (0-65535)
            total += self.photo_adc.value
            await asyncio.sleep(0.001)
        return total // self.N_SAMPLES_FOR_ADC

    async def _perform_stealth_check(self):
        """
        Dips brightness (disguised as a natural flicker) and reads the
        photoresistor before and during the dip.
        Returns: (level_before, level_during)
        """
        await self.leds.set_all_physical_channels(self.LIGHT_ON_BRIGHTNESS)
        await asyncio.sleep(0.05)
        level_before = await self._read_averaged_adc()

        for _ in range(random.randint(2, 4)):
            noise = random.randint(-5, 5)
            intermediate_target = self.LIGHT_ON_BRIGHTNESS - 10 + noise
            await self.leds.set_all_physical_channels(intermediate_target)
            await asyncio.sleep(random.randint(30, 60) / 1000)

        await self.leds.set_all_physical_channels(self.FLICKER_LOW_POINT)
        await asyncio.sleep(0.04)
        level_during = await self._read_averaged_adc()

        for _ in range(random.randint(2, 4)):
            noise = random.randint(-5, 5)
            intermediate_target = self.LIGHT_ON_BRIGHTNESS - 10 + noise
            await self.leds.set_all_physical_channels(intermediate_target)
            await asyncio.sleep(random.randint(30, 60) / 1000)

        await self.leds.set_all_physical_channels(self.LIGHT_ON_BRIGHTNESS)
        return level_before, level_during

    async def _state_machine_loop(self):
        self._state                 = self._STATE_WAITING_FOR_DARK
        self._calibrated_light_drop = None
        await self.leds.set_all_physical_channels(0)

        try:
            while True:
                if self._state == self._STATE_WAITING_FOR_DARK:
                    await self._handle_waiting_for_dark()
                elif self._state == self._STATE_CALIBRATING:
                    await self._handle_calibrating()
                elif self._state == self._STATE_LIGHT_ON:
                    await self._handle_light_on()
        except asyncio.CancelledError:
            print("[Standby] Mode task cancelled.")
            await self.leds.set_all_physical_channels(0)

    async def _handle_waiting_for_dark(self):
        print("[Standby] Now in power-saving wait. Checking for darkness periodically.")
        while self._state == self._STATE_WAITING_FOR_DARK:
            await asyncio.sleep(self.WAIT_FOR_DARK_INTERVAL_S)

            light_level = await self._read_averaged_adc()
            print(f"[Standby] Checking for darkness... Light level: {light_level}")

            if light_level < self.DARKNESS_THRESHOLD:
                print("[Standby] Darkness detected. Proceeding to calibration.")
                self._state = self._STATE_CALIBRATING
                return

    async def _handle_calibrating(self):
        print("[Standby] Calibrating flicker-check threshold...")
        await self.leds.set_all_physical_channels(self.LIGHT_ON_BRIGHTNESS)
        await asyncio.sleep(0.2)

        sample_drops = []
        for i in range(3):
            print(f"[Standby] Taking calibration sample {i + 1}/3...")
            level_before, level_during = await self._perform_stealth_check()
            sample_drops.append(level_before - level_during)
            await asyncio.sleep(random.randint(200, 500) / 1000)

        sample_drops.sort()
        median_drop                 = sample_drops[1]
        self._calibrated_light_drop = median_drop * self.CALIBRATION_SAFETY_FACTOR

        print(f"[Standby] Calibration complete. Samples: {sample_drops}, Median: {median_drop}.")
        print(f"[Standby] Using calibrated threshold: >{self._calibrated_light_drop:.0f}")
        self._state = self._STATE_LIGHT_ON

    async def _handle_light_on(self):
        print("[Standby] Light is ON. Starting periodic checks.")
        while self._state == self._STATE_LIGHT_ON:
            sleep_time = random.uniform(self.CHECK_INTERVAL_MIN_S, self.CHECK_INTERVAL_MAX_S)
            await asyncio.sleep(sleep_time)

            level_before, level_during = await self._perform_stealth_check()
            current_drop    = level_before - level_during
            threshold_to_use = (self._calibrated_light_drop
                                if self._calibrated_light_drop is not None
                                else self.FALLBACK_CORRELATION_THRESHOLD)

            if current_drop <= threshold_to_use:
                print("[Standby Check] Correlation failed (Daylight?). Turning OFF.")
                self._state                 = self._STATE_WAITING_FOR_DARK
                self._calibrated_light_drop = None
                await self.leds.set_all_physical_channels(0)
                return
