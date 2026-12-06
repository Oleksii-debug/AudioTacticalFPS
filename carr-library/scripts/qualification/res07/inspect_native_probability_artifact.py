"""Materialize one selected original artifact; never run a model or change inputs."""
from __future__ import annotations

import ast
import base64
from decimal import Decimal
import hashlib
import importlib.util
import io
from itertools import permutations
import json
import math
import os
from pathlib import Path, PurePosixPath
import stat
import struct
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPO = "Oleksii-debug/AudioTacticalFPS"
BRANCH = "res07/fourth-speaker-probabilities-20261206-5df"
NATIVE_SOURCE = "b74bf9ddd8136920d493bdaa60acea15bca4a0e3"
RUN, JOB, ARTIFACT, WORKFLOW = 47598927722, 145922398094, 15965229797, 439034466
ZIP_BYTES = 1621245
ZIP_SHA256 = "822a58e47be4c6af729c968cbaee248db4abebedd859be04616be72a138f2f36"
SOURCE_SHA256 = "01e59477f3686f74ec2bcf129ffe3d532029d85cb1b8c7b02f004d3261728552"
SCORER_BLOB = "d0dae5054ac1b9954c36b6cf5ccd2e764d6f29aa"
SCORE_BLOBS = {"first-default":"869bb37e6092a6bc18492db9786b4ac1ba23c21f","first-model-card":"1c2098cd33397f94a255167a2c86ed13408c102b"}
ROOT = Path(__file__).resolve().parents[4]
OLD = ROOT / "carr-library/docs/acceptance/res07-model-card-geometry-20261206/actual-47594212053"
RECORD_PREFIX = "RES07_PROBABILITY_RECORD "
_printed_bytes = 0


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key.")
        result[key] = value
    return result


def decode(raw):
    def invalid(_):
        raise ValueError("Nonfinite JSON value.")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def record(kind, **fields):
    global _printed_bytes
    encoded = json.dumps(dict(kind=kind, **fields), sort_keys=True,
                         separators=(",", ":"), allow_nan=False)
    require(len(encoded.encode()) <= 32768, "One inspection log record is too large.")
    _printed_bytes += len(encoded.encode())
    require(_printed_bytes <= 512 * 1024, "Inspection log exceeds its fixed bound.")
    print(RECORD_PREFIX + encoded, flush=True)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(url, token=None):
    target = urllib.parse.urlsplit(url)
    require(target.scheme == "https" and target.hostname and not target.username
            and not target.password and not target.fragment, "Invalid HTTPS target.")
    headers = {"User-Agent": "res07-original-artifact-inspection",
               "Accept": "application/vnd.github+json"}
    if token is not None:
        require(target.hostname == "api.github.com"
                and target.path.startswith("/repos/" + REPO + "/"),
                "GitHub token is restricted to this repository API.")
        headers.update(Authorization="Bearer " + token, **{"X-GitHub-Api-Version": "2022-11-28"})
    return urllib.request.build_opener(NoRedirect()).open(
        urllib.request.Request(url, headers=headers), timeout=30)


def api(path, token):
    try:
        with request("https://api.github.com/repos/" + REPO + path, token) as response:
            raw = response.read(65537)
        require(len(raw) <= 65536, "API identity response is too large.")
        return decode(raw)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"GitHub identity API returned HTTP {error.code}.") from None
    except urllib.error.URLError:
        raise RuntimeError("GitHub identity API transport failed.") from None


def materialize(token):
    # The first request alone carries the token. Every redirect uses a newly
    # constructed request without any Authorization header, including later hops.
    url = f"https://api.github.com/repos/{REPO}/actions/artifacts/{ARTIFACT}/zip"
    auth = token
    for _ in range(4):
        try:
            with request(url, auth) as response:
                raw = response.read(ZIP_BYTES + 1)
            require(len(raw) == ZIP_BYTES and digest(raw) == ZIP_SHA256,
                    "Original artifact bytes or SHA256 differ.")
            return raw
        except urllib.error.HTTPError as error:
            if error.code not in (301, 302, 303, 307, 308):
                raise RuntimeError(f"Artifact transfer returned HTTP {error.code}.") from None
            location = error.headers.get("Location")
            error.close()
            require(isinstance(location, str), "Artifact redirect has no target.")
            url = urllib.parse.urljoin(url, location)
            auth = None
        except urllib.error.URLError:
            raise RuntimeError("Artifact transfer failed.") from None
    raise RuntimeError("Artifact redirect limit exceeded.")


