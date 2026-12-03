"""One actual final-wheel Ukrainian ASR smoke through the unchanged private worker.
The broader EN, Ukrainian corpus and control qualifications retain their 5ed
identities. This helper performs one new job, with no model or runtime mutation.
"""
from __future__ import annotations
import argparse, hashlib, importlib.util, json, os, re, shutil, sys, tempfile, time
from pathlib import Path
from carr_library.audio.jobs import file_identity, regular_file, verified_reader
from carr_library.audio.model_manifest import LocalModelManifest, local_path

BASE_SOURCE = "5ed318b712e13f46206d1cf14988a1927f174564"
CORPUS_HELPER_SHA = "edd185cf9a9dd0d233a8380427817ab87650ed16fdffbbc6924d81cd9675c3b7"
PENDING = 32 * 1024**2
BACKEND_PREFIXES = ("carr-library/src/carr_library/audio/",
                    "carr-library/src/carr_library/operations/")
BACKEND_EXACT = {"carr-library/scripts/supplied_asr_v43_bridge.py",
                 "carr-library/scripts/prepare_supplied_asr.py"}

def load_corpus(path):
    path = local_path(path)
    before = regular_file(path)
    if before.st_nlink != 1 or before.st_size > 128 * 1024:
        raise ValueError("The fixed-corpus helper must be bounded and independent.")
    with verified_reader(path, expected_identity=file_identity(before)) as stream:
        raw = stream.read(128 * 1024 + 1)
    if len(raw) != before.st_size or hashlib.sha256(raw).hexdigest() != CORPUS_HELPER_SHA:
        raise ValueError("The reviewed fixed-corpus helper changed.")
    spec = importlib.util.spec_from_file_location("final_smoke_corpus_guards", path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module

def backend_tree(b, repo, commit):
    raw = b.source_git(repo, "ls-tree", "-rz", "--full-tree", commit, "--",
        "carr-library/src/carr_library", *sorted(BACKEND_EXACT))
    result = {}
    for row in raw.split(b"\0"):
        if not row:
            continue
        metadata, path_raw = row.split(b"\t", 1)
        path = path_raw.decode("utf-8")
        selected = (path.startswith(BACKEND_PREFIXES) or path in BACKEND_EXACT or
            path.startswith("carr-library/src/carr_library/transcription") and path.endswith(".py"))
        if selected:
            mode, kind, blob = metadata.decode("ascii").split()
            if kind != "blob" or mode not in ("100644", "100755") or path in result:
                raise ValueError("The original ASR boundary contains an unexpected entry.")
            result[path] = dict(mode=mode, blob=blob)
    if len(result) < 80 or not BACKEND_EXACT <= set(result):
        raise ValueError("The complete original ASR boundary was not found.")
    return result

def run(args):
    c = load_corpus(args.corpus_helper)
    b = c.load_linux_helper(args.linux_helper)
    repo = local_path(args.repo)
    if not re.fullmatch("[0-9a-f]{40}", args.source_commit) or args.source_commit == BASE_SOURCE:
        raise ValueError("Supply the new final application commit.")
    if not re.fullmatch("[0-9a-f]{64}", args.wheel_sha256):
        raise ValueError("Supply the exact new final application wheel SHA256.")
    app = b.installed_application(args.application_wheel, args.wheel_sha256, repo, args.source_commit)
    original_backend = backend_tree(b, repo, BASE_SOURCE)
    current_backend = backend_tree(b, repo, args.source_commit)
    if current_backend != original_backend:
        raise ValueError("This minimal smoke requires the already-qualified complete ASR boundary unchanged.")
    for relative, expected in (
        (c.UK_HELPER_PATH, c.UK_HELPER_SHA256),
        ("carr-library/src/carr_library/transcription_quality.py", c.SCORER_SHA256)):
        raw = b.source_git(repo, "show", args.source_commit + ":" + relative)
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("The fixed input or observed-word scoring contract changed.")
    work, companion = b.work_paths(args.work)
    inputs = local_path(args.inputs_root)
    archive = local_path(args.input_archive)
    if not archive.is_relative_to(inputs):
        raise ValueError("The fixed archive must be inside its accounted input root.")
    pins = b.constants(repo)
    manifest_path = companion / "runtime-manifest.json"
    manifest = LocalModelManifest.load(manifest_path, engine="supplied-whisper",
                                       expected_sha256=c.RUNTIME_SHA256)
    preparation = json.loads(c.snapshot(companion / "provenance/linux-runtime-preparation.json", 2 * 1024**2))
    expected_settings = dict(protocol=b.PROTOCOL, interpreter=preparation["interpreter"],
        worker="supplied_asr_v43_bridge.py", models_dir="models", model="small",
        languages=["en", "uk"], devices=["cpu"], compute_types=["int8"], tasks=["transcribe"])
    bridge_sha = hashlib.sha256(b.source_git(repo, "show", args.source_commit + ":" + b.BRIDGE)).hexdigest()
    expected_files = {"supplied_v43.py": b.PREPARED_SHA, "provenance/owner-original.py": b.ORIGINAL_SHA,
                      "supplied_asr_v43_bridge.py": bridge_sha}
    expected_files.update({"models/small/" + name: sha for name, (_size, sha) in pins["MODEL_FILES"].items()})
    if (manifest.model_id != pins["MODEL_REPOSITORY"] or manifest.revision != pins["MODEL_REVISION"]
            or manifest.settings != expected_settings
            or any(dict(manifest.files).get(name) != sha for name, sha in expected_files.items())):
        raise ValueError("The original private worker, model or runtime settings differ.")
    before = manifest.verify(require_complete=True, require_unlinked=True)
    planned_run = local_path(args.run_root, must_exist=False)
    planned_evidence = local_path(args.evidence, must_exist=False)
    additional = [local_path(path) for path in args.accounted_root]
    roots = [work, inputs, planned_run, planned_evidence, *additional, repo]
    if any(a == z or a.is_relative_to(z) or z.is_relative_to(a)
           for index, a in enumerate(roots) for z in roots[index + 1:]):
        raise ValueError("All accounted roots and source must be separate ordinary trees.")
    if planned_run.parent != local_path("/dev/shm"):
        raise ValueError("Use a fresh direct child of the declared output volume.")
    live, evidence = c.fresh_directory(planned_run), c.fresh_directory(planned_evidence)
    data, temporary = live / "library", live / "temporary"
    data.mkdir(mode=0o700)
    temporary.mkdir(mode=0o700)
    retained = evidence / "library"
    retained.mkdir(mode=0o700)
    retained_jobs = retained / "transcription-jobs"
    retained_jobs.mkdir(mode=0o700)
    for key in ("PYTHONHOME", "PYTHONPATH", "LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT"):
        os.environ.pop(key, None)
    os.environ.update(TMPDIR=str(temporary), TEMP=str(temporary), TMP=str(temporary),
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
        DO_NOT_TRACK="1", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
    tempfile.tempdir = None
    environment = dict(os.environ)
    report = dict(schema="res07-final-installed-original-worker-smoke-v1", status="RUNNING",
        application=app, application_source_commit=args.source_commit, application_wheel_sha256=args.wheel_sha256,
        unchanged_backend_base=BASE_SOURCE, unchanged_backend_files=current_backend,
        runtime_manifest_sha256=c.RUNTIME_SHA256, runtime_before=before, calls=[], budget_observations=[],
        original_worker_sha256=b.ORIGINAL_SHA, prepared_worker_sha256=b.PREPARED_SHA,
        platform="linux", native_windows_execution="NOT_RUN", full_quality_acceptance="NOT_CLAIMED",
        numerical_word_error_threshold="NOT_DEFINED_BY_CANONICAL_CORPUS_CONTRACT",
        prior_EN_UK_control_results="Remain qualified on 5ed; this report contains only the one actual new-wheel job.",
        network_scope="Original offline bridge audit and offline environment; no kernel-level egress claim")
    started, sequence = time.monotonic(), 0

    def budget(stage, pending=0):
        sizes = {str(root): b.current_size(root) for root in (work, inputs, live, evidence, *additional)}
        peak = sum(sizes.values()) + pending + b.helper.RESERVE
        if peak > b.helper.LIMIT:
            raise ValueError("The unchanged1.4GB joint allowance and64MiB reserve would be exceeded.")
        if min(shutil.disk_usage(live).free, shutil.disk_usage(evidence).free) < pending + b.helper.RESERVE:
            raise ValueError("The final-smoke output volume lacks its required reserve.")
        report["budget_observations"].append(dict(stage=stage, trees=sizes, pending_bytes=pending,
                                                  reserve_bytes=b.helper.RESERVE, peak_with_reserve=peak))

    def cli(arguments):
        nonlocal sequence
        sequence += 1
        command = [sys.executable, "-I", "-B", "-m", "carr_library.transcription_cli",
                   "--data-dir", str(data), *arguments]
        result = b.helper.run_process(command, env=environment, cwd=live, owned_tree=True, allow_failure=True,
            budget=b.helper.AudioBudget(timeout=240 if arguments[0] == "run" else 45, max_log_bytes=2 * 1024**2))
        prefix = evidence / ("%02d-%s" % (sequence, arguments[0]))
        b.write_bytes(prefix.with_suffix(".stdout.json"), result.stdout)
        b.write_bytes(prefix.with_suffix(".stderr.jsonl"), result.stderr)
        report["calls"].append(dict(arguments=arguments, returncode=result.returncode))
        if result.returncode:
            raise RuntimeError("Actual installed CLI failed: " + arguments[0])
        return json.loads(result.stdout)

    try:
        budget("before-smoke", PENDING)
        b.write_bytes(evidence / "qualification-helper.py", c.snapshot(__file__, 128 * 1024))
        b.write_bytes(evidence / "runtime-manifest.json", c.snapshot(manifest_path, 2 * 1024**2))
        b.write_bytes(evidence / "linux-input-review.json",
                      c.snapshot(companion / "provenance/linux-input-review.json", 2 * 1024**2))
        cases, public_inputs = c.admitted_cases(b, archive, evidence, repo)
        case = cases[0]
        if case["row_index"] != 0 or case["id"] != 1982:
            raise ValueError("The single fixed final-smoke input changed.")
        inspected = cli(["inspect-runtime", "--manifest", str(manifest_path)])
        if inspected["manifest_sha256"] != c.RUNTIME_SHA256 or inspected["executed"] is not False:
            raise ValueError("Read-only runtime admission changed the selected identity.")
        profile = cli(["register-runtime", "--manifest", str(manifest_path), "--reviewed-sha256",
                       c.RUNTIME_SHA256, "--name", "Final installed Ukrainian ASR smoke"])["id"]
        prepared = cli(["submit", str(public_inputs / case["audio"]), "--profile", profile,
            "--model", "small", "--language", "uk", "--device", "cpu", "--compute-type", "int8",
            "--task", "transcribe", "--beam-size", "1", "--parallel-files", "1",
            "--output-mode", "separate", "--no-vad", "--no-previous-text",
            "--format", "txt", "--format", "srt", "--format", "vtt", "--format", "json"])
        identity = prepared["id"]
        report["job_id"] = identity
        budget("before-actual-native-job", PENDING)
        completed = cli(["run", identity, "--profile", profile, "--timeout", "180"])
        status, verified, listed = cli(["status", identity]), cli(["verify", identity]), cli(["outputs", identity])
        outputs = listed["outputs"]
        if (status["recorded_state"] != "complete" or completed["input_count"] != 1 or completed["output_count"] != 4
                or completed["runtime_manifest_sha256"] != c.RUNTIME_SHA256
                or completed["completion_sha256"] != verified["completion_sha256"]
                or len(outputs) != 4 or len({row["path"] for row in outputs}) != 4
                or {row["format"] for row in outputs} != {"txt", "srt", "vtt", "json"}):
            raise ValueError("The final-wheel original-worker job lacks four unique verified formats.")
        job = local_path(completed["job_root"])
        if job != data / "transcription-jobs" / identity:
            raise ValueError("The completed job escaped its new owned library.")
        definition = json.loads(c.snapshot(job / "job.json", 2 * 1024**2))
        if (len(definition["inputs"]) != 1 or definition["inputs"][0]["sha256"] != case["audio_sha256"]
                or definition["inputs"][0]["bytes"] != case["bytes"]
                or definition["runtime_manifest_sha256"] != c.RUNTIME_SHA256
                or definition["settings"]["language"] != "uk"):
            raise ValueError("The final job used different retained audio or runtime settings.")
        text_row = next(row for row in outputs if row["format"] == "txt")
        reading = cli(["read", identity, "--output", text_row["path"]])
        if not reading["text"].strip():
            raise ValueError("The actual final-wheel transcript is empty.")
        results = local_path(completed["results_root"])
        if not results.is_relative_to(job / "results"):
            raise ValueError("The accepted output root escaped the completed job.")
        for row in outputs:
            payload = c.snapshot(results / row["path"], 4 * 1024**2)
            if len(payload) != row["bytes"] or hashlib.sha256(payload).hexdigest() != row["sha256"]:
                raise ValueError("A retained format changed after canonical completion.")
        json_row = next(row for row in outputs if row["format"] == "json")
        observed = json.loads(c.snapshot(results / json_row["path"], 4 * 1024**2))
        if observed["selected_language"] != "uk" or observed["text"].strip() != reading["text"].strip():
            raise ValueError("Retained text and JSON observations disagree.")
        exported = cli(["export", identity, "--output", str(live / "independent-export")])
        if (exported["status"] != "complete" or exported["files"] != 4
                or exported["completion_sha256"] != completed["completion_sha256"]):
            raise ValueError("The final saved export is incomplete.")
        export_root = live / "independent-export"
        export_receipt = json.loads(c.snapshot(export_root / "transcription-export.json", 2 * 1024**2))
        if (export_receipt["schema"] != "carr-transcription-export/1"
                or export_receipt["job_id"] != identity
                or export_receipt["completion_sha256"] != completed["completion_sha256"]
                or export_receipt["outputs"] != outputs):
            raise ValueError("The saved export receipt does not bind the accepted four formats.")
        for row in outputs:
            retained_bytes = c.snapshot(results / row["path"], 4 * 1024**2)
            exported_bytes = c.snapshot(export_root / "files" / row["path"], 4 * 1024**2)
            if (len(exported_bytes) != row["bytes"]
                    or hashlib.sha256(exported_bytes).hexdigest() != row["sha256"]
                    or exported_bytes != retained_bytes):
                raise ValueError("An exported format differs from its accepted output receipt.")
        c.copy_tree(b, job, retained_jobs / identity)
        c.copy_tree(b, live / "independent-export", evidence / "independent-export")
        report.update(status="PASS", supplied_worker_execution="PASS", input_count=1, inference_count=1,
            output_count=4, exported_files=4, completion_sha256=completed["completion_sha256"],
            input=case, selected_language="uk", detected_language=observed["detected_language"],
            transcript=reading["text"], word_review=b.review_recognized_words(case["reference"], reading["text"]),
            segments=observed["segments"], outputs=outputs)
        budget("after-retained-completion")
    except BaseException as exc:
        report.update(status="FAIL", error_type=type(exc).__name__, error=str(exc))
        raise
    finally:
        try:
            after = manifest.verify(require_complete=True, require_unlinked=True)
            if after != before:
                raise ValueError("The original sealed runtime changed during the final-wheel smoke.")
            b.require_application_checkout(repo, args.source_commit)
            report.update(runtime_after=after, runtime_unchanged="PASS")
        except BaseException as exc:
            report.update(status="FAIL", final_identity_error=str(exc))
            raise
        finally:
            report["elapsed_seconds"] = time.monotonic() - started
            b.helper.write_json(evidence / "qualification.json", report)
    print(json.dumps(dict(status=report["status"], source_commit=args.source_commit,
        wheel_sha256=args.wheel_sha256, job_id=identity, completion_sha256=report["completion_sha256"],
        output_count=4, exported_files=4, runtime_unchanged=report["runtime_unchanged"])), flush=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("corpus-helper", "linux-helper", "repo", "source-commit", "application-wheel",
                 "wheel-sha256", "work", "inputs-root", "input-archive", "run-root", "evidence"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--accounted-root", action="append", required=True)
    run(parser.parse_args())

if __name__ == "__main__":
    main()

