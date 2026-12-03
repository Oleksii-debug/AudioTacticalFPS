"""Qualify the complete frozen genuine-A5 native ownership fixes without installing the app."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib
import traceback

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "tests/schema_transition/source_mutex_ci_cases.json"
CHECKED_PATHS = ("src", "bootstrap", "packaging", "scripts", "tests", "pyproject.toml")
VERDICT = re.compile(
    r"(PASS|FAIL): (tests/[^\s:]+\.py): junit_passed=(\d+), failed=(\d+), "
    r"skipped=(\d+), pytest_exit=(-?\d+)"
)


def now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def git(project, *args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", *args], cwd=project,
        text=True, encoding="utf-8", timeout=30).strip()


def source_identity(project, expected):
    observed = dict(
        commit=git(project, "rev-parse", "HEAD"),
        tree=git(project, "rev-parse", "HEAD^{tree}"),
        source_tree=git(project, "rev-parse", "HEAD:carr-library/src"),
    )
    for key in observed:
        if observed[key] != expected[key]:
            raise AssertionError("The checkout differs from the frozen " + key + ".")
    subprocess.run(
        ["git", "--no-replace-objects", "diff", "--exit-code", "HEAD", "--", *CHECKED_PATHS],
        cwd=project, check=True, timeout=30)
    status = git(project, "status", "--porcelain=v1", "--untracked-files=all",
                 "--ignored=matching", "--", *CHECKED_PATHS)
    if status:
        raise AssertionError("Executable source paths contain changed or extra files: " + status)
    return observed


def runtime_identity(project, expected):
    if sys.version_info[:2] != (3, 11):
        raise AssertionError("This frozen source gate requires CPython 3.11.")
    if (not sys.flags.isolated or not sys.dont_write_bytecode or not sys.flags.utf8_mode):
        raise AssertionError("Use the fixed isolated, no-bytecode, UTF-8 invocation.")
    if sys.prefix == sys.base_prefix:
        raise AssertionError("Third-party dependencies require an isolated test environment.")
    pyproject = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
    distribution_name = pyproject["project"]["name"]
    for name in {distribution_name, "universal-research-library", "carr-library"}:
        try:
            metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        raise AssertionError("The application must remain uninstalled: " + name)
    if any(name == "carr_library" or name.startswith("carr_library.") for name in sys.modules):
        raise AssertionError("Source schema observation needs a fresh process.")
    sys.path[:0] = [str(project / "src"), str(project)]
    from carr_library.storage import revisions
    from carr_library.storage.schema_identity import expected_schema_fingerprint
    origin = Path(revisions.__file__).resolve(strict=True)
    if origin != (project / "src/carr_library/storage/revisions.py").resolve(strict=True):
        raise AssertionError("The observed schema came from another checkout.")
    if (revisions.CURRENT_SCHEMA_VERSION != expected["schema"]
            or set(revisions.SCHEMAS) != set(range(1, expected["schema"] + 1))
            or expected_schema_fingerprint(expected["schema"]) != expected["fingerprint"]):
        raise AssertionError("The selected lane does not contain its canonical schema.")
    locks = [
        project / "packaging/trusted-client.lock",
        project / "packaging/windows-sync-test-cp311.lock",
        ROOT / "packaging/schema-source-test-requirements.txt",
    ]
    return dict(
        python=sys.version, executable=str(Path(sys.executable).resolve()),
        prefix=sys.prefix, isolated=sys.flags.isolated,
        dont_write_bytecode=sys.dont_write_bytecode, utf8_mode=sys.flags.utf8_mode,
        schema=revisions.CURRENT_SCHEMA_VERSION,
        schema_fingerprint=expected_schema_fingerprint(expected["schema"]),
        revisions_origin=str(origin), revisions_sha256=sha256(origin.read_bytes()).hexdigest(),
        application_distribution="ABSENT",
        dependencies=sorted(
            (dict(name=item.metadata["Name"], version=item.version)
             for item in metadata.distributions()), key=lambda item: item["name"].lower()),
        requirements=[dict(path=str(path), sha256=sha256(path.read_bytes()).hexdigest())
                      for path in locks],
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lane", choices=("A5",), required=True)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args(argv)
    evidence = args.evidence.absolute()
    evidence.mkdir(parents=True, exist_ok=False)
    report = dict(
        status="FAIL", lane=args.lane, started_at_utc=now(), source_only=True,
        application_build="NOT_RUN", application_install="NOT_RUN",
        installed_b_admission="NOT_RUN", windows_native_update="NOT_RUN",
        real_publisher_acceptance="NOT_RUN",
    )
    log_path = evidence / "source.log"
    completed = False
    try:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        if manifest.get("schema") != 1 or manifest.get("kind") != "carr-schema-bridge-source-qualification":
            raise AssertionError("Unexpected source qualification inventory.")
        expected = manifest["lanes"][args.lane]
        suites = expected["suites"]
        if (len(suites) != expected["module_count"] or len(suites) != len(set(suites))
                or any(re.fullmatch(r"tests/[a-z0-9_/]+\.py", item) is None for item in suites)):
            raise AssertionError("The full source inventory is malformed.")
        project = args.project.resolve(strict=True)
        report["source_before"] = source_identity(project, expected)
        report["runtime"] = runtime_identity(project, expected)
        for suite in suites:
            if not (project / suite).is_file():
                raise FileNotFoundError(suite)
        report["required_suites"] = suites
        report["manifest_sha256"] = sha256(MANIFEST.read_bytes()).hexdigest()
        report["driver_sha256"] = sha256(Path(__file__).read_bytes()).hexdigest()
        command = [sys.executable, "-B", "-X", "utf8", str(project / "scripts/ci_check.py"), "--jobs", "3", *suites]
        environment = dict(os.environ)
        environment.update(
            PYTHONDONTWRITEBYTECODE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
            PYTHONUNBUFFERED="1", PYTHONUTF8="1", ORT_DISABLE_TELEMETRY="1",
            HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_OFFLINE="1",
            TRANSFORMERS_OFFLINE="1", DO_NOT_TRACK="1",
        )
        write_json(evidence / "invocation.json", dict(
            command=command, cwd=str(project), deadline_seconds=1800,
            source=report["source_before"], runtime=report["runtime"],
            required_suites=suites, started_at_utc=report["started_at_utc"],
        ))
        print("Running complete " + args.lane + " inventory: " + str(len(suites)) + " modules.", flush=True)
        with log_path.open("xb") as log:
            result = subprocess.run(
                command, cwd=project, env=environment, stdout=log, stderr=subprocess.STDOUT,
                timeout=1800, check=False)
        report["exit_code"] = result.returncode
        raw = log_path.read_bytes()
        rows = [
            dict(status=match[0], suite=match[1], passed=int(match[2]),
                 failed=int(match[3]), skipped=int(match[4]), pytest_exit=int(match[5]))
            for match in VERDICT.findall(raw.decode("utf-8", errors="replace"))
        ]
        report["module_results"] = rows
        report["totals"] = dict(
            modules=len(rows), passed=sum(row["passed"] for row in rows),
            failed=sum(row["failed"] for row in rows), skipped=sum(row["skipped"] for row in rows),
        )
        if (result.returncode != 0 or len(rows) != len(suites)
                or sorted(row["suite"] for row in rows) != sorted(suites)
                or any(row["status"] != "PASS" or row["passed"] <= 0 or row["failed"] != 0
                       or row["skipped"] != 0 or row["pytest_exit"] != 0 for row in rows)):
            raise AssertionError("Every complete required module must pass with no failure or skip.")
        report["source_after"] = source_identity(project, expected)
        completed = True
        report["status"] = "PASS"
    except BaseException as exc:
        report["error"] = type(exc).__name__ + ": " + str(exc)
        report["error_notes"] = list(getattr(exc, "__notes__", ()))
        (evidence / "failure.txt").write_text(traceback.format_exc(), encoding="utf-8")
    finally:
        if not completed:
            report["status"] = "FAIL"
        raw = log_path.read_bytes() if log_path.exists() else b""
        report["source_log"] = dict(bytes=len(raw), sha256=sha256(raw).hexdigest())
        report["finished_at_utc"] = now()
        write_json(evidence / "result.json", report)
        print(json.dumps(report, ensure_ascii=True), flush=True)
        if report["status"] != "PASS" and raw:
            print("Original source log follows:", flush=True)
            print(raw.decode("utf-8", errors="replace"), flush=True)
    return 0 if completed and report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
