"""Bounded public Windows CPU Nemotron diarization qualification.

Preparation downloads only pinned official public assets. Inference uses one
local GGUF and one attributed AMI crop. No Community-1 fallback, user recording,
speaker identification, product registration, or general quality certification.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import stat
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import wave
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))
from carr_library.audio.capture_process import run_process, wait_for_cleanup
from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
from carr_library.file_publication import publish_file_no_replace
from rttm_observation import rttm_observation
from score_observation import read_bound
from score_pcm_observation import score_pcm
from verify_pcm_observation import verify_pcm_observation

UPSTREAM = "abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8"
MODEL_REVISION = "f667ed73aee57d40cc39428eb768b4fd87a0a29e"
LICENSE_REVISION = "b26b32b34ad2edcc29a7707abb68dcfb25a538c1"
REFERENCE_REVISION = "2509d8933721023fab4def2618aabd5c28eb82e9"
ARCHIVE_NAME = "nemo-speech-0.3.1-windows-x86_64-cpu.zip"
EXE = "runtime/" + ARCHIVE_NAME[:-4] + "/bin/nemo-speech.exe"
MODEL_FILE = "model/Nemotron-3-Diarization.q8_0.gguf"
PCM_FILE = "fixture/ami_en2002d_2162_5.wav"
REFERENCE_FILE = "fixture/ami_en2002d_2162_5.rttm"
RECORDING_ID = "ami_en2002d_2162_5"
DURATION_MS = 30000
MAX_FILE = 256 * 1024**2
MAX_INVENTORY = 1500
MAX_PACK = 512 * 1024**2
MAX_RTTM = 65536
SCHEMA = "res07-native-diarization-pack-v1"
RUNTIME = dict(repository="NVIDIA/NeMo-Speech.cpp", revision=UPSTREAM,
    release="v0.3.1", archive=ARCHIVE_NAME, archive_bytes=8704456,
    archive_sha256="18b422adc6866fcc0778c6505a5ea0bd5d4e10e4916cde6b8687b63ac25ae3c8",
    executable=EXE, license="Apache-2.0 plus bundled third-party notices",
    requirement="Windows x64; upstream x86-64-v3 / AVX2 prebuilt")
MODEL = dict(repository="nvidia/Nemotron-3-Diarization", revision=MODEL_REVISION,
    file=MODEL_FILE, bytes=107012128,
    sha256="08456d9e22cd9a323c0364d98375f3746d6e68507ebb705cd46438c534c7a3a1",
    license="OpenMDW-1.1", max_speakers=8)
FIXTURE = dict(repository="NVIDIA/NeMo-Speech.cpp", revision=UPSTREAM,
    original="test_files/diar/ami_en2002d_2132.wav",
    original_bytes=1920044, original_git_blob="40397e464c4f51d8c71f8859d056ad99fb1ba6ff",
    reference_git_blob="2c6230367a667712aa90e911b392d197d02872f0",
    reference_bytes=1472, original_duration_ms=60000, crop_ms=[30000, 60000],
    recording_id=RECORDING_ID, pcm=PCM_FILE, reference=REFERENCE_FILE,
    duration_ms=DURATION_MS, reference_speakers=3,
    original_reference_speakers=4, sample_rate_hz=16000, bits_per_sample=16,
    audio_license="CC-BY-4.0", reference_license="Apache-2.0",
    annotation_source="Published AMI manual-word-derived only_words RTTM; not reannotated here")
RAW = "https://raw.githubusercontent.com/NVIDIA/NeMo-Speech.cpp/" + UPSTREAM + "/"
ASSETS = (
    ("runtime.zip", "https://github.com/NVIDIA/NeMo-Speech.cpp/releases/download/v0.3.1/" + ARCHIVE_NAME,
        8704456, RUNTIME["archive_sha256"], None),
    (MODEL_FILE, "https://huggingface.co/nvidia/Nemotron-3-Diarization/resolve/" + MODEL_REVISION +
        "/Nemotron-3-Diarization.q8_0.gguf", MODEL["bytes"], MODEL["sha256"], None),
    ("fixture/source.wav", RAW + FIXTURE["original"], FIXTURE["original_bytes"], None,
        FIXTURE["original_git_blob"]),
    ("fixture/source.rttm", RAW + "test_files/diar/ami_en2002d_2132.rttm", 1472, None,
        FIXTURE["reference_git_blob"]),
    ("licenses/fixture-origin.md", RAW + "test_files/diar/README.md", 741, None,
        "55ce5ffd20000ae283f7bc708696bca6333dfc02"),
    ("licenses/OpenMDW-1.1.txt", "https://raw.githubusercontent.com/OpenMDW/OpenMDW/" +
        LICENSE_REVISION + "/1.1/LICENSE.OpenMDW-1.1", None, None,
        "ec297ac5456384786644013ec196da33b916be97"),
    ("licenses/CC-BY-4.0.txt", "https://raw.githubusercontent.com/OpenMDW/OpenMDW/" +
        LICENSE_REVISION + "/CC-BY-4.0.txt", None, None,
        "da6ab6cc8f333d7e89a99812866df8f24374d47c"),
    ("licenses/reference-Apache-2.0.txt", "https://raw.githubusercontent.com/BUTSpeechFIT/" +
        "AMI-diarization-setup/" + REFERENCE_REVISION + "/LICENSE", None, None,
        "261eeb9e9f8b2b4b0d119366dda99c6fd7d35c64"),
    ("licenses/model-card.md", "https://huggingface.co/nvidia/Nemotron-3-Diarization/resolve/" +
        MODEL_REVISION + "/README.md", None, None, None),
)
ATTRIBUTION = (
    "Public qualification input only. AMI Meeting Corpus, meeting EN2002d, Mix-Headset.\n"
    "Source: https://groups.inf.ed.ac.uk/ami/corpus/ ; audio: CC BY 4.0.\n"
    "NVIDIA's 60 s excerpt starts at meeting time 2132.5 s. This probe takes its\n"
    "30.0--60.0 s PCM frames, equivalent to original meeting 2162.5--2192.5 s.\n"
    "No synthesis, enhancement, resampling, or transcript editing is performed.\n"
    "The source contains three main speakers and a brief fourth; this exact crop\n"
    "has three reference speakers. Every overlapping reference interval is kept.\n"
    "Reference: BUTSpeechFIT/AMI-diarization-setup, only_words, Apache-2.0;\n"
    "derived from AMI manual word annotations. Only boundary clipping/time shift\n"
    "to the same PCM crop is applied. These labels were not re-reviewed here.\n"
    "F. Landini et al., Bayesian HMM clustering of x-vector sequences (VBx) in\n"
    "speaker diarization: theory, implementation and analysis on standard tasks.\n"
    "Model: NVIDIA Nemotron-3-Diarization, OpenMDW License Agreement 1.1.\n"
    "Runtime: NVIDIA NeMo-Speech.cpp v0.3.1, Apache-2.0 and bundled notices.\n"
    "This small English observation is not Ukrainian or general model quality evidence.\n"
)

SORTFORMER = dict(repository="nvidia/diar_streaming_sortformer_4spk-v2",
    revision="5240a64075176943f677d30fa2171c780229f341",
    file="model/diar_streaming_sortformer_4spk-v2.q8_0.gguf", bytes=147075776,
    sha256="0679cfeb1ce356d0dea9470b31274f4bfc7eb927497d82005483770666da998a",
    license="CC-BY-4.0", max_speakers=4)


def model_profile(variant):
    """Pinned public diagnostic only; default product-facing constants remain unchanged."""
    if variant == "nemotron":
        return MODEL, ASSETS, ATTRIBUTION
    if variant != "sortformer-v2":
        raise ValueError("Unknown reviewed public model variant.")
    base = "https://huggingface.co/" + SORTFORMER["repository"] + "/resolve/" + SORTFORMER["revision"] + "/"
    assets = tuple(
        (SORTFORMER["file"], base + PurePosixPath(SORTFORMER["file"]).name,
         SORTFORMER["bytes"], SORTFORMER["sha256"], None) if row[0] == MODEL_FILE
        else ("licenses/model-card.md", base + "README.md", None, None, None)
        if row[0] == "licenses/model-card.md" else row
        for row in ASSETS if row[0] != "licenses/OpenMDW-1.1.txt")
    attribution = ATTRIBUTION.replace(
        "Model: NVIDIA Nemotron-3-Diarization, OpenMDW License Agreement 1.1.",
        "Model: NVIDIA diar_streaming_sortformer_4spk-v2, CC BY 4.0.")
    return SORTFORMER, assets, attribution


def _ordinary(path, *, directory=False):
    path = Path(path)
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (not kind(info.st_mode) or path.resolve(strict=True) != path.absolute()
            or getattr(info, "st_file_attributes", 0) & 0x400
            or (not directory and info.st_nlink != 1)):
        raise ValueError("Expected an independent ordinary path.")
    return info


def _relative(value):
    if (type(value) is not str or not value or len(value) > 400
            or "\\" in value or ":" in value or "\x00" in value):
        raise ValueError("Invalid relative pack name.")
    parts = value.split("/")
    reserved = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    reserved.update(prefix + digit for prefix in ("COM", "LPT")
                    for digit in "123456789¹²³")
    if any(p in ("", ".", "..") or p.endswith((" ", ".")) or not p.isprintable()
           or any(c in p for c in '<>"|?*') or p.split(".", 1)[0].rstrip(" ").upper() in reserved for p in parts):
        raise ValueError("Invalid relative pack component.")
    return PurePosixPath(value)


def _digest(path, limit=MAX_FILE):
    _ordinary(path)
    return read_bound(path, limit, lambda: False)[0]


def _publish(path, data):
    path = Path(path)
    _ordinary(path.parent, directory=True)
    with tempfile.TemporaryDirectory(prefix=".publish-", dir=path.parent) as tmp:
        staged = Path(tmp) / "record"
        with staged.open("xb") as stream:
            if stream.write(data) != len(data):
                raise OSError("Incomplete staged record.")
            stream.flush()
            os.fsync(stream.fileno())
        publish_file_no_replace(staged, path)


def _json(path, value):
    _publish(path, (json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True,
                              indent=2) + "\n").encode("utf-8"))


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field.")
        result[key] = value
    return result


class _HttpsRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != "https":
            raise ValueError("Public asset redirect must remain HTTPS.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _verify_asset(path, *, size=None, sha256=None, git_blob=None):
    info = _ordinary(path)
    if size is not None and info.st_size != size:
        raise ValueError("Pinned public asset size differs.")
    digest, data = read_bound(path, MAX_FILE, lambda: False,
                             retain=git_blob is not None, prefix_bytes=80)
    if sha256 is not None and digest != sha256:
        raise ValueError("Pinned public asset SHA-256 differs.")
    if git_blob is not None:
        actual = hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\x00" + data).hexdigest()
        if actual != git_blob:
            raise ValueError("Pinned public Git blob differs.")
    if not data or data.startswith(b"version https://git-lfs.github.com/spec/v1"):
        raise ValueError("Expected materialized public bytes.")
    return digest


def _download(url, path, *, size=None, sha256=None, git_blob=None):
    if urllib.parse.urlsplit(url).scheme != "https":
        raise ValueError("Only official HTTPS downloads are configured.")
    limit = size if size is not None else 128 * 1024
    path.parent.mkdir(parents=True, exist_ok=True)
    started, count = time.monotonic(), 0
    request = urllib.request.Request(url, headers={"User-Agent": "Resonance-public-qualification/1"})
    with urllib.request.build_opener(_HttpsRedirect()).open(request, timeout=30) as reply:
        if urllib.parse.urlsplit(reply.url).scheme != "https":
            raise ValueError("Public asset response must be HTTPS.")
        with path.open("xb") as output:
            while True:
                block = reply.read(1024**2)
                if not block:
                    break
                count += len(block)
                if count > limit or time.monotonic() - started > 240:
                    raise ValueError("Public download exceeds its fixed allowance.")
                output.write(block)
    return _verify_asset(path, size=size, sha256=sha256, git_blob=git_blob)


def extract_runtime(archive, target):
    """Extract the separately hash-checked ZIP without links or ambiguous names."""
    with zipfile.ZipFile(archive) as source:
        entries = source.infolist()
        if len(entries) > MAX_INVENTORY:
            raise ValueError("Runtime ZIP contains too many entries.")
        seen, nodes, total = set(), {}, 0
        for row in entries:
            name = row.filename.rstrip("/") if row.is_dir() else row.filename
            relative = _relative(name)
            if str(relative).casefold() in seen:
                raise ValueError("Runtime ZIP contains duplicate or case-colliding entries.")
            seen.add(str(relative).casefold())
            # ZIPs may omit explicit directory records. Admit every path prefix
            # before writing anything, including implicit parent directories.
            for depth in range(1, len(relative.parts) + 1):
                prefix = "/".join(relative.parts[:depth])
                key = prefix.casefold()
                directory = depth < len(relative.parts) or row.is_dir()
                node = (prefix, directory)
                if key in nodes and nodes[key] != node:
                    raise ValueError("Runtime ZIP contains conflicting path prefixes.")
                nodes[key] = node
            mode = (row.external_attr >> 16) & 0xFFFF
            if row.flag_bits & 1 or stat.S_ISLNK(mode) or (
                    stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)):
                raise ValueError("Runtime ZIP entry is not an ordinary file or directory.")
            total += row.file_size
            if row.file_size > MAX_FILE or total > MAX_FILE:
                raise ValueError("Expanded runtime exceeds its fixed allowance.")
        target.mkdir()
        for row in entries:
            name = row.filename.rstrip("/") if row.is_dir() else row.filename
            destination = target / _relative(name)
            if row.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            count = 0
            with source.open(row) as incoming, destination.open("xb") as outgoing:
                while True:
                    block = incoming.read(1024**2)
                    if not block:
                        break
                    count += len(block)
                    if count > row.file_size:
                        raise ValueError("Expanded runtime entry exceeds declared size.")
                    outgoing.write(block)
            if count != row.file_size:
                raise ValueError("Expanded runtime entry was truncated.")


def inventory(root):
    root = Path(root)
    _ordinary(root, directory=True)
    files, names, count, total = {}, set(), 0, 0
    pending = [root]
    while pending:
        directory = pending.pop()
        _ordinary(directory, directory=True)
        for path in sorted(directory.iterdir()):
            count += 1
            if count > MAX_INVENTORY:
                raise ValueError("Runtime inventory exceeds its entry bound.")
            relative = path.relative_to(root).as_posix()
            _relative(relative)
            if relative.casefold() in names:
                raise ValueError("Pack contains case-colliding paths.")
            names.add(relative.casefold())
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                _ordinary(path, directory=True)
                pending.append(path)
                files[relative] = dict(kind="directory")
            else:
                _ordinary(path)
                total += info.st_size
                if total > MAX_PACK:
                    raise ValueError("Runtime inventory exceeds its byte bound.")
                files[relative] = dict(bytes=info.st_size, sha256=_digest(path))
    return files


def _timestamp(ms):
    return str(ms // 1000) + "." + str(ms % 1000).zfill(3)


def crop_reference(rows, *, start_ms=30000, end_ms=60000):
    if (type(start_ms) is not int or type(end_ms) is not int
            or not 0 <= start_ms < end_ms <= 60000):
        raise ValueError("Invalid reference crop boundaries.")
    if type(rows) is not list or len(rows) > 10000:
        raise ValueError("Expected bounded reference intervals.")
    result = []
    for row in rows:
        if (type(row) is not dict or set(row) != {"speaker", "start_ms", "end_ms"}
                or type(row["speaker"]) is not str
                or type(row["start_ms"]) is not int or type(row["end_ms"]) is not int
                or not 0 <= row["start_ms"] < row["end_ms"] <= 60000):
            raise ValueError("Invalid source reference interval.")
        left, right = max(start_ms, row["start_ms"]), min(end_ms, row["end_ms"])
        if left < right:
            result.append(dict(speaker=row["speaker"], start_ms=left-start_ms,
                               end_ms=right-start_ms))
    return result


def fixture_for(name):
    """Fixed slices and whole excerpt of one pinned recording, not independent meetings."""
    if name == "baseline":
        return dict(FIXTURE)
    if name == "first-half":
        return dict(FIXTURE, crop_ms=[0, 30000], reference_speakers=4,
            recording_id="ami_en2002d_2132_5", pcm="fixture/ami_en2002d_2132_5.wav",
            reference="fixture/ami_en2002d_2132_5.rttm")
    if name == "full-recording":
        return dict(FIXTURE, crop_ms=[0, 60000], duration_ms=60000, reference_speakers=4,
            recording_id="ami_en2002d_2132_full", pcm="fixture/ami_en2002d_2132_full.wav",
            reference="fixture/ami_en2002d_2132_full.rttm")
    raise ValueError("Unknown public qualification fixture.")


def attribution_for(name, *, model_variant="nemotron"):
    fixture_for(name)
    _, _, attribution = model_profile(model_variant)
    if name == "baseline":
        return attribution
    if name == "full-recording":
        return attribution.replace(
            "30.0--60.0 s PCM frames, equivalent to original meeting 2162.5--2192.5 s.",
            "0.0--60.0 s PCM frames, equivalent to original meeting 2132.5--2192.5 s."
        ).replace("has three reference speakers.", "has four reference speakers.")
    return attribution.replace(
        "30.0--60.0 s PCM frames, equivalent to original meeting 2162.5--2192.5 s.",
        "0.0--30.0 s PCM frames, equivalent to original meeting 2132.5--2162.5 s."
    ).replace("has three reference speakers.", "has four reference speakers.")


def derive_fixture(pack, *, fixture_name="baseline"):
    fixture = fixture_for(fixture_name)
    source, annotation = pack / "fixture/source.wav", pack / "fixture/source.rttm"
    media_sha, reference_sha = _digest(source), _digest(annotation)
    info = verify_pcm_observation(source, media_sha, 60000)
    if (info["channels"], info["sample_rate_hz"], info["bits_per_sample"],
            info["frames"]) != (1, 16000, 16, 960000):
        raise ValueError("Published fixture PCM does not match the reviewed format.")
    original = rttm_observation(source, annotation, expected_media_sha256=media_sha,
        expected_rttm_sha256=reference_sha, duration_ms=60000,
        recording_id="ami_en2002d_2132", role="reference", origin="independent_review")
    if len({r["speaker"] for r in original["speakers"]}) != 4:
        raise ValueError("Published original reference must contain its fourth speaker.")
    start_ms, end_ms = fixture["crop_ms"]
    rows = crop_reference(original["speakers"], start_ms=start_ms, end_ms=end_ms)
    if len({r["speaker"] for r in rows}) != fixture["reference_speakers"]:
        raise ValueError("The fixed crop speaker count differs from the reviewed reference.")
    retained_sha, raw = read_bound(source, 2 * 1024**2, lambda: False, retain=True)
    if retained_sha != media_sha:
        raise ValueError("Published fixture PCM changed before cropping.")
    with wave.open(io.BytesIO(raw), "rb") as incoming:
        incoming.setpos(start_ms * 16)
        frames = (end_ms - start_ms) * 16
        pcm = incoming.readframes(frames)
    if len(pcm) != frames * 2:
        raise ValueError("The fixed PCM crop was truncated.")
    output = io.BytesIO()
    with wave.open(output, "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(16000)
        target.writeframes(pcm)
    _publish(pack / fixture["pcm"], output.getvalue())
    text = "".join("SPEAKER " + fixture["recording_id"] + " 1 " + _timestamp(row["start_ms"]) +
        " " + _timestamp(row["end_ms"]-row["start_ms"]) + " <NA> <NA> " +
        row["speaker"] + " <NA> <NA>\n" for row in rows)
    _publish(pack / fixture["reference"], text.encode("ascii"))
    return dict(original_media_sha256=media_sha, original_rttm_sha256=reference_sha,
                cropped_media_sha256=_digest(pack / fixture["pcm"]),
                cropped_rttm_sha256=_digest(pack / fixture["reference"]))


def prepare(work, evidence, source_commit, *, fixture_name="baseline", model_variant="nemotron"):
    fixture_for(fixture_name)
    model_profile(model_variant)
    if re.fullmatch("[0-9a-f]{40}", source_commit) is None:
        raise ValueError("Require the exact checked-out source commit.")
    work, evidence = Path(work).absolute(), Path(evidence).absolute()
    _ordinary(work.parent, directory=True)
    _ordinary(evidence.parent, directory=True)
    if work == evidence or work in evidence.parents or evidence in work.parents:
        raise ValueError("Separate new work and evidence directories are required.")
    work.mkdir(mode=0o700)
    evidence.mkdir(mode=0o700)
    try:
        return _prepare_private(work, evidence, source_commit, fixture_name=fixture_name, model_variant=model_variant)
    except BaseException as error:
        try:
            _json(evidence / "prepare-failure.json", dict(
                schema="res07-native-diarization-prepare-v1", source_commit=source_commit,
                status="FAIL", phase="preparation", error_type=type(error).__name__,
                inference="NOT_RUN", acceptance="NOT_CERTIFIED"))
        except Exception:
            pass
        raise


def _publish_inventory_member(source, target, entry):
    """Publish the same bounded byte snapshot that matches preparation inventory."""
    _ordinary(source)
    digest, data = read_bound(source, MAX_FILE, lambda: False, retain=True)
    if digest != entry["sha256"] or len(data) != entry["bytes"]:
        raise ValueError("Prepared evidence member differs from inventory.")
    _publish(target, data)


def _prepare_private(work, evidence, source_commit, *, fixture_name="baseline", model_variant="nemotron"):
    fixture = fixture_for(fixture_name)
    model, assets, _ = model_profile(model_variant)
    pack = work / "pack"
    pack.mkdir()
    for name, url, size, digest, git_blob in assets:
        _download(url, pack / name, size=size, sha256=digest, git_blob=git_blob)
    card = (pack / "licenses/model-card.md").read_text(encoding="utf-8")
    if not card.startswith("---\n") or ("\nlicense: " + model["license"].lower() + "\n") not in card[:1024]:
        raise ValueError("Pinned model card does not declare the reviewed license.")
    extract_runtime(pack / "runtime.zip", pack / "runtime")
    _ordinary(pack / EXE)
    with (pack / model["file"]).open("rb") as model_stream:
        if model_stream.read(4) != b"GGUF":
            raise ValueError("Expected a materialized GGUF model.")
    derived = derive_fixture(pack, fixture_name=fixture_name)
    _publish(pack / "licenses/ATTRIBUTION.txt", attribution_for(fixture_name, model_variant=model_variant).encode("utf-8"))
    files = inventory(pack)
    manifest = dict(schema=SCHEMA, source_commit=source_commit, runtime=RUNTIME,
                    model=model, fixture=fixture, files=files)
    _json(work / "pack-manifest.json", manifest)
    manifest_sha = _digest(work / "pack-manifest.json", 1024**2)
    for name in sorted(p for p in files if p.startswith("licenses/")):
        target = evidence / Path(name).name
        _publish_inventory_member(pack / name, target, files[name])
    _publish_inventory_member(pack / fixture["pcm"], evidence / "public-input.wav", files[fixture["pcm"]])
    _publish_inventory_member(pack / fixture["reference"], evidence / "reference.rttm", files[fixture["reference"]])
    result = dict(schema="res07-native-diarization-prepare-v1", source_commit=source_commit,
        manifest_sha256=manifest_sha, runtime=RUNTIME, model=model, fixture=fixture,
        derived=derived, inventory=files, status="PREPARED", inference="NOT_RUN",
        quality="NOT_RUN", acceptance="NOT_CERTIFIED")
    _json(evidence / "prepare-report.json", result)
    return dict(manifest_sha256=manifest_sha, executable=str(pack / EXE))


def review_pack(work, expected_sha, source_commit, *, fixture_name="baseline", model_variant="nemotron"):
    fixture = fixture_for(fixture_name)
    model, _, _ = model_profile(model_variant)
    work = Path(work).absolute()
    _ordinary(work, directory=True)
    manifest = work / "pack-manifest.json"
    if re.fullmatch("[0-9a-f]{64}", expected_sha) is None:
        raise ValueError("Require the independently retained preparation manifest SHA-256.")
    digest, raw = read_bound(manifest, 1024**2, lambda: False, retain=True)
    if digest != expected_sha:
        raise ValueError("Prepared manifest digest differs.")
    meta = json.loads(raw, object_pairs_hook=_unique)
    if (type(meta) is not dict or set(meta) !=
            {"schema", "source_commit", "runtime", "model", "fixture", "files"}
            or meta["schema"] != SCHEMA or meta["source_commit"] != source_commit
            or meta["runtime"] != RUNTIME or meta["model"] != model or meta["fixture"] != fixture):
        raise ValueError("Expected the exact reviewed native qualification pack.")
    if (type(meta["files"]) is not dict
            or meta["files"].get("runtime.zip") != dict(bytes=RUNTIME["archive_bytes"], sha256=RUNTIME["archive_sha256"])
            or meta["files"].get(model["file"]) != dict(bytes=model["bytes"], sha256=model["sha256"])
            or EXE not in meta["files"]):
        raise ValueError("Manifest omits the fixed public runtime or model identity.")
    if inventory(work / "pack") != meta["files"]:
        raise ValueError("Complete runtime/model/fixture inventory changed.")
    return meta


def require_avx_features(query):
    features = {str(n): bool(query(n)) for n in (39, 40)}
    if not all(features.values()):
        raise ValueError("Windows AVX/AVX2 preflight unavailable; native executable was not launched.")
    return dict(api="Kernel32.IsProcessorFeaturePresent", features=features,
                verified="AVX_AND_AVX2_AVAILABLE", full_x86_64_v3_validation="NOT_PERFORMED")


def cpu_preflight():
    if os.name != "nt" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise ValueError("This fixed native pack requires Windows x64.")
    from ctypes import wintypes
    query = ctypes.WinDLL("kernel32", use_last_error=True).IsProcessorFeaturePresent
    query.argtypes = [wintypes.DWORD]
    query.restype = wintypes.BOOL
    return require_avx_features(query)


def firewall_claim(row, executable):
    """Require active all-profile, address, port and interface scope evidence."""
    if type(row) is not dict or set(row) != {"program", "rule_active", "rule_profile", "profiles_enabled", "service_running", "filters"}:
        return False
    profiles = row["profiles_enabled"]
    filters = row["filters"]
    return (type(row["program"]) is str
        and os.path.normcase(os.path.abspath(row["program"])) == os.path.normcase(str(executable))
        and row["rule_active"] is True and row["service_running"] is True
        and row["rule_profile"] == "Any"
        and type(profiles) is dict and set(profiles) == {"Domain", "Private", "Public"}
        and all(value is True for value in profiles.values())
        and type(filters) is dict and set(filters) == {
            "local_address", "remote_address", "protocol", "local_port", "remote_port",
            "interface_alias", "interface_type"}
        and filters["protocol"] == "Any" and filters["interface_type"] == "Any"
        and all(type(filters[key]) is list and filters[key] == ["Any"] for key in (
            "local_address", "remote_address", "local_port", "remote_port", "interface_alias")))


def observe_firewall(rule, executable):
    if not rule:
        return dict(enforced=False, reason="NO_RULE_REQUESTED")
    if re.fullmatch(r"RES07-Native-[0-9a-f]{32}", rule) is None:
        raise ValueError("Invalid task-owned firewall rule name.")
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    command = (
        "$ErrorActionPreference='Stop';"
        "$rules=@(Get-NetFirewallRule -PolicyStore ActiveStore -Name $env:RES07_RULE_NAME);"
        "if ($rules.Count -ne 1) {throw 'Expected one active firewall rule'};"
        "$r=$rules[0];"
        "$p=@($r|Get-NetFirewallApplicationFilter);"
        "$a=@($r|Get-NetFirewallAddressFilter);"
        "$ports=@($r|Get-NetFirewallPortFilter);"
        "$iface=@($r|Get-NetFirewallInterfaceFilter);"
        "$kind=@($r|Get-NetFirewallInterfaceTypeFilter);"
        "if ($p.Count -ne 1 -or $a.Count -ne 1 -or $ports.Count -ne 1 -or "
        "$iface.Count -ne 1 -or $kind.Count -ne 1) {throw 'Expected one of each firewall filter'};"
        "$p=$p[0];$a=$a[0];$ports=$ports[0];$iface=$iface[0];$kind=$kind[0];"
        "$f=@(Get-NetFirewallProfile -PolicyStore ActiveStore);"
        "if ($f.Count -ne 3) {throw 'Expected three distinct firewall profiles'};"
        "$enabled=@{};foreach ($profile in $f) {"
        "$name=[string]$profile.Name;"
        "if ($enabled.ContainsKey($name)) {throw 'Duplicate firewall profile'};"
        "$enabled[$name]=($profile.Enabled -eq 'True')};"
        "@{program=[string]$p.Program;"
        "rule_active=($r.Enabled -eq 'True' -and $r.Direction -eq 'Outbound' -and $r.Action -eq 'Block');"
        "rule_profile=[string]$r.Profile;"
        "profiles_enabled=$enabled;"
        "filters=@{local_address=@($a.LocalAddress|ForEach-Object {[string]$_});"
        "remote_address=@($a.RemoteAddress|ForEach-Object {[string]$_});"
        "protocol=[string]$ports.Protocol;"
        "local_port=@($ports.LocalPort|ForEach-Object {[string]$_});"
        "remote_port=@($ports.RemotePort|ForEach-Object {[string]$_});"
        "interface_alias=@($iface.InterfaceAlias|ForEach-Object {[string]$_});"
        "interface_type=[string]$kind.InterfaceType};"
        "service_running=((Get-Service MpsSvc).Status -eq 'Running')}|ConvertTo-Json -Depth 5 -Compress"
    )
    env = dict(os.environ, RES07_RULE_NAME=rule)
    try:
        result = run_process([str(powershell), "-NoProfile", "-NonInteractive", "-Command", command],
            env=env, budget=AudioBudget(timeout=30, max_log_bytes=16384), owned_tree=True,
            allow_failure=True)
        if result.returncode:
            return dict(enforced=False, reason="RULE_OBSERVATION_FAILED", exit_code=result.returncode)
        row = json.loads(result.stdout.decode("utf-8-sig"), object_pairs_hook=_unique)
        return dict(enforced=firewall_claim(row, executable),
                    scope="ADMITTED_PRIMARY_EXECUTABLE_ONLY", observed=row)
    except AudioCleanupPending as error:
        wait_for_cleanup(error)
        raise
    except Exception as error:
        return dict(enforced=False, reason="RULE_OBSERVATION_UNAVAILABLE", error_type=type(error).__name__)


def admit_output(pack, evidence, data, *, fixture_name="baseline"):
    fixture = fixture_for(fixture_name)
    if type(data) is not bytes or not 0 < len(data) <= MAX_RTTM:
        raise ValueError("Expected bounded nonempty RTTM from the observed native process.")
    path = evidence / "hypothesis.rttm"
    _publish(path, data)
    media, reference = pack / fixture["pcm"], pack / fixture["reference"]
    media_sha = _digest(media)
    ref = rttm_observation(media, reference, expected_media_sha256=media_sha,
        expected_rttm_sha256=_digest(reference), duration_ms=fixture["duration_ms"],
        recording_id=fixture["recording_id"], role="reference", origin="independent_review")
    hyp = rttm_observation(media, path, expected_media_sha256=media_sha,
        expected_rttm_sha256=hashlib.sha256(data).hexdigest(), duration_ms=fixture["duration_ms"],
        recording_id=fixture["recording_id"], role="hypothesis", origin="observed_output")
    if not hyp["speakers"]:
        raise ValueError("The speech fixture produced no admitted speaker intervals.")
    _json(evidence / "reference.observation.json", ref)
    _json(evidence / "hypothesis.observation.json", hyp)
    scored = score_pcm(media, evidence / "reference.observation.json",
                        evidence / "hypothesis.observation.json", speaker_diagnostics=True)
    _json(evidence / "score.json", scored)
    return scored


# Exact pinned upstream DiarSegmentationCfg defaults, not inferred from a model name.
# NVIDIA/NeMo-Speech.cpp abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8 src/asr/diar/diar_pipeline.h
# blob 70b24bcd254af145a1290c521ffe0b6894e3cf60; development only.
SEGMENTATION_DEFAULTS = dict(onset=0.641, offset=0.561, pad_onset=0.229,
    pad_offset=0.079, min_duration_on=0.511, min_duration_off=0.296)
SEGMENTATION_PROFILES = {
    "default": (),
    "short-turns": ("--min-duration-on", "0.1"),
    "lower-threshold": ("--onset", "0.5", "--offset", "0.5"),
}


def segmentation_args(mode, profile):
    if (type(profile) is not str or profile not in SEGMENTATION_PROFILES
            or (profile != "default" and mode != "full-attention")):
        raise ValueError("Unknown or incompatible development segmentation profile.")
    return list(SEGMENTATION_PROFILES[profile])


def inference_args(executable, media, model, mode, *, segmentation_profile="default", fixture_name="baseline", model_variant="nemotron"):
    """Keep mode and experimental postprocessing independent; default stays identical."""
    fixture = fixture_for(fixture_name)
    model_profile(model_variant)
    if model_variant == "sortformer-v2" and segmentation_profile != "default":
        raise ValueError("Sortformer comparison uses its reviewed default segmentation only.")
    if mode == "streaming":
        options = ["--preset", "offline" if model_variant == "sortformer-v2" else "v3-offline"]
    elif mode == "full-attention":
        if fixture["duration_ms"] > DURATION_MS:
            raise ValueError("Full-attention is limited to the reviewed 30-second public fixture.")
        options = ["--offline"]
    else:
        raise ValueError("Unknown native diarization inference mode.")
    return [str(executable), "diarize", str(media), "--model", str(model),
            "--backend", "cpu", *options, *segmentation_args(mode, segmentation_profile), "--no-batching",
            "--format", "rttm", "--recording-id", fixture_for(fixture_name)["recording_id"]]


def qualify(work, evidence, manifest_sha256, source_commit, firewall_rule=None,
            *, inference_mode="streaming", segmentation_profile="default", fixture_name="baseline", model_variant="nemotron"):
    fixture = fixture_for(fixture_name)
    model_spec, _, _ = model_profile(model_variant)
    work, evidence = Path(work).absolute(), Path(evidence).absolute()
    _ordinary(evidence, directory=True)
    report = dict(schema="res07-native-diarization-run-v1", source_commit=source_commit,
        status="FAIL", phase="preflight", runtime=RUNTIME, model=model_spec, fixture=fixture,
        environment=dict(system=platform.system(), release=platform.release(),
                         version=platform.version(), machine=platform.machine(),
                         python=platform.python_version()),
        manifest_sha256=manifest_sha256, inference_mode=inference_mode,
        segmentation_profile=segmentation_profile, segmentation_defaults=SEGMENTATION_DEFAULTS,
        development_only=model_variant != "nemotron" or segmentation_profile != "default", inference="NOT_RUN", quality="NOT_RUN",
        os_network_isolation=False, child_exit_code=None, listening="NOT_RUN",
        ukrainian_quality="NOT_RUN", distribution="NOT_CERTIFIED", acceptance="NOT_CERTIFIED")
    started = time.monotonic()
    try:
        report["segmentation_options"] = segmentation_args(inference_mode, segmentation_profile)
        meta = review_pack(work, manifest_sha256, source_commit, fixture_name=fixture_name, model_variant=model_variant)
        report["cpu_preflight"] = cpu_preflight()
        pack, executable = work / "pack", work / "pack" / EXE
        model, media = pack / model_spec["file"], pack / fixture["pcm"]
        report["firewall_before"] = observe_firewall(firewall_rule, executable)
        run_dir = work / "execution"
        run_dir.mkdir()
        (run_dir / "cache").mkdir()
        # Explicit local GGUF, no indexed alias/default, no shell, and no downloader on PATH.
        env = {k: v for k, v in os.environ.items()
               if k.upper() in ("SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "NUMBER_OF_PROCESSORS")}
        env.update(PATH=str(executable.parent), NEMO_SPEECH_MODEL_DIR=str(run_dir / "cache"),
            HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1",
            OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", OPENBLAS_NUM_THREADS="2")
        args = inference_args(executable, media, model, inference_mode,
                              segmentation_profile=segmentation_profile, fixture_name=fixture_name, model_variant=model_variant)
        report["phase"] = "native_inference"
        try:
            result = run_process(args, cwd=run_dir, env=env, owned_tree=True, allow_failure=True,
                budget=AudioBudget(timeout=300, max_log_bytes=MAX_RTTM,
                    max_output_bytes=1024**2, max_staging_files=16), watch=(run_dir,))
        except AudioCleanupPending as error:
            wait_for_cleanup(error)
            raise
        report.update(child_exit_code=result.returncode, elapsed_inference_seconds=result.elapsed,
            stdout_bytes=len(result.stdout), stderr_bytes=len(result.stderr),
            stderr_sha256=hashlib.sha256(result.stderr).hexdigest())
        # This fixed probe has public input only and a sanitized child environment.
        # Keep bounded native errors for remote diagnosis; never replace the
        # primary observed native failure if this optional evidence write fails.
        try:
            if len(result.stderr) > MAX_RTTM:
                raise ValueError("Native stderr exceeds the diagnostic evidence bound.")
            _publish(evidence / "native-stderr.txt", result.stderr)
            report["stderr_evidence"] = "native-stderr.txt"
        except Exception as diagnostic_error:
            report["stderr_evidence"] = "UNAVAILABLE"
            report["stderr_persistence_error"] = type(diagnostic_error).__name__
        if result.returncode != 0:
            raise RuntimeError("The observed native diarizer did not exit successfully.")
        report["phase"] = "observation_admission"
        scored = admit_output(pack, evidence, result.stdout, fixture_name=fixture_name)
        if review_pack(work, manifest_sha256, source_commit, fixture_name=fixture_name, model_variant=model_variant) != meta:
            raise ValueError("Prepared pack changed during native inference.")
        report["firewall_after"] = observe_firewall(firewall_rule, executable)
        report["os_network_isolation"] = bool(report["firewall_before"].get("enforced") and
                                               report["firewall_after"].get("enforced"))
        report.update(status="PASS", phase="complete", inference="NATIVE_PIPELINE_RETURNED",
            quality=("MEASURED_SINGLE_PUBLIC_ENGLISH_EXCERPT" if fixture_name == "full-recording"
                     else "MEASURED_SINGLE_PUBLIC_ENGLISH_CROP"), quality_gate="NOT_DEFINED",
            media_sha256=scored["media_sha256"], duration_ms=scored["duration_ms"],
            reference_sha256=scored["reference_sha256"], hypothesis_sha256=scored["hypothesis_sha256"],
            metrics=scored["metrics"], output_formats=["rttm", "res07-observation-v1"])
    except BaseException as error:
        report["error_type"] = type(error).__name__
        report["error"] = str(error)[:512]
        raise
    finally:
        primary_error = sys.exc_info()[0] is not None
        report["elapsed_total_seconds"] = time.monotonic() - started
        try:
            _json(evidence / "report.json", report)
        except Exception:
            if not primary_error:
                raise
            # A publication failure must not replace the primary native/admission exception.
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "qualify"))
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--firewall-rule")
    parser.add_argument("--inference-mode", choices=("streaming", "full-attention"), default="streaming")
    parser.add_argument("--segmentation-profile", choices=tuple(SEGMENTATION_PROFILES), default="default")
    parser.add_argument("--fixture", choices=("baseline", "first-half", "full-recording"), default="baseline")
    parser.add_argument("--model-variant", choices=("nemotron", "sortformer-v2"), default="nemotron")
    args = parser.parse_args()
    if args.mode == "prepare":
        result = prepare(args.work_dir, args.evidence_dir, args.source_commit, fixture_name=args.fixture, model_variant=args.model_variant)
    else:
        if not args.manifest_sha256:
            parser.error("--manifest-sha256 is required for qualification.")
        result = qualify(args.work_dir, args.evidence_dir, args.manifest_sha256,
                         args.source_commit, args.firewall_rule,
                         inference_mode=args.inference_mode, segmentation_profile=args.segmentation_profile,
                         fixture_name=args.fixture, model_variant=args.model_variant)
    print(json.dumps(result, ensure_ascii=True, allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    main()
