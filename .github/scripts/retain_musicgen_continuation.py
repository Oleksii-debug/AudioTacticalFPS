"""Retain only fixed text observations from original MusicGen preparation and continuation.

No audio, model, runtime, SDK, wheel or archive payload is selected.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat

MAX_FILE = 16 * 1024**2
MAX_TOTAL = 96 * 1024**2
MAX_INLINE = 2 * 1024**2


def require(value, message):
    if not value:
        raise ValueError(message)


def ordinary(path, directory=False):
    info = path.lstat()
    require((stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
            and not getattr(info, "st_file_attributes", 0) & 0x400
            and (directory or info.st_nlink == 1), "Nonordinary diagnostic input.")
    return info


def read(path):
    before = ordinary(path)
    require(0 <= before.st_size <= MAX_FILE, "Diagnostic file exceeds its original bound.")
    stamp = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)
    with path.open("rb", buffering=0) as stream:
        raw = stream.read(MAX_FILE + 1)
        require(stamp(before) == stamp(os.fstat(stream.fileno())), "Diagnostic changed while read.")
    require(stamp(path.lstat()) == stamp(before) and len(raw) == before.st_size,
            "Diagnostic changed after read.")
    return raw


def fixed_records():
    root = ["source-before.json", "source-after.json", "source-tests.txt", "core-receiver-controller.txt",
            "companion-delivery.json", "companion-delivery-controller.txt",
            "source-qualification.json", "dependencies.json", "toolchain.json",
            "continuation-first.json", "continuation-resume.json",
            "continuation-check-installed.json", "continuation-prepare-installed.json",
            "continuation-first-installed.json", "continuation-resume-installed.json"]
    for phase in ("prepare-audio", "prepare-code", "audit", "install", "models", "first", "resume", "finalize"):
        root.extend(("carrier-" + phase + ".json", phase + "-controller.txt"))
    for phase in ("audit", "install", "first", "resume"):
        root.extend("firewall-" + phase + "-" + suffix + ".json"
                    for suffix in ("intent", "before", "after", "cleanup", "restore"))
    commands = ["prepare-code", "prepare-models", "audit-profile", "audit-worker-import",
                "audit-ffmpeg", "capture-code", "received-original-offline-install",
                "received-installed-identity", "first", "resume"]
    for phase in ("audit", "install", "first", "resume"):
        for suffix in ("before", "after"):
            roles = ["control", "code"]
            if phase != "audit":
                roles += ["received-base"]
                if phase != "install" or suffix == "after":
                    roles += ["received-installed"]
            if phase in ("first", "resume"):
                roles += ["model"]
            commands.extend("socket-" + phase + "-" + role + "-" + suffix for role in roles)
    for name in commands:
        root.extend(name + suffix for suffix in (".stdout", ".stderr"))
    paths = ["evidence/" + name for name in root]
    paths.extend(("code-companion/runtime-code.json",
                  "code-companion/code/windows-runtime-provenance.json",
                  "code-companion/code/windows-build-recipe.json",
                  "code-companion/code/python-provenance.json",
                  "audio-bin/ffmpeg-runtime.json",
                  "prepared-musicgen/local-model.json",
                  "authored/continuation30.music.json",
                  "authored/continuation30.music-work/state.json"))
    paths.extend("received-core/" + name for name in (
        "native-core-plan.json", "evidence/binding.json", "evidence/source-before.json",
        "evidence/source-after-receive.json", "evidence/producer-api.json", "evidence/received-core.json"))
    require(len(paths) == len(set(paths)) and len(paths) < 192, "Ambiguous fixed diagnostic inventory.")
    require(all(name.endswith((".json", ".txt", ".stdout", ".stderr")) for name in paths),
            "Only fixed original text observations may be retained.")
    return tuple(paths)


def retain(work, output):
    temporary = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    run = os.environ["GITHUB_RUN_ID"] + "-" + os.environ["GITHUB_RUN_ATTEMPT"]
    require(work.absolute() == temporary / ("resonance-musicgen-continuation-" + run)
            and output.absolute() == temporary / ("musicgen-continuation-retained-" + run)
            and not os.path.lexists(output), "Use only the fresh fixed disposable retention path.")
    ordinary(temporary, True)
    output.mkdir()
    total = inline = 0
    rows, errors = {}, []
    for name in fixed_records():
        path = (temporary / "resonance-canonical-receiver" / name.removeprefix("received-core/")
                if name.startswith("received-core/") else work / name)
        try:
            for parent in path.parents:
                if parent == temporary:
                    break
                ordinary(parent, True)
            raw = read(path)
            total += len(raw)
            require(total <= MAX_TOTAL, "Fixed original diagnostic total exceeded.")
            destination = output / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("xb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            require(read(destination) == raw, "Retained original changed on publication.")
            row = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
            rows[name] = row
            # Full originals remain in the artifact. The log representation is
            # explicit and bounded, including native stderr on first failure.
            if not name.endswith("source-before.json") and not name.endswith("source-after.json") \
                    and "/source-after-" not in name and name != "evidence/producer-api.json" \
                    and not name.endswith((".wav", ".flac")):
                shown = raw if len(raw) <= 131072 else raw[-32768:]
                if inline + len(shown) <= MAX_INLINE:
                    inline += len(shown)
                    try:
                        content = shown.decode("utf-8")
                        encoding = "EXACT_UTF8" if shown == raw else "EXPLICIT_UTF8_TAIL_32768"
                    except UnicodeDecodeError:
                        import base64
                        content = base64.b64encode(shown).decode("ascii")
                        encoding = "EXACT_RAW_BASE64" if shown == raw else "EXPLICIT_RAW_BASE64_TAIL_32768"
                    print(json.dumps({"name": name, **row, "encoding": encoding,
                                      "content": content}, ensure_ascii=True), flush=True)
        except FileNotFoundError:
            rows[name] = {"observation": "NOT_CREATED"}
        except Exception as error:
            errors.append({"name": name, "error": type(error).__name__ + ": " + str(error)[:2000]})
    receipt = {"schema": "resonance.musicgen-continuation-retention/1",
        "status": "RETAINED" if not errors else "RETENTION_FAILED", "original_files": rows,
        "bytes": total, "inline_original_bytes": inline, "errors": errors,
        "whole_product_acceptance": "NOT_INFERRED_BY_RETENTION",
        "audio_model_runtime_payloads": "NOT_SELECTED"}
    raw = (json.dumps(receipt, sort_keys=True, ensure_ascii=True, indent=2) + "\n").encode()
    with (output / "retention.json").open("xb") as stream:
        stream.write(raw)
    print(json.dumps(receipt, ensure_ascii=True, sort_keys=True), flush=True)
    require(not errors, "Some fixed original observations could not be retained.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raise SystemExit(retain(args.work, args.output))
