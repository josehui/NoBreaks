"""A fake `adb` whose phone is being played by a person: `adb shell getevent` prints their touches as they happen.

FAKE_PERSON   what they do, as JSON: [[seconds before it, {"tap": [x, y]} or {"swipe": [x1, y1, x2, y2]} or {"front": "some.app"}], ...]
FAKE_GAME     address of the fake Appium server, where each tap also reaches the game

The numbers of the touch panel differ from the pixels, as on real phones: 0 to 4319 across 1080 pixels, 0 to 9599 down 2400.
"""

import json
import os
import sys
import time
import urllib.request

DEVICE = "/dev/input/event4"
CODES = {
    "EV_SYN": 0, "EV_KEY": 1, "EV_ABS": 3, "SYN_REPORT": 0, "BTN_TOUCH": 0x14A, "BTN_TOOL_FINGER": 0x145,
    "ABS_MT_SLOT": 0x2F, "ABS_MT_TRACKING_ID": 0x39, "ABS_MT_POSITION_X": 0x35, "ABS_MT_POSITION_Y": 0x36,
}  # fmt: skip


def about_devices(labels: bool) -> None:
    def name(code: str) -> str:
        return f"{code:<22}" if labels else f"{CODES[code]:04x} "

    print("add device 1: /dev/input/event0\n  name:     \"gpio-keys\"\n  events:")
    print("    KEY (0001): " + ("KEY_VOLUMEUP" if labels else "0073") + "\n  input props:\n    <none>")
    print(f"add device 2: {DEVICE}\n  name:     \"touchpanel\"\n  events:")
    print("    KEY (0001): " + " ".join(name(c).strip() for c in ("BTN_TOOL_FINGER", "BTN_TOUCH")))
    for n, (code, top) in enumerate({"ABS_MT_SLOT": 9, "ABS_MT_POSITION_X": 4319, "ABS_MT_POSITION_Y": 9599, "ABS_MT_TRACKING_ID": 65535}.items()):
        print(("    ABS (0003): " if n == 0 else " " * 16) + f"{name(code)}: value 0, min 0, max {top}, fuzz 0, flat 0, resolution 0")
    print("  input props:\n    INPUT_PROP_DIRECT")


def stream(labels: bool, times: bool, all_devices: bool) -> None:
    def event(kind: str, code: str, value: int) -> None:
        shown = {("BTN_TOUCH", 1): "DOWN", ("BTN_TOUCH", 0): "UP"}.get((code, value), f"{value & 0xFFFFFFFF:08x}")
        what = f"{kind:<12} {code:<20} {shown:<20}" if labels else f"{CODES[kind]:04x} {CODES[code]:04x} {value & 0xFFFFFFFF:08x}"
        print((f"[{time.monotonic():15.6f}] " if times else "") + (f"{DEVICE}: " if all_devices else "") + what, flush=True)

    def finger(x: float, y: float) -> None:
        event("EV_ABS", "ABS_MT_POSITION_X", round(x / 1080 * 4320))
        event("EV_ABS", "ABS_MT_POSITION_Y", round(y / 2400 * 9600))
        event("EV_SYN", "SYN_REPORT", 0)

    def tell_game(what: dict) -> None:
        request = urllib.request.Request(os.environ["FAKE_GAME"] + "/human", json.dumps(what).encode())
        urllib.request.urlopen(request, timeout=5).close()

    for n, (pause, what) in enumerate(json.loads(os.environ["FAKE_PERSON"])):
        time.sleep(pause)
        if "front" in what:
            tell_game(what)
            continue
        points = what.get("tap") or what["swipe"]
        event("EV_ABS", "ABS_MT_TRACKING_ID", 100 + n)
        event("EV_KEY", "BTN_TOUCH", 1)
        finger(*points[:2])
        if "swipe" in what:
            for part in range(1, 7):
                time.sleep(0.03)
                finger(*(a + (b - a) * part / 6 for a, b in zip(points[:2], points[2:])))
        time.sleep(0.08)
        event("EV_ABS", "ABS_MT_TRACKING_ID", -1)
        event("EV_KEY", "BTN_TOUCH", 0)
        event("EV_SYN", "SYN_REPORT", 0)
        if "tap" in what:
            tell_game(what)
    tell_game({"finished": True})
    while True:
        time.sleep(1)


def main() -> None:
    args = sys.argv[1:]
    while args and args[0] in ("-s", "-H", "-P"):
        args = args[2:]
    words = " ".join(args).split()
    if words[:1] == ["devices"]:
        print("List of devices attached\nfake:5555\tdevice\n")
    elif words[:1] in (["shell"], ["exec-out"]) and words[1:2] == ["getevent"]:
        flags = "".join(w[1:] for w in words[2:] if w.startswith("-"))
        named = any(w.startswith("/dev/") for w in words[2:])
        if named and DEVICE not in words:
            while True:
                time.sleep(1)  # another input device: nobody touches it
        about_devices("l" in flags) if set(flags) & set("pi") else stream("l" in flags, "t" in flags, not named)
    elif words[1:] in (["wm", "size"],):
        print("Physical size: 1080x2400")
    else:
        sys.exit(f"fake adb: unknown command {words}")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, BrokenPipeError):
        pass
