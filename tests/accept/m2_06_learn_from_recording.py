"""M2-06: `nobreaks learn --from` starts from what a person did, so the AI need not find the way by itself."""

import json
import tempfile
from pathlib import Path

import cv2
import numpy as np

from fake_ai import APP, Stage, costs
from fake_appium import BUTTON, Game
from helpers import expect, finish
from scholar import Scholar, learn

MIDDLE = [(BUTTON[0] + BUTTON[2] // 2) * 3, (BUTTON[1] + BUTTON[3] // 2) * 3]
SCREENS = ("home", "board", "won")


def recording(folder: Path, app: str = APP, picture: str = "") -> Path:
    """As `nobreaks record` writes it (docs/design.md, `Recording`)."""
    (folder / "frames").mkdir(parents=True)
    game, lines = Game("go", 0), []
    for n, screen in enumerate((*SCREENS, "board"), 1):
        game.screen = screen
        (folder / f"frames/{n:06}.png").write_bytes(game.draw(3).png())
        do = {"tap": MIDDLE} if n < 4 else None
        lines.append({"time": f"2027-01-02T10:00:0{n}+00:00", "do": do, "picture": picture or f"frames/{n:06}.png"})
    (folder / "steps.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    (folder / "recording.json").write_text(json.dumps({"app": app, "size": [1080, 2400], "started": "2027-01-02T10:00:00+00:00"}))
    return folder


def like(data: bytes, screen: str) -> bool:
    game = Game("go", 0)
    game.screen = screen
    small = lambda d: cv2.resize(cv2.imdecode(np.frombuffer(d, np.uint8), 1), (360, 800), interpolation=cv2.INTER_AREA).astype(int)  # noqa: E731
    return np.abs(small(data) - small(game.draw(1).png())).mean() < 4


class Student(Scholar):
    """Uses only the recording, and notes what it was shown and whether anything was touched before its pack was tried."""

    def __init__(self):
        super().__init__(recorded=list(enumerate(("play.png", "go.png", "next.png"), 1)))
        self.seen, self.taps = {}, None

    def __call__(self, stage, request):
        if self.shown and self.shown not in self.seen and request["images"]:
            self.seen[self.shown] = request["images"][-1]
        answer = super().__call__(stage, request)
        if answer[0] == "finish" and self.taps is None:
            self.taps = stage.game.taps
        return answer


with tempfile.TemporaryDirectory() as d, Stage(ai := Student()) as s:
    code, r, out, pack = learn(s, "--from", str(recording(Path(d) / "rec")))
    expect(code == 0 and r.get("result") == "learned" and costs(s, r), "learned from a recording", (code, r, out[-400:]))
    expect(ai.taps == 0, "nothing was touched before the pack was tried", ai.taps)
    told = json.dumps([m for q in s.requests[:1] for m in q["messages"]])
    expect("tap" in told and all(str(n) in told for n in (1, 2, 3)), "the first question lists the recorded touches", told[:300])
    expect(all(like(ai.seen.get(n, b"") or b"\0", x) for n, x in enumerate(SCREENS, 1)) if len(ai.seen) == 3 else False, "show_step shows the recorded picture", len(ai.seen))
    won = s.game.won
    code, r, out = s.run("run", str(pack), "--set", "levels=5")
    expect(code == 0 and r.get("count") == s.game.won - won == 5 and r.get("ai_calls") == 0, "the learned pack wins 5 levels without AI", (code, r))

with tempfile.TemporaryDirectory() as d, Stage(Student()) as s:
    code, r, out, pack = learn(s, "--from", str(recording(Path(d) / "rec", app="com.example.other")))
    expect(code not in (0, 124) and not s.requests and s.game.taps == 0, "a recording of another app is refused before anything is sent", (code, r, out[-300:]))

with tempfile.TemporaryDirectory() as d, Stage(Student()) as s:
    (Path(d) / "private.png").write_bytes(Game("go", 0).draw(3).png())
    code, r, out, pack = learn(s, "--from", str(recording(Path(d) / "rec", picture="../private.png")))
    expect(code not in (0, 124) and not s.requests and "Traceback" not in out, "a recording that points outside its folder is refused", (code, r, out[-300:]))
finish()
