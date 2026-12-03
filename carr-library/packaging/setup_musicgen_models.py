"""Explicit MusicGen model setup using the installed Resonance controller.

Copy the complete reviewed code companion into a new external directory, acquire
the six exact model assets after consent, and seal the existing application
manifest. This helper never executes the music runtime or registers a profile.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import struct
import sys
import tempfile
import time
import urllib.parse
import urllib.request

from carr_library.audio import model_manifest
from carr_library.audio.jobs import checked_directory, file_identity, verified_reader
from carr_library.audio.music import MUSICGEN_SOURCE
from carr_library.file_publication import publish_directory_no_replace
from carr_library.installation_lease import installed_entrypoint, plain

HERE = Path(__file__).absolute().parent
SUPPORT = HERE / "musicgen-setup"
LOCK_SHA256 = "104a6d5d6736f636503dbf4676c16e5979bbe3c4db41acdb3cf29931ecda212a"
AUDIOCRAFT_REVISION = "896ec7c47f5e5d1e5aa1e4b260c4405328bf009d"
PACKAGE_TREE = "5d0a93d140b19c73053d8ea4d22b699a7ddb8a90"
MODEL_REVISION = "4c8334b02c6ec4e8664a91979669a501ec497792"
T5_REVISION = "a9723ea7f1b39c1eae772870f3b547bf6ef7e6c1"
PROFILE_VERSION = "1.4.0a2+resonance.896ec7c47f5e"
PROFILE_PATH = ("runtime/Lib/site-packages/carr_audiocraft_inference-"
                + PROFILE_VERSION + ".dist-info/carr-inference-profile.json")
MAX_SMALL = 128 * 1024
MAX_CODE_BYTES = 12 * 1024**3
RESERVE = 512 * 1024**2
DOWNLOAD_HOSTS = frozenset(("huggingface.co", "us.aws.cdn.hf.co", "cas-bridge.xethub.hf.co"))


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError("MusicGen setup cancelled.")


def _decode(raw):
    def unique(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate setup manifest field.")
            result[key] = value
        return result
    def constant(value):
        raise ValueError("Nonfinite setup manifest value.")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=constant)


def _read(path, maximum=MAX_SMALL):
    info = plain(path)
    if info.st_nlink != 1 or not 0 < info.st_size <= maximum:
        raise ValueError("Use a bounded independent setup record.")
    with verified_reader(path) as stream:
        data = stream.read(maximum + 1)
    if len(data) != info.st_size:
        raise ValueError("The setup record changed while reading.")
    return data


def inputs():
    raw = _read(SUPPORT / "source-lock.json")
    if hashlib.sha256(raw).hexdigest() != LOCK_SHA256:
        raise ValueError("The reviewed MusicGen source lock changed.")
    lock = _decode(raw)
    if (MUSICGEN_SOURCE != AUDIOCRAFT_REVISION
            or lock["audiocraft_revision"] != AUDIOCRAFT_REVISION
            or lock["model_revision"] != MODEL_REVISION
            or lock["t5_revision"] != T5_REVISION
            or lock["schema"] != "resonance.musicgen-assets/1"):
        raise ValueError("The installed MusicGen adapter differs from this profile.")
    for name, row in lock["notices"].items():
        data = _read(SUPPORT / name)
        if len(data) != row["bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError("An original model license or model card changed.")
    return lock, raw


def _windows():
    if (sys.platform != "win32" or struct.calcsize("P") != 8
            or sys.version_info[:3] != (3, 11, 18)
            or not sys.flags.isolated or not sys.dont_write_bytecode):
        raise ValueError("Use the installed Windows x64 CPython 3.11.18 controller through the supplied command.")


def _inventory(root, expected, cancelled):
    actual = model_manifest._complete_inventory(root, root.parent / ".resonance-no-manifest-exclusion", cancelled=cancelled)
    if actual != set(expected):
        raise ValueError("The code companion contains missing or unlisted files.")


def _code(companion, lock, cancelled, *, installed=False):
    companion = checked_directory(companion)
    root = companion if installed else checked_directory(companion / "code")
    receipt = companion / "model-setup/runtime-code.json" if installed else companion / "runtime-code.json"
    raw = _read(receipt, model_manifest.MAX_MODEL_MANIFEST_BYTES)
    record = _decode(raw)
    if (not isinstance(record, dict) or record.get("schema") != "resonance.musicgen-code/1"
            or record.get("platform") != "win_amd64" or record.get("python") != "3.11.18"
            or record.get("audiocraft_revision") != AUDIOCRAFT_REVISION
            or not isinstance(record.get("source_commit"), str)
            or not re.fullmatch(r"[0-9a-f]{40}", record["source_commit"])):
        raise ValueError("Choose the reviewed Windows MusicGen code companion.")
    files = record.get("files")
    if (not isinstance(files, dict) or not 2 <= len(files) <= model_manifest.MAX_MODEL_FILES - 32
            or "runtime/python.exe" not in files or PROFILE_PATH not in files):
        raise ValueError("The code companion has no complete supported interpreter/profile.")
    seen, total = set(), 0
    model_paths = {row["destination"] for row in lock["assets"]}
    for name, row in files.items():
        model_manifest._relative(name)
        folded = name.casefold()
        if (folded in seen or name in model_paths or name == "local-model.json"
                or name.startswith("model-setup/")
                or not isinstance(row, dict) or set(row) != {"bytes", "sha256"}
                or type(row["bytes"]) is not int or row["bytes"] < 0
                or not isinstance(row["sha256"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"])):
            raise ValueError("The code inventory is invalid or includes model payloads.")
        seen.add(folded)
        total += row["bytes"]
        if total > MAX_CODE_BYTES:
            raise ValueError("The code companion exceeds its explicit byte allowance.")
    if not installed:
        _inventory(root, files, cancelled)
    profile_raw = _read(root / PROFILE_PATH)
    if hashlib.sha256(profile_raw).hexdigest() != files[PROFILE_PATH]["sha256"]:
        raise ValueError("The inference profile differs from the complete code inventory.")
    profile = _decode(profile_raw)
    if (profile.get("schema") != "resonance.audiocraft-inference-profile/1"
            or profile.get("source_revision") != AUDIOCRAFT_REVISION
            or profile.get("source_package_tree") != PACKAGE_TREE
            or profile.get("distribution") != {"name": "carr-audiocraft-inference", "version": PROFILE_VERSION}
            or profile.get("omitted_requirements") != ["pesq"]
            or profile.get("package_source_modified") is not False):
        raise ValueError("The runtime does not contain the reviewed explicit inference profile.")
    return root, record, raw


def _output(value, companion):
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Choose an absolute local destination without parent traversal.")
    path = model_manifest.local_path(path, must_exist=False)
    companion = model_manifest.local_path(companion)
    prefix = Path(sys.prefix)
    installed = model_manifest.local_path(prefix.parent if prefix.name == ".venv" else prefix)
    if (path.is_relative_to(companion) or companion.is_relative_to(path)
            or path.is_relative_to(installed) or installed.is_relative_to(path)):
        raise ValueError("Keep the model destination separate from the code companion and application.")
    if os.path.lexists(path):
        raise FileExistsError("The model destination already exists. Use Verify or choose a new folder.")
    return path


def _copy(source, destination, row, cancelled):
    _cancel(cancelled)
    source = model_manifest.local_path(source)
    before = plain(source)
    if before.st_nlink != 1 or before.st_size != row["bytes"]:
        raise ValueError("A source file differs from the exact independent-file inventory.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    digest, count = hashlib.sha256(), 0
    with verified_reader(source, expected_identity=file_identity(before)) as incoming, destination.open("xb") as outgoing:
        for block in iter(lambda: incoming.read(1024 * 1024), b""):
            _cancel(cancelled)
            count += len(block)
            if count > row["bytes"]:
                raise ValueError("A source file exceeded its reviewed size.")
            digest.update(block)
            outgoing.write(block)
        outgoing.flush()
        os.fsync(outgoing.fileno())
    if count != row["bytes"] or digest.hexdigest() != row["sha256"] or plain(source).st_nlink != 1:
        raise ValueError("A source file failed its exact byte identity check.")
    _cancel(cancelled)


def _url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname not in DOWNLOAD_HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError("The fixed model download left its reviewed HTTPS hosts.")
    return value


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections, max_repeats = 4, 2

    def redirect_request(self, request, fp, code, message, headers, newurl):
        _url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def _download(row, path, cancelled, *, on_progress=lambda received, total: None):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirects(),
        urllib.request.HTTPSHandler(context=context))
    request = urllib.request.Request(_url(row["url"]), headers={
        "Accept-Encoding": "identity", "User-Agent": "Resonance-explicit-MusicGen-setup/1"})
    deadline, count, reported, digest = time.monotonic() + 3600, 0, 0, hashlib.sha256()
    _cancel(cancelled)
    path.parent.mkdir(parents=True, exist_ok=True)
    with opener.open(request, timeout=30) as response, path.open("xb") as output:
        _url(response.geturl())
        if response.status != 200 or response.headers.get("Content-Encoding", "identity") != "identity":
            raise ValueError("The model download is not a complete identity response.")
        length = response.headers.get("Content-Length")
        if length is not None and (not length.isdecimal() or int(length) != row["bytes"]):
            raise ValueError("The model response has a different declared size.")
        while True:
            _cancel(cancelled)
            if time.monotonic() >= deadline:
                raise TimeoutError("The model download exceeded its time allowance.")
            block = response.read1(min(1024**2, row["bytes"] - count + 1))
            if not block:
                break
            count += len(block)
            if count > row["bytes"] or shutil.disk_usage(path.parent).free < RESERVE:
                raise OSError("The model download exceeded its size or free-space allowance.")
            output.write(block)
            digest.update(block)
            if count - reported >= 32 * 1024**2 or count == row["bytes"]:
                on_progress(count, row["bytes"])
                reported = count
        output.flush()
        os.fsync(output.fileno())
    _cancel(cancelled)
    if count != row["bytes"] or digest.hexdigest() != row["sha256"]:
        raise ValueError("The model download failed its exact byte identity check.")


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if _read(path, max(MAX_SMALL, len(data))) != data:
            raise FileExistsError("An existing cache marker differs from this exact model.")
        return
    with path.open("xb") as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())


def _manifest(files):
    return {"schema_version": 1, "engine": "musicgen", "model_id": "facebook/musicgen-small",
        "revision": MODEL_REVISION, "license": "CC-BY-NC-4.0", "files": files,
        "license_accepted": True, "trusted_weights": True, "personal_noncommercial": True,
        "settings": {"source_revision": AUDIOCRAFT_REVISION, "device": "cpu",
                     "python": "runtime/python.exe", "timeout_seconds": 3600}}


def plan(companion):
    lock, _ = inputs()
    root, code, _ = _code(companion, lock, lambda: False)
    model_bytes = sum(row["bytes"] for row in lock["assets"])
    code_bytes = sum(row["bytes"] for row in code["files"].values())
    return {"action": "PLAN_ONLY", "model": "facebook/musicgen-small", "model_revision": MODEL_REVISION,
        "download_bytes": model_bytes, "code_bytes": code_bytes,
        "free_bytes_required": model_bytes + code_bytes + RESERVE,
        "model_license": "CC-BY-NC-4.0", "profile": "personal noncommercial / Windows x64 CPU",
        "inference": "NOT_RUN", "registered": False}


def prepare(companion, output, *, accepted=False, assets=None,
            cancelled=lambda: False, on_status=lambda message: None):
    if accepted is not True:
        raise ValueError("Explicit model-license, personal noncommercial and trusted-checkpoint consent is required.")
    _windows()
    lock, lock_raw = inputs()
    code_root, code, code_raw = _code(companion, lock, cancelled)
    output = _output(output, companion)
    assets = None if assets is None else checked_directory(assets)
    checked_directory(output.parent, create=True)
    required = sum(row["bytes"] for row in lock["assets"]) + sum(row["bytes"] for row in code["files"].values()) + RESERVE
    if shutil.disk_usage(output.parent).free < required:
        raise OSError("Insufficient free space for the complete code, models and reserve.")
    with tempfile.TemporaryDirectory(prefix=".musicgen-prepare-", dir=output.parent) as temporary:
        stage = Path(temporary) / "prepared"
        stage.mkdir(mode=0o700)
        for index, (name, row) in enumerate(sorted(code["files"].items()), 1):
            if index == 1 or index % 256 == 0:
                on_status("Копіювання й перевірка компонентів / Copying and verifying code: " + str(index))
            _copy(code_root / name, stage / name, row, cancelled)
        _inventory(code_root, code["files"], cancelled)
        if _read(Path(companion) / "runtime-code.json", model_manifest.MAX_MODEL_MANIFEST_BYTES) != code_raw:
            raise ValueError("The code receipt changed during setup.")
        _write(stage / "model-setup/runtime-code.json", code_raw)
        _write(stage / "model-setup/source-lock.json", lock_raw)
        for name, row in lock["notices"].items():
            _copy(SUPPORT / name, stage / "model-setup/notices" / name, row, cancelled)
        for index, row in enumerate(lock["assets"], 1):
            _cancel(cancelled)
            on_status("Модель / Model " + str(index) + " / " + str(len(lock["assets"])) + ": " + row["file"])
            target = stage / row["destination"]
            if assets is None:
                _download(row, target, cancelled, on_progress=lambda received, total:
                    on_status("Завантаження / Download " + str(index) + " / " + str(len(lock["assets"]))
                              + ": " + str(received * 100 // total) + "%"))
            else:
                relative = "t5/" + row["file"] if row["repository"] == "google-t5/t5-base" else row["file"]
                _copy(assets / relative, target, row, cancelled)
        _write(stage / "hf-cache/hub/models--t5-base/refs/main", T5_REVISION.encode("ascii"))
        _write(stage / "hf-cache/hub/version.txt", b"1")
        found = model_manifest._complete_inventory(stage, stage / "local-model.json", cancelled=cancelled)
        if len(found) > model_manifest.MAX_MODEL_FILES:
            raise ValueError("The complete model exceeds the application file allowance.")
        on_status("Перевірка всіх установлених файлів / Verifying every installed file")
        files = {name: model_manifest._digest_snapshot(stage / name, cancelled=cancelled,
                 expected_root=stage, require_unlinked=True)[0] for name in sorted(found)}
        raw = (json.dumps(_manifest(files), sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        if len(raw) > model_manifest.MAX_MODEL_MANIFEST_BYTES:
            raise ValueError("The complete model manifest exceeds the application allowance.")
        _write(stage / "local-model.json", raw)
        checked = model_manifest.LocalModelManifest.load(stage / "local-model.json", engine="musicgen")
        checked.verify(require_complete=True, require_unlinked=True, cancelled=cancelled)
        _cancel(cancelled)
        publish_directory_no_replace(stage, output)
    return {"status": "PREPARED", "manifest": str(output / "local-model.json"),
            "files": len(files), "inference": "NOT_RUN", "registered": False}


def verify(path):
    manifest = model_manifest.LocalModelManifest.load(path, engine="musicgen")
    if (manifest.model_id != "facebook/musicgen-small" or manifest.revision != MODEL_REVISION
            or manifest.settings != _manifest({})["settings"]):
        raise ValueError("Choose the model prepared by this exact MusicGen setup.")
    lock, raw = inputs()
    recorded = _read(manifest.root / "model-setup/source-lock.json")
    if recorded != raw:
        raise ValueError("The installed model source record differs from this profile.")
    _, code, code_raw = _code(manifest.root, lock, lambda: False, installed=True)
    listed = dict(manifest.files)
    expected = {name: row["sha256"] for name, row in code["files"].items()}
    expected.update({row["destination"]: row["sha256"] for row in lock["assets"]})
    expected.update({"model-setup/notices/" + name: row["sha256"] for name, row in lock["notices"].items()})
    expected["model-setup/source-lock.json"] = hashlib.sha256(raw).hexdigest()
    expected["model-setup/runtime-code.json"] = hashlib.sha256(code_raw).hexdigest()
    expected["hf-cache/hub/models--t5-base/refs/main"] = hashlib.sha256(T5_REVISION.encode("ascii")).hexdigest()
    expected["hf-cache/hub/version.txt"] = hashlib.sha256(b"1").hexdigest()
    if listed != expected:
        raise ValueError("The exact reviewed code, model assets or original notices differ from this manifest.")
    result = manifest.verify(require_complete=True, require_unlinked=True)
    return {"status": "VERIFIED", "manifest": str(manifest.path), "verification": result,
            "inference": "NOT_RUN", "registered": False}


def _default_root():
    base = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    return base / "Resonance" / "Models" / "MusicGen-Small-CPU"


@installed_entrypoint
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--companion", type=Path, required=True)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--interactive", action="store_true")
    action.add_argument("--prepare", action="store_true")
    action.add_argument("--verify", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--assets", type=Path, help="Optional already acquired assets; no network is used.")
    parser.add_argument("--accept-personal-noncommercial", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.verify is not None:
            result = verify(args.verify)
        elif not (args.interactive or args.prepare):
            result = plan(args.companion)
        else:
            output = args.output or _default_root()
            accepted = args.accept_personal_noncommercial
            if args.interactive:
                info = plan(args.companion)
                print("MusicGen Small — локальна генерація музики / local music generation")
                print("Обсяг моделей / Model size: " + format(info["download_bytes"] / 1024**3, ".2f") + " GiB.")
                print("Вільне місце / Free space required: " + format(info["free_bytes_required"] / 1024**3, ".2f") + " GiB.")
                print("Моделі MusicGen: CC-BY-NC-4.0. Лише особисте некомерційне використання.")
                print("Підтвердження стосується умов моделей і довіри саме до вказаних контрольних точок.")
                print("MusicGen weights: CC-BY-NC-4.0. Personal noncommercial use; accept these exact trusted checkpoints.")
                print("Ліцензії / Licenses: " + str(SUPPORT))
                value = input("Нова папка моделі / New model folder\n[" + str(output) + "]\n> ").strip()
                if value:
                    output = Path(value)
                if (output / "local-model.json").is_file():
                    result = verify(output / "local-model.json")
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                    return 0
                accepted = input("Прийняти умови та встановити? / Accept and prepare? Enter YES: ").strip() == "YES"
                if not accepted:
                    print("Скасовано / Cancelled.")
                    return 0
            result = prepare(args.companion, output, accepted=accepted, assets=args.assets,
                             on_status=lambda text: print(text, flush=True))
            print("Готовий файл профілю / Ready model manifest: " + result["manifest"])
            print("У Резонансі виберіть MusicGen і цей local-model.json. / Select MusicGen and this local-model.json in Resonance.")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except EOFError:
        print("Скасовано / Cancelled.")
        return 0
    except (KeyboardInterrupt, InterruptedError):
        print("\nЗупинено / Stopped. The selected destination was not replaced.", file=sys.stderr)
        return 130
    except Exception as error:
        print("Не виконано / Not completed: " + type(error).__name__ + ": " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
