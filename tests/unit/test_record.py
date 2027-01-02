"""`nobreaks record`: what is kept and what is not, on a made-up clock; and the real command with a fake adb in a real terminal."""

import fcntl
import json
import os
import pty
import signal
import struct
import subprocess
import sys
import termios
import threading
import time
from collections import deque
from pathlib import Path

import pytest

from nobreaks.phone import PhoneError
from nobreaks.record import Fingers, Panel, Recording, find_panel

sys.path.insert(0, str(Path(__file__).parents[1] / "accept"))
from fake_appium import GAME, serve

ONEPLUS = Panel("/dev/input/event8", (0, 5759), (0, 12863))
SIZE = (1080, 2412)
X, Y, SLOT, FINGER = "ABS_MT_POSITION_X", "ABS_MT_POSITION_Y", "ABS_MT_SLOT", "ABS_MT_TRACKING_ID"

def picture(name: str, size=SIZE) -> bytes:
    return b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", *size) + name.encode()

def down(x=None, y=None):
    return [(FINGER, 7), *([(X, x)] if x is not None else []), *([(Y, y)] if y is not None else []), ("SYN_REPORT", 0)]

UP = [(FINGER, -1), ("SYN_REPORT", 0)]

class Play:
    """Seconds are those of this computer. The phone's clock is 500 s behind, and falls back by `slept`."""

    def __init__(self, folder: Path):
        self.folder, self.lines, self.slept = folder, deque(), 0.0
        self.recording = Recording("some.game", folder, ONEPLUS)

    def events(self, at, events, delay=0.01):
        for code, value in events:
            self.lines.append((at + delay, f"[{at - 500 - self.slept:15.6f}] EV_ABS       {code:<20} {value & 0xFFFFFFFF:08x}            "))

    def tap(self, at, x=2880, y=6432, delay=0.01):
        self.events(at, down(x, y), delay)
        self.events(at + 0.1, UP, delay)

    def check(self, at, good=True):
        self.recording.check(at, at + 0.1, good, self.lines)

    def look(self, at, name, good=True, size=SIZE):
        """A picture that takes 0.3 s, then a check."""
        self.recording.picture(at, at + 0.3, picture(name, size))
        self.check(at + 0.3, good)

    def kept(self):
        """(touch, name of its picture) of each, without the last line."""
        try:
            steps = [json.loads(line) for line in (self.folder / "steps.jsonl").read_text().splitlines()]
        except FileNotFoundError:
            return []
        return [(s["do"], (self.folder / s["picture"]).read_bytes()[24:].decode()) for s in steps if s["do"]]

    def files(self):
        return [p.name for p in self.folder.rglob("*.png")]

@pytest.fixture
def play(tmp_path):
    return Play(tmp_path)

MIDDLE = {"tap": [540, 1206]}

# --- What is kept ---------------------------------------------------------------------------------------------

def test_a_touch_gets_the_last_picture_that_was_complete_before_it(play):
    play.check(1000)
    play.look(1001, "first")
    play.tap(1002.1)  # during the second picture
    play.look(1002, "second")
    assert play.kept() == []  # the second began before the finger went up
    play.look(1003, "third")
    assert play.kept() == [(MIDDLE, "first")]
    play.recording.finish()
    last = json.loads((play.folder / "steps.jsonl").read_text().splitlines()[-1])
    assert last["do"] is None and (play.folder / last["picture"]).read_bytes() == picture("third")

def test_lines_that_arrive_late_get_the_picture_of_their_own_time(play):
    play.check(1000)
    play.look(1001, "a")
    play.tap(1001.6)
    play.look(1002, "b")
    play.tap(1002.5, delay=0.9)
    play.look(1003, "c")
    play.look(1004, "d")
    assert play.kept() == [(MIDDLE, "a"), (MIDDLE, "b")]

