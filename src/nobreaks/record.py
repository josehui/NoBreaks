"""`nobreaks record`: keeps what a person does in one app, each touch with the picture from before it.

The rule of this file: nothing is written before it is proven that the app was in front, on an unlocked phone. Until then pictures and
touches are in memory only. All times are `time.monotonic()` of this computer, unless they are called times of the phone.
"""

import json
import os
import re
import shutil
import signal
import struct
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from nobreaks.phone import Phone, PhoneError

MAX_GAP = 3.0  # seconds; two checks further apart prove nothing about the time between them
MAX_LATE = 1.0  # seconds a line of getevent may be under way
LOOK_EVERY = 0.3  # seconds, while another app is in front
STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)

NOTICE = """Recording {app}. Play on the phone; Ctrl-C here ends it.
- Notifications, the shade they are in, and other windows over the app are recorded too: turn notifications off and leave the shade closed.
- Do not type a password: it would be in the pictures.
- A picture takes about 0.3 s, so a fast game cannot be recorded well."""
NO_TERMINAL = """WARNING this phone gives getevent no terminal, so it may hold touches back: the last ones may be lost, and touches in another app
could be taken for touches in this one. Stay in the app until the recording has ended."""

def record(app: str, out: str, url: str, say: Callable[[str], None]) -> None:
    """Returns when the user ends the recording. Anything that ends it earlier is a PhoneError or OSError; what was proven stays."""
    os.umask(0o077)
    folder = _empty_folder(Path(out))
    with Phone(url) as phone:
        adb = _adb(phone.udid)
        panel = find_panel(_ask(adb, "shell", "getevent", "-pl"))
        stop = threading.Event()
        for number in STOPS:
            if signal.getsignal(number) != signal.SIG_IGN:  # as under nohup
                signal.signal(number, lambda *_: stop.set())
        recording = Recording(app, folder, panel)
        lines = Lines(adb, panel.device, say)
        try:
            say(NOTICE.format(app=app))
            _watch(phone, app, recording, lines, stop)
        finally:
            lines.close()
            recording.finish()
            if recording.size:
                say(recording.summary())
    if lines.ended:
        raise PhoneError(f"adb stopped telling about touches: {lines.ended}")
    if not recording.size:
        raise PhoneError(f"nothing was recorded: {app} was not seen in front of an unlocked phone, or the phone answered too slowly")

def _watch(phone: Phone, app: str, recording: "Recording", lines: "Lines", stop: threading.Event) -> None:
    def check() -> bool:
        start = time.monotonic()
        good = not phone.locked() and phone.front() == app  # a locked phone goes on naming the app behind the lock screen
        recording.check(start, time.monotonic(), good, lines.arrived)
        return good

    good, last = check(), False
    while not last:
        last = stop.is_set() or bool(lines.ended)  # one more full round, which proves the last touch
        if good:
            start = time.monotonic()
            data = phone.screenshot()
            recording.picture(start, time.monotonic(), data)
        else:
            stop.wait(LOOK_EVERY)
        good = check()

def _empty_folder(folder: Path) -> Path:
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(folder.iterdir()):
        raise FileExistsError(f"{folder} has files in it; give a new folder")
    folder.chmod(0o700)
    return folder

# --- adb ------------------------------------------------------------------------------------------------------

def _adb(udid: str | None) -> list[str]:
    sdk = os.environ.get("ANDROID_HOME")
    adb = shutil.which("adb") or sdk and shutil.which("adb", path=str(Path(sdk) / "platform-tools"))
    if not adb:
        raise PhoneError("adb was not found; install the Android platform tools, or set ANDROID_HOME")
    return [adb, "-s", udid] if udid else [adb]

# stdin: `adb shell -tt` would put the user's terminal into raw mode, where Ctrl-C is no signal. The session: Ctrl-C must not end adb.
APART = {"stdin": subprocess.DEVNULL, "stderr": subprocess.STDOUT, "start_new_session": True}

