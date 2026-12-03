"""Source-only bridge to the existing bounded, owned process-family runner.

The bridge does not grant driver trust. It captures one already-qualified
native command, including nonzero exits, and cannot report completion until the
shared process-family cleanup has settled. No parent pipe is read by PowerShell.
"""
from argparse import ArgumentParser
from hashlib import sha256
import importlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import traceback


ROOT = Path(__file__).resolve().parents[1]
MAX_LOG = 1024 * 1024
SOURCE_MODULES = {
    "carr_library": "src/carr_library/__init__.py",
    "carr_library.offline_policy": "src/carr_library/offline_policy.py",
    "carr_library.audio": "src/carr_library/audio/__init__.py",
    "carr_library.audio.capture_types": "src/carr_library/audio/capture_types.py",
    "carr_library.audio.cleanup": "src/carr_library/audio/cleanup.py",
    "carr_library.audio.windows_job": "src/carr_library/audio/windows_job.py",
    "carr_library.audio.capture_process": "src/carr_library/audio/capture_process.py",
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def source_support():
    try:
        importlib.metadata.distribution("universal-research-library")
    except importlib.metadata.PackageNotFoundError:
        pass
    else:
        raise AssertionError("The prerequisite bridge requires an uninstalled application source checkout.")
    source = ROOT / "src"
    if str(source) not in sys.path:
        sys.path.insert(0, str(source))
    files = []
    for name, relative in SOURCE_MODULES.items():
        module = importlib.import_module(name)
        observed = getattr(module, "__file__", None)
        require(observed is not None and Path(observed).resolve(strict=True) == (ROOT / relative).resolve(strict=True),
                "The owned process helper came from another application source.")
        payload = (ROOT / relative).read_bytes()
        files.append(dict(path=relative, bytes=len(payload), sha256=sha256(payload).hexdigest()))
    return (importlib.import_module("carr_library.audio.capture_process"),
            importlib.import_module("carr_library.audio.capture_types"), files)


def execute_command(command, directory, seconds):
    try:
        require(type(seconds) is int and 1 <= seconds <= 60, "Use a bounded prerequisite command deadline.")
        require(type(command) is list and 1 <= len(command) <= 32
                and all(type(value) is str and "\x00" not in value and len(value) <= 4096 for value in command)
                and Path(command[0]).is_absolute(), "Use one explicit bounded native command vector.")
        process, values, source_files = source_support()
    except BaseException as first:
        first._prerequisite_family_cleanup = "NOT_STARTED"
        raise
    try:
        result = process.run_process(
            command, cwd=directory, env=os.environ.copy(),
            budget=values.AudioBudget(timeout=seconds, max_log_bytes=MAX_LOG),
            owned_tree=True, allow_failure=True)
    except values.AudioCleanupPending as first:
        # A deadline is not permission to discard the native member handles.
        # Keep the exact shared owner alive until its real quiescent event.
        noted = set()
        while not first.cleanup_owner.quiescent_event.is_set():
            try:
                process.wait_for_cleanup(first)
            except BaseException as cleanup:
                note = "Owned prerequisite cleanup also raised: " + repr(cleanup)
                if note not in noted:
                    first.add_note(note)
                    noted.add(note)
                if not first.cleanup_owner.quiescent_event.is_set():
                    first.cleanup_owner.quiescent_event.wait(.05)
        first._prerequisite_family_cleanup = "SETTLED"
        raise
    except BaseException as first:
        # Exception type is not a completion witness: the shared runner can
        # be interrupted after creation but before entering its cleanup try.
        # With no retained owner/event to observe, the parent must keep scope.
        first._prerequisite_family_cleanup = "NOT_CONFIRMED"
        raise
    try:
        require(type(result.returncode) is int and type(result.stdout) is bytes and type(result.stderr) is bytes
                and len(result.stdout) <= MAX_LOG and len(result.stderr) <= MAX_LOG,
                "The owned runner returned incomplete or unbounded native output.")
    except BaseException as first:
        first._prerequisite_family_cleanup = "SETTLED"
        raise
    return result, source_files


def file_record(path):
    data = path.read_bytes()
    return dict(path=str(path), bytes=len(data), sha256=sha256(data).hexdigest())


def write_bytes(path, payload):
    with path.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())


def main(argv=None):
    parser = ArgumentParser()
    parser.add_argument("--request", required=True, type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args(argv)
    require(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.environ.get("RUNNER_OS") == "Windows",
            "The native prerequisite bridge requires a disposable hosted Windows runner.")
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            "Run the prerequisite bridge with -I -B -X utf8.")
    runner = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    require(Path(sys.executable).resolve(strict=True).is_relative_to(runner),
            "Use the already-prepared Python inside RUNNER_TEMP.")
    request_path = args.request.resolve(strict=True)
    require(request_path.is_relative_to(runner) and request_path.stat().st_size <= 65536,
            "The current prerequisite request is outside its bound or owned directory.")
    request_bytes = request_path.read_bytes()
    request = json.loads(request_bytes)
    require(type(request) is dict and set(request) ==
            {"schema", "source_commit", "executable", "arguments", "work_directory", "log_path", "timeout"}
            and type(request["schema"]) is int and request["schema"] == 1
            and type(request["source_commit"]) is str
            and re.fullmatch(r"[0-9a-f]{40}", request["source_commit"]) is not None
            and type(request["arguments"]) is list, "The owned command request is incomplete.")
    source_commit = subprocess.check_output(
        ["git", "--no-replace-objects", "rev-parse", "HEAD"], cwd=ROOT, text=True, timeout=10).strip()
    require(source_commit == request["source_commit"] == os.environ.get("GITHUB_SHA"),
            "The native prerequisite bridge must use this exact current checkout.")
    work = Path(request["work_directory"]).resolve(strict=True)
    log = Path(request["log_path"])
    response = args.receipt
    require(work.is_relative_to(runner) and log.parent.resolve(strict=True) == work
            and re.fullmatch(r"vbcable-(kernel-[0-3]|install|remove-device|delete-package)\.log", log.name) is not None
            and request_path == Path(str(log) + ".request.json")
            and response == Path(str(log) + ".process.json") and not response.exists()
            and not log.exists() and not Path(str(log) + ".stderr").exists(),
            "Use new exact prerequisite evidence files inside this owned work directory.")
    report = dict(schema=1, kind="carr-owned-prerequisite-command", status="FAIL",
                  source_commit=source_commit, request_sha256=sha256(request_bytes).hexdigest(),
                  script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                  owned_family_cleanup="NOT_CONFIRMED", source_files=[])
    try:
        result, files = execute_command([request["executable"], *request["arguments"]], work, request["timeout"])
        report.update(source_files=files, owned_family_cleanup="SETTLED")
        write_bytes(log, result.stdout)
        error_log = Path(str(log) + ".stderr")
        write_bytes(error_log, result.stderr)
        report.update(status="COMPLETE", exit_code=result.returncode, elapsed=result.elapsed,
                      stdout=file_record(log), stderr=file_record(error_log),
                      source_files=files, owned_family_cleanup="SETTLED")
    except BaseException as first:
        report["owned_family_cleanup"] = getattr(first, "_prerequisite_family_cleanup", report["owned_family_cleanup"])
        report["error"] = "".join(traceback.format_exception(first))
        try:
            write_bytes(response, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        except BaseException as save:
            first.add_note("Saving the owned command failure also failed: " + repr(save))
        raise
    write_bytes(response, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
