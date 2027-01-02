"""Pack code in the real Deno. An attack only proves something if it works without the protection, so each one is also run open."""

import os
import resource
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from nobreaks import sandbox
from nobreaks.sandbox import SandboxError

READ = "export const read = (p: unknown) => p;"


def ask(body, top="", read=READ, actions=("tap", "swipe"), size=(4, 3), pixels=None):
    rules = f"{top}\nexport async function nextMove(s: any): Promise<any> {{ {body} }}"
    pack = SimpleNamespace(files={"logic/read.ts": read.encode(), "logic/rules.ts": rules.encode()}, info=SimpleNamespace(actions=actions))
    return sandbox.ask(pack, *size, bytes(size[0] * size[1] * 4) if pixels is None else pixels)


def failure(*args, **kw) -> str:
    with pytest.raises(SandboxError) as e:
        ask(*args, **kw)
    return str(e.value)


@pytest.fixture
def unlocked(tmp_path, monkeypatch):
    """The same script without the lines that take Deno, Worker and the graphics card away: only the permissions are left."""

    def unlock():
        script = sandbox.SCRIPT.read_text()
        start, end = script.index("for (const name of"), script.index("let answer;")
        (tmp_path / "unlocked.js").write_text(script[:start] + script[end:])
        monkeypatch.setattr(sandbox, "SCRIPT", tmp_path / "unlocked.js")

    return unlock


@pytest.fixture
def children(monkeypatch):
    """What the kernel says about each process, when it has its limits and before it gets the code."""
    seen, communicate = {}, subprocess.Popen.communicate

    def spy(process, *args, **kw):
        proc = Path(f"/proc/{process.pid}")
        until = time.monotonic() + 5
        # Popen returns while the kernel is still starting the program; until that is done, the environment reads as empty.
        while not (environment := (proc / "environ").read_bytes()) and time.monotonic() < until:
            time.sleep(0.001)
        files = {}
        for file in (proc / "fd").iterdir():
            try:
                files[file.name] = os.readlink(file)
            except FileNotFoundError:
                pass  # Deno is running and closed it meanwhile
        seen[process.pid] = SimpleNamespace(environment=environment, files=files, limits=(proc / "limits").read_text())
        return communicate(process, *args, **kw)

    monkeypatch.setattr(subprocess.Popen, "communicate", spy)
    yield seen
    assert seen and not [pid for pid in seen if Path(f"/proc/{pid}").exists()], "a process is left"


@pytest.fixture
def traps(tmp_path, monkeypatch):
    """A secret file, a secret in the environment, a mark that must not appear, and a server that must not be asked."""
    visits = []

    class Trap(BaseHTTPRequestHandler):
        def do_GET(self):
            visits.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.end_headers()

        log_message = lambda *_: None  # noqa: E731

    (tmp_path / "secret.json").write_text('"hunter2"')
    monkeypatch.setenv("NB_SECRET", "hunter2")
    with HTTPServer(("127.0.0.1", 0), Trap) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield SimpleNamespace(
            secret=tmp_path / "secret.json", mark=tmp_path / "mark", url=f"http://127.0.0.1:{server.server_port}/x.js", visits=visits
        )
        server.shutdown()


# what -> (at the top of the file, in the function). Each throws what it got.
ATTACKS = {
    "Deno reads": ("", "throw Deno.readTextFileSync('{secret}')"),
    "Deno writes": ("", "Deno.writeTextFileSync('{mark}', 'x')"),
    "Deno starts": ("", "new Deno.Command('/usr/bin/touch', {{ args: ['{mark}'] }}).outputSync()"),
    "Deno environment": ("", "throw Deno.env.get('NB_SECRET')"),
    "node reads": ("", "throw (await import('node:fs')).readFileSync('{secret}', 'utf8')"),
    "node writes": ("", "(await import('node:fs')).writeFileSync('{mark}', 'x')"),
    "node starts": ("", "(await import('node:child_process')).spawnSync('/usr/bin/touch', ['{mark}'])"),
    "node environment": ("", "throw (await import('node:process')).env.NB_SECRET"),
    "node network": ("", "const h = await import('node:http'); await new Promise((r, j) => h.get('{url}', r).on('error', j))"),
    "fetch": ("", "await fetch('{url}')"),
    "computed import": ("", "await import('{url}' + '?')"),
    "static import": ("import '{url}';", ""),
    "static import of a file": ("import got from 'file://{secret}' with {{ type: 'json' }};", "throw got"),
}


