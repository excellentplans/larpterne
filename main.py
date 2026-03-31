# laterne/main.py
import uasyncio as asyncio
from machine import Pin, I2C
import config

from drivers.led_driver import TLC59116 as TLC
from drivers.imu_mma8452q import IMU
from utils.battery_check import BatteryChecker 
from utils.mode_button import ModeButton, ModeManager
from utils.soft_latch import SoftLatch
from utils.watchdog import StatusWatchdog
from utils.helpers import _sleep_ms

# Import all modes
from modes.dim_mode import DimMode
from modes.normal_mode import NormalMode
from modes.standby_mode import StandbyMode
from modes.superbright_mode import SuperBrightMode
from modes.charging_mode import ChargingMode
from modes.lowbat_mode import LowbatMode

MODE_CLASSES = {
    'DIM': lambda leds, batt, imu, photo: DimMode(leds, batt, imu),
    'NORMAL': lambda leds, batt, imu, photo: NormalMode(leds, batt, imu),
    'SUPER': lambda leds, batt, imu, photo: SuperBrightMode(leds, batt, imu, photo),
    'STANDBY': lambda leds, batt, imu, photo: StandbyMode(leds, batt, imu, photo),
    'CHARGING': lambda leds, batt, imu, photo: ChargingMode(leds, batt, imu, photo),
    'LOWBAT': lambda leds, batt, imu, photo: LowbatMode(leds, batt, imu)
}

USER_SELECTABLE_MODES = ('DIM', 'NORMAL', 'SUPER', 'STANDBY')
ALL_DEVICE_MODES = tuple(MODE_CLASSES.keys())

# Global flag to pause main logic during shutdown
shutdown_active = asyncio.Event()

async def init_hardware():
    i2c = I2C(0, sda=Pin(config.SDA_PIN), scl=Pin(config.SCL_PIN), freq=400_000)
    tlc = TLC(i2c)
    await tlc.init()
    imu = IMU(i2c, int_pin=config.IMU_INT_PIN)
    return tlc, imu

async def main_process(mode_btn, manager):
    while not shutdown_active.is_set():
        if not mode_btn.long_press_action_active:
            await manager.tick(mode_btn.mode)
        await _sleep_ms(10)

async def main():
    leds, imu = await init_hardware()
    battery_checker = BatteryChecker(leds, adc_pin_number=config.BATTERY_ADC)
    shared = (leds, battery_checker, imu, config.PHOTO_PIN)
    
    # --- UPDATED: Slow Single Fade Out ---
    async def run_shutdown_anim():
        print("[System] Power Button Pressed - Fading Out")
        shutdown_active.set()
        
        start_val = 30
        
        # Fade from 40 down to 0
        # 40 steps * 50ms = ~2.0 seconds
        for b in range(start_val, -1, -1):
            await leds.set_all_physical_channels(b)
            await asyncio.sleep_ms(30)
            
        # Ensure they are off
        await leds.set_all_physical_channels(0)
        print("[System] Fade complete. Waiting for release.")
        
        # Keep task alive (blocking main_process) until power is physically cut
        while True:
            await asyncio.sleep(1)
    
    # Pass callback to latch
    latch = SoftLatch(on_press_start=run_shutdown_anim)
    latch.start()
    
    manager = ModeManager(MODE_CLASSES, shared)
    mode_btn = ModeButton(leds, battery_checker, manager, USER_SELECTABLE_MODES)
    mode_btn.start()
    
    StatusWatchdog(mode_btn, battery_checker, ALL_DEVICE_MODES, latch, low_v=config.LOW_BATT_THRESHOLD).start()
    
    app = asyncio.create_task(main_process(mode_btn, manager))
    
    await latch.shutdown_evt.wait()
    print("[System] shutdown requested – cleaning up …")
    app.cancel()
    try: await app
    except asyncio.CancelledError: pass
    print("[System] Bye!")

try:
    asyncio.run(main())
finally:
    asyncio.new_event_loop()