"""Observe the actual retained Windows admission lock failure, then both fixes.

The negative child only observes the unchanged product exception and real native
owners. It does not replace a lock, reader, test or exception. No application is
built or installed. A missing witness, unrelated failure or partial fixed suite
cannot qualify this receiver.
"""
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
import threading
import traceback
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
CONTROL = ROOT.parent
NODE = ("tests/security/test_schema_transition_admission_snapshot.py::"
        "test_actual_maintenance_and_writer_owners_allow_complete_payload_observation")
SUITES = (
    "tests/security/test_schema_transition_admission_snapshot.py",
    "tests/security/test_schema_transition_snapshot_mutex.py",
)
PINS = {
    "baseline": dict(commit="025a8c04b454a5b66e383884fed3b39f4d48d74d",
        tree="e00af90d7b70b21f1c005a0e5dd9d09452817330",
        source_tree="d381bbcd701684cfc287d2328245109f2c7318fa", schema=5,
        fingerprint="c445a077a95ba6e52384646ea91854dcea4522dab6a14388b654bfbf82311220"),
    "fixed-a": dict(commit="091a38bcb776c616e1f734a9064315ec19b1dd8d",
        tree="dbdca6b4d9a465778f9aa43f446783ce6f3eb760",
        source_tree="b4e5abbcb8ec9475c9dcfef2916989211406c3c4", schema=5,
        fingerprint="c445a077a95ba6e52384646ea91854dcea4522dab6a14388b654bfbf82311220"),
    "fixed-b": dict(commit="b70834a5330a77b69118d55c3f4cf22053636179",
        tree="1c3e3a9c48362dc22d3172fd629bace343385b62",
        source_tree="8d62a5e54f7cded88d4e8e7de5b66570800d7a24", schema=6,
        fingerprint="0b51b7397dd908ac4123065a7bf6046d659a5cf93cd5e4d511313d248d545fcf"),
}
CHECKED = ("src", "bootstrap", "packaging", "scripts", "tests", "pyproject.toml")
VERDICT = re.compile(
    r"^(PASS|FAIL): (tests/[^\s:]+\.py): junit_passed=(\d+), failed=(\d+), "
    r"skipped=(\d+), pytest_exit=(-?\d+), elapsed_seconds=\d+\.\d{2}\r?$", re.MULTILINE)
MAX_LOG = 16 * 1024**2


def require(value, message):
    if not value:
        raise AssertionError(message)


def save(path, value):
    with Path(path).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=True, indent=2)
        stream.write("\n")


def git(project, *arguments):
    return subprocess.check_output(["git", "--no-replace-objects", *arguments],
                                   cwd=project, encoding="utf-8", timeout=30).strip()


def source_identity(project, phase, control_commit):
    expected = PINS[phase]
    observed = dict(commit=git(project, "rev-parse", "HEAD"),
                    tree=git(project, "rev-parse", "HEAD^{tree}"),
                    source_tree=git(project, "rev-parse", "HEAD:carr-library/src"))
    require(observed == {key: expected[key] for key in observed}, "The exact source checkout changed.")
    require(git(CONTROL, "rev-parse", "HEAD") == control_commit, "The receiver checkout changed.")
    for root in (project, ROOT):
        require(not git(root, "status", "--porcelain=v1", "--untracked-files=all",
                        "--ignored=matching", "--", *CHECKED),
                "Executable source contains changed, untracked or ignored files.")
    return dict(product=observed, control_commit=control_commit,
                control_tree=git(CONTROL, "rev-parse", "HEAD^{tree}"),
                driver_sha256=sha256(Path(__file__).read_bytes()).hexdigest())


