"""Actual CPU ACE-Step qualification against a separately pinned installed product.

Only fixed public prompts and pinned public model inputs are supported here.
The normal application worker, ownership, receipt and ten-second checks are
invoked unchanged. Audio/model/native payloads are not evidence artifacts.
"""
from __future__ import annotations

import argparse
from array import array
from contextlib import contextmanager
import hashlib
import importlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import runpy
import struct
import sys
import time
import traceback
import wave

PRODUCT_SHA = "0eb9fa05721885e83b79dd007ed70ddc49909e71"
INPUT_SHA256 = "32b2f7ed4317fbca331523d15429bab49f5d9c395586dfba7c3cf0f1f6c0e3db"
MAX_TAIL = 64 * 1024


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, value):
    with Path(path).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=True, indent=2, allow_nan=False)
        stream.write("\n")


def source_record(product):
    result = json.loads((product.parent / "product-source.json").read_text(encoding="utf-8-sig"))
    if result["commit"] != PRODUCT_SHA:
        raise ValueError("The separate product checkout is not the exact reviewed source.")
    return result


def require_native_origins(native, report, runtime, destination):
    """Retain the real module observation when its strict origin gate refuses."""
    try:
        native["require_bundled_native_modules"](report, runtime, phase="ACE CPU imports")
    except Exception as error:
        report.update(status="FAIL", phase="imports", failed_boundary="bundled-native-modules",
                      type=type(error).__name__, error=str(error)[:2048])
        write(destination, report)
        print(json.dumps(report, ensure_ascii=True, indent=2), flush=True)
        raise


