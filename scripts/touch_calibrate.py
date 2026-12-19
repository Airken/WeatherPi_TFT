#!/usr/bin/env python3
"""
Touchscreen calibration helper (run on the Pi, as root):

    sudo ~/env/bin/python scripts/touch_calibrate.py [/dev/input/touchscreen]

Tap the four screen corners (as close to the edge as possible), then press Ctrl+C.
Prints the raw range and a "TOUCH" block for config.json. Works alongside the running
service (input devices can be read by several processes).
"""
import struct
import sys

dev = sys.argv[1] if len(sys.argv) > 1 else "/dev/input/touchscreen"
fmt = "LLHHi" if struct.calcsize("L") == 4 else "QQHHi"
size = struct.calcsize(fmt)
x = y = None
taps = []
down = False
print(f"Reading {dev} - tap the 4 corners (top-left, top-right, bottom-right, bottom-left), then Ctrl+C")
try:
    with open(dev, "rb") as f:
        while True:
            _, _, ev_type, code, value = struct.unpack(fmt, f.read(size))
            if ev_type == 3 and code == 0:
                x = value
            elif ev_type == 3 and code == 1:
                y = value
            elif ev_type == 1 and code in (272, 330):
                if value == 1:
                    down = True
                elif value == 0 and down and x is not None and y is not None:
                    down = False
                    taps.append((x, y))
                    print(f"  tap {len(taps)}: raw x={x} y={y}")
except KeyboardInterrupt:
    pass

if len(taps) < 4:
    sys.exit("\nNeed 4 corner taps.")
tl, tr, br, bl = taps[:4]
xs, ys = [t[0] for t in taps[:4]], [t[1] for t in taps[:4]]
swap = abs(tl[1] - tr[1]) > abs(tl[0] - tr[0])         # moving right changed raw y -> axes swapped
if swap:
    tl, tr, br, bl = [(b, a) for a, b in (tl, tr, br, bl)]
    xs, ys = ys, xs
invert_x = tr[0] < tl[0]
invert_y = bl[1] < tl[1]
print("\nSuggested config.json block:")
print('  "TOUCH": {')
print(f'    "X_MIN": {min(xs)}, "X_MAX": {max(xs)}, "Y_MIN": {min(ys)}, "Y_MAX": {max(ys)},')
print(f'    "INVERT_X": {str(invert_x).lower()}, "INVERT_Y": {str(invert_y).lower()}, "SWAP_XY": {str(swap).lower()}')
print('  },')