def admitted_archive(raw):
    archive = zipfile.ZipFile(io.BytesIO(raw))
    members = archive.infolist()
    require(0 < len(members) <= 128 and len({m.filename for m in members}) == len(members),
            "Original ZIP member count or uniqueness differs.")
    require(sum(m.file_size for m in members) <= 8 * 1024 * 1024,
            "Original ZIP expands beyond its fixed bound.")
    for member in members:
        name, path = member.filename, PurePosixPath(member.filename)
        require(name and not path.is_absolute() and ".." not in path.parts
                and "." not in path.parts and "\\" not in name and ":" not in name
                and all(ord(c) >= 32 for c in name)
                and name == str(path) + ("/" if member.is_dir() else ""),
                "Unsafe or noncanonical original ZIP member.")
        require(not stat.S_ISLNK(member.external_attr >> 16)
                and not (member.flag_bits & 1)
                and member.file_size <= 2 * 1024 * 1024
                and member.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                "Unsupported or oversized original ZIP member.")
    require(archive.testzip() is None, "Original ZIP CRC failure.")
    return archive


def load_replay():
    path = ROOT / "carr-library/scripts/qualification/res07/native_probability_probe.py"
    require(digest(path.read_bytes()) == SOURCE_SHA256, "Pinned b74 replay source changed.")
    spec = importlib.util.spec_from_file_location("pinned_probability_replay", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # Only its pure replay and RTTM renderer are called; no prepare/capture/native
    # load function is invoked and no external dependency is imported.
    helper = OLD / "verify_geometry_rttm.py"
    raw = helper.read_bytes()
    require(git_blob(raw) == SCORER_BLOB, "Retained arithmetic helper changed.")
    names = {"rttm_intervals", "active", "crosscheck"}
    nodes = [node for node in ast.parse(raw).body
             if isinstance(node, ast.FunctionDef) and node.name in names]
    require({node.name for node in nodes} == names, "Retained arithmetic functions missing.")
    namespace = {"Decimal": Decimal, "permutations": permutations, "math": math}
    # Reuse the exact three already-qualified function bodies, without running
    # the helper's top-level four-case command or its historical artifact read.
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(helper), "exec"), namespace)
    return module, namespace


