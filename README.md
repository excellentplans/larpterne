# Larpterne

**A physics-based, reactive smart lantern for Live Action Role-Playing.**

The **Larpterne** is a sensor-driven device based on the **RP2040** microcontroller. It simulates candle physics using real-time accelerometer data, manages power efficiency via a custom soft-latch circuit, and adapts brightness to ambient light conditions.

## Hardware Architecture

The system relies on the **Raspberry Pi RP2040** running **MicroPython**.

| Component | Function |
| :--- | :--- |
| **RP2040** | Microcontroller |
| **TLC59116** | 16-Channel I2C constant-current LED Driver |
| **MMA8452Q** | 3-Axis Accelerometer (I2C) |
| **GL5516** | Photoresistor (Analog Light Sensor) |
| **MP2625** | Switching Charger |
| **TPS63021** | Buck-Boost Converter (Stable 3.3V rail) |
| **HUSB237** | USB-PD Sink Controller (Requests 9V/12V) |

## Features

### Physics Simulation (`NormalMode`)
The flame animation is generated in real-time based on **IMU data** (MMA8452Q):
* **Draft Simulation:** Movement variance correlates with accelerometer data; shaking increases flicker intensity.
* **Air Resistance:** Sustained movement reduces flame height.
* **Tilt-Extinguish:** Horizontal tilt (>0.7G) extinguishes the LEDs. Reorienting the device vertically reignites the flame.

### Power Management
* **Soft-Latch:** The software controls a MOSFET latch to cut power completely (0µA consumption) when off.
* **Regulation:** A buck-boost converter maintains constant brightness down to 2.5V battery voltage.
* **Low Voltage Cutoff:** System powers down automatically below 2.0V.
* **Charging:** USB-C connection triggers a battery status animation.

### Ambient Adaptation (`StandbyMode`)
Designed for camp usage, this mode disables output during daylight.
* **Stealth Check:** In low light, the system periodically reduces LED brightness to sample the photoresistor without interference from self-illumination.

### Utility
* **SuperBright:** Drives all LEDs at 100% duty cycle (flashlight function).

## Software Structure

The codebase uses `uasyncio` for cooperative multitasking. This allows concurrent animation rendering (100Hz) and sensor polling.

```text
laterne/
├── boot.py               # Hardware initialization (sets Soft Latch pin HIGH)
├── main.py               # Task scheduler & Mode Manager (Asyncio loop)
├── config.py             # Pin definitions and global constants
├── drivers/
│   ├── led_driver.py     # TLC59116 driver (Optimized bulk-write)
│   └── imu_mma8452q.py   # MMA8452Q I2C driver
├── modes/
│   ├── base_mode.py      # Abstract base class
│   ├── normal_mode.py    # Candle physics engine
│   ├── standby_mode.py   # Light-sensing logic
│   └── charging_mode.py  # USB connection handler
└── utils/
    ├── battery_check.py  # Voltage reading & LED bar-graph logic
    ├── soft_latch.py     # Power button state machine
    └── watchdog.py       # Background monitoring (USB events, Low Bat)
````

### Technical Implementation Details

  * **I2C Optimization:** `led_driver.py` updates all 12 LEDs in a single I2C transaction to minimize bus latency.
  * **Calibration:** `normal_mode.py` calibrates the gravity vector upon initialization to account for the device's center of gravity.

## Setup & Installation

1.  **Flash MicroPython:** Install the standard RP2040 MicroPython `.uf2`.
2.  **Upload Code:** Copy the contents of the `laterne/` directory to the root (`/`) of the device. `boot.py` must reside at the root.
3.  **Pin Configuration:** Verify pin assignments in `config.py` if using a custom PCB.

<!-- end list -->

```python
# Example config.py snippet
MODE_SWITCH_PIN = 15
LATCH_PIN       = 19
SDA_PIN         = 20
SCL_PIN         = 21
```

## Controls

| Input | Action | Function |
| :--- | :--- | :--- |
| **Top Button** | Short Press | Cycle Modes (Candle → Flashlight → Nightlight) |
| **Top Button** | Hold (\>1s) | Display Battery Level (1-6 LEDs) |
| **Bottom Button** | Short Press | **Power On:** Boot & Latch<br>**Power Off:** Fade out & Unlatch |

## Configuration Parameters

Physics behavior is defined in `modes/normal_mode.py`:

  * `ACCEL_HISTORY_SIZE`: Determines flame inertia (higher values = liquid-like; lower = gas-like).
  * `HEIGHT_SPEED_SENSITIVITY`: Sets the magnitude of flame reduction during movement.
  * `TILT_THRESHOLD_G`: Sets the sensitivity for the extinguish function.
