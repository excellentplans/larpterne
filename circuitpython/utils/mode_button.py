# utils/mode_button.py  (CircuitPython)
import asyncio
import digitalio
import time
import config

class ModeButton:
    """
    Handles the mode button: short press cycles modes, long press shows battery level.
    """
    def __init__(self, leds, battery_checker, manager, selectable_modes, pin=None):
        board_pin        = pin if pin is not None else config.MODE_SWITCH_PIN
        self.pin         = digitalio.DigitalInOut(board_pin)
        self.pin.direction = digitalio.Direction.INPUT
        self.pin.pull      = digitalio.Pull.UP

        self.leds            = leds
        self.battery_checker = battery_checker
        self.manager         = manager

        self.selectable_modes = selectable_modes
        self.mode_index       = 0
        self.mode             = self.selectable_modes[0]

        self.long_press_action_active = False

    async def run(self):
        long_press_threshold_s = 1.0
        while True:
            # Wait for press (pin goes LOW)
            while self.pin.value:
                await asyncio.sleep(0.02)
            await asyncio.sleep(0.05)   # Debounce
            if self.pin.value:
                continue

            press_start_time = time.monotonic()

            # Hold loop
            while not self.pin.value:
                if (not self.long_press_action_active and
                        time.monotonic() - press_start_time > long_press_threshold_s):
                    self.long_press_action_active = True
                    print("[Button] Long press active, starting battery animation...")
                    await self.battery_checker.loop_animation_while_held(self.pin)
                await asyncio.sleep(0.05)

            # After release
            if self.long_press_action_active:
                print("[Button] Long press released. Restoring mode.")
                self.long_press_action_active = False
                await self.manager.force_reload_current_mode()
            else:
                self.mode_index = (self.mode_index + 1) % len(self.selectable_modes)
                self.mode       = self.selectable_modes[self.mode_index]
                print(f"[Button] Short press -> mode -> {self.mode}")

    def start(self):
        return asyncio.create_task(self.run())


class ModeManager:
    """Manages the lifecycle of modes (enter / exit transitions)."""

    def __init__(self, mode_table, shared_args):
        self._table  = mode_table
        self._shared = shared_args
        self._name   = None
        self._obj    = None

    async def _swap_to(self, new_name):
        if self._obj:
            await self._obj.exit_mode()
        self._obj  = self._table[new_name](*self._shared)
        self._name = new_name
        await self._obj.enter_mode()

    async def tick(self, desired_name):
        if desired_name not in self._table:
            return
        if desired_name != self._name:
            await self._swap_to(desired_name)
        if self._obj:
            await self._obj.update()

    async def force_reload_current_mode(self):
        if self._name:
            print(f"[Manager] Forcing reload of mode: {self._name}")
            await self._swap_to(self._name)
