"""Verify the current committed wheel and its isolated installed payload.

Run before and after the focused acceptance suites. Reuse the distribution's
existing wheel verifier and required-suite Python identity policy; do not repair
sys.path or substitute a second application runtime.
"""
import argparse
import base64
import csv
import hashlib
import importlib
import importlib.metadata
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--phase", choices=("before", "after"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    repository = root.parent
    if not sys.flags.isolated:
        raise SystemExit("Installed identity must run with Python -I.")
    def git(*arguments):
        return subprocess.run(["git", "-C", str(repository), *arguments],
                              check=True, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=30).stdout
    if git("rev-parse", "HEAD").decode("ascii").strip() != args.source_commit:
        raise SystemExit("The checkout is not the selected exact commit.")
    git("diff", "--exit-code", "--quiet", "HEAD", "--")

    def module(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        value = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(value)
        return value
    wheel_verifier = module("_current_source_wheel", root / "packaging/source_wheel.py")
    receipt = wheel_verifier.verify_application_wheel(
        args.wheel, repository, args.source_commit)
    required = module("_current_required_suite", root / "scripts/ci_check.py")
    identity = {}
    exec(required.INSTALLED_IDENTITY, identity)
    origins = {name: Path(importlib.import_module(name).__file__).resolve(strict=True).parent
               for name in ("carr_library", "bootstrap")}
    python_count = identity["verify_packaged_python"](root, origins)
    distribution = importlib.metadata.distribution(receipt["project_name"])
    record = distribution.read_text("RECORD")
    if record is None:
        raise SystemExit("The installed distribution has no RECORD.")
    rows = list(csv.reader(io.StringIO(record)))
    if any(len(row) != 3 for row in rows) or len({row[0] for row in rows}) != len(rows):
        raise SystemExit("The installed RECORD is malformed or duplicates paths.")
    recorded = {row[0]: row[1:] for row in rows}
    payload = {}
    with ZipFile(args.wheel) as archive:
        for entry in archive.infolist():
            if entry.is_dir() or entry.filename.endswith(".dist-info/RECORD"):
                continue
            expected = archive.read(entry)
            path = Path(distribution.locate_file(entry.filename))
            if not path.is_file() or path.is_symlink():
                raise SystemExit("An installed wheel payload is missing or not regular.")
            if path.stat().st_size != len(expected):
                raise SystemExit("Installed payload length differs: " + entry.filename)
            with path.open("rb") as stream:
                actual = stream.read(len(expected) + 1)
            digest = hashlib.sha256(actual).digest()
            encoded = "sha256=" + base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
            if actual != expected or recorded.get(entry.filename) != [encoded, str(len(actual))]:
                raise SystemExit("Installed payload or RECORD differs: " + entry.filename)
            payload[entry.filename] = hashlib.sha256(actual).hexdigest()
    expected_python = sum(name.endswith(".py") and name.startswith(("carr_library/", "bootstrap/"))
                          for name in payload)
    if python_count != expected_python:
        raise SystemExit("The installed Python inventory differs from the committed wheel.")
    git("diff", "--exit-code", "--quiet", "HEAD", "--")
    receipt.update(status="PASS", phase=args.phase,
                   installed_python_files=python_count,
                   installed_wheel_files=len(payload),
                   installed_payload_sha256=hashlib.sha256(json.dumps(
                       payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest(),
                   isolation=True, source_checkout_unchanged=True,
                   installed_record_verified=True,
                   package_origins={name: str(path) for name, path in origins.items()},
                   human_nvda="NOT_RUN", language_quality="NOT_CLAIMED")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(receipt, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