def _ask(adb: list[str], *command: str) -> str:
    try:
        answer = subprocess.run([*adb, *command], stdout=subprocess.PIPE, timeout=30, **APART)
    except subprocess.TimeoutExpired:
        raise PhoneError("adb gave no answer in 30 s") from None
    text = answer.stdout.decode(errors="replace")
    if "more than one device" in text:
        raise PhoneError("adb sees several phones, and Appium does not say which one it uses; leave only one connected")
    if answer.returncode:
        raise PhoneError(f"adb failed: {(text.strip().splitlines() or ['no reason given'])[-1]}")
    return text

class Lines:
    """What getevent prints, with the time each line arrived here. `ended` says why, if it ended by itself."""

    def __init__(self, adb: list[str], device: str, say: Callable[[str], None]):
        self.arrived: deque[tuple[float, str]] = deque()
        self.ended = ""
        self._adb, self._device, self._say = adb, device, say
        self._lock, self._closed = threading.Lock(), False
        self._process: subprocess.Popen | None = None
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _read(self) -> None:
        said = "no reason given"
        try:
            # A terminal first: into a pipe, getevent may hold lines back until its buffer is full.
            for terminal in (["-tt"], []):
                with self._lock:
                    if self._closed:
                        return
                    command = [*self._adb, "shell", *terminal, "getevent", "-lt", self._device]
                    self._process = process = subprocess.Popen(command, stdout=subprocess.PIPE, **APART)
                worked = False
                with process.stdout:
                    for raw in process.stdout:
                        line = raw.decode(errors="replace").strip()
                        if EVENT.match(line):
                            worked = True
                            self.arrived.append((time.monotonic(), line))
                        elif line:
                            said = line
                process.wait()
                if worked:
                    break
                if terminal and not self._closed:
                    self._say(NO_TERMINAL)
        except OSError as e:
            said = str(e)
        self.ended = "" if self._closed else said

    def close(self) -> None:
        with self._lock:
            self._closed = True
        if self._process:
            self._process.terminate()
            try:
                self._process.wait(5)
            except subprocess.TimeoutExpired:
                self._process.kill()
        self._thread.join(5)

# --- Touches --------------------------------------------------------------------------------------------------

EVENT = re.compile(r"\[\s*(\d+\.\d+)\]\s+EV_\w+\s+(\w+)\s+(\w+)\s*$")
AXIS = re.compile(r"(ABS_MT_\w+)\s*: value (-?\d+), min (-?\d+), max (-?\d+)")
X, Y, SLOT, FINGER = "ABS_MT_POSITION_X", "ABS_MT_POSITION_Y", "ABS_MT_SLOT", "ABS_MT_TRACKING_ID"

