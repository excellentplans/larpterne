# laterne/modes/normal_mode.py
import asyncio
import math
import urandom
import time
from ucollections import deque
from .base_mode import BaseMode

class NormalMode(BaseMode):
    """
    Eine realistische Flamme, die auf Bewegung reagiert.
    - Horizontal: Varianz (Schütteln)
    - Vertikal: Geschwindigkeit (Bewegung)
    - Extrahieren: Bei Umkippen
    - NEU: Zufällige Windstöße alle paar Minuten
    """
    # --- Konfiguration ---
    ACCEL_HISTORY_SIZE = 60
    BASE_BRIGHTNESS = 100
    MIN_FLAME_HEIGHT = 0.3
    MAX_FLAME_HEIGHT = 1.2
    
    # --- Flicker (Varianz) Tuning ---
    FLICKER_SMOOTHING = 0.2
    NEW_TARGET_MIN_CHANCE = 0.1
    NEW_TARGET_VARIANCE_FACTOR = 30.0
    LOW_FLICKER_VARIANCE_THRESHOLD = 0.001 

    # --- Height (Mean Speed) Tuning ---
    HEIGHT_SPEED_SENSITIVITY = 10.0

    # --- NEU: Windstoß (Intervall-Flackern) Konfiguration ---
    GUST_INTERVAL_MIN_S = 60    # 1 Minute
    GUST_INTERVAL_MAX_S = 300   # 5 Minuten
    GUST_INTENSITY = 0.08       # Wie stark der Windstoß ist (simulierte Varianz)
    GUST_DECAY = 0.95           # Wie schnell er abklingt (0.95 = schnell, < 2sek)

    # --- Orientierung & Kalibrierung ---
    STILLNESS_VARIANCE_THRESHOLD = 0.0005
    STILLNESS_DURATION_S = 2.0
    CALIBRATION_DURATION_S = 5.0
    TILT_THRESHOLD_G = 0.7
    TILT_STRIKE_COUNT = 20

    def __init__(self, leds, batt, imu):
        super().__init__(leds, batt, imu)
        self.name = "Normal"
        if self.imu is None:
            raise RuntimeError("IMU not provided to NormalMode.")

        # --- State Machine ---
        self._state = "BOOTING"

        # --- Movement & Flicker State ---
        self.accel_history = deque((), self.ACCEL_HISTORY_SIZE)
        self.flicker_variance = 0.0
        self.mean_movement_speed = 0.0
        self.flicker_position = 0.0
        self.flicker_target = 0.0
        self.flame_height = self.MAX_FLAME_HEIGHT
        
        # --- NEU: Windstoß State ---
        self._gust_variance = 0.0
        self._next_gust_deadline = 0

        # --- Orientation State ---
        self._calibration_readings_x = []
        self._calibration_readings_y = []
        self._calibration_readings_z = []
        self._still_timer_start_s = None
        self._calibration_timer_start_s = None
        self._gravity_reference_z = -1.0
        self._bias_x = 0.0
        self._bias_y = 0.0
        self._tilt_strikes = 0
        self._is_extinguished = False

        self._last_average_time_ms = 0
        self._second_sum_x = 0.0
        self._second_sum_y = 0.0
        self._second_sum_z = 0.0
        self._second_reading_count = 0

    async def enter_mode(self):
        await super().enter_mode()
        self.flicker_position = 0.0
        self.flicker_target = 0.0
        self.accel_history = deque((), self.ACCEL_HISTORY_SIZE)

        # Reset Calibration
        self._calibration_readings_x.clear()
        self._calibration_readings_y.clear()
        self._calibration_readings_z.clear()
        self._still_timer_start_s = None
        self._calibration_timer_start_s = None
        self._gravity_reference_z = -1.0
        self._bias_x = 0.0
        self._bias_y = 0.0
        self._tilt_strikes = 0
        self._is_extinguished = False
        
        # Reset Gust
        self._gust_variance = 0.0
        self._schedule_next_gust()

        self._state = "CALIBRATING_WAIT_STILL"
        print("[NormalMode] Waiting for lantern to be still...")

    def _schedule_next_gust(self):
        """Plant den nächsten Windstoß in der Zukunft."""
        delay_s = urandom.uniform(self.GUST_INTERVAL_MIN_S, self.GUST_INTERVAL_MAX_S)
        # Wir nutzen ticks_add für sicheres Timing
        self._next_gust_deadline = time.ticks_add(time.ticks_ms(), int(delay_s * 1000))
        # print(f"[NormalMode] Nächster Windstoß in {delay_s:.1f} Sekunden.")

    def _update_gust_logic(self):
        """Prüft, ob ein Windstoß fällig ist und berechnet das Abklingen."""
        
        # 1. Auslösen?
        if time.ticks_diff(time.ticks_ms(), self._next_gust_deadline) > 0:
            print("[NormalMode] *Wusch* - Zufälliger Windstoß!")
            self._gust_variance = self.GUST_INTENSITY
            self._schedule_next_gust()

        # 2. Abklingen (Decay)
        # Reduziert die Stärke pro Frame um den Faktor (z.B. 0.95)
        if self._gust_variance > 0.0001:
            self._gust_variance *= self.GUST_DECAY
        else:
            self._gust_variance = 0.0

    def _calculate_median(self, values):
        if not values: return 0
        sorted_values = sorted(values)
        mid = len(sorted_values) // 2
        return (sorted_values[mid - 1] + sorted_values[mid]) / 2.0 if len(sorted_values) % 2 == 0 else sorted_values[mid]

    async def _update_movement_metrics(self):
        x, y, z = self.imu.read_accel()
        magnitude = math.sqrt(x**2 + y**2 + z**2)
        self.accel_history.append(magnitude)
        
        n = len(self.accel_history)
        if n < 2: 
            self.flicker_variance = 0.0
            self.mean_movement_speed = 0.0
            return x, y, z
            
        mean = sum(self.accel_history) / n
        
        # Echte physikalische Varianz
        real_variance = sum((val - mean) ** 2 for val in self.accel_history) / n
        
        # NEU: Wir addieren den künstlichen Windstoß zur echten Bewegung
        self.flicker_variance = real_variance + self._gust_variance
        
        self.mean_movement_speed = max(0, mean - 1.0)
        return x, y, z

    def _update_flicker_logic(self):
        chance = self.NEW_TARGET_MIN_CHANCE + (self.flicker_variance * self.NEW_TARGET_VARIANCE_FACTOR)
        if urandom.uniform(0, 1) < chance:
            if self.flicker_variance < self.LOW_FLICKER_VARIANCE_THRESHOLD:
                self.flicker_target = 0.0
            else:
                self.flicker_target = urandom.uniform(-1.0, 1.0)
        self.flicker_position += (self.flicker_target - self.flicker_position) * self.FLICKER_SMOOTHING

        if self._is_extinguished:
            target_height = 0.0
        else:
            dynamic_component = self.mean_movement_speed * self.HEIGHT_SPEED_SENSITIVITY
            
            # NEU: Der Windstoß drückt die Flamme auch etwas nach unten (Ducken)
            gust_ducking = self._gust_variance * 20.0
            
            noise = urandom.uniform(-0.05, 0.05)
            target_height = self.MAX_FLAME_HEIGHT - dynamic_component - gust_ducking + noise
        
        self.flame_height += (target_height - self.flame_height) * 0.1
        min_h = 0.0 if self._is_extinguished else self.MIN_FLAME_HEIGHT
        self.flame_height = max(min_h, min(self.MAX_FLAME_HEIGHT, self.flame_height))

    def _update_orientation_logic(self, x_accel, y_accel):
        horizontal_g = math.sqrt(x_accel**2 + y_accel**2)
        is_currently_tilted = horizontal_g > self.TILT_THRESHOLD_G
        
        if is_currently_tilted:
            self._tilt_strikes += 1
            if self._tilt_strikes >= self.TILT_STRIKE_COUNT and not self._is_extinguished:
                print("[NormalMode] Flame extinguished due to tilt.")
                self._is_extinguished = True
        else:
            if self._is_extinguished: print("[NormalMode] Flame reignited.")
            self._is_extinguished = False
            self._tilt_strikes = 0

    def _generate_led_brightness(self):
        front_leds, back_leds = [0] * 6, [0] * 6
        front_factor, back_factor = max(0, 1 - self.flicker_position), max(0, 1 + self.flicker_position)

        for i in range(6):
            led_pos_norm = i / 5
            if led_pos_norm <= self.flame_height:
                relative_pos = led_pos_norm / self.flame_height if self.flame_height > 0 else 0
                falloff = max(0, math.sin(relative_pos * math.pi)) ** 0.7
                brightness = self.BASE_BRIGHTNESS * falloff
                front_leds[i], back_leds[i] = int(brightness * front_factor), int(brightness * back_factor)
        return [front_leds, back_leds]

    async def _do_calibration_flicker(self):
        for _ in range(2):
            await self.leds.set_all_physical_channels(150)
            await asyncio.sleep_ms(40)
            await self.leds.set_all_physical_channels(0)
            await asyncio.sleep_ms(60)

    async def update(self):
        current_time_ms = time.ticks_ms()
        current_time_s = current_time_ms / 1000.0
        
        # --- State 1: Wait for lantern to be still ---
        if self._state == "CALIBRATING_WAIT_STILL":
            await self._update_movement_metrics()
            self._update_flicker_logic()
            brightness_array = self._generate_led_brightness()
            await self.leds.set_flame_sides_brightness(brightness_array)
            
            if self.flicker_variance < self.STILLNESS_VARIANCE_THRESHOLD:
                if self._still_timer_start_s is None:
                    self._still_timer_start_s = current_time_s
                elif current_time_s - self._still_timer_start_s > self.STILLNESS_DURATION_S:
                    self._state = "CALIBRATING"
                    self._calibration_timer_start_s = current_time_s
                    self._last_average_time_ms = current_time_ms
                    self._second_sum_x, self._second_sum_y, self._second_sum_z, self._second_reading_count = 0.0, 0.0, 0.0, 0
                    print(f"[NormalMode] Now calibrating for {self.CALIBRATION_DURATION_S} seconds...")
            else: self._still_timer_start_s = None

        # --- State 2: Gather data for calibration ---
        elif self._state == "CALIBRATING":
            x, y, z = await self._update_movement_metrics()
            self._update_flicker_logic()
            brightness_array = self._generate_led_brightness()
            await self.leds.set_flame_sides_brightness(brightness_array)

            self._second_sum_x += x
            self._second_sum_y += y
            self._second_sum_z += z
            self._second_reading_count += 1

            if time.ticks_diff(current_time_ms, self._last_average_time_ms) > 1000:
                if self._second_reading_count > 0:
                    self._calibration_readings_x.append(self._second_sum_x / self._second_reading_count)
                    self._calibration_readings_y.append(self._second_sum_y / self._second_reading_count)
                    self._calibration_readings_z.append(self._second_sum_z / self._second_reading_count)
                self._second_sum_x, self._second_sum_y, self._second_sum_z, self._second_reading_count = 0.0, 0.0, 0.0, 0
                self._last_average_time_ms = current_time_ms

            if (current_time_s - self._calibration_timer_start_s) >= self.CALIBRATION_DURATION_S:
                if self._second_reading_count > 0: 
                    self._calibration_readings_x.append(self._second_sum_x / self._second_reading_count)
                    self._calibration_readings_y.append(self._second_sum_y / self._second_reading_count)
                    self._calibration_readings_z.append(self._second_sum_z / self._second_reading_count)
                
                self._bias_x = self._calculate_median(self._calibration_readings_x)
                self._bias_y = self._calculate_median(self._calibration_readings_y)
                self._gravity_reference_z = self._calculate_median(self._calibration_readings_z)
                
                self._state = "RUNNING"
                print(f"[NormalMode] Calibrated! Bias ({self._bias_x:.2f}, {self._bias_y:.2f})")
                
                # Wenn wir in den Running Mode wechseln, starten wir den Gust Timer neu, 
                # damit nicht sofort einer losgeht.
                self._schedule_next_gust()
                
                await self._do_calibration_flicker()
        
        # --- State 3: Normal flame operation ---
        elif self._state == "RUNNING":
            
            # 1. Update Wind/Gust Logic
            self._update_gust_logic()
            
            # 2. Update Physics (inkl. Wind)
            raw_x, raw_y, _ = await self._update_movement_metrics()
            
            corrected_x = raw_x - self._bias_x
            corrected_y = raw_y - self._bias_y
            
            self._update_orientation_logic(corrected_x, corrected_y)
            self._update_flicker_logic()
            
            brightness_array = self._generate_led_brightness()
            await self.leds.set_flame_sides_brightness(brightness_array)

        await asyncio.sleep_ms(10)