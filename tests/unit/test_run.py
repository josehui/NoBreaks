"""`nobreaks run` against a scripted game that keeps its own score, on a clock that does not wait."""

import base64
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from nobreaks import runner
from nobreaks.cli import main
from nobreaks.phone import PhoneError
from test_check import chunk, edit, png

APP, WIDTH, HEIGHT = "org.nobreaks.fakegame", 100, 200
AT = {"home": (10, 20), "board": (60, 20), "won": (10, 90), "ad": (60, 90), "fixed": (40, 150)}  # where each picture is
NOISE = np.random.default_rng(1)
LOOKS = {name: NOISE.integers(120, 255, (20, 20, 3), np.uint8) for name in AT}


def encoded(image) -> bytes:
    return cv2.imencode(".png", image)[1].tobytes()


def drawn(names, width=WIDTH, height=HEIGHT, move=lambda x, y: (x, y)):
    image = np.full((height, width, 3), 20, np.uint8)
    for name in names:
        x, y = move(*AT[name])
        image[y : y + 20, x : x + 20] = LOOKS[name]
    return image


class Clock:
    now = 1000.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Game:
    """home -> board -> won -> board. `left`: a won dialog of before is still open. It shows `late` seconds after the board.

    breaks: NEXT stops working after this level (-1: it never works). back: None if ignored, else what comes to the front.
    """

    def __init__(self, left=False, breaks=0, behind=False, slow=0, late=0, back=None):
        self.left, self.works, self.breaks, self.behind, self.slow, self.late, self.on_back = left, breaks != -1, breaks, behind, slow, late, back
        self.screen, self.front_app, self.won, self.sent, self.next = "home", APP, 0, [], None
        self.clock, self.pictures, self.broken, self.is_locked = Clock(), {}, lambda: None, False

    def __call__(self, url):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.sent.append((self.time(), "end"))

    def time(self):
        return self.clock.now - Clock.now

    def visible(self):
        if self.next and self.time() >= self.next[0]:
            self.screen, self.next = self.next[1], None
        return {"won", "board"} if self.screen == "won" and self.behind else {self.screen}

    def screenshot(self):
        self.broken()
        names = frozenset(self.visible())
        return self.pictures.setdefault(names, encoded(drawn(names)))

    def front(self):
        return self.front_app

    def locked(self):
        return self.is_locked

    def open(self, app):
        self.sent.append((self.time(), "open"))
        self.screen, self.front_app, self.next = "home", app, None

    def close(self, app):
        self.sent.append((self.time(), "close"))

    def back(self):
        self.sent.append((self.time(), "back"))
        if self.on_back == "home":
            self.screen, self.next = "home", None
        elif self.on_back:
            self.front_app = self.on_back

    def swipe(self, *at):
        self.sent.append((self.time(), "swipe", *at))

    def tap(self, x, y):
        self.sent.append((self.time(), "tap", x, y))
        hit = {name for name in self.visible() if AT[name][0] <= x < AT[name][0] + 20 and AT[name][1] <= y < AT[name][1] + 20}
        if hit == {"home"}:
            self.screen = "won" if self.left and not self.late else "board"
            if self.left and self.late:
                self.next = self.time() + self.late, "won"
        elif hit == {"board"} and not self.left and self.screen == "board":
            self.won, self.left, self.screen = self.won + 1, True, "won"
            if self.won == self.breaks:
                self.works = False
        elif hit == {"won"} and self.works and not self.next:
            self.left, self.next = False, (self.time() + self.slow, "board")

    def taps(self):
        return [s for s in self.sent if s[1] == "tap"]


@pytest.fixture(autouse=True)
def signals():
    before = {n: signal.getsignal(n) for n in (signal.SIGINT, signal.SIGTERM)}
    yield
    for number, handler in before.items():
        signal.signal(number, handler)


@pytest.fixture
def pack(tmp_path) -> Path:
    folder = tmp_path / "pack"
    (folder / "images").mkdir(parents=True)
    shutil.copy(Path(__file__).parents[1] / "accept/packs/go/pack.json", folder)
    edit(folder / "pack.json", lambda d: d.update(screen={"orientation": "portrait", "short_side": WIDTH, "long_side": HEIGHT}))
    for name, look in LOOKS.items():
        (folder / f"images/{name}.png").write_bytes(encoded(look))
    after = {"home": ["board"], "board": ["won", "board"], "won": ["board"]}
    screens = {name: {"when": when(name), "do": {"tap": "match"}, "next": then} for name, then in after.items()}
    task = {"start": "home", "count": "won", "done": {"count_reaches": "$levels"}, "stuck_after_seconds": 8}
    (folder / "flow.json").write_text(json.dumps({"tasks": {"play": task}, "screens": screens}))
    return folder


