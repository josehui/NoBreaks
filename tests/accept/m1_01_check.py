"""M1-01: `nobreaks check <pack>` accepts good packs and names the problem in bad ones."""

from helpers import edit, expect, finish, nobreaks, pack

for name in ("go", "tiles"):
    with pack(name) as p:
        r = nobreaks("check", str(p))
        expect(r.returncode == 0, f"good pack '{name}' is accepted", r.stdout + r.stderr)

PACK, FLOW = "pack.json", "flow.json"
BAD = {  # what is wrong: (the file the message must name, how to break it)
    "a command as an action": (FLOW, lambda d: d["screens"]["home"].update(do={"command": "id"})),
    "a shell action": (FLOW, lambda d: d["screens"]["home"].update(do={"shell": "id"})),
    "a field that does not exist": (FLOW, lambda d: d["screens"]["home"].update(surprise=1)),
    "next names no screen": (FLOW, lambda d: d["screens"]["home"].update(next=["nowhere"])),
    "a task starts at no screen": (FLOW, lambda d: d["tasks"]["play"].update(start="nowhere")),
    "an image that is missing": (FLOW, lambda d: d["screens"]["home"]["when"].update(image="missing.png")),
    "an image outside the pack": (FLOW, lambda d: d["screens"]["home"]["when"].update(image="../../secret.png")),
    "a region off the screen": (FLOW, lambda d: d["screens"]["home"]["when"].update(region=[700, 0, 400, 100])),
    "a broken text pattern": (FLOW, lambda d: d["screens"]["home"].update(when={"text": "(", "region": [0, 0, 99, 99]})),
    "an unknown setting": (FLOW, lambda d: d["tasks"]["play"].update(done={"count_reaches": "$nothing"})),
    "an action that was not declared": (FLOW, lambda d: d["screens"]["home"].update(do={"back": True})),
    "logic without any code": (FLOW, lambda d: d["screens"]["home"].update(do={"logic": {"region": [0, 0, 99, 99]}})),
    "the app store as its app": (PACK, lambda d: d["apps"][0].update(package="com.android.vending")),
    "phone settings as its app": (PACK, lambda d: d["apps"][0].update(package="com.android.settings")),
    "no app at all": (PACK, lambda d: d.update(apps=[])),
    "a newer format": (PACK, lambda d: d.update(format=999)),
    "a default outside its limits": (PACK, lambda d: d["settings"]["levels"].update(default=5000)),
}
for what, (file, change) in BAD.items():
    with pack("go") as p:
        edit(p / file, change)
        r = nobreaks("check", str(p))
        out = r.stdout + r.stderr
        expect(r.returncode == 1 and file in out and "Traceback" not in out, f"refused: {what}", out[-300:])

FILES = {
    "a program in the pack": lambda p: (p / "run.sh").write_text("id\n"),
    "a link to a file outside": lambda p: (p / "images" / "link.png").symlink_to("/etc/hostname"),
    "a picture that is not a picture": lambda p: (p / "images" / "go.png").write_text("hello"),
    "a file that is not JSON": lambda p: (p / FLOW).write_text("{"),
    "no flow": lambda p: (p / FLOW).unlink(),
}
for what, damage in FILES.items():
    with pack("go") as p:
        damage(p)
        r = nobreaks("check", str(p))
        out = r.stdout + r.stderr
        expect(r.returncode == 1 and "Traceback" not in out, f"refused: {what}", out[-300:])
finish()
