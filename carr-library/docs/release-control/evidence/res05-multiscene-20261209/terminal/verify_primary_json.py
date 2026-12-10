"""Read-only verification of the one authorized run's original text artifact.

No model/audio download, execution or listening claim. WAV measurements remain
runner-produced evidence checked against the exact peer-reviewed producer.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import stat
import sys
import zipfile

RUN = 48422305948
JOB = 148726560729
SHA = "a0fd44c2b729c9ca0d0bd5d48b9187bc5001438f"
STAGES = ("first-stop", "second-stop", "complete", "verify")
COUNTS = (2, 6, 12, 12)
NEW = (2, 4, 6, 0)
RATE = 48000


def require(value, message):
    if not value:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key")
        result[key] = value
    return result


def parse(raw):
    def reject(value):
        raise ValueError("Nonfinite JSON: " + value)
    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def hexhash(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def audit(a):
    freeze = parse((a.directory / "multiscene-source-freeze.json").read_bytes())
    for item in freeze["files"]:
        require(digest((a.source / item["path"]).read_bytes()) == item["sha256"], "Local reviewed producer changed")
    sys.path[:0] = [str(a.source / "carr-library/scripts"), str(a.source / "carr-library/src")]
    import acestep_multiscene_qualification as q
    from acestep_dependency_lock import verify, inventory
    from acestep_turbo_inference_qualification import PIN, REVISION, PINNED, REPO
    from carr_library.audio.jobs import _json_bytes

    run = parse((a.directory / "multiscene-run-original.json").read_bytes())
    jobs = parse((a.directory / "multiscene-jobs-original.json").read_bytes())
    artifact = parse((a.directory / "multiscene-artifact-original.json").read_bytes())
    require((run["id"], run["head_sha"], run["event"], run["run_attempt"], run["status"], run["conclusion"])
            == (RUN, SHA, "push", 1, "completed", "success"), "Unexpected run identity/result")
    require(run["path"] == ".github/workflows/res05-acestep-turbo-outpaint.yml", "Unexpected workflow")
    require(len(jobs["jobs"]) == 1, "Unexpected job inventory")
    job = jobs["jobs"][0]
    require((job["id"], job["name"], job["status"], job["conclusion"])
            == (JOB, "actual-outpaint-turbo-cpu", "completed", "success"), "Unexpected job identity/result")
    require(all(s["conclusion"] == "success" for s in job["steps"]), "An actual workflow step was not successful")
    require(artifact["workflow_run"]["id"] == RUN and artifact["workflow_run"]["head_sha"] == SHA
            and artifact["name"] == "res05-ace-outpaint-" + SHA and not artifact["expired"], "Artifact is not from this exact run")
    raw_zip = a.archive.read_bytes()
    zip_sha = digest(raw_zip)
    require(len(raw_zip) == artifact["size_in_bytes"], "Original ZIP byte count differs")
    require(artifact["digest"] == "sha256:" + zip_sha, "Original ZIP SHA256 differs")

    expected_names = {"tested-commit.txt", "upstream-commit.txt", "source-contracts.log", "dependencies.json",
        "publisher-code-metadata.json", "acquired-assets.json", "staged-reviewed-code.json", "preflight.json",
        "preparation.log", "outpaint-profile.json", "artifact-index.json"}
    expected_names.update("multiscene-" + stage + suffix for stage in STAGES for suffix in (".json", ".log"))
    members = {}
    with zipfile.ZipFile(a.archive) as z:
        require(len(z.infolist()) == len(set(z.namelist())) == 19 and set(z.namelist()) == expected_names,
                "Unexpected original ZIP member inventory")
        require(z.testzip() is None, "Original ZIP CRC failure")
        for item in z.infolist():
            require(not item.is_dir() and not stat.S_ISLNK(item.external_attr >> 16)
                    and item.file_size <= 16 * 1024**2, "Nonregular or oversized public artifact member")
            raw = z.read(item)
            require(b"\0" not in raw, "Binary public artifact member")
            raw.decode("utf-8-sig")
            members[item.filename] = raw
    index = parse(members["artifact-index.json"])
    require(set(index) == expected_names - {"artifact-index.json"}, "Incomplete artifact index")
    require(all(index[k] == {"bytes": len(v), "sha256": digest(v)} for k, v in members.items()
                if k != "artifact-index.json"), "Original member differs from the runner's index")
    require(members["tested-commit.txt"].decode().strip() == SHA, "Wrong tested source")
    require(members["upstream-commit.txt"].decode().strip() == PIN, "Wrong upstream source")
    require(re.search(r"\nRan 43 tests in [0-9.]+s\s+OK\s*$", members["source-contracts.log"].decode()),
            "Expected complete 43-test source gate")

    dependencies = parse(members["dependencies.json"])
    require(verify("linux", dependencies) == 57, "Wrong CPU dependency inventory")
    dependency_sha = digest(json.dumps(inventory(dependencies), sort_keys=True, separators=(",", ":"),
        allow_nan=False).encode())
    preflight, profile = (parse(members[k]) for k in ("preflight.json", "outpaint-profile.json"))
    require(preflight["status"] == "PASS" and preflight["source_revision"] == PIN
            and preflight["revision"] == REVISION and 0 < preflight["files"] <= 40960
            and preflight["bytes"] > 0 and preflight["rights"] == "Test-only; full redistribution NOT_RUN",
            "Unexpected reviewed runtime preparation")
    require(profile["original_manifest_sha256"] == preflight["manifest_sha256"]
            and hexhash(profile["outpaint_manifest_sha256"]) and profile["tested_sha"] == SHA
            and profile["rights"] == "test-only", "Outpaint profile is not bound to preflight")
    assets = parse(members["acquired-assets.json"])
    require(all(assets.get(k) == v for k, v in PINNED.items()), "Pinned model asset changed")
    staged = parse(members["staged-reviewed-code.json"])
    require(staged == {"source_revision": PIN, "files": {
        "acestep-v15-turbo/configuration_acestep_v15.py": "5f15aa79fe793bba3c00b6992dd193a269954950603d5031ecd7703b0fa69da1",
        "acestep-v15-turbo/modeling_acestep_v15_turbo.py": "71b22e01b490bd9e149e4c0c5da2e1f512126f3ab3316e0ae97779af84d19512"}},
        "Reviewed checkpoint code staging differs")
    publisher = parse(members["publisher-code-metadata.json"])
    require(publisher["revision"] == REVISION and set(publisher["excluded_from_download"]) == set(staged["files"]),
            "Publisher checkpoint Python was not excluded")

    expected_plan = q.scene_plan()
    plan = parse(_json_bytes(expected_plan.to_dict()))
    require(not expected_plan.synthesis_roles and len(expected_plan.scenes) == 3, "Unexpected producer plan")
    plan_sha = digest(_json_bytes(plan))
    scene_ids = [s.id for s in expected_plan.scenes]
    reports = [parse(members["multiscene-" + s + ".json"]) for s in STAGES]
    previous_calls, previous_snapshot, all_chunks = [], {}, set()
    for i, (stage, report) in enumerate(zip(STAGES, reports)):
        require((report["stage"], report["accepted_windows"], report["new_model_calls"], report["windows"], report["duration_seconds"])
                == (stage, COUNTS[i], NEW[i], 12, 120), "Wrong stage extent")
        require(report["status"] == ("CONTROLLED_STOP" if i < 2 else "ACTUAL_MULTISCENE_PCM_PASS"), "Wrong stage status")
        require(report["tested_sha"] == SHA and report["source_revision"] == PIN and report["model_revision"] == REVISION
                and report["production_plan"] == plan and report["plan_sha256"] == plan_sha
                and report["original_script_sha256"] == expected_plan.source_sha256, "Source/typed plan changed")
        require(report["model"] == {"engine": "ace-step", "model_id": REPO, "revision": REVISION,
            "license": "MIT", "manifest_sha256": profile["outpaint_manifest_sha256"]}, "Wrong model identity")
        lock = report["dependency_lock"]
        require(lock["platform"] == "linux" and lock["count"] == 57 and lock["sha256"] == dependency_sha
                and lock["python"].startswith("3.11."), "Runtime lock is not the prepared CPU runtime")
        require(hexhash(report["ffmpeg_sha256"]) and report["network_isolated"] is True
                and report["network_scope"] == "linux-distinct-network-namespace", "Wrong binary/offline identity")
        require(report["prior_prefix_unchanged"] is True and report["controller_process_reopened"] is (i > 0)
                and report["music_only"] is True, "Missing reopen/music-only evidence")
        require(all(report[k] == "NOT_RUN" for k in ("voice_inference", "listening", "neural_continuity",
            "physical_keyboard", "nvda", "redistribution")), "Scope was overstated")
        require(finite(report["elapsed_seconds"]) and report["elapsed_seconds"] > 0
                and type(report["child_peak_rss_kib"]) is int and report["child_peak_rss_kib"] > 0, "Missing resource measurement")
        if i:
            require(all(report[k] == reports[0][k] for k in ("model", "dependency_lock", "ffmpeg_sha256", "plan_sha256")),
                    "Runtime/model/plan identity changed across controller processes")
        snapshot = report["checkpoints"]
        expected_counts = ([2], [4, 2], [4, 4, 4], [4, 4, 4])[i]
        require(set(snapshot) == set(scene_ids[:len(expected_counts)]), "Wrong accepted scene set")
        calls = report["model_worker_calls"]
        require(calls[:len(previous_calls)] == previous_calls and len(calls) == COUNTS[i], "Cumulative model calls changed")
        for scene, count in zip(scene_ids, expected_counts):
            row, parent = snapshot[scene], None
            require(row["count"] == count and hexhash(row["job_key"]) and hexhash(row["state_sha256"])
                    and len(row["chunks"]) == count, "Invalid checkpoint inventory")
            require((hexhash(row["cue_sha256"]) if count == 4 else row["cue_sha256"] is None), "Invalid completed cue state")
            for number, chunk in enumerate(row["chunks"]):
                require(chunk["number"] == number and chunk["parent_sha256"] == parent and hexhash(chunk["sha256"])
                        and chunk["frames"] == 10 * RATE and 0 < chunk["sample_peak"] <= 32768
                        and finite(chunk["rms"]) and chunk["rms"] > 0, "Invalid accepted PCM/parent chain")
                parent = chunk["sha256"]
            if scene in previous_snapshot:
                old = previous_snapshot[scene]
                require(row["job_key"] == old["job_key"] and row["chunks"][:old["count"]] == old["chunks"], "Prefix changed")
                if old["cue_sha256"]:
                    require(row == old, "Unaffected completed scene changed")
        require(Counter(calls) == Counter({r["job_key"]: r["count"] for r in snapshot.values()}), "Duplicate or missing actual worker call")
        log = members["multiscene-" + stage + ".log"].decode()
        events = [parse(line.split("ACTUAL_ACE_WORKER ", 1)[1]) for line in log.splitlines() if line.startswith("ACTUAL_ACE_WORKER ")]
        require(events == [{"number": n + 1, "job_key": key} for n, key in enumerate(calls[len(previous_calls):])],
                "Raw actual worker log differs from accepted calls")
        require(log.rstrip().endswith("Three-scene ACE-Step " + stage + ": " + report["status"]), "Missing stage completion marker")
        previous_calls, previous_snapshot = calls, snapshot
        if i == 0:
            require(set(report["rejected_requests"]) == {"seed", "tempo", "output_budget", "weight_mutation"}
                    and all(isinstance(v, str) and v for v in report["rejected_requests"].values()), "Missing negative resume refusals")
        else:
            require(report["rejected_requests"] == {}, "Unexpected negative stage evidence")

    final = reports[2]
    require(reports[3]["output"] == final["output"] and reports[3]["run_key"] == final["run_key"], "Completed output changed on reopen")
    output = final["output"]
    require((output["frames"], output["sample_rate"], output["channels"]) == (120 * RATE, RATE, 2)
            and hexhash(output["master_sha256"]) and output["chapter_pcm_matches_master"] is True, "Wrong master geometry/hash")
    require(len(output["chapters"]) == 3 and len(output["joins"]) == 11, "Missing chapters/joins")
    for i, (chapter, scene) in enumerate(zip(output["chapters"], expected_plan.scenes)):
        require((chapter["id"], chapter["title"], chapter["start_frame"], chapter["end_frame"])
                == (scene.id, scene.title, i * 40 * RATE, (i + 1) * 40 * RATE), "Chapter identity/timing changed")
    for i, join in enumerate(output["joins"], 1):
        require(join["frame"] == i * 10 * RATE and join["boundary"] == ("scene" if i in (4, 8) else "window")
                and len(join["channels"]) == 2, "Wrong master join identity")
        require(all(finite(v) and v >= 0 for row in join["channels"] for v in row.values()), "Invalid measured join diagnostic")
    require(set(output["stems"]) == {"stem-001.wav"}, "Wrong music stem inventory")
    stem = output["stems"]["stem-001.wav"]
    require((stem["label"], stem["frames"], stem["sample_rate"], stem["channels"], stem["master_compared_frames"])
            == ("Music (dry)", 120 * RATE, RATE, 2, 3 * (40 * RATE - RATE // 2))
            and stem["excluded_scene_fade_frames_each_end"] == RATE // 4 and 0 <= stem["max_master_delta_pcm16"] <= 1
            and hexhash(stem["sha256"]) and finite(stem["peak"]) and stem["peak"] > 0, "Wrong actual stem evidence")
    require(set(final["scene_pcm"]) == set(scene_ids), "Missing actual scene PCM measurements")
    for scene in scene_ids:
        row = final["scene_pcm"][scene]
        require(row["pcm"]["frames"] == 40 * RATE and row["pcm"]["sample_peak"] > 0
                and finite(row["pcm"]["rms"]) and row["pcm"]["rms"] > 0
                and 0 <= row["pcm"]["maximum_pcm_quantization_error"] <= 1, "Scene PCM differs from accepted chunks")
        require([j["frame"] for j in row["joins"]["joins"]] == [10 * RATE, 20 * RATE, 30 * RATE]
                and row["joins"]["interpretation"] == "diagnostics-only; listening NOT_RUN", "Wrong scene join evidence")
        all_chunks.update(c["sha256"] for c in final["checkpoints"][scene]["chunks"])
    require(len(all_chunks) == 12, "Generated window identities are not distinct")
    for report in reports[2:]:
        measurement = report["measurements"]
        require(finite(measurement["integrated_lufs"]) and finite(measurement["true_peak_dbfs"])
                and measurement["true_peak_dbfs"] <= -1, "Existing true-peak/measurement gate failed")

    return {"status": "PASS_SCOPED_ACTUAL_MULTISCENE_TEXT_EVIDENCE", "run_id": RUN, "job_id": JOB,
        "execution_sha": SHA, "artifact_id": artifact["id"], "zip_bytes": len(raw_zip), "zip_sha256": zip_sha,
        "zip_crc": "PASS", "artifact_index": "PASS", "members": index, "source_tests_passed": 43,
        "stages": [{"stage": r["stage"], "accepted_windows": r["accepted_windows"], "new_model_calls": r["new_model_calls"],
            "elapsed_seconds": r["elapsed_seconds"], "child_peak_rss_kib": r["child_peak_rss_kib"]} for r in reports],
        "distinct_generated_windows": 12, "within_scene_parent_continuations": 9,
        "elapsed_controller_seconds": sum(r["elapsed_seconds"] for r in reports),
        "peak_child_rss_kib": max(r["child_peak_rss_kib"] for r in reports), "preflight": preflight,
        "model": final["model"], "dependency_lock": final["dependency_lock"], "ffmpeg_sha256": final["ffmpeg_sha256"],
        "network_scope": final["network_scope"], "output": output, "measurements": final["measurements"],
        "unchanged_completed_scene_cache": True, "zero_calls_on_completed_reopen": True,
        "scope_limit": "WAV measurements were executed by the exact reviewed runner; public originals contain text and hashes only, so no independent local WAV remeasurement or listening is claimed.",
        "human_listening": "NOT_RUN", "physical_NVDA": "NOT_RUN", "redistribution": "NOT_RUN", "whole_plan3": "NOT_ACCEPTED"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit(args)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n")
    print(json.dumps({k: result[k] for k in ("status", "run_id", "zip_sha256", "distinct_generated_windows",
        "within_scene_parent_continuations", "elapsed_controller_seconds", "peak_child_rss_kib")}, indent=2))
