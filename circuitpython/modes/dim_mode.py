# larpterne/modes/dim_mode.py  (CircuitPython)
# Identical to NormalMode but with BASE_BRIGHTNESS = 40.
import asyncio
import math
import random
import time
from collections import deque
from .base_mode import BaseMode

class DimMode(BaseMode):
    """
    A dimmed realistic flame that reacts to movement.
    - Horizontal variance  → flicker
    - Vertical speed       → flame height
    - Tilt                 → extinguish
    - Random gusts every few minutes
    """
    # --- Configuration ---
    ACCEL_HISTORY_SIZE = 60
    BASE_BRIGHTNESS    = 40    # dimmer than NormalMode
    MIN_FLAME_HEIGHT   = 0.3
    MAX_FLAME_HEIGHT   = 1.2

    # --- Flicker (Variance) Tuning ---
    FLICKER_SMOOTHING              = 0.2
    NEW_TARGET_MIN_CHANCE          = 0.1
    NEW_TARGET_VARIANCE_FACTOR     = 30.0
    LOW_FLICKER_VARIANCE_THRESHOLD = 0.001

    # --- Height (Mean Speed) Tuning ---
    HEIGHT_SPEED_SENSITIVITY = 10.0

    # --- Gust (Interval Flicker) Configuration ---
    GUST_INTERVAL_MIN_S = 60
    GUST_INTERVAL_MAX_S = 300
    GUST_INTENSITY      = 0.08
    GUST_DECAY          = 0.95

    # --- Orientation & Calibration ---
    STILLNESS_VARIANCE_THRESHOLD = 0.0005
    STILLNESS_DURATION_S         = 2.0
    CALIBRATION_DURATION_S       = 5.0
    TILT_THRESHOLD_G             = 0.7
    TILT_STRIKE_COUNT            = 20

    def __init__(self, leds, batt, imu):
        super().__init__(leds, batt, imu)
        self.name = "Dim"
        if self.imu is None:
            raise RuntimeError("IMU not provided to DimMode.")

        self._state = "BOOTING"

        self.accel_history       = deque((), self.ACCEL_HISTORY_SIZE)
        self.flicker_variance    = 0.0
        self.mean_movement_speed = 0.0
        self.flicker_position    = 0.0
        self.flicker_target      = 0.0
        self.flame_height        = self.MAX_FLAME_HEIGHT

        self._gust_variance      = 0.0
        self._next_gust_deadline = 0.0

        self._calibration_readings_x    = []
        self._calibration_readings_y    = []
        self._calibration_readings_z    = []
        self._still_timer_start_s       = None
        self._calibration_timer_start_s = None
        self._gravity_reference_z       = -1.0
        self._bias_x                    = 0.0
        self._bias_y                    = 0.0
        self._tilt_strikes              = 0
        self._is_extinguished           = False

        self._last_average_time_s  = 0.0
        self._second_sum_x         = 0.0
        self._second_sum_y         = 0.0
        self._second_sum_z         = 0.0
        self._second_reading_count = 0

    async def enter_mode(self):
        await super().enter_mode()
        self.flicker_position = 0.0
        self.flicker_target   = 0.0
        self.accel_history    = deque((), self.ACCEL_HISTORY_SIZE)

        self._calibration_readings_x.clear()
        self._calibration_readings_y.clear()
        self._calibration_readings_z.clear()
        self._still_timer_start_s       = None
        self._calibration_timer_start_s = None
        self._gravity_reference_z       = -1.0
        self._bias_x                    = 0.0
        self._bias_y                    = 0.0
        self._tilt_strikes              = 0
        self._is_extinguished           = False

        self._gust_variance = 0.0
        self._schedule_next_gust()

        self._state = "CALIBRATING_WAIT_STILL"
        print("[DimMode] Waiting for lantern to be still...")

    def _schedule_next_gust(self):
        delay_s = random.uniform(self.GUST_INTERVAL_MIN_S, self.GUST_INTERVAL_MAX_S)
        self._next_gust_deadline = time.monotonic() + delay_s

    def _update_gust_logic(self):
        if time.monotonic() >= self._next_gust_deadline:
            print("[DimMode] *Wusch* - Random gust!")
            self._gust_variance = self.GUST_INTENSITY
            self._schedule_next_gust()

        if self._gust_variance > 0.0001:
            self._gust_variance *= self.GUST_DECAY
        else:
            self._gust_variance = 0.0

    def _calculate_median(self, values):
        if not values:
            return 0
        sorted_values = sorted(values)
        mid = len(sorted_values) // 2
        return (sorted_values[mid - 1] + sorted_values[mid]) / 2.0 if len(sorted_values) % 2 == 0 else sorted_values[mid]

    async def _update_movement_metrics(self):
        x, y, z   = self.imu.read_accel()
        magnitude = math.sqrt(x**2 + y**2 + z**2)
        self.accel_history.append(magnitude)

        n = len(self.accel_history)
        if n < 2:
            self.flicker_variance    = 0.0
            self.mean_movement_speed = 0.0
            return x, y, z

        mean          = sum(self.accel_history) / n
        real_variance = sum((val - mean) ** 2 for val in self.accel_history) / n

        self.flicker_variance    = real_variance + self._gust_variance
        self.mean_movement_speed = max(0, mean - 1.0)
        return x, y, z

    def _update_flicker_logic(self):
        chance = self.NEW_TARGET_MIN_CHANCE + (self.flicker_variance * self.NEW_TARGET_VARIANCE_FACTOR)
        if random.uniform(0, 1) < chance:
            if self.flicker_variance < self.LOW_FLICKER_VARIANCE_THRESHOLD:
                self.flicker_target = 0.0
            else:
                self.flicker_target = random.uniform(-1.0, 1.0)
        self.flicker_position += (self.flicker_target - self.flicker_position) * self.FLICKER_SMOOTHING

        if self._is_extinguished:
            target_height = 0.0
        else:
            dynamic_component = self.mean_movement_speed * self.HEIGHT_SPEED_SENSITIVITY
            gust_ducking      = self._gust_variance * 20.0
            noise             = random.uniform(-0.05, 0.05)
            target_height     = self.MAX_FLAME_HEIGHT - dynamic_component - gust_ducking + noise

        self.flame_height += (target_height - self.flame_height) * 0.1
        min_h             = 0.0 if self._is_extinguished else self.MIN_FLAME_HEIGHT
        self.flame_height = max(min_h, min(self.MAX_FLAME_HEIGHT, self.flame_height))

    def _update_orientation_logic(self, x_accel, y_accel):
        horizontal_g        = math.sqrt(x_accel**2 + y_accel**2)
        is_currently_tilted = horizontal_g > self.TILT_THRESHOLD_G

        if is_currently_tilted:
            self._tilt_strikes += 1
            if self._tilt_strikes >= self.TILT_STRIKE_COUNT and not self._is_extinguished:
                print("[DimMode] Flame extinguished due to tilt.")
                self._is_extinguished = True
        else:
            if self._is_extinguished:
                print("[DimMode] Flame reignited.")
            self._is_extinguished = False
            self._tilt_strikes    = 0

    def _generate_led_brightness(self):
        front_leds, back_leds = [0] * 6, [0] * 6
        front_factor = max(0, 1 - self.flicker_position)
        back_factor  = max(0, 1 + self.flicker_position)

        for i in range(6):
            led_pos_norm = i / 5
            if led_pos_norm <= self.flame_height:
                relative_pos  = led_pos_norm / self.flame_height if self.flame_height > 0 else 0
                falloff       = max(0, math.sin(relative_pos * math.pi)) ** 0.7
                brightness    = self.BASE_BRIGHTNESS * falloff
                front_leds[i] = int(brightness * front_factor)
                back_leds[i]  = int(brightness * back_factor)
        return [front_leds, back_leds]

    async def _do_calibration_flicker(self):
        for _ in range(2):
            await self.leds.set_all_physical_channels(150)
            await asyncio.sleep(0.04)
            await self.leds.set_all_physical_channels(0)
            await asyncio.sleep(0.06)

    async def update(self):
        current_time_s = time.monotonic()

        # --- State 1: Wait for lantern to be still ---
        if self._state == "CALIBRATING_WAIT_STILL":
            await self._update_movement_metrics()
            self._update_flicker_logic()
            await self.leds.set_flame_sides_brightness(self._generate_led_brightness())

            if self.flicker_variance < self.STILLNESS_VARIANCE_THRESHOLD:
                if self._still_timer_start_s is None:
                    self._still_timer_start_s = current_time_s
                elif current_time_s - self._still_timer_start_s > self.STILLNESS_DURATION_S:
                    self._state                     = "CALIBRATING"
                    self._calibration_timer_start_s = current_time_s
                    self._last_average_time_s       = current_time_s
                    self._second_sum_x = self._second_sum_y = self._second_sum_z = 0.0
                    self._second_reading_count = 0
                    print(f"[DimMode] Now calibrating for {self.CALIBRATION_DURATION_S} seconds...")
            else:
                self._still_timer_start_s = None

        # --- State 2: Gather calibration data ---
        elif self._state == "CALIBRATING":
            x, y, z = await self._update_movement_metrics()
            self._update_flicker_logic()
            await self.leds.set_flame_sides_brightness(self._generate_led_brightness())

            self._second_sum_x         += x
            self._second_sum_y         += y
            self._second_sum_z         += z
            self._second_reading_count += 1

            if current_time_s - self._last_average_time_s > 1.0:
                if self._second_reading_count > 0:
                    self._calibration_readings_x.append(self._second_sum_x / self._second_reading_count)
                    self._calibration_readings_y.append(self._second_sum_y / self._second_reading_count)
                    self._calibration_readings_z.append(self._second_sum_z / self._second_reading_count)
                self._second_sum_x = self._second_sum_y = self._second_sum_z = 0.0
                self._second_reading_count = 0
                self._last_average_time_s  = current_time_s

            if (current_time_s - self._calibration_timer_start_s) >= self.CALIBRATION_DURATION_S:
                if self._second_reading_count > 0:
                    self._calibration_readings_x.append(self._second_sum_x / self._second_reading_count)
                    self._calibration_readings_y.append(self._second_sum_y / self._second_reading_count)
                    self._calibration_readings_z.append(self._second_sum_z / self._second_reading_count)

                self._bias_x              = self._calculate_median(self._calibration_readings_x)
                self._bias_y              = self._calculate_median(self._calibration_readings_y)
                self._gravity_reference_z = self._calculate_median(self._calibration_readings_z)

                self._state = "RUNNING"
                print(f"[DimMode] Calibrated! Bias ({self._bias_x:.2f}, {self._bias_y:.2f})")
                self._schedule_next_gust()
                await self._do_calibration_flicker()

        # --- State 3: Normal flame operation ---
        elif self._state == "RUNNING":
            self._update_gust_logic()

            raw_x, raw_y, _ = await self._update_movement_metrics()
            corrected_x     = raw_x - self._bias_x
            corrected_y     = raw_y - self._bias_y

            self._update_orientation_logic(corrected_x, corrected_y)
            self._update_flicker_logic()
            await self.leds.set_flame_sides_brightness(self._generate_led_brightness())

        await asyncio.sleep(0.01)
