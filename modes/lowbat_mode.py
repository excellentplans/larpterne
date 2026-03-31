# laterne/modes/lowbat_mode.py
import asyncio
import math
import urandom
from ucollections import deque
from .base_mode import BaseMode

class LowbatMode(BaseMode):
    """
    Low Battery Mode:
    - Runs at reduced brightness to save power.
    - Reacts to movement (accelerometer).
    - Contains an 'Automatic Flicker' generator that keeps the flame alive
      even when the lantern is perfectly still.
    """
    # --- Configuration ---
    ACCEL_HISTORY_SIZE = 60
    BASE_BRIGHTNESS = 60
    MIN_FLAME_HEIGHT = 0.3
    MAX_FLAME_HEIGHT = 1.2
    
    # --- Flicker (Variance) Tuning ---
    FLICKER_SMOOTHING = 0.2
    NEW_TARGET_MIN_CHANCE = 0.1
    NEW_TARGET_VARIANCE_FACTOR = 30.0 
    LOW_VARIANCE_THRESHOLD = 0

    # --- Height (Mean Speed) Tuning ---
    HEIGHT_SPEED_SENSITIVITY = 10

    # --- NEW: Automatic Flicker Tuning ---
    # These control the "phantom wind" generator
    AUTO_FLICKER_MIN = 0.002   # Always a tiny bit of life
    AUTO_FLICKER_MAX = 0.015   # Max simulated shake intensity
    AUTO_FLICKER_STEP = 0.002  # How fast the wind changes intensity per frame


    def __init__(self, leds, batt, imu):
        super().__init__(leds, batt, imu)
        self.name = "LowBat" # Fixed name
        if self.imu is None:
            raise RuntimeError("IMU not provided to LowbatMode.")

        self.accel_history = deque((), self.ACCEL_HISTORY_SIZE)
        
        self.flicker_variance = 0.0
        self.mean_movement_speed = 0.0
        
        # NEW: State for the automatic turbulence generator
        self.simulated_variance = 0.005 

        self.flicker_position = 0.0
        self.flicker_target = 0.0
        self.flame_height = self.MAX_FLAME_HEIGHT
        
        self.debug_counter = 0
        self.DEBUG_PRINT_INTERVAL = 100


    async def enter_mode(self):
        await super().enter_mode()
        self.flicker_position = 0.0
        self.flicker_target = 0.0
        self.accel_history = deque((), self.ACCEL_HISTORY_SIZE)
        # Pre-fill history with resting state (1.0g)
        for _ in range(self.ACCEL_HISTORY_SIZE):
            self.accel_history.append(1.0)

    def _calculate_flicker_variance(self):
        n = len(self.accel_history)
        if n < 2: return 0.0
        mean = sum(self.accel_history) / n
        return sum((x - mean) ** 2 for x in self.accel_history) / n

    def _calculate_mean_speed(self):
        n = len(self.accel_history)
        if n == 0: return 0.0
        mean_magnitude = sum(self.accel_history) / n
        return max(0, mean_magnitude - 1.0)
    
    # --- NEW: Generates organic "phantom" movement ---
    def _update_simulated_turbulence(self):
        """
        Drifts the simulated variance up and down using a random walk.
        This creates periods of calm and periods of activity.
        """
        # Random step up or down
        step = urandom.uniform(-self.AUTO_FLICKER_STEP, self.AUTO_FLICKER_STEP)
        self.simulated_variance += step
        
        # Clamp to configured range
        if self.simulated_variance < self.AUTO_FLICKER_MIN:
            self.simulated_variance = self.AUTO_FLICKER_MIN
            # Bounce back slightly to avoid getting stuck at min
            self.simulated_variance += 0.001 
        elif self.simulated_variance > self.AUTO_FLICKER_MAX:
            self.simulated_variance = self.AUTO_FLICKER_MAX
            self.simulated_variance -= 0.001

    async def _update_movement_metrics(self):
        """Calculates variance from IMU and adds simulated turbulence."""
        x, y, z = self.imu.read_accel()
        magnitude = math.sqrt(x**2 + y**2 + z**2)
        self.accel_history.append(magnitude)
        
        # 1. Get Real Physics
        real_variance = self._calculate_flicker_variance()
        self.mean_movement_speed = self._calculate_mean_speed()
        
        # 2. Update Simulated Physics
        self._update_simulated_turbulence()
        
        # 3. Combine: The flame feels the sum of Real + Simulated shaking
        self.flicker_variance = real_variance + self.simulated_variance

    def _update_flicker_logic(self):
        """
        Updates the state of the flicker using a target-based model.
        Now driven by the combined (Real + Simulated) variance.
        """
        chance = self.NEW_TARGET_MIN_CHANCE + (self.flicker_variance * self.NEW_TARGET_VARIANCE_FACTOR)
        
        if urandom.uniform(0, 1) < chance:
            if self.flicker_variance < self.LOW_VARIANCE_THRESHOLD:
                self.flicker_target = 0.0
            else:
                self.flicker_target = urandom.uniform(-1.0, 1.0)
        
        self.flicker_position += (self.flicker_target - self.flicker_position) * self.FLICKER_SMOOTHING

        # Vertical height is still primarily driven by sustained real movement speed,
        # but we add a little noise so the auto-flicker affects height slightly too.
        dynamic_component = self.mean_movement_speed * self.HEIGHT_SPEED_SENSITIVITY
        
        # Add a tiny bit of height noise based on our simulated variance
        auto_height_noise = (self.simulated_variance * 5.0) 
        if urandom.getrandbits(1): auto_height_noise = -auto_height_noise
        
        target_height = self.MAX_FLAME_HEIGHT - dynamic_component + auto_height_noise
        
        self.flame_height += (target_height - self.flame_height) * 0.1
        self.flame_height = max(self.MIN_FLAME_HEIGHT, min(self.MAX_FLAME_HEIGHT, self.flame_height))

    def _generate_led_brightness(self):
        front_leds = [0] * 6 
        back_leds = [0] * 6 

        front_factor = max(0, 1 - self.flicker_position)
        back_factor = max(0, 1 + self.flicker_position)

        for i in range(6): 
            led_pos_norm = i / 5 
            
            if led_pos_norm <= self.flame_height:
                relative_pos = led_pos_norm / self.flame_height if self.flame_height > 0 else 0
                falloff = max(0, math.sin(relative_pos * math.pi)) ** 0.7
                brightness = self.BASE_BRIGHTNESS * falloff

                front_leds[i] = int(brightness * front_factor)
                back_leds[i] = int(brightness * back_factor)
            else:
                front_leds[i] = 0
                back_leds[i] = 0
                
        return [front_leds, back_leds]

    async def update(self):
        await self._update_movement_metrics()
        
        self._update_flicker_logic()
        brightness_array = self._generate_led_brightness()
        
        await self.leds.set_flame_sides_brightness(brightness_array)
        
        self.debug_counter += 1
        if self.debug_counter >= self.DEBUG_PRINT_INTERVAL:
            self.debug_counter = 0
            # debug_msg = (
            #     f"[LowBat] RealVar: {self.flicker_variance - self.simulated_variance:.4f} | "
            #     f"AutoVar: {self.simulated_variance:.4f}"
            # )
            # print(debug_msg)

        await asyncio.sleep_ms(1)