# utils/soft_latch.py  (CircuitPython)
import asyncio
import digitalio
import config
from utils.helpers import _sleep_ms

class SoftLatch:
    def __init__(self, pin=None, on_press_start=None):
        board_pin          = pin if pin is not None else config.LATCH_PIN
        self._pin          = digitalio.DigitalInOut(board_pin)
        self._pin.direction = digitalio.Direction.OUTPUT
        self._pin.value     = True   # Start latched ON

        self.shutdown_evt       = asyncio.Event()
        self._latched_on        = True
        self._on_press_start    = on_press_start

    def _set_as_input_pullup(self):
        self._pin.direction = digitalio.Direction.INPUT
        self._pin.pull      = digitalio.Pull.UP

    def _set_as_output(self, value: bool):
        self._pin.direction = digitalio.Direction.OUTPUT
        self._pin.value     = value

    def _update_pin(self):
        self._set_as_output(self._latched_on)

    async def _wait_release_at_boot(self):
        self._set_as_input_pullup()
        while not self._pin.value:
            await _sleep_ms(10)
        await _sleep_ms(50)
        self._update_pin()

    async def _wait_press(self):
        self._set_as_input_pullup()
        while self._pin.value:          # Wait for press (LOW)
            await _sleep_ms(10)

        # Shutdown request — fire callback immediately
        if self._latched_on and self._on_press_start:
            asyncio.create_task(self._on_press_start())

        await _sleep_ms(50)
        while not self._pin.value:      # Wait for release (HIGH)
            await _sleep_ms(10)
        await _sleep_ms(50)
        return True

    def hook(self):
        print("[Latch] Hooked (ON)")
        self._latched_on = True
        self._update_pin()

    def unhook(self):
        print("[Latch] Unhooked (OFF)")
        self._latched_on = False
        self._update_pin()

    def set_external_hold(self, hold: bool):
        if hold:
            self.hook()
        else:
            self.unhook()

    async def run(self):
        await self._wait_release_at_boot()
        while True:
            await self._wait_press()
            if self._latched_on:
                print("Latch -> User requested OFF")
                self.unhook()
                self.shutdown_evt.set()
                break
            else:
                print("Latch -> User requested ON")
                self.hook()

    def start(self):
        return asyncio.create_task(self.run())
