"""Read-only arithmetic cross-check of the retained four diagnostic outputs.

No product imports, native/model execution, tuning, or annotation changes.
"""
from decimal import Decimal
from hashlib import sha256
from itertools import permutations
from pathlib import Path, PureWindowsPath
import argparse
import io
import json
import math
import wave
import zipfile

ROOT = Path(__file__).resolve().parent
CASES = ("first-default", "first-model-card", "second-default", "second-model-card")
SOURCE = "610673729cb474cb51ad3206361a56168dce5e5a"


def rttm_intervals(raw):
    intervals = []
    for line in raw.decode("utf-8").splitlines():
        parts = line.split()
        assert len(parts) == 10 and parts[0] == "SPEAKER" and parts[2] == "1"
        start = Decimal(parts[3]) * 1000
        end = start + Decimal(parts[4]) * 1000
        assert start == int(start) and end == int(end) and 0 <= start < end <= 30000
        intervals.append({"start_ms": int(start), "end_ms": int(end), "speaker": parts[7]})
    return intervals


def active(intervals, start, end):
    return {i["speaker"] for i in intervals if i["start_ms"] <= start and i["end_ms"] >= end}


def crosscheck(reference, hypothesis, published):
    refs = sorted({i["speaker"] for i in reference})
    hyps = sorted({i["speaker"] for i in hypothesis})
    boundaries = sorted({0, 30000} | {i[k] for seq in (reference, hypothesis) for i in seq for k in ("start_ms", "end_ms")})
    spans = [(end - start, active(reference, start, end), active(hypothesis, start, end)) for start, end in zip(boundaries, boundaries[1:])]
    assert 0 < len(hyps) <= 8 and 0 < len(refs) <= 8
    weights = {(r, h): sum(ms for ms, rs, hs in spans if r in rs and h in hs)
               for r in refs for h in hyps}
    # Independent exhaustive assignment; allow extra/unmatched hypothesis
    # channels instead of assuming the previous three-speaker outcome.
    if len(hyps) <= len(refs):
        totals = [sum(weights[r, h] for h, r in zip(hyps, assignment))
                  for assignment in permutations(refs, len(hyps))]
    else:
        totals = [sum(weights[r, h] for r, h in zip(refs, assignment))
                  for assignment in permutations(hyps, len(refs))]
    maximum = max(totals)
    mapping = published["hypothesis_to_reference"]
    assert set(mapping) <= set(hyps) and set(mapping.values()) <= set(refs)
    assert len(set(mapping.values())) == len(mapping)
    assert sum(weights[r, h] for h, r in mapping.items()) == maximum
    result = {
        "duration_ms": 30000,
        "reference_speakers": len(refs),
        "hypothesis_speakers": len(hyps),
        "reference_speaker_ms": sum(ms * len(r) for ms, r, _ in spans),
        "hypothesis_speaker_ms": sum(ms * len(hs) for ms, _, hs in spans),
        "reference_overlap_ms": sum(ms for ms, r, _ in spans if len(r) > 1),
        "missed_speaker_ms": sum(ms * max(len(r) - len(hs), 0) for ms, r, hs in spans),
        "false_alarm_speaker_ms": sum(ms * max(len(hs) - len(r), 0) for ms, r, hs in spans),
        "correct_speaker_ms": maximum,
        "confusion_speaker_ms": sum(ms * min(len(r), len(hs)) for ms, r, hs in spans) - maximum,
    }
    result["error_speaker_ms"] = sum(result[k] for k in ("missed_speaker_ms", "false_alarm_speaker_ms", "confusion_speaker_ms"))
    result["der"] = result["error_speaker_ms"] / result["reference_speaker_ms"]
    for key, value in result.items():
        assert math.isclose(value, published[key], rel_tol=0, abs_tol=1e-14), (key, value, published[key])
    per_reference = {}
    for speaker in refs:
        label = next((h for h, r in mapping.items() if r == speaker), None)
        reference_ms = sum(ms for ms, r, _ in spans if speaker in r)
        correct_ms = sum(ms for ms, r, hs in spans if speaker in r and label in hs)
        per_reference[speaker] = {"reference_ms": reference_ms, "correct_ms": correct_ms, "hypothesis_label": label, "recall": correct_ms / reference_ms}
    assert per_reference == published["diagnostics"]["per_reference_speaker"]
    return {**result, "hypothesis_to_reference": mapping, "maximum_cardinality_optimal_mapping_count": totals.count(maximum), "per_reference_speaker": per_reference}


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--historical-evidence", type=Path, required=True)
args = parser.parse_args()
old_raw = args.historical_evidence.read_bytes()
assert sha256(old_raw).hexdigest() == "a7d1fe2d9c6516f3b5f7677099a2d2639781fb16c941405dbe1ffd6015c8a283"
with zipfile.ZipFile(io.BytesIO(old_raw)) as old:
    historical = {case: {name: old.read(case + "/" + name) for name in (
        "public-input.wav", "reference.rttm", "reference.observation.json",
        "hypothesis.rttm", "pack-manifest.json")} for case in ("first-default", "second-default")}