def test_a_long_touch_while_pictures_come_fast(play):
    """The number of pictures during a touch must not matter, and a finger that stays down must not fill the memory."""
    play.check(1000)
    play.look(1001, "before")
    play.events(1001.45, down(2880, 6432))
    play.events(1011.45, UP)
    most = 0
    for n in range(1100):
        at = 1001.5 + n / 100
        play.recording.picture(at, at + 0.004, picture(f"during {n}"))
        play.recording.check(at + 0.005, at + 0.009, True, play.lines)
        most = max(most, len(play.recording._pictures))
    assert play.kept() == [(MIDDLE, "before")]
    assert most < 250  # two seconds of them

def test_an_app_that_opens_during_a_picture(play):
    play.check(1000)
    play.look(1001, "game")
    play.look(1002, "bank", good=False)
    play.recording.finish()
    assert [p.read_bytes()[24:] for p in play.folder.rglob("*.png")] == [b"game"]

def test_an_app_that_opens_just_before_a_touch(play):
    play.check(1000)
    play.look(1001, "game")
    play.tap(1001.6)  # nobody knows yet that the bank is in front
    play.check(1002, good=False)
    play.check(1003)
    play.look(1004, "game")
    play.look(1005, "game")
    assert (play.kept(), play.files(), play.recording.left_out) == ([], [], 1)

def test_checks_too_far_apart_prove_nothing(play):
    play.check(1000)
    play.look(1001, "before")
    play.tap(1002)
    play.look(1005, "after")
    play.look(1006, "later")
    assert (play.kept(), play.recording.left_out) == ([], 1)
    play.tap(1006.5)
    play.look(1007, "next")
    assert play.kept() == [(MIDDLE, "later")]  # the picture after the gap was not proven either

def test_pin_after_the_phone_slept(play):
    """Its clock stood still for 60 s, so by the old difference the PIN was typed while the app was in front."""
    play.check(1000)
    for at in range(1001, 1061):
        play.look(at, f"game {at}")
    play.tap(1060.5)
    play.look(1061, "game")
    play.check(1062, good=False)
    play.slept = 60
    play.tap(1122)
    play.tap(1122.3)
    play.check(1123, good=False)
    play.tap(1123.3)
    play.check(1123.8)
    play.look(1124, "unlocked")
    play.tap(1124.6)
    play.look(1125, "later")
    assert play.kept() == [(MIDDLE, "game 1060"), (MIDDLE, "unlocked")]
    assert play.recording.left_out == 3

def test_a_short_sleep_between_two_checks_costs_one_touch(play):
    play.check(1000)
    play.look(1001, "a")
    play.tap(1001.5)
    play.look(1002, "b")
    play.slept = 2
    play.tap(1003.5)
    play.look(1004, "c")
    play.tap(1004.5)
    play.look(1005, "d")
    assert play.kept() == [(MIDDLE, "a"), (MIDDLE, "c")]
    assert play.recording.left_out == 1

def test_the_first_touch_after_a_sleep_is_kept(play):
    play.check(1000)
    play.look(1001, "a")
    play.tap(1001.5)
    play.look(1002, "b")
    play.check(1003, good=False)
    play.slept = 60
    play.check(1070)
    play.look(1071, "c")
    play.tap(1071.5)
    play.look(1072, "d")
    assert play.kept() == [(MIDDLE, "a"), (MIDDLE, "c")]

def test_a_touch_that_began_in_another_app_and_whose_end_is_held_back(play):
    play.check(1000, good=False)
    play.events(1001.5, down(2880, 6432))
    play.check(1002, good=False)
    play.check(1003)
    play.look(1003.3, "game")
    play.events(1002, UP, delay=2.3)  # by this line alone, the finger went down at 1003.8
    play.look(1004.5, "later")
    play.look(1005, "latest")
    assert (play.kept(), play.recording.left_out) == ([], 1)

def test_a_touch_whose_first_line_was_held_back(play):
    play.check(1000)
    play.look(1001, "a")
    play.events(1001.5, down(2880, 6432), delay=1.5)
    play.events(1003, UP)
    play.look(1003.2, "b")
    play.look(1004, "c")
    assert (play.kept(), play.recording.left_out) == ([], 1)

def test_an_app_that_comes_to_the_front_during_a_picture(play):
    play.check(1000, good=False)
    play.look(1001, "bank and then game")
    play.recording.finish()
    assert play.files() == []

