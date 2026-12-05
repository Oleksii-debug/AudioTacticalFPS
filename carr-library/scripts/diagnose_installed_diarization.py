"""Diagnose the complete diarization module in an isolated installed CPython.

This controller retains evidence and delegates native ownership, the 600-second
deadline, log bounds, network policy and installed-byte verification to ci_check.
It does not qualify the complete application bundle or execute real models.
"""
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SUITE = "tests/test_transcription_diarization.py"
# Exact merged collection inventory; native Windows execution remains required.
EXPECTED_CASES = 94
EXPECTED_PYTHON_FILES = 489
PINS = {
    "tests/test_transcription_diarization.py": "fe0f4d54223c70ae2dfe38c92b3d709cb8f93493",
    "tests/test_transcription_subtitles.py": "5b7eb42df7f903819cd67bd7b2eeae424e1a6014",
    "tests/test_transcription_service.py": "6355fbaac968873bf30997c321958a99ac39e4ab",
    "scripts/ci_check.py": "daae210d5b34f516da18a874d323db65fcafeb25",
    "src/carr_library/audio/capture_process.py": "ab51ef39e38ef55577d4c631ef22f66b0cff67f8",
    "src/carr_library/audio/windows_job.py": "64953a31f6949c9f85ff5a2c6426f6126715e473",
    "pyproject.toml": "af9a5c2571cb9577740fdaacc2d67e560893ecf0",
    "packaging/windows-cp311.lock": "70203838a49053d37fb3f3edc79bcdf223a40f4b",
    "packaging/supplied-asr-build-requirements.txt": "ca4555842f98f51c6dd9f056ecee6440e1fc1027"
}


def git_blob(path):
    raw = path.read_bytes()
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def verify_inputs():
    for relative, expected in PINS.items():
        if git_blob(ROOT / relative) != expected:
            raise RuntimeError("A reviewed diagnostic input changed: " + relative)


def write_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=True, indent=2, sort_keys=True)
        stream.write("\n")


