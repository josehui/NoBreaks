"""`nobreaks agent` with a scripted AI, against the scripted game of test_run.py."""

import json
import sys
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from nobreaks import agent, runner
from nobreaks.ai import AIError
from nobreaks.cli import main
from test_check import edit
from test_run import APP, AT, HEIGHT, WIDTH, Game, pack, signals  # noqa: F401  pack and signals are fixtures

LAUNCHER = "com.android.launcher3"
NOWHERE = ("tap", {"x": 990, "y": 500})
BACK = ("back", {})


def on(name):
    x, y = AT[name]
    return "tap", {"x": (x + 10) / WIDTH * 1000, "y": (y + 10) / HEIGHT * 1000}


class Late(Game):
    """A won level shows its dialog only after some seconds."""

    def __init__(self, seconds, **kw):
        super().__init__(**kw)
        self.seconds = seconds

    def tap(self, x, y):
        before = self.won
        super().tap(x, y)
        if self.won > before:
            self.screen, self.next = "board", (self.time() + self.seconds, "won")


class Closing(Game):
    """Some seconds after back, this is in front."""

    def __init__(self, seconds, front):
        super().__init__()
        self.seconds, self.then, self.closes = seconds, front, None

    def back(self):
        super().back()
        self.closes = self.time() + self.seconds

    def front(self):
        if self.closes is not None and self.time() >= self.closes:
            self.front_app, self.closes = self.then, None
            if self.then is None:  # only for one look
                self.front_app = APP
                return None
        return super().front()


@pytest.fixture
def play(pack, tmp_path, monkeypatch, capsys):  # noqa: F811
    """`brain(game)` gives (tool, arguments) or an AIError, after `thinks` seconds."""
    monkeypatch.setenv("NOBREAKS_HOME", str(tmp_path / "home"))

    def play(game, brain, *more, thinks=0, judge=3, app=APP):
        asked = []

        class FakeAI:
            calls, tokens_in, tokens_out = 0, 0, 0

            def ask(self, text, picture, tools):
                self.calls += 1
                asked.append(SimpleNamespace(text=text, picture=picture, tools=tools, at=game.time(), front=game.front_app))
                answer = brain(game)
                game.clock.sleep(thinks)
                if isinstance(answer, Exception):
                    raise answer
                return answer

        monkeypatch.setattr(agent, "AI", FakeAI)
        monkeypatch.setattr(agent, "Phone", game)
        for module in (agent, runner):
            monkeypatch.setattr(module, "time", game.clock)
        if judge:
            more = (*more, "--judge", str(pack), "--set", f"levels={judge}")
        monkeypatch.setattr(sys, "argv", ["nobreaks", "agent", app, "--goal", "Win {levels}", "--json", *more])
        with pytest.raises(SystemExit) as end:
            main()
        summary = json.loads(capsys.readouterr().out.splitlines()[-1])
        assert end.value.code == (0 if summary["result"] == "done" else 1)
        runs = sorted((tmp_path / "home/runs").glob("*"))
        steps = [json.loads(line) for line in (runs[-1] / "steps.jsonl").read_text().splitlines()] if runs else []
        log = json.loads((runs[-1] / "run.json").read_text()) if runs else {}
        return SimpleNamespace(**{"count": None, **summary}, asked=asked, steps=steps, log=log, summary=summary)

    return play


def perfect(game):
    return on(game.screen)


def script(*answers, then=("give_up", {"reason": "end of script"})):
    left = list(answers)
    return lambda game: left.pop(0) if left else then


def kinds(game):
    return [s[1] for s in game.sent]


# --- The count, with --judge -------------------------------------------------------------------------------------


def test_the_pack_ends_the_run_without_another_touch(play):
    game = Game()
    r = play(game, perfect)
    assert (r.result, r.count, game.won, game.screen) == ("done", 3, 3, "won")
    assert r.ai_calls == len(r.asked) == 6  # home, board, won, board, won, board


def test_a_level_won_while_the_ai_thinks_is_counted_and_the_last_dialog_not_touched(play):
    game = Late(1.5)
    r = play(game, perfect, thinks=1)
    assert (r.result, r.count, game.won, game.screen) == ("done", 3, 3, "won")


def test_such_a_level_counts_once_if_the_dialog_stays_open(play):
    """The AI's answer is about the board, but the touch happens on the dialog. It may not allow a second count."""
    game = Late(1.5)
    brain = script(on("home"), on("board"), NOWHERE, NOWHERE, NOWHERE)
    r = play(game, brain, thinks=1)
    assert (r.result, r.count, game.won) == ("stuck", 1, 1)


