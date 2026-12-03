"""Observe six natural Ukrainian cases through the installed original worker.

This separate Linux qualification reuses three unchanged, attributed FLEURS
rows from an exact retained checkpoint. It makes no numerical quality threshold,
full-corpus, Windows, listening, translation or kernel-egress claim.
"""
from __future__ import annotations

import argparse
import ast
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import sys
import tempfile
import time
import zipfile

from carr_library.audio.jobs import file_identity, regular_file, verified_reader
from carr_library.audio.model_manifest import local_path, LocalModelManifest

APPLICATION_SOURCE = "5ed318b712e13f46206d1cf14988a1927f174564"
APPLICATION_WHEEL_SHA256 = "bf2c975ce5c52c68d33db2da30de86475c55b72f6ef21c03c5790b45994c6ea3"
LINUX_HELPER_SHA256 = "e714defdc0cf5181e356232cc4753471417224c370efe8e39f6d76abac971042"
RUNTIME_SHA256 = "a0cc6f134132f42307e4247770766db3b57fed2416d4f6f12c7ec258522bf4e1"
UK_HELPER_PATH = "carr-library/scripts/public_windows_asr_uk_quality.py"
UK_HELPER_SHA256 = "3893490fb8e867e2b753188aceeaf843ed5237632d7f05cdcc8d146ca9f24860"
SCORER_SHA256 = "66bba45a5c754a67f490ce9eca960958d38f0bab951c4e0836fe93e925ee8884"
CORPUS_REVISION = "fdd74f7cdf01fc7641ab3072b6a38d364b3667f6"
CORPUS_PATH = "uk_ua/test-00000-of-00001.parquet"
CORPUS_SHA256 = "6b495a04bc8c630f978f6e3ec071bd08d00958ea7bce524eec90a0b5105b1049"
CORPUS_BYTES = 510536923
ARCHIVE_BYTES = 5458604
ARCHIVE_SHA256 = "62517961f80e29a1b33049d24973a89a63ba0f80af44f0f4165ea0d040ffa6ff"
INPUTS = {
    "cases.json": (1146, "6b51f817bdb1f98ad08584a6b6d0bbd977ab3d5f5993bb29640279a495513c63"),
    "FLEURS-ATTRIBUTION.json": (1175, "72f4c205b5e9565b8a00a27161e1295ed520b23c9a8139e310d84261889d0092"),
    "FLEURS-ATTRIBUTION.txt": (524, "6c4d71d90caec40ea8dc458a8cb8469b9c879f8cd1cc1b558a138247bad3e57b"),
    "fleurs-uk-row-000.wav": (472378, "3fd525aa0804a05dbe27298c3ac15455a3ac6d16d4cdee572dd54b9a26c36535"),
    "fleurs-uk-row-001.wav": (453178, "20febf9e924690474134ba20a99bb53c1d8e558b70ea685ab7a22c050f77831f"),
    "fleurs-uk-row-002.wav": (606778, "7c4be286a4177c4ce2de4c28c4db375bc3dc4fd7912d9eb1711692249a99c88a"),
}


def snapshot(path, maximum):
    path = local_path(path)
    before = regular_file(path)
    if before.st_nlink != 1 or before.st_size > maximum:
        raise ValueError("Expected a bounded independent qualification input.")
    with verified_reader(path, expected_identity=file_identity(before)) as stream:
        raw = stream.read(maximum + 1)
    if len(raw) != before.st_size or len(raw) > maximum:
        raise ValueError("Qualification input changed or exceeded its allowance.")
    return raw


