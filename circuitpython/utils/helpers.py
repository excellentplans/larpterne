# utils/helpers.py  (CircuitPython)
import asyncio

async def _sleep_ms(ms):
    await asyncio.sleep(ms / 1000)
