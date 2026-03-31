import board
import digitalio

# Immediately configure GP19 as an output and pull LOW to engage soft-latch
p19 = digitalio.DigitalInOut(board.GP19)
p19.direction = digitalio.Direction.OUTPUT
p19.value = False
