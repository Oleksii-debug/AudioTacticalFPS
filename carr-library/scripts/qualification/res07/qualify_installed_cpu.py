"""Qualify the installed CPU Whisper dependency stack with synthetic speech.

This probe does not replace or publish the owner's supplied worker. The actual
model is executed offline. Its result qualifies this fixture/runtime only.
"""
from __future__ import annotations

import argparse
import hashlib
from importlib import metadata
import json
import math
from pathlib import Path
import re
import shutil
import socket
import sys
import time
import wave

REPO = "Systran/faster-whisper-small"
REVISION = "536b0662742c02347bc0e980a01041f333bce120"
FILES = frozenset((".gitattributes", "README.md", "config.json",
                   "model.bin", "tokenizer.json", "vocabulary.txt"))
WORDS = ("The library opens at nine. Please bring three books. "
         "I will arrive at ten. The second shelf is on the left.")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False,
                               indent=2, sort_keys=True) + "\n", encoding="utf-8")


def packages():
    rows = []
    for dist in metadata.distributions():
        notices, native = [], []
        for name in dist.files or ():
            target = Path(dist.locate_file(name))
            if not target.is_file():
                continue
            if re.search(r"licen[cs]e|copying|notice", str(name), re.I):
                notices.append({"path": str(name).replace("\\", "/"),
                                "sha256": digest(target), "bytes": target.stat().st_size})
            if target.suffix.lower() in (".dll", ".pyd"):
                native.append({"path": str(name).replace("\\", "/"),
                               "sha256": digest(target), "bytes": target.stat().st_size})
        rows.append({"name": dist.metadata["Name"], "version": dist.version,
                     "license": dist.metadata.get("License"),
                     "license_expression": dist.metadata.get("License-Expression"),
                     "notices": notices, "native_files": native})
    return sorted(rows, key=lambda row: row["name"].lower())


def prepare(work, report):
    from huggingface_hub import HfApi, snapshot_download
    api = HfApi(endpoint="https://huggingface.co", token=False)
    info = api.model_info(REPO, revision=REVISION, files_metadata=True, token=False)
    if info.sha != REVISION or info.card_data.license.lower() != "mit":
        raise ValueError("The reviewed Whisper model identity or license changed.")
    snapshot = Path(snapshot_download(REPO, revision=REVISION, token=False,
                                     cache_dir=work / "download-cache"))
    root = work / "model"
    root.mkdir(exist_ok=False)
    actual = {p.name for p in snapshot.iterdir() if p.is_file()}
    if actual != FILES:
        raise ValueError("The pinned model repository has an unexpected inventory.")
    for name in sorted(FILES):
        shutil.copyfile(snapshot / name, root / name)
    checked = api.verify_repo_checksums(REPO, revision=REVISION, local_dir=root, token=False)
    if (checked.revision != REVISION or checked.checked_count != len(FILES)
            or checked.mismatches or checked.missing_paths or checked.extra_paths):
        raise ValueError("Native Hub verification rejected the model.")
    write(report / "model-provenance.json",
          {"repository": REPO, "revision": REVISION, "license": "MIT",
           "upstream_checksum_verification": "PASS",
           "files": {name: {"sha256": digest(root / name),
                           "bytes": (root / name).stat().st_size} for name in sorted(FILES)}})
    write(report / "installed-components.json", packages())
    (report / "reference.txt").write_text(WORDS + "\n", encoding="utf-8")
    print("Pinned CPU model downloaded and verified; inference has not run.", flush=True)


def normalized(text):
    return re.findall(r"\w+", text.casefold(), flags=re.UNICODE)


def word_errors(expected, actual):
    previous = list(range(len(actual) + 1))
    for i, wanted in enumerate(expected, 1):
        current = [i]
        for j, found in enumerate(actual, 1):
            current.append(min(current[-1] + 1, previous[j] + 1,
                               previous[j - 1] + (wanted != found)))
        previous = current
    return previous[-1]


def execute(work, report, *, require_network_denied):
    if require_network_denied:
        try:
            with socket.create_connection(("huggingface.co", 443), timeout=3):
                pass
        except OSError:
            pass
        else:
            raise AssertionError("The interpreter still has outbound network access.")
    provenance = json.loads((report / "model-provenance.json").read_text(encoding="utf-8"))
    root = work / "model"
    if {p.name for p in root.iterdir()} != FILES:
        raise AssertionError("Model inventory changed after acquisition.")
    for name, row in provenance["files"].items():
        if digest(root / name) != row["sha256"]:
            raise AssertionError("Model bytes changed before offline inference.")
    source = work / "synthetic-sapi.wav"
    with wave.open(str(source), "rb") as stream:
        duration = stream.getnframes() / stream.getframerate()
        if stream.getsampwidth() != 2 or stream.getnchannels() != 1 or not 1 <= duration <= 60:
            raise AssertionError("Unexpected synthetic SAPI fixture format.")
    from faster_whisper import WhisperModel
    started = time.monotonic()
    model = WhisperModel(str(root), device="cpu", compute_type="int8",
                         cpu_threads=2, num_workers=1, local_files_only=True)
    results = []
    for vad in (False, True):
        before = time.monotonic()
        generated, info = model.transcribe(
            str(source), language="en", task="transcribe", beam_size=1,
            vad_filter=vad, condition_on_previous_text=True)
        segments = [{"start": s.start, "end": s.end, "text": s.text} for s in generated]
        text = " ".join(s["text"].strip() for s in segments)
        expected, actual = normalized(WORDS), normalized(text)
        error_rate = word_errors(expected, actual) / len(expected)
        if not segments or error_rate > 0.25 or info.language != "en":
            raise AssertionError(f"Clean synthetic English transcription failed: WER={error_rate}; {text!r}")
        previous = 0.0
        for row in segments:
            start, end = row["start"], row["end"]
            if (not all(math.isfinite(x) for x in (start, end))
                    or not previous <= start <= end <= duration + 1):
                raise AssertionError("Invalid actual inference segment timing.")
            previous = start
        result = {"vad_filter": vad, "language": info.language, "duration": info.duration,
                  "text": text, "segments": segments, "word_error_rate": error_rate,
                  "elapsed_seconds": time.monotonic() - before}
        write(report / ("actual-vad.json" if vad else "actual-no-vad.json"), result)
        results.append(result)
    write(report / "actual-cpu-result.json",
          {"schema": "res07-real-cpu-runtime/1", "status": "PASS",
           "model_repository": REPO, "model_revision": REVISION,
           "synthetic_fixture": True, "language": "en",
           "source_sha256": digest(source), "source_duration": duration,
           "network_policy": "program_outbound_block" if require_network_denied else "NOT_QUALIFIED",
           "supplied_private_worker_execution": "NOT_RUN",
           "human_speech_quality": "NOT_QUALIFIED", "diarization": "NOT_QUALIFIED",
           "runs": results, "elapsed_seconds": time.monotonic() - started,
           "python": sys.version})
    print(json.dumps({"actual_cpu_inference": "PASS", "vad_runs": 2,
                      "word_error_rates": [r["word_error_rate"] for r in results]}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "execute"))
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--require-network-denied", action="store_true")
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    args.report.mkdir(parents=True, exist_ok=True)
    if args.phase == "prepare":
        prepare(args.work, args.report)
    else:
        execute(args.work, args.report, require_network_denied=args.require_network_denied)


if __name__ == "__main__":
    main()