run = json.loads((ROOT / "original-run.json").read_text())
jobs = json.loads((ROOT / "original-jobs.json").read_text())["jobs"]
artifacts = json.loads((ROOT / "original-artifacts.json").read_text())["artifacts"]
assert run["id"] == 47594212053 and run["run_attempt"] == 1
assert run["head_sha"] == SOURCE and run["event"] == "push"
assert run["status"] == "completed" and run["conclusion"] == "success"
assert len(jobs) == 1 and jobs[0]["id"] == 145907316276
assert jobs[0]["status"] == "completed" and jobs[0]["conclusion"] == "success"
assert len(artifacts) == 1 and artifacts[0]["id"] == 15963672665
assert artifacts[0]["workflow_run"]["head_sha"] == SOURCE
artifact = ROOT / "original-evidence.zip"
assert artifact.stat().st_size == artifacts[0]["size_in_bytes"] == 2492382
assert sha256(artifact.read_bytes()).hexdigest() == artifacts[0]["digest"].removeprefix("sha256:")

baseline_geometry = dict(spkcache=264, fifo=0, chunk=264, update_period=188,
                         left_context=1, right_context=1)
candidate_geometry = dict(spkcache=264, fifo=40, chunk=340, update_period=300,
                          left_context=1, right_context=40)
candidate_options = ["--diar-spkcache", "264", "--diar-fifo", "40", "--diar-chunk", "340",
                     "--diar-update-period", "300", "--diar-lc", "1", "--diar-rc", "40"]
defaults = dict(onset=.641, offset=.561, pad_onset=.229, pad_offset=.079,
                min_duration_on=.511, min_duration_off=.296)