def test_old_numbers_are_not_used_after_lost_events(play):
    play.check(1000)
    play.look(1001, "a")
    play.events(1001.4, [*down(2880, 6432), *UP, ("SYN_DROPPED", 0), *down(y=3216), *UP])
    play.look(1002, "b")
    assert (play.kept(), play.recording.left_out) == ([(MIDDLE, "a")], 1)

def test_a_touch_after_coming_back_needs_a_new_picture(play):
    play.check(1000)
    play.look(1001, "old")
    play.check(1002, good=False)
    play.check(1003)
    play.tap(1003.2)
    play.look(1003.3, "new")
    play.look(1004, "newer")
    assert (play.kept(), play.recording.left_out) == ([], 1)

def test_a_screen_that_turns_just_after_a_picture(play):
    play.check(1000)
    play.look(1001, "upright")
    play.tap(1001.6)
    with pytest.raises(PhoneError, match="turned"):
        play.look(1002, "turned", size=(2412, 1080))
    assert play.kept() == []

# --- Fingers --------------------------------------------------------------------------------------------------

def test_numbers_that_did_not_change_are_left_out_by_android(play):
    play.check(1000)
    play.look(1001, "a")
    play.tap(1001.5, x=2880, y=6432)
    play.look(1002, "b")
    play.events(1002.5, down(y=3216))
    play.events(1002.6, UP)
    play.look(1003, "c")
    play.events(1003.5, down())
    play.events(1003.6, UP)
    play.look(1004, "d")
    assert [do for do, _ in play.kept()] == [MIDDLE, {"tap": [540, 603]}, {"tap": [540, 603]}]

def test_swipe_and_a_finger_that_shakes(play):
    play.check(1000)
    play.look(1001, "a")
    for at, to in ((1001.5, 6432 - 100), (1002.5, 3216)):
        play.events(at, down(2880, 6432))
        play.events(at + 0.1, [(Y, to), ("SYN_REPORT", 0)])
        play.events(at + 0.2, UP)
        play.look(at + 0.5, "next")
    assert [do for do, _ in play.kept()] == [MIDDLE, {"swipe": [540, 1206, 540, 603]}]

@pytest.mark.parametrize("during", [[(SLOT, 1), *down(100, 100), *UP, (SLOT, 0)], [("SYN_DROPPED", 0)]], ids=["two fingers", "lost events"])
def test_left_out_and_then_it_goes_on(play, during):
    play.check(1000)
    play.look(1001, "a")
    play.events(1001.5, [*down(2880, 6432), *during, *UP])
    play.look(1002, "b")
    play.tap(1002.5)
    play.look(1003, "c")
    assert (play.kept(), play.recording.left_out) == ([(MIDDLE, "b")], 1)

def test_the_slot_in_use_at_the_start():
    fingers = Fingers(slot=3)
    lines = [(X, 5), (Y, 6), (SLOT, 0), *down(50, 60), *UP]
    touches = [t for c, v in lines if (t := fingers.read(9.0, f"[       1.000000] EV_ABS {c} {v & 0xFFFFFFFF:08x}"))]
    assert [(t.path[0], t.sound) for t in touches] == [((50, 60), True)]

@pytest.mark.parametrize(
    "x, y, raw, pixel",
    [((0, 5759), (0, 12863), (5759, 12863), [1079, 2411]), ((0, 5759), (0, 12863), (0, 0), [0, 0]),
     ((100, 1179), (-50, 2361), (640, 1156), [540, 1206]), ((0, 99), (0, 99), (120, -3), [1079, 0])],
)  # fmt: skip
def test_pixels(x, y, raw, pixel):
    assert Panel("", x, y).pixel(raw, SIZE) == pixel

def described(n: int, direct=True) -> str:
    return (
        f'add device {n}: /dev/input/event{n}\n  name:     "touchpanel"\n  events:\n    KEY (0001): BTN_TOUCH\n'
        "    ABS (0003): ABS_MT_SLOT           : value 2, min 0, max 9, fuzz 0, flat 0, resolution 0\n"
        "                ABS_MT_POSITION_X     : value 0, min 0, max 5759, fuzz 0, flat 0, resolution 0\n"
        "                ABS_MT_POSITION_Y     : value 0, min 0, max 12863, fuzz 0, flat 0, resolution 0\n"
        "                ABS_MT_TRACKING_ID    : value 0, min 0, max 65535, fuzz 0, flat 0, resolution 0\n"
        f"  input props:\n    {'INPUT_PROP_DIRECT' if direct else '<none>'}\n"
    )