def load_linux_helper(path):
    path = local_path(path)
    raw = snapshot(path, 128 * 1024)
    if hashlib.sha256(raw).hexdigest() != LINUX_HELPER_SHA256:
        raise ValueError("The reviewed original-worker Linux helper differs.")
    spec = importlib.util.spec_from_file_location("uk_private_linux_guards", path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


def fresh_directory(path):
    path = local_path(path, must_exist=False)
    parent = local_path(path.parent)
    if parent.stat().st_uid != os.getuid() or path.exists() or path.is_symlink():
        raise ValueError("Use a fresh output below an owned ordinary directory.")
    path.mkdir(mode=0o700)
    if stat.S_IMODE(path.stat().st_mode) != 0o700:
        raise ValueError("Qualification output must be private.")
    return path


def copy_tree(b, source, destination):
    b.current_size(source)
    destination.mkdir(mode=0o700)
    for directory, children, files in os.walk(source, followlinks=False):
        current = destination / Path(directory).relative_to(source)
        for name in children:
            (current / name).mkdir(mode=0o700)
        for name in files:
            b.write_bytes(current / name, snapshot(Path(directory) / name, 64 * 1024**2))


def admitted_cases(b, archive, evidence, repo):
    source = b.source_git(repo, "show", APPLICATION_SOURCE + ":" + UK_HELPER_PATH)
    if hashlib.sha256(source).hexdigest() != UK_HELPER_SHA256:
        raise ValueError("The canonical selected-row and metric contract changed.")
    literals = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id.startswith("CORPUS_"):
                    literals[target.id] = ast.literal_eval(node.value)
    if literals != dict(CORPUS_REVISION=CORPUS_REVISION, CORPUS_PATH=CORPUS_PATH,
                        CORPUS_SHA256=CORPUS_SHA256, CORPUS_BYTES=CORPUS_BYTES):
        raise ValueError("The exact frozen FLEURS corpus identity changed.")
    raw = snapshot(archive, ARCHIVE_BYTES)
    if len(raw) != ARCHIVE_BYTES or hashlib.sha256(raw).hexdigest() != ARCHIVE_SHA256:
        raise ValueError("The retained natural-speech checkpoint differs.")
    folder = evidence / "public-inputs"
    folder.mkdir(mode=0o700)
    with zipfile.ZipFile(io.BytesIO(raw)) as source_zip:
        members = source_zip.infolist()
        if len(members) != 144 or sum(item.file_size for item in members) != 7877174:
            raise ValueError("The exact bounded checkpoint inventory differs.")
        seen = set()
        for item in members:
            name = item.filename
            parts = name.split("/")
            if (name in seen or item.orig_filename != name or "\\" in name
                    or PurePosixPath(name).is_absolute() or any(part in ("", ".", "..") for part in parts)
                    or item.flag_bits & 1 or stat.S_ISLNK(item.external_attr >> 16)):
                raise ValueError("Unsafe or duplicate checkpoint member.")
            seen.add(name)
        if {name for name in seen if name.startswith("public-inputs/")} != {
                "public-inputs/" + name for name in INPUTS}:
            raise ValueError("The checkpoint changes the selected public input set.")
        for name, (size, expected) in INPUTS.items():
            payload = source_zip.read("public-inputs/" + name)
            if len(payload) != size or hashlib.sha256(payload).hexdigest() != expected:
                raise ValueError("An original selected FLEURS input changed.")
            b.write_bytes(folder / name, payload)
    cases = json.loads(snapshot(folder / "cases.json", 65536))
    attribution = json.loads(snapshot(folder / "FLEURS-ATTRIBUTION.json", 65536))
    if (len(cases) != 3 or [row["row_index"] for row in cases] != [0, 1, 2]
            or [row["id"] for row in cases] != [1982, 1941, 1827]
            or attribution["revision"] != CORPUS_REVISION
            or attribution["source_file"] != CORPUS_PATH
            or attribution["license"] != "CC-BY-4.0"
            or attribution["acquisition"]["sha256"] != CORPUS_SHA256
            or attribution["acquisition"]["bytes"] != CORPUS_BYTES):
        raise ValueError("The retained input provenance differs from the exact corpus.")
    for index, row in enumerate(cases):
        expected_name = "fleurs-uk-row-%03d.wav" % index
        if (row["audio"] != expected_name or (row["bytes"], row["audio_sha256"]) != INPUTS[expected_name]
                or not isinstance(row["reference"], str) or not row["reference"].strip()
                or len(row["reference"]) > 24000):
            raise ValueError("The exact physical row selection changed.")
        audio = snapshot(folder / row["audio"], row["bytes"])
        if audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
            raise ValueError("The retained original audio is not RIFF/WAVE.")
    b.helper.write_json(evidence / "input-admission.json", dict(
        status="PASS", archive_sha256=ARCHIVE_SHA256, archive_bytes=ARCHIVE_BYTES,
        corpus_sha256=CORPUS_SHA256, corpus_bytes=CORPUS_BYTES,
        corpus_revision=CORPUS_REVISION, canonical_uk_helper_sha256=UK_HELPER_SHA256,
        selected_files=INPUTS, attribution=attribution,
        provenance_scope="Reverified exact retained selected bytes and archived corpus acquisition; full corpus not downloaded or rehashed in this run."))
    return cases, folder


def run(args):
    b = load_linux_helper(args.linux_helper)
    work, companion = b.work_paths(args.work)
    repo = local_path(args.repo)
    archive = local_path(args.input_archive)
    inputs_root = local_path(args.inputs_root)
    if not archive.is_relative_to(inputs_root):
        raise ValueError("Archive must remain in the declared bounded input workspace.")
    app = b.installed_application(args.application_wheel, APPLICATION_WHEEL_SHA256, repo, APPLICATION_SOURCE)
    scorer = Path(app["package_root"]) / "transcription_quality.py"
    if hashlib.sha256(snapshot(scorer, 128 * 1024)).hexdigest() != SCORER_SHA256:
        raise ValueError("The installed canonical word-error scorer changed.")
    for relative in ("transcription_cli.py", "transcription_service.py", "transcription_receipt.py",
                     "audio/model_manifest.py", "audio/capture_process.py"):
        if snapshot(Path(app["package_root"]) / relative, 2 * 1024**2) != b.helper.git_bytes(
                repo, "carr-library/src/carr_library/" + relative):
            raise ValueError("The installed frozen transcription boundary changed.")
    pins = b.constants(repo)
    manifest_path = companion / "runtime-manifest.json"
    manifest = LocalModelManifest.load(manifest_path, engine="supplied-whisper", expected_sha256=RUNTIME_SHA256)
    preparation = json.loads(snapshot(companion / "provenance/linux-runtime-preparation.json", 2 * 1024**2))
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
    roots = [work, inputs_root, planned_run, planned_evidence, repo]
    if any(left == right or left.is_relative_to(right) or right.is_relative_to(left)
           for index, left in enumerate(roots) for right in roots[index + 1:]):
        raise ValueError("Runtime, inputs, new evidence and source must be separate ordinary trees.")
    if planned_run.parent != local_path("/dev/shm"):
        raise ValueError("Use a fresh direct child of the declared /dev/shm output volume.")
    run_root = fresh_directory(planned_run)
    evidence = fresh_directory(planned_evidence)
    data, temporary = run_root / "library", run_root / "temporary"
    data.mkdir(mode=0o700)
    temporary.mkdir(mode=0o700)
    (evidence / "library").mkdir(mode=0o700)
    retained_jobs = evidence / "library" / "transcription-jobs"
    retained_jobs.mkdir(mode=0o700)
    for key in ("PYTHONHOME", "PYTHONPATH", "LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT"):
        os.environ.pop(key, None)
    os.environ.update(TMPDIR=str(temporary), TEMP=str(temporary), TMP=str(temporary),
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
        DO_NOT_TRACK="1", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
    tempfile.tempdir = None
    report = dict(schema="res07-private-linux-uk-observations-v1", status="RUNNING",
        application=app, application_source_commit=APPLICATION_SOURCE,
        runtime_manifest_sha256=RUNTIME_SHA256, runtime_source_commit=b.SOURCE,
        original_worker_sha256=b.ORIGINAL_SHA, prepared_worker_sha256=b.PREPARED_SHA,
        model_id=manifest.model_id, model_revision=manifest.revision, runtime_before=before,
        quality_scorer_sha256=SCORER_SHA256, platform=sys.platform,
        corpus_revision=CORPUS_REVISION, input_archive_sha256=ARCHIVE_SHA256,
        full_quality_acceptance="NOT_CLAIMED", windows_execution="NOT_RUN",
        listening="NOT_RUN", translation="NOT_RUN", cuda="NOT_RUN", nvda="NOT_RUN",
        network_scope="Existing bridge audit and offline flags; no kernel-level egress claim",
        interpretation="Measured word errors on three selected rows; no quality threshold or full-corpus claim.",
        observations=[], calls=[], budget_observations=[])
    started = time.monotonic()

    def budget(stage, pending=0):
        sizes = {str(root): b.current_size(root) for root in (work, inputs_root, run_root, evidence)}
        total = sum(sizes.values())
        if total + pending + b.helper.RESERVE > b.helper.LIMIT or shutil.disk_usage(run_root).free < pending + b.helper.RESERVE:
            raise ValueError("The unchanged 1.4 GB measured-input allowance or 64 MiB free reserve is exceeded.")
        report["budget_observations"].append(dict(stage=stage, measured_bytes=total,
            pending_bytes=pending, reserve_bytes=b.helper.RESERVE,
            peak_with_reserve=total + pending + b.helper.RESERVE, trees=sizes))

    def cli(arguments):
        sequence = len(report["calls"]) + 1
        stdout, stderr = b.BoundedText(), b.BoundedText()
        code = None
        try:
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = b.transcription_cli.main(["--data-dir", str(data), *arguments])
        finally:
            prefix = "%02d-%s" % (sequence, arguments[0])
            b.write_bytes(evidence / (prefix + ".stdout.json"), stdout.getvalue().encode())
            b.write_bytes(evidence / (prefix + ".stderr.jsonl"), stderr.getvalue().encode())
            report["calls"].append(dict(command=arguments[0], returncode=code))
        if code != 0:
            raise RuntimeError("Installed CLI failed: " + arguments[0])
        return json.loads(stdout.getvalue())

    try:
        budget("before-input-extraction", 32 * 1024**2)
        cases, public_inputs = admitted_cases(b, archive, evidence, repo)
        b.write_bytes(evidence / "runtime-manifest.json", snapshot(manifest_path, 2 * 1024**2))
        b.write_bytes(evidence / "linux-input-review.json", snapshot(companion / "provenance/linux-input-review.json", 2 * 1024**2))
        inspected = cli(["inspect-runtime", "--manifest", str(manifest_path)])
        if inspected["manifest_sha256"] != RUNTIME_SHA256 or inspected["executed"] is not False:
            raise ValueError("Runtime inspection changed the selected identity.")
        profile = cli(["register-runtime", "--manifest", str(manifest_path),
            "--reviewed-sha256", RUNTIME_SHA256, "--name", "Private Linux natural Ukrainian observations"])["id"]
        for case in cases:
            for selected in ("uk", "auto"):
                budget("before-row-%d-%s" % (case["row_index"], selected), 32 * 1024**2)
                case_started = time.monotonic()
                prepared = cli(["submit", str(public_inputs / case["audio"]), "--profile", profile,
                    "--model", "small", "--language", selected, "--device", "cpu", "--compute-type", "int8",
                    "--task", "transcribe", "--beam-size", "1", "--parallel-files", "1",
                    "--output-mode", "separate", "--no-vad", "--no-previous-text",
                    "--format", "txt", "--format", "srt", "--format", "vtt", "--format", "json"])
                identity = prepared["id"]
                completed = cli(["run", identity, "--profile", profile, "--timeout", "900"])
                status = cli(["status", identity])
                verified = cli(["verify", identity])
                outputs = cli(["outputs", identity])
                if (status["recorded_state"] != "complete" or completed["input_count"] != 1
                        or completed["output_count"] != 4 or completed["runtime_manifest_sha256"] != RUNTIME_SHA256
                        or completed["completion_sha256"] != verified["completion_sha256"]
                        or {row["format"] for row in outputs["outputs"]} != {"txt", "srt", "vtt", "json"}):
                    raise ValueError("A natural-speech job did not retain all four verified formats.")
                job = local_path(completed["job_root"])
                if job != data / "transcription-jobs" / identity:
                    raise ValueError("Completed job escaped the newly owned library.")
                definition = json.loads(snapshot(job / "job.json", 2 * 1024**2))
                if (len(definition["inputs"]) != 1 or definition["inputs"][0]["sha256"] != case["audio_sha256"]
                        or definition["inputs"][0]["bytes"] != case["bytes"]):
                    raise ValueError("The completed job used different audio bytes.")
                txt = next(row["path"] for row in outputs["outputs"] if row["format"] == "txt")
                reading = cli(["read", identity, "--output", txt])
                if not reading["text"].strip():
                    raise ValueError("The original worker produced empty natural-speech text.")
                json_row = next(row for row in outputs["outputs"] if row["format"] == "json")
                result_root = local_path(completed["results_root"])
                if not result_root.is_relative_to(job / "results"):
                    raise ValueError("Verified results escaped their completed job.")
                payload = snapshot(result_root / json_row["path"], 4 * 1024**2)
                if len(payload) != json_row["bytes"] or hashlib.sha256(payload).hexdigest() != json_row["sha256"]:
                    raise ValueError("Verified JSON output changed before observation.")
                observed = json.loads(payload)
                if observed["selected_language"] != selected or observed["text"].strip() != reading["text"].strip():
                    raise ValueError("Saved text or selected language differs between retained formats.")
                observation = dict(row_index=case["row_index"], fleurs_id=case["id"],
                    audio_sha256=case["audio_sha256"], reference=case["reference"],
                    selected_language=selected, detected_language=observed["detected_language"],
                    language_probability="NOT_EXPORTED_BY_SUPPLIED_WORKER", duration=observed["duration"],
                    transcript=reading["text"], segments=observed["segments"],
                    settings=observed["settings"], word_review=b.review_recognized_words(case["reference"], reading["text"]),
                    job_id=identity, completion_sha256=completed["completion_sha256"], outputs=outputs["outputs"],
                    elapsed_seconds=time.monotonic() - case_started)
                copy_tree(b, job, retained_jobs / identity)
                b.helper.write_json(evidence / ("row-%03d-%s.json" % (case["row_index"], selected)), observation)
                report["observations"].append(observation)
                budget("persisted-row-%d-%s" % (case["row_index"], selected))
                print(json.dumps(dict(stage="ROW_PERSISTED", row_index=case["row_index"],
                    language=selected, job_id=identity, word_errors=observation["word_review"]["word_errors"])), flush=True)
        totals = {}
        for selected in ("uk", "auto"):
            group = [row for row in report["observations"] if row["selected_language"] == selected]
            if len(group) != 3:
                raise ValueError("All six fixed observations must complete.")
            metrics = {key: sum(row["word_review"][key] for row in group) for key in
                ("reference_words", "recognized_words", "word_errors", "substitutions", "deletions", "insertions")}
            metrics["word_error_rate"] = metrics["word_errors"] / metrics["reference_words"]
            metrics["all_detected_uk"] = all(row["detected_language"] == "uk" for row in group)
            totals[selected] = metrics
        report.update(status="PASS", input_count=3, inference_count=6,
            supplied_worker_execution="PASS", aggregate_by_selected_language=totals)
    except BaseException as error:
        report.update(status="FAIL", error_type=type(error).__name__, error=str(error))
        raise
    finally:
        try:
            after = manifest.verify(require_complete=True, require_unlinked=True)
            if after != before:
                raise ValueError("The original sealed runtime changed during the observations.")
            report.update(runtime_after=after, runtime_unchanged="PASS")
        except BaseException as error:
            report.update(status="FAIL", runtime_unchanged="FAIL", runtime_error=str(error))
            raise
        finally:
            report["elapsed_seconds"] = time.monotonic() - started
            b.helper.write_json(evidence / "qualification.json", report)
    print(json.dumps({key: report[key] for key in ("status", "input_count", "inference_count",
        "runtime_unchanged", "aggregate_by_selected_language", "full_quality_acceptance")}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("linux-helper", "repo", "work", "application-wheel", "input-archive", "inputs-root", "run-root", "evidence"):
        parser.add_argument("--" + name, type=Path, required=True)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
