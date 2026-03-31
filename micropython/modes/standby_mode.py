# laterne/modes/standby_mode.py
import uasyncio as asyncio
from machine import ADC
import urandom  # Added for randomization
from .base_mode import BaseMode

class StandbyMode(BaseMode):
    # --- Configuration Constants ---
    WAIT_FOR_DARK_INTERVAL_S = 10
    
    # NEW: Random interval range (was fixed 10s)
    CHECK_INTERVAL_MIN_S = 5
    CHECK_INTERVAL_MAX_S = 15
    
    DARKNESS_THRESHOLD = 35000
    CALIBRATION_SAFETY_FACTOR = 0.9
    FALLBACK_CORRELATION_THRESHOLD = 5000 
    
    LIGHT_ON_BRIGHTNESS = 100
    # NEW: Raised from 60 to 75 to be less conspicuous
    FLICKER_LOW_POINT = 75 
    
    N_SAMPLES_FOR_ADC = 6

    # --- Internal States ---
    _STATE_WAITING_FOR_DARK = 'STATE_WAITING_FOR_DARK'
    _STATE_CALIBRATING = 'STATE_CALIBRATING'
    _STATE_LIGHT_ON = 'STATE_LIGHT_ON'
    
    def __init__(self, leds, batt_checker, imu, photo_pin):
        super().__init__(leds, batt_checker, imu)
        self.photo_adc = ADC(photo_pin)
        self._mode_task = None
        self._state = self._STATE_WAITING_FOR_DARK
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
        """A brief LED animation to signal that Standby Mode has been entered."""
        SIGNAL_BRIGHTNESS = 80
        FADE_STEPS = 15
        FADE_STEP_MS = 10

        await self.leds.set_all_physical_channels(0)
        await asyncio.sleep_ms(50)

        for _ in range(2):
            await self.leds.fade_all_physical(0, SIGNAL_BRIGHTNESS, steps=FADE_STEPS, step_ms=FADE_STEP_MS)
            await self.leds.fade_all_physical(SIGNAL_BRIGHTNESS, 0, steps=FADE_STEPS, step_ms=FADE_STEP_MS)
            await asyncio.sleep_ms(100)

    async def _read_averaged_adc(self):
        total = 0
        for _ in range(self.N_SAMPLES_FOR_ADC):
            total += self.photo_adc.read_u16()
            await asyncio.sleep_ms(1)
        return total // self.N_SAMPLES_FOR_ADC

    # --- NEW: The Stealth Check Logic ---
    async def _perform_stealth_check(self):
        """
        Performs the brightness dip required for the sensor check, but disguises
        it as a natural random flicker.
        Returns: (level_before, level_during)
        """
        # 1. Establish Baseline
        await self.leds.set_all_physical_channels(self.LIGHT_ON_BRIGHTNESS)
        await asyncio.sleep_ms(50)
        level_before = await self._read_averaged_adc()

        # 2. Jitter Down (Random path to the low point)
        # Instead of a linear fade, we jump to random intermediate values
        # to look like a candle fluttering in the wind.
        for _ in range(urandom.randint(2, 4)):
            noise = urandom.randint(-5, 5)
            intermediate_target = self.LIGHT_ON_BRIGHTNESS - 10 + noise
            await self.leds.set_all_physical_channels(intermediate_target)
            await asyncio.sleep_ms(urandom.randint(30, 60))

        # 3. Hit the Target Low Point (Critical for measurement)
        # We must hold this long enough for the ADC to read cleanly
        await self.leds.set_all_physical_channels(self.FLICKER_LOW_POINT)
        await asyncio.sleep_ms(40) 
        
        # 4. Measure
        level_during = await self._read_averaged_adc()

        # 5. Jitter Back Up
        for _ in range(urandom.randint(2, 4)):
            noise = urandom.randint(-5, 5)
            intermediate_target = self.LIGHT_ON_BRIGHTNESS - 10 + noise
            await self.leds.set_all_physical_channels(intermediate_target)
            await asyncio.sleep_ms(urandom.randint(30, 60))
            
        await self.leds.set_all_physical_channels(self.LIGHT_ON_BRIGHTNESS)
        
        return level_before, level_during

    async def _state_machine_loop(self):
        self._state = self._STATE_WAITING_FOR_DARK
        await self.leds.set_all_physical_channels(0)
        self._calibrated_light_drop = None 
        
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
                print(f"[Standby] Darkness detected. Proceeding to calibration.")
                self._state = self._STATE_CALIBRATING
                return

    async def _handle_calibrating(self):
        print("[Standby] Calibrating flicker-check threshold...")
        # Ensure we start at full brightness
        await self.leds.set_all_physical_channels(self.LIGHT_ON_BRIGHTNESS)
        await asyncio.sleep_ms(200)

        sample_drops = []
        for i in range(3):
            print(f"[Standby] Taking calibration sample {i+1}/3...")
            
            # UPDATED: Use the new stealth check for calibration too,
            # ensuring the "dip" depth matches what we see at runtime.
            level_before, level_during = await self._perform_stealth_check()
            
            drop = level_before - level_during
            sample_drops.append(drop)
            
            # Random wait between calibration samples
            await asyncio.sleep_ms(urandom.randint(200, 500))

        sample_drops.sort()
        median_drop = sample_drops[1]
        self._calibrated_light_drop = median_drop * self.CALIBRATION_SAFETY_FACTOR

        print(f"[Standby] Calibration complete. Samples: {sample_drops}, Median: {median_drop}.")
        print(f"[Standby] Using calibrated threshold: >{self._calibrated_light_drop:.0f}")
        
        self._state = self._STATE_LIGHT_ON

    async def _handle_light_on(self):
        print("[Standby] Light is ON. Starting periodic checks.")
        while self._state == self._STATE_LIGHT_ON:
            
            # UPDATED: Wait for a random interval
            sleep_time = urandom.uniform(self.CHECK_INTERVAL_MIN_S, self.CHECK_INTERVAL_MAX_S)
            # print(f"[Standby] Sleeping for {sleep_time:.1f}s before next check.")
            await asyncio.sleep(sleep_time)
            
            # print("[Standby] Performing stealth flicker check...")
            
            # UPDATED: Use the stealth check
            level_before, level_during = await self._perform_stealth_check()
            
            current_drop = level_before - level_during
            threshold_to_use = self._calibrated_light_drop if self._calibrated_light_drop is not None else self.FALLBACK_CORRELATION_THRESHOLD
            
            # print(f"[Standby Check] Drop: {current_drop} (Threshold: >{threshold_to_use:.0f})")
            
            if current_drop <= threshold_to_use:
                print("[Standby Check] Correlation failed (Daylight?). Turning OFF.")
                self._state = self._STATE_WAITING_FOR_DARK
                self._calibrated_light_drop = None
                await self.leds.set_all_physical_channels(0)
                return
            else:
                # print("[Standby Check] Correlation success (Still Dark). Staying ON.")
                pass