"""Exercise real mid-batch pause, cancellation, exclusion and fresh resume.

This Linux-only helper uses the unchanged installed product and sealed original
worker. Three pinned public FLEURS files are submitted through a recursive folder.
Cancelled native staging has no completion authority. Resume deliberately creates
a fresh attempt from the same retained inputs; it does not reuse partial inference.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import shutil
import stat
import subprocess
import sys
import tempfile
import time

from carr_library.audio.jobs import read_json
from carr_library.audio.model_manifest import LocalModelManifest, local_path
from carr_library.audio.capture_process import start_owned_process, stop_owned_process, _posix_group_quiescent

CORPUS_HELPER_SHA256 = "edd185cf9a9dd0d233a8380427817ab87650ed16fdffbbc6924d81cd9675c3b7"
MAX_CLI_LOG = 2 * 1024**2
PENDING_BYTES = 32 * 1024**2
MID_BATCH_SECONDS = 180
PAUSE_SECONDS = 30
CANCEL_SECONDS = 15
RESUME_SECONDS = 300


def load_corpus_helper(path):
    path = local_path(path)
    before = path.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size != 22145:
        raise ValueError("Use the exact reviewed standalone Ukrainian helper.")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CORPUS_HELPER_SHA256:
        raise ValueError("The reviewed Ukrainian helper identity differs.")
    spec = importlib.util.spec_from_file_location("res07_cancel_corpus_guards", path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


def process_identity(pid):
    directory = Path("/proc") / str(pid)
    try:
        raw = (directory / "stat").read_text()
        fields = raw[raw.rfind(")") + 2:].split()
        uid = next(line for line in (directory / "status").read_text().splitlines()
                   if line.startswith("Uid:")).split()[1]
        if int(uid) != os.getuid():
            raise ValueError("An observed process is not owned by this qualification user.")
        return dict(pid=pid, state=fields[0], ppid=int(fields[1]), pgrp=int(fields[2]),
                    session=int(fields[3]), start_ticks=int(fields[19]),
                    executable=os.readlink(directory / "exe"),
                    argv=(directory / "cmdline").read_bytes().rstrip(b"\0").decode().split("\0"))
    except FileNotFoundError:
        return None


def descendants(parent):
    leader = process_identity(parent)
    if leader is None:
        return []
    # Some Linux executors omit task/PID/children. The process stat PPID graph
    # still exposes the actual canonical owned family, including thread children.
    directories = []
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            if len(directories) >= 4096:
                raise ValueError("The bounded process observation exceeds its global allowance.")
            directories.append(entry)
    children = {}
    for directory in directories:
        try:
            with (directory / "stat").open() as stream:
                raw = stream.read(65537)
            if len(raw) > 65536:
                raise ValueError("A process identity exceeds its bounded allowance.")
            fields = raw[raw.rfind(")") + 2:].split()
            children.setdefault(int(fields[1]), []).append((int(directory.name), fields))
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
    pending = [(parent, leader["start_ticks"], None)]
    seen = set()
    result = []
    while pending:
        pid, start_ticks, expected_parent = pending.pop()
        if pid in seen:
            raise ValueError("A cycle appeared in the observed process family.")
        seen.add(pid)
        identity = process_identity(pid)
        if identity is None:
            continue
        if (identity["start_ticks"] != start_ticks or (expected_parent is not None
                and identity["ppid"] != expected_parent)):
            raise ValueError("An observed process identity changed during family binding.")
        result.append(identity)
        pending.extend((child, int(fields[19]), pid) for child, fields in children.get(pid, []))
        if len(result) + len(pending) > 32:
            raise ValueError("The observed owned process family exceeds its bounded allowance.")
    current_leader = process_identity(parent)
    stable = ("pid", "ppid", "pgrp", "session", "start_ticks", "executable", "argv")
    if current_leader is None or any(current_leader[key] != leader[key] for key in stable):
        raise ValueError("The original CLI identity changed during family binding.")
    return result


def assert_retired(identity):
    current = process_identity(identity["pid"])
    if current is not None and current["start_ticks"] == identity["start_ticks"] and current["state"] != "Z":
        raise ValueError("An observed process from the cancelled attempt remains alive.")


def make_parents(root, *parts):
    for part in parts:
        root = root / part
        root.mkdir(mode=0o700)
    return root


def run(args):
    c = load_corpus_helper(args.corpus_helper)
    b = c.load_linux_helper(args.linux_helper)
    work, companion = b.work_paths(args.work)
    repo = local_path(args.repo)
    inputs_root = local_path(args.inputs_root)
    archive = local_path(args.input_archive)
    if not archive.is_relative_to(inputs_root):
        raise ValueError("The exact retained corpus archive must be in its accounted input root.")
    app = b.installed_application(args.application_wheel, c.APPLICATION_WHEEL_SHA256,
                                  repo, c.APPLICATION_SOURCE)
    pins = b.constants(repo)
    manifest_path = companion / "runtime-manifest.json"
    manifest = LocalModelManifest.load(manifest_path, engine="supplied-whisper",
                                       expected_sha256=c.RUNTIME_SHA256)
    preparation = json.loads(c.snapshot(companion / "provenance/linux-runtime-preparation.json", 2 * 1024**2))
    expected_settings = dict(protocol=b.PROTOCOL, interpreter=preparation["interpreter"],
        worker="supplied_asr_v43_bridge.py", models_dir="models", model="small",
        languages=["en", "uk"], devices=["cpu"], compute_types=["int8"], tasks=["transcribe"])
    expected_files = {"supplied_v43.py": b.PREPARED_SHA, "provenance/owner-original.py": b.ORIGINAL_SHA,
        "supplied_asr_v43_bridge.py": hashlib.sha256(b.helper.git_bytes(repo, b.BRIDGE)).hexdigest()}
    expected_files.update({"models/small/" + name: digest for name, (_size, digest) in pins["MODEL_FILES"].items()})
    if (manifest.model_id != pins["MODEL_REPOSITORY"] or manifest.revision != pins["MODEL_REVISION"]
            or manifest.settings != expected_settings
            or any(dict(manifest.files).get(name) != digest for name, digest in expected_files.items())):
        raise ValueError("The sealed original worker, model or protocol differs.")
    before = manifest.verify(require_complete=True, require_unlinked=True)
    planned_run = local_path(args.run_root, must_exist=False)
    planned_evidence = local_path(args.evidence, must_exist=False)
    additional = [local_path(path) for path in args.accounted_root]
    roots = [work, inputs_root, planned_run, planned_evidence, *additional, repo]
    if any(left == right or left.is_relative_to(right) or right.is_relative_to(left)
           for index, left in enumerate(roots) for right in roots[index + 1:]):
        raise ValueError("All accounted roots and source must be distinct ordinary trees.")
    if planned_run.parent != local_path("/dev/shm"):
        raise ValueError("Use a fresh direct child of the declared /dev/shm output volume.")
    run_root = c.fresh_directory(planned_run)
    evidence = c.fresh_directory(planned_evidence)
    data = make_parents(run_root, "library")
    temporary = make_parents(run_root, "temporary")
    retained_cancelled = make_parents(evidence, "cancelled", "library", "transcription-jobs")
    retained_resumed = make_parents(evidence, "resumed", "library", "transcription-jobs")
    for key in ("PYTHONHOME", "PYTHONPATH", "LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT"):
        os.environ.pop(key, None)
    os.environ.update(TMPDIR=str(temporary), TEMP=str(temporary), TMP=str(temporary),
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
        DO_NOT_TRACK="1", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
    tempfile.tempdir = None
    environment = dict(os.environ)
    report = dict(schema="res07-private-linux-cancel-resume-v1", status="RUNNING",
        application=app, application_source_commit=c.APPLICATION_SOURCE,
        runtime_manifest_sha256=c.RUNTIME_SHA256, runtime_source_commit=b.SOURCE,
        original_worker_sha256=b.ORIGINAL_SHA, prepared_worker_sha256=b.PREPARED_SHA,
        runtime_before=before, platform=sys.platform, model_id=manifest.model_id,
        model_revision=manifest.revision, calls=[], progress=[], budget_observations=[],
        windows_execution="NOT_RUN", full_quality_acceptance="NOT_CLAIMED",
        scope="Actual original worker: three-file recursive batch, acknowledged pause, same-job exclusion, cancelled attempt, fresh controlled resume and verified exports.",
        resume_semantics="Fresh attempt from unchanged retained inputs; uncommitted cancelled staging is not reused.",
        network_scope="Existing bridge audit and offline flags; no kernel-level egress claim")
    started = time.monotonic()
    active = None
    native = None
    active_streams = []
    sequence = 0

    def write_json(name, value):
        b.helper.write_json(evidence / name, value)

    def budget(stage, pending=0):
        sizes = {str(root): b.current_size(root) for root in (work, inputs_root, run_root, evidence, *additional)}
        total = sum(sizes.values())
        peak = total + pending + b.helper.RESERVE
        if peak > b.helper.LIMIT:
            raise ValueError("The unchanged 1.4 GB input/output allowance and 64 MiB reserve would be exceeded.")
        if min(shutil.disk_usage(run_root).free, shutil.disk_usage(evidence).free) < pending + b.helper.RESERVE:
            raise ValueError("A qualification output volume lacks the unchanged reserve.")
        report["budget_observations"].append(dict(stage=stage, trees=sizes,
            measured_bytes=total, pending_bytes=pending, reserve_bytes=b.helper.RESERVE, peak_with_reserve=peak))

    def command(arguments):
        return [sys.executable, "-I", "-B", "-m", "carr_library.transcription_cli",
                "--data-dir", str(data), *arguments]

    def record_call(arguments):
        nonlocal sequence
        sequence += 1
        record = dict(sequence=sequence, command=arguments[0], arguments=arguments, returncode=None)
        report["calls"].append(record)
        prefix = evidence / ("%02d-%s" % (sequence, arguments[0]))
        return record, prefix

    def cli(arguments, expected=0):
        record, prefix = record_call(arguments)
        result = b.helper.run_process(command(arguments), env=environment, cwd=run_root,
            owned_tree=True, allow_failure=True,
            budget=b.helper.AudioBudget(timeout=45, max_log_bytes=MAX_CLI_LOG))
        b.write_bytes(prefix.with_suffix(".stdout.json"), result.stdout)
        b.write_bytes(prefix.with_suffix(".stderr.jsonl"), result.stderr)
        record["returncode"] = result.returncode
        if result.returncode != expected:
            raise RuntimeError("Installed CLI returned an unexpected result: " + arguments[0])
        value = json.loads(result.stdout) if result.stdout.strip() else None
        return value, result.stderr.decode("utf-8")

    def start_cli(arguments):
        nonlocal active, active_streams
        record, prefix = record_call(arguments)
        active_streams = [prefix.with_suffix(".stdout.json").open("xb"),
                          prefix.with_suffix(".stderr.jsonl").open("xb")]
        active = start_owned_process(command(arguments), cwd=run_root, env=environment,
                                     stdout=active_streams[0], stderr=active_streams[1])
        record["pid"] = active.pid
        return record, prefix

    def check_logs():
        for stream in active_streams:
            if os.fstat(stream.fileno()).st_size > MAX_CLI_LOG:
                raise ValueError("An actual CLI attempt exceeded its bounded diagnostic allowance.")

    def finish_cli(record, prefix, expected, deadline):
        nonlocal active, active_streams
        while active.poll() is None:
            check_logs()
            if time.monotonic() >= deadline:
                raise TimeoutError("The actual CLI attempt exceeded its declared phase deadline.")
            time.sleep(.05)
        check_logs()
        record["returncode"] = active.returncode
        stop_owned_process(active)
        record["cli_family_quiescent"] = True
        for stream in active_streams:
            stream.close()
        active_streams = []
        active = None
        raw = c.snapshot(prefix.with_suffix(".stdout.json"), MAX_CLI_LOG)
        if record["returncode"] != expected:
            raise RuntimeError("Actual CLI attempt exited unexpectedly; preserved raw diagnostics.")
        return json.loads(raw) if raw.strip() else None

    def state(job):
        try:
            execution = read_json(job / "execution.json", limit=1024 * 1024)
            status = read_json(job / "job_status.json", limit=1024 * 1024)
        except (FileNotFoundError, ValueError):
            return None
        if (execution.get("state") != "running" or status.get("run_id") != execution.get("run_id")
                or status.get("protocol") != b.PROTOCOL or status.get("total") != 3
                or type(status.get("done")) is not int or not 0 <= status["done"] <= 3):
            return None
        row = dict(run_id=execution["run_id"], state=status.get("state"), done=status["done"],
                   total=3, elapsed_seconds=time.monotonic() - started)
        if not report["progress"] or any(report["progress"][-1][key] != row[key] for key in ("run_id", "state", "done")):
            report["progress"].append(row)
            if len(report["progress"]) > 128:
                raise ValueError("The actual progress history exceeded its bounded allowance.")
        return row

    def wait_state(job, predicate, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            check_logs()
            if active.poll() is not None:
                raise RuntimeError("The actual worker ended before the required control observation.")
            observed = state(job)
            if observed is not None and predicate(observed):
                return observed
            time.sleep(.05)
        raise TimeoutError("The actual worker did not reach the bounded control observation.")

    try:
        budget("before-public-inputs", PENDING_BYTES)
        cases, public_inputs = c.admitted_cases(b, archive, evidence, repo)
        b.write_bytes(evidence / "runtime-manifest.json", c.snapshot(manifest_path, 2 * 1024**2))
        b.write_bytes(evidence / "linux-input-review.json",
                      c.snapshot(companion / "provenance/linux-input-review.json", 2 * 1024**2))
        selected_folder = make_parents(run_root, "selected-folder")
        nested = make_parents(selected_folder, "nested")
        for index, case in enumerate(cases):
            target = (nested if index == 2 else selected_folder) / case["audio"]
            b.write_bytes(target, c.snapshot(public_inputs / case["audio"], case["bytes"]))
        inspected, _ = cli(["inspect-runtime", "--manifest", str(manifest_path)])
        if inspected["manifest_sha256"] != c.RUNTIME_SHA256 or inspected["executed"] is not False:
            raise ValueError("Runtime inspection changed the selected identity.")
        registered, _ = cli(["register-runtime", "--manifest", str(manifest_path),
            "--reviewed-sha256", c.RUNTIME_SHA256, "--name", "Private Linux bounded batch recovery"])
        profile = registered["id"]
        prepared, _ = cli(["submit", str(selected_folder), "--recursive", "--profile", profile,
            "--model", "small", "--language", "uk", "--device", "cpu", "--compute-type", "int8",
            "--task", "transcribe", "--beam-size", "1", "--parallel-files", "1",
            "--output-mode", "separate", "--no-vad", "--no-previous-text",
            "--format", "txt", "--format", "srt", "--format", "vtt", "--format", "json"])
        identity = prepared["id"]
        report["job_id"] = identity
        job = local_path(data / "transcription-jobs" / identity)
        definition_raw = c.snapshot(job / "job.json", 2 * 1024**2)
        definition = json.loads(definition_raw)
        expected_inputs = sorted((row["bytes"], row["audio_sha256"]) for row in cases)
        if (sorted((row["bytes"], row["sha256"]) for row in definition["inputs"]) != expected_inputs
                or definition["runtime_manifest_sha256"] != c.RUNTIME_SHA256
                or definition["settings"]["parallel_files"] != 1
                or not any("/nested/" in row["path"] for row in definition["inputs"])):
            raise ValueError("The recursive batch does not preserve the exact three pinned inputs and single-file concurrency.")
        definition_sha = hashlib.sha256(definition_raw).hexdigest()
        report["job_definition_sha256"] = definition_sha
        write_json("prepared-batch.json", dict(job_id=identity, definition_sha256=definition_sha,
            inputs=definition["inputs"], settings=definition["settings"]))
        budget("before-original-attempt", PENDING_BYTES)
        initial_call, initial_prefix = start_cli(["run", identity, "--profile", profile, "--timeout", "240"])
        active_status = wait_state(job, lambda row: 1 <= row["done"] < 3, MID_BATCH_SECONDS)
        family = descendants(active.pid)
        expected_argv = [str(manifest.asset(manifest.settings["interpreter"])), "-B", "-I",
                         str(manifest.asset(manifest.settings["worker"])), "--job-dir", str(job)]
        write_json("observed-before-pause.json", dict(progress=active_status, family=family,
            expected_worker_argv=expected_argv, discovery="Bounded proc stat PPID graph"))
        workers = [row for row in family if row["argv"] == expected_argv]
        if len(workers) != 1 or workers[0]["pgrp"] != workers[0]["pid"]:
            raise ValueError("The actually started original worker family could not be bound to this job.")
        native = workers[0]
        write_json("active-before-pause.json", dict(progress=active_status, family=family, original_worker=native))
        cli(["pause", identity])
        paused = wait_state(job, lambda row: row["state"] == "paused" and 1 <= row["done"] < 3, PAUSE_SECONDS)
        if paused["run_id"] != active_status["run_id"]:
            raise ValueError("The paused acknowledgment belongs to another attempt.")
        write_json("paused.json", paused)
        config_before_duplicate = c.snapshot(job / "job_config.json", 2 * 1024**2)
        duplicate_started = time.monotonic()
        _, duplicate_error = cli(["run", identity, "--profile", profile, "--timeout", "30"], expected=1)
        if "Another render is already using this project" not in duplicate_error:
            raise ValueError("The second start was not refused by the canonical active-project exclusion.")
        current_native = process_identity(native["pid"])
        if (current_native is None or current_native["start_ticks"] != native["start_ticks"]
                or c.snapshot(job / "job_config.json", 2 * 1024**2) != config_before_duplicate):
            raise ValueError("A concurrent start changed the original active attempt.")
        write_json("concurrent-start-denied.json", dict(status="PASS",
            elapsed_seconds=time.monotonic() - duplicate_started, original_worker=native,
            same_config=True, returncode=1, reason="Canonical active-project lock refused a second start."))
        cancel_started = time.monotonic()
        cli(["cancel", identity])
        finish_cli(initial_call, initial_prefix, 130, cancel_started + CANCEL_SECONDS)
        cancel_elapsed = time.monotonic() - cancel_started
        if cancel_elapsed > CANCEL_SECONDS or not _posix_group_quiescent(native["pid"]):
            raise ValueError("The actual cancelled worker family did not quiesce within the fixed bound.")
        for observed_process in family:
            assert_retired(observed_process)
        cancelled_status, _ = cli(["status", identity])
        execution = cancelled_status["execution"]
        if (cancelled_status["recorded_state"] != "cancelled"
                or execution["run_id"] != active_status["run_id"] or execution["exit_code"] != 130
                or execution["termination"]["reason"] != "worker_stopped"
                or (job / "logs/completion-v1.json").exists()
                or any(path.is_file() for path in (job / "results").rglob("*"))
                or c.snapshot(job / "job.json", 2 * 1024**2) != definition_raw):
            raise ValueError("Cancelled state, empty publication or retained input authority differs.")
        cli(["verify", identity], expected=1)
        cancelled_execution = c.snapshot(job / "execution.json", 1024 * 1024)
        c.copy_tree(b, job, retained_cancelled / identity)
        report["cancellation"] = dict(status="PASS", cancelled_run_id=active_status["run_id"],
            acknowledged_progress=paused, elapsed_seconds=cancel_elapsed, bound_seconds=CANCEL_SECONDS,
            native_exit_code=130, cli_exit_code=130, native_family_quiescent=True,
            observed_processes_retired=True, no_completion_authority=True,
            execution_sha256=hashlib.sha256(cancelled_execution).hexdigest())
        report["same_job_concurrency_exclusion"] = "PASS"
        write_json("cancelled-attempt.json", report["cancellation"])
        print(json.dumps(dict(stage="CANCELLED_PERSISTED", job_id=identity,
            done_before_stop=paused["done"], total=3, seconds=cancel_elapsed)), flush=True)
        budget("after-cancelled-copy", PENDING_BYTES)
        resumed_call, resumed_prefix = start_cli(["resume", identity, "--profile", profile, "--timeout", "240"])
        resume_deadline = time.monotonic() + RESUME_SECONDS
        resumed_running = wait_state(job, lambda row: row["run_id"] != active_status["run_id"], MID_BATCH_SECONDS)
        resumed_family = descendants(active.pid)
        write_json("observed-resumed-family.json", dict(progress=resumed_running, family=resumed_family,
            expected_worker_argv=expected_argv, discovery="Bounded proc stat PPID graph"))
        resumed_workers = [row for row in resumed_family if row["argv"] == expected_argv]
        if len(resumed_workers) != 1 or resumed_workers[0]["pgrp"] != resumed_workers[0]["pid"]:
            raise ValueError("The actual resumed original worker family could not be bound.")
        native = resumed_workers[0]
        write_json("resumed-running.json", dict(progress=resumed_running, family=resumed_family, original_worker=native))
        completed = finish_cli(resumed_call, resumed_prefix, 0, resume_deadline)
        if not _posix_group_quiescent(native["pid"]):
            raise ValueError("The actual resumed worker family is not quiescent.")
        for observed_process in resumed_family:
            assert_retired(observed_process)
        native = None
        resumed_status, _ = cli(["status", identity])
        verified, _ = cli(["verify", identity])
        listed, _ = cli(["outputs", identity])
        if (resumed_status["recorded_state"] != "complete" or completed["input_count"] != 3
                or completed["output_count"] != 12 or completed["run_id"] == active_status["run_id"]
                or completed["runtime_manifest_sha256"] != c.RUNTIME_SHA256
                or verified["completion_sha256"] != completed["completion_sha256"]
                or c.snapshot(job / "job.json", 2 * 1024**2) != definition_raw):
            raise ValueError("The fresh resumed attempt did not commit one complete unchanged batch.")
        outputs = listed["outputs"]
        for index in range(3):
            if {row["format"] for row in outputs if row["source_indexes"] == [index]} != {"txt", "srt", "vtt", "json"}:
                raise ValueError("A resumed input lacks all four exact verified formats.")
        if len(outputs) != 12 or len({row["path"] for row in outputs}) != 12:
            raise ValueError("The resumed batch duplicated or omitted published output paths.")
        for row in outputs:
            if row["format"] == "txt":
                reading, _ = cli(["read", identity, "--output", row["path"]])
                if not reading["text"].strip():
                    raise ValueError("A resumed actual transcript is empty.")
        history = [path for path in (job / "history").glob("*/execution.json")
                   if c.snapshot(path, 1024 * 1024) == cancelled_execution]
        if len(history) != 1:
            raise ValueError("The original cancelled execution was not retained exactly once as history.")
        exported, _ = cli(["export", identity, "--output", str(run_root / "independent-export")])
        if exported["status"] != "complete" or exported["files"] != 12:
            raise ValueError("Independent saved export did not contain all resumed formats.")
        c.copy_tree(b, job, retained_resumed / identity)
        c.copy_tree(b, run_root / "independent-export", evidence / "independent-export")
        report["resumption"] = dict(status="PASS", fresh_run_id=completed["run_id"],
            completion_sha256=completed["completion_sha256"], unchanged_retained_definition=True,
            cancelled_execution_history=str(history[0].relative_to(job)),
            input_count=3, output_count=12, unique_published_paths=True, exported_files=12,
            native_family_quiescent=True, observed_processes_retired=True,
            partial_inference_reuse="NOT_CLAIMED")
        write_json("resumed-attempt.json", report["resumption"])
        budget("after-resumed-copy")
        report["status"] = "PASS"
    except BaseException as error:
        report.update(status="FAIL", error_type=type(error).__name__, error=str(error))
        raise
    finally:
        cleanup_error = None
        try:
            if active is not None:
                if active.poll() is None:
                    active.send_signal(signal.SIGINT)
                    try:
                        active.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        cleanup_error = "The CLI did not settle after its bounded interrupt."
                    except Exception as error:
                        cleanup_error = type(error).__name__ + ": " + str(error)
                stop_owned_process(active)
                for stream in active_streams:
                    stream.close()
                active_streams = []
            if native is not None and not _posix_group_quiescent(native["pid"]):
                current = process_identity(native["pid"])
                if (current is not None and current["start_ticks"] == native["start_ticks"]
                        and current["pgrp"] == native["pid"]):
                    os.killpg(native["pid"], signal.SIGTERM)
                    deadline = time.monotonic() + 2
                    while time.monotonic() < deadline and not _posix_group_quiescent(native["pid"]):
                        time.sleep(.05)
                    if not _posix_group_quiescent(native["pid"]):
                        os.killpg(native["pid"], signal.SIGKILL)
                        deadline = time.monotonic() + 2
                        while time.monotonic() < deadline and not _posix_group_quiescent(native["pid"]):
                            time.sleep(.05)
                cleanup_error = cleanup_error or "Additional cleanup was required for the exact observed native family."
                if not _posix_group_quiescent(native["pid"]):
                    cleanup_error += " Quiescence remains unconfirmed."
            if cleanup_error:
                raise RuntimeError(cleanup_error)
            after = manifest.verify(require_complete=True, require_unlinked=True)
            if after != before:
                raise ValueError("The original sealed runtime changed during control qualification.")
            report.update(runtime_after=after, runtime_unchanged="PASS")
        except BaseException as error:
            report.update(status="FAIL", cleanup_or_runtime_error=str(error))
            raise
        finally:
            report["elapsed_seconds"] = time.monotonic() - started
            write_json("qualification.json", report)
    print(json.dumps({key: report[key] for key in ("status", "job_id", "runtime_unchanged",
        "same_job_concurrency_exclusion", "cancellation", "resumption")}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("corpus-helper", "linux-helper", "repo", "work", "application-wheel",
                 "input-archive", "inputs-root", "run-root", "evidence"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--accounted-root", type=Path, action="append", required=True,
                        help="Additional retained ASR input/evidence trees, each counted without overlap.")
    run(parser.parse_args())


if __name__ == "__main__":
    main()
