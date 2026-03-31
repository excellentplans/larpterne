import uasyncio as asyncio

async def _sleep_ms(ms):
    await asyncio.sleep_ms(ms)