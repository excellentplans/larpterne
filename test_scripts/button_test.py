"""
Async soft-latch + mode-button demo
----------------------------------
* A single pin (SOFT_LATCH_PIN) is used to **hold the power rail** LOW,
  and a *long press* (> 2 s) turns the board off.
* A second push-button (MODE_SWITCH_PIN) cycles through operating modes.

Works on MicroPython v1.22 (or newer) for RP2040.
"""

import uasyncio as asyncio
from machine import Pin
import time, sys, config

DEVICE_MODES = ('NORMAL', 'CONFIG', 'DIAG')
state = {'mode': DEVICE_MODES[0]}

# ──────────────────────────────────────────────────────────────────────
class SoftLatch:
    """
    Re-implement utils/soft_latch.py but as an **async Task**.
    – At start-up the pin is already LOW (power button held / latch engaged).
    – The task drives the pin LOW forever **after** boot, keeping the rail alive.
    – If the user **holds** the push-button for `off_hold_ms` it releases the pin
      (INPUT, pull-up), waits a moment so the MOSFET cuts power, and halts.
    """
    def __init__(self, pin_no=config.SOFT_LATCH_PIN,
                 debounce_ms=20, off_hold_ms=2000):
        self.pin_no      = pin_no
        self.debounce_ms = debounce_ms
        self.off_hold_ms = off_hold_ms

        # Pin starts as OUTPUT, LOW  → keep power latched
        self.pin = Pin(pin_no, Pin.OUT)
        self.pin.value(0)

    # --------------------------------------------------------------
    async def _wait_for_long_press(self) -> None:
        """
        Wait until the user holds the button LOW for ≥ off_hold_ms.
        The pin is temporarily switched to **input** so we can read it.
        """
        self.pin.init(mode=Pin.IN, pull=Pin.PULL_UP)
        idle_level = 1                 # with pull-up the idle is HIGH

        while True:
            # wait for a falling edge
            while self.pin.value() == idle_level:
                await asyncio.sleep_ms(10)

            # possible press – debounce
            await asyncio.sleep_ms(self.debounce_ms)
            if self.pin.value() != 0:          # bounced
                continue

            t0 = time.ticks_ms()
            # stay in the loop while the button is still held
            while self.pin.value() == 0:
                await asyncio.sleep_ms(20)
                if time.ticks_diff(time.ticks_ms(), t0) >= self.off_hold_ms:
                    return  # confirmed long-press

    # --------------------------------------------------------------
    async def run(self):
        """
        1. Keep the rail alive by driving the pin LOW (OUTPUT).
        2. Periodically (every 250 ms) release the pin to INPUT/PULL-UP just
           long enough to see if it is being held.
        3. When a long-press is detected → unlatch (INPUT, pull-up), wait 100 ms,
           then call machine.deepsleep( ) so the MCU stops before power drops.
        """
        from machine import deepsleep

        while True:
            # Hold power ON for a chunk of time
            self.pin.init(mode=Pin.OUT)
            self.pin.value(0)
            await asyncio.sleep_ms(250)

            # Quick peek: is the user holding the button?
            try:
                await self._wait_for_long_press()
            except asyncio.CancelledError:
                raise
            except Exception:
                # Any bounce / time-out → just loop again
                continue

            print('[SoftLatch]  long-press detected → power-off')
            # Release the latch
            self.pin.init(mode=Pin.IN, pull=Pin.PULL_UP)
            await asyncio.sleep_ms(100)
            deepsleep()                 # never returns

    # convenience
    def start(self):
        return asyncio.create_task(self.run())

# ──────────────────────────────────────────────────────────────────────
class ModeButton:
    """Simple debounced, edge-triggered MODE button (active-LOW)."""
    def __init__(self, pin_no=config.MODE_SWITCH_PIN, debounce_ms=30):
        self.pin = Pin(pin_no, Pin.IN, Pin.PULL_UP)
        self.debounce_ms = debounce_ms

    async def wait_tap(self):
        while self.pin.value():              # wait for LOW
            await asyncio.sleep_ms(10)
        await asyncio.sleep_ms(self.debounce_ms)
        while not self.pin.value():          # wait for release
            await asyncio.sleep_ms(10)

# ──────────────────────────────────────────────────────────────────────
async def main_process():
    loop = 0
    while True:
        print(f'[Main] #{loop:04d}  mode={state["mode"]}')
        loop += 1
        await asyncio.sleep(1 if state['mode'] == 'NORMAL' else
                            0.4 if state['mode'] == 'CONFIG' else 0.2)

# ──────────────────────────────────────────────────────────────────────
async def mode_task():
    btn = ModeButton()
    index = 0
    while True:
        await btn.wait_tap()
        index = (index + 1) % len(DEVICE_MODES)
        state['mode'] = DEVICE_MODES[index]
        print('[ModeButton]  →', state['mode'])

# ──────────────────────────────────────────────────────────────────────
async def main():
    SoftLatch().start()      # keeps the rail alive, powers off on long-press
    asyncio.create_task(mode_task())
    await main_process()     # never returns (until power is cut)

try:
    asyncio.run(main())
except (SystemExit, KeyboardInterrupt):
    sys.exit()
finally:
    asyncio.new_event_loop()
