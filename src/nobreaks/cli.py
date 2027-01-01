"""The `nobreaks` command."""

import argparse
import sys

from nobreaks.pack import PackError, load

MAX_LINES = 50


def main() -> None:
    parser = argparse.ArgumentParser(prog="nobreaks", description="Run repeated tasks in mobile apps on a real phone.")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="tell whether a pack is valid and harmless")
    check.add_argument("pack", help="the pack's folder")
    args = parser.parse_args()
    sys.exit(_check(args.pack))


def _check(folder: str) -> int:
    try:
        pack = load(folder)
    except PackError as e:
        for file, what in e.problems[:MAX_LINES]:
            print(f"ERROR {_shown(file)}: {_shown(what)}", file=sys.stderr)
        if len(e.problems) > MAX_LINES:
            print(f"ERROR {_shown(folder)}: {len(e.problems) - MAX_LINES} more problems", file=sys.stderr)
        return 1
    print(f"ok: {pack.info.id} {pack.info.version}")
    return 0


def _shown(text: str) -> str:
    """Names in a pack are chosen by its author: no line breaks, terminal codes or endless lines."""
    text = text if len(text) <= 500 else text[:500] + "..."
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in text)
