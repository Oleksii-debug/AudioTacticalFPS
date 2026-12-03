"""Observe three pinned public FLEURS Ukrainian rows with the existing ASR stack.

This optional QA extension is not the supplied private worker or an accuracy
acceptance benchmark. It records actual manual-UK/auto output and existing
minimum-edit word scores, preserving the public corpus attribution. One separate
observation reuses row zero with automatic language, VAD and previous-text
conditioning enabled; it does not alter the six baseline word-score aggregates.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
CORPUS_REVISION = "fdd74f7cdf01fc7641ab3072b6a38d364b3667f6"
CORPUS_PATH = "uk_ua/test-00000-of-00001.parquet"
CORPUS_SHA256 = "6b495a04bc8c630f978f6e3ec071bd08d00958ea7bce524eec90a0b5105b1049"
CORPUS_BYTES = 510536923
PYARROW_WHEEL = "pyarrow-19.0.1-cp311-cp311-win_amd64.whl"
NUMPY_WHEEL = "numpy-2.3.5-cp311-cp311-win_amd64.whl"
DEFAULT_OBSERVATION_SETTINGS = {
    "model": "small", "device": "cpu", "compute_type": "int8",
    "cpu_threads": 2, "num_workers": 1, "language": None, "task": "transcribe",
    "beam_size": 1, "vad_filter": True, "condition_on_previous_text": True,
}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


BASE = load("public_asr_runtime_probe", ROOT / "scripts/public_windows_asr_probe.py")


def extract_cases(work, evidence):
    tools = work / "qa-arrow-wheels"
    tools.mkdir()
    arrow_receipt = BASE.acquire_wheel(PYARROW_WHEEL, tools)
    BASE.write_json(evidence / "pyarrow-acquisition.json", arrow_receipt)
    target = work / "qa-arrow"
    subprocess.run([sys.executable, "-m", "pip", "--isolated", "install", "--no-index",
        "--only-binary=:all:", "--no-deps", "--no-compile", "--no-cache-dir",
        "--target", str(target), str(tools / PYARROW_WHEEL), str(work / "wheelhouse" / NUMPY_WHEEL)],
        check=True, timeout=180)
    sys.path.insert(0, str(target))
    import pyarrow
    import pyarrow.parquet as parquet

    if pyarrow.__version__ != "19.0.1":
        raise ValueError("The QA-only Parquet reader differs from its pinned version.")
    corpus = work / "fleurs-uk-test.parquet"
    url = f"https://huggingface.co/datasets/google/fleurs/resolve/{CORPUS_REVISION}/{CORPUS_PATH}"
    receipt = BASE.download(url, corpus, CORPUS_SHA256, CORPUS_BYTES)
    attribution = {
        "dataset": "Google FLEURS", "creators": "Google and the FLEURS authors/contributors",
        "paper": "https://arxiv.org/abs/2205.12446",
        "dataset_card": "https://huggingface.co/datasets/google/fleurs",
        "license": "CC-BY-4.0", "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "revision": CORPUS_REVISION,
        "commit_url": f"https://huggingface.co/datasets/google/fleurs/commit/{CORPUS_REVISION}",
        "source_file": CORPUS_PATH, "acquisition": receipt,
        "selection": "first three physical rows, indices 0, 1, 2",
        "reference_field": "transcription",
        "modification": "audio bytes extracted without alteration; only three rows retained",
    }
    BASE.write_json(evidence / "FLEURS-ATTRIBUTION.json", attribution)
    (evidence / "FLEURS-ATTRIBUTION.txt").write_text(
        "Google FLEURS, by Google and the FLEURS authors/contributors.\n"
        "https://huggingface.co/datasets/google/fleurs\n"
        "FLEURS: Few-shot Learning Evaluation of Universal Representations of Speech.\n"
        "https://arxiv.org/abs/2205.12446\n"
        "License: Creative Commons Attribution 4.0 International (CC-BY-4.0).\n"
        "https://creativecommons.org/licenses/by/4.0/\n"
        "Source revision: " + CORPUS_REVISION + "\n"
        "Selection: first three physical rows of " + CORPUS_PATH + ".\n"
        "The original audio bytes are extracted unchanged; only the selected rows are retained.\n",
        encoding="utf-8")
    source = parquet.ParquetFile(corpus)
    batch = next(source.iter_batches(batch_size=3, columns=["id", "audio", "transcription"]))
    rows = batch.to_pylist()
    if len(rows) != 3:
        raise ValueError("The pinned corpus does not expose exactly three selected rows.")
    cases = []
    for index, row in enumerate(rows):
        audio = row["audio"]
        reference = row["transcription"]
        raw = audio.get("bytes") if type(audio) is dict else None
        if type(raw) is not bytes or not 1 <= len(raw) <= 64 * 1024**2:
            raise ValueError("The selected corpus row has no bounded embedded audio.")
        if type(reference) is not str or not reference.strip() or len(reference) > 24000:
            raise ValueError("The selected corpus row has no bounded reference transcription.")
        if raw.startswith(b"fLaC"):
            extension = ".flac"
        elif raw[:4] == b"RIFF" and raw[8:12] == b"WAVE":
            extension = ".wav"
        else:
            raise ValueError("The selected corpus row is not embedded FLAC or WAV.")
        path = evidence / ("fleurs-uk-row-" + str(index).zfill(3) + extension)
        with path.open("xb") as stream:
            stream.write(raw)
        cases.append({"row_index": index, "id": row["id"], "audio": str(path),
                      "audio_sha256": BASE.sha(path), "reference": reference})
    BASE.write_json(evidence / "fleurs-uk-cases.json", cases)
    return cases


def target(args):
    report = {
        "scope": "three public Ukrainian inputs: six baseline calls plus one separate default-settings call",
        "supplied_worker_execution": "NOT_RUN", "full_quality_acceptance": "NOT_CLAIMED",
        "status": "RUNNING", "observations": [],
    }
    try:
        if sys.platform != "win32" or sys.version_info[:3] != (3, 11, 18):
            raise ValueError("Use the pinned Windows CPython 3.11.18 interpreter.")
        def audit(event, _arguments):
            if event in {"socket.connect", "socket.getaddrinfo", "urllib.Request", "http.client.connect"}:
                raise PermissionError("Network access is forbidden during public-corpus inference.")
        sys.addaudithook(audit)
        import faster_whisper
        BASE.require_bundled_native_modules(report, Path(sys.executable).parent, phase="after_uk_imports")
        cases = json.loads(args.cases.read_text(encoding="utf-8"))
        if len(cases) != 3 or [case["row_index"] for case in cases] != [0, 1, 2]:
            raise ValueError("Use exactly the first three pinned corpus rows.")
        model = faster_whisper.WhisperModel(str(args.model), device="cpu", compute_type="int8",
                                           cpu_threads=2, num_workers=1, local_files_only=True)
        for case in cases:
            audio = Path(case["audio"])
            if audio.parent != args.report.parent or BASE.sha(audio) != case["audio_sha256"]:
                raise ValueError("A selected public corpus input changed.")
            for selected in ("uk", "auto"):
                started = time.monotonic()
                generated, info = model.transcribe(str(audio),
                    language="uk" if selected == "uk" else None, task="transcribe",
                    beam_size=1, vad_filter=False, condition_on_previous_text=False)
                segments = [{"start": segment.start, "end": segment.end, "text": segment.text}
                            for segment in generated]
                transcript = " ".join(segment["text"].strip() for segment in segments).strip()
                if not transcript:
                    raise ValueError("A natural Ukrainian row produced an empty transcript.")
                observation = {
                    "row_index": case["row_index"], "id": case["id"], "selected_language": selected,
                    "detected_language": info.language, "language_probability": info.language_probability,
                    "duration": info.duration, "elapsed_seconds": time.monotonic() - started,
                    "audio_sha256": case["audio_sha256"], "reference": case["reference"],
                    "transcript": transcript, "segments": segments, "inference_completed": True,
                }
                report["observations"].append(observation)
                BASE.write_json(args.report, report)
                name = f"fleurs-uk-row-{case['row_index']:03d}-{selected}.txt"
                (args.report.parent / name).write_text(transcript + "\n", encoding="utf-8")
        BASE.require_bundled_native_modules(report, Path(sys.executable).parent, phase="after_six_uk_inferences")
        # Reuse one existing input and the same loaded model. No second corpus or
        # direct VAD-only inference is introduced by this observation.
        from faster_whisper.utils import get_assets_path
        from faster_whisper.vad import get_vad_model

        case = cases[0]
        audio = Path(case["audio"])
        if audio.parent != args.report.parent or BASE.sha(audio) != case["audio_sha256"]:
            raise ValueError("The selected default-settings input changed.")
        runtime = Path(sys.executable).parent
        vad_asset = Path(get_assets_path()) / "silero_vad_v6.onnx"
        vad_relative = vad_asset.relative_to(runtime).as_posix()
        vad_before = get_vad_model.cache_info()
        if vad_before.currsize != 0:
            raise ValueError("The VAD model was unexpectedly loaded before the VAD observation.")
        default = {
            "status": "ATTEMPTED", "row_index": case["row_index"], "id": case["id"],
            "selected_language": "auto", "audio_sha256": case["audio_sha256"],
            "reference": case["reference"], "settings": dict(DEFAULT_OBSERVATION_SETTINGS),
            "supplied_worker_execution": "NOT_RUN",
            "conditioning_effect_on_long_audio": "NOT_ASSESSED",
        }
        report["default_settings_observation"] = default
        BASE.write_json(args.report, report)
        started = time.monotonic()
        generated, info = model.transcribe(str(audio), language=None, task="transcribe",
            beam_size=1, vad_filter=True, condition_on_previous_text=True)
        segments = [{"start": segment.start, "end": segment.end, "text": segment.text}
                    for segment in generated]
        transcript = " ".join(segment["text"].strip() for segment in segments).strip()
        vad_after = get_vad_model.cache_info()
        if (not transcript or info.vad_options is None
                or vad_after.misses != vad_before.misses + 1 or vad_after.currsize != 1
                or info.transcription_options.beam_size != 1
                or info.transcription_options.condition_on_previous_text is not True
                or not math.isfinite(info.duration)
                or not math.isfinite(info.duration_after_vad)
                or not 0 < info.duration_after_vad <= info.duration):
            raise ValueError("Default-settings transcription did not complete its actual VAD path.")
        # The cache was populated by transcribe above. Inspecting its existing
        # session does not run the model again or replace any inference callable.
        providers = get_vad_model().session.get_providers()
        if providers != ["CPUExecutionProvider"]:
            raise ValueError("The actual Silero VAD session did not use the requested CPU provider.")
        default.update(
            status="PASS", inference_completed=True, transcript=transcript, segments=segments,
            detected_language=info.language, language_probability=info.language_probability,
            duration=info.duration, duration_after_vad=info.duration_after_vad,
            elapsed_seconds=time.monotonic() - started,
            effective_transcription_options={
                "beam_size": info.transcription_options.beam_size,
                "condition_on_previous_text": info.transcription_options.condition_on_previous_text,
            },
            vad={"status": "PASS", "options_present": True,
                 "new_model_cache_misses": vad_after.misses - vad_before.misses,
                 "onnx_session_providers": providers,
                 "model_relative_path": vad_relative, "model_sha256": BASE.sha(vad_asset)},
        )
        BASE.write_json(args.report, report)
        (args.report.parent / "fleurs-uk-row-000-default-settings.txt").write_text(
            transcript + "\n", encoding="utf-8")
        BASE.require_bundled_native_modules(report, runtime, phase="after_default_settings_vad_inference")
        report.update(status="PASS", input_count=3, inference_count=7,
                      baseline_inference_count=6, default_settings_inference_count=1)
    except BaseException as error:
        report.update(status="FAIL", error_type=type(error).__name__, error=str(error))
        default = report.get("default_settings_observation", {})
        if default.get("status") == "ATTEMPTED":
            default.update(status="FAIL", error_type=type(error).__name__, error=str(error))
        BASE.write_json(args.report, report)
        raise
    BASE.write_json(args.report, report)


def run(args):
    if not args.reuse_prepared:
        BASE.host_probe(argparse.Namespace(work_dir=args.work_dir, evidence_dir=args.evidence_dir,
                                           source_commit=args.source_commit, imports_only=False))
    work, evidence = args.work_dir.absolute(), args.evidence_dir.absolute()
    previous = json.loads((evidence / "summary.json").read_text(encoding="utf-8"))
    report = {
        "schema": "res07-public-uk-small-observations-v1", "status": "RUNNING",
        "source_commit": args.source_commit, "corpus_revision": CORPUS_REVISION,
        "uk_probe_script_sha256": BASE.sha(__file__),
        "model_revision": BASE.MODEL_REVISION, "selection": "first three physical test rows",
        "supplied_worker_execution": "NOT_RUN", "full_quality_acceptance": "NOT_CLAIMED",
    }
    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        if (head != args.source_commit or previous.get("source_commit") != head
                or previous.get("status") != "PASS" or previous.get("model_inference") != "PASS"
                or previous.get("dependency_lock_sha256") != BASE.EXPECTED_LOCK_SHA256
                or previous.get("loaded_vc_or_openmp_all_bundled") is not True
                or previous.get("native_supplement_unchanged") != "PASS"):
            raise ValueError("First complete the exact-source public English runtime probe.")
        builder = BASE.load_module("uk_probe_companion_builder", ROOT / "packaging/build_supplied_asr_companion.py")
        native_report = builder.NATIVE.verify_native_runtime(work / "provenance/native-runtime")
        if native_report != previous.get("native_supplement"):
            raise ValueError("The qualified native supplement changed before natural-speech QA.")
        runtime = work / "extracted/python"
        before = BASE.inventory(runtime)
        if before != json.loads((evidence / "runtime-file-inventory.json").read_text(encoding="utf-8")):
            raise ValueError("The qualified runtime changed before natural-speech QA.")
        model = work / "faster-whisper-small"
        for name, (_size, checksum) in BASE.MODEL_FILES.items():
            if BASE.sha(model / name) != checksum:
                raise ValueError("The public Small model changed before natural-speech QA.")
        cases = extract_cases(work, evidence)
        child_report = evidence / "fleurs-uk-inference.json"
        # Loading the builder reuses the product's existing offline environment
        # helper without putting the application in the acquired ASR interpreter.
        from carr_library.audio.model_manifest import offline_environment
        environment = offline_environment()
        for key in list(environment):
            if key.upper().startswith(("PYTHON", "PIP_", "UV_", "CONDA", "VIRTUAL_ENV")):
                environment.pop(key, None)
        environment.update(OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", PYTHONUTF8="1")
        command = [str(runtime / "python.exe"), "-B", "-I", str(Path(__file__).resolve()),
                   "--target-probe", "--cases", str(evidence / "fleurs-uk-cases.json"),
                   "--model", str(model), "--report", str(child_report)]
        with (evidence / "fleurs-uk-inference.log").open("w", encoding="utf-8") as log:
            subprocess.run(command, cwd=evidence, env=environment, stdout=log, stderr=subprocess.STDOUT,
                           check=True, timeout=1200)
        observed = json.loads(child_report.read_text(encoding="utf-8"))
        if (observed.get("status") != "PASS" or len(observed["observations"]) != 6
                or observed.get("inference_count") != 7
                or observed.get("baseline_inference_count") != 6
                or observed.get("default_settings_inference_count") != 1
                or observed.get("loaded_vc_or_openmp_all_bundled") is not True):
            raise ValueError("All six baseline calls and the separate default-settings call must complete.")
        pairs = [(row["row_index"], row["selected_language"]) for row in observed["observations"]]
        if pairs != [(case["row_index"], selected) for case in cases for selected in ("uk", "auto")]:
            raise ValueError("The six baseline observations differ from the selected input/language matrix.")
        for row in observed["observations"]:
            case = cases[row["row_index"]]
            if (row.get("inference_completed") is not True
                    or any(row.get(key) != case[key] for key in ("id", "audio_sha256", "reference"))):
                raise ValueError("A baseline observation differs from its pinned public input.")
        default = observed.get("default_settings_observation")
        if type(default) is not dict:
            raise ValueError("The separate default-settings observation is missing.")
        vad = default.get("vad", {})
        duration, retained = default.get("duration"), default.get("duration_after_vad")
        elapsed = default.get("elapsed_seconds")
        if (any(type(value) not in (int, float) or not math.isfinite(value)
                for value in (duration, retained, elapsed))
                or not 0 < retained <= duration or elapsed <= 0):
            raise ValueError("The default-settings observation has invalid elapsed or VAD durations.")
        if (default.get("status") != "PASS" or default.get("inference_completed") is not True
                or default.get("settings") != DEFAULT_OBSERVATION_SETTINGS
                or default.get("selected_language") != "auto"
                or any(default.get(key) != cases[0][key]
                       for key in ("row_index", "id", "audio_sha256", "reference"))
                or not isinstance(default.get("transcript"), str) or not default["transcript"].strip()
                or default.get("effective_transcription_options")
                    != {"beam_size": 1, "condition_on_previous_text": True}
                or type(vad) is not dict or vad.get("status") != "PASS"
                or vad.get("options_present") is not True or vad.get("new_model_cache_misses") != 1
                or vad.get("onnx_session_providers") != ["CPUExecutionProvider"]
                or vad.get("model_relative_path") not in before
                or before[vad["model_relative_path"]] != vad.get("model_sha256")):
            raise ValueError("The default-settings observation lacks its exact input, settings or bundled VAD result.")
        quality_path = ROOT / "src/carr_library/transcription_quality.py"
        quality = load("public_uk_existing_quality", quality_path)
        scored = []
        for observation in observed["observations"]:
            scored.append({**observation, "word_review": quality.review_recognized_words(
                observation["reference"], observation["transcript"])})
        totals = {}
        for selected in ("uk", "auto"):
            group = [row for row in scored if row["selected_language"] == selected]
            metrics = {key: sum(row["word_review"][key] for row in group)
                       for key in ("reference_words", "recognized_words", "word_errors",
                                   "substitutions", "deletions", "insertions")}
            metrics["word_error_rate"] = metrics["word_errors"] / metrics["reference_words"]
            metrics["all_detected_uk"] = all(row["detected_language"] == "uk" for row in group)
            totals[selected] = metrics
        if builder.NATIVE.verify_native_runtime(work / "provenance/native-runtime") != native_report:
            raise ValueError("The preserved native supplement changed during natural-speech QA.")
        if BASE.inventory(runtime) != before:
            raise ValueError("The acquired runtime changed during natural-speech QA.")
        report.update(status="PASS", input_count=len(cases), inference_count=7,
                      baseline_inference_count=6, default_settings_inference_count=1,
                      default_settings_observation={**default, "word_review": quality.review_recognized_words(
                          default["reference"], default["transcript"])},
                      quality_scorer_sha256=BASE.sha(quality_path),
                      observations=scored, aggregate_by_selected_language=totals,
                      runtime_unchanged="PASS", native_supplement_unchanged="PASS",
                      loaded_vc_or_openmp_all_bundled=observed["loaded_vc_or_openmp_all_bundled"],
                      external_vc_or_openmp_modules=observed["external_vc_or_openmp_modules"],
                      interpretation="Six baseline scores on three selected rows, plus one separate VAD/default-conditioning observation; no quality threshold, long-audio conditioning or full-corpus claim.")
    except BaseException as error:
        report.update(status="FAIL", error_type=type(error).__name__, error=str(error))
        BASE.write_json(evidence / "fleurs-uk-quality.json", report)
        raise
    BASE.write_json(evidence / "fleurs-uk-quality.json", report)
    print(json.dumps({key: value for key, value in report.items() if key != "observations"},
                     ensure_ascii=False, indent=2))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-probe", action="store_true")
    parser.add_argument("--reuse-prepared", action="store_true")
    parser.add_argument("--work-dir", type=Path)
    parser.add_argument("--evidence-dir", type=Path)
    parser.add_argument("--source-commit")
    parser.add_argument("--cases", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    if args.target_probe:
        if args.cases is None or args.model is None or args.report is None:
            parser.error("Target mode needs exact cases, model and report paths.")
        target(args)
    else:
        if args.work_dir is None or args.evidence_dir is None or not args.source_commit:
            parser.error("Use explicit work/evidence directories and an exact source commit.")
        run(args)


if __name__ == "__main__":
    main()