def test_back_does_not_count_an_old_dialog_again(play):
    game = Game(back="home", late=3)
    # The old dialog opens again 3 s after the home screen is left.
    brain = script(on("home"), on("board"), BACK, on("home"), *[NOWHERE] * 5)
    r = play(game, brain)
    assert (r.result, r.count, game.won) == ("stuck", 1, 1)


def test_a_dialog_from_before_the_run_is_no_level(play):
    game = Game()
    game.open = lambda app: setattr(game, "screen", "won")
    r = play(game, script(NOWHERE, NOWHERE))
    assert (r.result, r.count) == ("stuck", 0)


def test_an_unknown_screen_between_the_tap_and_the_dialog_changes_nothing(play):
    game = Late(4)
    look = game.visible
    game.visible = lambda: look() - {"board"} if game.won else look()
    r = play(game, script(on("home"), on("board"), *[NOWHERE] * 4), judge=1)
    assert (r.result, r.count, game.won) == ("done", 1, 1)
    assert [s["screen"] for s in r.steps if s["action"]][-1] is None  # the last touch was on the unknown screen


def test_the_last_call_may_win(play):
    assert (r := play(Game(), perfect, "--max-calls", "2", judge=1)).result == "done" and r.ai_calls == 2
    r = play(Game(), perfect, "--max-calls", "2", judge=2)
    assert (r.result, r.count, r.ai_calls) == ("stopped", 1, 2) and "--max-calls" in r.reason


def test_a_false_done_is_no_success(play):
    r = play(Game(), script(on("home"), on("board"), ("done", {"reason": "won all"})))
    assert (r.result, r.count) == ("stopped", 1) and "1 of 3: won all" in r.reason


# --- Touches -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("judge", [0, 3])
@pytest.mark.parametrize("answer", [on("board"), ("swipe", {"x1": 500, "y1": 500, "x2": 500, "y2": 200}), BACK])
@pytest.mark.parametrize("change, why", [(dict(front_app="com.android.vending"), "com.android.vending"), (dict(is_locked=True), "locked")])
def test_no_touch_when_the_phone_changes_while_the_ai_thinks(play, judge, answer, change, why):
    game = Game()

    def brain(_):
        if len(game.taps()):
            vars(game).update(change)
            return answer
        return on("home")

    r = play(game, brain, judge=judge)
    assert r.result == "stopped" and why in r.reason
    assert kinds(game) == ["open", "tap", "end"]
    last = r.steps[-1]
    assert last["action"] and not last["carried_out"] and why in last["error"]


def test_a_picture_of_another_app_is_never_sent(play):
    game = Game()

    def brain(_):
        tap = game.tap
        game.tap = lambda *at: (tap(*at), setattr(game, "front_app", "com.android.vending"))
        return on("home")

    r = play(game, brain, judge=0)
    assert r.result == "stopped" and [q.front for q in r.asked] == [APP]


@pytest.mark.parametrize("judge", [0, 3])
def test_a_closed_app_is_opened_again(play, judge):
    game = Closing(0, LAUNCHER)
    r = play(game, script(BACK, on("home")), judge=judge)
    assert kinds(game) == ["open", "back", "close", "open", "tap", "end"] and "end of script" in r.reason
    assert "opened again" in r.asked[1].text


@pytest.mark.parametrize("front", [LAUNCHER, None])
@pytest.mark.parametrize("old", [on("board"), ("done", {"reason": "won"}), ("give_up", {"reason": "old"}), BACK])
def test_an_answer_about_an_old_picture_is_dropped(play, front, old):
    game = Closing(1.5, front)
    r = play(game, script(on("home"), BACK, old), thinks=2)
    again = ["close", "open"] if front else []
    assert kinds(game) == ["open", "tap", "back", *again, "end"] and "end of script" in r.reason
    assert len(r.asked) == 4 and "out of date" in r.asked[3].text
    assert [s["carried_out"] for s in r.steps if "carried_out" in s] == [True, True, False, True]


def test_places_are_pixels_of_the_phone(play):
    game = Game()
    corners = script(("tap", {"x": 0, "y": 0}), ("tap", {"x": 1000, "y": 1000}), ("swipe", {"x1": 250.5, "y1": 500, "x2": 0, "y2": 1000}), ("wait", {"seconds": 2.5}))
    r = play(game, corners, judge=0)
    assert [s[1:] for s in game.sent[1:-1]] == [("tap", 0, 0), ("tap", 99, 199), ("swipe", 25, 100, 0, 199)]
    assert [s["action"] for s in r.steps] == [
        {"tap": [0, 0]}, {"tap": [99, 199]}, {"swipe": [[25, 100], [0, 199]]}, {"wait": 2500}, {"give_up": "end of script"},
    ]  # fmt: skip


