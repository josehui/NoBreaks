"""Load a pack and refuse everything that docs/design.md does not describe. Packs come from strangers."""

import json
import os
import re
import stat
import warnings
from dataclasses import dataclass
from itertools import islice
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, ValidationError, model_validator

from nobreaks import png

MB = 1_000_000
MAX_ENTRIES, MAX_BYTES, MAX_PIXELS = 300, 100 * MB, 300 * MB  # for the whole pack
PICTURE = r"[a-z0-9_-]{1,64}\.png"
FOLDERS = {"images", "logic", "tests", "tests/frames"}
FILES = {  # every file a pack may contain -> its largest size
    r"(pack|flow)\.json|tests/cases\.json": MB,
    r"README\.md|logic/(read|rules)\.ts": MB,
    rf"images/{PICTURE}|tests/frames/{PICTURE}": 20 * MB,
}


class PackError(Exception):
    def __init__(self, problems: list[tuple[str, str]]):
        super().__init__(problems)
        self.problems = problems  # (file, what is wrong)


# --- Values ---------------------------------------------------------------------------------------------------


def _printable(text: str) -> str:
    if not text.isprintable():
        raise ValueError("contains characters that cannot be shown")
    return text


def _format(number: int) -> int:
    if number != 1:
        raise ValueError(f"format {number} is not supported, only 1; a newer nobreaks may read it")
    return number


def _true(value: bool) -> bool:  # Literal[True] would also accept 1
    if not value:
        raise ValueError("can only be true")
    return value


def _pattern(text: str) -> str:
    """Only patterns that cannot hang: without groups and with 2 repeats the work stays small on a line of text."""
    bare = re.sub(r"\\.", "", text, flags=re.DOTALL)
    if re.search(r"[()|]", bare):
        raise ValueError(r"text pattern may not use ( ) or |; write \( \) or \| for the characters themselves")
    if len(re.findall(r"[*+?{]", bare)) > 2:
        raise ValueError("text pattern may have at most 2 repeats (* + ? {})")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            re.compile(text)
    except (re.error, OverflowError, Warning) as e:
        raise ValueError(f"broken text pattern: {e}") from None
    return text


# Apps cannot be allowed by name, because any game may be one. So this is the one list of refused things, and it is wide.
# ponytail: never complete; the user also sees the app before importing a pack (M5).
REFUSED_APPS = """
    android com.android com.google com.qualcomm com.mediatek
    com.samsung com.sec com.miui com.xiaomi com.mi com.huawei com.hihonor com.honor com.oppo com.coloros com.heytap com.oplus
    com.oneplus net.oneplus com.realme com.vivo com.bbk com.iqoo com.motorola com.lenovo com.lge com.sonymobile
    com.sonyericsson com.asus com.nothing com.transsion com.htc com.hmdglobal com.zte com.meizu
    com.amazon.venezia org.fdroid com.aurora com.apkpure cm.aptoide com.uptodown com.taptap com.wandoujia
    com.tencent.android.qqdownloader com.qihoo.appstore com.baidu.appsearch com.topjohnwu com.termux
    com.paypal com.venmo com.squareup com.stripe com.klarna com.revolut com.transferwise com.phonepe net.one97.paytm
    com.alipay com.eg.android.alipaygphone hk.alipay com.tencent.mm com.octopuscards com.hsbc hk.com.hsbc com.coinbase com.binance
""".split()
REFUSED_WORDS = re.compile(
    r"settings|appstore|appmarket|installer|vending|wallet|payment|bank|launcher|systemui|(^|[._])(store|market|pay)($|[._])"
)


def _app(package: str) -> str:
    name = package.lower()
    if any(f"{name}.".startswith(f"{refused}.") for refused in REFUSED_APPS) or REFUSED_WORDS.search(name):
        raise ValueError(f"{package} looks like a system app, app store or payment app; a pack may not control those")
    return package


