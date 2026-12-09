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
sha = BASE.sha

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
    arm = os.environ.get("RES01_DURATION_ARM")
    require(arm in ("auto", "uk-2.8s"), "Unexpected short-duration arm.")
    changed = arm == "uk-2.8s"
    require(variant["source_sha"] == receipt["source_sha"] == source
            and variant["candidate_sha"] == candidate
            and variant["steps"] == receipt["synthesis_steps"] == 16
            and variant["segment_limit"] == receipt["segment_limit"] == 200
            and variant["mode"] == "SHORT_DURATION_AB" and variant["arm"] == arm
            and variant["target_duration_seconds"] == (2.8 if changed else None)
            and variant["product_src_tree"] == variant["candidate_src_tree"] == tree
            and variant["production_worker_modified_in_memory"] is changed
            and variant["source_files_modified"] is False
            and variant["diagnostic_fixture_only"] is True
            and variant["profile_and_cache_isolated_by_runner"] is True
            and all(type(variant[k]) is str and len(variant[k]) == 64
                    and all(c in "0123456789abcdef" for c in variant[k])
                    for k in ("worker_sha256", "executed_worker_sha256"))
            and ((variant["worker_sha256"] != variant["executed_worker_sha256"]) == changed),
            "Missing exact short-duration variant identity.")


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


