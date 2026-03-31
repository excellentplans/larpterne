import machine
import time
import utime

# === I2C & TLC59116 LED Driver Setup ===
I2C_SDA = 20
I2C_SCL = 21
I2C_FREQ = 400_000
TLC59116_ADDR = 0x60

i2c = machine.I2C(0, sda=machine.Pin(I2C_SDA),
                     scl=machine.Pin(I2C_SCL),
                     freq=I2C_FREQ)

# Init TLC59116 (MODE1 & MODE2)
i2c.writeto_mem(TLC59116_ADDR, 0x00, b'\x00')  # MODE1: normal
i2c.writeto_mem(TLC59116_ADDR, 0x01, b'\x00')  # MODE2: default

# LEDOUT0..3 => PWM mode
for reg in range(0x14, 0x18):
    i2c.writeto_mem(TLC59116_ADDR, reg, b'\xAA')

# PWM registers for channels 0..15
pwm_regs = [0x02 + i for i in range(16)]

# Brightness levels
LOW_BRIGHTNESS = 20
FLASH_BRIGHTNESS = 255
FLASH_DURATION = 0.3

def set_all_leds(brightness):
    for reg in pwm_regs:
        i2c.writeto_mem(TLC59116_ADDR, reg, bytes([brightness]))

def flash_leds():
    set_all_leds(FLASH_BRIGHTNESS)
    time.sleep(FLASH_DURATION)
    set_all_leds(LOW_BRIGHTNESS)

# === Single-Pin Soft-Latch on GPIO19 ===
# Start pin as input with pull-up, so the user must press + release to latch on.
latch_pin = machine.Pin(19, machine.Pin.IN, machine.Pin.PULL_UP)
debounce_ms = 50

def wait_for_button_press():
    """Block until button is pressed (active low) and debounced."""
    while latch_pin.value() == 1:
        time.sleep_ms(10)
    time.sleep_ms(debounce_ms)
    if latch_pin.value() == 0:
        return True
    return False

def wait_for_button_release():
    """Block until button is released (goes high)."""
    while latch_pin.value() == 0:
        time.sleep_ms(10)
    time.sleep_ms(debounce_ms)

latched_on = False

# Set LED defaults
set_all_leds(LOW_BRIGHTNESS)

print("Soft-latch demo with press-and-release logic.")
print("1) Insert battery => device off.")
print("2) Press & release button to latch on (if button held at startup, it will be ignored).")
print("3) Press & release button again to unlatch (power off).")

# --- New: Ignore any button press held down at startup ---
if latch_pin.value() == 0:
    print("Button held at startup detected. Waiting for release before processing events.")
    wait_for_button_release()

while True:
    if not latched_on:
        # User must press+release to latch on
        if wait_for_button_press():
            print("Button pressed => Latching on.")
            flash_leds()
            # Wait for user to release before locking on, to avoid immediate toggling
            # wait_for_button_release()
            
            # Drive pin low => latched state
            latch_pin.init(mode=machine.Pin.OUT)
            latch_pin.value(0)
            latched_on = True
            print("Latched ON. System remains on, LED at 20%.")
    else:
        # Already latched. Temporarily switch pin to input to sense the button.
        latch_pin.init(mode=machine.Pin.IN, pull=machine.Pin.PULL_UP)
        if wait_for_button_press():
            print("Button pressed => Unlatching.")
            flash_leds()
            wait_for_button_release()
            
            # Now drive pin high to unlatch
            latch_pin.init(mode=machine.Pin.OUT)
            latch_pin.value(0)
            latched_on = False
            print("Pin driven high => power off soon.")
            time.sleep(0.5)
        else:
            # Ensure we remain latched.
            latch_pin.init(mode=machine.Pin.OUT)
            latch_pin.value(1)
            time.sleep_ms(50)
