# laterne/utils/soft_latch.py
from machine import Pin
import uasyncio as asyncio
from config import LATCH_PIN
from utils.helpers import _sleep_ms

class SoftLatch:
    def __init__(self, pin_no=LATCH_PIN, on_press_start=None):
        self._pin = Pin(pin_no, Pin.OUT, value=1)
        self.shutdown_evt = asyncio.Event()
        self._latched_on = True
        self._external_hold_req = False # Fixed previous issue: start False
        self._on_press_start = on_press_start # NEW: Callback

    async def _wait_release_at_boot(self):
        self._pin.init(Pin.IN, Pin.PULL_UP)
        while self._pin.value() == 0: await _sleep_ms(10)
        await _sleep_ms(50)
        self._update_pin()

    async def _wait_press(self):
        self._pin.init(Pin.IN, Pin.PULL_UP)
        while self._pin.value(): await _sleep_ms(10) # Wait for Press
        
        # --- NEW: Immediate Feedback Trigger ---
        # If we are currently ON, this press signifies a Shutdown request.
        if self._latched_on and self._on_press_start:
            # Run the callback as a background task so we don't block the release check
            asyncio.create_task(self._on_press_start())

        await _sleep_ms(50)
        while self._pin.value() == 0: await _sleep_ms(10) # Wait for Release
        await _sleep_ms(50); return True

    def _update_pin(self):
        self._pin.init(Pin.OUT, value=1 if self._latched_on else 0)

    def hook(self):
        print("[Latch] Hooked (ON)")
        self._latched_on = True
        self._update_pin()

    def unhook(self):
        print("[Latch] Unhooked (OFF)")
        self._latched_on = False
        self._update_pin()
    
    # NEW: Compatibility wrapper if the watchdog tries to use the old boolean method
    def set_external_hold(self, hold: bool):
        if hold: self.hook()
        else: self.unhook()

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

    def start(self): return asyncio.create_task(self.run())