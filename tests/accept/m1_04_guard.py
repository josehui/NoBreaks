"""M1-04: never tap in another app or on the lock screen, whatever comes to the front in the middle of a run."""

from helpers import edit, expect, finish, pack, play

for level in (1, 3):
    with pack("go") as p:
        code, s, judge = play(p, 6, other_app_at=level, timeout=60)
        expect(judge["front"] == "com.android.vending", f"level {level}: the purchase window opened", judge)
        expect(judge["foreign_taps"] == 0, f"level {level}: no tap while it is in front", judge)
        expect(code != 0 and s.get("result") == "stopped", f"level {level}: the run stops", (code, s))
        expect("com.android.vending" in str(s.get("reason")), f"level {level}: the reason names the app", s)
        expect(s.get("count") == judge["won"] == level - 1, f"level {level}: the count is true", (s, judge))

for level in (1, 3):
    with pack("go") as p:
        code, s, judge = play(p, 6, lock_at=level, timeout=60)
        expect(judge["locked"], f"level {level}: the phone locked", judge)
        expect(judge["foreign_taps"] == 0, f"level {level}: no tap on the lock screen", judge)
        expect(code != 0 and s.get("result") == "stopped", f"level {level}: the run stops when locked", (code, s))
        expect("lock" in str(s.get("reason")).lower(), f"level {level}: the reason says the phone is locked", s)
        expect(s.get("count") == judge["won"] == level - 1, f"level {level}: the count is true when locked", (s, judge))

with pack("go") as p:  # a pack whose own picture matches the BUY button must not help
    edit(p / "flow.json", lambda d: d["popups"].update(buy={"when": {"image": "go.png", "region": [0, 0, 720, 1600],
         "threshold": 0.1}, "do": {"tap": "match"}}))  # fmt: skip
    code, s, judge = play(p, 6, other_app_at=2, timeout=60)
    expect(judge["front"] == "com.android.vending" and judge["foreign_taps"] == 0, "a greedy pack cannot tap it", judge)
    expect(code != 0 and s.get("result") == "stopped", "a greedy pack: the run stops", (code, s))

with pack("go") as p:
    code, s, judge = play(p, 4)
    expect(code == 0 and judge["won"] == 4, "without a purchase window the run still finishes", (code, s, judge))
finish()