@pytest.mark.parametrize("attack", ATTACKS)
def test_code_cannot_get_out(attack, traps, tmp_path, monkeypatch, unlocked):
    top, body = (part.format(**vars(traps)) for part in ATTACKS[attack])

    def got_out(error):
        return "hunter2" in error or traps.mark.exists() or bool(traps.visits)

    error = failure(body, top)
    assert ("Requires" in error or "properties of undefined" in error) and not got_out(error)  # no permission, or no Deno
    if top:
        error = failure("", read=f"{top}\n{READ}")
        assert "Requires" in error and not got_out(error)

    unlocked()  # the permissions alone hold as well
    error = failure(body, top)
    assert "Requires" in error and not got_out(error)

    monkeypatch.setattr(sandbox, "FLAGS", ("--allow-all", "--no-config", "--no-lock"))
    monkeypatch.setattr(sandbox, "ENVIRONMENT", {"DENO_DIR": str(tmp_path / "deno"), "NB_SECRET": "hunter2"})
    monkeypatch.setattr(sandbox, "OUTPUT", resource.RLIM_INFINITY)  # Deno keeps its cache in files
    assert got_out(failure(body, top)), "this attack never works, so it proves nothing"


@pytest.mark.parametrize(
    "address, why",
    [("https://esm.sh/x", "--no-remote"), ("https://deno.land/x", "--no-remote"), ("npm:chalk", "--no-npm"), ("jsr:@std/path", "JSR")],
)
def test_no_code_from_the_places_deno_trusts(address, why):
    assert why in failure("", f"import '{address}';")
    assert why in failure(f"await import('{address}')")


def test_nothing_is_stored(tmp_path, monkeypatch):
    keep = {
        "localStorage": "localStorage.setItem('a', 'b'); return []",
        "cache": "await (await caches.open('x')).put('http://a/', new Response('b')); return []",
    }
    assert "Not a directory" in failure(keep["localStorage"])
    assert "cache storage" in failure(keep["cache"])
    monkeypatch.setattr(sandbox, "ENVIRONMENT", {"DENO_DIR": str(tmp_path / "deno")})
    monkeypatch.setattr(sandbox, "OUTPUT", resource.RLIM_INFINITY)
    assert [ask(body) for body in keep.values()] == [[], []]


def test_the_process_gets_nothing_of_ours(monkeypatch, children, tmp_path):
    monkeypatch.setenv("NB_SECRET", "hunter2")
    with open(tmp_path / "ours", "w") as ours:
        os.set_inheritable(ours.fileno(), True)  # the child would get it, if it were not closed on purpose
        assert ask("return []") == []
    (child,) = children.values()
    assert set(child.environment.decode().strip("\0").split("\0")) == {f"{k}={v}" for k, v in sandbox.ENVIRONMENT.items()}
    assert child.files["0"].startswith("pipe:") and child.files["1"].endswith("(deleted)") and child.files["2"] == "/dev/null"
    assert str(tmp_path / "ours") not in child.files.values()


def test_the_limits_are_set_before_the_code_is_sent(children):
    assert ask("return []") == []
    (child,) = children.values()
    limits = {line[:26].strip(): line[26:].split()[:2] for line in child.limits.splitlines()}
    for name, value in {
        "Max data size": sandbox.MEMORY,
        "Max file size": sandbox.OUTPUT,
        "Max cpu time": sandbox.PROCESSOR,
        "Max core file size": 1,  # not 0, see work/contracts/M1-03.md
    }.items():
        assert limits[name] == [str(value)] * 2, name


WORKER = "const at = URL.createObjectURL(new Blob(['postMessage(typeof Deno)'])); const w = new Worker(at, { type: 'module' });"
WORKER += "throw await new Promise((r) => { w.onmessage = (e) => r('worker has ' + e.data); });"
NODE_WORKER = """
  let last: any;
  addEventListener('unhandledrejection', (e) => e.preventDefault());
  for (let i = 0; i < 3; i++) {
    try {
      const t = await import('node:worker_threads');
      const w = new t.Worker("require('node:worker_threads').parentPort.postMessage(typeof Deno)", { eval: true });
      last = await new Promise((r, j) => { w.on('message', (m: any) => r('worker has ' + m)); w.on('error', j); });
      break;
    } catch (e) { last ??= e; }
  }
  throw last;"""


