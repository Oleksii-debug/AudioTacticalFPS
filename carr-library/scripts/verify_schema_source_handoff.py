"""Exercise a genuine A5 backup and B6 staged migration without an app build.

The caller supplies two immutable source checkouts and third-party-only Python
environments. This deliberate >512 MiB case belongs on a runner with free disk;
it does not use or alter an operator's library, installed app or update state.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import traceback

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "tests" / "schema_transition"
CHECKED_PATHS = ("src", "bootstrap", "packaging", "scripts", "tests", "pyproject.toml")


def now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def source_identity(project, expected):
    if re.fullmatch(r"[0-9a-f]{40}", expected) is None:
        raise ValueError("Each source needs one literal full commit SHA.")
    actual = subprocess.check_output(
        ["git", "--no-replace-objects", "rev-parse", "HEAD"],
        cwd=project, text=True, timeout=15).strip()
    if actual != expected:
        raise AssertionError("The source checkout differs from its selected immutable commit.")
    subprocess.run(["git", "diff", "--exit-code", "HEAD", "--", *CHECKED_PATHS],
                   cwd=project, check=True, timeout=30)
    status = subprocess.check_output(
        ["git", "status", "--porcelain=v1", "--untracked-files=all", "--ignored",
         "--", *CHECKED_PATHS], cwd=project, text=True, timeout=30)
    if status:
        raise AssertionError(
            "The admitted source contains modified, untracked or ignored files: " + status[:4096])
    tree = subprocess.check_output(
        ["git", "--no-replace-objects", "rev-parse", "HEAD^{tree}"],
        cwd=project, text=True, timeout=15).strip()
    return dict(commit=actual, tree=tree, project=str(project))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("a-project", "b-project", "a-python", "b-python", "evidence", "work-parent"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--a-commit", required=True)
    parser.add_argument("--b-commit", required=True)
    args = parser.parse_args(argv)
    evidence = args.evidence.absolute()
    evidence.mkdir(parents=True, exist_ok=False)
    report = dict(status="FAIL", started_at_utc=now(), source_only=True,
                  synthetic_data_only=True, application_build="NOT_RUN",
                  application_install="NOT_RUN", installed_b_admission="NOT_RUN",
                  windows_native_lease="NOT_RUN", publisher_authority="NOT_RUN",
                  outcomes=[])
    try:
        a, b = args.a_project.resolve(strict=True), args.b_project.resolve(strict=True)
        if a == b or a.is_relative_to(b) or b.is_relative_to(a):
            raise ValueError("A and B need independent source roots.")
        report["source_a"] = source_identity(a, args.a_commit)
        report["source_b"] = source_identity(b, args.b_commit)
        for runtime in (args.a_python, args.b_python):
            if not runtime.is_file():
                raise FileNotFoundError(str(runtime))
        work_parent = args.work_parent.resolve(strict=True)
        available = shutil.disk_usage(work_parent).free
        report["available_work_bytes"] = available
        if available < 4 * 1024**3:
            raise RuntimeError("The large source handoff needs at least 4 GiB of free work storage.")
        scripts = dict(producer_a=CASES / "source_producer_a.py",
                       consumer_b=CASES / "source_consumer_b.py")
        report["script_sha256"] = {
            name: sha256(path.read_bytes()).hexdigest() for name, path in scripts.items()
        }
        with TemporaryDirectory(prefix="res11-source-handoff-", dir=work_parent) as temporary:
            case = Path(temporary)
            commands = [
                ("producer-a", [str(args.a_python.absolute()), "-I", "-B", str(scripts["producer_a"]),
                                str(a), str(case), str(case), str(evidence), args.a_commit]),
                ("consumer-b", [str(args.b_python.absolute()), "-I", "-B", str(scripts["consumer_b"]),
                                str(b), str(evidence), args.b_commit]),
            ]
            write_json(evidence / "invocation.json", dict(commands=commands, work=str(case),
                       source_a=report["source_a"], source_b=report["source_b"],
                       script_sha256=report["script_sha256"], started_at_utc=report["started_at_utc"]))
            for name, command in commands:
                log_path = evidence / (name + ".log")
                outcome = dict(step=name, status="NOT_COMPLETED")
                try:
                    with log_path.open("xb") as log:
                        result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT,
                                                timeout=300, check=False)
                    outcome.update(exit_code=result.returncode,
                                   status="PASS" if result.returncode == 0 else "FAIL")
                except subprocess.TimeoutExpired as exc:
                    outcome["error"] = str(exc)
                    raise
                finally:
                    raw = log_path.read_bytes() if log_path.exists() else b""
                    outcome.update(log_bytes=len(raw), log_sha256=sha256(raw).hexdigest())
                    report["outcomes"].append(outcome)
                    print(json.dumps(outcome), flush=True)
                if result.returncode != 0:
                    raise RuntimeError(name + " failed; its original full log is retained.")
                payload = json.loads((evidence / (name + ".json")).read_text(encoding="utf-8"))
                if payload.get("status") != "PASS":
                    raise AssertionError(name + " did not produce its complete assertion record.")
            source_identity(a, args.a_commit)
            source_identity(b, args.b_commit)
            report["status"] = "PASS"
        report["owned_synthetic_data_cleanup"] = "PASS"
    except BaseException as exc:
        report["status"] = "FAIL"
        report["error"] = type(exc).__name__ + ": " + str(exc)
        report["error_notes"] = list(getattr(exc, "__notes__", ()))
        (evidence / "failure.txt").write_text(traceback.format_exc(), encoding="utf-8")
    finally:
        report["finished_at_utc"] = now()
        write_json(evidence / "result.json", report)
        print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
