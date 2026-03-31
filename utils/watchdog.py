# laterne/utils/watchdog.py
import config
import uasyncio as asyncio
from machine import Pin

class StatusWatchdog:
    def __init__(self, mode_btn, battery_checker, device_modes, latch, low_v=2.0, poll_s=2):
        self.mode_btn = mode_btn
        self.battery_checker = battery_checker
        self.device_modes = device_modes
        self.latch = latch
        self.low_v = low_v
        self.poll_s = poll_s
        self.chg_pin = Pin(config.CHG_STATUS_PIN, Pin.IN, Pin.PULL_UP)
        
        # State tracking to allow manual mode overrides
        self._has_handled_plug_event = False

    def _force_mode(self, name):
        if name not in self.device_modes: return
        if self.mode_btn.mode != name:
            print(f"[Watchdog] Forcing mode: {name}")
            self.mode_btn.mode = name
            self.mode_btn.mode_index = self.device_modes.index(name)

    async def run(self):
        await asyncio.sleep(2)
        print(f"Watchdog active.")
        
        while True:
            # Low (0) = Charging, High (1) = Full or Unplugged
            is_charging_pin = (self.chg_pin.value() == 0)
            
            # --- CASE 1: ACTIVELY CHARGING ---
            if is_charging_pin:
                
                # A) First time we detect the plug (Edge Detection)
                if not self._has_handled_plug_event:
                    print("[Watchdog] Plug detected.")
                    self._has_handled_plug_event = True
                    
                    # Force Charging Mode ONCE
                    self._force_mode("CHARGING")
                    
                    # Set Animation to Moving
                    if hasattr(self.mode_btn.manager._obj, 'set_display_mode'):
                        self.mode_btn.manager._obj.set_display_mode(solid=False)

                # B) Always ensure Latch is Hooked while plugged in
                # This keeps the system alive even if you switch modes.
                if not self.latch._latched_on:
                    self.latch.hook()

            # --- CASE 2: NOT CHARGING (Full or Unplugged) ---
            else:
                # If we were previously handling a plug event, this is the "Unplug" (or Full) moment
                if self._has_handled_plug_event:
                    print("[Watchdog] Unplug/Full detected.")
                    self._has_handled_plug_event = False
                    
                    # Logic depends on what mode the user is currently in:
                    
                    if self.mode_btn.mode == "CHARGING":
                        # If user left it in Charging Mode, show "Done" state
                        if hasattr(self.mode_btn.manager._obj, 'set_display_mode'):
                            self.mode_btn.manager._obj.set_display_mode(solid=True)
                        
                        # Release Latch:
                        # - If Full (Plugged): USB keeps it alive.
                        # - If Unplugged: System dies.
                        self.latch.unhook()
                        
                    else:
                        # User had switched to NORMAL/SUPER manually.
                        # When unplugged (or full), we release the safety hook.
                        # This usually means the system will turn off immediately if unplugged.
                        self.latch.unhook()
                
                # Normal Operation Checks (Low Battery)
                # Only run if we are NOT in Charging mode
                elif self.mode_btn.mode != "CHARGING":
                    v = await self.battery_checker.read_battery_voltage()
                    if v < self.low_v and self.mode_btn.mode != "LOWBAT":
                        print(f"[Watchdog] Low batt {v:.2f}V -> LOWBAT")
                        self._force_mode("LOWBAT")

            await asyncio.sleep(self.poll_s)

    def start(self): 
        return asyncio.create_task(self.run())