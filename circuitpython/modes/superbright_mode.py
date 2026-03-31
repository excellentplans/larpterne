# modes/superbright_mode.py  (CircuitPython)
import asyncio
from .base_mode import BaseMode

class SuperBrightMode(BaseMode):
    def __init__(self, leds, batt, imu, photo_pin):
        super().__init__(leds, batt, imu)
        print("Super Bright Mode initialized")

    async def enter_mode(self):
        await super().enter_mode()
        await self.leds.set_all_physical_channels(180)

    async def update(self):
        await self.leds.set_all_physical_channels(180)
        await asyncio.sleep(0.005)

    async def exit_mode(self):
        await super().exit_mode()
