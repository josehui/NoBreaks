"""Ask pack code for moves, in a Deno process that can do nothing else. Why each layer is there: work/contracts/M1-03.md."""

import json
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Annotated

from deno import find_deno_bin
from pydantic import Field, ValidationError, model_validator

from nobreaks.pack import Pack, Part
from nobreaks.png import MAX_SIDE

SCRIPT = Path(__file__).with_name("sandbox.js")
FLAGS = (
    "--no-prompt", "--deny-import", "--no-remote", "--no-npm", "--no-config", "--no-lock",
    "--v8-flags=--max-old-space-size=256",
)  # fmt: skip
# Without a place for its files, Deno cannot keep localStorage or a web cache, which need no permission.
ENVIRONMENT = {"DENO_DIR": "/dev/null/none", "DENO_NO_UPDATE_CHECK": "1", "NO_COLOR": "1"}
SECONDS = 10  # for one answer
MEMORY = 1 << 30  # Deno does not start with much less
OUTPUT = 1 << 16
PROCESSOR = 20  # seconds; ends the process also when nobody is left to stop it


class SandboxError(Exception):
    """Pack code cannot run here, or gave no valid answer. The text says why."""


Number = Annotated[float, Field(ge=0, lt=MAX_SIDE, allow_inf_nan=False)]


class Move(Part):
    tap: tuple[Number, Number] = None
    swipe: tuple[Number, Number, Number, Number] = None

    @model_validator(mode="after")
    def _one(self):
        self.only_one_of("tap", "swipe")
        return self


class Answer(Part):
    moves: Annotated[list[Move], Field(max_length=50)] = None
    error: str = None

    @model_validator(mode="after")
    def _one(self):
        self.only_one_of("moves", "error")
        return self


def check() -> None:
    """Can pack code run on this computer?"""
    if sys.platform != "linux":
        raise SandboxError("pack code can only run on Linux for now: its memory cannot be limited here")
    try:
        find_deno_bin()
    except FileNotFoundError:
        raise SandboxError("pack code needs Deno, which is missing; install nobreaks again") from None


def ask(pack: Pack, width: int, height: int, pixels: bytes) -> list[tuple[str, list[int]]]:
    """The moves for this picture (RGBA), such as ("tap", [x, y]). All are inside it and allowed by the pack."""
    code = {name: pack.files[f"logic/{name}.ts"].decode() for name in ("read", "rules")}
    try:
        output = _run(json.dumps({**code, "width": width, "height": height}).encode() + b"\n" + pixels)
    except OSError as e:
        raise SandboxError(f"pack code cannot be started: {e.strerror or e}") from None
    try:
        answer = Answer.model_validate_json(output.rstrip(b"\n").rpartition(b"\n")[2])
    except ValidationError as e:
        problem = e.errors(include_url=False)[0]
        where = ".".join(map(str, problem["loc"]))
        raise SandboxError(f"pack code returned something other than valid moves: {where or 'answer'}: {problem['msg']}") from None
    if answer.error is not None:
        raise SandboxError(f"pack code failed: {answer.error}")
    moves = []
    for move in answer.moves:
        kind, numbers = ("tap", move.tap) if move.tap else ("swipe", move.swipe)
        if kind not in pack.info.actions:
            raise SandboxError(f"pack code wants to {kind}, which is not listed under actions in pack.json")
        if max(numbers[::2]) >= width or max(numbers[1::2]) >= height:
            raise SandboxError(f"pack code wants to {kind} at {list(numbers)}, outside its region of {width}x{height}")
        moves.append((kind, [int(n) for n in numbers]))
    return moves


def _run(given: bytes) -> bytes:
    import resource  # does not exist on Windows

    limits = {
        resource.RLIMIT_DATA: MEMORY,
        resource.RLIMIT_FSIZE: OUTPUT,
        resource.RLIMIT_CPU: PROCESSOR,
        resource.RLIMIT_CORE: 1,  # no memory dump; 0 would still send one, with the picture in it, to a crash collector
    }
    command = [find_deno_bin(), "run", *FLAGS, str(SCRIPT)]
    with (
        tempfile.TemporaryFile() as output,  # not a pipe: a flood would fill our own memory
        subprocess.Popen(command, stdin=subprocess.PIPE, stdout=output, stderr=subprocess.DEVNULL, env=ENVIRONMENT, cwd="/") as process,
    ):
        try:
            for limit, value in limits.items():
                resource.prlimit(process.pid, limit, (value, value))
            process.communicate(given, timeout=SECONDS)  # only now does it get the code
        except subprocess.TimeoutExpired:
            raise SandboxError(f"pack code gave no answer within {SECONDS} s") from None
        finally:
            process.kill()
            process.wait()  # after Ctrl-C, Popen itself does not
        if process.returncode == -signal.SIGXFSZ:
            raise SandboxError("pack code printed too much")
        if process.returncode:
            raise SandboxError("pack code ended without an answer: it used too much memory, crashed or waits for nothing")
        output.seek(0)
        return output.read()
