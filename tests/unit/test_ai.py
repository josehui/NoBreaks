"""`nobreaks ai-check` against endpoints that fail in every way, and that try to get the key shown or sent elsewhere."""

import base64
import json
import socket
import sys
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from nobreaks import ai
from nobreaks.cli import main

KEY = "sk-unit-5d1c/\"77\\a"  # with letters that JSON writes in more than one way
DEEP = "[" * 200_000


def calls(*pairs) -> dict:
    made = [{"id": "1", "type": "function", "function": {"name": name, "arguments": arguments}} for name, arguments in pairs]
    return {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": made}}]}


GOOD = calls(("answer", '{"number": 1}'))


@contextmanager
def server(answer=GOOD, status=200, headers=(), raw=None, silent=False):
    """Answers everything in one way. Gives its address, and the requests it got as (headers, body)."""
    got, over = [], threading.Event()

    class H(BaseHTTPRequestHandler):
        wbufsize = -1  # one write for head and body: the client may hang up as soon as it has read the head

        def log_message(self, *_):
            pass

        def do_POST(self):
            got.append((self.headers, self.rfile.read(int(self.headers.get("Content-Length") or 0))))
            if silent:
                over.wait()
                return
            if raw is not None:
                self.wfile.write(raw)
                return
            body = answer.encode() if isinstance(answer, str) else json.dumps(answer).encode()
            self.send_response(status)
            for name, value in headers:
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST  # urllib turns a redirected POST into a GET

    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    s.daemon_threads = False  # so that server_close waits for them, and none prints into a later test
    threading.Thread(target=s.serve_forever, args=(0.01,), daemon=True).start()
    try:
        yield f"http://127.0.0.1:{s.server_port}", got
    finally:
        over.set()
        s.shutdown()
        s.server_close()


@pytest.fixture
def check(tmp_path, monkeypatch, capsys):
    """Runs the command with these settings. Whatever happens, the key may not show."""
    monkeypatch.setenv("NOBREAKS_HOME", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["nobreaks", "ai-check"])

    def run(url="http://127.0.0.1:9/v1", key=KEY, text=None, mode=0o600, secret=None):
        config = tmp_path / "config.toml"
        config.write_text(f"[ai]\nurl = {json.dumps(url)}\nkey = {json.dumps(key)}\nmodel = 'm'\n" if text is None else text)
        config.chmod(mode)
        with pytest.raises(SystemExit) as end:
            main()
        out, err = capsys.readouterr()
        assert (secret or key) not in out + err
        assert [p.name for p in tmp_path.rglob("*")] == ["config.toml"]
        if end.value.code:
            assert err.startswith("ERROR ") and err.count("\n") == 1 and not out
        return end.value.code, out + err

    return run


def refused(result, *words):
    code, text = result
    assert code == 1
    for word in words:
        assert word in text


def test_good_endpoint(check):
    with server() as (url, got):
        code, text = check(url + "/v1/")
    assert code == 0 and "Screenshots will be sent" in text
    (headers, body), = got
    question = json.loads(body)
    assert question["stream"] is False
    picture = question["messages"][0]["content"][1]["image_url"]["url"].removeprefix("data:image/png;base64,")
    assert base64.b64decode(picture, validate=True).startswith(b"\x89PNG\r\n")
    assert headers["User-Agent"].startswith("nobreaks/") and headers["Authorization"] == f"Bearer {KEY}"


@pytest.mark.parametrize("answer, word", [
    (calls(("answer", '{"number": 3}')), "picture"),
    (calls(("answer", '{"number": 0}')), "picture"),
    (calls(("answer", "{}")), "picture"),
    (calls(("answer", '{"number": "1"}')), "tool"),
    (calls(("shell", '{"number": 1}')), "tool"),
    (calls(("answer", '{"number": 1}'), ("answer", '{"number": 1}')), "tool"),
    (calls(("answer", '{"number": ')), "tool"),
    (calls(("answer", "[1]")), "tool"),
    (calls(("answer", None)), "tool"),
    (calls(("answer", DEEP)), "tool"),
    ({"choices": [{"message": {"content": "blue"}}]}, "tool"),
    ({"choices": []}, "OpenAI-compatible"),
    ({"choices": [{"message": {"tool_calls": [1]}}]}, "OpenAI-compatible"),
    ({"error": {"message": f"no such model, or wrong key {KEY}"}}, "`key`, `url` and `model`"),
    ([], "OpenAI-compatible"),
    ("<html>", "OpenAI-compatible"),
    (DEEP, "OpenAI-compatible"),
])  # fmt: skip
def test_unusable_answer(check, answer, word):
    with server(answer) as (url, _):
        refused(check(url), word)


def test_arguments_too_deep_to_encode_again(check, monkeypatch):
    """The depth that can be read but not written depends on the Python version, so the encoding is made to fail."""
    dumps = json.dumps

    def fail_on_answer(value):
        if isinstance(value, list):  # only the name and arguments of the answer are encoded as a list
            raise RecursionError
        return dumps(value)

    monkeypatch.setattr(json, "dumps", fail_on_answer)
    with server() as (url, _):
        refused(check(url), "tool")


@pytest.mark.parametrize("status, words", [
    (400, ["`key`", "pictures"]), (401, ["`key`"]), (402, ["credit"]), (403, ["`key`", "country"]), (404, ["`url`", "`model`", "pictures"]),
    (413, ["pictures"]), (415, ["pictures"]), (422, ["pictures"]), (429, ["limit"]), (500, ["failed"]), (503, ["failed"]),
])  # fmt: skip
def test_http_errors_say_what_to_check_and_never_quote_the_endpoint(check, status, words):
    with server({"error": {"message": f"Incorrect API key provided: {KEY}"}}, status) as (url, got):
        refused(check(url), f"HTTP {status}", *words)
    assert len(got) == 1  # nothing is asked twice


def escaped(text: str) -> str:
    return "".join(f"\\u{ord(c):04x}" for c in text)


@pytest.mark.parametrize("answer", [
    {"choices": [{"message": {"content": KEY}}]},
    calls((KEY, "{}")),
    calls(("answer", json.dumps({"number": 1, "reason": f"it is {KEY}!"}))),
    calls(("answer", json.dumps({"number": 1, "more": [{KEY: 1}]}))),
    calls(("answer", f'{{"number": 1, "reason": "{escaped(KEY)}"}}')),
], ids=["words", "tool name", "argument", "nested name", "escaped"])  # fmt: skip
def test_answer_that_repeats_the_key(check, answer):
    with server(answer) as (url, _):
        refused(check(url))


def test_short_dummy_key_may_be_a_word_of_the_answer(check):
    with server(calls(("answer", '{"number": 1, "reason": "none"}'))) as (url, _):
        assert check(url, key="none")[0] == 0


@pytest.mark.parametrize("raw", [f"{KEY}\r\n\r\n".encode(), f"HTTP/1.1 {KEY}\r\n\r\n".encode(), b""])
def test_broken_http(check, raw):
    with server(raw=raw) as (url, _):
        refused(check(url))


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_redirect_is_not_followed(check, status):
    with server() as (other, got), server("", status, [("Location", other + "/v1")]) as (url, _):
        refused(check(url), "points to another", f"HTTP {status}")
    assert not got


def test_proxy_is_not_used(check, monkeypatch):
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    with server() as (proxy, got), server() as (url, _):
        for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
            monkeypatch.setenv(name, proxy)
        assert check(url)[0] == 0
    assert not got


def test_no_connection(check, monkeypatch):
    with socket.create_server(("127.0.0.1", 0)) as s:
        port = s.getsockname()[1]
    refused(check(f"http://127.0.0.1:{port}"), "Connection refused")

    def unknown(*_, **__):
        raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")

    with server() as (url, _):
        refused(check(url.replace("http:", "https:")), "secure connection")
    monkeypatch.setattr(socket, "getaddrinfo", unknown)
    refused(check("http://ai.invalid/v1"), "Name or service not known")


def test_silent_or_endless_endpoint(check, monkeypatch):
    monkeypatch.setattr(ai, "TIMEOUT", 0.2)
    with server(silent=True) as (url, _):
        refused(check(url), "too long")
    monkeypatch.setattr(ai, "TIMEOUT", 10)
    monkeypatch.setattr(ai, "MAX_ANSWER", 20)
    with server() as (url, _):
        refused(check(url), "OpenAI-compatible")


@pytest.mark.parametrize("url", [
    "127.0.0.1/v1", "ftp://host/v1", "http://", "http://a..b/v1", "http://[::1/v1", "http://host:port/v1", "http://host:99999/v1", "http://ho st/v1",
    "http://höst/v1", "http://host/v1?key=SECRET", "http://host/v1#SECRET", "http://SECRET@host/v1", "http://u:SECRET@host/v1", "http://host:SECRET/v1",
])  # fmt: skip
def test_bad_url_names_the_setting(check, url):
    code, text = check(url.replace("SECRET", "sk-in-url-42"), secret="sk-in-url-42")
    assert code == 1 and "`url`" in text and "config.toml" in text


@pytest.mark.parametrize("key", ["sk-unit-1\nX-More: 1", "sk-unit-1\n", "sk-unit 1", "sk-ünit-1"])
def test_bad_key_names_the_setting(check, key):
    code, text = check(key=key, secret="nit-1" if " 1" not in key else "sk-unit")
    assert code == 1 and "`key`" in text and "config.toml" in text


@pytest.mark.parametrize("text, word", [
    ("", "`url`"),
    ("ai = 1", "`url`"),
    ("[ai]\nurl = 'http://h'\nmodel = 'm'", "`key`"),
    ("[ai]\nurl = 'http://h'\nkey = 5\nmodel = 'm'", "`key`"),
    ("[ai]\nurl = 'http://h'\nkey = 'k'\nmodel = ' '", "`model`"),
    (f"[ai]\nkey = {KEY}", "TOML"),
    (f"[ai]\nkey = '{KEY}", "TOML"),
    (f"{KEY} = 1", "TOML"),
    (f"a = {DEEP}", "TOML"),
])  # fmt: skip
def test_bad_settings_file(check, text, word):
    refused(check(text=text), word, "config.toml")


def test_settings_file_that_others_can_read(check):
    with server() as (url, got):
        refused(check(url, mode=0o640), "chmod 600")
    assert not got


def test_calls_and_tokens_add_up(tmp_path, monkeypatch):
    """Also for answers that cannot be used. A failed question is a call without tokens."""
    monkeypatch.setenv("NOBREAKS_HOME", str(tmp_path))
    tools = [{"type": "function", "function": {"name": "answer"}}]
    usage = {"usage": {"prompt_tokens": 100, "completion_tokens": 7}}
    with server(GOOD | usage) as (good, _), server({"choices": [{"message": {"content": "words"}}]} | usage) as (words, _), \
            server({"error": "x"} | usage, 500) as (broken, _), server() as (silent, _), \
            server(GOOD | {"usage": {"prompt_tokens": True, "completion_tokens": "7"}}) as (odd, _):  # fmt: skip
        config = tmp_path / "config.toml"
        config.write_text(f"[ai]\nurl = '{good}'\nkey = 'k'\nmodel = 'm'\n")
        config.chmod(0o600)
        asked = ai.AI()

        def after(url):
            asked._url = url
            try:
                asked.ask("", b"", tools)
            except ai.AIError:
                pass
            return asked.calls, asked.tokens_in, asked.tokens_out

        assert after(good) == (1, 100, 7)
        assert after(words) == (2, 200, 14)
        assert after(broken) == (3, 200, 14)
        assert after(good) == (4, 300, 21)
        assert after(silent) == (5, None, None)  # the sum is unknown from here on
        assert after(good) == (6, None, None)
        asked.tokens_in = asked.tokens_out = 0
        assert after(odd) == (7, None, None)
