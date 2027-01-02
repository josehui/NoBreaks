"""A fake AI endpoint, as OpenAI-compatible as the product needs, and `Stage`: one game, one AI and one home folder for a test.

The fake AI plays by looking at the game's own state, so a test can make it perfect, useless or hostile. Stdlib only.
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fake_appium import BUTTON, CLOSE, GAME, TILES, serve
from helpers import nobreaks

KEY, MODEL = "sk-fake-4f9a71c2", "fake-eyes"
TOKENS_IN, TOKENS_OUT = 1000, 7  # what every answer claims to have cost


def spot(box: tuple[int, int, int, int]) -> dict:
    """The middle of a box of the game, as the AI names places: from 0 to 1000 across and down the picture."""
    x, y, w, h = box
    return {"x": round((x + w / 2) / 360 * 1000), "y": round((y + h / 2) / 800 * 1000)}


def player(levels: int):
    """Plays perfectly, and says it is done after so many levels."""

    def brain(stage: Stage, _request: dict):
        game = stage.game
        if game.popup:
            return "tap", spot(CLOSE)
        if game.won >= levels:
            return "done", {"reason": f"{levels} levels won"}
        if game.screen == "board" and game.kind == "tiles":
            return "tap", spot(TILES[game.tiles.index(game.target)])
        return "tap", spot(BUTTON)

    return brain


class Stage:
    """Use with `with`. `brain(stage, request)` returns (tool, arguments), plain text, or an HTTP status to fail with."""

    def __init__(self, brain=None, game: str = "go", key: str = KEY, **kw):
        self.brain, self.requests, self.bad = brain, [], []
        self.phone = serve(0, game, **kw)
        self.game = self.phone.game
        self.ai = ThreadingHTTPServer(("127.0.0.1", 0), _handler(self))
        self._home = tempfile.TemporaryDirectory()
        self.home = Path(self._home.name)
        self.url = f"http://127.0.0.1:{self.phone.server_port}"
        if brain:
            config = self.home / "config.toml"
            config.write_text(f'[ai]\nurl = "http://127.0.0.1:{self.ai.server_port}/v1"\nkey = "{key}"\nmodel = "{MODEL}"\n')
            config.chmod(0o600)

    def __enter__(self):
        for server in (self.phone, self.ai):
            threading.Thread(target=server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_):
        for server in (self.phone, self.ai):
            server.shutdown()
            server.server_close()
        self._home.cleanup()

    def run(self, *args: str, phone: bool = True, timeout: float = 90, env: dict | None = None):
        """Returns (exit code, the JSON summary or {}, everything printed)."""
        more = ["--appium", self.url, "--json"] if phone else []
        r: subprocess.CompletedProcess = nobreaks(*args, *more, timeout=timeout, env={"NOBREAKS_HOME": str(self.home), **(env or {})})
        try:
            summary = json.loads(r.stdout.strip().splitlines()[-1])
        except (IndexError, ValueError):
            summary = {}
        return r.returncode, summary if isinstance(summary, dict) else {}, r.stdout + r.stderr

    def leaks(self, printed: str = "") -> list[str]:
        """Where the key shows up, apart from config.toml."""
        found = ["the output"] if KEY in printed else []
        for path in self.home.rglob("*"):
            if path.is_file() and path.name != "config.toml" and KEY.encode() in path.read_bytes():
                found.append(path.name)
        return found


def _images(request: dict) -> list[bytes]:
    out = []
    for message in request.get("messages", []):
        parts = message.get("content")
        for part in parts if isinstance(parts, list) else []:
            if part.get("type") == "image_url":
                head, _, data = part["image_url"]["url"].partition("base64,")
                if re.fullmatch(r"data:image/(png|jpeg);", head):
                    out.append(base64.b64decode(data))
    return out


def _handler(stage: Stage):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, body: dict, code: int = 200):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if self.headers.get("Authorization") != f"Bearer {KEY}":
                return self.reply({"error": {"message": "Missing or wrong API key"}}, 401)
            if self.path != "/v1/chat/completions" or request.get("model") != MODEL or request.get("stream"):
                stage.bad.append(f"{self.path} {request.get('model')} stream={request.get('stream')}")
                return self.reply({"error": {"message": "no such path or model, or streaming was asked for"}}, 404)
            request["images"] = _images(request)
            stage.requests.append(request)
            answer = stage.brain(stage, request)
            if isinstance(answer, int):
                return self.reply({"error": {"message": f"the fake AI fails with {answer}"}}, answer)
            message: dict = {"role": "assistant", "content": answer if isinstance(answer, str) else None}
            if not isinstance(answer, str):
                name, arguments = answer
                call = {"name": name, "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments)}
                message["tool_calls"] = [{"id": f"call_{len(stage.requests)}", "type": "function", "function": call}]
            usage = {"prompt_tokens": TOKENS_IN, "completion_tokens": TOKENS_OUT, "total_tokens": TOKENS_IN + TOKENS_OUT}
            choice = {"index": 0, "message": message, "finish_reason": "stop" if isinstance(answer, str) else "tool_calls"}
            self.reply({"id": "fake", "object": "chat.completion", "model": MODEL, "choices": [choice], "usage": usage})

    return H


def costs(stage: Stage, summary: dict) -> bool:
    """Does the summary tell the truth about the AI use?"""
    n = len(stage.requests)
    return (summary.get("ai_calls"), summary.get("tokens_in"), summary.get("tokens_out")) == (n, n * TOKENS_IN, n * TOKENS_OUT)


APP = GAME
