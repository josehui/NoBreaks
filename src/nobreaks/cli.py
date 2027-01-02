"""The `nobreaks` command."""

import argparse
import json
import signal
import sys

from nobreaks.ai import AIError
from nobreaks.ai import check as check_ai
from nobreaks.home import home
from nobreaks.pack import PackError, load

MAX_LINES = 50


def main() -> None:
    parser = argparse.ArgumentParser(prog="nobreaks", description="Run repeated tasks in mobile apps on a real phone.")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="tell whether a pack is valid and harmless")
    check.add_argument("pack", help="the pack's folder")
    run = commands.add_parser("run", help="play a pack on the phone")
    run.add_argument("pack", help="the pack's folder")
    run.add_argument("task", nargs="?", help="may be left out if the pack has one task")
    agent = commands.add_parser("agent", help="let the AI play an app by itself; each step sends a screenshot to your AI endpoint")
    agent.add_argument("app", help="its package name, such as org.example.game")
    agent.add_argument("--goal", required=True, metavar="TEXT", help="what the AI is to reach, in your words")
    agent.add_argument("--max-calls", type=int, default=100, metavar="N", help="questions to the AI at most; default: %(default)s")
    agent.add_argument("--judge", metavar="PACK", help="the folder of a pack that counts, and decides when the goal is reached")
    for command in (run, agent):
        command.add_argument("--set", action="append", default=[], type=_setting, metavar="NAME=VALUE", help="change a setting of the pack")
        command.add_argument("--appium", default="http://127.0.0.1:4723", metavar="URL", help="default: %(default)s")
        command.add_argument("--json", action="store_true", help="end with one line of JSON: result, reason, count, ai_calls and more")
    commands.add_parser("ai-check", help="tell whether the AI endpoint in config.toml can be used")
    args = parser.parse_args()
    if args.command == "ai-check":
        sys.exit(_ai_check())
    sys.exit(_check(args.pack) if args.command == "check" else _play(args))


def _check(folder: str) -> int:
    try:
        pack = load(folder)
    except PackError as e:
        _print_problems(folder, e)
        return 1
    print(f"ok: {pack.info.id} {pack.info.version}")
    return 0


def _ai_check() -> int:
    try:
        check_ai()
    except AIError as e:
        print(f"ERROR {_shown(str(e))}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("ERROR stopped by the user", file=sys.stderr)
        return 1
    print(f"ok: the AI sees pictures and uses tools. Screenshots will be sent to the endpoint in {_shown(str(home() / 'config.toml'))}")
    return 0


def _play(args: argparse.Namespace) -> int:
    """`run` and `agent`"""
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, _interrupt)
    by_ai = args.command == "agent"
    folder = args.judge if by_ai else args.pack
    summary = {"result": "stopped", "reason": "stopped by the user"}
    summary |= {} if folder is None else {"count": 0}
    summary |= {"ai_calls": 0} | ({"tokens_in": 0, "tokens_out": 0} if by_ai else {})
    try:
        pack = None if folder is None else load(folder)
        # Imported here, because `check` does not need OpenCV, which is slow to load.
        if by_ai:
            from nobreaks.agent import play

            summary = play(args.app, args.goal, args.max_calls, pack, dict(args.set), args.appium)
        else:
            from nobreaks.runner import run

            summary = run(pack, args.task, dict(args.set), args.appium)
    except PackError as e:
        _print_problems(folder, e)
        summary["reason"] = "the pack is refused: " + ": ".join(e.problems[0])
    except KeyboardInterrupt:
        pass
    summary["reason"] = _shown(summary["reason"])
    print(json.dumps(summary) if args.json else _in_words(**summary))
    return 0 if summary["result"] == "done" else 1


def _in_words(result: str, reason: str, ai_calls: int, count: int | None = None, **tokens: int | None) -> str:
    numbers = [] if count is None else [f"count {count}"]
    numbers.append(f"AI calls {ai_calls}")
    numbers += [f"{name.replace('_', ' ')} {'unknown' if n is None else n}" for name, n in tokens.items()]
    return f"{result}: {reason} ({', '.join(numbers)})"


def _interrupt(*_) -> None:
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, signal.SIG_IGN)  # a second one must not break the orderly end
    raise KeyboardInterrupt


def _setting(text: str) -> tuple[str, str]:
    name, equals, value = text.partition("=")
    if not (name and equals):
        raise argparse.ArgumentTypeError(f"{text!r} is not NAME=VALUE")
    return name, value


def _print_problems(folder: str, e: PackError) -> None:
    for file, what in e.problems[:MAX_LINES]:
        print(f"ERROR {_shown(file)}: {_shown(what)}", file=sys.stderr)
    if len(e.problems) > MAX_LINES:
        print(f"ERROR {_shown(folder)}: {len(e.problems) - MAX_LINES} more problems", file=sys.stderr)


def _shown(text: str) -> str:
    """Names in a pack are chosen by its author: no line breaks, terminal codes or endless lines."""
    text = text if len(text) <= 500 else text[:500] + "..."
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in text)
