"""Play a pack: find the screen, do its action, count, and know when it is stuck. Rules: docs/design.md, `Running`."""

import json
import re
import signal
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np

from nobreaks import sandbox
from nobreaks.ai import AIError
from nobreaks.home import home
from nobreaks.pack import Do, Logic, Pack, Popup, Task, When
from nobreaks.phone import Phone, PhoneError

LOOK_EVERY = 0.25  # seconds between two looks at the screen
SAME_SCREEN = 2  # seconds before acting on the same screen again: it may only be slow to change
OPENING = 30  # seconds an app may take to come to the front
NO_APP = 5  # seconds without any app in front; also how long a press of back may take to close the app
TOP_EDGE = 6  # a swipe may not start in this part (1/6) of the short side: it can open the notifications, which Appium does not report
SHARE = {"top": 0, "center": 0.5, "bottom": 1}  # anchor -> how much of the extra screen length lies before it


class Stop(Exception):
    """The run cannot start or go on. The text says why."""


class TopEdge(Stop):
    """This swipe is never sent, but another touch may be."""


def run(pack: Pack, task: str | None, settings: dict[str, str], url: str) -> dict:
    """Play one task to its end. Never raises for anything the phone, the pack or the user does."""
    counter = log = None

    def play() -> tuple[str, str]:
        nonlocal counter, log
        counter, about = prepare(pack, task, settings)
        log = Log(about)
        with Phone(url) as phone:
            return Runner(pack, counter, phone, log).play()

    return to_the_end(play, lambda: log, lambda: {"count": counter.count if counter else 0, "ai_calls": 0})


def to_the_end(play: Callable[[], tuple[str, str]], log: "Callable[[], Log | None]", totals: Callable[[], dict]) -> dict:
    """Whatever ends `play`, it becomes a result, and is written to the log if there is one by then."""
    try:
        result, reason = play()
    except (Stop, PhoneError, AIError, sandbox.SandboxError) as e:
        result, reason = "stopped", str(e)
    except OSError as e:
        result, reason = "stopped", f"cannot write the log of this run: {e.strerror or e}"
    except KeyboardInterrupt:
        result, reason = "stopped", "stopped by the user"
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, signal.SIG_IGN)  # the run is over; only the result is left to write
    summary = {"result": result, "reason": reason, **totals()}
    try:
        if written := log():
            written.finish(summary)
    except OSError as e:
        summary.update(result="stopped", reason=f"{reason}; cannot write the log of this run: {e.strerror or e}")
    return summary


# --- Before the phone is touched ------------------------------------------------------------------------------


def prepare(pack: Pack, task: str | None, settings: dict[str, str]) -> "tuple[Counter, dict]":
    """(what counts this task, what the log says about it)"""
    name, chosen = _task(pack, task)
    values = _settings(pack, settings)
    goal = chosen.done.count_reaches
    goal = values[goal[1:]] if isinstance(goal, str) else goal
    about = {"pack": pack.info.id, "version": pack.info.version, "task": name, "settings": values}
    return Counter(pack, chosen, goal, _pictures(pack)), about


def _task(pack: Pack, name: str | None) -> tuple[str, Task]:
    tasks = pack.flow.tasks
    if name is None and len(tasks) == 1:
        name = next(iter(tasks))
    if name not in tasks:
        raise Stop(f"{'choose a task' if name is None else f'there is no task {name}'}; this pack has: {', '.join(tasks)}")
    return name, tasks[name]


def _settings(pack: Pack, given: dict[str, str]) -> dict[str, int]:
    known = pack.info.settings
    values = {name: setting.default for name, setting in known.items()}
    for name, text in given.items():
        if name not in known:
            raise Stop(f"there is no setting {name}; this pack has: {', '.join(known) or 'none'}")
        low, high = known[name].min, known[name].max
        if not re.fullmatch("[0-9]{1,7}", text) or not low <= int(text) <= high:
            raise Stop(f"setting {name} must be a whole number from {low} to {high}, not {text}")
        values[name] = int(text)
    return values


def _pictures(pack: Pack) -> dict[str, np.ndarray]:
    """The pictures to look for. Refuses what this version cannot do, before anything is started."""
    pictures = {}
    for name, part in (pack.flow.screens | pack.flow.popups).items():
        if part.when.text:
            raise Stop(f"{name} is recognised by reading text, which nobreaks cannot do yet")
        if part.do.logic:
            sandbox.check()
        file = part.when.image
        data = pack.files[f"images/{file}"]
        raw = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
        if raw is None:
            raise Stop(f"images/{file} cannot be read")
        # OpenCV does not show transparency of grey pictures (colour type 0), so look for the chunk itself.
        grey = data[25] == 0 and b"tRNS" in data[: data.index(b"IDAT")]
        if grey or raw.ndim == 3 and raw.shape[2] == 4 and raw[..., 3].min() < 255:
            raise Stop(f"images/{file} has transparent parts, which cannot be compared; save it without transparency")
        pictures[file] = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    return pictures


