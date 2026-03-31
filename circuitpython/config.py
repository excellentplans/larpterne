# config.py
# Stores pin assignments and constants for CircuitPython on RP2040
import board

MODE_SWITCH_PIN = board.GP15       # GPIO15
LATCH_PIN       = board.GP19       # GPIO19
LED_RESET_PIN   = board.GP8        # GPIO8
SDA_PIN         = board.GP20       # GPIO20
SCL_PIN         = board.GP21       # GPIO21
BATTERY_ADC     = board.GP26       # ADC0 = GP26 on RP2040
PHOTO_PIN       = board.GP27       # ADC1 = GP27 on RP2040
MIC_DATA_PIN    = board.GP17       # GPIO17
MIC_CLK_PIN     = board.GP18       # GPIO18
IMU_INT_PIN     = board.GP14       # GPIO14
CHG_STATUS_PIN  = board.GP13       # GPIO13

LOW_BATT_THRESHOLD = 3.2           # volts
