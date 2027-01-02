"""M2-04: `nobreaks record` keeps what a person does in one app: each touch, with the picture from before it."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

from fake_ai import APP, Stage
from fake_appium import BUTTON, CLOSE, Game
from helpers import expect, finish

HERE = Path(__file__).parent


def middle(box):
    x, y, w, h = box
    return [round((x + w / 2) * 3), round((y + h / 2) * 3)]


def record(stage: Stage, person: list, longest: float = 60) -> tuple[int, str, Path]:
    bin_ = stage.home / "bin"
    bin_.mkdir()
    (bin_ / "adb").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{HERE / "fake_adb.py"}" "$@"\n')
    (bin_ / "adb").chmod(0o755)
    env = {**os.environ, "NOBREAKS_HOME": str(stage.home), "FAKE_PERSON": json.dumps(person), "FAKE_GAME": stage.url,
           "PATH": f"{bin_}:{os.environ['PATH']}"}  # fmt: skip
    env.pop("ANDROID_HOME", None)
    out = stage.home / "rec"
    p = subprocess.Popen(["nobreaks", "record", APP, "--out", str(out), "--appium", stage.url],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)  # fmt: skip
    until = time.monotonic() + longest
    while p.poll() is None and not stage.game.person_finished and time.monotonic() < until:
        time.sleep(0.1)
    if p.poll() is None:
        time.sleep(2.5)  # time to look at the screen after the last touch
        p.send_signal(signal.SIGINT)
    try:
        printed, _ = p.communicate(timeout=20)
    except subprocess.TimeoutExpired:
        p.kill()
        return 124, "did not stop on Ctrl-C", out
    return p.returncode, printed, out


def steps(folder: Path) -> list[dict]:
    try:
        return [json.loads(line) for line in (folder / "steps.jsonl").read_text().splitlines()]
    except FileNotFoundError:
        return []


def shows(folder: Path, step: dict, screen: str) -> bool:
    """Is that the screen in the picture of this step?"""
    small = lambda image: cv2.resize(image, (360, 800), interpolation=cv2.INTER_AREA).astype(int)  # noqa: E731
    picture = cv2.imread(str(folder / step["picture"]))
    game = Game("go", 0)
    game.screen, game.popup = ("board", True) if screen == "offer" else (screen, False)
    wanted = cv2.imdecode(np.frombuffer(game.draw(1).png(), np.uint8), cv2.IMREAD_COLOR)
    return picture is not None and np.abs(small(picture) - wanted).mean() < 4


with Stage(popup_at=2) as s:
    button, close = {"tap": middle(BUTTON)}, {"tap": middle(CLOSE)}
    plan = [[5, button], [1.5, button], [1.5, button], [1.5, close], [1.5, {"swipe": [540, 1800, 540, 900]}], [1.5, button]]
    code, out, folder = record(s, plan)
    expect(code == 0, "Ctrl-C ends the recording in order", (code, out[-400:]))
    got = [x for x in steps(folder) if x["do"]]
    expect(len(got) == 6, "all six touches are there, once each", (out[-300:], got))
    near = lambda a, b: len(a) == len(b) and all(abs(p - q) <= 6 for p, q in zip(a, b))  # noqa: E731
    for n, ((_, did), step) in enumerate(zip(plan, got), 1):
        kind = next(iter(did))
        expect(list(step["do"]) == [kind] and near(step["do"][kind], did[kind]), f"touch {n}: {kind} at the right place", (did, step))
    for n, (screen, step) in enumerate(zip(("home", "board", "won", "offer", "board", "board"), got), 1):
        expect(shows(folder, step, screen), f"touch {n}: the picture shows the screen before it ({screen})", step)
    expect(s.game.won == 2 and s.game.taps == 0, "the person played; NoBreaks touched nothing", s.game.judge())
    last = steps(folder)[-1:]
    expect(bool(last) and last[0]["do"] is None and shows(folder, last[0], "won"), "the last picture shows how it ended", last)
    about = json.loads((folder / "recording.json").read_text()) if (folder / "recording.json").exists() else {}
    expect(about.get("app") == APP and about.get("size") == [1080, 2400], "recording.json names the app and the screen size", about)
    expect(folder.exists() and folder.stat().st_mode & 0o077 == 0, "only the user can read it")

with Stage() as s:
    button = {"tap": middle(BUTTON)}
    secret = [[1, {"tap": [300, 1500]}], [0.5, {"tap": [700, 1500]}]]
    code, out, folder = record(s, [[5, button], [1.5, {"front": "com.example.bank"}], *secret, [1.5, {"front": APP}], [1.5, button]])
    got = [x for x in steps(folder) if x["do"]]
    expect(code == 0 and len(got) == 2, "touches in another app are left out", (code, got, out[-300:]))
    frames = [cv2.imread(str(f)) for f in folder.glob("**/*.png")] if folder.exists() else []
    expect(bool(frames) and not any(f.mean() > 200 for f in frames), "no picture of another app is kept", len(frames))

with Stage() as s:
    s.home.joinpath("rec").mkdir()
    s.home.joinpath("rec/old").write_text("x")
    t0 = time.monotonic()
    code, out, folder = record(s, [[30, {"tap": [1, 1]}]], longest=10)
    expect(code not in (0, 124) and time.monotonic() - t0 < 10 and (folder / "old").exists(), "never writes into a folder that has files", (code, out[-300:]))
finish()
