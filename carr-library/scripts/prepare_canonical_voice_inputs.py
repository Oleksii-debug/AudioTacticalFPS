"""Acquire the already reviewed public OmniVoice inputs for the received core.

This isolated source-host process reuses the exact public 4658 acquisition and
4fb helper consumer. It never imports the installed application, starts a speech
worker, registers a voice or changes the received core. The original 3600-second
input allowance and individual download/native-media limits remain unchanged.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import time

ACQUISITION = "4658ac9ef4ced69ac942e8ba5a32c1686402711c"
ACQUISITION_TREE = "8e6340a495ad27fce4425f568c282568047a6c92"
HISTORICAL = "4fb660975d74a13e4d20b484bfb60d2715fb83b4"
HISTORICAL_TREE = "b2bfcb0af1de76898336dca9b1e9c1aa2c60d42c"
OBSERVER_NAME = "qualify_omnivoice_avx2_product.py"
OBSERVER_BLOB = "52a12f87da45373ea0bd57b8353b98c86a4f5ec2"
OBSERVER_SHA256 = "33e50cd374536d1a60fae5c32297afe4e6105f6d17f8aed3bc1c3e82d3bb8fdf"
ACQUISITION_HELPER_BLOB = "69babea89809721705cd7fe51b0fb15225eb9bd0"
INPUT_SECONDS = 3600


def require(value, message):
    if not value:
        raise ValueError(message)


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def read_source(path, *, maximum=1024**2):
    path = Path(path).absolute()
    for parent in (path.parent, *path.parents):
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Source parents must be ordinary directories.")
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not getattr(info, "st_file_attributes", 0) & 0x400
            and 0 < info.st_size <= maximum, "Invalid bounded source file.")
    signature = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    with path.open("rb", buffering=0) as stream:
        before = os.fstat(stream.fileno())
        raw = stream.read(maximum + 1)
        after = os.fstat(stream.fileno())
        final = path.lstat()
        require(len(raw) == info.st_size and all(
            (row.st_dev, row.st_ino, row.st_size, row.st_mtime_ns, row.st_ctime_ns) == signature
            for row in (before, after, final)), "The bounded source changed while reading.")
    return raw


def load_observer(control):
    path = control / "carr-library/scripts" / OBSERVER_NAME
    raw = read_source(path)
    require(blob(raw) == OBSERVER_BLOB and hashlib.sha256(raw).hexdigest() == OBSERVER_SHA256,
            "Use the unchanged public observation and source-admission primitives.")
    spec = importlib.util.spec_from_file_location("_canonical_voice_public_source_guard", path)
    require(spec is not None and spec.loader is not None, "The fixed source loader is unavailable.")
    module = importlib.util.module_from_spec(spec)
    # Compile the exact bytes just admitted, without a second path-based load.
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


def validate_locations(control, acquisition, historical, work, guard):
    require(len({control, acquisition, historical, work}) == 4,
            "Use separate controller, historical source and disposable input locations.")
    roots = (control, acquisition, historical)
    for index, root in enumerate(roots):
        guard.independent_path(root, roots[:index] + roots[index + 1:] + (work,))
    guard.source_identity(control, os.environ["GITHUB_SHA"])
    a = guard.source_identity(acquisition, ACQUISITION)
    h = guard.source_identity(historical, HISTORICAL)
    require(a["tree"] == ACQUISITION_TREE and h["tree"] == HISTORICAL_TREE,
            "An original public input helper tree changed.")
    require(work == Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
            / "resonance-canonical-receiver/voice-selected",
            "Only the fixed received-core voice input directory is admitted.")
    require(work.is_dir() and not list(work.iterdir()),
            "The prepared voice input root must be new and empty.")
    return {"acquisition": a, "historical": h}


def run(args):
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9)
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            "Use the original isolated Windows source-host interpreter.")
    require(args.accept_public_inputs is True,
            "The fixed public reference and original personal noncommercial inputs require acknowledgement.")
    control = Path(__file__).resolve(strict=True).parents[2]
    acquisition = args.acquisition.resolve(strict=True)
    historical = args.historical.resolve(strict=True)
    work = args.work.resolve(strict=True)
    raw = read_source(Path(__file__))
    require(hashlib.sha256(raw).hexdigest() == args.probe_sha256,
            "The selected input preparation controller changed.")
    guard = load_observer(control)
    sources = validate_locations(control, acquisition, historical, work, guard)
    guard.checked_source(control, Path(__file__))
    helper = acquisition / "carr-library/scripts/qualify_res02_omnivoice_avx2_inference.py"
    require(blob(read_source(helper)) == ACQUISITION_HELPER_BLOB,
            "The exact original public acquisition helper changed.")
    sys.path.insert(0, str(helper.parent))
    import qualify_res02_omnivoice_avx2_inference as original
    require(Path(original.__file__).resolve(strict=True) == helper,
            "A foreign acquisition module shadowed the original public helper.")
    admitted = original.binding(historical, ACQUISITION)
    original.require_observed_pins()
    check = original.models._budget(INPUT_SECONDS, lambda: False)
    excluded = (control, acquisition, historical)
    inputs = original.producer.new_directory(work / "inputs", excluded)
    output = original.producer.new_directory(work / "input-observations", (*excluded, inputs))
    report = {"schema": "resonance.canonical-voice-inputs/1", "status": "FAIL",
        "sources": sources, "acquisition_commit": ACQUISITION, "acquisition_tree": ACQUISITION_TREE,
        "helper_consumer": HISTORICAL, "helper_consumer_tree": HISTORICAL_TREE,
        "application_build": "NOT_RUN", "application_install": "NOT_RUN",
        "omnivoice_inference": "NOT_RUN", "reference_generation": "NOT_REPEATED",
        "personal_recording": "NOT_USED", "input_seconds": INPUT_SECONDS}
    first = None
    try:
        token = os.environ.pop("GH_READ_TOKEN", "")
        client = original.ArtifactClient(token, time.monotonic() + 600)
        archive, report["producer"] = original.acquire_artifact(client, output)
        reference, report["reference"] = original.baseline.acquire_reference(
            client, output, admitted=admitted, check=check)
        del client, token
        report["models"] = original.models.prepare(inputs / "public-models",
            product=historical, control_commit=ACQUISITION,
            accept_personal_noncommercial_public=True, seconds=1800, cancelled=check)
        ffmpeg, ffmpeg_sha = original.baseline.prepare_media(admitted, work, output, check)
        report["ffmpeg"] = {"path": str(ffmpeg), "sha256": ffmpeg_sha,
            "native_validation": "PASS",
            "scope": "Actual original media preparation only; speech and installed-core qualification remain separate."}
        report["inputs"] = {
            "artifact": str(archive), "reference": str(reference),
            "model": str(inputs / "public-models/omnivoice-base-Q4_K_M.gguf"),
            "tokenizer": str(inputs / "public-models/omnivoice-tokenizer-Q4_K_M.gguf"),
            "ffmpeg_runtime": str(ffmpeg.parent)}
        check()
        report["status"] = "INPUTS_PREPARED"
    except BaseException as error:
        first = error
    finally:
        os.environ.pop("GH_READ_TOKEN", None)
        try:
            report["historical_source_after"] = original.models._readmit(admitted)
            report["acquisition_source_after"] = guard.source_identity(acquisition, ACQUISITION)
            report["control_source_after"] = guard.source_identity(control, os.environ["GITHUB_SHA"])
            require(read_source(Path(__file__)) == raw, "The input controller changed.")
            load_observer(control)
        except BaseException as error:
            first = original.retain(first, error, "Original input-source closure")
        if first is not None:
            report["status"], report["error"] = "FAIL", original.error_record(first)
        try:
            original.producer.write_json(output / "voice-inputs.json", report)
        except BaseException as error:
            first = original.retain(first, error, "Original input receipt")
    if first is not None:
        raise first
    print(json.dumps(report, ensure_ascii=True, sort_keys=True), flush=True)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("acquisition", "historical", "work"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--probe-sha256", required=True)
    parser.add_argument("--accept-public-inputs", action="store_true")
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