rows = []
with zipfile.ZipFile(ROOT / "original-evidence.zip") as archive:
    assert archive.testzip() is None
    assert len(archive.namelist()) == len(set(archive.namelist())) == 75
    plan_raw = archive.read("comparison-plan.json")
    plan, comparison = json.loads(plan_raw), json.loads(archive.read("comparison.json"))
    assert plan["source_commit"] == comparison["source_commit"] == SOURCE
    assert plan["schema"] == comparison["schema"] == "res07-fourth-speaker-model-card-geometry/1"
    assert comparison["manifest_sha256"] == sha256(plan_raw).hexdigest()
    assert comparison["status"] == "PASS"
    assert all(v["quality_gate"] == "NOT_DEFINED" and v["acceptance"] == "NOT_CERTIFIED"
               for v in (plan, comparison))
    assert [r["name"] for r in plan["cases"]] == [r["name"] for r in comparison["cases"]] == list(CASES)
    assert plan["defaults"] == defaults
    assert plan["intervention"]["geometry"] == candidate_geometry
    assert plan["intervention"]["baseline_geometry"] == baseline_geometry
    for case in CASES:
        prefixes = [name.rsplit("/", 1)[0] + "/" for name in archive.namelist() if name.endswith(case + "/report.json")]
        assert len(prefixes) == 1
        prefix = prefixes[0]
        files = {name: archive.read(prefix + name) for name in ("report.json", "score.json", "hypothesis.rttm", "reference.rttm", "hypothesis.observation.json", "reference.observation.json", "public-input.wav", "pack-manifest.json", "native-stderr.txt", "native-invocation.json", "model-card.md")}
        hashes = {name: sha256(value).hexdigest() for name, value in files.items()}
        report, score = (json.loads(files[name]) for name in ("report.json", "score.json"))
        assert report["source_commit"] == SOURCE
        assert report["status"] == "PASS" and report["phase"] == "complete" and report["child_exit_code"] == 0
        assert report["inference"] == "NATIVE_PIPELINE_RETURNED" and report["inference_mode"] == "streaming"
        assert report["acceptance"] == "NOT_CERTIFIED" and report["quality_gate"] == "NOT_DEFINED"
        assert report["stdout_bytes"] == len(files["hypothesis.rttm"])
        assert report["stderr_bytes"] == len(files["native-stderr.txt"])
        for field, name in (("hypothesis_sha256", "hypothesis.observation.json"), ("reference_sha256", "reference.observation.json"), ("media_sha256", "public-input.wav"), ("manifest_sha256", "pack-manifest.json"), ("stderr_sha256", "native-stderr.txt")):
            assert report[field] == hashes[name]
        for field in ("hypothesis_sha256", "reference_sha256", "media_sha256"):
            assert score[field] == report[field]
        legacy_case = "first-default" if case.startswith("first-") else "second-default"
        old = historical[legacy_case]
        for name in ("public-input.wav", "reference.rttm", "reference.observation.json"):
            assert files[name] == old[name], (case, name, "historical input changed")
        if case.endswith("default"):
            assert files["hypothesis.rttm"] == old["hypothesis.rttm"], "baseline did not reproduce"
        manifest = json.loads(files["pack-manifest.json"])
        old_manifest = json.loads(old["pack-manifest.json"])
        assert manifest["source_commit"] == SOURCE
        for key in ("runtime", "model", "fixture", "files"):
            assert manifest[key] == old_manifest[key], (case, key, "pack identity changed")
        assert report["runtime"] == manifest["runtime"] and report["model"] == manifest["model"]
        assert report["fixture"] == manifest["fixture"]
        assert hashes["model-card.md"] == "5fe88ca4020d2ee134f806a0a02c52c19855b73047bc2e6f25b9171e1abeebfd"
        invocation = json.loads(files["native-invocation.json"])
        assert invocation["source_commit"] == SOURCE
        assert invocation["upstream_commit"] == "abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8"
        assert invocation["manifest_sha256"] == hashes["pack-manifest.json"]
        assert invocation["geometry_origin"] == "PINNED_SOURCE_RESOLUTION"
        baseline = case.endswith("default")
        geometry = baseline_geometry if baseline else candidate_geometry
        profile = "default" if baseline else "model-card-offline"
        assert report["geometry_profile"] == invocation["geometry_profile"] == profile
        assert report["source_derived_geometry"] == invocation["source_derived_geometry"] == geometry
        assert report["segmentation_defaults"] == invocation["segmentation_defaults"] == defaults
        assert report["segmentation_options"] == invocation["segmentation_options"] == []
        assert report["segmentation_profile"] == "default"
        argv = invocation["argv"]
        exe = PureWindowsPath(argv[0])
        pack = exe.parents[3]
        assert exe.name == "nemo-speech.exe" and pack.name == "pack" and pack.parent.name == case
        options = ["--preset", "v3-offline"] if baseline else candidate_options
        assert argv == [str(exe), "diarize", str(pack / manifest["fixture"]["pcm"]),
                        "--model", str(pack / manifest["model"]["file"]), "--backend", "cpu",
                        *options, "--no-batching", "--format", "rttm", "--recording-id",
                        manifest["fixture"]["recording_id"]]
        assert report["geometry_options"] == options
        assert PureWindowsPath(invocation["cwd"]) == pack.parent / "execution"
        environment = {k.upper(): v for k, v in invocation["environment"].items()}
        allowed = {"SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "NUMBER_OF_PROCESSORS",
                   "PATH", "NEMO_SPEECH_MODEL_DIR", "HF_HUB_OFFLINE", "HF_HUB_DISABLE_TELEMETRY",
                   "DO_NOT_TRACK", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"}
        assert set(environment) <= allowed
        assert all(environment[k] == "2" for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"))
        assert all(environment[k] == "1" for k in ("HF_HUB_OFFLINE", "HF_HUB_DISABLE_TELEMETRY", "DO_NOT_TRACK"))
        assert PureWindowsPath(environment["PATH"]) == exe.parent
        assert PureWindowsPath(environment["NEMO_SPEECH_MODEL_DIR"]) == pack.parent / "execution/cache"
        intervals = {}
        for role in ("reference", "hypothesis"):
            intervals[role] = rttm_intervals(files[role + ".rttm"])
            observation = json.loads(files[role + ".observation.json"])
            assert observation["role"] == role and observation["duration_ms"] == 30000
            assert observation["speakers"] == intervals[role]
            assert observation["media_sha256"] == hashes["public-input.wav"]
        with wave.open(io.BytesIO(files["public-input.wav"]), "rb") as wav:
            assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()) == (1, 2, 16000, 480000)
        published = score["metrics"]["der"]["result"]
        assert published == report["metrics"]["der"]["result"]
        assert published["collar_ms"] == 0 and published["overlap_scored"] is True
        rows.append({"case": case, "files": {name: {"bytes": len(value), "sha256": hashes[name]} for name, value in files.items()}, "computed_from_raw_rttm": crosscheck(intervals["reference"], intervals["hypothesis"], published), "report_acceptance": report["acceptance"], "quality_gate": report["quality_gate"], "runtime": report["runtime"], "model": report["model"], "segmentation_options": report["segmentation_options"], "geometry": geometry, "os_network_isolation": report["os_network_isolation"], "historical_inputs_equal": True, "historical_baseline_rttm_equal": True if baseline else None})

output = {"schema": "resonance.original-rttm-consistency/1", "status": "ORIGINAL_RAW_RTTM_AND_SCORE_CONSISTENT", "source_commit": SOURCE, "run_id": 47594212053, "attempt": 1, "job_id": 145907316276, "artifact_id": 15963672665, "artifact_bytes": (ROOT / "original-evidence.zip").stat().st_size, "artifact_sha256": sha256((ROOT / "original-evidence.zip").read_bytes()).hexdigest(), "quality_replacement": "NOT_ESTABLISHED", "additional_analysis_inference": "NOT_RUN", "reference_or_threshold_changes": [], "cases": rows}
(ROOT / "raw-rttm-consistency.json").write_text(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
print(json.dumps({"status": output["status"], "quality_replacement": output["quality_replacement"], "cases": [{"case": r["case"], **r["computed_from_raw_rttm"]} for r in rows]}, ensure_ascii=False))
