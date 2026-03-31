import machine
import time
# Immediately configure GPIO19 as an output
p19 = machine.Pin(19, machine.Pin.OUT, machine.Pin.PULL_DOWN)
p19.value(0)
pass