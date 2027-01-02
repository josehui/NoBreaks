"""The user's own AI endpoint: the only place that asks it. Rules: docs/design.md, `The AI`.

No error here quotes a setting or anything the endpoint sent: both can hold the key.
"""

import base64
import json
import os
import re
import shlex
import ssl
import tomllib
from http.client import HTTPException
from importlib.metadata import version
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from nobreaks.home import home

TIMEOUT = 120  # seconds of silence
MAX_ANSWER = 10_000_000  # bytes
SECRET = 8  # a shorter key is a dummy such as "none", which may well be a word in an answer
NOT_COMPATIBLE = "the answer is not from an OpenAI-compatible endpoint; check `url` in config.toml"
NOT_AS_ASKED = "the model did not use the tool as asked; choose a `model` that can use tools"
REPORTED = "the endpoint sent an error, not an OpenAI-compatible answer; check `key`, `url` and `model` in config.toml"


class AIError(Exception):
    """The AI cannot be asked, or gave no usable answer. The text never holds the key."""


class AI:
    """Reads config.toml once. Nothing is sent before `ask`."""

    def __init__(self):
        self._url, self._key, self._model = _settings()
        self._http = build_opener(ProxyHandler({}), _NoRedirects)  # a proxy must never see the screenshots

    def ask(self, text: str, picture: bytes, tools: list[dict]) -> tuple[str, dict]:
        """Ask once about a PNG. Returns the name of the one tool the AI chose, and its arguments, which are not checked."""
        image = {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(picture).decode()}}
        question = {
            "model": self._model,
            "messages": [{"role": "user", "content": [{"type": "text", "text": text}, image]}],
            "tools": tools,
            "stream": False,  # some endpoints stream when this is missing
        }
        name, arguments = _tool_call(self._send(question))
        if name not in [tool["function"]["name"] for tool in tools]:
            raise AIError(NOT_AS_ASKED)
        # Both sides are encoded in the same way, so a key that the endpoint wrote with escapes is found too.
        try:
            leak = len(self._key) >= SECRET and json.dumps(self._key)[1:-1] in json.dumps([name, arguments])
        except RecursionError:  # one level deeper than what could just be read
            raise AIError(NOT_AS_ASKED) from None
        if leak:
            raise AIError("the answer contains the key, so it is not used")
        return name, arguments

    def _send(self, question: dict) -> bytes:
        headers = {
            "Authorization": f"Bearer {self._key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"nobreaks/{version('nobreaks')}",  # some hosts block the one of urllib
        }
        request = Request(self._url + "/chat/completions", json.dumps(question).encode(), headers)
        try:
            # ponytail: the time limit is for each silence, not in total; add a deadline if an endpoint ever trickles.
            with self._http.open(request, timeout=TIMEOUT) as answer:
                body = answer.read(MAX_ANSWER + 1)
        except HTTPError as e:
            e.close()
            raise AIError(_refusal(e.code)) from None
        except OSError as e:
            raise AIError(f"no answer from the AI endpoint: {_reason(e)}") from None
        except (HTTPException, ValueError):
            raise AIError(NOT_COMPATIBLE) from None
        if len(body) > MAX_ANSWER:
            raise AIError(NOT_COMPATIBLE)
        return body


def check() -> None:
    """Does the endpoint take a picture, and answer with a tool call? Otherwise an AIError says what is wrong."""
    ai = AI()
    import cv2  # here, because a mistake in the settings is told without it, and it is slow to load
    import numpy as np

    picture = np.full((256, 256, 3), 255, np.uint8)
    picture[64:192, 64:192] = (255, 0, 0)  # blue: OpenCV puts it first
    number = {"type": "object", "properties": {"number": {"type": "integer"}}, "required": ["number"]}
    tool = {"name": "answer", "description": "Give the number of the colour of the square.", "parameters": number}
    _, arguments = ai.ask(
        "Which colour is the square in the picture? Call the tool `answer` with the number of the colour: "
        "7 red, 3 green, 5 yellow, 1 blue, 8 black, 2 orange, 6 purple, 4 brown. If you see no picture, the number is 0.",
        cv2.imencode(".png", picture)[1].tobytes(),
        [{"type": "function", "function": tool}],
    )
    if isinstance(arguments.get("number"), str):  # perhaps the right colour, but not what the tool takes
        raise AIError(NOT_AS_ASKED)
    if arguments.get("number") != 1:
        raise AIError("the model used the tool, but did not see what is in the picture; choose a `model` that takes pictures")


