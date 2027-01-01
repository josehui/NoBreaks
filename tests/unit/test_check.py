"""`nobreaks check`. Each bad pack must be refused for the expected reason, not for just any."""

import json
import os
import re
import shutil
import struct
import sys
import time
import zlib
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest

from nobreaks.cli import main
from nobreaks.pack import _pattern

ROOT = Path(__file__).parents[2]
LOGIC = {"logic": {"region": [0, 0, 99, 99]}}


def chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png(width=20, height=20, pixels=None, extra=b"", colour=2) -> bytes:
    pixels = (b"\0" + b"\x55" * 3 * width) * height if pixels is None else pixels
    header = struct.pack(">IIBBBBB", width, height, 8, colour, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + extra + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")


def check(folder) -> SimpleNamespace:
    """The command without a new process each time; an uncaught error fails the test. tests/accept runs the real one."""
    with pytest.MonkeyPatch.context() as m, redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
        m.setattr(sys, "argv", ["nobreaks", "check", os.fspath(folder)])
        with pytest.raises(SystemExit) as end:
            main()
    return SimpleNamespace(returncode=end.value.code, stdout=out.getvalue(), stderr=err.getvalue())


def refused(folder, file: str, why: str) -> None:
    r = check(folder)
    lines = r.stderr.splitlines()
    assert r.returncode == 1 and r.stdout == "" and lines, r
    assert all(line.startswith("ERROR ") and line.isprintable() for line in lines), r.stderr
    assert any(line.startswith(f"ERROR {file}: ") and why in line for line in lines), r.stderr


@pytest.fixture
def pack(tmp_path) -> Path:
    return Path(shutil.copytree(ROOT / "tests/accept/packs/go", tmp_path / "go"))


def edit(path: Path, change) -> None:
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data))


def test_the_example_in_the_design_is_accepted(tmp_path):
    info, flow = re.findall(r"^### `(?:pack|flow)\.json`\n\n```json\n(.*?)```", (ROOT / "docs/design.md").read_text(), re.M | re.S)
    for folder in ("images", "logic", "tests/frames"):
        (tmp_path / folder).mkdir(parents=True)
    for name in ("play", "next", "rate_close"):
        (tmp_path / f"images/{name}.png").write_bytes(png())
    (tmp_path / "images/palette.png").write_bytes(png(pixels=(b"\0" * 21) * 20, extra=chunk(b"PLTE", b"\1\2\3"), colour=3))
    (tmp_path / "logic/read.ts").write_text("export function read(picture) { return 1 }")
    (tmp_path / "logic/rules.ts").write_text("export function nextMove(state) { return [] }")
    (tmp_path / "tests/frames/a.png").write_bytes(png(720, 1600))
    (tmp_path / "tests/cases.json").write_text('{"a.png": "rate_us"}')
    (tmp_path / "README.md").write_text("水")
    (tmp_path / "pack.json").write_text(info)
    (tmp_path / "flow.json").write_text(flow)
    r = check(tmp_path)
    assert (r.returncode, r.stdout, r.stderr) == (0, "ok: josehui/water-sort 1.2.0\n", "")


def home(**fields):
    return lambda d: d["screens"]["home"].update(fields)


def when(**fields):
    return lambda d: d["screens"]["home"].update(when={"region": [0, 0, 720, 1600], **fields})


@pytest.mark.parametrize(
    "change, why",
    [
        (home(do={"tap": "match", "wait": 5}), "exactly one of"),
        (home(do={}), "exactly one of"),
        (home(do={"back": 1}), "do.back"),
        (home(do={"back": False}), "can only be true"),
        (home(do={"back": None}), "do.back"),
        (home(do={"wait": 10**12}), "do.wait"),
        (home(do={"wait": -1}), "do.wait"),
        (home(do={"wait": True}), "do.wait"),
        (home(do={"tap": [720, 0]}), "not on the 720x1600 screen"),
        (home(do={"tap": [0, 1600]}), "not on the 720x1600 screen"),
        (home(do={"tap": [-1, 0]}), "do.tap"),
        (home(do={"swipe": [0, 0, 720, 0]}), "not on the 720x1600 screen"),
        (home(do={"swipe": [0, 0, 9, 9]}), "swipe is not listed under actions"),
        (home(do=LOGIC), "needs logic/read.ts and logic/rules.ts"),
        (when(image="play.png", text="a"), "exactly one of"),
        (when(), "exactly one of"),
        (when(image=None), "when.image"),
        (when(image="images/play.png"), "when.image"),
        (when(image="play.png\n"), "when.image"),
        (when(image="play.png", region=[0, 0, 271, 400]), "larger than its region"),
        (when(image="play.png", region=[0, 0, 0, 0]), "when.region"),
        (when(image="play.png", region=[0, 1201, 720, 400]), "not inside the 720x1600 screen"),
        (when(image="play.png", threshold=1.5), "when.threshold"),
        (when(text="(a|aa)" * 16), "may not use ( ) or |"),
        (when(text="^Start|Play$"), "may not use ( ) or |"),
        (when(text="a*a*a*x"), "at most 2 repeats"),
        (when(text="a" * 101), "when.text"),
        (when(text="[a"), "broken text pattern"),
        (when(text="[[a]"), "broken text pattern"),
        (when(text="a{99999999999}"), "broken text pattern"),
        (lambda d: d["tasks"]["play"].update(count="nowhere"), "tasks.play.count: no screen is called nowhere"),
        (lambda d: d["tasks"]["play"]["done"].update(count_reaches=0), "count_reaches"),
        (lambda d: d["tasks"]["play"].update(stuck_after_seconds=10**9), "stuck_after_seconds"),
        (lambda d: d["popups"].update(home=dict(when=d["screens"]["home"]["when"], do={"tap": "match"})), "same name"),
        (lambda d: d["popups"].update(x=dict(when=d["screens"]["home"]["when"], do={"shell": "id"})), "popups.x.do.shell: unknown field"),
        (lambda d: d["screens"].update({"\x1b[2J\nok: fine": {}}), r"\x1b[2J\nok: fine"),
    ],
)  # fmt: skip
def test_bad_flow(pack, change, why):
    edit(pack / "flow.json", change)
    refused(pack, "flow.json", why)