def runtime(project, phase):
    require(os.name == "nt" and sys.version_info[:3] == (3, 11, 9)
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            "Use the explicitly observed Windows CPython 3.11.9 source-test interpreter with -I -B -X utf8.")
    require(sys.prefix != sys.base_prefix, "Use the fresh third-party-only test environment.")
    for name in ("universal-research-library", "carr-library"):
        try:
            metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        raise AssertionError("The application distribution must remain absent.")
    require(metadata.version("filelock") == "3.29.0", "Use the unchanged reviewed real native lock backend.")
    require(not any(name == "carr_library" or name.startswith("carr_library.") for name in sys.modules),
            "Source identity requires a fresh process.")
    sys.path[:0] = [str(project / "src"), str(project)]
    from carr_library.storage import revisions
    from carr_library.storage.schema_identity import expected_schema_fingerprint
    require(Path(revisions.__file__).resolve() == project / "src/carr_library/storage/revisions.py"
            and revisions.CURRENT_SCHEMA_VERSION == PINS[phase]["schema"]
            and expected_schema_fingerprint(PINS[phase]["schema"]) == PINS[phase]["fingerprint"],
            "The source lineage does not have its required canonical schema.")
    return dict(python=sys.version, executable=sys.executable, prefix=sys.prefix,
                schema=revisions.CURRENT_SCHEMA_VERSION,
                fingerprint=expected_schema_fingerprint(revisions.CURRENT_SCHEMA_VERSION),
                application_distribution="ABSENT", native_backend="WindowsFileLock 3.29.0",
                installed_native_update="NOT_RUN", target_runtime_interpreter="NOT_QUALIFIED")


class Observation:
    """No exception/result/owner mutation; observer errors only invalidate proof."""
    def __init__(self, project, basetemp):
        self.project, self.basetemp = project, basetemp
        self.source = project / "src/carr_library/security/schema_transition_snapshot.py"
        self.lines = self.source.read_text(encoding="utf-8").splitlines()
        self.source_sha = sha256(self.source.read_bytes()).hexdigest()
        self.error = None
        self.witness = None
        self.errors = []
        self.reports = []
        self.released = False

    def trace(self, frame, event, arg):
        if event != "exception" or frame.f_code.co_name != "file_snapshot":
            return self.trace
        try:
            if Path(frame.f_code.co_filename).resolve() != self.source:
                return self.trace
            exception_type, error, _ = arg
            if exception_type is not PermissionError:
                return self.trace
            path = Path(frame.f_locals["path"]).resolve()
            root = path.parent.parent.parent
            if (not path.is_relative_to(self.basetemp) or root.name != "genuine retained owners"
                    or path.relative_to(root).as_posix() != "runtime/resources/.admission.lock"):
                return self.trace
            before, stream = frame.f_locals["before"], frame.f_locals["stream"]
            line = self.lines[frame.f_lineno - 1].strip()
            require(line == "if stream.read(1):" and before.st_size == 0 and stream.tell() == 0,
                    "The observed error did not come from the zero-byte EOF read.")
            opened = os.fstat(stream.fileno())
            current = path.stat()
            require((opened.st_dev, opened.st_ino, opened.st_size) ==
                    (before.st_dev, before.st_ino, 0) ==
                    (current.st_dev, current.st_ino, current.st_size),
                    "The observed empty reader changed identity.")
            broker = sys.modules["carr_library.operations.broker"]
            writer = sys.modules["carr_library.ingest.writer_guard"]
            from filelock import WindowsFileLock
            held = getattr(broker._GATES, "held", {}).get(str(path))
            require(held is not None, "The actual maintenance owner is absent at the read failure.")
            gate, pid, resource_identity = held
            gate_fd = gate.lock._context.lock_file_fd
            gate_info = os.fstat(gate_fd)
            gate_valid = (pid == os.getpid() and gate.held and type(gate.lock) is WindowsFileLock
                          and str(path) in getattr(broker._GATES, "borrowable", ())
                          and (gate_info.st_dev, gate_info.st_ino) == (current.st_dev, current.st_ino)
                          and resource_identity == (path.parent.stat().st_dev, path.parent.stat().st_ino))
            states = [state for state in writer._writer_states.values() if state[0] == root]
            require(len(states) == 1, "The actual live-root writer owner is missing or ambiguous.")
            state = states[0]
            writer_info = os.fstat(state[1]._context.lock_file_fd)
            writer_valid = (state[2] == os.getpid() and state[3] == threading.get_ident()
                            and state[1].is_locked and type(state[1]) is WindowsFileLock
                            and state[5] == (writer_info.st_dev, writer_info.st_ino))
            require(gate_valid and writer_valid, "Both exact native owners must remain held.")
            self.error = error
            self.witness = dict(
                function="file_snapshot", source=str(self.source), source_sha256=self.source_sha,
                line=line, relative_path="runtime/resources/.admission.lock",
                path=str(path), root=str(root), size=0, read_position=0, read_bytes=1,
                exception_type=type(error).__name__, errno=error.errno,
                winerror=getattr(error, "winerror", None), message=str(error),
                pid=os.getpid(), thread=threading.get_ident(),
                gate_held=gate_valid, writer_held=writer_valid, native_windows_backend=True)
        except BaseException as error:
            self.errors.append(type(error).__name__ + ": " + str(error))
        return self.trace

    def pytest_runtest_makereport(self, item, call):
        outcome = yield
        try:
            result = outcome.get_result()
            error = None if call.excinfo is None else call.excinfo.value
            self.reports.append(dict(nodeid=item.nodeid, when=result.when,
                                     outcome=result.outcome,
                                     exception_type=None if error is None else type(error).__name__,
                                     same_observed_exception=error is not None and error is self.error))
        except BaseException as error:
            self.errors.append("pytest observation: " + type(error).__name__ + ": " + str(error))

    def after(self):
        if self.witness is None:
            return
        try:
            # Observe normal context unwinding; never release the original owners.
            from filelock import FileLock
            root = Path(self.witness["root"])
            for path in (root / ".carr-ingest-writer.lock",
                         root / "runtime/resources/.admission.lock"):
                with FileLock(path).acquire(timeout=0):
                    pass
            self.released = True
        except BaseException as error:
            self.errors.append("normal post-test owner release: " + type(error).__name__ + ": " + str(error))

    def document(self, exit_code):
        return dict(schema="res11-retained-admission-observation/1", pytest_exit=exit_code,
                    witness=self.witness, observer_errors=self.errors,
                    reports=self.reports, normal_owner_release_observed=self.released)


