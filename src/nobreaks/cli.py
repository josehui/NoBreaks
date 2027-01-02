"""The `nobreaks` command."""

import argparse
import json
import os
import signal
import sys

from nobreaks.ai import AIError
from nobreaks.ai import check as check_ai
from nobreaks.home import home
from nobreaks.pack import PackError, load
from nobreaks.phone import PhoneError

MAX_LINES = 50


def main() -> None:
    parser = argparse.ArgumentParser(prog="nobreaks", description="Run repeated tasks in mobile apps on a real phone.")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="tell whether a pack is valid and harmless")
    check.add_argument("pack", help="the pack's folder")
    run = commands.add_parser("run", help="play a pack on the phone")
    run.add_argument("pack", help="the pack's folder")
    run.add_argument("task", nargs="?", help="may be left out if the pack has one task")
    run.add_argument("--set", action="append", default=[], type=_setting, metavar="NAME=VALUE", help="change a setting of the pack")
    record = commands.add_parser("record", help="keep what you do in an app on the phone, until Ctrl-C")
    record.add_argument("app", help="its package name, such as org.example.game")
    record.add_argument("--out", required=True, metavar="FOLDER", help="a new or empty folder")
    for command in (run, record):
        command.add_argument("--appium", default="http://127.0.0.1:4723", metavar="URL", help="default: %(default)s")
    run.add_argument("--json", action="store_true", help="end with one line of JSON: result, reason, count, ai_calls")
    commands.add_parser("ai-check", help="tell whether the AI endpoint in config.toml can be used")
    args = parser.parse_args()
    if args.command == "ai-check":
        sys.exit(_ai_check())
    if args.command == "check":
        sys.exit(_check(args.pack))
    sys.exit(_run(args) if args.command == "run" else _record(args))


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


def _run(args: argparse.Namespace) -> int:
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, _interrupt)
    summary = {"result": "stopped", "reason": "stopped by the user", "count": 0, "ai_calls": 0}
    try:
        pack = load(args.pack)
        from nobreaks.runner import run  # here, because `check` does not need OpenCV, which is slow to load

        summary = run(pack, args.task, dict(args.set), args.appium)
    except PackError as e:
        _print_problems(args.pack, e)
        summary["reason"] = "the pack is refused: " + ": ".join(e.problems[0])
    except KeyboardInterrupt:
        pass
    summary["reason"] = _shown(summary["reason"])
    print(json.dumps(summary) if args.json else "{result}: {reason} (count {count}, AI calls {ai_calls})".format(**summary))
    return 0 if summary["result"] == "done" else 1


def _record(args: argparse.Namespace) -> int:
    from nobreaks.record import STOPS, record

    for number in STOPS:
        if signal.getsignal(number) != signal.SIG_IGN:
            signal.signal(number, _interrupt)  # until the recording begins; then `record` ends it in order
    try:
        record(args.app, args.out, args.appium, _say)
    except (PhoneError, OSError) as e:
        _say(f"ERROR {_shown(str(e))}", sys.stderr)
        return 1
    except KeyboardInterrupt:
        _say("stopped before the recording began", sys.stderr)
        return 1
    return 0

def _say(text: str, file=None) -> None:
    """Print, also when the terminal window is gone: that must not stop a recording from being written."""
    file = file or sys.stdout
    try:
        print(text, file=file, flush=True)
    except OSError:
        # The text stays in the buffer. Python tries it once more when it exits, and would then end with code 120.
        os.dup2(os.open(os.devnull, os.O_WRONLY), file.fileno())

def _interrupt(*_) -> None:
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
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
