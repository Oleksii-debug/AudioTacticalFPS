"""Diagnostic-only synthetic OmniVoice/ASR comparison. No human audio or app release."""
import argparse
import importlib.util
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time
import wave

ROOT = Path(__file__).resolve().parents[1]

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result

BASE = load("res01_existing_public_asr", ROOT / "scripts/public_windows_asr_probe.py")

def require(ok, message):
    if not ok:
        raise ValueError(message)

def candidate_identity(source):
    """Use one explicit workflow pin and verify it against the actual Git tree."""
    candidate = os.environ.get("RES01_PRODUCTION_CANDIDATE_SHA", "")
    require(len(candidate) == 40 and all(c in "0123456789abcdef" for c in candidate),
            "Missing or invalid production candidate SHA.")
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()
    require(git("rev-parse", "HEAD") == source and git("rev-parse", candidate) == candidate,
            "Production candidate or source revision changed.")
    subprocess.run(["git", "merge-base", "--is-ancestor", candidate, source],
                   cwd=ROOT, check=True)
    tree = git("rev-parse", source + ":carr-library/src")
    require(tree == git("rev-parse", candidate + ":carr-library/src"),
            "Production candidate source tree differs.")
    return candidate, tree


def validate_variant(variant, receipt, source, candidate, tree):
    require(variant["source_sha"] == receipt["source_sha"] == source
            and variant["candidate_sha"] == candidate
            and variant["steps"] == receipt["synthesis_steps"] == 16
            and variant["segment_limit"] == receipt["segment_limit"] == 200
            and variant["mode"] == "PRODUCTION_ADAPTER_UNMODIFIED"
            and variant["product_src_tree"] == variant["candidate_src_tree"] == tree
            and variant["production_worker_modified_in_memory"] is False
            and variant["source_files_modified"] is False,
            "Missing exact production adapter identity.")


def window_ranges(frames, rate):
    if type(frames) is not int or type(rate) is not int or frames <= 0 or rate <= 0:
        raise ValueError('Positive integer frame count and rate required.')
    width, step = 12 * rate, 10 * rate
    start = 0
    while start < frames:
        end = min(start + width, frames)
        yield start, end
        if end == frames:
            break
        start += step


def timestamp_review(segments, frames, rate):
    """Report raw decoder timestamps separately from word accuracy.

    Never silently clamp or discard decoded text; use physical PCM duration.
    """
    require(type(frames) is int and frames > 0 and type(rate) is int and rate > 0,
            "Invalid physical timestamp geometry.")
    duration = frames / rate
    violations = []
    for index, row in enumerate(segments):
        start, end = row["start"], row["end"]
        if (type(start) not in (int, float) or type(end) not in (int, float)
                or not math.isfinite(start) or not math.isfinite(end)
                or not 0 <= start < end <= duration + 0.02):
            violations.append(index)
    return {"status": "FAIL" if violations else "PASS",
            "duration_seconds": duration, "tolerance_seconds": 0.02,
            "invalid_segment_indices": violations}


def diagnose_long_audio(model, audio, case):
    """Retain independent overlapping observations, never a concatenated WER."""
    rows = []
    with wave.open(str(audio), "rb") as wav:
        rate, frames = wav.getframerate(), wav.getnframes()
        require((rate, wav.getnchannels(), wav.getsampwidth()) == (24000, 2, 2),
                "Unexpected long-line PCM geometry.")
        for index, (start, end) in enumerate(window_ranges(frames, rate)):
            wav.setpos(start)
            pcm = wav.readframes(end - start)
            require(len(pcm) == (end - start) * 4, "Truncated diagnostic window.")
            path = audio.parent / ("bounded-window-%03d.wav" % index)
            require(not path.exists(), "Unexpected existing window.")
            with wave.open(str(path), "wb") as out:
                out.setparams(wav.getparams())
                out.writeframes(pcm)
            digest = BASE.sha(path)
            generated, info = model.transcribe(str(path), language=case["language"], task="transcribe",
                beam_size=5, temperature=0.0, vad_filter=False, condition_on_previous_text=False)
            segments = [{"start": s.start, "end": s.end, "text": s.text,
                         "avg_logprob": s.avg_logprob, "no_speech_prob": s.no_speech_prob}
                        for s in generated]
            require(BASE.sha(path) == digest, "ASR changed window bytes.")
            rows.append({"index": index, "start_frame": start, "end_frame": end,
                         "audio_sha256": digest, "duration": info.duration,
                         "transcript": " ".join(s["text"].strip() for s in segments).strip(),
                         "segments": segments,
                         "timestamp_review": timestamp_review(segments, end - start, rate)})
    require(BASE.sha(audio) == case["audio_sha256"], "Long input changed.")
    return {"source_audio_sha256": case["audio_sha256"], "sample_rate": rate,
            "frames": frames, "width_seconds": 12, "overlap_seconds": 2,
            "windows": rows, "global_wer": "NOT_COMPUTED_OVERLAPPING_WINDOWS",
            "timestamp_bounds": "FAIL" if any(r["timestamp_review"]["status"] == "FAIL" for r in rows) else "PASS",
            "previous_long_audio_sha256": "c23c0bb9fcd9edd4e88d5209b26eff9b35a3954c34b877f3e49642a37969a83f",
            "matches_previous_long_audio": case["audio_sha256"] ==
                "c23c0bb9fcd9edd4e88d5209b26eff9b35a3954c34b877f3e49642a37969a83f"}


