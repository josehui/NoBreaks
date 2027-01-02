"""A fake AI that learns the GO game, and `learn`, which starts `nobreaks learn` with a person at the keyboard."""

import json
import os
import subprocess
from pathlib import Path

from fake_ai import APP, Stage, spot
from fake_appium import BUTTON
from helpers import PACKS

ORDER = {"home": "play.png", "board": "go.png", "won": "next.png"}
BOX = {"x": spot(BUTTON)["x"] - 190, "y": spot(BUTTON)["y"] - 36, "width": 380, "height": 72}  # 0 to 1000, a little inside the button


class Scholar:
    """Learns the GO game without a mistake, in the order a person would: agree on the goal, look at each screen, write, finish."""

    def __init__(self, before_finish=(), flow=None, info=None, recorded=()):
        self.recorded, self.shown = list(recorded), None
        self.cut: set[str] = set()
        self.agreed = self.wrote = False
        self.extra, self.flow, self.info, self.finishes = list(before_finish), flow or (lambda f: None), info or (lambda i: None), 0

    def __call__(self, stage, request):
        if not self.agreed:
            self.agreed = True
            return "confirm_goal", {"done": "The button NEXT appears", "progress": "The number of levels won"}
        picture = ORDER[stage.game.screen]
        if self.recorded:
            number, picture = self.recorded[0]
            if self.shown != number:
                self.shown = number
                return "show_step", {"number": number}
            self.recorded.pop(0)
            self.cut.add(picture)
            return "cut_image", {"name": picture, **BOX}
        if picture not in self.cut and len(self.cut) < 3:
            self.cut.add(picture)
            return "cut_image", {"name": picture, **BOX}
        if len(self.cut) < 3:
            return "tap", spot(BUTTON)
        if self.extra:
            return self.extra.pop(0)
        if not self.wrote:
            self.wrote = True
            flow = json.loads((PACKS / "go/flow.json").read_text())
            self.flow(flow)
            return "write_pack_file", {"path": "flow.json", "text": json.dumps(flow)}
        if self.info:
            info, change = json.loads((PACKS / "go/pack.json").read_text()), self.info
            self.info = None
            change(info)
            return "write_pack_file", {"path": "pack.json", "text": json.dumps(info)}
        self.finishes += 1
        return "finish", {}


def learn(stage: Stage, *more: str, answer: str = "y\n", timeout: float = 150) -> tuple[int, dict, str, Path]:
    """`run` of Stage, but with a person at the keyboard."""
    out = stage.home / "learned"
    args = ["nobreaks", "learn", APP, "--goal", "Win levels", "--out", str(out), "--appium", stage.url, "--json", *more]
    try:
        r = subprocess.run(args, input=answer, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, "NOBREAKS_HOME": str(stage.home)})  # fmt: skip
    except subprocess.TimeoutExpired:
        return 124, {}, "no answer", out
    try:
        summary = json.loads(r.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        summary = {}
    return r.returncode, summary, r.stdout + r.stderr, out
