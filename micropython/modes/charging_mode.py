# laterne/modes/charging_mode.py
import uasyncio as asyncio
from .base_mode import BaseMode

class ChargingMode(BaseMode):
    def __init__(self, leds, batt_checker, imu, photo_pin):
        super().__init__(leds, batt_checker, imu)
        self.batt_checker = batt_checker
        self._task = None
        self._show_solid = False

    async def enter_mode(self):
        print("[ChargingMode] Entering.")
        await super().enter_mode()
        self._task = asyncio.create_task(self._loop())

    def set_display_mode(self, solid: bool):
        self._show_solid = solid

    async def _loop(self):
        try:
            while True:
                if self._show_solid:
                    # Solid Mode: Just show current level constantly
                    v = await self.batt_checker.read_battery_voltage()
                    n = self.batt_checker._get_led_count_for_voltage(v)
                    
                    # Brightness 1
                    front = [0] * 6
                    for i in range(6):
                        front[i] = 1 if i < n else 0
                    
                    await self.leds.set_flame_sides_brightness([front, front])
                    await asyncio.sleep_ms(500)
                    
                else:
                    # Animation Mode: Play the smooth fill-up
                    # This function now handles the Fade-In AND the Fade-Out.
                    await self.batt_checker.play_animation_once()
                    
                    # Just a short pause before the next wave starts
                    await asyncio.sleep_ms(200)

        except asyncio.CancelledError:
            await self.leds.set_all_physical_channels(0)

    async def update(self):
        pass

    async def exit_mode(self):
        print("[ChargingMode] Exiting.")
        if self._task: self._task.cancel()
        await super().exit_mode()