def main():
    verify_inputs()
    output = ROOT / "ci-results"
    source = json.loads((output / "diarization-source.json").read_text(encoding="utf-8-sig"))
    if source["source_commit"] != os.environ.get("GITHUB_SHA"):
        raise RuntimeError("The diagnostic source differs from the event commit.")
    if source["reviewed_blobs"] != PINS:
        raise RuntimeError("The recorded source pins differ from the diagnostic pins.")
    report = output / "diarization-junit.xml"
    identity = output / "diarization-installed-identity.json"
    result_path = output / "diarization-result.json"
    for path in (report, identity, result_path):
        if path.exists():
            raise RuntimeError("Diagnostic evidence must start absent: " + path.name)
    checker = runpy.run_path(str(ROOT / "scripts/ci_check.py"))
    prefix = checker["NETWORK_POLICY"] + checker["INSTALLED_IDENTITY"]
    original = checker["PYTEST_CHILD"]
    if not original.startswith(prefix) or checker["SUITE_TIMEOUT_SECONDS"] != 600:
        raise RuntimeError("The reviewed required-test protocol changed.")

    # Insert only diagnostic observations between the unchanged policy/identity
    # definitions and unchanged pytest child body. The original child still runs
    # its complete installed identity guard and strict failure policy.
    preflight = r'''
import hashlib
import importlib
import json
import locale
from pathlib import Path
import struct
source = json.loads(__SOURCE__)
identity_path = Path(__IDENTITY__)
selected_roots = {
    name: Path(importlib.import_module(name).__file__).resolve(strict=True).parent
    for name in ("carr_library", "bootstrap")
}
facts = {
    "schema": "resonance.diarization-installed-identity/1",
    "source_commit": source["source_commit"],
    "source_tree": source["source_tree"],
    "python": sys.version,
    "executable": sys.executable,
    "base_prefix": sys.base_prefix,
    "prefix": sys.prefix,
    "platform": sys.platform,
    "pointer_bits": struct.calcsize("P") * 8,
    "isolated": sys.flags.isolated,
    "ignore_environment": sys.flags.ignore_environment,
    "dont_write_bytecode": sys.dont_write_bytecode,
    "utf8_mode": sys.flags.utf8_mode,
    "preferred_encoding": locale.getpreferredencoding(False),
    "locale_encoding": locale.getencoding(),
    "stdout_encoding": sys.stdout.encoding,
    "installed_origins": {name: str(path) for name, path in selected_roots.items()},
    "hosted_python_311_x": True,
    "full_bundle_qualification": "NOT_RUN",
    "models": "NOT_RUN",
    "status": "FAIL",
}
try:
    assert sys.platform == "win32" and sys.version_info[:2] == (3, 11)
    assert struct.calcsize("P") == 8
    assert sys.flags.isolated == sys.flags.ignore_environment == 1
    assert sys.dont_write_bytecode is True
    assert sys.flags.utf8_mode == 0, facts
    assert locale.getpreferredencoding(False).lower() == "cp1252", facts
    assert locale.getencoding().lower() == "cp1252", facts
    count = verify_packaged_python(__ROOT__, selected_roots)
    assert count == __EXPECTED_PYTHON_FILES__, count
    rows = []
    for name, directory in sorted(selected_roots.items()):
        for path in sorted(directory.rglob("*.py")):
            data = path.read_bytes()
            rows.append({
                "path": name + "/" + path.relative_to(directory).as_posix(),
                "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            })
    assert len(rows) == count
    facts.update(status="PASS", verified_python_files=count, files=rows)
finally:
    with identity_path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(facts, stream, ensure_ascii=True, indent=2, sort_keys=True)
        stream.write("\n")
print(json.dumps({key: value for key, value in facts.items() if key != "files"},
                 ensure_ascii=True, sort_keys=True), flush=True)
'''
    preflight = (preflight
        .replace("__SOURCE__", repr(json.dumps(source, ensure_ascii=True)))
        .replace("__IDENTITY__", repr(str(identity)))
        .replace("__ROOT__", repr(str(ROOT)))
        .replace("__EXPECTED_PYTHON_FILES__", str(EXPECTED_PYTHON_FILES)))
    child = "REQUIRE_ALL_COLLECTED = True\n" + prefix + preflight + original[len(prefix):]
    environment = dict(os.environ)
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "CARR_CI_ALLOW_LOOPBACK"):
        environment.pop(key, None)
    environment.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", ORT_DISABLE_TELEMETRY="1",
        HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1", DO_NOT_TRACK="1")

    started = time.monotonic()
    code = None
    errors = []
    cases = []
    actual_identity = None
    try:
        with TemporaryDirectory(prefix="carr-diarization-installed-",
                                dir=os.environ["RUNNER_TEMP"]) as temporary:
            code = checker["_run_test_process"]([
                sys.executable, "-I", "-B", "-c", child,
                "offline", "installed", str(ROOT),
                "-o", "addopts=", "-o", "pythonpath=", "-o", "xfail_strict=true",
                "-o", "faulthandler_timeout=120", "--import-mode=importlib",
                "-vv", "--tb=long", "--durations=79",
                "--junitxml", str(report),
                "--basetemp", str(Path(temporary) / "pytest"),
                "--", str(ROOT / SUITE),
            ], env=environment, timeout=600)
    except Exception as error:
        errors.append(type(error).__name__ + ": " + str(error))
    try:
        verify_inputs()
        actual_identity = json.loads(identity.read_text(encoding="utf-8"))
        if (actual_identity["status"] != "PASS"
                or actual_identity.get("verified_python_files") != EXPECTED_PYTHON_FILES):
            raise RuntimeError("The exact installed identity or locale precondition failed.")
        cases = list(ET.parse(report).iter("testcase"))
    except Exception as error:
        errors.append(type(error).__name__ + ": " + str(error))
    failed = sum(any(case.find(tag) is not None for tag in ("failure", "error")) for case in cases)
    skipped = sum(case.find("skipped") is not None for case in cases)
    passed = len(cases) - failed - skipped
    accepted = (not errors and code == 0 and len(cases) == EXPECTED_CASES
                and passed == EXPECTED_CASES and failed == skipped == 0)
    evidence = {
        "schema": "resonance.diarization-installed-diagnostic/1",
        "status": "PASS" if accepted else "FAIL",
        "source_commit": source["source_commit"], "source_tree": source["source_tree"],
        "run_id": os.environ.get("GITHUB_RUN_ID"),
        "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
        "job": os.environ.get("GITHUB_JOB"),
        "suite": SUITE, "expected_cases": EXPECTED_CASES,
        "junit_cases": len(cases), "passed": passed, "failed": failed, "skipped": skipped,
        "pytest_exit": code, "errors": errors,
        "module_timeout_seconds": 600,
        "wall_seconds": time.monotonic() - started,
        "execution_mode": "isolated-installed",
        "network_policy": "offline",
        "models": "NOT_RUN", "full_bundle_qualification": "NOT_RUN",
        "python_scope": "hosted Windows x64 CPython 3.11.x; actual version recorded",
        "failed_cases": [
            {"classname": case.get("classname"), "name": case.get("name")}
            for case in cases if any(case.find(tag) is not None for tag in ("failure", "error"))
        ],
        "junit_sha256": hashlib.sha256(report.read_bytes()).hexdigest() if report.is_file() else None,
        "installed_identity_sha256": (
            hashlib.sha256(identity.read_bytes()).hexdigest() if identity.is_file() else None),
    }
    write_json(result_path, evidence)
    print(json.dumps(evidence, ensure_ascii=True, sort_keys=True), flush=True)
    return 0 if accepted else 1


if __name__ == "__main__":
    raise SystemExit(main())