def target(args):
    report = {"status": "RUNNING", "observations": []}
    try:
        require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 18),
                "Use the existing pinned Windows ASR interpreter.")
        def audit(event, _args):
            if event in {"socket.connect", "socket.connect_ex", "socket.getaddrinfo",
                         "socket.bind", "socket.sendto", "urllib.Request", "http.client.connect"}:
                raise PermissionError("Independent ASR diagnostic requires local files.")
        sys.addaudithook(audit)
        import faster_whisper
        BASE.require_bundled_native_modules(report, Path(sys.executable).parent, phase="after_import")
        cases = json.loads(args.cases.read_text(encoding="utf-8"))
        require([c["id"] for c in cases] == ["reference-en", "clone-en", "clone-uk", "clone-uk-long"], "Unexpected case matrix.")
        model = faster_whisper.WhisperModel(str(args.model), device="cpu", compute_type="int8",
                                          cpu_threads=2, num_workers=1, local_files_only=True)
        for case in cases:
            audio = Path(case["audio"])
            require(audio.parent == args.cases.parent and BASE.sha(audio) == case["audio_sha256"],
                    "Synthetic input changed.")
            started = time.monotonic()
            generated, info = model.transcribe(str(audio), language=case["language"], task="transcribe",
                beam_size=5, temperature=0.0, vad_filter=False, condition_on_previous_text=False)
            segments = [{"start": s.start, "end": s.end, "text": s.text} for s in generated]
            transcript = " ".join(s["text"].strip() for s in segments).strip()
            require(BASE.sha(audio) == case["audio_sha256"], "ASR changed input bytes.")
            report["observations"].append({"id": case["id"], "language": case["language"],
                "detected_language": info.language, "duration": info.duration,
                "reference": case["reference"], "transcript": transcript, "segments": segments,
                "audio_sha256": case["audio_sha256"], "elapsed_seconds": time.monotonic() - started})
            if case["id"] == "clone-uk-long":
                report["bounded_long_line"] = diagnose_long_audio(model, audio, case)
            BASE.write_json(args.report, report)
        BASE.require_bundled_native_modules(report, Path(sys.executable).parent, phase="after_inference")
        report["status"] = "PASS"
    except BaseException as error:
        report.update(status="FAIL", error_type=type(error).__name__, error=str(error))
        BASE.write_json(args.report, report)
        raise
    BASE.write_json(args.report, report)