def validate_baseline(code, observed, junit):
    require(type(code) is int and code == 1 and observed.get("pytest_exit") == 1,
            "The actual single negative test must exit as one test failure.")
    require(observed.get("schema") == "res11-retained-admission-observation/1"
            and observed.get("observer_errors") == []
            and observed.get("normal_owner_release_observed") is True,
            "The independent native observation is missing or unsuccessful.")
    witness = observed.get("witness") or {}
    require(witness.get("function") == "file_snapshot"
            and isinstance(witness.get("source_sha256"), str)
            and re.fullmatch("[0-9a-f]{64}", witness["source_sha256"])
            and witness.get("exception_type") == "PermissionError"
            and (witness.get("errno") == 13 or witness.get("winerror") == 33)
            and witness.get("relative_path") == "runtime/resources/.admission.lock"
            and witness.get("line") == "if stream.read(1):"
            and witness.get("size") == 0 and witness.get("read_position") == 0
            and witness.get("read_bytes") == 1
            and witness.get("gate_held") is True and witness.get("writer_held") is True
            and witness.get("native_windows_backend") is True,
            "The exact retained-owner byte-zero read refusal was not observed.")
    reports = observed.get("reports")
    require(type(reports) is list and len(reports) == 3
            and all(row.get("nodeid") == NODE for row in reports),
            "The baseline executed another or incomplete test.")
    rows = {row.get("when"): row for row in reports}
    require(set(rows) == {"setup", "call", "teardown"}
            and rows["setup"]["outcome"] == rows["teardown"]["outcome"] == "passed"
            and rows["call"]["outcome"] == "failed"
            and rows["call"]["exception_type"] == "PermissionError"
            and rows["call"]["same_observed_exception"] is True,
            "An unrelated setup, assertion or cleanup error cannot qualify the expected defect.")
    root = ET.fromstring(junit)
    cases = list(root.iter("testcase"))
    require(len(cases) == 1 and cases[0].get("name") == NODE.split("::")[1]
            and len(list(cases[0].findall("failure"))) == 1
            and not list(root.iter("error")) and not list(root.iter("skipped")),
            "The original JUnit result is not one exact native read failure.")
    return dict(status="REPRODUCED", actual_pytest_exit=1, actual_tests=1, actual_failures=1,
                observed_native_failure=witness, original_failure_preserved=True)


