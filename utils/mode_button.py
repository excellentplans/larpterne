# utils/mode_button.py
import uasyncio as asyncio
from machine import Pin
import utime

class ModeButton:
    """
    Handles the mode button logic for short presses (cycling modes) and
    long presses (showing battery level).
    """
    def __init__(self, leds, battery_checker, manager, selectable_modes, pin_no=15):
        self.pin = Pin(pin_no, Pin.IN, Pin.PULL_UP)
        self.leds = leds
        self.battery_checker = battery_checker
        self.manager = manager
        
        self.selectable_modes = selectable_modes 
        self.mode_index = 0
        self.mode = self.selectable_modes[0]
        
        self.long_press_action_active = False

    async def run(self):
        long_press_threshold_ms = 1000
        while True:
            # Wait for a button press (pin goes LOW)
            while self.pin.value() == 1: await asyncio.sleep_ms(20)
            await asyncio.sleep_ms(50) # Debounce
            if self.pin.value() == 1: continue
            
            press_start_time = utime.ticks_ms()
            
            # This loop runs while the button is held down
            while self.pin.value() == 0:
                if not self.long_press_action_active and utime.ticks_diff(utime.ticks_ms(), press_start_time) > long_press_threshold_ms:
                    self.long_press_action_active = True
                    print("[Button] Long press active, starting battery animation...")
                    await self.battery_checker.loop_animation_while_held(self.pin)
                await asyncio.sleep_ms(50)

            # --- This logic runs after the button is released ---
            if self.long_press_action_active:
                print("[Button] Long press released. Restoring mode.")
                self.long_press_action_active = False
                await self.manager.force_reload_current_mode()
            else: # A short press occurred
                # This logic now correctly uses the length of the selectable_modes list.
                self.mode_index = (self.mode_index + 1) % len(self.selectable_modes)
                self.mode = self.selectable_modes[self.mode_index]
                print(f"[Button] Short press -> mode → {self.mode}")

    def start(self):
        return asyncio.create_task(self.run())

class ModeManager:
    """
    Manages the lifecycle of modes, handling entering and exiting.
    """
    def __init__(self, mode_table, shared_args):
        self._table = mode_table; self._shared = shared_args
        self._name = None; self._obj = None
        
    async def _swap_to(self, new_name):
        if self._obj: await self._obj.exit_mode()
        self._obj = self._table[new_name](*self._shared)
        self._name = new_name
        await self._obj.enter_mode()
        
    async def tick(self, desired_name):
        if desired_name not in self._table: return
        if desired_name != self._name: await self._swap_to(desired_name)
        if self._obj: await self._obj.update()
        
    async def force_reload_current_mode(self):
        if self._name:
            print(f"[Manager] Forcing reload of mode: {self._name}")
            await self._swap_to(self._name)