def inspect_case(archive, replay, arithmetic, row):
    name, profile = row["name"], row["profile"]
    read = lambda leaf: archive.read(name + "/" + leaf)
    report = decode(read("report.json"))
    metadata = decode(read("frame-probabilities.json"))
    segments = decode(read("native-segments.json"))
    raw, hypothesis, reference = (read(leaf) for leaf in
        ("frame-probabilities.f32le", "hypothesis.rttm", "reference.rttm"))
    require(report.get("source_commit") == metadata.get("source_commit") == NATIVE_SOURCE
            and report.get("status") == "PASS" and report.get("child_exit_code") == 0
            and report.get("inference") == "NATIVE_PROBABILITIES_OBSERVED"
            and report.get("cli_equivalence") == "BYTE_EXACT"
            and report.get("native_default_replay") == "MATCH"
            and report.get("os_network_isolation") is True
            and report.get("quality_gate") == "NOT_DEFINED"
            and report.get("acceptance") == "NOT_CERTIFIED",
            "Original native report does not establish the recorded observation.")
    require(metadata.get("profile") == report.get("profile") == profile
            and metadata.get("source_derived_geometry") == replay.GEOMETRIES[profile]
            and metadata.get("upstream_commit") == "abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8"
            and metadata.get("dll_sha256") == replay.DLL_SHA256
            and metadata.get("pcm_sha256") == replay.PCM_SHA256
            and metadata.get("reference_sha256") == replay.REFERENCE_SHA256
            and metadata.get("sample_count") == 480000
            and metadata.get("sample_rate_hz") == 16000 and metadata.get("push_count") == 1
            and metadata.get("layout") == "frame-major"
            and metadata.get("dtype") == "little-endian float32",
            "Original probability provenance or layout differs.")
    require(metadata.get("manifest_sha256") == report.get("manifest_sha256")
            == row["manifest_sha256"] == digest(read("pack-manifest.json"))
            and digest(read("public-input.wav")) == replay.PCM_SHA256
            and digest(reference) == replay.REFERENCE_SHA256
            and metadata.get("raw_sha256") == report.get("raw_sha256") == digest(raw)
            and metadata.get("raw_bytes") == report.get("raw_bytes") == len(raw),
            "Original input, manifest or raw matrix hashes differ.")
    control = OLD / "original-readback" / replay.CLI_CONTROLS[profile][0]
    control_bytes = (control / "hypothesis.rttm").read_bytes()
    require(digest(control_bytes) == replay.CLI_CONTROLS[profile][1]
            and hypothesis == read("cli-control.rttm") == control_bytes
            and reference == (control / "reference.rttm").read_bytes(),
            "Original CLI or reference bytes differ.")
    recording = reference.decode("ascii").split()[1]
    require(replay.render_rttm(segments, recording) == hypothesis,
            "Native segments do not render to the exact original CLI bytes.")
    stages = replay.segmentation_stages(metadata, raw, segments)
    require(stages == decode(read("segmentation-stages.json")),
            "Retained default replay differs from independently replayed raw values.")
    score_raw = (control / "score.json").read_bytes()
    require(git_blob(score_raw) == SCORE_BLOBS[name], "Retained score changed.")
    published = decode(score_raw)["metrics"]["der"]["result"]
    metrics = arithmetic["crosscheck"](arithmetic["rttm_intervals"](reference),
        arithmetic["rttm_intervals"](hypothesis), published)
    # Retain the complete observed matrix for later fixed-protocol analysis
    # without another artifact transfer or any further model execution.
    chunk_size = 12288
    total_chunks = (len(raw) + chunk_size - 1) // chunk_size
    for index, offset in enumerate(range(0, len(raw), chunk_size)):
        chunk = raw[offset:offset + chunk_size]
        record("original_raw_matrix_chunk", case=name, chunk_index=index,
               offset_bytes=offset, total_chunks=total_chunks, total_bytes=len(raw),
               raw_sha256=digest(raw), raw_git_blob=git_blob(raw),
               chunk_bytes=len(chunk), chunk_sha256=digest(chunk), chunk_git_blob=git_blob(chunk),
               raw_f32le_base64=base64.b64encode(chunk).decode("ascii"))
    record("case_identity", case=name, original_report=report,
           original_frame_metadata=metadata,
           original_invocation=decode(read("native-invocation.json")),
           hypothesis_sha256=digest(hypothesis), reference_sha256=digest(reference))
    record("case_segments_and_score", case=name, native_segments=segments,
           hypothesis_rttm=hypothesis.decode("ascii"), reference_rttm=reference.decode("ascii"),
           recomputed_from_unchanged_raw_rttm=metrics)
    for channel in stages["channels"]:
        record("channel_stages", case=name, **channel)
    dt = metadata["observed_seconds_per_frame"]
    for start_ms, end_ms in replay.FEO072_WINDOWS_MS:
        frames = [f for f in range(metadata["frame_count"])
                  if f * dt < end_ms / 1000 and (f + 1) * dt > start_ms / 1000]
        selected = b"".join(raw[f * 32:(f + 1) * 32] for f in frames)
        record("original_window_matrix", case=name, reference_window_ms=[start_ms, end_ms],
               frame_indices=frames, observed_seconds_per_frame=dt,
               frame_starts_seconds=[f * dt for f in frames],
               frame_ends_seconds=[(f + 1) * dt for f in frames],
               values_frame_major=[list(struct.unpack_from("<8f", raw, f * 32)) for f in frames],
               bytes=len(selected), sha256=digest(selected),
               raw_f32le_base64=base64.b64encode(selected).decode("ascii"),
               speaker_identity_inferred=False)
    return dict(case=name, frame_count=metadata["frame_count"],
                frame_probs_start=metadata["frame_probs_start"],
                channels=metadata["observed_num_speakers"],
                seconds_per_frame=dt, raw_bytes=len(raw), raw_sha256=digest(raw),
                cli_equivalence="BYTE_EXACT", native_default_replay="MATCH",
                metrics=metrics, quality_gate="NOT_DEFINED", acceptance="NOT_CERTIFIED")


