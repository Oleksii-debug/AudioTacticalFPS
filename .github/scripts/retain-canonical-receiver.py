"""Retain fixed core, Qwen and installed voice observations and public synthetic audio."""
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
    root = [
        "source-before.json", "source-after-receive.json", "binding.json", "producer-api.json",
        "received-core.json", "commands.json", "prepare-official-nvda.stdout.txt",
        "prepare-official-nvda.stderr.txt", "nvda-creation.log",
        "native-core.json", "installed-before.json", "installed-after.json", "desktop.json",
        "source-after-native-core.json", "nvda/result.json",
        "qwen-prepare.json", "qwen-native.json", "voice-prepare.json", "voice-native.json",
        "source-after-voice-prepare.json", "source-after-voice-native.json",
        "source-after-qwen-prepare.json", "source-after-qwen-native.json",
        "firewall-qwen-selected-fields-server-intent.json",
    ]
    for label in ("received-base-socket", "received-original-offline-install",
                  "received-installed-before", "received-installed-desktop",
                  "received-actual-nvda", "received-installed-after"):
        root.extend(label + suffix for suffix in (".stdout.txt", ".stderr.txt"))
    for operation in ("native-core", "qwen-selected-fields", "omnivoice-drafts"):
        root.extend("firewall-" + operation + "-" + suffix + ".json"
                    for suffix in ("owned", "before", "final", "always-cleanup"))
        root.append(operation + "-controller.txt")
    for folder, label in (("qwen-prepare-controller", "qwen-shipped-prepare"),
                          ("qwen-native-controller", "qwen-original-selected-fields"),
                          ("voice-prepare-controller", "voice-original-public-inputs"),
                          ("voice-native-controller", "voice-original-saved-drafts")):
        root.append(folder + "/commands.json")
        root.extend(folder + "/" + label + suffix for suffix in (".stdout.txt", ".stderr.txt"))
    root.extend("voice-prepare-controller/voice-installed-local-prepare" + suffix
                for suffix in (".stdout.txt", ".stderr.txt"))
    paths = ["evidence/" + name for name in root]
    paths.extend(("native-core-plan.json", "qwen-selected-fields-plan.json", "omnivoice-drafts-plan.json"))
    for phase in ("prepare", "qualify"):
        paths.extend("qwen-selected/selected-fields-" + phase + "/" + name
                     for name in ("qualification.json", "source-before.json", "source-after.json"))
    paths.append("qwen-selected/selected-fields-prepare/prepared-runtime-manifest.json")
    names = ["native-owner.json", "native-output.bin", "native-rule-request.json",
             "native-rule-response.json", "native-rule-stdout.txt", "native-rule-stderr.txt",
             "external-socket-before.json", "external-socket-after.json"]
    for locale in ("en", "uk"):
        names.extend(locale + suffix for suffix in
                     ("-request.json", "-response.bin", "-result.json", "-project.json", "-job.json"))
    paths.extend("qwen-selected/selected-fields-qualify/" + name for name in names)
    paths.extend("voice-selected/" + name for name in (
        "input-observations/voice-inputs.json", "toolkit/toolkit.json", "ffmpeg/ffmpeg-runtime.json"))
    for phase in ("prepare", "qualify"):
        paths.extend("voice-selected/voice-" + phase + "/" + name
                     for name in ("qualification.json", "source-before.json", "source-after.json"))
    voice = ["original-qwen-qualification.json", "external-socket-before.json",
             "external-socket-after.json", "reader.wav"]
    for locale in ("en", "uk"):
        voice.extend("original-" + locale + "-" + name + ".json" for name in ("project", "job"))
        voice.extend(locale + suffix for suffix in (
            "-voice-plan.json", "-voice-project.json", "-complete.json", "-timeline.json",
            "-master.wav", "-master.flac"))
    labels = ("en-studio", "en-studio-cached", "uk-studio", "uk-studio-cached",
              "reader", "reader-en-refused", "reader-stop")
    for label in labels:
        voice.append(label + "-native.json")
        if label in labels[:4]:
            voice.append(label + "-broker.json")
        for ordinal in range(1, 5):
            voice.extend(label + "-" + str(ordinal) + suffix
                         for suffix in ("-request.json", "-stdout.bin", "-stderr.bin"))
    paths.extend("voice-selected/voice-qualify/" + name for name in voice)
    require(len(paths) == len(set(paths)) and len(paths) < 256, "Ambiguous fixed diagnostic inventory.")
    return tuple(paths)


def retain(work, output):
    temporary = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    require(work.absolute() == temporary / "resonance-canonical-receiver"
            and output.absolute() == temporary / "canonical-receiver-retained"
            and not os.path.lexists(output), "Use only the fresh fixed disposable retention path.")
    ordinary(temporary, True)
    output.mkdir()
    total = inline = 0
    rows, errors = {}, []
    for name in fixed_records():
        path = work / name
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
    receipt = {"schema": "resonance.canonical-receiver-retention/1",
        "status": "RETAINED" if not errors else "RETENTION_FAILED", "original_files": rows,
        "bytes": total, "inline_original_bytes": inline, "errors": errors,
        "whole_product_acceptance": "NOT_INFERRED_BY_RETENTION"}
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