def prepare():
    """Fail before downloading GGUF if the actual pinned ASR environment cannot import."""
    sys.path.insert(0, str(ROOT / "src"))
    root = Path(os.environ["RUNNER_TEMP"]) / "res01-public-gguf"
    work, private_evidence = root / "asr-work", root / "asr-private-evidence"
    report_path = root / "evidence" / "asr-preflight.json"
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    report = {"status": "RUNNING", "source_commit": source, "model_inference": "NOT_RUN"}
    BASE.write_json(report_path, report)
    try:
        candidate_identity(source)
        from carr_library import transcription_quality as quality
        from carr_library.audio.model_manifest import offline_environment
        quality_path = ROOT / "src/carr_library/transcription_quality.py"
        require(Path(quality.__file__).resolve() == quality_path.resolve(),
                "The production metric module must come from the candidate checkout.")
        require(callable(offline_environment), "Missing product offline environment.")
        probe = load("res01_existing_omni_acceptance", ROOT / "scripts/res01_omnivoice_acceptance.py")
        fixtures = [probe.CASES["en"][0], probe.CASES["uk"][1],
                    probe.extended_fixture("uk", diverse_uk=True)]
        for expected in fixtures:
            words = quality.review_recognized_words(expected, expected)
            characters = quality.review_recognized_characters(expected, expected)
            require(words["word_errors"] == characters["character_errors"] == 0
                    and words["reference_words"] > 0 and characters["reference_characters"] > 0,
                    "Actual fixture cannot be scored by both product metrics.")
        require(quality.review_recognized_words("one two", "one")["word_errors"] == 1
                and quality.review_recognized_characters("cat", "cut")["character_errors"] == 1,
                "Production metric must observe a known deletion and substitution.")
        report.update(quality_scorer_sha256=BASE.sha(quality_path),
                      quality_metric_preflight="PASS", scored_fixture_count=len(fixtures))
        print("PRODUCTION_WER_CER_PREFLIGHT_PASS", len(fixtures), flush=True)
        BASE.host_probe(argparse.Namespace(work_dir=work, evidence_dir=private_evidence,
                                         source_commit=source, imports_only=True))
        preparation = json.loads((private_evidence / "summary.json").read_text(encoding="utf-8"))
        require(preparation["status"] == "PASS" and preparation["source_commit"] == source
                and preparation["dependency_lock_sha256"] == BASE.EXPECTED_LOCK_SHA256
                and preparation["loaded_vc_or_openmp_all_bundled"] is True
                and preparation["runtime_unchanged"] == "PASS",
                "Existing pinned ASR runtime preparation did not pass.")
        report.update(status="PASS", dependency_lock_sha256=preparation["dependency_lock_sha256"],
                      runtime_inventory_sha256=BASE.sha(private_evidence / "runtime-file-inventory.json"))
    except BaseException as error:
        report.update(status="FAIL", error_type=type(error).__name__, error=str(error))
        summary = private_evidence / "summary.json"
        if summary.is_file():
            observed = json.loads(summary.read_text(encoding="utf-8"))
            report["probe_failure"] = {k: observed[k] for k in ("status", "error_type", "error") if k in observed}
        raise
    finally:
        BASE.write_json(report_path, report)