def short_render_cases(output, metrics, frames, expected, cases_dir, case_ids):
    """Extract exact short lines from one independently pinned completed render."""
    require(len(expected) == len(case_ids) == 2 and len(set(case_ids)) == 2
            and all(name in {'initial-en-control', 'clone-en', 'clone-uk-initial', 'clone-uk-edited'}
                    for name in case_ids), 'Unexpected short case matrix.')
    require(type(frames) is int and frames > 0 and metrics['sample_rate'] == 24000,
            'Invalid short render geometry.')
    hashes = {'timeline.json': metrics['timeline_sha256'],
              'stem-001.wav': metrics['dry_stem']['sha256'],
              'master.wav': metrics['master']['sha256']}
    matching = [p.parent for p in (output / 'scene/renders').glob('*/complete.json')
                if all((p.parent / name).is_file() and sha(p.parent / name) == pin
                       for name, pin in hashes.items())]
    require(len(matching) == 1, 'Could not uniquely identify short render.')
    render = matching[0]
    timeline = json.loads((render / 'timeline.json').read_text(encoding='utf-8'))
    lines = timeline['lines']
    rows = metrics['dry_stem']['lines']
    require(timeline['sample_rate'] == 24000 and len(lines) == len(rows) == 2
            and [r['text'] for r in lines] == expected, 'Unexpected short dialogue text.')
    cases = []
    with wave.open(str(render / 'stem-001.wav'), 'rb') as wav:
        require((wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes())
                == (24000, 2, 2, frames), 'Wrong short dry stem geometry.')
        cursor = 0
        for line, metric, language, case_id in zip(lines, rows, ['en', 'uk'], case_ids):
            start, end = line['start_frame'], line['end_frame']
            require(type(start) is int and type(end) is int and start == cursor < end <= frames
                    and (start, end) == (metric['start_frame'], metric['end_frame'])
                    and metric['frames'] == end - start, 'Invalid short dialogue boundaries.')
            wav.setpos(start)
            pcm = wav.readframes(end - start)
            require(len(pcm) == (end - start) * 4, 'Truncated short PCM interval.')
            sample = cases_dir / (case_id + '.wav')
            with sample.open('xb') as stream, wave.open(stream, 'wb') as out:
                out.setparams((2, 2, 24000, 0, 'NONE', 'not compressed'))
                out.writeframes(pcm)
            cases.append({'id': case_id, 'language': language, 'audio': str(sample),
                          'audio_sha256': sha(sample), 'reference': line['text']})
            cursor = end
        require(cursor == frames, 'Unassigned short PCM.')
    require(all(sha(render / name) == pin for name, pin in hashes.items()),
            'Short render changed during extraction.')
    return cases, render, hashes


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
        require([c["id"] for c in cases] == ["reference-en", "clone-en", "clone-uk-initial", "clone-uk-edited"], "Unexpected case matrix.")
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
            with wave.open(str(audio), "rb") as wav:
                timestamps = timestamp_review(segments, wav.getnframes(), wav.getframerate())
            report["observations"].append({"id": case["id"], "language": case["language"],
                "detected_language": info.language, "duration": info.duration,
                "reference": case["reference"], "transcript": transcript, "segments": segments,
                "audio_sha256": case["audio_sha256"], "timestamp_review": timestamps,
                "elapsed_seconds": time.monotonic() - started})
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
    from carr_library.audio.model_manifest import offline_environment
    from carr_library.transcription_quality import review_recognized_words, review_recognized_characters
    probe = load("res01_existing_omni_acceptance", ROOT / "scripts/res01_omnivoice_acceptance.py")
    root = Path(os.environ["RUNNER_TEMP"]) / "res01-public-gguf"
    output = root / "synthetic-scene"
    evidence = root / "evidence"
    report_path = evidence / "independent-asr.json"
    report = {"status": "RUNNING", "scope": "public synthetic SAPI reference, unchanged English line, and both initial/edited short Ukrainian renders",
              "listening_quality": "NOT_RUN", "speaker_similarity": "NOT_RUN", "NVDA": "NOT_RUN",
              "long_scene_asr": "NOT_RUN", "native_network_isolation": "NOT_RUN",
              "supplied_private_asr_worker": "NOT_RUN", "commercial_clearance": "NOT_RUN"}
    try:
        source = probe.clean_source(ROOT.parent)
        receipt_path = output / "acceptance.json"
        receipt = probe.read_json(receipt_path)
        receipt_sha = BASE.sha(receipt_path)
        require(receipt["source_sha"] == source and receipt["status"] == "PASS"
                and receipt["rendered_languages"] == ["en", "uk"] and receipt["extended"] is False
                and receipt.get("diverse_uk_fixture") is False,
                "Wrong or incomplete synthesis receipt.")
        candidate, tree = candidate_identity(source)
        variant_path = evidence / "worker-variant.json"
        variant = json.loads(variant_path.read_text(encoding="utf-8"))
        variant_sha = BASE.sha(variant_path)
        validate_variant(variant, receipt, source, candidate, tree)
        duration_path = evidence / "duration-calls.json"
        duration_sha = BASE.sha(duration_path)
        duration_calls = json.loads(duration_path.read_text(encoding="utf-8"))
        helper = load("res01_duration_helper", ROOT / "scripts/res01_short_duration_worker.py")
        require(duration_calls["status"] == "PASS" and duration_calls["source_sha"] == source
                and duration_calls["candidate_sha"] == candidate and duration_calls["arm"] == variant["arm"]
                and duration_calls["executed_worker_sha256"] == variant["executed_worker_sha256"],
                "Missing actual duration invocation receipt.")
        helper.validate_calls(duration_calls["calls"], variant["arm"])
        cases_dir = root / "asr-cases"
        cases_dir.mkdir()
        original = root / "synthetic.wav"
        transcript = root / "synthetic.txt"
        require(BASE.sha(original) == receipt["reference_sha256"]
                and BASE.sha(transcript) == receipt["reference_transcript_sha256"],
                "Original synthetic fixture changed.")
        control = cases_dir / "reference-en.wav"
        shutil.copyfile(original, control)
        initial, initial_render, initial_hashes = short_render_cases(
            output, receipt["initial_signal_diagnostics"], receipt["initial_frames"],
            [probe.CASES["en"][0], probe.CASES["uk"][0]], cases_dir,
            ["initial-en-control", "clone-uk-initial"])
        edited, render, hashes = short_render_cases(
            output, receipt["signal_diagnostics"], receipt["frames"],
            [probe.CASES["en"][0], probe.CASES["uk"][1]], cases_dir,
            ["clone-en", "clone-uk-edited"])
        require(initial_render != render and initial[0]["audio_sha256"] == edited[0]["audio_sha256"]
                and initial[1]["audio_sha256"] != edited[1]["audio_sha256"],
                "Short edit did not preserve the English control or change the Ukrainian line.")
        cases = [{"id": "reference-en", "language": "en", "audio": str(control),
                  "audio_sha256": BASE.sha(control), "reference": transcript.read_text(encoding="utf-8")},
                 edited[0], initial[1], edited[1]]
        case_file = cases_dir / "cases.json"
        BASE.write_json(case_file, cases)
        work, private_evidence = root / "asr-work", root / "asr-private-evidence"
        preflight = json.loads((evidence / "asr-preflight.json").read_text(encoding="utf-8"))
        preparation = json.loads((private_evidence / "summary.json").read_text(encoding="utf-8"))
        inventory_path = private_evidence / "runtime-file-inventory.json"
        require(preflight["status"] == "PASS" and preflight["source_commit"] == source
                and preparation["status"] == "PASS" and preparation["source_commit"] == source
                and preflight["dependency_lock_sha256"] == preparation["dependency_lock_sha256"] == BASE.EXPECTED_LOCK_SHA256
                and BASE.sha(inventory_path) == preflight["runtime_inventory_sha256"],
                "Existing pinned ASR runtime preparation did not pass or changed.")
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
        require([r["id"] for r in observed["observations"]] == [c["id"] for c in cases],
                "Unexpected short observation order.")
        scored = []
        for case, row in zip(cases, observed["observations"]):
            require(all(row[k] == case[k] for k in ("id", "language", "reference", "audio_sha256"))
                    and BASE.sha(Path(case["audio"])) == case["audio_sha256"], "Case identity changed.")
            scored.append({**row, "word_review": review_recognized_words(row["reference"], row["transcript"]),
                           "character_review": review_recognized_characters(row["reference"], row["transcript"])})
        require(BASE.inventory(runtime) == before
                and all(BASE.sha(model / name) == checksum for name, (_, checksum) in BASE.MODEL_FILES.items())
                and all(BASE.sha(render / name) == pin for name, pin in hashes.items())
                and all(BASE.sha(initial_render / name) == pin for name, pin in initial_hashes.items())
                and BASE.sha(Path(initial[0]["audio"])) == initial[0]["audio_sha256"]
                and BASE.sha(receipt_path) == receipt_sha
                and BASE.sha(original) == receipt["reference_sha256"]
                and BASE.sha(transcript) == receipt["reference_transcript_sha256"]
                and probe.clean_source(ROOT.parent) == source, "Qualification inputs or runtime changed.")
        require(candidate_identity(source) == (candidate, tree)
                and BASE.sha(variant_path) == variant_sha and BASE.sha(duration_path) == duration_sha,
                "Production identity or duration receipt changed during ASR.")
        validate_variant(variant, receipt, source, candidate, tree)
        report.update(status="PASS", source_sha=source, synthesis_receipt_sha256=receipt_sha,
                      worker_variant_sha256=BASE.sha(variant_path), synthesis_steps=variant['steps'],
                      duration_arm=variant['arm'], target_duration_seconds=variant['target_duration_seconds'],
                      duration_calls_sha256=duration_sha,
                      segment_limit=variant['segment_limit'], candidate_sha=variant['candidate_sha'],
                      product_src_tree=variant['product_src_tree'],
                      timestamp_bounds="FAIL" if any(r["timestamp_review"]["status"] == "FAIL" for r in scored) else "PASS",
                      decode_parameters={'beam_size':5, 'temperature':0.0, 'vad_filter':False,
                                         'condition_on_previous_text':False},
                      render_hashes=hashes, initial_render_hashes=initial_hashes,
                      unchanged_english_sha256=initial[0]['audio_sha256'], model_repository=BASE.MODEL_REPOSITORY,
                      model_revision=BASE.MODEL_REVISION, model_hashes={k:v[1] for k,v in BASE.MODEL_FILES.items()},
                      model_license="MIT", dependency_lock_sha256=preparation["dependency_lock_sha256"],
                      quality_scorer_sha256=BASE.sha(ROOT / "src/carr_library/transcription_quality.py"),
                      runtime_unchanged="PASS", observations=scored, quality_threshold="NOT_SET",
                      long_scene_asr="NOT_RUN_SHORT_MATRIX_ONLY", short_scene_asr="EXECUTED", numeric_normalization="literal normalized text; numeral verbalization can affect WER/CER",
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