@pytest.mark.parametrize(
    "change, why",
    [
        (lambda d: d.update(format=True), "format"),
        (lambda d: d.update(id="../evil"), "id"),
        (lambda d: d.update(id="a/b\n"), "id"),
        (lambda d: d.update(version="1.0.0/../.."), "version"),
        (lambda d: d.update(version="1.0.0\n"), "version"),
        (lambda d: d.update(title="a\x1b[2J"), "cannot be shown"),
        (lambda d: d.update(actions=["tap", "shell"]), "actions.1"),
        (lambda d: d["screen"].update(short_side=100000, long_side=222222), "screen.short_side"),
        (lambda d: d["screen"].update(short_side=1700), "short_side is larger"),
        (lambda d: d["settings"]["levels"].update(min=4), "is not between"),
        (lambda d: d["settings"]["levels"].update(type="string"), "settings.levels.type"),
        (lambda d: d["settings"].update({"../x": d["settings"]["levels"]}), "settings"),
    ],
)
def test_bad_info(pack, change, why):
    edit(pack / "pack.json", change)
    refused(pack, "pack.json", why)


@pytest.mark.parametrize(
    "package",
    """com.android.vending com.Android.Settings android.ext com.google.android.gms com.google.android.apps.walletnfcrel com.samsung.android.app.galaxystore
    com.sec.android.app.samsungapps com.xiaomi.market com.miui.securitycenter com.huawei.appmarket com.amazon.venezia org.fdroid.fdroid
    com.paypal.android.p2pmobile com.eg.android.AlipayGphone com.tencent.mm com.acme.mobilebanking com.acme.pay org.acme.app_store""".split(),
)
def test_apps_a_pack_may_not_control(pack, package):
    edit(pack / "pack.json", lambda d: d["apps"].append({"package": package, "tested_versions": []}))
    refused(pack, "pack.json", "looks like a system app, app store or payment app")


@pytest.mark.parametrize("package", ["com.example.paypuzzle", "com.androidgames.sort", "com.mint.storehouse"])
def test_apps_that_only_resemble_them_are_accepted(pack, package):
    edit(pack / "pack.json", lambda d: d["apps"][0].update(package=package))
    assert check(pack).returncode == 0


def test_landscape_swaps_the_sides(pack):
    edit(pack / "pack.json", lambda d: d["screen"].update(orientation="landscape"))
    refused(pack, "flow.json", "not inside the 1600x720 screen")
    edit(pack / "flow.json", lambda d: [s["when"].update(region=[1200, 300, 400, 420]) for s in d["screens"].values()])
    assert check(pack).returncode == 0


@pytest.mark.parametrize(
    "text, why",
    [
        ('{"popups": {}, "popups": {}}', "popups is given twice"),
        ("[" * 200_000, "nested too deeply"),
        ("1" * 5000, "is not valid JSON"),
        ("[]", "should be an object"),
        ("", "is not valid JSON"),
        (b"\xff", "is not valid JSON"),
        (" " * 1_000_001, "is larger than 1 MB"),
    ],
)
def test_bad_json(pack, text, why):
    (pack / "flow.json").write_bytes(text if isinstance(text, bytes) else text.encode())
    refused(pack, "flow.json", why)


@pytest.mark.parametrize("number", ["1e999", "-1e999", "NaN", "Infinity"])
def test_endless_numbers(pack, number):
    edit(pack / "flow.json", when(image="play.png", threshold="HERE"))
    text = (pack / "flow.json").read_text()
    (pack / "flow.json").write_text(text.replace('"HERE"', number))
    refused(pack, "flow.json", "")


