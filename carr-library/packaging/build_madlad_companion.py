"""Assemble one private Windows MADLAD companion from the admitted local inputs.

No model inference or executable installation is performed by this builder.
The service and the process-family/file admission primitives are copied unchanged
from their fixed companion snapshot, independently of later application changes.
Model weights and generated companions stay outside Git.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


COMMON = _module("madlad_common_companion_builder", HERE / "build_supplied_asr_companion.py")
from carr_library.audio.model_manifest import (
    _complete_inventory, _digest_snapshot, _relative, _unique_object, local_path,
)

INPUT_LOCK = HERE / "madlad-owner-inputs.json"
WHEEL_LOCK = HERE / "windows-madlad-cp311.lock"
LAUNCHER = PROJECT / "scripts/madlad_companion.py"
MAX_BYTES = 8 * 1024**3


def _git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def _read_lock():
    raw = COMMON._snapshot(INPUT_LOCK, 128 * 1024)
    lock = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    if lock["schema"] != "resonance-madlad-owner-inputs/1":
        raise ValueError("Unsupported owner companion input lock.")
    if set(lock["wheels"]) != {"ctranslate2", "sentencepiece", "numpy", "pyyaml"}:
        raise ValueError("The reviewed inference wheel closure changed.")
    return raw, lock


def _checked_source(path, expected_blob):
    raw = COMMON._snapshot(path, 2 * 1024**2)
    if _git_blob(raw) != expected_blob:
        raise ValueError("The retained product source differs from its reviewed blob: " + path.name)
    return raw


def _support_source(product_root, name):
    # Current source checkouts carry the exact original component files. The
    # sealed installed builder keeps those same bytes in its original src layout.
    retained = product_root / "packaging/madlad-support/carr_library"
    if retained.exists() or retained.is_symlink():
        return local_path(retained / name)
    return product_root / "src/carr_library" / name


def _copy_source(path, target, expected_blob):
    raw = _checked_source(path, expected_blob)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as stream:
        stream.write(raw)
    return hashlib.sha256(raw).hexdigest()


def _stage_model(model, destination, lock):
    model = local_path(model)
    expected = lock["model"]["files"]
    if _complete_inventory(model, None, cancelled=lambda: False) != set(expected):
        raise ValueError("Supply exactly the five admitted model files.")
    for name, pin in sorted(expected.items()):
        _relative(name)
        COMMON._copy(model / name, destination / name, pin["sha256"],
                     maximum=pin["maximum_bytes"])


def _checked_wheels(wheelhouse, staged, lock):
    # The shared helper still checks ZIP paths, RECORD bytes, target tags,
    # Requires-Python and the full Windows Requires-Dist closure.
    selected, inventory = COMMON._stage_wheels(
        wheelhouse, WHEEL_LOCK, staged,
        required_pins={name: pin["version"] for name, pin in lock["wheels"].items()},
        shared_profile=None)
    expected = {pin["filename"]: pin["sha256"] for pin in lock["wheels"].values()}
    if inventory != expected:
        raise ValueError("The model companion requires the exact four Windows wheels.")
    return selected, inventory


def build(*, product_root, python_archive, native_runtime, wheelhouse, model,
          output, accept_model_license=False, trust_reviewed_runtime=False):
    if accept_model_license is not True or trust_reviewed_runtime is not True:
        raise ValueError("Explicitly review the admitted model license and runtime before preparation.")
    output = local_path(output, must_exist=False)
    if output.exists():
        raise FileExistsError(output)
    if output.is_relative_to(PROJECT.parent) or not output.parent.is_dir():
        raise ValueError("Use a new external directory with an existing local parent.")
    product_root = local_path(product_root)
    for source in (python_archive, native_runtime, wheelhouse, model, product_root):
        source = local_path(source)
        if source.is_relative_to(output) or output.is_relative_to(source if source.is_dir() else source.parent):
            raise ValueError("Keep companion output separate from every input directory.")
    lock_raw, lock = _read_lock()
    python_raw = COMMON._snapshot(COMMON.PYTHON_PIN, 128 * 1024)
    python_pin = json.loads(python_raw.decode("utf-8"), object_pairs_hook=_unique_object)
    if python_pin["download"]["sha256"] != lock["python_archive_sha256"]:
        raise ValueError("The shared standalone CPython pin changed.")
    if COMMON.NATIVE.SOURCE_LOCK_SHA256 != lock["native_source_lock_sha256"]:
        raise ValueError("The shared native supplement pin changed.")
    native_admission = COMMON.NATIVE.verify_native_runtime(local_path(native_runtime))
    launcher_raw = COMMON._snapshot(LAUNCHER, 512 * 1024)
    wheel_lock_raw = COMMON._snapshot(WHEEL_LOCK, 128 * 1024)
    with tempfile.TemporaryDirectory(prefix="res09-owner-", dir=output.parent) as temporary:
        scratch = Path(temporary)
        stage = scratch / "companion"
        records = stage / "provenance"
        records.mkdir(parents=True)
        selected, wheel_inventory = _checked_wheels(wheelhouse, scratch / "wheels", lock)
        if COMMON._snapshot(WHEEL_LOCK, 128 * 1024) != wheel_lock_raw:
            raise ValueError("The Windows dependency lock changed during assembly.")
        python_snapshot = scratch / "python.tar.gz"
        COMMON._copy(python_archive, python_snapshot, lock["python_archive_sha256"],
                     maximum=512 * 1024**2)
        runtime = COMMON._extract_python(python_snapshot, scratch / "unpacked")
        COMMON._install_wheels(selected, runtime,
                               required_packages=("ctranslate2", "sentencepiece", "numpy", "yaml"))
        native_report = COMMON._stage_native_runtime(
            native_runtime, runtime, records / "native-runtime", native_admission)
        runtime.rename(stage / "runtime")
        _stage_model(model, stage / "model", lock)
        source_inventory = {}
        server = lock["server"]
        target = stage / "service/res09_madlad_diagnostic.py"
        source_inventory["service/res09_madlad_diagnostic.py"] = _copy_source(
            product_root / server["path"], target, server["git_blob"])
        for name, blob in sorted(lock["support_blobs"].items()):
            _relative(name)
            destination = "support/carr_library/" + name
            source_inventory[destination] = _copy_source(
                _support_source(product_root, name), stage / destination, blob)
        (stage / "madlad_companion.py").write_bytes(launcher_raw)
        _copy_source(PROJECT / "scripts/windows_companion_process.py",
                     stage / "windows_companion_process.py", lock["ownership_git_blob"])
        (records / "madlad-owner-inputs.json").write_bytes(lock_raw)
        (records / "windows-madlad-cp311.lock").write_bytes(wheel_lock_raw)
        (records / "windows-python.json").write_bytes(python_raw)
        COMMON._json(records / "wheel-inventory.json", wheel_inventory)
        COMMON._json(records / "retained-product-source.json", source_inventory)
        for source in sorted((HERE / "runtime-notices").iterdir()):
            raw = COMMON._snapshot(source, 4 * 1024**2)
            target = stage / "notices/python" / source.name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        (stage / "StartTranslation.cmd").write_bytes(
            b'@echo off\r\nsetlocal\r\n"%~dp0runtime\\python.exe" -I -B -X utf8 "%~dp0madlad_companion.py" start\r\nexit /b %errorlevel%\r\n')
        (stage / "READ-ME-UK.txt").write_text(
            "Локальний перекладач MADLAD для «Резонансу»\n\n"
            "1. Збережіть усю папку разом і запустіть StartTranslation.cmd.\n"
            "2. Дочекайтеся повідомлення про готовність. Адреса — http://127.0.0.1:5000.\n"
            "   У поточному вікні локального перекладу «Резонансу» підключіть цю адресу,\n"
            "   явно виберіть англійську та українську мови й підтвердьте конкретний текст.\n"
            "3. Щоб зупинити перекладач, поверніться до його вікна та натисніть Enter або Ctrl+C.\n"
            "   Зупинка завершує лише належний цьому запуску процес і його дочірні процеси.\n\n"
            "Не змінюйте файли всередині цієї папки. Журнали окремих запусків зберігаються\n"
            "поза нею. Якщо порт зайнятий, запуск відмовляється підключатися до чужого сервера.\n"
            "Підготовка не підтверджує роботу у Windows; для цього потрібна окрема перевірка.\n"
            "Модель має відомі суттєві мовні помилки. Перевіряйте переклад за оригіналом;\n"
            "цю збірку не прийнято як професійний переклад і не дозволено публічно поширювати.\n",
            encoding="utf-8")
        COMMON._json(records / "preparation.json", {
            "schema": "resonance-madlad-preparation/1", "status": "PREPARED",
            "product_sha": lock["product_sha"], "server_git_blob": server["git_blob"],
            "python_archive_sha256": lock["python_archive_sha256"],
            "model_repository": lock["model"]["repository"], "model_revision": lock["model"]["revision"],
            "wheel_inventory": wheel_inventory, "native_runtime": native_report,
            "windows_execution": "NOT_RUN", "professional_linguistic_acceptance": "FAIL",
            "human_bilingual_review": "NOT_RUN", "prior_material_defects": 8,
            "distribution": "NOT_CLEARED", "api_loaded_weight_attestation": "NOT_ATTESTED",
        })
        manifest = stage / "companion-manifest.json"
        names = _complete_inventory(stage, manifest, cancelled=lambda: False)
        files = {name: _digest_snapshot(stage / name, require_unlinked=True)[0] for name in sorted(names)}
        COMMON._json(manifest, {
            "schema": "resonance-madlad-companion/1", "product_sha": lock["product_sha"],
            "model_repository": lock["model"]["repository"], "model_revision": lock["model"]["revision"],
            "files": files, "license_accepted": True, "trusted_runtime": True,
            "distribution": "owner-local-only",
        })
        # Reuse the runtime verifier without starting its Windows interpreter.
        controller = _module("madlad_prepared_verifier", LAUNCHER)
        receipt = controller.verify(stage)
        COMMON.BUNDLE.publish_bundle(stage, output)
    return {"status": "PREPARED", "output": str(output), **receipt,
            "windows_execution": "NOT_RUN", "professional_linguistic_acceptance": "FAIL"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("product-root", "python-archive", "native-runtime", "wheelhouse", "model", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--accept-model-license", action="store_true")
    parser.add_argument("--trust-reviewed-runtime", action="store_true")
    print(json.dumps(build(**vars(parser.parse_args(argv))), ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