def baseline_child(project, evidence):
    import pytest
    require(sys.gettrace() is None, "The independent observer requires an unmodified trace slot.")
    observation = Observation(project, evidence / "pytest-temporary")
    # Decorating this separate observer changes no product or test callable.
    Observation.pytest_runtest_makereport = pytest.hookimpl(hookwrapper=True)(
        Observation.pytest_runtest_makereport)
    code = 2
    previous = sys.gettrace()
    try:
        sys.settrace(observation.trace)
        code = int(pytest.main([NODE, "-q", "--tb=long", "-p", "no:cacheprovider",
                               "--basetemp=" + str(observation.basetemp),
                               "--junitxml=" + str(evidence / "baseline.xml")],
                              plugins=[observation]))
    finally:
        sys.settrace(previous)
        observation.after()
        save(evidence / "observed-native-failure.json", observation.document(code))
    return code


def run_phase(phase, project, evidence, control_commit, report):
    log_path = evidence / "source.log"
    if phase == "baseline":
        command = [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__)),
                   "--phase", "baseline-child", "--project", str(project),
                   "--evidence", str(evidence), "--control-commit", control_commit]
        limit = 180
    else:
        command = [sys.executable, "-B", "-X", "utf8", str(project / "scripts/ci_check.py"),
                   "--jobs", "1", *SUITES]
        limit = 600
    report["command"], report["deadline_seconds"] = command, limit
    with log_path.open("xb") as stream:
        result = subprocess.run(command, cwd=project, stdout=stream, stderr=subprocess.STDOUT,
                                timeout=limit, check=False)
    raw = log_path.read_bytes()
    require(len(raw) <= MAX_LOG, "The original source log exceeded its finite bound.")
    report["exit_code"] = result.returncode
    report["source_log"] = dict(bytes=len(raw), sha256=sha256(raw).hexdigest())
    print(raw.decode("utf-8", errors="replace"), end="", flush=True)
    if phase == "baseline":
        observed = json.loads((evidence / "observed-native-failure.json").read_text(encoding="utf-8"))
        require(observed.get("source_before") == report["identity_before"]
                and observed.get("source_after") == report["identity_before"],
                "The negative child did not preserve its exact source identity.")
        report.update(validate_baseline(result.returncode, observed,
                                       (evidence / "baseline.xml").read_bytes()))
    else:
        report.update(validate_fixed(result.returncode, raw))


def validate_fixed(code, raw):
    rows = [dict(status=m[0], suite=m[1], passed=int(m[2]), failed=int(m[3]),
                 skipped=int(m[4]), pytest_exit=int(m[5]))
            for m in VERDICT.findall(raw.decode("utf-8", errors="replace"))]
    require(type(code) is int and code == 0 and len(rows) == 2
            and sorted(row["suite"] for row in rows) == sorted(SUITES)
            and all(row["status"] == "PASS" and row["failed"] == row["skipped"] ==
                    row["pytest_exit"] == 0 and row["passed"] == (
                        8 if row["suite"] == SUITES[0] else 11) for row in rows),
            "Both complete fixed modules must pass all 19 cases with no failures or skips.")
    return dict(status="PASS", module_results=rows,
                totals=dict(modules=2, passed=19, failed=0, skipped=0))