@pytest.mark.parametrize(
    "data, why",
    [
        (png()[:-20], "is cut off"),
        (png() + b"PK\3\4", "data after the end"),
        (png().replace(b"IDAT", b"IDAt"), "wrong checksum"),
        (png(pixels=bytes(50_000_000)), "does not fit its size"),
        (png(pixels=b"\0"), "does not fit its size"),
        (png(pixels=(b"\x05" + b"\0" * 60) * 20), "does not fit its size"),
        (png(60_000, 60_000, pixels=b""), "the limit is 4096"),
        (png(0, 1, pixels=b""), "the limit is 4096"),
        (png(colour=3, pixels=b"\0" * 420), "no palette"),
        (png(extra=chunk(b"eXIf", b"home address")), "not allowed: eXIf"),
        (png(extra=chunk(b"tEXt", b"a\0b")), "not allowed: tEXt"),
        (png(extra=chunk(b"iCCP", b"a\0\0b")), "not allowed: iCCP"),
        (b"\x89PNG\r\n\x1a\n" + chunk(b"IEND", b""), "wrong order"),
        (png().replace(chunk(b"IDAT", zlib.compress((b"\0" + b"\x55" * 60) * 20)), b""), "no pixel data"),
    ],
)
def test_bad_picture(pack, data, why):
    (pack / "images/play.png").write_bytes(data)
    refused(pack, "images/play.png", why)


@pytest.mark.parametrize(
    "file, damage, why",
    [
        ("images/frames", lambda p: p.symlink_to("/usr"), "is a link"),
        ("logic", lambda p: p.symlink_to("/usr"), "is a link"),
        ("pack.json", lambda p: (p.rename(p.parent.parent / "x"), p.symlink_to(p.parent.parent / "x")), "is a link"),
        ("README.md", lambda p: (p.unlink(), os.mkfifo(p)), "not something a pack may contain"),
        ("README.md", lambda p: p.write_bytes(b"\x7fELF\xff"), "is not a text file"),
        ("README.md", lambda p: p.chmod(0), "cannot be read"),
        (".env", lambda p: p.write_text("x"), "not something a pack may contain"),
        ("node_modules", lambda p: p.mkdir(), "not something a pack may contain"),
        ("logic", lambda p: p.write_text("x"), "not something a pack may contain"),
        ("images/Go.PNG", lambda p: p.write_bytes(png()), "not something a pack may contain"),
        ("images/a.png\n", lambda p: p.write_bytes(png()), "not something a pack may contain"),
        ("images/\udcff.png", lambda p: p.write_bytes(png()), "not something a pack may contain"),
    ],
)
def test_bad_file(pack, file, damage, why):
    if damage.__code__.co_names[0] == "chmod" and os.geteuid() == 0:
        pytest.skip("root can read everything")
    damage(pack / file)
    refused(pack, file.replace("\n", r"\n").replace("\udcff", r"\udcff"), why)


def test_logic_needs_both_files_and_a_declared_touch(pack):
    edit(pack / "flow.json", lambda d: [s.update(do=LOGIC) for s in d["screens"].values()])
    (pack / "logic").mkdir()
    (pack / "logic/read.ts").write_text("")
    refused(pack, "flow.json", "needs logic/read.ts and logic/rules.ts")
    (pack / "logic/rules.ts").write_text("")
    assert check(pack).returncode == 0
    edit(pack / "pack.json", lambda d: d.update(actions=["back"]))
    refused(pack, "flow.json", "needs tap or swipe")


def test_cases_name_pictures_and_screens_that_exist(pack):
    (pack / "tests/frames").mkdir(parents=True)
    (pack / "tests/cases.json").write_text('{"a.png": "nowhere"}')
    refused(pack, "tests/cases.json", "no such picture")
    refused(pack, "tests/cases.json", "no screen or popup is called nowhere")


def test_too_much_in_total(pack):
    (pack / "tests/frames").mkdir(parents=True)
    big = png(4096, 4096, colour=0, pixels=bytes(4097 * 4096))
    for i in range(18):
        (pack / f"tests/frames/{i}.png").write_bytes(big)
    refused(pack, "tests/frames/9.png", "too large together")
    for i in range(300):
        (pack / f"tests/frames/{i}.png").touch()
    refused(pack, "tests/frames/", "more than 300 files")


@pytest.mark.parametrize("name", ["missing", "pack.json"])
def test_not_a_folder(pack, name):
    refused(pack / name, str(pack / name), "cannot open this folder")


def test_accepted_patterns_are_quick():
    started = time.perf_counter()
    for pattern in (r".*.*\d", "[a-z]*[a-z]*[0-9]", "a+a{1,99}x"):
        re.search(_pattern(pattern), "a" * 200)
    assert time.perf_counter() - started < 2
