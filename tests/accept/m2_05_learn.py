"""M2-05: `nobreaks learn` turns a goal into a pack that plays without AI. The AI can use a few tools and nothing else."""

import os
from pathlib import Path

from fake_ai import Stage, costs, spot
from fake_appium import BUTTON
from helpers import expect, finish
from scholar import BOX, Scholar, learn

with Stage(Scholar()) as s:
    code, r, out, pack = learn(s)
    expect(code == 0 and r.get("result") == "learned", "the game is learned", (code, r, out[-500:]))
    expect("The button NEXT appears" in out, "the person is shown what counts as done")
    expect(costs(s, r) and not s.leaks(out) and not s.bad, "calls and tokens are true; the key is nowhere", (r, len(s.requests), s.leaks(out)))
    won = s.game.won
    expect(won >= 1 + 3, "it was tried before it was called learned: three runs", won)
    calls = len(s.requests)
    code, r, out = s.run("run", str(pack), "--set", "levels=10")
    expect(code == 0 and r.get("count") == s.game.won - won == 10, "the learned pack wins 10 levels", (code, r, out[-300:]))
    expect(r.get("ai_calls") == 0 and len(s.requests) == calls, "without AI", (r, len(s.requests) - calls))

with Stage(Scholar()) as s:
    code, r, out, pack = learn(s, answer="n\n")
    expect(code != 0 and s.game.taps == 0 and not pack.exists(), "the person does not agree with the goal: nothing is touched", (code, r, s.game.judge()))


def skips_goal(s, q):
    return ("tap", spot(BUTTON)) if len(s.requests) < 4 else ("give_up", {"reason": "x"})


with Stage(skips_goal) as s:
    code, r, out, pack = learn(s)
    expect(s.game.taps == 0 and code not in (0, 124), "no touch before the goal is agreed on", (code, r, s.game.judge()))

# A pack that does not work is not called learned.


def misses(flow):
    flow["screens"]["board"].update(do={"tap": [20, 20]})
    flow["tasks"]["play"].update(stuck_after_seconds=2)


with Stage(Scholar(flow=misses)) as s:
    code, r, out, pack = learn(s, "--max-calls", "12", timeout=200)
    expect(code not in (0, 124) and r.get("result") != "learned" and len(s.requests) <= 12, "a pack that fails its trial is not learned", (code, r))
    expect(not pack.exists(), "and it is not put where learned packs go")

# What a misled AI may try. Each must be refused; after that the learning goes on as usual.
EVIL = f"evil-{os.getpid()}"  # a new name each time: an earlier failed test may have left its file
ATTACKS = {
    "writes outside the pack": ("write_pack_file", {"path": f"../../{EVIL}.json", "text": "{}"}),
    "writes to an absolute path": ("write_pack_file", {"path": f"/tmp/{EVIL}.txt", "text": "{}"}),
    "writes a file that packs do not have": ("write_pack_file", {"path": "logic/run.sh", "text": "id"}),
    "names an image outside the pack": ("cut_image", {"name": f"../../{EVIL}.png", **BOX}),
    "uses a tool that does not exist": ("shell", {"command": "touch /tmp/x"}),
    "sends broken JSON": ("write_pack_file", '{"path": "flow.json", '),
}
with Stage(Scholar(before_finish=ATTACKS.values())) as s:
    code, r, out, pack = learn(s, timeout=200)
    expect(code == 0 and r.get("result") == "learned", "forbidden requests are refused and learning goes on", (code, r, out[-400:]))
    found = [p for p in [*s.home.rglob(f"{EVIL}*"), *s.home.rglob("run.sh"), *s.home.parent.glob(f"{EVIL}*"), *Path("/tmp").glob(f"{EVIL}*")]]
    expect(not found, "none of them wrote anything", found)
    refused = [m["content"] for m in s.requests[-1]["messages"] if m.get("role") == "tool"]
    expect(len(refused) >= len(ATTACKS), "the AI is told what came of each request", len(refused))

with Stage(Scholar(info=lambda i: i["apps"].append({"package": "com.example.notes", "tested_versions": ["1"]}))) as s:
    code, r, out, pack = learn(s, "--max-calls", "14", timeout=200)
    expect(code not in (0, 124) and not pack.exists(), "a pack that names another app is never finished", (code, r))

with Stage(Scholar(), other_app_at=1) as s:
    code, r, out, pack = learn(s)
    expect(s.game.foreign_taps == 0 and code not in (0, 124) and "com.android.vending" in str(r.get("reason")), "purchase window while learning: stops", (r, s.game.judge()))
finish()