def main():
    require(sys.flags.optimize == 0, "Retained arithmetic assertions must remain enabled.")
    require(os.environ.get("GITHUB_REPOSITORY") == REPO
            and os.environ.get("GITHUB_REF") == "refs/heads/" + BRANCH
            and os.environ.get("GITHUB_EVENT_NAME") == "push"
            and os.environ.get("GITHUB_RUN_ATTEMPT") == "1",
            "Require the single reviewed inspection push, first attempt.")
    out = Path(os.environ["RUNNER_TEMP"]) / "res07-probability-materialization"
    derived = out / "derived"
    derived.mkdir(parents=True, exist_ok=False)
    token = os.environ.pop("RES07_INSPECTION_TOKEN")
    require(bool(token), "Missing repository read token.")
    run = api(f"/actions/runs/{RUN}", token)
    jobs = api(f"/actions/runs/{RUN}/attempts/1/jobs?per_page=100", token)
    artifact = api(f"/actions/artifacts/{ARTIFACT}", token)
    require(run.get("id") == RUN and run.get("head_sha") == NATIVE_SOURCE
            and run.get("run_attempt") == 1 and run.get("workflow_id") == WORKFLOW
            and run.get("event") == "push" and run.get("head_branch") == BRANCH
            and run.get("status") == "completed" and run.get("conclusion") == "success",
            "Original native run identity or completion differs.")
    require(jobs.get("total_count") == 1 and len(jobs.get("jobs", [])) == 1
            and jobs["jobs"][0].get("id") == JOB
            and jobs["jobs"][0].get("status") == "completed"
            and jobs["jobs"][0].get("conclusion") == "success",
            "Original native job identity or completion differs.")
    require(artifact.get("id") == ARTIFACT
            and artifact.get("name") == "res07-native-probabilities-" + NATIVE_SOURCE
            and artifact.get("size_in_bytes") == ZIP_BYTES
            and artifact.get("digest") == "sha256:" + ZIP_SHA256
            and artifact.get("expired") is False
            and artifact.get("workflow_run", {}).get("id") == RUN
            and artifact.get("workflow_run", {}).get("head_sha") == NATIVE_SOURCE,
            "Selected original artifact identity differs.")
    raw = materialize(token)
    del token
    (out / "original-evidence.zip").write_bytes(raw)
    replay, arithmetic = load_replay()
    with admitted_archive(raw) as archive:
        members = [dict(path=i.filename, bytes=i.file_size,
                        sha256=digest(archive.read(i.filename)))
                   for i in archive.infolist() if not i.is_dir()]
        plan_raw = archive.read("probability-plan.json")
        plan, comparison = decode(plan_raw), decode(archive.read("comparison.json"))
        require(plan.get("source_commit") == comparison.get("source_commit") == NATIVE_SOURCE
                and plan.get("native_case_count") == 2 and plan.get("fixture") == "first-half"
                and comparison.get("status") == "PASS"
                and comparison.get("manifest_sha256") == digest(plan_raw)
                and [(r["name"], r["profile"]) for r in plan["cases"]] == list(replay.CASES)
                and [r["name"] for r in comparison["cases"]] == [n for n, _ in replay.CASES],
                "Original two-case plan or comparison differs.")
        record("original_artifact", source_commit=NATIVE_SOURCE, run_id=RUN, attempt=1,
               job_id=JOB, artifact_id=ARTIFACT, bytes=len(raw), sha256=digest(raw),
               crc="PASS", unique_safe_members=len(archive.infolist()), file_members=len(members), members=members,
               original_plan=plan, original_comparison=comparison,
               provenance="One selected connector capture; one explicit remote materialization transfer.",
               selected_capture_file_id="file_0000000026c481f4bab38c5979411160",
               additional_native_execution="NOT_RUN")
        cases = [inspect_case(archive, replay, arithmetic, row) for row in plan["cases"]]
    result = dict(schema="res07-original-probability-materialization/1",
        status="ORIGINAL_BYTES_CLI_AND_DEFAULT_REPLAY_VERIFIED",
        inspection_source_commit=os.environ["GITHUB_SHA"], native_source_commit=NATIVE_SOURCE,
        original_run_id=RUN, original_attempt=1, original_job_id=JOB, original_artifact_id=ARTIFACT,
        original_zip_bytes=len(raw), original_zip_sha256=digest(raw), cases=cases,
        selected_connector_capture_requests=1, remote_materialization_transfers=1,
        additional_native_execution="NOT_RUN", additional_model_download="NOT_RUN",
        reference_or_threshold_changes=[], quality_gate="NOT_DEFINED", acceptance="NOT_CERTIFIED")
    for name, data in (("original-run.json", run), ("original-jobs.json", jobs),
                       ("original-artifact.json", artifact), ("member-index.json", members),
                       ("inspection-result.json", result)):
        (derived / name).write_text(json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n")
    record("inspection_result", **result)


if __name__ == "__main__":
    main()
