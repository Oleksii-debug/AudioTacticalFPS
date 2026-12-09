"""Verify retained primary evidence and exact Git identities; no product execution.

Run from any directory: python verify_plan2_carry.py
Requires the repository objects for the explicitly bound revisions below.
"""
from __future__ import annotations

import ast
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = Path(subprocess.check_output(
    ["git", "-C", str(HERE), "rev-parse", "--show-toplevel"], text=True).strip())
ELECTED = "95699e79ca0d42f2f4456a700c8d60a4ad3b867f"
RECEIVER = "a0d170d0dcdf2136c7d98b94f7b38f9a5ed39a92"
TESTED = "a6ec7181780cc489ab84cf5c359cc2e269e43ab7"
EPISODE = "b240369e96c53d7437d2f0bb5fe87f21dcbf3ad1"
D04 = "ef9477854fe7e47c5c6946d0d03dfac5c2504101"
UNICODE = "43cc99079f357cc123a8fec79bc79d8d7279e5f7"
RECORDING = "a14ad9e4ac53f9a3b1484318edda435b58028971"
RECORDING_MERGE = "f7ee4c9079ba7db3a6541bea8aea9c2bf295b85c"
PREFIX = "carr-library/src/carr_library/"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def identity(revision, path):
    return git("rev-parse", f"{revision}:{path}").decode().strip()


def tree(revision, *paths):
    result = {}
    for row in git("ls-tree", "-r", "-z", revision, "--", *paths).split(b"\0"):
        if not row:
            continue
        metadata, name = row.decode().split("\t", 1)
        mode, kind, oid = metadata.split()
        result[name] = {"mode": mode, "kind": kind, "oid": oid}
    return result


def clean_log(text):
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"\x1b\[[0-9;]*m", "", re.sub(r"^\S+Z ", "", normalized, flags=re.M))


def strict_receipt(text, count, passed, revision):
    clean = clean_log(text)
    require(re.search(r"^" + revision + r"$", clean, re.M), "Missing executed checkout SHA")
    require("checkout --progress --force " + revision in clean, "Missing exact checkout")
    pattern = (r"^PASS: ([^\r\n]+?): junit_passed=(\d+), failed=(\d+), "
               r"skipped=(\d+), pytest_exit=(\d+), elapsed_seconds=([\d.]+)")
    modules = [{"path": path, "passed": int(p), "failed": int(f), "skipped": int(s),
                "pytest_exit": int(e), "elapsed_seconds": float(t)}
               for path, p, f, s, e, t in re.findall(pattern, clean, re.M)]
    require(len(modules) == count, "Unexpected number of complete strict receipts")
    require(len({v["path"] for v in modules}) == count, "Duplicate module receipt")
    require(sum(v["passed"] for v in modules) == passed, "Unexpected strict pass count")
    require(all(v["failed"] == v["skipped"] == v["pytest_exit"] == 0 for v in modules),
            "Unsuccessful or skipped strict suite")
    groups = [tuple(map(int, row)) for row in re.findall(
        r"^Required suites complete: (\d+); passed=(\d+); failed=(\d+)", clean, re.M)]
    require(sum(row[0] for row in groups) == count, "Incomplete strict group settlement")
    require(all(a == b and c == 0 for a, b, c in groups), "Failed strict group")
    return {"executed_sha": revision, "modules": sorted(modules, key=lambda x: x["path"]),
            "strict_modules": count, "passed": passed, "failed": 0, "skipped": 0,
            "groups": groups}


