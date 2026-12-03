"""Compare unchanged crash-recovery cases in fresh pinned Windows runtime copies."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tarfile
import xml.etree.ElementTree as ET

BASE = "47616c6d0940060fe7286db22a475fbfc279778b"
TEST = "carr-library/tests/storage/test_academic_migration.py"
BEFORE = "4bc28c63b43e8cf7a3f72b82bddc0c9f194d3ab9"
AFTER = "1420ed055d432dad0a48595d06d2a2b63e138500"
OLD = "[sys.executable, str(Path(__file__).resolve()), str(path), str(int(committed))]"
NEW = "[sys.executable, '-B', str(Path(__file__).resolve()), str(path), str(int(committed))]"
CHILD = r"""
from pathlib import Path
import os, sys
assert sys.platform == "win32" and sys.version_info[:3] == (3, 11, 18)
assert sys.flags.isolated and sys.dont_write_bytecode
assert "PYTHONDONTWRITEBYTECODE" not in os.environ
root, dependencies, test, report = map(Path, sys.argv[1:])
sys.path[:0] = [str(root / "src"), str(root), str(dependencies)]
from carr_library.storage import revisions
assert Path(revisions.__file__).resolve().is_relative_to((root / "src").resolve())
import pytest
raise SystemExit(pytest.main([
    "-c", str(root / "pyproject.toml"), "-o", "addopts=",
    "-o", "xfail_strict=true", "-o", "faulthandler_timeout=30",
    "-vv", "--junitxml", str(report),
    "-k", "test_process_exit_during_v4_migration", str(test),
]))
"""


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def snapshot(root):
    rows = {}
    for path in sorted(root.rglob("*")):
        require(not path.is_symlink(), "Runtime symlink is not allowed")
        if path.is_file():
            rows[path.relative_to(root).as_posix()] = {
                "bytes": path.stat().st_size, "sha256": digest(path)}
    require(len(rows) > 100, "Runtime inventory is incomplete")
    return rows


def extract(archive, output):
    require(not output.exists(), "Each diagnostic runtime must be new")
    with tarfile.open(archive, "r:gz") as stream:
        members = stream.getmembers()
        require(len(members) <= 50000 and sum(m.size for m in members) <= 512 * 1024**2,
                "Pinned runtime archive exceeds its existing build limits")
        for member in members:
            parts = Path(member.name).parts
            require(parts and parts[0] == "python" and ".." not in parts
                    and not Path(member.name).is_absolute()
                    and (member.isfile() or member.isdir()),
                    "Unexpected runtime archive member")
        stream.extractall(output, filter="data")
    runtime = output / "python"
    require((runtime / "python.exe").is_file(), "Native interpreter is absent")
    return runtime


def write(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--dependencies", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    require(sys.platform == "win32", "This diagnostic requires native Windows")
    root = Path.cwd().resolve(strict=True)
    project = root / "carr-library"
    work = args.work.resolve(strict=True)
    dependencies = args.dependencies.resolve(strict=True)
    require(not work.is_relative_to(root) and dependencies.is_relative_to(work),
            "Diagnostic files must remain outside the checkout")
    require(subprocess.check_output(["git", "rev-parse", "HEAD"],
                                    text=True, timeout=10).strip() == args.commit,
            "Qualification checkout differs")
    pin = json.loads((project / "packaging/windows-python.json").read_bytes())
    require(digest(args.archive) == pin["download"]["sha256"],
            "The exact shipped Python archive differs")
    original = subprocess.check_output(["git", "show", BASE + ":" + TEST], timeout=15)
    fixed = (root / TEST).read_bytes()
    require(blob(original) == BEFORE and blob(fixed) == AFTER,
            "The original/fixed migration module identity differs")
    require(original.count(OLD.encode()) == 1 and fixed == original.replace(OLD.encode(), NEW.encode()),
            "Only the missing child -B flag may differ")
    baseline = work / "test_academic_migration_original.py"
    baseline.write_bytes(original)
    evidence = work / "evidence"
    evidence.mkdir()
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith("PYTHON")}
    env["PYTHONPATH"] = str(dependencies)
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    outcomes = {}
    for label, test in (("original", baseline), ("fixed", root / TEST)):
        runtime = extract(args.archive, work / label)
        before = snapshot(runtime)
        report = evidence / (label + ".xml")
        command = [str(runtime / "python.exe"), "-I", "-B", "-X", "utf8", "-c", CHILD,
                   str(project), str(dependencies), str(test), str(report)]
        result = subprocess.run(command, cwd=project, env=env,
                                capture_output=True, timeout=180)
        (evidence / (label + ".stdout.txt")).write_bytes(result.stdout)
        (evidence / (label + ".stderr.txt")).write_bytes(result.stderr)
        after = snapshot(runtime)
        changed = sorted(name for name in set(before) | set(after)
                         if before.get(name) != after.get(name))
        require(result.returncode == 0, label + " process-exit semantics failed")
        cases = ET.parse(report).getroot().findall(".//testcase")
        require(len(cases) == 4 and not any(
            case.find(tag) is not None for case in cases for tag in ("failure", "error", "skipped")),
            label + " must execute all four original crash-recovery cases")
        outcomes[label] = {
            "tests": 4, "skipped": 0, "exit_code": result.returncode,
            "runtime_files_before": len(before), "runtime_files_after": len(after),
            "changed": [{"path": name, "before": before.get(name), "after": after.get(name)}
                        for name in changed]}
        write(evidence / (label + "-runtime-before.json"), before)
        write(evidence / (label + "-runtime-after.json"), after)
    require(blob((root / TEST).read_bytes()) == AFTER,
            "Fixed migration source changed during execution")
    result = {
        "schema": 1, "status": "OBSERVED", "application_commit": BASE,
        "qualification_commit": args.commit,
        "runtime_archive_sha256": pin["download"]["sha256"],
        "fixture_original_blob": BEFORE, "fixture_fixed_blob": AFTER,
        "outcomes": outcomes,
        "scope": "Actual four process-exit cases in fresh pinned Windows runtime copies; full bundle remains a separate gate",
    }
    write(evidence / "bytecode-observations.json", result)
    print("BYTECODE_OBSERVATIONS_JSON_BEGIN", flush=True)
    print(json.dumps(result, ensure_ascii=True, sort_keys=True), flush=True)
    print("BYTECODE_OBSERVATIONS_JSON_END", flush=True)
    require(any(row["path"] == "Lib/__pycache__/__future__.cpython-311.pyc"
                for row in outcomes["original"]["changed"]),
            "Original runtime did not reproduce the observed __future__ cache mutation")
    require(not outcomes["fixed"]["changed"],
            "The corrected fixture still changed its sealed Python runtime")
    result["status"] = "PASS"
    write(evidence / "bytecode-diagnostic.json", result)
    print("PASS: original cache mutation reproduced; corrected four cases preserve every runtime byte",
          flush=True)


if __name__ == "__main__":
    main()