def test_find_the_panel():
    assert find_panel(described(3, direct=False) + described(8)) == Panel("/dev/input/event8", (0, 5759), (0, 12863), 2)
    for text, found in (("", "none"), (described(3) + described(8), "event3, /dev/input/event8")):
        with pytest.raises(PhoneError, match=found):
            find_panel(text)

# --- The real command -----------------------------------------------------------------------------------------

ADB = """#!{python}
import os, sys, time, tty
from pathlib import Path
here, mode, args = Path(__file__).parent, os.environ["FAKE_MODE"], sys.argv[1:]
with open(here / "calls", "a") as f:
    f.write(" ".join(args) + "\\n")
if mode == "several":
    sys.exit("adb: more than one device/emulator")
if "-pl" in args:
    print((here / "panel").read_text())
    sys.exit()
if "-tt" in args and os.isatty(0):
    tty.setraw(0)
if "-tt" in args and mode == "no terminal":
    sys.exit("error: target doesn't support PTY args -Tt")
(here / "pid").write_text(str(os.getpid()))
while not (here / "touch").exists():
    time.sleep(0.01)
for kind, code, value in [("ABS", "ABS_MT_TRACKING_ID", "00000007"), ("KEY", "BTN_TOUCH", "DOWN"), ("ABS", "ABS_MT_POSITION_X", "00000b40"),
                          ("ABS", "ABS_MT_POSITION_Y", "00001920"), ("SYN", "SYN_REPORT", "00000000"),
                          ("ABS", "ABS_MT_TRACKING_ID", "ffffffff"), ("SYN", "SYN_REPORT", "00000000")]:
    print(f"[{{time.monotonic():15.6f}}] EV_{{kind:<9}} {{code:<20}} {{value:<20}}", end="\\r\\n", flush=True)
(here / "touched").touch()
if mode == "ends":
    time.sleep(3)
    sys.exit("error: device offline")
time.sleep(60)
"""

def own_terminal():
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    signal.signal(signal.SIGHUP, signal.SIG_DFL)  # ignored if the tests themselves run under nohup

class Terminal:
    def __init__(self, folder: Path, mode="", app=GAME):
        self.bin, self.out = folder / "bin", folder / "rec"
        self.bin.mkdir()
        (self.bin / "adb").write_text(ADB.format(python=sys.executable))
        (self.bin / "adb").chmod(0o755)
        (self.bin / "panel").write_text(described(8))
        self.server = serve(0)
        self.game = self.server.game
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.mode, self.app, self.process, self.printed = mode, app, None, b""
        self.env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "FAKE_MODE": mode}
        self.env.pop("PYTHONUNBUFFERED", None)  # it hides what a closed terminal does to the last flush

    def __enter__(self):
        return self

    def start(self):
        self.master, terminal = pty.openpty()
        command = [Path(sys.executable).parent / "nobreaks", "record", self.app, "--out", self.out, "--appium", f"http://127.0.0.1:{self.server.server_port}"]
        self.process = subprocess.Popen(command, stdin=terminal, stdout=terminal, stderr=terminal, env=self.env, start_new_session=True,
                                        preexec_fn=own_terminal)  # fmt: skip
        os.close(terminal)
        return self

    def wait_for(self, path: Path):
        until = time.monotonic() + 20
        while not path.exists():
            assert time.monotonic() < until and self.process.poll() is None, (path, self.end())
            time.sleep(0.01)

    def touch(self):
        self.wait_for(self.bin / "pid")
        self.wait_for(self.out / "recording.json")
        (self.bin / "touch").touch()
        self.wait_for(self.bin / "touched")

    def end(self) -> tuple[int, str]:
        code = self.process.wait(20)
        try:
            while data := os.read(self.master, 4096):
                self.printed += data
        except OSError:
            pass
        return code, self.printed.decode()

    def adb_lives(self) -> bool:
        try:
            os.kill(int((self.bin / "pid").read_text()), 0)
        except ProcessLookupError:
            return False
        return True

    def steps(self):
        return [json.loads(line)["do"] for line in (self.out / "steps.jsonl").read_text().splitlines()]

    def __exit__(self, *_):
        if self.process and self.process.poll() is None:
            self.process.kill()
            self.process.wait()
        if (self.bin / "pid").exists() and self.adb_lives():
            os.kill(int((self.bin / "pid").read_text()), signal.SIGKILL)
        self.server.shutdown()
        self.server.server_close()

