"""Assemble an owner-local Windows Hy-MT3 companion from pinned original inputs.

The model, llama.cpp, CPython and C++ inputs are supplied as local files. This
reuses the existing immutable staging, native supplement and publication code;
it neither downloads nor runs a model and never publishes a binary archive.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
from io import BytesIO
import json
from pathlib import Path
import stat
import tarfile
import tempfile
from zipfile import ZipFile

import zstandard

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


COMMON = _module("hymt_existing_companion_builder", HERE / "build_supplied_asr_companion.py")
PREPARE_NATIVE = _module("hymt_existing_native_preparer", HERE / "prepare_native_runtime.py")
CONTROLLER = _module("hymt_owner_verifier", PROJECT / "scripts/hymt_companion.py")

from carr_library.audio.model_manifest import _complete_inventory, _digest_snapshot, _relative, local_path

INPUT_LOCK = HERE / "hymt-owner-inputs.json"
LAUNCHER = PROJECT / "scripts/hymt_companion.py"
PROCESS_HELPER = PROJECT / "scripts/windows_companion_process.py"
MAX_BYTES = 8 * 1024**3


def _read_lock():
    raw = COMMON._snapshot(INPUT_LOCK, 128 * 1024)
    if hashlib.sha256(raw).hexdigest() != CONTROLLER.INPUT_LOCK_SHA256:
        raise ValueError("The reviewed Hy-MT3 input record changed.")
    return raw, json.loads(raw.decode("utf-8"))


def _blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def _source(path, target, expected_blob):
    raw = COMMON._snapshot(path, 2 * 1024**2)
    if _blob(raw) != expected_blob:
        raise ValueError("The retained product source changed: " + path.name)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as stream:
        stream.write(raw)
    return hashlib.sha256(raw).hexdigest()


def _stage_server(archive_path, destination, lock):
    """Extract only the exact thirty-six original pinned release members."""
    pin = lock["runtime"]
    raw = COMMON._snapshot(archive_path, pin["bytes"])
    if len(raw) != pin["bytes"] or hashlib.sha256(raw).hexdigest() != pin["sha256"]:
        raise ValueError("The llama.cpp archive differs from the official pinned asset.")
    with ZipFile(BytesIO(raw)) as archive:
        members = archive.infolist()
        if (len(members) != len(pin["files"])
                or {item.filename for item in members} != set(pin["files"])
                or len({item.filename.casefold() for item in members}) != len(members)):
            raise ValueError("The original llama.cpp archive inventory changed.")
        destination.mkdir()
        for item in members:
            relative = _relative(item.filename)
            record = pin["files"][item.filename]
            mode = stat.S_IFMT(item.external_attr >> 16)
            if (len(relative.parts) != 1 or item.orig_filename != item.filename
                    or item.is_dir() or item.flag_bits & 1
                    or (item.create_system == 3 and mode not in (0, stat.S_IFREG))
                    or item.file_size != record["bytes"]):
                raise ValueError("The original llama.cpp member is not an admitted regular file.")
            data = archive.read(item)
            if len(data) != record["bytes"] or hashlib.sha256(data).hexdigest() != record["sha256"]:
                raise ValueError("An original llama.cpp file changed.")
            with (destination / item.filename).open("xb") as stream:
                stream.write(data)
    return {"archive_sha256": pin["sha256"], "files": len(pin["files"])}


def _extra_native(package, destination, lock):
    """Reuse the independently pinned app-local DLL; the native profile stays exact."""
    pin, extra = lock["native_package"], lock["native_extra"]
    raw = COMMON._snapshot(package, pin["bytes"])
    if len(raw) != pin["bytes"] or hashlib.sha256(raw).hexdigest() != pin["sha256"]:
        raise ValueError("The native source archive differs from the already reviewed package.")
    found = None
    with ZipFile(BytesIO(raw)) as archive:
        count = total = 0
        for item in archive.infolist():
            if not item.filename.endswith(".tar.zst"):
                continue
            with archive.open(item) as compressed, zstandard.ZstdDecompressor().stream_reader(compressed) as stream:
                with tarfile.open(fileobj=stream, mode="r|") as source:
                    for member in source:
                        count += 1
                        total += member.size
                        if count > 10000 or total > 64 * 1024**2:
                            raise ValueError("The native source archive exceeds its extraction allowance.")
                        if member.name != extra["path"]:
                            continue
                        if found is not None or not member.isfile() or member.size != extra["bytes"]:
                            raise ValueError("The original Hy-MT3 C++ dependency is ambiguous or invalid.")
                        found = source.extractfile(member).read(extra["bytes"] + 1)
    if (found is None or len(found) != extra["bytes"]
            or hashlib.sha256(found).hexdigest() != extra["sha256"]):
        raise ValueError("The original Hy-MT3 C++ dependency differs from its fixed identity.")
    COMMON.NATIVE._pe_x64_bytes(found)
    with (destination / extra["destination"]).open("xb") as stream:
        stream.write(found)
    return {"archive_sha256": pin["sha256"], **extra}


def _retained_source(product_root, name):
    # The component keeps its exact qualified support; the current application
    # may independently fix publication or staging supervision on the host.
    if name in ("audio/jobs.py", "audio/capture_process.py", "audio/model_manifest.py"):
        retained = HERE / "qwen-retained-support" / name
        if retained.exists() or retained.is_symlink():
            return retained
    # Shipped recipes already carry the same pinned bytes in retained-product.
    return product_root / "src/carr_library" / name


def _stage_model(model, destination, lock):
    model = local_path(model)
    pins = lock["model"]["files"]
    if _complete_inventory(model, model / ".not-a-manifest", cancelled=lambda: False) != set(pins):
        raise ValueError("Supply exactly the one original pinned Hy-MT3 GGUF file.")
    for name, pin in sorted(pins.items()):
        _relative(name)
        count = COMMON._copy(model / name, destination / name, pin["sha256"], maximum=pin["bytes"])
        if count != pin["bytes"]:
            raise ValueError("A Hy-MT3 model size differs from the pinned original.")
    if _complete_inventory(model, model / ".not-a-manifest", cancelled=lambda: False) != set(pins):
        raise ValueError("The Hy-MT3 input directory changed during assembly.")


def build(*, product_root, python_archive, server_archive, native_package, model,
          output, accept_model_license=False, trust_reviewed_runtime=False):
    if accept_model_license is not True or trust_reviewed_runtime is not True:
        raise ValueError("Review and explicitly accept the model license and pinned executable inputs.")
    output = local_path(output, must_exist=False)
    if output.exists():
        raise FileExistsError(output)
    if output.is_relative_to(PROJECT.parent) or not output.parent.is_dir():
        raise ValueError("Choose a new external companion directory with an existing local parent.")
    product_root = local_path(product_root)
    for value in (python_archive, server_archive, native_package, model, product_root):
        source = local_path(value)
        if (source.is_relative_to(output)
                or output.is_relative_to(source if source.is_dir() else source.parent)):
            raise ValueError("Keep companion output separate from each admitted input directory.")
    lock_raw, lock = _read_lock()
    python_raw = COMMON._snapshot(COMMON.PYTHON_PIN, 128 * 1024)
    python_pin = json.loads(python_raw.decode("utf-8"))
    if python_pin["download"]["sha256"] != lock["python_archive_sha256"]:
        raise ValueError("The pinned standalone Python source changed.")
    if COMMON.NATIVE.SOURCE_LOCK_SHA256 != lock["native_source_lock_sha256"]:
        raise ValueError("The unchanged native supplement source lock changed.")
    launcher_raw = COMMON._snapshot(LAUNCHER, 512 * 1024)
    helper_raw = COMMON._snapshot(PROCESS_HELPER, 128 * 1024)
    if _blob(helper_raw) != lock["process_helper_blob"]:
        raise ValueError("The shared native ownership primitive changed.")
    license_raw = COMMON._snapshot(HERE / "hymt-notices/llama.cpp-LICENSE.txt", 65536)
    if hashlib.sha256(license_raw).hexdigest() != CONTROLLER.LLAMA_LICENSE_SHA256:
        raise ValueError("The original llama.cpp license changed.")
    model_license = COMMON._snapshot(HERE / "hymt-notices/Hy-MT3-LICENSE.txt", 32768)
    if (len(model_license) != lock["model"]["license_bytes"]
            or hashlib.sha256(model_license).hexdigest() != lock["model"]["license_sha256"]
            or lock["model"]["license_sha256"] != CONTROLLER.MODEL_LICENSE_SHA256):
        raise ValueError("The exact original Hy-MT3 model license changed.")
    with tempfile.TemporaryDirectory(prefix="hymt-owner-", dir=output.parent) as temporary:
        scratch = Path(temporary)
        stage = scratch / "companion"
        records = stage / "provenance"
        records.mkdir(parents=True)
        native_snapshot = scratch / "vc14.conda"
        COMMON._copy(native_package, native_snapshot, lock["native_package"]["sha256"],
                     maximum=lock["native_package"]["bytes"])
        native = scratch / "native-runtime"
        PREPARE_NATIVE.prepare(native_snapshot, native)
        native_admission = COMMON.NATIVE.verify_native_runtime(native)
        python_snapshot = scratch / "python.tar.gz"
        COMMON._copy(python_archive, python_snapshot, lock["python_archive_sha256"],
                     maximum=512 * 1024**2)
        runtime = COMMON._extract_python(python_snapshot, scratch / "unpacked")
        native_report = COMMON._stage_native_runtime(native, runtime, records / "native-runtime", native_admission)
        COMMON.BUNDLE.publish_bundle(runtime, stage / "runtime")
        runtime = stage / "runtime"
        runtime_report = _stage_server(server_archive, stage / "server", lock)
        # Original C++ dependencies are app-local to this child executable.
        # The interpreter's own VCRUNTIME files are copied without replacement.
        for name, checksum in COMMON.NATIVE.HOST_DLLS.items():
            COMMON._copy(runtime / name, stage / "server" / name, checksum,
                         maximum=COMMON.NATIVE.MAX_BYTES)
        for name, (_size, checksum) in COMMON.NATIVE.DLLS.items():
            COMMON._copy(native / "bin" / name, stage / "server" / name, checksum,
                         maximum=COMMON.NATIVE.MAX_BYTES)
        extra = _extra_native(native_snapshot, stage / "server", lock)
        _stage_model(model, stage / "model", lock)
        retained_sources = {}
        for name, blob in sorted(lock["support_blobs"].items()):
            _relative(name)
            destination = "support/carr_library/" + name
            retained_sources[destination] = _source(
                _retained_source(product_root, name), stage / destination, blob)
        (stage / "hymt_companion.py").write_bytes(launcher_raw)
        (stage / "windows_companion_process.py").write_bytes(helper_raw)
        (records / "hymt-owner-inputs.json").write_bytes(lock_raw)
        (records / "windows-python.json").write_bytes(python_raw)
        COMMON._json(records / "retained-product-source.json", retained_sources)
        (stage / "notices").mkdir()
        (stage / "notices/llama.cpp-LICENSE.txt").write_bytes(license_raw)
        (stage / "notices/Hy-MT3-LICENSE.txt").write_bytes(model_license)
        for source in sorted((HERE / "runtime-notices").iterdir()):
            raw = COMMON._snapshot(source, 4 * 1024**2)
            target = stage / "notices/python" / source.name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        (stage / "StartTranslation.cmd").write_bytes(
            b'@echo off\r\nsetlocal\r\n"%~dp0runtime\\python.exe" -I -B -X utf8 "%~dp0hymt_companion.py" start\r\nexit /b %errorlevel%\r\n')
        (stage / "READ-ME-UK.txt").write_text(
            "Локальний перекладач Hy-MT3 для «Резонансу»\n\n"
            "Зберігайте всю папку разом. StartTranslation.cmd запускає власний локальний сервер.\n"
            "Адреса: http://127.0.0.1:18090\n"
            "Модель: hy-mt3-7b-q4_k_m\n"
            "У підключеннях виберіть Hy-MT3, локальний переклад, цю адресу та модель.\n"
            "Ключ API не потрібен. Кожний переклад окремо погоджується у «Резонансі».\n"
            "Пакет не надає дозволу на інші дії й не змінює відповідь моделі.\n\n"
            "Щоб завершити роботу, поверніться у вікно запуску та натисніть Enter або Ctrl+C.\n"
            "Завершуються лише процеси, створені цим запуском. Зайнятий чужим сервером порт\n"
            "спричиняє відмову; наявний процес не зупиняється і не використовується.\n"
            "Тимчасові файли та журнали залишаються поза незмінною папкою пакета.\n\n"
            "Модель Tencent Hy-MT3 постачається за Apache-2.0; точний оригінальний текст\n"
            "збережено у notices/Hy-MT3-LICENSE.txt. Оригінальні повідомлення llama.cpp,\n"
            "Python і нативних залежностей також залишаються у пакеті.\n"
            "Це локальне складання з перевірених оригіналів. Готовність файлів не підтверджує\n"
            "якість перекладу або допуск пакета до встановленої програми. Допуск повного\n"
            "пакета та фактичні перевірки зберігаються окремо.\n",
            encoding="utf-8")
        COMMON._json(records / "preparation.json", {
            "schema": "resonance-hymt3-preparation/1", "status": "PREPARED",
            "launch_profile": CONTROLLER.LAUNCH_PROFILE,
            "controller_git_blob": _blob(launcher_raw),
            "component_source_base": lock["product_sha"],
            "product_support_sha": lock["support_source_sha"], "runtime": runtime_report,
            "runtime_source_commit": lock["runtime"]["source_commit"],
            "runtime_inventory_observation": lock["runtime"]["inventory_observation"],
            "python_archive_sha256": lock["python_archive_sha256"],
            "model_repository": lock["model"]["repository"], "model_revision": lock["model"]["revision"],
            "model_license": {
                "source": lock["model"]["license_source"], "bytes": len(model_license),
                "sha256": lock["model"]["license_sha256"],
                "observation": lock["model"]["license_observation"],
            },
            "native_runtime": native_report, "native_extra": extra,
            "native_binary_modification": "NONE",
            "windows_execution": "NOT_RUN", "semantic_acceptance": "NOT_RUN",
            "native_egress_enforcement": "NOT_ATTESTED",
            "distribution": "NOT_CLEARED", "api_loaded_weight_attestation": "NOT_ATTESTED",
        })
        manifest = stage / CONTROLLER.MANIFEST
        names = _complete_inventory(stage, manifest, cancelled=lambda: False)
        files = {name: _digest_snapshot(stage / name, require_unlinked=True)[0] for name in sorted(names)}
        COMMON._json(manifest, {
            "schema": CONTROLLER.MANIFEST_SCHEMA, "product_sha": lock["product_sha"],
            "launch_profile": CONTROLLER.LAUNCH_PROFILE,
            "runtime_revision": lock["runtime"]["revision"],
            "model_repository": lock["model"]["repository"], "model_revision": lock["model"]["revision"],
            "files": files, "license_accepted": True, "trusted_runtime": True,
            "distribution": "owner-local-only",
        })
        receipt = CONTROLLER.verify(stage)
        COMMON.BUNDLE.publish_bundle(stage, output)
    return {"status": "PREPARED", "output": str(output), **receipt,
            "windows_execution": "NOT_RUN", "semantic_acceptance": "NOT_RUN"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("product-root", "python-archive", "server-archive", "native-package", "model", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--accept-model-license", action="store_true")
    parser.add_argument("--trust-reviewed-runtime", action="store_true")
    print(json.dumps(build(**vars(parser.parse_args(argv))), ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