def native_imports(args):
    if Path(sys.executable).resolve() != (args.root / "runtime/python.exe").resolve():
        raise ValueError("Use the actual prepared Windows interpreter.")
    if not sys.flags.no_site or not sys.flags.isolated or not sys.dont_write_bytecode:
        raise ValueError("The native import gate requires -I -S -B.")
    raw = (args.root / "provenance/acestep-cpu-inputs.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != INPUT_SHA256:
        raise ValueError("The original CPU input record changed.")
    pins = json.loads(raw)
    prepared = (args.root.parent / "prepared-runtime.json").read_bytes()
    if hashlib.sha256(prepared).hexdigest() != args.preparation_sha256:
        raise ValueError("The original runtime preparation identity changed.")
    files = json.loads(prepared)["files"]
    for name, expected in files.items():
        if sha(args.root / name) != expected:
            raise ValueError("A prepared runtime file changed before native import.")
    site = args.root / "runtime/Lib/site-packages"
    sys.path.insert(0, str(site))
    selected = {row.metadata["Name"].lower().replace("_", "-"): row.version
                for row in importlib.metadata.distributions(path=[str(site)])}
    expected = {row["name"]: row["version"] for row in pins["wheels"]}
    if selected != expected:
        raise ValueError("The actual native runtime differs from the forty-four-wheel CPU closure.")
    import torch
    import torchaudio
    import numpy
    import soundfile
    from diffusers.models import AutoencoderOobleck
    from transformers import AutoModel, AutoTokenizer
    from acestep.handler import AceStepHandler
    from acestep.inference import GenerationParams, GenerationConfig, generate_music
    from acestep.models.turbo.modeling_acestep_v15_turbo import AceStepConditionGenerationModel
    from acestep.model_downloader import _check_code_mismatch
    if torch.__version__ != "2.7.1+cpu" or torch.version.cuda is not None or torch.cuda.is_available():
        raise ValueError("The admitted backend must be the original CPU Torch build.")
    if _check_code_mismatch("acestep-v15-turbo", args.root / "checkpoints"):
        raise ValueError("The checkpoint code differs from its original reviewed source.")
    value = torch.ones(1, 1, 4, 4)
    actual = torch.nn.functional.scaled_dot_product_attention(value, value, value)
    if tuple(actual.shape) != (1, 1, 4, 4) or not torch.isfinite(actual).all():
        raise ValueError("Actual native CPU attention failed.")
    native = runpy.run_path(str(args.product / "scripts/public_windows_asr_probe.py"))
    report = {"status": "RUNNING", "scope": "actual native CPU imports and attention; no model inference",
              "product_sha": PRODUCT_SHA, "python": sys.version.split()[0], "versions": selected,
              "torch_cuda": torch.version.cuda, "soundfile": soundfile.__version__,
              "libsndfile": soundfile.__libsndfile_version__, "model_inference": "NOT_RUN"}
    require_native_origins(native, report, args.root / "runtime", args.report)
    source_record(args.product)
    pcm = runpy.run_path(str(args.product / "scripts/acestep_pcm_qualification.py"))
    if pcm["main"](["--source", str(args.product / "src/carr_library/audio/music.py"),
                    "--result", str(args.report.parent / "pcm-files.json")]) != 0:
        raise ValueError("The existing actual-file PCM boundary qualification failed.")
    report["pcm_file_qualification"] = "PASS"
    report["status"] = "PASS"
    write(args.report, report)
    return report


@contextmanager
def observe_public_worker(music, errors):
    """Observe the real owned stderr after cleanup, before its stream closes."""
    engines = importlib.import_module("carr_library.audio.engines")
    original_start, original_stop = engines.start_owned_process, engines.stop_owned_process
    selected = {}
    def start(command, **options):
        process = original_start(command, **options)
        if list(command)[-1:] == [music._ACESTEP_WORKER]:
            selected[id(process)] = (process, options["stderr"], time.monotonic())
        return process
    def stop(process, *args, **kwargs):
        result = original_stop(process, *args, **kwargs)
        row = selected.pop(id(process), None)
        if row is not None:
            _, stream, started = row
            try:
                position = stream.tell()
                size = os.fstat(stream.fileno()).st_size
                stream.seek(max(0, size - MAX_TAIL))
                tail = stream.read(MAX_TAIL)
                stream.seek(position)
                errors.append({"returncode": process.returncode, "elapsed_seconds": time.monotonic() - started,
                               "total_stderr_bytes": size, "retained_bytes": len(tail),
                               "tail_sha256": hashlib.sha256(tail).hexdigest(),
                               "stderr_tail": tail.decode("utf-8", "backslashreplace"),
                               "worker_sha256": hashlib.sha256(music._ACESTEP_WORKER.encode("utf-8")).hexdigest()})
            except Exception as error:
                errors.append({"observation_error": type(error).__name__})
        return result
    engines.start_owned_process, engines.stop_owned_process = start, stop
    try:
        yield
    finally:
        engines.start_owned_process, engines.stop_owned_process = original_start, original_stop


def render(args):
    if not sys.flags.isolated or not sys.dont_write_bytecode:
        raise ValueError("Actual installed product qualification requires -I -B.")
    source = source_record(args.product)
    namespace = {}
    exec(runpy.run_path(str(args.product / "scripts/ci_check.py"))["INSTALLED_IDENTITY"], namespace)
    packages = {name: Path(importlib.import_module(name).__file__).resolve().parent
                for name in ("carr_library", "bootstrap")}
    count = namespace["verify_packaged_python"](args.product, packages)
    from carr_library.audio import music
    from carr_library.audio.model_manifest import LocalModelManifest
    from carr_library.audio.runtime import verify_runtime
    manifest = LocalModelManifest.load(args.root / "runtime-manifest.json",
                                      engine="ace-step", expected_sha256=args.manifest_sha256)
    admitted = manifest.verify(require_complete=True, require_unlinked=True)
    audio = verify_runtime(args.audio)
    if music.ACESTEP_SOURCE != "ca1e85fe9430179831e6bc6be790c332190a3866":
        raise ValueError("The exact installed ACE adapter changed.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    observations = []
    started = time.monotonic()
    try:
        with observe_public_worker(music, observations):
            result = music.render_music(args.output, duration=10, mood="calm", tempo=90,
                seed=42, engine="ace-step", ffmpeg=args.audio / "ffmpeg.exe",
                manifest=manifest, sample_rate=48000,
                description="Gentle instrumental piano with a simple melody and no vocals.",
                on_status=lambda message: print(json.dumps({"stage": str(message)}, ensure_ascii=True), flush=True))
        if len(observations) != 1 or observations[0].get("returncode") != 0:
            raise ValueError("One actual unchanged ACE worker must finish successfully.")
        with wave.open(str(args.output), "rb") as audio_file:
            geometry = (audio_file.getnframes(), audio_file.getframerate(),
                        audio_file.getnchannels(), audio_file.getsampwidth())
            if geometry != (480000, 48000, 1, 2):
                raise ValueError("Actual neural output differs from the requested ten-second mono PCM16 geometry.")
            samples = array("h", audio_file.readframes(audio_file.getnframes()))
        if sys.byteorder != "little":
            samples.byteswap()
        peak = max(abs(value) for value in samples)
        if not 0 < peak <= 32768:
            raise ValueError("Actual neural output is silent or outside PCM16.")
        provenance = json.loads(result["manifest"].read_text(encoding="utf-8"))
        if (provenance != result["provenance"] or provenance["sha256"] != sha(args.output)
                or provenance["model"] != manifest.cache_identity()):
            raise ValueError("The actual generated WAV differs from its product receipt.")
        if manifest.verify(require_complete=True, require_unlinked=True) != admitted:
            raise ValueError("The complete runtime changed during actual generation.")
        if verify_runtime(args.audio) != audio:
            raise ValueError("The separate original FFmpeg runtime changed.")
        return {"status": "PASS", "product_sha": PRODUCT_SHA, "source": source,
                "controller_python": sys.version.split()[0],
                "verified_packaged_python_files": count, "actual_inferences": 1,
                "actual_worker": observations[0], "elapsed_seconds": time.monotonic() - started,
                "runtime_manifest_sha256": manifest.manifest_sha256,
                "runtime_unchanged": True, "audio_runtime_unchanged": True,
                "frames": 480000, "sample_rate": 48000, "channels": 1,
                "peak_pcm16": peak, "output_sha256": sha(args.output),
                "output_receipt_sha256": sha(result["manifest"]),
                "production_receipt": provenance, "listening": "NOT_RUN",
                "native_egress_enforcement": "REQUIRES_WORKFLOW_FIREWALL_RECEIPT",
                "distribution": "NOT_CLEARED"}
    finally:
        write(args.report.parent / "actual-worker-observations.json",
              {"product_sha": PRODUCT_SHA, "workers": observations})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("imports", "render"))
    for name in ("root", "product", "report"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--preparation-sha256")
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--audio", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    expected_python = (3, 11, 18) if args.phase == "imports" else (3, 11, 9)
    if (os.name != "nt" or sys.version_info[:3] != expected_python
            or struct.calcsize("P") != 8):
        parser.error("Use the exact Windows x64 interpreter for this phase: "
                     + ".".join(map(str, expected_python)) + ".")
    try:
        result = native_imports(args) if args.phase == "imports" else render(args)
        if args.phase == "render":
            write(args.report, result)
        print(json.dumps(result, ensure_ascii=True, indent=2), flush=True)
        return 0
    except Exception as error:
        result = {"status": "FAIL", "phase": args.phase, "product_sha": PRODUCT_SHA,
                  "type": type(error).__name__, "error": str(error)[:2048],
                  "traceback": traceback.format_exc()[-16384:], "listening": "NOT_RUN"}
        if not args.report.exists():
            write(args.report, result)
        print(json.dumps(result, ensure_ascii=True, indent=2), flush=True)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