@dataclass(frozen=True)
class Panel:
    device: str
    x: tuple[int, int]  # smallest and largest number
    y: tuple[int, int]
    slot: int = 0  # the one in use now

    def pixel(self, point: tuple[int, int], size: tuple[int, int]) -> list[int]:
        scaled = ((raw - low) * side // (high - low + 1) for raw, (low, high), side in zip(point, (self.x, self.y), size))
        return [min(max(at, 0), side - 1) for at, side in zip(scaled, size)]

def find_panel(text: str) -> Panel:
    """From what `getevent -pl` prints."""
    found = []
    for about in re.split(r"^add device \d+: ", text, flags=re.M)[1:]:
        axes = {name: tuple(map(int, numbers)) for name, *numbers in AXIS.findall(about)}
        if "INPUT_PROP_DIRECT" in about and {X, Y, FINGER} <= axes.keys() and axes[X][2] > axes[X][1] and axes[Y][2] > axes[Y][1]:
            found.append(Panel(about.split()[0], axes[X][1:], axes[Y][1:], axes.get(SLOT, (0,))[0]))
    if len(found) != 1:
        names = ", ".join(p.device for p in found) or "none"
        raise PhoneError(f"the phone must have one touch panel that getevent can read; found: {names}")
    return found[0]

@dataclass
class Touch:
    down: float
    down_arrived: float
    up_arrived: float = 0.0
    start: tuple[int, int] | None = None
    end: tuple[int, int] | None = None
    path: list[tuple[int, int]] = field(default_factory=list)
    sound: bool = True  # one finger, no lost events, no late lines

class Fingers:
    """Turns the lines of getevent into touches."""

    def __init__(self, slot: int = 0):
        self._slot = slot
        self._at: dict[tuple[int, str], int] = {}  # Android leaves out a number that did not change, also from touch to touch
        self._down: set[int] = set()
        self._touch: Touch | None = None
        self._first = 0  # slot of the finger that began the touch
        self._phone_down = self._slowest = 0.0
        self._ahead: float | None = None  # our clock minus the phone's

    @property
    def touch(self) -> Touch | None:
        """The one that has not ended yet."""
        return self._touch

    def restart_clock(self) -> None:
        """The phone's clock stands still while it sleeps."""
        self._ahead = None

    def read(self, arrived: float, line: str) -> Touch | None:
        """A touch that has just ended, or None."""
        phone_time, code, value = EVENT.match(line).groups()
        ahead = arrived - float(phone_time)
        late = self._ahead is not None and ahead > self._ahead + MAX_LATE
        if self._ahead is None or late or ahead < self._ahead:
            self._ahead = ahead

        if code == "SYN_DROPPED":
            self._at.clear()
            self._down.clear()
            if self._touch:
                self._touch.sound = False
                return self._end(arrived)
        elif code == SLOT:
            self._slot = int(value, 16)
        elif code in (X, Y):
            number = int(value, 16)
            self._at[self._slot, code] = number - (1 << 32) if number >> 31 else number
        elif code == FINGER and int(value, 16) >> 31:
            self._down.discard(self._slot)
        elif code == FINGER:
            if self._touch:
                self._touch.sound = False
            else:
                self._touch, self._first = Touch(0.0, arrived), self._slot
                self._phone_down, self._slowest = float(phone_time), ahead
            self._down.add(self._slot)

        if self._touch:
            self._slowest = max(self._slowest, ahead)
            self._touch.sound &= not late
            if code == "SYN_REPORT":
                point = self._at.get((self._first, X)), self._at.get((self._first, Y))
                if None not in point:
                    self._touch.path.append(point)
                if not self._down:
                    return self._end(arrived)
        return None

    def _end(self, arrived: float) -> Touch:
        touch, self._touch = self._touch, None
        touch.up_arrived = arrived
        touch.down = min(self._phone_down + self._ahead, touch.down_arrived)
        touch.sound &= bool(touch.path) and self._slowest - self._ahead <= MAX_LATE
        return touch

# --- What is kept ---------------------------------------------------------------------------------------------

@dataclass(frozen=True, eq=False)
class Picture:
    start: float
    end: float
    data: bytes

class Recording:
    """recording.json, steps.jsonl and frames/, as in docs/design.md. Call `picture` and `check` in turn."""

    def __init__(self, app: str, folder: Path, panel: Panel):
        self.size: tuple[int, int] | None = None  # known from the first proven picture on
        self.kept = self.left_out = self.too_fast = 0
        self._about = {"app": app, "started": datetime.now(UTC).isoformat()}
        self._folder, self._panel, self._fingers = folder, panel, Fingers(panel.slot)
        self._good, self._checked = False, 0.0  # the last check, and when it began
        self._new: Picture | None = None  # not proven yet
        self._pictures: list[Picture] = []  # proven, from the unbroken row of good checks up to now; see `_forget`
        self._last: Picture | None = None
        self._waiting: list[Touch] = []
        self._written: Picture | None = None
        self._files = 0

    def picture(self, start: float, end: float, data: bytes) -> None:
        self._new = Picture(start, end, data)

    def check(self, start: float, end: float, good: bool, lines: deque[tuple[float, str]]) -> None:
        """`good`: the app was in front and the phone unlocked, at some time from `start` to `end`."""
        while lines and lines[0][0] <= end:
            if touch := self._fingers.read(*lines.popleft()):
                self._waiting.append(touch)
        new, self._new = self._new, None
        if good and self._good and end - self._checked <= MAX_GAP:
            if new:
                self._measure(new.data)
                self._pictures.append(new)
                self._last = new
        else:
            self._pictures.clear()
            self._fingers.restart_clock()
            self.left_out += len(self._waiting)
            self._waiting.clear()
        self._good, self._checked = good, start
        self._waiting = [touch for touch in self._waiting if not self._settled(touch)]
        self._forget(end)

    def _forget(self, now: float) -> None:
        """Drops each picture that no touch can need any more. By time and not by number: a finger may stay down for long, and pictures may
        come fast. A finger went down at most MAX_LATE before its first line arrived, or the touch is not sound."""
        open_ = [self._fingers.touch] if self._fingers.touch else []  # its finger is still down
        arrivals = [now, *(touch.down_arrived for touch in self._waiting + open_)]  # `now`: for lines that are still under way
        pairs = zip(self._pictures, self._pictures[1:])
        needed = [p for p, later in pairs if any(p.end <= at and later.end > at - MAX_LATE for at in arrivals)]
        self._pictures = needed + self._pictures[-1:]

    def _measure(self, data: bytes) -> None:
        if data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 24:
            raise PhoneError("Appium sent a broken screenshot")
        size = struct.unpack(">II", data[16:24])
        if size[0] > size[1] or self.size not in (None, size):
            raise PhoneError("the screen is turned; only an upright screen can be recorded")
        if self.size is None:
            (self._folder / "frames").mkdir()
            self._about["size"] = list(size)
            (self._folder / "recording.json").write_text(json.dumps(self._about, indent=2) + "\n")
            self.size = size

    def _settled(self, touch: Touch) -> bool:
        """Kept or left out. False: a later check has to tell."""
        before = next((p for p in reversed(self._pictures) if p.end <= touch.down), None)
        if not touch.sound or not before:  # a picture from before is also the proof that the app was in front then
            self.left_out += 1
            return True
        if self._pictures[-1].start < touch.up_arrived:
            return False
        start, *_ = path = [self._panel.pixel(point, self.size) for point in touch.path]
        moved = max((x - start[0]) ** 2 + (y - start[1]) ** 2 for x, y in path) > (self.size[0] / 40) ** 2
        self.too_fast += before is self._written
        self._write({"swipe": [*start, *path[-1]]} if moved else {"tap": start}, before, touch.down)
        self.kept += 1
        return True

    def _write(self, do: dict | None, picture: Picture, when: float) -> None:
        if picture is not self._written:
            self._files += 1
            (self._folder / f"frames/{self._files:06}.png").write_bytes(picture.data)
            self._written = picture
        at = datetime.now(UTC) - timedelta(seconds=time.monotonic() - when)
        with open(self._folder / "steps.jsonl", "a") as f:
            f.write(json.dumps({"time": at.isoformat(), "do": do, "picture": f"frames/{self._files:06}.png"}) + "\n")

    def finish(self) -> None:
        self.left_out += len(self._waiting) + bool(self._fingers.touch)
        self._waiting.clear()
        if self._last:
            self._write(None, self._last, self._last.end)

    def summary(self) -> str:
        text = f"{self.kept} touches kept in {self._folder}"
        if self.left_out:
            text += f"; {self.left_out} left out: not surely in the app, two fingers, or no picture from before"
        if self.too_fast:
            text += f"; {self.too_fast} came too fast for a picture of their own"
        return text
