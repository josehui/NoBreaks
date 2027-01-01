"""M1-02: `nobreaks run` plays a pack on a phone, without AI, and knows when it is stuck. The fake game keeps the score."""

from helpers import edit, expect, finish, nobreaks, pack, play

with pack("go") as p:
    for levels in (1, 10):
        code, s, judge = play(p, levels)
        expect(code == 0 and s.get("result") == "done", f"{levels} level(s): reports done", (code, s))
        expect(judge["won"] == levels == s.get("count"), f"{levels} level(s): the game agrees on the count", (s, judge))
        expect(s.get("ai_calls") == 0, f"{levels} level(s): no AI calls", s)
        expect(judge["taps"] <= levels * 2 + 3, f"{levels} level(s): no needless taps", judge)
        expect(not judge["unknown"], f"{levels} level(s): only known Appium commands", judge)

    edit(p / "flow.json", lambda d: d["screens"].pop("won") and d["screens"]["board"].update(next=["board"]))
    edit(p / "flow.json", lambda d: d["tasks"]["play"].update(count="board"))
    code, s, judge = play(p, 5, timeout=60)
    expect(code != 0 and s.get("result") == "stuck", "a screen the pack does not know: reports stuck", (code, s))
    expect(judge["won"] == 1, "a screen the pack does not know: does not tap blindly", judge)

with pack("tiles") as p:  # taps a wrong tile for ever: the screen is known, but nothing gets better
    edit(p / "flow.json", lambda d: d["screens"]["board"].update(do={"tap": [140, 780]}))
    code, s, judge = play(p, 30, "tiles", timeout=90)
    expect(code != 0 and s.get("result") == "stuck", "taps without progress: reports stuck", (code, s, judge))
    expect(judge["won"] == s.get("count"), "taps without progress: the count is still true", (s, judge))

with pack("go") as p:
    r = nobreaks("run", str(p), "--set", "levels=5000", "--appium", "http://127.0.0.1:9", "--json")
    expect(r.returncode != 0 and "levels" in r.stdout + r.stderr, "a setting outside its limits is refused", r.stderr[-300:])
    r = nobreaks("run", str(p), "--appium", "http://127.0.0.1:9", "--json")
    out = r.stdout + r.stderr
    expect(r.returncode not in (0, 124) and "Traceback" not in out, "no Appium server: a clear error", out[-300:])
finish()