# --- The log --------------------------------------------------------------------------------------------------


class Log:
    """$NOBREAKS_HOME/runs/<time>/: run.json, steps.jsonl and frames/. Screenshots are private: only the user can read them."""

    def __init__(self, about: dict):
        self._started = datetime.now(UTC)
        self._about = {**about, "started": self._started.isoformat()}
        self.folder = home() / "runs" / self._started.strftime("%Y%m%dT%H%M%S.%fZ")
        self.folder.mkdir(mode=0o700, parents=True)
        (self.folder / "frames").mkdir()
        (self.folder / "steps.jsonl").touch()
        self._steps = 0
        self.finish({"result": None})

    def step(self, frame: bytes, **what) -> None:
        self._steps += 1
        picture = f"frames/{self._steps:06}.png"
        (self.folder / picture).write_bytes(frame)
        with open(self.folder / "steps.jsonl", "a") as f:
            f.write(json.dumps({"time": datetime.now(UTC).isoformat(), **what, "picture": picture}) + "\n")

    def finish(self, summary: dict) -> None:
        about = {**self._about, **summary}
        if summary["result"]:
            about["ended"] = datetime.now(UTC).isoformat()
        (self.folder / "run.json").write_text(json.dumps(about, indent=2) + "\n")


# --- Looking --------------------------------------------------------------------------------------------------


def decode(data: bytes) -> np.ndarray:
    try:
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    except cv2.error:
        image = None
    if image is None:
        raise PhoneError("Appium sent a broken screenshot")
    return image


