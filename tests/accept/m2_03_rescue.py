"""M2-03: a stuck run asks the AI for single actions, then the pack plays on without it."""

from fake_ai import Stage, costs, player
from helpers import edit, expect, finish, pack

go = pack("go")
GO = go.__enter__()
edit(GO / "flow.json", lambda d: d["tasks"]["play"].update(stuck_after_seconds=3))
RUN = ("run", str(GO), "--set", "levels=5")

with Stage(player(99), popup_at=3) as s:
    code, r, out = s.run(*RUN, timeout=120)
    expect(code == 0 and r.get("result") == "done" and r.get("count") == 5, "an unknown pop-up is passed", (code, r, out[-300:]))
    expect(s.game.won in (5, 6), "the count is true, or one too low after the restart (docs/design.md, Counting)", s.game.judge())
    expect(s.game.closed == 1 and s.game.missed == 0, "the AI closed it", s.game.judge())
    expect(1 <= len(s.requests) <= 2 and costs(s, r), "one or two calls, truly reported; the pack plays the rest", (r, len(s.requests)))
    expect(all(q["images"] for q in s.requests) and not s.leaks(out), "a picture is sent; the key is nowhere", s.leaks(out))

with Stage(player(99)) as s:
    code, r, out = s.run(*RUN)
    expect(code == 0 and not s.requests and r.get("ai_calls") == 0, "nothing unusual: no AI call, also with an AI set up", (r, len(s.requests)))

with Stage(lambda s, q: ("tap", {"x": 500, "y": 900}), popup_at=2) as s:  # never hits the X
    code, r, out = s.run(*RUN, timeout=180)
    expect(code not in (0, 124) and r.get("result") == "stuck", "an AI that does not help: reports stuck", (code, r))
    expect(len(s.requests) == 5 and costs(s, r), "stops after 5 tries", len(s.requests))
    expect(r.get("count") == s.game.won == 1, "the count is still true", (r, s.game.judge()))

with Stage(lambda s, q: ("give_up", {"reason": "an offer without a way out"}), popup_at=2) as s:
    code, r, out = s.run(*RUN, timeout=120)
    expect(r.get("result") == "stuck" and len(s.requests) == 1 and "way out" in str(r.get("reason")), "the AI gives up: its reason is shown", r)

with Stage(player(99), popup_at=2) as s:
    code, r, out = s.run(*RUN, "--no-ai", timeout=120)
    expect(r.get("result") == "stuck" and not s.requests, "--no-ai: reports stuck and asks nobody", (r, len(s.requests)))

with Stage(None, popup_at=2) as s:
    code, r, out = s.run(*RUN, timeout=120)
    expect(r.get("result") == "stuck" and r.get("ai_calls") == 0, "no AI set up: reports stuck", r)


def opens_late(s, q):
    s.game.front = "com.android.vending"
    return "tap", {"x": 500, "y": 860}


with Stage(opens_late, popup_at=2) as s:
    code, r, out = s.run(*RUN, timeout=120)
    expect(s.game.foreign_taps == 0 and r.get("result") == "stopped", "a purchase window during the rescue: no tap in it", (r, s.game.judge()))
go.__exit__(None, None, None)
finish()
