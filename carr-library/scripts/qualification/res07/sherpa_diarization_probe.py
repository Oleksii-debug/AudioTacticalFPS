"""Diagnostic-only offline Sherpa segmentation + CAM++ clustering on the pinned AMI failure fixture."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import time

import native_diarization_probe as native
from score_speaker_repeatability import score_repeatability

VERSION = "1.13.6"
SHERPA_REV = "1cb484af5e69d3c7803c1eb0b3b5ab8041e0e911"
RUNTIME_NAME = "sherpa-onnx-v1.13.6-win-x64-shared-MD-Release-no-tts.tar.bz2"
SEG_NAME = "sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"
EMBED_NAME = "3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx"
RELEASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
ASSETS = (
    (RUNTIME_NAME, RELEASE + "v1.13.6/" + RUNTIME_NAME, 18748740,
     "071d6641efd737a1f60de48c9c4cd596f78d5b0980815e8ad3798c95785d2b26"),
    (SEG_NAME, RELEASE + "speaker-segmentation-models/" + SEG_NAME, 6958444,
     "24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488"),
    (EMBED_NAME, RELEASE + "speaker-recongition-models/" + EMBED_NAME, 28281139,
     "e6af4d4c444f3dab01d991bb9b7d5af98eb979e329f6c8880a19d5553561ed25"),
)
FIXTURES = ("first-half", "full-recording")
# Predeclared ablation; no reference speaker count in any mode.
PROFILES = {"baseline": ("0.3", "0.5"), "short-on": ("0.1", "0.5"),
            "short-both-1": ("0.1", "0.1"), "short-both-2": ("0.1", "0.1")}
LICENSE_SOURCES = {
    "runtime": "https://github.com/k2-fsa/sherpa-onnx/blob/" + SHERPA_REV + "/LICENSE",
    "segmentation": "https://huggingface.co/pyannote/segmentation-3.0/blob/main/LICENSE",
    "segmentation_archive_digest_reference": "https://huggingface.co/onemira/pyannote-segmentation-3.0-onnx",
    "embedding": "https://www.modelscope.cn/models/damo/speech_campplus_sv_zh-cn_16k-common",
    "embedding_project": "https://github.com/modelscope/3D-Speaker/blob/065629c313eaf1a01c65c640c46d77e61e9607b4/LICENSE",
}
MAX_EXPANDED = 256 * 1024**2
LINE = re.compile(r"(\d{1,3}\.\d{3}) -- (\d{1,3}\.\d{3}) speaker_(\d{2,3})")

def extract_pinned_tar(archive, target):
    """Ordinary paths only, no tar extraction API, no symlink or hardlink."""
    rows = []
    nodes, seen, total = {}, set(), 0
    with tarfile.open(archive, "r:bz2") as source:
        for index, row in enumerate(source):
            if index >= native.MAX_INVENTORY:
                raise ValueError("Too many archive entries.")
            name = row.name.removeprefix("./")
            if name in ("", ".") and row.isdir():
                continue
            path = native._relative(name.rstrip("/") if row.isdir() else name)
            if not (row.isdir() or row.isreg()) or row.issparse():
                raise ValueError("Nonordinary archive entry.")
            if str(path).casefold() in seen:
                raise ValueError("Duplicate archive entry.")
            seen.add(str(path).casefold())
            for i in range(1, len(path.parts) + 1):
                prefix = "/".join(path.parts[:i])
                key = prefix.casefold()
                node = (prefix, i < len(path.parts) or row.isdir())
                if key in nodes and nodes[key] != node:
                    raise ValueError("Conflicting archive path.")
                nodes[key] = node
            if row.size < 0 or row.isdir() and row.size:
                raise ValueError("Invalid archive length.")
            total += row.size
            if total > MAX_EXPANDED:
                raise ValueError("Expanded archive exceeds its allowance.")
            rows.append((row, path))
        target.mkdir()
        for row, path in rows:
            dest = target / path
            if row.isdir():
                dest.mkdir(parents=True, exist_ok=True)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            count = 0
            with source.extractfile(row) as incoming, dest.open("xb") as outgoing:
                while True:
                    block = incoming.read(1024**2)
                    if not block:
                        break
                    count += len(block)
                    if count > row.size:
                        raise ValueError("Expanded archive member exceeds its bound.")
                    outgoing.write(block)
            if count != row.size:
                raise ValueError("Truncated archive member.")

def unique_named(root, name):
    hits = list(root.rglob(name))
    if len(hits) != 1:
        raise ValueError("Expected exactly one " + name)
    native._ordinary(hits[0])
    return hits[0]

def cli_to_rttm(data, recording_id, duration_ms):
    if type(data) is not bytes or not 0 < len(data) <= native.MAX_RTTM:
        raise ValueError("Invalid bounded native output.")
    rows = data.decode("utf-8", errors="strict").splitlines()
    if rows.count("Started") != 1:
        raise ValueError("Expected a single native inference marker.")
    prior, result = (-1, -1), []
    for line in rows[rows.index("Started") + 1:]:
        if not line:
            continue
        m = LINE.fullmatch(line)
        if not m:
            raise ValueError("Unexpected native diarization output.")
        start, end = [int(x.replace(".", "")) for x in m.groups()[:2]]
        speaker = int(m.group(3))
        if not 0 <= start < end <= duration_ms or (start, speaker) < prior:
            raise ValueError("Invalid native interval or ordering.")
        prior = (start, speaker)
        result.append(f"SPEAKER {recording_id} 1 {native._timestamp(start)} "
                      f"{native._timestamp(end-start)} <NA> <NA> speaker_{speaker:02d} <NA> <NA>\n")
    if not result:
        raise ValueError("No native speaker intervals.")
    return "".join(result).encode("ascii")

def prepare(work, evidence, source_commit):
    if sys.platform != "win32":
        raise ValueError("Use the pinned Windows diagnostic runner.")
    work.mkdir()
    evidence.mkdir()
    pack = work / "pack"
    pack.mkdir()
    for name, url, size, digest in ASSETS:
        target = pack / name if name == EMBED_NAME else work / name
        native._download(url, target, size=size, sha256=digest)
    extract_pinned_tar(work / RUNTIME_NAME, pack / "runtime")
    extract_pinned_tar(work / SEG_NAME, pack / "segmentation")
    executable = unique_named(pack / "runtime", "sherpa-onnx-offline-speaker-diarization.exe")
    segment = unique_named(pack / "segmentation", "model.onnx")
    seg_license = unique_named(pack / "segmentation", "LICENSE")
    license_text = seg_license.read_text(encoding="utf-8")
    if "MIT License" not in license_text or "CNRS" not in license_text:
        raise ValueError("Missing reviewed segmentation license.")
    for name, url, size, digest, blob in native.ASSETS:
        if name.startswith("fixture/") or name in (
            "licenses/fixture-origin.md", "licenses/CC-BY-4.0.txt", "licenses/reference-Apache-2.0.txt"):
            native._download(url, pack / name, size=size, sha256=digest, git_blob=blob)
    native._download("https://raw.githubusercontent.com/k2-fsa/sherpa-onnx/" + SHERPA_REV + "/LICENSE",
                     pack / "licenses/sherpa-Apache-2.0.txt", git_blob="d645695673349e3947e8e5ae42332d0ac3164cd7")
    native._download("https://raw.githubusercontent.com/modelscope/3D-Speaker/065629c313eaf1a01c65c640c46d77e61e9607b4/LICENSE",
                     pack / "licenses/3dspeaker-Apache-2.0.txt", git_blob="261eeb9e9f8b2b4b0d119366dda99c6fd7d35c64")
    shutil.copyfile(seg_license, pack / "licenses/segmentation-MIT.txt")
    receipts = {name: native.derive_fixture(pack, fixture_name=name) for name in FIXTURES}
    for name in FIXTURES:
        fixture = native.fixture_for(name)
        out = evidence / name
        out.mkdir()
        for key in ("pcm", "reference"):
            shutil.copyfile(pack / fixture[key], out / Path(fixture[key]).name)
        attribution = native.attribution_for(name).split("Model: NVIDIA")[0] + (
            "Diagnostic alternative: sherpa-onnx v1.13.6 Apache-2.0; pyannote segmentation 3.0 MIT, "
            "CAM++ from 3D-Speaker Apache-2.0. Exact upstream assets and license sources in manifest.json. "
            "No model or runtime redistribution, no full acceptance.\n")
        native._publish(out / "ATTRIBUTION.txt", attribution.encode("utf-8"))
    for path in (pack / "licenses").iterdir():
        shutil.copyfile(path, evidence / path.name)
    meta = {"source_commit": source_commit, "assets": ASSETS, "license_sources": LICENSE_SOURCES,
            "fixture_receipts": receipts, "executable": executable.relative_to(pack).as_posix(),
            "segment": segment.relative_to(pack).as_posix(), "inventory": native.inventory(pack)}
    native._json(work / "manifest.json", meta)
    shutil.copyfile(work / "manifest.json", evidence / "manifest.json")
    return {"manifest_sha256": native._digest(work / "manifest.json"), "executable": str(executable)}

def qualify(work, evidence, source_commit, manifest_sha256, firewall_rule):
    report = {"status": "FAIL", "source_commit": source_commit, "inference": "NOT_RUN",
              "quality_acceptance": "NOT_CLAIMED", "independent_meeting": "NOT_RUN",
              "ukrainian_quality": "NOT_RUN", "product_integration": "NOT_RUN",
              "distribution": "NOT_CERTIFIED", "runs": [], "repeatability": {}}
    try:
        if native._digest(work / "manifest.json") != manifest_sha256:
            raise ValueError("Prepared manifest changed.")
        meta = json.loads((work / "manifest.json").read_text(encoding="utf-8"))
        pack = work / "pack"
        if meta["source_commit"] != source_commit or native.inventory(pack) != meta["inventory"]:
            raise ValueError("Prepared pack changed.")
        exe = pack / native._relative(meta["executable"])
        segment = pack / native._relative(meta["segment"])
        embedding = pack / EMBED_NAME
        dll_dirs = sorted({str(p.parent) for p in (pack / "runtime").rglob("*.dll")})
        env = {k: v for k, v in os.environ.items() if k.upper() in (
            "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "NUMBER_OF_PROCESSORS")}
        env.update(PATH=os.pathsep.join([str(exe.parent), *dll_dirs]), HF_HUB_OFFLINE="1",
                   HF_HUB_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1",
                   OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", OPENBLAS_NUM_THREADS="2")
        report["firewall_before"] = native.observe_firewall(firewall_rule, exe)
        for name in FIXTURES:
            fixture = native.fixture_for(name)
            media = pack / fixture["pcm"]
            for mode, (min_on, min_off) in PROFILES.items():
                out = evidence / name / mode
                out.mkdir()
                run_dir = work / ("run-" + name + "-" + mode)
                run_dir.mkdir()
                args = [str(exe), "--segmentation.pyannote-model=" + str(segment),
                        "--segmentation.num-threads=2", "--segmentation.provider=cpu",
                        "--embedding.model=" + str(embedding), "--embedding.num-threads=2",
                        "--embedding.provider=cpu",
                        "--clustering.num-clusters=-1",
                        "--clustering.cluster-threshold=0.5",
                        "--min-duration-on=" + min_on, "--min-duration-off=" + min_off,
                        str(media)]
                try:
                    result = native.run_process(args, cwd=run_dir, env=env, owned_tree=True,
                        allow_failure=True, budget=native.AudioBudget(timeout=300,
                        max_log_bytes=native.MAX_RTTM, max_output_bytes=1024**2,
                        max_staging_files=16), watch=(run_dir,))
                except native.AudioCleanupPending as error:
                    native.wait_for_cleanup(error)
                    raise
                native._publish(out / "native-stdout.txt", result.stdout)
                native._publish(out / "native-stderr.txt", result.stderr)
                if result.returncode:
                    raise RuntimeError("Native Sherpa process failed: " + str(result.returncode))
                rttm = cli_to_rttm(result.stdout, fixture["recording_id"], fixture["duration_ms"])
                score = native.admit_output(pack, out, rttm, fixture_name=name)
                report["runs"].append({"fixture": name, "mode": mode, "seconds": result.elapsed,
                    "min_duration_on": min_on, "min_duration_off": min_off, "num_clusters": -1,
                    "metrics": score["metrics"], "media_sha256": score["media_sha256"],
                    "reference_sha256": score["reference_sha256"],
                    "hypothesis_sha256": score["hypothesis_sha256"]})
            a = evidence / name / "short-both-1/hypothesis.observation.json"
            b = evidence / name / "short-both-2/hypothesis.observation.json"
            repeat = score_repeatability(media, a, b, expected_media_sha256=native._digest(media),
                expected_first_sha256=native._digest(a), expected_second_sha256=native._digest(b))
            native._json(evidence / name / "repeatability.json", repeat)
            report["repeatability"][name] = repeat["comparison"]
        if native.inventory(pack) != meta["inventory"] or native._digest(work / "manifest.json") != manifest_sha256:
            raise ValueError("Prepared pack changed during inference.")
        report["firewall_after"] = native.observe_firewall(firewall_rule, exe)
        report["os_primary_executable_isolation"] = bool(report["firewall_before"].get("enforced")
                                                    and report["firewall_after"].get("enforced"))
        report.update(status="EXECUTION_PASS", inference="NATIVE_PIPELINE_RETURNED")
    except BaseException as error:
        report.update(error_type=type(error).__name__, error=str(error)[:512])
        raise
    finally:
        native._json(evidence / "report.json", report)
        print(json.dumps(report, ensure_ascii=True, indent=2))

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=("prepare", "qualify"))
    p.add_argument("--work-dir", required=True, type=lambda s: Path(s).absolute())
    p.add_argument("--evidence-dir", required=True, type=lambda s: Path(s).absolute())
    p.add_argument("--source-commit", required=True)
    p.add_argument("--manifest-sha256")
    p.add_argument("--firewall-rule")
    a = p.parse_args()
    if a.phase == "prepare":
        print(json.dumps(prepare(a.work_dir, a.evidence_dir, a.source_commit)))
    else:
        qualify(a.work_dir, a.evidence_dir, a.source_commit, a.manifest_sha256, a.firewall_rule)
