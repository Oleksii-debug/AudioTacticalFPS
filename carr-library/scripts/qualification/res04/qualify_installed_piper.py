"""Qualify the exact installed wheel through the existing public Piper scenario.

Run this script with the final wheel's installed Linux interpreter and -I -B:
    python -I -B -X utf8 qualify_installed_piper.py PRODUCT COMMIT WHEEL \\
        WHEEL_SHA256 MANIFEST FFMPEG NEW_OUTPUT

PRODUCT is the final product checkout's carr-library directory, not a separate
qualification-tools checkout. COMMIT and WHEEL_SHA256 must be the exact admitted
build identities. MANIFEST names a completed runtime from the existing pinned
prepare_piper_studio_runtime.py; this script downloads and installs nothing.

NEW_OUTPUT must not exist. Choose its filesystem explicitly, for example /dev/shm
when that filesystem has enough capacity. The original production resource
broker, disk reserve and admission checks remain unchanged. The canonical
runtime result is retained with a separate installed-origin.json receipt.

The existing owned process runner enforces a 900-second deadline and bounded
regular-file logs through confirmed family cleanup. The canonical scenario
receives --kernel-offline and must complete its native network-denial checks.
No key, runtime, model, audio asset or replacement inference scenario is added.
Source review alone is not an execution or native qualification result.
"""
import hashlib
import importlib.util
import os
from pathlib import Path
import sys

if len(sys.argv) != 8:
    raise SystemExit("Expected PRODUCT COMMIT WHEEL WHEEL_SHA256 MANIFEST FFMPEG NEW_OUTPUT")
product = Path(sys.argv[1]).resolve(strict=True)
ci_path = product / "scripts/ci_check.py"
raw = ci_path.read_bytes()
identity = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
if identity != "54fceacfdd960df079be325c208bc0f0c72517d5":
    raise SystemExit("The canonical process-owner harness differs")
spec = importlib.util.spec_from_file_location("_installed_piper_owner", ci_path)
owner = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = owner
spec.loader.exec_module(owner)

child = r'''
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys

product, commit, wheel, wheel_sha, manifest, ffmpeg, output = sys.argv[1:]
product, wheel = Path(product).resolve(strict=True), Path(wheel).resolve(strict=True)
manifest, ffmpeg = Path(manifest).resolve(strict=True), Path(ffmpeg).resolve(strict=True)
output = Path(output).absolute()
if (sys.platform != "linux" or not sys.flags.isolated
        or Path(sys.prefix).resolve() == Path(sys.base_prefix).resolve()
        or not re.fullmatch("[0-9a-f]{40}", commit)
        or not re.fullmatch("[0-9a-f]{64}", wheel_sha)):
    raise SystemExit("Require isolated installed Linux venv and exact source/wheel identities")
git = ["git", "--no-replace-objects", "-C", str(product.parent)]
actual_commit = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True, timeout=20).strip()
if actual_commit != commit:
    raise SystemExit("The source checkout has another commit")
subprocess.run([*git, "diff", "--exit-code", commit, "--", "carr-library"],
               check=True, timeout=20)

blobs = {
    "scripts/qualify_piper_studio.py": "0eb8870fec4163b0a4e50228afb8fe3e1822d427",
    "scripts/prepare_piper_studio_runtime.py": "e7a5da286fb1e5ba07b8cf6472544b4ddf193db3",
    "scripts/verify_offline.py": "d84f633f904f80edd63650c3b692280487732bf6",
    "scripts/ci_check.py": "54fceacfdd960df079be325c208bc0f0c72517d5",
    "packaging/source_wheel.py": "8e74ae23a7f299824dcee67c326580738be98651",
}
for name, expected in blobs.items():
    raw = (product / name).read_bytes()
    if hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() != expected:
        raise SystemExit("Canonical helper changed: " + name)

def load(name, relative):
    path = product / relative
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module

source = load("_installed_piper_source", "packaging/source_wheel.py")
proof = source.verify_application_wheel(wheel, product.parent, commit)
if proof["wheel_sha256"] != wheel_sha:
    raise SystemExit("Application wheel differs from the admitted build receipt")
selected = {
    name: Path(importlib.import_module(name).__file__).resolve(strict=True).parent
    for name in ("carr_library", "bootstrap")
}
prefix = Path(sys.prefix).resolve(strict=True)
if any(not path.is_relative_to(prefix) for path in selected.values()):
    raise SystemExit("The application did not import from the selected installed venv")
ci = load("_installed_piper_identity", "scripts/ci_check.py")
identity_namespace = {}
exec(ci.INSTALLED_IDENTITY, identity_namespace)
checked = identity_namespace["verify_packaged_python"](product, selected)
identity = dict(proof, interpreter=sys.executable, prefix=str(prefix),
                package_origins={name: str(path) for name, path in selected.items()},
                verified_python_files=checked, canonical_helper_blobs=blobs)
print(json.dumps(dict(phase="INSTALLED_ORIGIN_AND_WHEEL_VERIFIED", **identity),
                 ensure_ascii=False, sort_keys=True), flush=True)

# Preload exactly this trusted sibling; never add scripts/ or src/ to sys.path.
load("verify_offline", "scripts/verify_offline.py")
harness = product / "scripts/qualify_piper_studio.py"
sys.argv = [str(harness), "--manifest", str(manifest), "--ffmpeg", str(ffmpeg),
            "--output", str(output), "--kernel-offline"]
runpy.run_path(str(harness), run_name="__main__")
result = json.loads((output / "result.json").read_text(encoding="utf-8"))
if (result.get("status") != "PASS" or result.get("kernel_offline") is not True
        or result.get("source_commit") != commit):
    raise SystemExit("Canonical runtime proof did not complete for this source under kernel deny")
with (output / "installed-origin.json").open("x", encoding="utf-8") as stream:
    json.dump(dict(status="PASS", kernel_offline=True,
                   runtime_result_sha256=hashlib.sha256((output / "result.json").read_bytes()).hexdigest(),
                   **identity), stream, ensure_ascii=False, indent=2)
    stream.write("\n")
'''
environment = {
    name: value for name, value in os.environ.items()
    if not name.upper().startswith(("PYTHON", "PIP_"))
}
environment.update(
    ORT_DISABLE_TELEMETRY="1", HF_HUB_OFFLINE="1",
    HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
    TRANSFORMERS_OFFLINE="1", DO_NOT_TRACK="1",
    GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="")
status = owner._run_test_process(
    [sys.executable, "-I", "-B", "-X", "utf8", "-c", child, *sys.argv[1:]],
    env=environment, cwd=product, timeout=900)
raise SystemExit(status)
