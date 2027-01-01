"""Shared by the acceptance scripts: run the real `nobreaks` command against the fake Appium server."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from fake_appium import serve

PACKS = Path(__file__).parent / "packs"
failures: list[str] = []


def expect(ok: bool, what: str, detail: object = "") -> None:
    print(("ok    " if ok else "FAIL  ") + what + ("" if ok else f"  {detail}"))
    if not ok:
        failures.append(what)


def finish() -> None:
    print(f"{len(failures)} failed" if failures else "all passed")
    sys.exit(bool(failures))


def nobreaks(*args: str, timeout: float = 90, env: dict | None = None) -> subprocess.CompletedProcess:
    with tempfile.TemporaryDirectory() as home:
        try:
            return subprocess.run(
                ["nobreaks", *args], capture_output=True, text=True, timeout=timeout,
                env={**os.environ, "NOBREAKS_HOME": home, **(env or {})},
            )  # fmt: skip
        except subprocess.TimeoutExpired:
            return subprocess.CompletedProcess(args, 124, "", f"no answer after {timeout}s")


@contextmanager
def pack(name: str):
    """A private copy of a test pack, to break in any way."""
    with tempfile.TemporaryDirectory() as d:
        yield Path(shutil.copytree(PACKS / name, Path(d) / name))


def edit(path: Path, change) -> None:
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data))


def play(pack_dir: Path, levels: int, game: str = "go", other_app_at: int = 0, lock_at: int = 0, **kw):
    """Run the pack. Returns (exit code, the JSON summary or {}, what the game says happened)."""
    server = serve(0, game, other_app_at, lock_at)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    try:
        r = nobreaks("run", str(pack_dir), "--set", f"levels={levels}", "--appium", url, "--json", **kw)
        with urllib.request.urlopen(url + "/judge") as f:
            judge = json.load(f)["value"]
    finally:
        server.shutdown()
        server.server_close()
    try:
        summary = json.loads(r.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        summary = {}
    if not isinstance(summary, dict) or not summary:
        summary = {}
        print("      no JSON summary; stderr:", r.stderr.strip()[-400:])
    return r.returncode, summary, judge