class Frame:
    """A screenshot in the size the pack was written for. Positions are the pack's, moved along the long side by their anchor."""

    def __init__(self, image: np.ndarray, pack: Pack):
        self._height, self._width = image.shape[:2]
        width, height = pack.info.screen.size
        portrait = pack.info.screen.orientation == "portrait"
        self._turned = self._width > self._height if portrait else self._width < self._height
        self._scale = min(width, height) / min(self._width, self._height)
        size = round(self._width * self._scale), round(self._height * self._scale)
        self._extra = size[0] - width, size[1] - height  # the short side has none
        method = cv2.INTER_AREA if self._scale < 1 else cv2.INTER_LINEAR
        self._image = image if self._scale == 1 else cv2.resize(image, size, interpolation=method)

    def move(self, anchor: str, x: int, y: int) -> tuple[int, int]:
        return x + int(self._extra[0] * SHARE[anchor]), y + int(self._extra[1] * SHARE[anchor])

    def find(self, when: When, picture: np.ndarray) -> tuple[float, tuple[int, int]]:
        """(how well it fits, from -1 to 1; the middle of the best place)"""
        x, y, width, height = when.region
        x, y = self.move(when.anchor, x, y)
        left, top = max(x, 0), max(y, 0)
        area = self._image[top : max(y + height, 0), left : max(x + width, 0)]
        high, wide = picture.shape[:2]
        if self._turned or area.shape[0] < high or area.shape[1] < wide:
            return -1.0, (0, 0)
        # Correlation alone ignores brightness and plain colours, so the colours themselves must fit as well.
        fit = cv2.matchTemplate(area, picture, cv2.TM_CCOEFF_NORMED)
        difference = np.sqrt(np.maximum(cv2.matchTemplate(area, picture, cv2.TM_SQDIFF), 0) / picture.size) / 255
        _, score, _, (x, y) = cv2.minMaxLoc(np.nan_to_num(np.minimum(fit, 1 - difference), nan=-1.0))
        return score, (left + x + wide // 2, top + y + high // 2)

    def cut(self, logic: Logic) -> tuple[tuple[int, int], np.ndarray]:
        """(where the region of pack code starts, its picture as RGBA)"""
        x, y, width, height = logic.region
        x, y = self.move(logic.anchor, x, y)
        if x < 0 or y < 0 or x + width > self._image.shape[1] or y + height > self._image.shape[0]:
            raise Stop(f"the region for pack code, {list(logic.region)}, is not wholly on the screen of this phone")
        return (x, y), cv2.cvtColor(self._image[y : y + height, x : x + width], cv2.COLOR_BGR2RGBA)

    def pixel(self, x: int, y: int) -> tuple[int, int]:
        """The same place on the phone."""
        px, py = int((x + 0.5) / self._scale), int((y + 0.5) / self._scale)
        if not (0 <= px < self._width and 0 <= py < self._height):
            raise Stop(f"the pack wants to touch [{x}, {y}], which is outside the screen of this phone")
        return px, py


# --- Touching -------------------------------------------------------------------------------------------------


class Guard:
    """The only way from a run to the phone. Taps, swipes and back leave at `send`, so nothing gets around its checks."""

    def __init__(self, phone: Phone, apps: list[str]):
        self._phone, self._apps = phone, apps  # the first app is the one to open
        self._back_until = 0.0  # until then, the home screen in front means that our press of back closed the app
        self._short_side = float("inf")  # of this phone, in its own pixels; until it is known, no swipe is allowed
        self._no_app_since = None

    def see(self) -> tuple[bytes, np.ndarray | None, str | None]:
        """(the screenshot, the same decoded or None if no app of this run is in front, what is in front)"""
        data = self._phone.screenshot()
        front = self._front()  # asked after the screenshot, so that a window on top of it is noticed
        if front is None:
            now = time.monotonic()
            self._no_app_since = self._no_app_since or now
            if now - self._no_app_since >= NO_APP:
                raise Stop("Android does not say which app is in front")
            return data, None, None
        self._no_app_since = None
        if front not in self._apps:  # our press of back closed the app
            return data, None, front
        image = decode(data)
        self._short_side = min(image.shape[:2])
        return data, image, front

    def send(self, kind: str, *at: int) -> bool:
        """Tap, swipe or back. False: not sent, look again."""
        if kind == "swipe" and at[1] * TOP_EDGE < self._short_side:
            raise TopEdge("a swipe may not start at the top edge of the screen, where it can open the notifications; this touch was not sent")
        try:
            if self._front() not in self._apps:
                return False
        except (Stop, PhoneError) as e:
            raise Stop(f"{e}; this touch was not sent") from None
        getattr(self._phone, kind)(*at)
        self._back_until = 0.0
        return True

    def may_have_closed(self) -> None:
        """Call after a back that no pack asked for: the home screen may show now, and the app is then to be restarted."""
        self._back_until = time.monotonic() + NO_APP

    def open(self) -> None:
        self._phone.open(self._apps[0])
        until = time.monotonic() + OPENING
        while (front := self._front(opening=True)) not in self._apps:
            if time.monotonic() >= until:
                raise Stop(f"{self._apps[0]} did not open; in front is {front or 'no app'}")
            time.sleep(LOOK_EVERY)

    def restart(self) -> None:
        self._phone.close(self._apps[0])
        self.open()
        self._back_until = 0.0

    def _front(self, opening: bool = False) -> str | None:
        """An app of this run, None, or the home screen if our press of back closed the app. Anything else ends the run."""
        if self._phone.locked():
            raise Stop("the phone is locked or its screen is off")
        front = self._phone.front()
        if front is None or front in self._apps or opening:
            return front
        *_, last = parts = front.lower().split(".")
        home = last == "home" or any("launcher" in part for part in parts)
        if not home or time.monotonic() >= self._back_until:
            raise Stop(f"{front} is in front, which is not an app of this run")
        return front


# --- Counting -------------------------------------------------------------------------------------------------


class Seen(NamedTuple):
    name: str | None  # the screen or pop-up
    score: float
    place: tuple[int, int]
    count_screen: bool  # is the count screen's picture there too
    counted: bool  # did this look count a level


class Counter:
    """Which screen of the pack is this, and is it a level won? Rules: docs/design.md, `Counting`."""

    def __init__(self, pack: Pack, task: Task, goal: int, pictures: dict[str, np.ndarray]):
        self.count, self.goal, self.task = 0, goal, task
        self._pack, self._pictures = pack, pictures
        self.parts: dict[str, Popup] = pack.flow.screens | pack.flow.popups
        self._expected = [task.start]
        # A level counts once, and only after an action that can win it, chosen while the count screen was not there.
        self._may_count = False
        self._discard = False  # after back or restart, an old count screen may open again: the next one does not count

    @property
    def reached(self) -> bool:
        return self.count >= self.goal

    def look(self, frame: Frame) -> Seen:
        found = {}

        def fits(name: str) -> bool:
            if name not in found:
                when = self.parts[name].when
                found[name] = frame.find(when, self._pictures[when.image])
            return found[name][0] >= self.parts[name].when.threshold

        order = [*self._expected, *self._pack.flow.popups, *self._pack.flow.screens]
        name = next(filter(fits, order), None)
        count_screen = fits(self.task.count)
        score, place = found[name] if name else (max(found.values())[0], (0, 0))
        return Seen(name, score, place, count_screen, self._may_count and count_screen and self._count())

    def _count(self) -> bool:
        self._may_count = False
        if self._discard:
            self._discard = False
            return False
        self.count += 1
        return True

    def acted(self, seen: Seen) -> None:
        """An action was carried out on this screen. One on a pop-up or an unknown screen changes nothing."""
        if seen.name in self._pack.flow.screens:
            self._expected = self._pack.flow.screens[seen.name].next
            self._may_count = self.task.count in self._expected and not seen.count_screen

    def went_back(self) -> None:
        self._may_count, self._discard = False, True

    def restarted(self) -> None:
        self.went_back()
        self._expected = [self.task.start]


# --- Playing --------------------------------------------------------------------------------------------------


class Runner:
    def __init__(self, pack: Pack, counter: Counter, phone: Phone, log: Log):
        self._pack, self._counter, self._log = pack, counter, log
        self._guard = Guard(phone, [app.package for app in pack.info.apps])
        self._acted_on, self._acted_at = None, 0.0  # the last screen or pop-up, and when
        self._since, self._tries = 0.0, 0  # when the count last grew or a recovery was tried, and how many were

    def play(self) -> tuple[str, str]:
        counter, patience = self._counter, self._counter.task.stuck_after_seconds
        if counter.reached:
            return "done", f"count reached {counter.goal}"
        self._guard.open()
        self._since = time.monotonic()
        shown = ""  # not a name, so that the first look is logged
        while True:
            data, image, front = self._guard.see()
            now = time.monotonic()
            if image is None:
                if front:
                    self._restart(data)
                else:
                    time.sleep(LOOK_EVERY)
                continue

            frame = Frame(image, self._pack)
            seen = counter.look(frame)
            name = seen.name
            if seen.counted:
                self._since, self._tries = now, 0
            waited = now - self._since >= patience
            if name != shown or seen.counted:
                self._note(data, seen, None)
                shown = name
            if counter.reached:
                return "done", f"count reached {counter.goal}"
            if waited and self._tries == 2:
                what = f"on screen {name}, but the count does not grow" if name else "the pack does not know this screen"
                return "stuck", f"{what}; back and a restart did not help ({patience} s each)"
            if waited and self._tries == 1:
                self._restart(data)
            elif waited:
                self._note(data, seen, {"recover": "back"})
                if self._guard.send("back"):
                    counter.went_back()
                    self._guard.may_have_closed()
                self._since, self._tries = time.monotonic(), 1  # also if it was not sent: the try is used up
            elif name and (name != self._acted_on or now - self._acted_at >= SAME_SCREEN):
                self._act(seen, frame, data)
            time.sleep(LOOK_EVERY)

    def _note(self, data: bytes, seen: Seen, action: dict | None) -> None:
        self._log.step(data, screen=seen.name, score=round(seen.score, 3), action=action, count=self._counter.count)

    def _act(self, seen: Seen, frame: Frame, data: bytes) -> None:
        part = self._counter.parts[seen.name]
        do: Do = part.do
        anchor = part.when.anchor
        moves = []
        if do.tap:
            moves = [("tap", [seen.place if do.tap == "match" else frame.move(anchor, *do.tap)])]
        elif do.swipe:
            moves = [("swipe", [frame.move(anchor, *do.swipe[:2]), frame.move(anchor, *do.swipe[2:])])]
        elif do.back:
            moves = [("back", [])]
        elif do.logic:
            (left, top), picture = frame.cut(do.logic)
            for kind, at in sandbox.ask(self._pack, picture.shape[1], picture.shape[0], picture.tobytes()):
                moves.append((kind, [(left + x, top + y) for x, y in zip(at[::2], at[1::2])]))
            if not moves:
                return  # nothing to do yet: as if we had not looked
        pixels = [[number for point in points for number in frame.pixel(*point)] for _, points in moves]
        shown = [{kind: points[0] if kind == "tap" else points or True} for kind, points in moves]
        action = {"logic": shown} if do.logic else shown[0] if shown else {"wait": do.wait}
        self._note(data, seen, action)
        if do.wait:
            time.sleep(do.wait / 1000)
        for n, ((kind, _), at) in enumerate(zip(moves, pixels)):
            if not self._guard.send(kind, *at):
                if n == 0:
                    return  # nothing was sent, so this cannot win a level, and an earlier touch still can
                break
        self._counter.acted(seen)
        self._acted_on, self._acted_at = seen.name, time.monotonic()

    def _restart(self, data: bytes) -> None:
        self._log.step(data, screen=None, score=None, action={"recover": "restart"}, count=self._counter.count)
        self._guard.restart()
        self._counter.restarted()
        self._since, self._tries, self._acted_on = time.monotonic(), 2, None
