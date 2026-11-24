"""Tiny UI automation helper for the emulator (adb + uiautomator).

  python ui.py tap "regex"        tap the first element whose text/description matches (case-insensitive)
  python ui.py longpress "regex"  long-press it
  python ui.py exists "regex"     exit code 0 if such an element is on screen
  python ui.py texts              print all visible texts
  python ui.py shot out.png       save a screenshot
  python ui.py back | home | key NAME | swipe x1 y1 x2 y2 [ms] | type "text"
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ADB = os.path.join(os.environ["LOCALAPPDATA"], "Android", "Sdk", "platform-tools", "adb.exe")
ENV = dict(os.environ, MSYS_NO_PATHCONV="1")


def adb(*args: str, binary: bool = False):
    p = subprocess.run([ADB, *args], capture_output=True, env=ENV, timeout=60)
    return p.stdout if binary else p.stdout.decode("utf-8", "replace")


def dump() -> ET.Element:
    for _ in range(3):
        adb("shell", "uiautomator", "dump", "/sdcard/ui.xml")
        xml = adb("shell", "cat", "/sdcard/ui.xml")
        i = xml.find("<?xml")
        if i >= 0:
            try:
                return ET.fromstring(xml[i:])
            except ET.ParseError:
                pass
        time.sleep(0.5)
    raise SystemExit("could not read the screen")


def nodes(root: ET.Element):
    for n in root.iter("node"):
        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.get("bounds", ""))
        if m:
            x1, y1, x2, y2 = map(int, m.groups())
            yield n, ((x1 + x2) // 2, (y1 + y2) // 2), (x1, y1, x2, y2)


def find(pattern: str):
    """First element matching the pattern (UI_PICK=last picks the last one, e.g. the lower of two identical buttons)."""
    rx = re.compile(pattern, re.I | re.M)
    root = dump()
    hits = []
    for n, centre, box in nodes(root):
        label = f"{n.get('text', '')}\n{n.get('content-desc', '')}"
        if rx.search(label) and (box[2] - box[0]) > 0 and box[1] >= 0 and box[3] <= 2400:
            hits.append((n, centre))
    if not hits:
        return None, None
    return hits[-1] if os.environ.get("UI_PICK") == "last" else hits[0]


def main() -> int:
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd in ("tap", "longpress"):
        deadline = time.time() + float(os.environ.get("UI_WAIT", "8"))
        while True:
            n, c = find(args[0])
            if n is not None:
                if cmd == "tap":
                    adb("shell", "input", "tap", str(c[0]), str(c[1]))
                else:
                    adb("shell", "input", "swipe", str(c[0]), str(c[1]), str(c[0]), str(c[1]), "900")
                print(f"{cmd} {c} '{(n.get('text') or n.get('content-desc'))[:50]}'")
                return 0
            if time.time() > deadline:
                print(f"not found: {args[0]}")
                return 1
            time.sleep(0.7)
    if cmd == "exists":
        n, _ = find(args[0])
        return 0 if n is not None else 1
    if cmd == "texts":
        for n, c, _b in nodes(dump()):
            t = (n.get("text") or n.get("content-desc") or "").strip()
            if t:
                print(f"{c}  {t[:80]}")
        return 0
    if cmd == "shot":
        data = adb("exec-out", "screencap", "-p", binary=True)
        with open(args[0], "wb") as fh:
            fh.write(data)
        print(f"saved {len(data)} bytes")
        return 0
    if cmd == "back":
        adb("shell", "input", "keyevent", "KEYCODE_BACK")
    elif cmd == "home":
        adb("shell", "input", "keyevent", "KEYCODE_HOME")
    elif cmd == "key":
        adb("shell", "input", "keyevent", args[0])
    elif cmd == "swipe":
        adb("shell", "input", "swipe", *args[:4], *(args[4:5] or ["300"]))
    elif cmd == "type":
        adb("shell", "input", "text", args[0].replace(" ", "%s"))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
