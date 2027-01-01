"""Run the acceptance scripts of every finished task again, so that later work cannot break them."""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
tasks = [t for f in [ROOT / "work/graph.json", *ROOT.glob("work/archive/graph-*.json")] for t in json.loads(f.read_text())["tasks"]]
commands = sorted({c for t in tasks if t["status"] == "done" for c in t["verify"] if "tests/accept/" in c})


def run(cmd: str) -> bool:
    r = subprocess.run(["bash", "-c", cmd], cwd=ROOT, capture_output=True, text=True)
    if r.returncode:
        print(f"ERROR accept: {cmd}\n{r.stdout[-2000:]}{r.stderr[-1000:]}")
    return r.returncode == 0


with ThreadPoolExecutor(2) as pool:
    results = list(pool.map(run, commands))
print(f"accept: {sum(results)}/{len(results)} passed")
sys.exit(not all(results))