def when(name, **more):
    return {"image": f"{name}.png", "region": [AT[name][0] - 5, AT[name][1] - 5, 30, 30], **more}


@pytest.fixture
def play(pack, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NOBREAKS_HOME", str(tmp_path / "home"))

    def play(game=None, levels=10, *more):
        if game:
            monkeypatch.setattr(runner, "Phone", game)
            monkeypatch.setattr(runner, "time", game.clock)
        monkeypatch.setattr(sys, "argv", ["nobreaks", "run", str(pack), "--json", "--set", f"levels={levels}", *more])
        with pytest.raises(SystemExit) as end:
            main()
        summary = json.loads(capsys.readouterr().out.splitlines()[-1])
        assert list(summary) == ["result", "reason", "count", "ai_calls"] and summary["ai_calls"] == 0
        assert end.value.code == (0 if summary["result"] == "done" else 1)
        return SimpleNamespace(**summary)

    return play


# --- The count: every row of the table in work/contracts/M1-02.md ------------------------------------------------


@pytest.mark.parametrize(
    "game, result, count, won",
    [
        (dict(), "done", 10, 10),
        (dict(breaks=1), "stuck", 1, 1),
        (dict(left=True, breaks=-1), "stuck", 0, 0),
        (dict(behind=True, slow=1.5), "done", 10, 10),
        (dict(behind=True, slow=3), "done", 10, 10),
        (dict(behind=True, breaks=1), "stuck", 1, 1),
        (dict(breaks=4), "stuck", 4, 4),
        (dict(late=1, breaks=1), "stuck", 1, 1),
        (dict(late=1, breaks=1, back="home"), "stuck", 1, 1),
        # Known limit: an old dialog that opens after the board at the start looks like a level. Once per run.
        (dict(late=1, breaks=-1, left=True), "stuck", 1, 0),
        (dict(late=1, left=True), "done", 10, 9),
    ],
)
def test_count(play, game, result, count, won):
    game = Game(**game)
    r = play(game)
    assert (r.result, r.count, game.won) == (result, count, won), r


def test_a_flicker_does_not_count_twice(play):
    game = Game(breaks=1)
    visible = game.visible
    game.visible = lambda: {"nothing"} if game.won and game.time() % 1 == 0.5 else visible()
    AT["nothing"], LOOKS["nothing"] = (0, 0), np.zeros((20, 20, 3), np.uint8)
    r = play(game)
    assert (r.result, r.count) == ("stuck", 1)


def test_a_popup_on_top_is_closed_and_does_not_count_twice(play, pack):
    edit(pack / "flow.json", lambda d: d.update(popups={"ad": {"when": when("ad"), "do": {"tap": "match"}}}))
    game = Game(slow=3)
    visible, tap, ads = game.visible, game.tap, {1, 2}
    game.visible = lambda: {"ad"} if game.screen == "won" and game.won in ads else visible()
    game.tap = lambda x, y: (tap(x, y), ads.discard(game.won) if y >= AT["ad"][1] and x >= AT["ad"][0] else None)
    r = play(game, 3)
    assert (r.result, r.count, game.won, ads) == ("done", 3, 3, set())


# --- Stuck ----------------------------------------------------------------------------------------------------


def test_back_then_restart_then_stuck(play):
    game = Game()
    game.visible = lambda: set()
    r = play(game)
    assert r.result == "stuck" and "does not know this screen" in r.reason
    recovery = [(what, at) for at, what, *_ in game.sent]
    assert [w for w, _ in recovery] == ["open", "back", "close", "open", "end"]
    assert [round(at) for _, at in recovery] == pytest.approx([0, 8, 16, 16, 24], abs=1)


def test_useless_taps_are_stuck_and_say_so(play):
    game = Game()
    game.tap = lambda x, y: game.sent.append((game.time(), "tap", x, y))
    r = play(game)
    assert r.result == "stuck" and "home" in r.reason
    times = [s[0] for s in game.taps()]
    assert all(b - a >= 2 for a, b in zip(times, times[1:]))


def test_back_that_closes_the_app_restarts_it_at_once(play):
    game = Game(breaks=1, back="com.android.launcher3")
    r = play(game)
    assert (r.result, r.count) == ("stuck", 1)
    back, close = (next(at for at, what, *_ in game.sent if what == w) for w in ("back", "close"))
    assert close - back < 1


def test_a_slow_screen_gets_one_tap(play):
    game = Game(slow=1.5)
    assert play(game, 3).result == "done"
    assert len(game.taps()) == 1 + 3 + 2


# --- Another app in front -------------------------------------------------------------------------------------


def test_another_app_in_front_stops_without_a_touch(play):
    game = Game()
    front = game.front
    game.front = lambda: "com.android.vending" if game.won == 2 else front()
    r = play(game)
    assert (r.result, r.count) == ("stopped", 1) and "com.android.vending" in r.reason
    assert len(game.taps()) == 4 and game.won == 2  # home, board, next, board; nothing after the window opened


@pytest.mark.parametrize("gone, result", [(3, "done"), (99, "stopped")])
def test_no_app_in_front_for_a_while(play, gone, result):
    game = Game()
    front, began = game.front, []

    def nobody():
        if game.won != 1:
            return front()
        began.append(game.time())
        return None if game.time() - began[0] < gone else front()

    game.front = nobody
    r = play(game, 2)
    assert r.result == result
    assert not [s for s in game.taps() if began[0] < s[0] < began[0] + min(gone, 5)]
    if result == "stopped":
        assert "which app is in front" in r.reason and game.time() == pytest.approx(began[0] + 5, abs=0.5)


def test_an_app_that_does_not_open(play):
    game = Game()
    game.open = lambda app: setattr(game, "front_app", None)
    r = play(game)
    assert r.result == "stopped" and "did not open" in r.reason and game.time() == pytest.approx(30, abs=0.5)


# --- The guard before every touch. The change comes after the look, where only the guard can see it ---------------

STORE, HOME = "com.android.vending", "com.android.launcher3"
CHANGES = {"locked": dict(is_locked=True), "store": dict(front_app=STORE), "no app": dict(front_app=None)}
REASONS = {"locked": "the phone is locked", "store": STORE, "no app": "which app is in front"}


def after_the_look(game, when, **change):
    """Change the phone right after a look has asked for the app in front. Returns what was sent before, once it happened."""
    front, before = game.front, []

    def asked():
        app = front()
        if not before and when():
            before.append(list(game.sent))
            vars(game).update(change)
        return app

    game.front = asked
    return before


@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("do", [{"tap": "match"}, {"swipe": [60, 100, 60, 50]}, {"back": True}, "recovery", "second move"])
def test_no_touch_when_the_phone_changes_after_the_look(play, pack, monkeypatch, do, change):
    game = Game()
    if do == "second move":
        with_logic(pack)
        monkeypatch.setattr(runner.sandbox, "ask", lambda *_: [("tap", [1, 1]), ("tap", [15, 15])])
        tap, before = game.tap, []

        def touched(x, y):
            tap(x, y)
            if len(game.taps()) == 2:
                before.append(list(game.sent))
                vars(game).update(CHANGES[change])

        game.tap = touched
    elif do == "recovery":
        game.visible = lambda: set()
        before = after_the_look(game, lambda: game.time() >= 8, **CHANGES[change])
    else:
        edit(pack / "pack.json", lambda d: d.update(actions=["tap", "swipe", "back"]))
        edit(pack / "flow.json", lambda d: d["screens"]["board"].update(do=do))
        before = after_the_look(game, lambda: game.screen == "board", **CHANGES[change])
    r = play(game)
    assert (r.result, r.count, game.won) == ("stopped", 0, 0) and REASONS[change] in r.reason, r
    assert ("this touch was not sent" in r.reason) == (change != "no app")
    assert len(before) == 1 and [s[1] for s in game.sent[len(before[0]) :]] == ["end"]


@pytest.mark.parametrize("shown", ["won", None])
def test_a_phone_that_locks_stops_the_run_at_once_and_counts_nothing(play, shown):
    game = Game()
    tap = game.tap
    visible = game.visible
    game.visible = lambda: ({shown} - {None}) if game.is_locked else visible()
    game.tap = lambda x, y: (tap(x, y), setattr(game, "is_locked", len(game.taps()) == 2))
    r = play(game)
    assert (r.result, r.count) == ("stopped", 0) and "locked" in r.reason
    assert len(game.taps()) == 2 and game.time() - game.taps()[-1][0] < 1


def test_a_phone_locked_from_the_start(play):
    game = Game()
    game.is_locked = True
    r = play(game)
    assert r.result == "stopped" and "locked" in r.reason and [s[1] for s in game.sent] == ["open", "end"]


@pytest.mark.parametrize("seen_by", ["look", "guard"])
@pytest.mark.parametrize("later", [0, 4.5])
@pytest.mark.parametrize("app, restarts", [(STORE, False), ("org.example.other", False), ("com.miui.home", True), (HOME, True)])
def test_only_the_home_screen_after_our_back_restarts_the_app(play, app, restarts, later, seen_by):
    game = Game()
    backs = lambda: [at for at, what, *_ in game.sent if what == "back"]  # noqa: E731
    due = lambda: bool(backs()) and game.time() >= backs()[0] + later  # noqa: E731
    if seen_by == "look":
        game.visible = lambda: set()
        front, opened = game.front, lambda: len([s for s in game.sent if s[1] == "open"])
        game.front = lambda: app if due() and opened() == 1 else front()
    else:
        game.visible = lambda: {"home"} if due() else set()
        after_the_look(game, due, front_app=app)
    r = play(game)
    after = [s[1] for s in game.sent[2:]]  # after open and back
    if restarts:
        assert after[:2] == ["close", "open"], (r, after)
    else:
        assert r.result == "stopped" and app in r.reason and after == ["end"], (r, after)


@pytest.mark.parametrize("app", [STORE, HOME])
def test_a_back_that_was_not_sent_restarts_nothing(play, app):
    game = Game()
    game.visible = lambda: set()
    before = after_the_look(game, lambda: game.time() >= 8, front_app=None)
    screenshot = game.screenshot
    game.screenshot = lambda: (vars(game).update(front_app=app) if before else None, screenshot())[1]
    r = play(game)
    assert r.result == "stopped" and app in r.reason and [s[1] for s in game.sent] == ["open", "end"]


def test_a_back_that_was_not_sent_uses_up_the_try(play):
    game = Game()
    game.visible = lambda: set()
    before = after_the_look(game, lambda: game.time() >= 8, front_app=None)
    screenshot = game.screenshot
    game.screenshot = lambda: (vars(game).update(front_app=APP) if before else None, screenshot())[1]
    assert play(game).result == "stuck"
    assert [s[1] for s in game.sent] == ["open", "close", "open", "end"]


def test_a_dropped_touch_keeps_the_win_of_the_touch_before(play):
    """The level is won, the won screen shows 2.1 s later, and the repeated tap in between is dropped."""
    game, dropped = Game(), []
    tap, front, won_at = game.tap, game.front, []

    def late(x, y):
        won = game.won
        tap(x, y)
        if game.won > won:
            won_at.append(game.time())
            game.screen, game.next = "board", (game.time() + 2.1, "won")

    def asked():
        if len(won_at) > len(dropped) and game.time() >= won_at[-1] + 2:
            if game.looked:
                dropped.append(game.time())
                return None
            game.looked = True
        return front()

    screenshot = game.screenshot
    game.screenshot = lambda: (setattr(game, "looked", False), screenshot())[1]
    game.tap, game.front = late, asked
    r = play(game, 3)
    assert (r.result, r.count, game.won) == ("done", 3, 3)
    assert len(dropped) == 3 and len(game.taps()) == 1 + 3 + 2


def test_a_dropped_touch_cannot_win(play):
    """An old won dialog opens while the only touch on the board is being dropped."""
    game = Game(left=True, late=1, breaks=-1)
    before = after_the_look(game, lambda: game.screen == "board", front_app=None)
    screenshot = game.screenshot
    game.screenshot = lambda: (vars(game).update(front_app=APP) if before and game.screen == "won" else None, screenshot())[1]
    visible = game.visible
    r = play(game)
    assert before and visible() and (r.result, r.count, game.won) == ("stuck", 0, 0)


def test_a_board_that_plays_by_itself(play, pack):
    edit(pack / "flow.json", lambda d: d["screens"]["board"].update(do={"wait": 1000}))
    game = Game()
    visible, since = game.visible, []

    def plays():
        if visible() == {"board"}:
            since.append(game.time())
            if game.time() - since[0] >= 1:
                game.won, game.left, game.screen = game.won + 1, True, "won"
                since.clear()
        return visible()

    game.visible = plays
    r = play(game, 4)
    assert (r.result, r.count, game.won) == ("done", 4, 4)


@pytest.mark.parametrize("y, sent", [(0, False), (16, False), (17, True)])
@pytest.mark.parametrize("landscape", [False, True])
@pytest.mark.parametrize("by_code", [False, True])
def test_no_swipe_from_the_top_edge(play, pack, monkeypatch, y, sent, landscape, by_code):
    """It could open the notifications. The phone has twice the pixels: its short side is 200, so the edge ends at 33."""
    with_logic(pack, region=[50, 0, 50, 50])
    monkeypatch.setattr(runner.sandbox, "ask", lambda *_: [("swipe", [10, y, 10, 40])])

    def change(d):
        d["tasks"]["play"]["start"] = "board"
        d["screens"]["won"]["when"]["region"] = [0, 0, 20, 20]
        if not by_code:
            d["screens"]["board"]["do"] = {"swipe": [60, y, 60, 40]}

    edit(pack / "flow.json", change)
    if landscape:
        edit(pack / "pack.json", lambda d: d["screen"].update(orientation="landscape"))
    image = drawn({"board"}, *((200, 100) if landscape else (100, 200)))
    game = Game()
    game.screenshot = lambda: encoded(cv2.resize(image, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST))
    r = play(game)
    swipes = [s[2:] for s in game.sent if s[1] == "swipe"]
    if sent:
        assert r.result == "stuck" and swipes[0] == (121, 2 * y + 1, 121, 81)
    else:
        assert r.result == "stopped" and "top edge" in r.reason and "not sent" in r.reason and not swipes


# --- Positions ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("height", [170, 200, 260])
@pytest.mark.parametrize("anchor, share", [("top", 0), ("center", 0.5), ("bottom", 1)])
@pytest.mark.parametrize("landscape", [False, True])
def test_other_phones_move_regions_and_points_by_anchor(play, pack, height, anchor, share, landscape):
    AT_HOME = (20, 100) if not landscape else (100, 20)
    fixed = [35, 120] if not landscape else [120, 35]
    if landscape:
        edit(pack / "pack.json", lambda d: d["screen"].update(orientation="landscape"))
    edit(pack / "pack.json", lambda d: d.update(actions=["tap", "swipe"]))
    region = {"image": "home.png", "region": [AT_HOME[0] - 5, AT_HOME[1] - 5, 30, 30], "anchor": anchor}

    def change(d):
        d["screens"] = {"home": {"when": region, "do": {"tap": "match"}, "next": ["won"]}, "won": d["screens"]["won"]}
        d["screens"]["won"]["when"]["region"] = [0, 0, 20, 20]
        d["screens"]["won"]["next"] = ["home"]

    edit(pack / "flow.json", change)
    extra = int((height - 200) * share)
    move = lambda x, y: (x + extra, y) if landscape else (x, y + extra)  # noqa: E731
    x, y = move(*AT_HOME)
    image = np.full((height, 100, 3) if not landscape else (100, height, 3), 20, np.uint8)
    image[y : y + 20, x : x + 20] = LOOKS["home"]
    twice = encoded(cv2.resize(image, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST))  # the phone has twice the pixels
    for do, sent in (
        ({"tap": "match"}, (x + 10, y + 10)),
        ({"tap": fixed}, move(*fixed)),
        ({"swipe": [*fixed, *fixed]}, (*move(*fixed), *move(*fixed))),
    ):
        edit(pack / "flow.json", lambda d: d["screens"]["home"].update(do=do))
        game = Game()
        game.screenshot = lambda: twice
        play(game)
        assert game.sent[1][2:] == tuple(2 * n + 1 for n in sent), do


def test_a_phone_held_the_wrong_way_matches_nothing(play):
    game = Game()
    game.screenshot = lambda: encoded(np.rot90(drawn({"home"})))
    assert play(game).result == "stuck" and not game.taps()


def test_a_dimmed_button_does_not_match(play):
    game = Game()
    game.screenshot = lambda: encoded(drawn({"home"}) // 2)
    assert play(game).result == "stuck" and not game.taps()


def test_another_plain_colour_does_not_match(play, pack):
    (pack / "images/home.png").write_bytes(encoded(np.full((20, 20, 3), (0, 0, 200), np.uint8)))
    game = Game()
    game.screenshot = lambda: encoded(np.full((HEIGHT, WIDTH, 3), (0, 200, 0), np.uint8))
    assert play(game).result == "stuck" and not game.taps()


# --- Pack code, in the real sandbox ---------------------------------------------------------------------------


REGION = [50, 10, 50, 40]  # holds the board's picture, which starts at (10, 10) inside it


def with_logic(pack, rules="return [{ tap: [15, 15] }];", read="return p;", **more):
    (pack / "logic").mkdir()
    (pack / "logic/read.ts").write_text(f"export function read(p: any): any {{ {read} }}")
    (pack / "logic/rules.ts").write_text(f"export function nextMove(s: any): any {{ {rules} }}")
    edit(pack / "pack.json", lambda d: d.update(actions=["tap", "swipe"]))
    edit(pack / "flow.json", lambda d: d["screens"]["board"].update(do={"logic": {"region": REGION, **more}}))


@pytest.mark.parametrize("anchor, down", [("top", 0), ("center", 30), ("bottom", 60)])
def test_pack_code_on_a_taller_phone_with_more_pixels(play, pack, tmp_path, anchor, down):
    b, g, r = (int(v) for v in LOOKS["board"][0, 0])
    see = "const i = 10 * p.width + 10; return [p.width, p.height, p.data.length, ...p.data.slice(i * 4, i * 4 + 4)];"
    rules = f"if (String(s) !== '50,40,8000,{r},{g},{b},255') throw s; return [{{ tap: [15.9, 15] }}, {{ swipe: [0, 8, 49, 39] }}];"
    with_logic(pack, rules, see, anchor=anchor)

    def start_on_the_board(d):
        d["tasks"]["play"]["start"] = "board"
        d["screens"]["board"]["when"]["anchor"] = anchor

    edit(pack / "flow.json", start_on_the_board)
    game = Game()
    image = drawn({"board"}, height=260, move=lambda x, y: (x, y + down))
    twice = encoded(cv2.resize(image, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST))
    game.screenshot = lambda: twice
    result = play(game)
    assert result.result == "stuck", result
    on_phone = lambda *at: tuple(2 * n + 1 for n in at)  # noqa: E731
    assert game.sent[1][1:] == ("tap", *on_phone(65, 25 + down))
    assert game.sent[2][1:] == ("swipe", *on_phone(50, 18 + down, 99, 49 + down))
    acted = [s["action"] for s in log(tmp_path)[2] if s["action"]]
    assert acted[0] == {"logic": [{"tap": [65, 25 + down]}, {"swipe": [[50, 18 + down], [99, 49 + down]]}]}


def test_a_region_that_is_not_wholly_on_the_screen(play, pack):
    with_logic(pack, anchor="bottom")
    game = Game()
    game.screenshot = lambda: encoded(drawn({"board"}, height=180))
    r = play(game)
    assert r.result == "stopped" and "not wholly on the screen" in r.reason and not game.taps()


def test_pack_code_wins_and_is_counted(play, pack):
    with_logic(pack)
    game = Game()
    r = play(game, 2)
    assert (r.result, r.count, game.won, len(game.taps())) == ("done", 2, 2, 4)


def test_no_moves_yet_changes_nothing(play, monkeypatch, pack, tmp_path):
    """The level is won by a move, but the won screen comes late and the code answers [] until then."""
    with_logic(pack)
    game, asked = Game(), []
    tap = game.tap

    def late(x, y):
        tap(x, y)
        if game.screen == "won":
            game.screen, game.next = "board", (game.time() + 4, "won")

    def ask(*_):
        asked.append(game.time())
        return [("tap", [15, 15])] if len(asked) == 1 else []

    game.tap = late
    monkeypatch.setattr(runner.sandbox, "ask", ask)
    r = play(game, 1)
    assert (r.result, r.count, len(game.taps())) == ("done", 1, 2)
    assert len(asked) > 4 and len([s for s in log(tmp_path)[2] if s["action"]]) == 2
    assert asked[2] - asked[1] < 1  # no pause of 2 s


def test_code_that_never_moves_is_stuck(play, pack, monkeypatch):
    with_logic(pack)
    monkeypatch.setattr(runner.sandbox, "ask", lambda *_: [])
    r = play(Game())
    assert (r.result, r.count) == ("stuck", 0) and "board" in r.reason


@pytest.mark.parametrize("sent", [0, 1])
def test_another_app_while_code_thinks_or_between_two_moves(play, pack, monkeypatch, sent):
    with_logic(pack)
    game = Game()
    tap = game.tap

    def ask(*_):
        if sent == 0:
            game.front_app = "com.android.vending"
        return [("tap", [1, 1]), ("tap", [15, 15])]

    def touched(x, y):
        tap(x, y)
        if len(game.taps()) == 2:
            game.front_app = "com.android.vending"

    game.tap = touched
    monkeypatch.setattr(runner.sandbox, "ask", ask)
    r = play(game)
    assert r.result == "stopped" and "com.android.vending" in r.reason
    assert len(game.taps()) == 1 + sent and game.won == 0


def test_one_bad_move_sends_none(play, pack):
    with_logic(pack, "return [{ tap: [15, 15] }, { tap: [50, 15] }];")
    game = Game()
    r = play(game)
    assert r.result == "stopped" and "outside its region" in r.reason and len(game.taps()) == 1 and game.won == 0


def test_pack_code_is_refused_before_the_phone_is_touched(play, pack, monkeypatch):
    with_logic(pack)
    monkeypatch.setattr(runner.sandbox.sys, "platform", "darwin")
    game = Game()
    r = play(game)
    assert r.result == "stopped" and "only run on Linux" in r.reason and not game.sent


def test_ctrl_c_while_code_thinks_leaves_no_process(play, pack, monkeypatch):
    with_logic(pack, "while (true) {}")
    processes, popen = [], subprocess.Popen

    def started(*args, **kw):
        processes.append(popen(*args, **kw))
        threading.Timer(0.5, os.kill, (os.getpid(), signal.SIGINT)).start()
        return processes[-1]

    monkeypatch.setattr(runner.sandbox.subprocess, "Popen", started)
    game = Game()
    r = play(game)
    assert (r.result, r.reason) == ("stopped", "stopped by the user") and len(game.taps()) == 1
    assert [p.returncode for p in processes] == [-signal.SIGKILL]


# --- The log --------------------------------------------------------------------------------------------------


def log(tmp_path):
    (folder,) = (tmp_path / "home/runs").iterdir()
    steps = [json.loads(line) for line in (folder / "steps.jsonl").read_text().splitlines()]
    return folder, json.loads((folder / "run.json").read_text()), steps


def test_the_log_of_a_run(play, tmp_path):
    game = Game()
    play(game, 2)
    folder, about, steps = log(tmp_path)
    assert folder.stat().st_mode & 0o777 == 0o700
    assert (about["pack"], about["task"], about["settings"], about["result"], about["count"]) == ("nobreaks/go", "play", {"levels": 2}, "done", 2)
    assert [s["screen"] for s in steps if s["action"]] == ["home", "board", "won", "board"]
    assert len([s for s in steps if s["action"]]) == len(game.taps()) and steps[-1]["count"] == 2
    for step in steps:
        picture = cv2.imread(str(folder / step["picture"]))
        x, y = AT[step["screen"]]
        assert (picture[y : y + 20, x : x + 20] == LOOKS[step["screen"]]).all()


@pytest.mark.parametrize(
    "error, why", [(PhoneError("no answer from Appium"), "no answer"), (KeyboardInterrupt(), "stopped by the user"), (b"GIF89a", "broken screenshot"), (b"", "broken screenshot")]
)  # fmt: skip
def test_a_run_that_breaks_off_keeps_its_count_and_log(play, tmp_path, error, why):
    game = Game()
    screenshot = game.screenshot

    def breaks():
        if len(game.taps()) < 4:
            return screenshot()
        if isinstance(error, bytes):
            return error
        raise error

    game.screenshot = breaks
    r = play(game)
    assert (r.result, r.count) == ("stopped", 1) and why in r.reason
    _, about, steps = log(tmp_path)
    assert (about["result"], about["count"]) == ("stopped", 1) and steps
    assert len(game.taps()) == 4 and game.sent[-1][1] == "end"  # no further touch, and the session is closed


def test_no_log_no_run(play, tmp_path, monkeypatch):
    (tmp_path / "file").touch()
    monkeypatch.setenv("NOBREAKS_HOME", str(tmp_path / "file"))
    game = Game()
    r = play(game)
    assert r.result == "stopped" and "cannot write the log" in r.reason and not game.sent


# --- Refused before the phone is touched ----------------------------------------------------------------------


def home(**fields):
    return lambda d: d["screens"]["home"].update(fields)


@pytest.mark.parametrize(
    "change, more, why",
    [
        (lambda d: d["tasks"].update(other=d["tasks"]["play"]), [], "choose a task"),
        (lambda d: None, ["nowhere"], "no task nowhere"),
        (lambda d: None, ["--set", "levels=101"], "from 1 to 100"),
        (lambda d: None, ["--set", "levels=-1"], "from 1 to 100"),
        (lambda d: None, ["--set", "levels=٣"], "from 1 to 100"),
        (lambda d: None, ["--set", "lives=1"], "no setting lives"),
        (home(when={"text": "Play", "region": [0, 0, 9, 9]}), [], "reading text"),
        (home(do={"shell": "id"}), [], "the pack is refused: flow.json"),
    ],
)
def test_refused(play, pack, change, more, why):
    (pack / "logic").mkdir()
    for name in ("read", "rules"):
        (pack / f"logic/{name}.ts").write_text("")
    edit(pack / "flow.json", change)
    game = Game()
    r = play(game, 3, *more)
    assert r.result == "stopped" and why in r.reason and not game.sent


@pytest.mark.parametrize(
    "picture, fine",
    [
        (png(colour=6, pixels=(b"\0" + b"\x55\x55\x55\0" * 20) * 20), False),
        (png(colour=6, pixels=(b"\0" + b"\x55\x55\x55\xff" * 20) * 20), True),
        (png(colour=4, pixels=(b"\0" + b"\x55\0" * 20) * 20), False),
        (png(colour=0, pixels=(b"\0" + b"\x55" * 20) * 20, extra=chunk(b"tRNS", b"\0\x55")), False),
        (png(colour=3, pixels=bytes(21) * 20, extra=chunk(b"PLTE", b"\1\2\3") + chunk(b"tRNS", b"\0")), False),
        (png(extra=chunk(b"tRNS", b"\0\x55" * 3)), False),
    ],
)
def test_transparent_pictures_are_refused(play, pack, picture, fine):
    (pack / "images/home.png").write_bytes(picture)
    game = Game()
    r = play(game)
    assert ("transparent" not in r.reason) == fine == bool(game.sent), r


# --- Appium ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "status, answers, why",
    [
        (200, {"": b"<html>"}, "not from Appium"),
        (502, {"": b"<html>"}, "not from Appium"),
        (200, {"": b"[]"}, "not from Appium"),
        (200, {"": b'{"value": null}'}, "no session"),
        (500, {"": b'{"value": {"message": "no device\\nstack"}}'}, "no device"),
        (200, {"screenshot": b'{"value": 5}'}, "broken screenshot"),
        (200, {"screenshot": b'{"value": "AAAA"}'}, "broken screenshot"),
        (200, {"activateApp": b"!"}, "not from Appium"),
        (200, {"getCurrentPackage": b'{"value": 5}'}, "which app is in front"),
        (200, {"isLocked": b'{"value": true}'}, "phone is locked"),
        (200, {"isLocked": b'{"value": null}'}, "whether the phone is locked"),
        (200, {"isLocked": b'{"value": "false"}'}, "whether the phone is locked"),
        (404, {"isLocked": b'{"value": {"message": "unknown command\\nstack"}}'}, "unknown command"),
    ],
)
def test_broken_answers(play, status, answers, why):
    good = {"screenshot": json.dumps({"value": base64.b64encode(encoded(drawn({"home"}))).decode()}).encode()}
    good |= {"getCurrentPackage": json.dumps({"value": APP}).encode(), "isLocked": b'{"value": false}'}
    good |= {"capabilities": b'{"value": {"sessionId": "s"}}', "": b'{"value": null}'}
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def answer(self):
            asked = self.path + self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
            requests.append(asked)
            wrong = next((body for name, body in answers.items() if name in asked), None)
            body = wrong or next(body for name, body in good.items() if name in asked)
            self.send_response(status if wrong else 200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = do_DELETE = answer
        log_message = lambda *_: None  # noqa: E731

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        r = play(None, 3, "--appium", f"http://127.0.0.1:{server.server_port}")
        server.shutdown()
    assert r.result == "stopped" and why in r.reason and "stack" not in r.reason
    assert '"appium:skipUnlock": true' in requests[0] and not any("/actions" in asked for asked in requests)


@pytest.mark.parametrize("url", ["http://127.0.0.1:9", "file:///etc/passwd", "http://[", "http://127.0.0.1:x"])
def test_no_appium(play, url):
    assert play(None, 3, "--appium", url).result == "stopped"


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM])
def test_a_real_signal_ends_the_run_in_order(tmp_path, number):
    accept = Path(__file__).parents[1] / "accept"
    server = subprocess.Popen([sys.executable, accept / "fake_appium.py", "--port", "0"], stdout=subprocess.PIPE, text=True)
    try:
        url = server.stdout.readline().split()[-1]
        command = [Path(sys.executable).parent / "nobreaks", "run", accept / "packs/go", "--set", "levels=100", "--appium", url, "--json"]
        env = {**os.environ, "NOBREAKS_HOME": str(tmp_path / "home")}
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        steps, until = [], time.monotonic() + 30
        while not steps and time.monotonic() < until:
            steps = [p for p in tmp_path.glob("home/runs/*/steps.jsonl") if p.stat().st_size]
            time.sleep(0.05)
        process.send_signal(number)
        out, err = process.communicate(timeout=30)
    finally:
        server.kill()
        server.communicate()
    summary = json.loads(out.splitlines()[-1])
    assert (process.returncode, summary["result"], summary["reason"], err) == (1, "stopped", "stopped by the user", "")
    assert log(tmp_path)[1]["result"] == "stopped"
