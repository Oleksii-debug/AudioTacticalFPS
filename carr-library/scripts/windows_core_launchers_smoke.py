"""Exercise the user's original extracted entrypoints after owner-local setup."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def exercise(base):
    if sys.platform != "win32":
        raise RuntimeError("The actual original Windows entrypoints must execute.")
    spec = importlib.util.spec_from_file_location("product_core_verifier", ROOT / "packaging/install_windows.py")
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    raw = (base / "bundle-manifest.json").read_bytes()
    manifest = verifier._manifest(base, raw)
    verifier.verify(base, manifest_bytes=raw)
    if (base / ".venv").exists():
        raise ValueError("Owner-local setup must not create an environment in the transferable core.")
    cmd = str(Path(os.environ["SystemRoot"]) / "System32/cmd.exe")
    commands = [
        [cmd, "/d", "/c", ".\\ResearchLibrary.cmd", "--self-test"],
        [cmd, "/d", "/c", ".\\CheckInstallation.cmd"],
        [str(base / "ResearchLibrary.exe"), "--self-test"],
        [str(base / "ResearchLibrary.exe"), "--check-installation"],
    ]
    for command in commands:
        result = subprocess.run(command, cwd=base, input="\n", text=True, encoding="utf-8",
                                errors="replace", capture_output=True, timeout=300)
        if result.returncode:
            raise RuntimeError("Original product entrypoint failed: " + str(command[-1]) + "\n" +
                               (result.stdout + result.stderr)[-6000:])
        observations = []
        for line in result.stdout.splitlines():
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                observations.append(value)
        native = command[-1] == "--check-installation" or command[-1].endswith("CheckInstallation.cmd")
        if native:
            passed = any(v.get("status") == "PASS" and v.get("windows_execution") == "PASS" for v in observations)
        else:
            passed = any(v.get("status") == "PASS" and bool(v.get("checks")) for v in observations)
        if not passed:
            raise RuntimeError("The original entrypoint returned without the actual successful application diagnostics.")
        if (base / "bundle-manifest.json").read_bytes() != raw or (base / ".venv").exists():
            raise ValueError("An original entrypoint changed or partially installed the transferable core.")
        verifier.verify(base, manifest_bytes=raw)
    return dict(status="PASS", source_commit=manifest["source_commit"], checks=len(commands),
                original_core_unchanged=True, manifest_sha256=hashlib.sha256(raw).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(exercise(args.base.resolve(strict=True))))


if __name__ == "__main__":
    main()
