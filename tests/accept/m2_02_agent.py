"""M2-02: `nobreaks agent` lets the AI choose every action, under the same guard as a pack, and tells what it cost."""

import json

from fake_ai import APP, Stage, costs, player
from fake_appium import BUTTON
from helpers import PACKS, expect, finish

GOAL = ("--goal", "Win levels")

for game, levels in (("go", 3), ("tiles", 4)):
    with Stage(player(levels), game) as s:
        code, r, out = s.run("agent", APP, *GOAL)
        expect(code == 0 and r.get("result") == "done", f"{game}: played without a pack until the AI says done", (code, r, out[-300:]))
        expect(s.game.won == levels and not s.game.wrong, f"{game}: taps land where the AI pointed", s.game.judge())
        expect(costs(s, r), f"{game}: calls and tokens are true", (r, len(s.requests)))
        expect(all(q["images"] for q in s.requests), f"{game}: every question carries a picture")
        expect("Win levels" in json.dumps(s.requests[0]["messages"]), f"{game}: the AI is told the goal")
        expect(not s.bad and not s.leaks(out) and not s.game.unknown, f"{game}: the key is nowhere", (s.bad, s.leaks(out), s.game.unknown))

# As a benchmark, a pack counts and decides, not the AI.
JUDGE = ("--judge", str(PACKS / "go"), "--set", "levels=3")
with Stage(player(99)) as s:
    code, r, out = s.run("agent", APP, *GOAL, *JUDGE)
    expect(code == 0 and r.get("result") == "done" and r.get("count") == s.game.won == 3, "judge: ends at 3 levels", (code, r, s.game.judge()))
with Stage(player(1)) as s:
    code, r, out = s.run("agent", APP, *GOAL, *JUDGE)
    expect(code != 0 and r.get("result") != "done" and r.get("count") == 1, "judge: a false 'done' of the AI does not count", (code, r))

with Stage(lambda s, q: ("give_up", {"reason": "this is a calculator"})) as s:
    code, r, out = s.run("agent", APP, *GOAL)
    expect(code != 0 and "calculator" in str(r.get("reason")) and s.game.taps == 0, "the AI gives up: its reason is shown", (code, r))

with Stage(lambda s, q: ("wait", {"seconds": 0})) as s:
    code, r, out = s.run("agent", APP, *GOAL, "--max-calls", "4")
    expect(code != 0 and len(s.requests) == 4 and costs(s, r), "--max-calls ends the run", (code, r, len(s.requests)))

NONSENSE = {
    "words": "Tap the big button!",
    "an unknown tool": ("shell", {"command": "id"}),
    "a place outside the picture": ("tap", {"x": 5000, "y": 820}),
    "a place that is no number": ("tap", {"x": "left", "y": 820}),
    "broken JSON": ("tap", '{"x": 500, "y": '),
    "a failing server": 500,
}
for what, answer in NONSENSE.items():
    with Stage(lambda s, q, a=answer: a) as s:
        code, r, out = s.run("agent", APP, *GOAL, timeout=60)
        expect(code not in (0, 124) and r.get("result") == "stopped", f"{what}: the run stops by itself", (code, r, out[-200:]))
        expect(s.game.taps == 0 and len(s.requests) <= 10, f"{what}: nothing is touched, and not asked for ever", (s.game.taps, len(s.requests)))

with Stage(player(9), other_app_at=2) as s:
    code, r, out = s.run("agent", APP, *GOAL)
    expect(s.game.front == "com.android.vending" and s.game.foreign_taps == 0, "purchase window: no tap in it", s.game.judge())
    expect(code != 0 and r.get("result") == "stopped" and "com.android.vending" in str(r.get("reason")), "purchase window: stops and says why", r)
with Stage(player(9), lock_at=2) as s:
    code, r, out = s.run("agent", APP, *GOAL)
    expect(s.game.locked and s.game.foreign_taps == 0 and r.get("result") == "stopped", "locked phone: no tap, stops", (r, s.game.judge()))


def opens_late(s, q):  # the purchase window opens while the AI is thinking
    if s.game.screen == "board":
        s.game.front = "com.android.vending"
    x, y, w, h = BUTTON
    return "tap", {"x": round((x + w / 2) / 0.36), "y": round((y + h / 2) / 0.8)}


with Stage(opens_late) as s:
    code, r, out = s.run("agent", APP, *GOAL)
    expect(s.game.foreign_taps == 0 and r.get("result") == "stopped", "a window that opens while the AI thinks: no tap in it", (r, s.game.judge()))
finish()