@pytest.mark.parametrize("size", [(1080, 2400), (2400, 1080)])
def test_a_large_picture_is_sent_smaller(size):
    sent = []
    ai = SimpleNamespace(ask=lambda text, picture, tools: (sent.append(picture), ("tap", {"x": 500, "y": 250}))[1])
    chosen = agent.choose(ai, "", np.zeros((size[1], size[0], 3), np.uint8), ["tap"])
    assert chosen.at == [size[0] // 2, size[1] // 4]
    assert min(cv2.imdecode(np.frombuffer(sent[0], np.uint8), 1).shape[:2]) == 720


# --- Unusable answers --------------------------------------------------------------------------------------------


BAD = [
    ("tap", {"x": float("nan"), "y": 1}), ("tap", {"x": True, "y": 1}), ("tap", {"x": 1}), ("tap", {"x": 1, "y": 1, "z": 1}), ("tap", {"x": -1, "y": 1}),
    ("swipe", {"x1": 500, "y1": 500, "x2": 500, "y2": 1001}), ("wait", {"seconds": 61}), ("wait", {"seconds": -1}), ("done", {}), ("done", {"reason": 5}),
    ("swipe", {"x1": 500, "y1": 10, "x2": 500, "y2": 900}), AIError("no answer"),
]  # fmt: skip


@pytest.mark.parametrize("bad", BAD, ids=str)
def test_unusable_answers_touch_nothing_and_end_the_run(play, bad):
    game = Game()
    r = play(game, lambda _: bad, judge=0)
    assert r.result == "stopped" and r.ai_calls == 3 and kinds(game) == ["open", "end"]
    assert all(s["error"] and not s["carried_out"] for s in r.steps) and len(r.steps) == 3
    assert "not carried out" in r.asked[1].text


def test_a_good_answer_starts_the_three_tries_again(play):
    bad = AIError("no answer")
    r = play(Game(), script(bad, bad, on("home"), bad, bad, on("board")), judge=1)
    assert (r.result, r.count, r.ai_calls) == ("done", 1, 6)


# --- Before the phone is touched --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "app, more, why",
    [
        ("com.android.vending", (), "app store"),
        ("com.android.settings", (), "system app"),
        ("no-name", (), "cannot be played"),
        (APP, ("--max-calls", "0"), "at least 1"),
        (APP, ("--set", "levels=3"), "--judge"),
    ],
)
def test_refused_before_the_phone_is_touched(play, app, more, why):
    game = Game()
    r = play(game, perfect, *more, app=app, judge=0)
    assert r.result == "stopped" and why in r.reason and not game.sent and not r.asked


def test_a_judge_that_does_not_fit_is_refused(play, pack):  # noqa: F811
    game = Game()
    r = play(game, perfect, app="org.example.other")
    assert r.result == "stopped" and APP in r.reason and not game.sent
    edit(pack / "flow.json", lambda d: d["tasks"].update(other=d["tasks"]["play"]))
    r = play(game, perfect)
    assert r.result == "stopped" and "one task" in r.reason and not game.sent and not r.asked


def test_no_settings_no_touch(monkeypatch, tmp_path, capsys):
    game = Game()
    monkeypatch.setenv("NOBREAKS_HOME", str(tmp_path))
    monkeypatch.setattr(agent, "Phone", game)
    monkeypatch.setattr(sys, "argv", ["nobreaks", "agent", APP, "--goal", "x"])
    with pytest.raises(SystemExit) as end:
        main()
    out = capsys.readouterr().out
    assert end.value.code == 1 and "config.toml" in out and "AI calls 0, tokens in 0" in out and not game.sent


# --- What is told ------------------------------------------------------------------------------------------------


def test_question_and_log(play):
    r = play(Game(), script(on("home"), ("wait", {"seconds": 1}), ("done", {"reason": "I see it"})), thinks=2, judge=0)
    assert r.result == "done" and "the AI says so" in r.reason and "count" not in r.summary
    assert "Win {levels}" in r.asked[0].text and "nothing yet" in r.asked[0].text
    assert 'tap {"x": 200.0' in r.asked[1].text
    assert {t["function"]["name"] for t in r.asked[0].tools} == {"tap", "swipe", "back", "wait", "give_up", "done"}
    assert [s["ai_seconds"] for s in r.steps] == [2, 2, 2] and all(s["time"] and s["carried_out"] for s in r.steps)
    assert {k: r.log[k] for k in r.summary} == r.summary and r.log["goal"] == "Win {levels}" and r.log["ended"]
