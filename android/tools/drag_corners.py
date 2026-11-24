"""Drag the four corner handles of the app's corner editor onto given image coordinates.

  python drag_corners.py <img_w> <img_h> <screen_left> <screen_top> <screen_right> <screen_bottom> x1,y1 x2,y2 x3,y3 x4,y4

The screen box is where the picture is drawn (real pixels); the four points are the card corners in
picture coordinates in the order TL, TR, BR, BL. Handles start at 10 %/90 % of the picture.
"""

from __future__ import annotations

import math
import os
import subprocess
import sys

ADB = os.path.join(os.environ["LOCALAPPDATA"], "Android", "Sdk", "platform-tools", "adb.exe")
SLOP = 0.0  # the editor follows the finger exactly (no touch-slop lag), so no compensation is needed


def main() -> None:
    w, h, left, top, right, bottom = (float(v) for v in sys.argv[1:7])
    targets = [tuple(float(c) for c in p.split(",")) for p in sys.argv[7:11]]
    sx, sy = (right - left) / w, (bottom - top) / h

    def to_screen(x: float, y: float) -> tuple[float, float]:
        return left + x * sx, top + y * sy

    starts = [to_screen(w * 0.1, h * 0.1), to_screen(w * 0.9, h * 0.1), to_screen(w * 0.9, h * 0.9), to_screen(w * 0.1, h * 0.9)]
    for start, target in zip(starts, targets):
        goal = to_screen(*target)
        dx, dy = goal[0] - start[0], goal[1] - start[1]
        dist = math.hypot(dx, dy) or 1.0
        k = 1 + SLOP / dist
        end = (start[0] + dx * k, start[1] + dy * k)
        cmd = [ADB, "shell", "input", "swipe", *(str(round(v)) for v in (*start, *end)), "500"]
        print("swipe", [round(v) for v in start], "->", [round(v) for v in end], "(goal", [round(v) for v in goal], ")")
        subprocess.run(cmd, env=dict(os.environ, MSYS_NO_PATHCONV="1"), check=True)


if __name__ == "__main__":
    main()
