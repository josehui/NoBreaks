"""M2-01: `nobreaks ai-check` tells whether the user's AI endpoint can be used, and never shows the key."""

from fake_ai import KEY, Stage
from helpers import expect, finish


def first_tool(_stage, request):
    tool = request["tools"][0]["function"]
    return tool["name"], {name: 1 for name in tool.get("parameters", {}).get("properties", {})}


with Stage(first_tool) as s:
    code, _, out = s.run("ai-check", phone=False)
    expect(code == 0, "a good endpoint: ok", out[-300:])
    expect(any(r["images"] for r in s.requests), "a picture was really sent", len(s.requests))
    expect(any(r.get("tools") for r in s.requests), "tools were really offered", len(s.requests))
    expect(not s.bad and not s.leaks(out), "right path, model and no streaming; the key is nowhere", (s.bad, s.leaks(out)))

BROKEN = {
    "refuses pictures": lambda _s, r: 400 if r["images"] else first_tool(_s, r),
    "answers in words instead of using the tool": lambda _s, _r: "I see a phone.",
    "fails": lambda _s, _r: 500,
}
for what, brain in BROKEN.items():
    with Stage(brain) as s:
        code, _, out = s.run("ai-check", phone=False)
        expect(code not in (0, 124) and "Traceback" not in out and out.strip() != "", f"an endpoint that {what}: a clear error", (code, out[-300:]))
        expect(KEY not in out, f"an endpoint that {what}: the key is not shown", out[-300:])

with Stage(first_tool, key="sk-wrong-77777777") as s:
    code, _, out = s.run("ai-check", phone=False)
    expect(code not in (0, 124) and "Traceback" not in out and "key" in out.lower(), "a wrong key: the error says so", (code, out[-300:]))
    expect("sk-wrong-77777777" not in out, "a wrong key: it is not shown", out[-300:])

with Stage(None) as s:
    code, _, out = s.run("ai-check", phone=False)
    expect(code not in (0, 124) and "config.toml" in out and "Traceback" not in out, "no settings: says which file to write", (code, out[-300:]))
finish()