TOUCHED = [{"tap": [540, 1200]}, None]

def test_ctrl_c_typed_right_after_a_touch(tmp_path):
    with Terminal(tmp_path) as t:
        t.out.mkdir(mode=0o755)
        t.out.chmod(0o755)
        t.start().touch()
        os.write(t.master, b"\x03")
        code, printed = t.end()
        assert (code, t.steps(), t.adb_lives()) == (0, TOUCHED, False), printed
        assert "1 touches kept" in printed and "WARNING" not in printed
        assert (t.bin / "calls").read_text().splitlines()[1:] == ["shell -tt getevent -lt /dev/input/event8"]
        assert t.out.stat().st_mode & 0o777 == 0o700
        assert {p.stat().st_mode & 0o777 for p in t.out.rglob("*") if p.is_file()} == {0o600}

def test_the_terminal_window_is_closed(tmp_path):
    with Terminal(tmp_path) as t:
        t.start().touch()
        os.close(t.master)
        assert (t.process.wait(20), t.steps(), t.adb_lives()) == (0, TOUCHED, False)

def test_a_phone_that_gives_no_terminal(tmp_path):
    with Terminal(tmp_path, "no terminal") as t:
        t.start().touch()
        os.write(t.master, b"\x03")
        code, printed = t.end()
        assert (code, t.steps()) == (0, TOUCHED) and "WARNING" in printed

def test_adb_ends_while_recording(tmp_path):
    with Terminal(tmp_path, "ends") as t:
        t.start().touch()
        code, printed = t.end()
        assert (code, t.steps()) == (1, TOUCHED)
        assert "ERROR adb stopped telling about touches: error: device offline" in printed and "Traceback" not in printed

def test_a_locked_phone_still_names_the_app(tmp_path):
    with Terminal(tmp_path) as t:
        t.game.locked = True
        t.start()
        t.wait_for(t.bin / "pid")
        (t.bin / "touch").touch()
        t.wait_for(t.bin / "touched")
        time.sleep(1)
        os.write(t.master, b"\x03")
        code, printed = t.end()
        assert code == 1 and "ERROR nothing was recorded" in printed
        assert list(t.out.iterdir()) == [] and t.game.shots == 0

def no_adb(t):
    (t.bin / "adb").unlink()
    t.env["PATH"] = str(t.bin)
    t.env.pop("ANDROID_HOME", None)

def landscape(t):
    draw = t.game.draw

    def turned(scale):
        canvas = draw(scale)
        canvas.w, canvas.h, canvas.rows = canvas.h, canvas.w, [bytearray(canvas.h * 3)] * canvas.w
        return canvas

    t.game.draw = turned

@pytest.mark.parametrize(
    "mode, change, why",
    [("several", lambda t: None, "adb sees several phones"), ("", no_adb, "adb was not found"), ("", landscape, "the screen is turned"),
     ("", lambda t: (t.bin / "panel").write_text(""), "one touch panel"), ("", lambda t: t.out.write_text("mine"), "File exists")],
    ids=["several phones", "no adb", "landscape", "no panel", "a file"],
)  # fmt: skip
def test_errors_are_clear(tmp_path, mode, change, why):
    with Terminal(tmp_path, mode) as t:
        change(t)
        code, printed = t.start().end()
        assert code == 1 and why in printed and "Traceback" not in printed
        assert t.out.read_text() == "mine" if t.out.is_file() else list(t.out.iterdir()) == []
