# utils/watchdog.py  (CircuitPython)
import asyncio
import digitalio
import config

class StatusWatchdog:
    def __init__(self, mode_btn, battery_checker, device_modes, latch, low_v=2.0, poll_s=2):
        self.mode_btn        = mode_btn
        self.battery_checker = battery_checker
        self.device_modes    = device_modes
        self.latch           = latch
        self.low_v           = low_v
        self.poll_s          = poll_s

        self.chg_pin           = digitalio.DigitalInOut(config.CHG_STATUS_PIN)
        self.chg_pin.direction = digitalio.Direction.INPUT
        self.chg_pin.pull      = digitalio.Pull.UP

        self._has_handled_plug_event = False

    def _force_mode(self, name):
        if name not in self.device_modes:
            return
        if self.mode_btn.mode != name:
            print(f"[Watchdog] Forcing mode: {name}")
            self.mode_btn.mode       = name
            self.mode_btn.mode_index = list(self.device_modes).index(name)

    async def run(self):
        await asyncio.sleep(2)
        print("Watchdog active.")

        while True:
            # Low (False) = Charging, High (True) = Full or Unplugged
            is_charging_pin = not self.chg_pin.value

            # --- CASE 1: ACTIVELY CHARGING ---
            if is_charging_pin:
                if not self._has_handled_plug_event:
                    print("[Watchdog] Plug detected.")
                    self._has_handled_plug_event = True
                    self._force_mode("CHARGING")
                    if hasattr(self.mode_btn.manager._obj, 'set_display_mode'):
                        self.mode_btn.manager._obj.set_display_mode(solid=False)

                if not self.latch._latched_on:
                    self.latch.hook()

            # --- CASE 2: NOT CHARGING (Full or Unplugged) ---
            else:
                if self._has_handled_plug_event:
                    print("[Watchdog] Unplug/Full detected.")
                    self._has_handled_plug_event = False

                    if self.mode_btn.mode == "CHARGING":
                        if hasattr(self.mode_btn.manager._obj, 'set_display_mode'):
                            self.mode_btn.manager._obj.set_display_mode(solid=True)
                        self.latch.unhook()
                    else:
                        self.latch.unhook()

                elif self.mode_btn.mode != "CHARGING":
                    v = await self.battery_checker.read_battery_voltage()
                    if v < self.low_v and self.mode_btn.mode != "LOWBAT":
                        print(f"[Watchdog] Low batt {v:.2f}V -> LOWBAT")
                        self._force_mode("LOWBAT")

            await asyncio.sleep(self.poll_s)

    def start(self):
        return asyncio.create_task(self.run())
