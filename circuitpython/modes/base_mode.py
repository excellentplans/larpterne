# larpterne/modes/base_mode.py  (CircuitPython)
class BaseMode:
    def __init__(self, leds, batt, imu):
        self.leds = leds
        self.batt = batt
        self.imu  = imu
        print("[Mode] BaseMode initialized")

    async def enter_mode(self):
        print(f"[Mode:{self.__class__.__name__}] enter_mode")

    async def update(self):
        print(f"[Mode:{self.__class__.__name__}] update")

    async def exit_mode(self):
        print(f"[Mode:{self.__class__.__name__}] exit_mode")