def host():
    import shutil
    sys.path.insert(0, str(ROOT / "src"))
    root = Path(os.environ["RUNNER_TEMP"]) / "res01-public-gguf"
    output = root / "synthetic-scene"
    evidence = root / "evidence"
    report_path = evidence / "independent-asr.json"
    report = {"status": "RUNNING", "scope": "public synthetic SAPI reference and three local OmniVoice lines (diverse unnumbered Ukrainian line)",
              "listening_quality": "NOT_RUN", "speaker_similarity": "NOT_RUN", "NVDA": "NOT_RUN",
              "long_scene_asr": "NOT_RUN", "native_network_isolation": "NOT_RUN",
              "supplied_private_asr_worker": "NOT_RUN", "commercial_clearance": "NOT_RUN"}
    try:
        from carr_library.audio.model_manifest import offline_environment
        from carr_library.transcription_quality import review_recognized_words, review_recognized_characters
        probe = load("res01_existing_omni_acceptance", ROOT / "scripts/res01_omnivoice_acceptance.py")
        source = probe.clean_source(ROOT.parent)
        receipt_path = output / "acceptance.json"
        receipt = probe.read_json(receipt_path)
        receipt_sha = BASE.sha(receipt_path)
        require(receipt["source_sha"] == source and receipt["status"] == "PASS"
                and receipt["rendered_languages"] == ["en", "uk"] and receipt["extended"] is True
                and receipt.get("diverse_uk_fixture") is True,
                "Wrong or incomplete synthesis receipt.")
        candidate, tree = candidate_identity(source)
        variant_path = evidence / "worker-variant.json"
        variant = json.loads(variant_path.read_text(encoding="utf-8"))
        variant_sha = BASE.sha(variant_path)
        validate_variant(variant, receipt, source, candidate, tree)
        metrics = receipt["signal_diagnostics"]
        hashes = {"timeline.json": metrics["timeline_sha256"],
                  "stem-001.wav": metrics["dry_stem"]["sha256"],
                  "master.wav": metrics["master"]["sha256"]}
        matching = [p.parent for p in (output / "scene/renders").glob("*/complete.json")
                    if all((p.parent / name).is_file() and BASE.sha(p.parent / name) == pin
                           for name, pin in hashes.items())]
        require(len(matching) == 1, "Could not uniquely identify the final edited render.")
        render = matching[0]
        timeline = probe.read_json(render / "timeline.json")
        expected = [probe.CASES["en"][0], probe.CASES["uk"][1],
                    probe.extended_fixture("uk", diverse_uk=True)]
        lines = timeline["lines"]
        require(timeline["sample_rate"] == 24000 and [r["text"] for r in lines] == expected
                and len(lines) == 3 and len(metrics["dry_stem"]["lines"]) == 3, "Unexpected edited dialogue text.")
        cases_dir = root / "asr-cases"
        cases_dir.mkdir()
        original = root / "synthetic.wav"
        transcript = root / "synthetic.txt"
        require(BASE.sha(original) == receipt["reference_sha256"]
                and BASE.sha(transcript) == receipt["reference_transcript_sha256"],
                "Original synthetic fixture changed.")
        control = cases_dir / "reference-en.wav"
        shutil.copyfile(original, control)
        cases = [{"id": "reference-en", "language": "en", "audio": str(control),
                  "audio_sha256": BASE.sha(control), "reference": transcript.read_text(encoding="utf-8")}]
        with wave.open(str(render / "stem-001.wav"), "rb") as wav:
            require((wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes())
                    == (24000, 2, 2, receipt["frames"]), "Wrong dry stem geometry.")
            cursor = 0
            for line, language, case_id, metric in zip(lines, ["en", "uk", "uk"],
                    ["clone-en", "clone-uk", "clone-uk-long"], metrics["dry_stem"]["lines"]):
                start, end = line["start_frame"], line["end_frame"]
                require(start == cursor < end <= receipt["frames"]
                        and (start, end) == (metric["start_frame"], metric["end_frame"]),
                        "Invalid dialogue boundaries.")
                wav.setpos(start)
                raw = wav.readframes(end - start)
                require(len(raw) == (end - start) * 4, "Truncated PCM interval.")
                sample = cases_dir / (case_id + ".wav")
                with wave.open(str(sample), "wb") as out:
                    out.setparams((2, 2, 24000, 0, "NONE", "not compressed"))
                    out.writeframes(raw)
                cases.append({"id": case_id, "language": language,
                              "audio": str(sample), "audio_sha256": BASE.sha(sample),
                              "reference": line["text"]})
                cursor = end
            require(cursor == receipt["frames"], "Unassigned PCM.")
        case_file = cases_dir / "cases.json"
        BASE.write_json(case_file, cases)
        work, private_evidence = root / "asr-work", root / "asr-private-evidence"
        preflight = json.loads((evidence / "asr-preflight.json").read_text(encoding="utf-8"))
        preparation = json.loads((private_evidence / "summary.json").read_text(encoding="utf-8"))
        inventory_path = private_evidence / "runtime-file-inventory.json"
        require(preflight["status"] == "PASS" and preflight["source_commit"] == source
                and preparation["status"] == "PASS" and preparation["source_commit"] == source
                and preflight["dependency_lock_sha256"] == preparation["dependency_lock_sha256"] == BASE.EXPECTED_LOCK_SHA256
                and BASE.sha(inventory_path) == preflight["runtime_inventory_sha256"]
                and preflight["quality_metric_preflight"] == "PASS"
                and preflight["scored_fixture_count"] == 3
                and preflight["quality_scorer_sha256"] == BASE.sha(ROOT / "src/carr_library/transcription_quality.py"),
                "Existing pinned ASR runtime or product metric preparation did not pass or changed.")
        runtime = work / "extracted/python"
        before = BASE.inventory(runtime)
        require(before == json.loads(inventory_path.read_text(encoding="utf-8")),
                "Prepared ASR runtime changed before synthesis scoring.")
        model = work / "faster-whisper-small"
        model.mkdir()
        for name, (size, checksum) in BASE.MODEL_FILES.items():
            BASE.download(f"https://huggingface.co/{BASE.MODEL_REPOSITORY}/resolve/{BASE.MODEL_REVISION}/{name}",
                          model / name, checksum, size)
        child_report = cases_dir / "observations.json"
        environment = offline_environment()
        for key in list(environment):
            if key.upper().startswith(("PYTHON", "PIP_", "UV_", "CONDA", "VIRTUAL_ENV")):
                environment.pop(key, None)
        environment.update(OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", PYTHONUTF8="1")
        subprocess.run([str(runtime / "python.exe"), "-B", "-I", str(Path(__file__).resolve()),
                        "--target", "--cases", str(case_file), "--model", str(model),
                        "--report", str(child_report)], cwd=cases_dir, env=environment, timeout=900, check=True)
        observed = json.loads(child_report.read_text(encoding="utf-8"))
        require(observed["status"] == "PASS" and observed["loaded_vc_or_openmp_all_bundled"] is True
                and len(observed["observations"]) == 4, "Incomplete ASR observations.")
        bounded = observed["bounded_long_line"]
        long_metric = metrics["dry_stem"]["lines"][-1]
        require(bounded["source_audio_sha256"] == cases[-1]["audio_sha256"]
                and bounded["sample_rate"] == 24000 and bounded["frames"] == long_metric["frames"]
                and bounded["global_wer"] == "NOT_COMPUTED_OVERLAPPING_WINDOWS"
                and [(w["start_frame"], w["end_frame"]) for w in bounded["windows"]]
                    == list(window_ranges(long_metric["frames"], 24000)), "Invalid window coverage.")
        for index, window in enumerate(bounded["windows"]):
            path = cases_dir / ("bounded-window-%03d.wav" % index)
            require(window["index"] == index and BASE.sha(path) == window["audio_sha256"],
                    "Diagnostic window identity changed.")
            with wave.open(str(path), "rb") as w:
                require((w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()) ==
                        (24000, 2, 2, window["end_frame"] - window["start_frame"]),
                        "Invalid diagnostic window geometry.")
        report["bounded_long_line"] = bounded
        scored = []
        for case, row in zip(cases, observed["observations"]):
            require(all(row[k] == case[k] for k in ("id", "language", "reference", "audio_sha256"))
                    and BASE.sha(Path(case["audio"])) == case["audio_sha256"], "Case identity changed.")
            scored.append({**row, "word_review": review_recognized_words(row["reference"], row["transcript"]),
                           "character_review": review_recognized_characters(row["reference"], row["transcript"])})
        require(BASE.inventory(runtime) == before
                and all(BASE.sha(model / name) == checksum for name, (_, checksum) in BASE.MODEL_FILES.items())
                and all(BASE.sha(render / name) == pin for name, pin in hashes.items())
                and BASE.sha(receipt_path) == receipt_sha
                and BASE.sha(original) == receipt["reference_sha256"]
                and BASE.sha(transcript) == receipt["reference_transcript_sha256"]
                and probe.clean_source(ROOT.parent) == source, "Qualification inputs or runtime changed.")
        require(candidate_identity(source) == (candidate, tree)
                and BASE.sha(variant_path) == variant_sha, "Production identity changed during ASR.")
        validate_variant(variant, receipt, source, candidate, tree)
        report.update(status="PASS", source_sha=source, synthesis_receipt_sha256=receipt_sha,
                      worker_variant_sha256=BASE.sha(variant_path), synthesis_steps=variant['steps'],
                      segment_limit=variant['segment_limit'], candidate_sha=variant['candidate_sha'],
                      product_src_tree=variant['product_src_tree'], timestamp_bounds=bounded["timestamp_bounds"],
                      decode_parameters={'beam_size':5, 'temperature':0.0, 'vad_filter':False,
                                         'condition_on_previous_text':False},
                      render_hashes=hashes, model_repository=BASE.MODEL_REPOSITORY,
                      model_revision=BASE.MODEL_REVISION, model_hashes={k:v[1] for k,v in BASE.MODEL_FILES.items()},
                      model_license="MIT", dependency_lock_sha256=preparation["dependency_lock_sha256"],
                      quality_scorer_sha256=BASE.sha(ROOT / "src/carr_library/transcription_quality.py"),
                      runtime_unchanged="PASS", observations=scored, quality_threshold="NOT_SET",
                      long_scene_asr="EXECUTED", numeric_normalization="literal normalized text; numeral verbalization can affect WER/CER",
                      interpretation="Independent ASR proxy for intelligibility; not human listening or speaker identity.")
    except BaseException as error:
        report.update(status="FAIL", error_type=type(error).__name__, error=str(error))
        if "observed" in locals():
            report["unscored_observations"] = observed.get("observations", [])
        if "scored" in locals():
            report["observations"] = scored
        BASE.write_json(report_path, report)
        raise
    BASE.write_json(report_path, report)
    print("INDEPENDENT_ASR_OBSERVATIONS_PASS", len(scored))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--target", action="store_true")
    mode.add_argument("--prepare", action="store_true")
    for flag in ("cases", "model", "report"):
        parser.add_argument("--" + flag, type=Path)
    args = parser.parse_args()
    if args.target:
        target(args)
    elif args.prepare:
        prepare()
    else:
        host()