def final(evidence, control_commit):
    records = {phase: json.loads((evidence / phase / "result.json").read_text(encoding="utf-8"))
               for phase in PINS}
    for phase, value in records.items():
        require(value.get("status") == ("REPRODUCED" if phase == "baseline" else "PASS"),
                "The paired source sequence is incomplete or unsuccessful.")
        expected = {key: PINS[phase][key] for key in ("commit", "tree", "source_tree")}
        require(value.get("identity_before", {}).get("product") == expected
                and value.get("identity_after") == value.get("identity_before")
                and value["identity_before"]["control_commit"] == control_commit,
                "A paired source outcome belongs to another checkout or control.")
        raw = (evidence / phase / "source.log").read_bytes()
        require(len(raw) <= MAX_LOG and value.get("source_log") == dict(
                    bytes=len(raw), sha256=sha256(raw).hexdigest()),
                "The original phase log differs from its observed identity.")
        if phase == "baseline":
            observed = json.loads((evidence / phase / "observed-native-failure.json").read_text(
                encoding="utf-8"))
            require(observed.get("source_before") == value["identity_before"]
                    and observed.get("source_after") == value["identity_before"],
                    "The actual negative child source proof is incomplete.")
            outcome = validate_baseline(value.get("exit_code"), observed,
                                        (evidence / phase / "baseline.xml").read_bytes())
        else:
            outcome = validate_fixed(value.get("exit_code"), raw)
        require(all(value.get(key) == item for key, item in outcome.items()),
                "The retained phase result differs from the independently checked raw verdict.")
    return dict(schema=1, phase="final", status="PASS", source_only=True,
                actual_baseline_failure="retained_empty_resource_admission_byte_zero_read",
                fixed_a=dict(source=PINS["fixed-a"], modules=2, passed=19),
                fixed_b=dict(source=PINS["fixed-b"], modules=2, passed=19),
                application_build="NOT_RUN", application_install="NOT_RUN",
                installed_schema_update="NOT_RUN", control_commit=control_commit)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True,
                        choices=("baseline", "baseline-child", "fixed-a", "fixed-b", "final"))
    parser.add_argument("--project", type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--control-commit", required=True)
    args = parser.parse_args(argv)
    if args.phase == "final":
        result = final(args.evidence.resolve(strict=True), args.control_commit)
        save(args.evidence / "final.json", result)
        print(json.dumps(result, ensure_ascii=True), flush=True)
        return 0
    phase = "baseline" if args.phase == "baseline-child" else args.phase
    project = args.project.resolve(strict=True)
    evidence = args.evidence.absolute()
    if args.phase != "baseline-child":
        evidence.mkdir(parents=True, exist_ok=False)
    report = dict(schema=1, phase=phase, status="FAIL", source_only=True,
                  application_build="NOT_RUN", application_install="NOT_RUN",
                  installed_schema_update="NOT_RUN",
                  started_at=datetime.now(timezone.utc).isoformat())
    failure = None
    try:
        report["identity_before"] = source_identity(project, phase, args.control_commit)
        report["runtime"] = runtime(project, phase)
        if args.phase == "baseline-child":
            code = baseline_child(project, evidence)
            observed = json.loads((evidence / "observed-native-failure.json").read_text(encoding="utf-8"))
            observed["source_before"] = report["identity_before"]
            observed["source_after"] = source_identity(project, phase, args.control_commit)
            # This is the same owned observation document; retain its original
            # provisional contents separately before adding source proof.
            provisional = evidence / "observed-native-failure.json"
            provisional.rename(evidence / "observed-native-failure-provisional.json")
            save(provisional, observed)
            return code
        run_phase(phase, project, evidence, args.control_commit, report)
    except BaseException as error:
        failure = error
        report["status"] = "FAIL"
        report["error"] = type(error).__name__ + ": " + str(error)
        report["error_notes"] = list(getattr(error, "__notes__", ()))
        (evidence / ("child-failure.txt" if args.phase == "baseline-child" else "failure.txt")).write_text(
            traceback.format_exc(), encoding="utf-8")
    finally:
        if args.phase != "baseline-child":
            try:
                report["identity_after"] = source_identity(project, phase, args.control_commit)
            except BaseException as error:
                report["status"] = "FAIL"
                report["identity_after_error"] = type(error).__name__ + ": " + str(error)
                if failure is None:
                    failure = error
            report["finished_at"] = datetime.now(timezone.utc).isoformat()
            save(evidence / "result.json", report)
            print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if failure is None and report["status"] in ("PASS", "REPRODUCED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