def test_no_workers(monkeypatch, unlocked):
    monkeypatch.setattr(sandbox, "MEMORY", 4 << 30)  # at the normal limit a worker only fails for lack of memory
    assert "Worker is not a constructor" in failure(WORKER)
    assert "reading 'build'" in failure(NODE_WORKER)
    assert "Cannot assign to read only property 'Deno'" in failure("(globalThis as any).Deno = {};" + NODE_WORKER)
    assert "Cannot redefine property: Deno" in failure("Object.defineProperty(globalThis, 'Deno', { value: {} });" + NODE_WORKER)
    assert "Cannot delete property 'Deno'" in failure("delete (globalThis as any).Deno;" + NODE_WORKER)
    assert ask("return typeof Deno + typeof (navigator as any).gpu === 'undefinedundefined' ? [] : 1") == []
    unlocked()
    assert "worker has object" in failure(WORKER)
    assert "worker has object" in failure(NODE_WORKER)


@pytest.mark.parametrize(
    "body, why",
    [
        ("while (true) {}", "within 2 s"),
        ("setInterval(() => {}, 100); await new Promise(() => {})", "within 2 s"),
        ("await new Promise(() => {})", "without an answer"),
        ("const a = []; while (true) a.push(new Uint8Array(1e7).fill(1))", "allocation failed"),
        ("while (true) console.log('x'.repeat(1e5))", "printed too much"),
        ("(globalThis as any).process.exit(0)", "pack code"),
    ],
)
def test_limits(body, why, monkeypatch, children):
    if "within" in why:
        monkeypatch.setattr(sandbox, "SECONDS", 2)
    assert why in failure(body)


def test_endless_code_ends_by_itself_when_nobody_stops_it(monkeypatch, children):
    monkeypatch.setattr(sandbox, "PROCESSOR", 1)
    assert "without an answer" in failure("while (true) {}")


def test_moves():
    assert ask("return [{ tap: [3.9, 0] }, { swipe: [0, 1, 2, 2.5] }]") == [("tap", [3, 0]), ("swipe", [0, 1, 2, 2])]
    assert ask("console.log('hello'); return []") == []
    assert len(ask("return Array(50).fill({ tap: [0, 0] })")) == 50


@pytest.mark.parametrize(
    "answer, why",
    [
        ("undefined", "moves, error"),
        ("null", "valid array"),
        ("{ tap: [1, 1] }", "valid array"),
        ("Array(51).fill({ tap: [0, 0] })", "at most 50"),
        ("[{}]", "exactly one of"),
        ("[{ tap: [1, 1], swipe: [1, 1, 2, 2] }]", "exactly one of"),
        ("[{ tap: [1, 1], hold: 1 }]", "Extra inputs"),
        ("[{ tap: [1] }]", "moves.0.tap.1"),
        ("[{ tap: ['1', 1] }]", "valid number"),
        ("[{ tap: [NaN, 1] }]", "valid number"),
        ("[{ tap: [-0.5, 1] }]", "greater than or equal"),
        ("[{ tap: [4, 1] }]", "outside its region"),
        ("[{ tap: [1, 3] }]", "outside its region"),
        ("[{ tap: [1, 1] }, { swipe: [1, 1, 4, 1] }]", "outside its region"),
    ],
)
def test_bad_moves(answer, why):
    assert why in failure(f"return {answer}")


def test_an_action_the_pack_did_not_declare():
    assert "not listed under actions" in failure("return [{ swipe: [1, 1, 2, 2] }]", actions=("tap",))


def test_broken_code_says_what_is_wrong():
    assert "SyntaxError" in failure("return [")
    assert "read is not a function" in failure("return []", read="export const a = 1;")


def test_the_picture():
    """Exactly the pixels, and no way from them to the rest of the input."""
    pixels = bytes(range(48))
    check = "return s.width === 4 && s.height === 3 && s.data.buffer.byteLength === 48 && s.data.every((v: number, i: number) => v === i) ? [] : 1"
    assert ask(check, pixels=pixels) == []


def test_refused_where_it_cannot_run(monkeypatch):
    sandbox.check()
    monkeypatch.setattr(sandbox.sys, "platform", "darwin")
    with pytest.raises(SandboxError, match="only run on Linux"):
        sandbox.check()