def main():
    manifest = json.loads((HERE / "primary/manifest.json").read_text())
    logs = {}
    for entry in manifest["entries"]:
        raw = (HERE / "primary" / entry["file"]).read_bytes()
        decoded = gzip.decompress(raw)
        require(len(raw) == entry["gzip_bytes"], "Compressed length changed")
        require(hashlib.sha256(raw).hexdigest() == entry["gzip_sha256"], "Compressed hash changed")
        require(len(decoded) == entry["decoded_utf8_bytes"], "Decoded length changed")
        require(hashlib.sha256(decoded).hexdigest() == entry["decoded_sha256"], "Decoded hash changed")
        logs[entry["file"]] = decoded.decode("utf-8")

    jobs = {}
    for filename, count, passed, revision, run, job in (
        ("pr3734-windows-148671457774.log.gz", 7, 277, TESTED, 48406877667, 148671457774),
        ("pr3734-linux-148671458477.log.gz", 7, 277, TESTED, 48406877667, 148671458477),
        ("d03-episode-linux-148329665151.log.gz", 5, 269, EPISODE, 48311528501, 148329665151),
        ("d04-source-native-windows-147898583692.log.gz", 110, 7122, D04, 48185287949, 147898583692),
        ("unicode-production-windows-148550380160.log.gz", 2, 73, UNICODE, 48373091742, 148550380160),
        ("pr3746-windows-148703633969.log.gz", 2, 85, RECORDING, 48415866492, 148703633969),
        ("pr3746-linux-148703633380.log.gz", 2, 85, RECORDING, 48415866492, 148703633380),
    ):
        jobs[filename] = {**strict_receipt(logs[filename], count, passed, revision),
                          "run_id": run, "job_id": job,
                          "url": f"https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/{run}/job/{job}"}

    episode = clean_log(logs["d03-episode-linux-148329665151.log.gz"])
    stages = {}
    for name in ("real_public_clip_and_alternate_takes", "original_and_stress_copy_save_reopen",
                 "actual_speech_cancel_after_two_chapters", "resume_real_episode", "one_text_edit",
                 "select_and_replace_real_take", "exact_replay_and_dialogue_excerpt",
                 "director_proposal_and_manual_original_unchanged_after_restore",
                 "independent_restore_without_resynthesis"):
        matches = re.findall(re.escape(name) + r": PASS (\{[^\r\n]*\})", episode)
        require(len(matches) == 1, "Missing or duplicate actual episode stage: " + name)
        stages[name] = json.loads(matches[0])
    require(stages["resume_real_episode"] == {
        "new_synthesis_calls": 36, "avoided_calls": 12, "frames": 5715840, "seconds": 238.16},
        "Actual resume geometry changed")
    require(stages["independent_restore_without_resynthesis"] == {
        "new_synthesis_calls": 0, "files": 533, "bytes": 972133945}, "Actual restore changed")
    decoded_geometry = [json.loads(v) for v in re.findall(
        r"^MP3 decoded geometry: (\{[^\r\n]*\})", episode, re.M)]
    require(len(decoded_geometry) == 6 and all(v["exact"] and v["frame_delta"] == 0
                                            for v in decoded_geometry), "Decoded MP3 geometry changed")
    final = [v for v in decoded_geometry if v["stage"] == "restore"]
    require(len(final) == 1 and final[0]["master_frames"] == 5721021, "Final actual PCM changed")

    native_text = clean_log(logs["d04-source-native-windows-147898583692.log.gz"])
    decoder = json.JSONDecoder()
    native = []
    for match in re.finditer(r"^\{", native_text, re.M):
        try:
            value, _ = decoder.raw_decode(native_text[match.start():])
        except ValueError:
            continue
        if isinstance(value, dict) and (value.get("actual_native_keys") or value.get("native_controls")
                                       or "playback_device_acceptance" in value):
            native.append(value)
    require(len(native) == 5 and all(v["status"] == "PASS" for v in native), "Missing native receipts")
    recording = next(v for v in native if v.get("actual_native_keys"))
    require(recording["actual_ffmpeg_synthetic_capture"] and recording["actual_pause_resume"],
            "Missing real synthetic capture scope")
    require(all(recording[key] == "NOT_RUN" for key in (
        "physical_monitoring", "physical_microphone", "nvda", "audio_listening")),
        "Physical/human scope must remain explicitly unexecuted")

    metadata = json.loads((HERE / "primary/pr3734-metadata.json").read_text())
    require(metadata["pr"]["head_sha"] == TESTED and metadata["pr"]["merge_commit_sha"] == RECEIVER
            and metadata["pr"]["merged"], "PR identity mismatch")
    require(len(metadata["jobs"]["jobs"]) == 2 and all(
        j["conclusion"] == "success" and j["run_id"] == 48406877667
        for j in metadata["jobs"]["jobs"]), "Original jobs not complete and successful")
    postimages = []
    for path in metadata["files"]["filenames"]:
        tested, received = identity(TESTED, path), identity(RECEIVER, path)
        require(tested == received, "Tested/merged postimage changed: " + path)
        postimages.append({"path": path, "tested_blob": tested, "receiver_blob": received})
    require(len(postimages) == 9, "Unexpected PR scope")

    paths = ("carr-library/src", "carr-library/packaging")
    elected, receiver = tree(ELECTED, *paths), tree(RECEIVER, *paths)
    changed = [{"path": p, "elected": elected.get(p), "receiver": receiver.get(p)}
               for p in sorted(elected.keys() | receiver.keys()) if elected.get(p) != receiver.get(p)]
    require(len(changed) == 31, "Unexpected source/packaging delta")
    audio = [{"path": p, "elected": elected.get(p), "receiver": receiver.get(p),
              "unchanged": elected.get(p) == receiver.get(p)}
             for p in sorted(elected.keys() | receiver.keys()) if p.startswith(PREFIX + "audio/")]
    require(len(audio) == 80 and sum(v["unchanged"] for v in audio) == 76,
            "Unexpected complete audio-tree identity")
    require({v["path"] for v in audio if not v["unchanged"]} == {
        PREFIX + "audio/" + p for p in ("book_plan.py", "book_store.py", "models.py", "kx47_omnivoice.py")},
        "Unreviewed audio delta")
    dependency_paths = [PREFIX + p for p in (
        "reader/book_source.py", "reader/ebook_contents.py", "reader/legacy_reading.py",
        "reader/narration_text.py", "backup_files.py", "ingest/writer_guard.py",
        "audio/models.py", "audio/book_batch.py", "audio/jobs.py", "ui/audio_studio.py",
        "ui/operation_progress.py", "ui/recording_dialog.py")]
    dependencies = []
    for path in dependency_paths:
        a, b = identity(TESTED, path), identity(RECEIVER, path)
        require(a == b, "Intervening qualified book/modal dependency changed: " + path)
        dependencies.append({"path": path, "tested_and_receiver_blob": a})
    studio_path = PREFIX + "ui/audio_studio.py"
    studio = []
    for revision in (ELECTED, RECEIVER):
        source = git("show", f"{revision}:{studio_path}").decode()
        node = next(n for n in ast.parse(source).body if isinstance(n, ast.ClassDef)
                    and n.name == "StudioController")
        segment = ast.get_source_segment(source, node).encode()
        studio.append(hashlib.sha256(segment).hexdigest())
    require(studio[0] == studio[1], "Manual StudioController changed")
    production = [identity(rev, PREFIX + "audio/production.py") for rev in (EPISODE, ELECTED, RECEIVER)]
    require(len(set(production)) == 1, "Actual episode renderer is not exact on receiver")
    recording_postimages = []
    for path in (".github/workflows/res04-recording-preview-source.yml",
                 PREFIX + "ui/recording_dialog.py", "carr-library/tests/ui/test_recording_dialog.py"):
        a, b = identity(RECORDING, path), identity(RECORDING_MERGE, path)
        require(a == b, "Recording preview tested/merged postimage changed: " + path)
        recording_postimages.append({"path": path, "tested_and_merged_blob": a})
    later_runtime = [p for p in git("diff", "--name-only", RECEIVER, RECORDING_MERGE, "--", *paths)
                     .decode().splitlines()]
    require(set(later_runtime) == {PREFIX + p for p in (
        "ui/recording_dialog.py", "assistant/translation_state.py")},
        "Unreviewed source delta after bound a0d170d receiver")

    result = {
        "schema": "resonance-plan2-scoped-carry-verification/1", "status": "PASS",
        "claim": "Retained evidence integrity and explicitly reviewed source carry, not new full-candidate execution",
        "elected_candidate": ELECTED, "receiver": RECEIVER, "pr3734_tested_head": TESTED,
        "source_tree": identity(RECEIVER, "carr-library/src"),
        "primary_manifest": manifest, "strict_jobs": jobs,
        "actual_episode_stages": stages, "actual_episode_mp3_geometry": decoded_geometry,
        "d04_original_native_scope": native,
        "pr3734_tested_to_merge_postimages": postimages,
        "pr3734_runtime_dependencies": dependencies,
        "complete_source_packaging_delta": changed,
        "complete_audio_tree_comparison": audio,
        "StudioController_exact_segment_sha256": studio[0],
        "actual_episode_production_blob": production[0],
        "recording_preview_fix": {"tested_head": RECORDING, "merge_sha": RECORDING_MERGE,
                                  "postimages": recording_postimages,
                                  "a0d170d_to_merge_runtime_delta": later_runtime,
                                  "scope": "Exact source callbacks and media handoff only; no physical CEU"},
        "not_claimed": ["Physical microphone/output/monitoring", "Full human keyboard/NVDA/listening workflow",
                        "New actual episode on a0d170d", "Artifact ZIP re-download in this review",
                        "Whole original Plan2 DONE", "New common-candidate election", "Final build/install"]}
    (HERE / "verification.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "PASS", "retained_primary_logs": len(logs), "pr3734_exact_postimages": 9,
                      "audio_files": 80, "unchanged_audio_files": 76, "source_packaging_deltas": 31,
                      "receiver": RECEIVER, "report": str(HERE / "verification.json")}))


if __name__ == "__main__":
    main()