class _NoRedirects(HTTPRedirectHandler):
    """urllib would hand the key to wherever the endpoint points."""

    def http_error_302(self, *_):
        return None  # so it becomes an HTTPError

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def _settings() -> tuple[str, str, str]:
    path = home() / "config.toml"
    try:
        with open(path, "rb") as f:
            if os.fstat(f.fileno()).st_mode & 0o077:
                raise AIError(f"other users of this computer may read the key; run: chmod 600 {shlex.quote(str(path))}")
            ai = tomllib.load(f).get("ai")
    except FileNotFoundError:
        raise AIError(f"no AI endpoint is set up; write {path} with [ai] and its url, key and model") from None
    except OSError as e:
        raise AIError(f"cannot read {path}: {e.strerror}") from None
    except (ValueError, RecursionError):
        raise AIError(f"{path} is not valid TOML; each text needs quotes") from None
    values = []
    for name in ("url", "key", "model"):
        value = ai.get(name) if isinstance(ai, dict) else None
        if not isinstance(value, str) or not value.strip():
            raise AIError(f"{path} needs `{name}`, a text in quotes, under [ai]")
        values.append(value)
    url, key, model = values
    if not re.fullmatch("[!-~]+", key):
        raise AIError(f"`key` in {path} has a space, a line break or a letter that no key can have")
    if not _sound(url):
        raise AIError(f"`url` in {path} must look like https://example.com/v1, without a user name, `?` or `#`")
    return url.rstrip("/"), key, model


def _sound(url: str) -> bool:
    try:
        parts = urlsplit(url)
        (parts.hostname or "").encode("idna")
        parts.port  # noqa: B018  a ValueError if it is no port
    except ValueError:
        return False
    plain = re.fullmatch("[!-~]+", url) and not set("?#") & set(url) and "@" not in parts.netloc
    return bool(plain and parts.scheme in ("http", "https") and parts.hostname)


def _refusal(status: int) -> str:
    if status == 401:
        why = "the key was refused; check `key` in config.toml"
    elif status in (402, 429):
        why = "the credit or the limit of this key is used up"
    elif status in (400, 403, 404, 413, 415, 422):  # endpoints use these for different things
        why = "the question was refused; either `key`, `url` or `model` in config.toml is wrong, or the model takes no pictures or no tools"
        if status == 403:
            why += ", or the endpoint blocks this computer or country"
    elif 300 <= status < 400:
        why = "the address points to another one; write the final one as `url` in config.toml"
    else:
        why = "the AI endpoint failed"
    return f"{why} (HTTP {status})"


def _reason(e: OSError) -> str:
    if isinstance(e, URLError):
        e = e.reason
    if isinstance(e, ssl.SSLError):
        return "no secure connection; check `url` in config.toml, and the certificate of the endpoint"
    if isinstance(e, TimeoutError):
        return "it took too long"
    return getattr(e, "strerror", None) or "the connection was closed"


def _tool_call(body: bytes) -> tuple[str, dict]:
    try:
        answer = json.loads(body)
        if isinstance(answer, dict) and answer.get("error") and not answer.get("choices"):
            raise AIError(REPORTED)
        calls = answer["choices"][0]["message"].get("tool_calls") or []
        calls = [(call["function"]["name"], call["function"]["arguments"]) for call in calls]
    except (AttributeError, LookupError, TypeError, ValueError, RecursionError):
        raise AIError(NOT_COMPATIBLE) from None
    if len(calls) != 1:
        raise AIError(NOT_AS_ASKED)
    name, text = calls[0]
    try:
        arguments = json.loads(text)
    except (TypeError, ValueError, RecursionError):
        arguments = None
    if not isinstance(arguments, dict):
        raise AIError(NOT_AS_ASKED)
    return name, arguments
