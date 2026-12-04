from __future__ import annotations
import argparse, hashlib, json, pathlib, subprocess, time
from datetime import datetime, timezone
p = argparse.ArgumentParser()
p.add_argument("label")
p.add_argument("mode", choices=("offline", "loopback"))
p.add_argument("suites", nargs="+")
a = p.parse_args()
root = pathlib.Path("/workspace/scratch/fc3f3d8214b3/transport-canonical-20261204/checkout")
out = root.parent / "evidence"
out.mkdir(parents=True, exist_ok=True)
python = "/workspace/scratch/fc3f3d8214b3/transport-canonical-20261204/venv/bin/python"
def stamp():
    return datetime.now(timezone.utc).isoformat()
def identity():
    rows = []
    for item in subprocess.check_output(["git", "ls-tree", "-r", "-z", "HEAD"], cwd=root).split(b"\0"):
        if not item:
            continue
        meta, name = item.split(b"\t", 1)
        mode, kind, expected = meta.decode().split()
        name = name.decode()
        if not name.startswith(("carr-library/src/", "carr-library/bootstrap/", "carr-library/packaging/")):
            continue
        data = (root / name).read_bytes()
        blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
        rows.append({"path": name, "git_blob": blob, "head_blob": expected, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "mode": mode})
    return rows
before = identity()
(out / (a.label + "-before.json")).write_text(json.dumps(before, indent=2) + "\n", encoding="utf-8")
cmd = [python, "scripts/ci_check.py"]
if a.mode == "loopback":
    cmd += ["--allow-loopback"]
cmd += ["--jobs", "1", *a.suites]
started, tick = stamp(), time.monotonic()
log = out / (a.label + ".log")
with log.open("wb") as stream:
    result = subprocess.run(cmd, cwd=root / "carr-library", stdout=stream, stderr=subprocess.STDOUT)
elapsed = time.monotonic() - tick
after = identity()
(out / (a.label + "-after.json")).write_text(json.dumps(after, indent=2) + "\n", encoding="utf-8")
if before != after:
    raise RuntimeError("Runtime inputs changed during actual execution")
data = log.read_bytes()
record = {"label": a.label, "source_head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(), "argv": cmd, "network": a.mode, "started_utc": started, "finished_utc": stamp(), "elapsed_seconds": elapsed, "exit_code": result.returncode, "runtime_inputs": len(before), "runtime_before_after_equal": True, "runtime_differences_from_HEAD": [r["path"] for r in before if r["git_blob"] != r["head_blob"]], "log": log.name, "log_bytes": len(data), "log_sha256": hashlib.sha256(data).hexdigest(), "counts_from_partial_output": False}
(out / (a.label + "-execution.json")).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
print(json.dumps(record))
raise SystemExit(result.returncode)