def _shape(pattern: str, longest: int = 64):
    return StringConstraints(pattern=f"^(?:{pattern})$", max_length=longest)  # pydantic's $ matches only at the very end


Line = Annotated[str, StringConstraints(min_length=1, max_length=200), AfterValidator(_printable)]
Name = Annotated[str, _shape(r"[a-z][a-z0-9_]*")]
Picture = Annotated[str, _shape(PICTURE, 70)]
Package = Annotated[str, _shape(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+", 200), AfterValidator(_app)]
Side = Annotated[int, Field(ge=100, le=png.MAX_SIDE)]
Amount = Annotated[int, Field(ge=0, le=1_000_000)]
Position = Annotated[int, Field(ge=0, le=png.MAX_SIDE)]
Length = Annotated[int, Field(ge=1, le=png.MAX_SIDE)]
Point = tuple[Position, Position]
Region = tuple[Position, Position, Length, Length]
Anchor = Literal["top", "center", "bottom"]


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    def only_one_of(self, *fields: str) -> None:
        if len(self.model_fields_set.intersection(fields)) != 1:
            raise ValueError(f"needs exactly one of: {', '.join(fields)}")


# --- pack.json ------------------------------------------------------------------------------------------------


class App(Part):
    package: Package
    tested_versions: list[Line]


class Screen(Part):
    orientation: Literal["portrait", "landscape"]
    short_side: Side
    long_side: Side

    @model_validator(mode="after")
    def _sides(self):
        if self.short_side > self.long_side:
            raise ValueError("short_side is larger than long_side")
        return self

    @property
    def size(self) -> tuple[int, int]:
        """(width, height)"""
        sides = self.short_side, self.long_side
        return sides if self.orientation == "portrait" else sides[::-1]


class Phone(Part):
    android: Annotated[int, Field(ge=8, le=99)]
    size: Annotated[str, _shape(r"[0-9]{3,4}x[0-9]{3,4}")]


class Setting(Part):
    type: Literal["integer"]
    default: Amount
    min: Amount
    max: Amount
    label: Line

    @model_validator(mode="after")
    def _limits(self):
        if not self.min <= self.default <= self.max:
            raise ValueError(f"default {self.default} is not between min {self.min} and max {self.max}")
        return self


class Info(Part):
    format: Annotated[int, AfterValidator(_format)]
    id: Annotated[str, _shape(r"[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9-]*", 100)]
    version: Annotated[str, _shape(r"[0-9]+\.[0-9]+\.[0-9]+(\+local\.[0-9]+)?")]
    title: Line
    author: Line
    licence: Annotated[str, _shape(r"[A-Za-z0-9.+-]+")]
    apps: Annotated[list[App], Field(min_length=1)]
    screen: Screen
    languages: list[Annotated[str, _shape(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8})*")]]
    tested_on: list[Phone]
    actions: Annotated[list[Literal["tap", "swipe", "back"]], Field(min_length=1)]
    settings: dict[Name, Setting] = {}


# --- flow.json ------------------------------------------------------------------------------------------------
# Optional fields are None when absent, but `null` in the file is refused, because their type does not include it.


class When(Part):
    image: Picture = None
    text: Annotated[str, StringConstraints(min_length=1, max_length=100), AfterValidator(_pattern)] = None
    region: Region
    anchor: Anchor = "top"
    threshold: Annotated[float, Field(ge=0, le=1)] = 0.85

    @model_validator(mode="after")
    def _one(self):
        self.only_one_of("image", "text")
        return self


class Logic(Part):
    region: Region
    anchor: Anchor = "top"


class Do(Part):
    tap: Literal["match"] | Point = None
    swipe: tuple[Position, Position, Position, Position] = None
    back: Annotated[bool, AfterValidator(_true)] = None
    wait: Annotated[int, Field(ge=1, le=60_000)] = None
    logic: Logic = None

    @model_validator(mode="after")
    def _one(self):
        self.only_one_of("tap", "swipe", "back", "wait", "logic")
        return self


class Popup(Part):
    when: When
    do: Do


class State(Popup):
    next: list[Name] = []


class Done(Part):
    count_reaches: Annotated[int, Field(ge=1, le=1_000_000)] | Annotated[str, _shape(r"\$[a-z][a-z0-9_]*")]


class Task(Part):
    start: Name
    count: Name
    done: Done
    stuck_after_seconds: Annotated[int, Field(ge=1, le=3600)]


class Flow(Part):
    tasks: Annotated[dict[Name, Task], Field(min_length=1)]
    screens: Annotated[dict[Name, State], Field(min_length=1)]
    popups: dict[Name, Popup] = {}


Cases = dict[Picture, Name]  # picture in tests/frames -> the screen or popup it shows


# --- Loading --------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Pack:
    info: Info
    flow: Flow
    files: dict[str, bytes]  # exactly the bytes that were checked; use these, do not read the folder again


def load(folder: str) -> Pack:
    """The checked pack, or a PackError that lists everything wrong with it."""
    problems: list[tuple[str, str]] = []
    try:
        root = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    except OSError as e:
        raise PackError([(folder, f"cannot open this folder: {e.strerror}")]) from None
    files: dict[str, bytes] = {}
    try:
        _read(root, "", files, problems, [0, 0])
    finally:
        os.close(root)

    pictures, pixels = {}, 0
    for file, data in files.items():
        if file.endswith(".png"):
            try:
                pictures[file] = width, height = png.size(data)
            except ValueError as e:
                problems.append((file, str(e)))
                continue
            pixels += width * height
            if pixels > MAX_PIXELS:
                raise PackError([*problems, (file, "the pictures of this pack are too large together")])
        elif not file.endswith(".json"):
            try:
                data.decode()
            except UnicodeDecodeError:
                problems.append((file, "is not a text file"))

    info = _parse("pack.json", Info, files, problems)
    flow = _parse("flow.json", Flow, files, problems)
    cases = _parse("tests/cases.json", Cases, files, problems) if "tests/cases.json" in files else {}
    if info and flow:
        problems += [("flow.json", p) for p in _flow_problems(info, flow, files, pictures)]
    for picture, screen in (cases or {}).items():
        if f"tests/frames/{picture}" not in files:
            problems.append(("tests/cases.json", f"{picture}: no such picture in tests/frames"))
        if flow and screen not in flow.screens and screen not in flow.popups:
            problems.append(("tests/cases.json", f"{picture}: no screen or popup is called {screen}"))
    if problems:
        raise PackError(problems)
    return Pack(info, flow, files)


def _read(folder: int, prefix: str, files: dict[str, bytes], problems: list[tuple[str, str]], used: list[int]) -> None:
    """Read the known files below an open folder. Never follows a link, also not one put there during the check."""
    with os.scandir(folder) as found:
        entries = list(islice(found, MAX_ENTRIES + 1))
    used[0] += len(entries)
    if used[0] > MAX_ENTRIES:
        raise PackError([*problems, (prefix or ".", f"the pack has more than {MAX_ENTRIES} files")])
    for entry in sorted(entries, key=lambda e: e.name):
        path = prefix + entry.name
        try:
            mode = entry.stat(follow_symlinks=False).st_mode
            limit = next((size for shape, size in FILES.items() if re.fullmatch(shape, path)), None)
            if stat.S_ISLNK(mode):
                problems.append((path, "is a link; links are not allowed"))
            elif stat.S_ISDIR(mode) and path in FOLDERS:
                child = os.open(entry.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=folder)
                try:
                    _read(child, path + "/", files, problems, used)
                finally:
                    os.close(child)
            elif not stat.S_ISREG(mode) or limit is None:
                problems.append((path, "is not something a pack may contain"))
            else:
                # O_NONBLOCK: if a pipe took its place meanwhile, opening it must not wait for ever.
                with open(os.open(entry.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder), "rb") as f:
                    if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                        raise OSError(0, "it changed during the check")
                    data = f.read(limit + 1)
                used[1] += len(data)
                if used[1] > MAX_BYTES:
                    raise PackError([*problems, (path, f"the pack is larger than {MAX_BYTES // MB} MB")])
                if len(data) > limit:
                    problems.append((path, f"is larger than {limit // MB} MB"))
                else:
                    files[path] = data
        except OSError as e:
            problems.append((path, f"cannot be read: {e.strerror}"))


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for name, value in pairs:
        if name in fields:
            raise ValueError(f"{name} is given twice")
        fields[name] = value
    return fields


def _parse(file: str, shape: Any, files: dict[str, bytes], problems: list[tuple[str, str]]) -> Any:
    if file not in files:
        if not any(name == file for name, _ in problems):
            problems.append((file, "is missing"))
        return None
    try:
        json.loads(files[file].decode(), object_pairs_hook=_no_duplicates)  # pydantic keeps the last duplicate silently
        return TypeAdapter(shape).validate_json(files[file], strict=True)
    except ValidationError as e:
        for error in e.errors(include_url=False):
            where = ".".join(map(str, error["loc"]))
            what = "unknown field" if error["type"] == "extra_forbidden" else error["msg"].removeprefix("Value error, ")
            problems.append((file, f"{where}: {what}" if where else what))
    except RecursionError:
        problems.append((file, "is nested too deeply"))
    except ValueError as e:
        problems.append((file, f"is not valid JSON: {e}"))
    return None


def _flow_problems(info: Info, flow: Flow, files: dict[str, bytes], pictures: dict[str, tuple[int, int]]):
    """What only shows when both files and the pictures are seen together."""
    width, height = info.screen.size

    def on_screen(where: str, region: Region):
        x, y, w, h = region
        if x + w > width or y + h > height:
            yield f"{where}.region: {list(region)} is not inside the {width}x{height} screen"

    for name, task in flow.tasks.items():
        for field in ("start", "count"):
            if getattr(task, field) not in flow.screens:
                yield f"tasks.{name}.{field}: no screen is called {getattr(task, field)}"
        goal = task.done.count_reaches
        if isinstance(goal, str) and goal[1:] not in info.settings:
            yield f"tasks.{name}.done.count_reaches: no setting is called {goal[1:]}"

    for name in flow.popups:
        if name in flow.screens:
            yield f"popups.{name}: a screen has the same name"

    for where, state in [
        *((f"screens.{name}", s) for name, s in flow.screens.items()),
        *((f"popups.{name}", p) for name, p in flow.popups.items()),
    ]:
        when, do = state.when, state.do
        yield from on_screen(f"{where}.when", when.region)
        if when.image:
            file = f"images/{when.image}"
            if file not in files:
                yield f"{where}.when.image: {file} does not exist"
            elif file in pictures and (pictures[file][0] > when.region[2] or pictures[file][1] > when.region[3]):
                yield f"{where}.when.image: {file} is larger than its region"
        for target in getattr(state, "next", []):
            if target not in flow.screens:
                yield f"{where}.next: no screen is called {target}"

        for action in ("tap", "swipe", "back"):
            if getattr(do, action) is not None and action not in info.actions:
                yield f"{where}.do: {action} is not listed under actions in pack.json"
        points = [do.tap] if isinstance(do.tap, tuple) else [do.swipe[:2], do.swipe[2:]] if do.swipe else []
        for x, y in points:
            if x >= width or y >= height:
                yield f"{where}.do: [{x}, {y}] is not on the {width}x{height} screen"
        if do.logic:
            yield from on_screen(f"{where}.do.logic", do.logic.region)
            if not {"logic/read.ts", "logic/rules.ts"} <= files.keys():
                yield f"{where}.do.logic: needs logic/read.ts and logic/rules.ts"
            if not {"tap", "swipe"} & set(info.actions):
                yield f"{where}.do.logic: needs tap or swipe under actions in pack.json"
