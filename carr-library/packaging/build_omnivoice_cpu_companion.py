"""Prepare one owner-local OmniVoice CPU package from explicitly supplied inputs.

The original binding, catalog, two GGUF files and LLVM support DLLs are pinned
independently. The new CPU DLL must match an externally reviewed recovery hash;
hashing submitted bytes never creates that authority. This builder does not
compile an engine, download inputs, execute Python/model code, qualify a runtime
or add anything to a production allowlist.

The existing f317 extraction, PyPA Windows wheel installer and exact two-DLL
native supplement are reused unchanged. CPython's own VC runtime stays intact.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

HERE = Path(__file__).resolve().parent
PROJECT, REPOSITORY = HERE.parent, HERE.parent.parent


def _module(name, path):
    specification = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(value)
    return value


COMMON = _module("omnivoice_cpu_common_builder", HERE / "build_supplied_asr_companion.py")
NATIVE = COMMON.NATIVE
from carr_library.audio.jobs import (
    checked_directory, file_identity, publish_noreplace, verified_reader, _replacement_identity,
)
from carr_library.audio.model_manifest import _complete_inventory, _digest_snapshot, local_path, _relative

PROFILE_ID = "omnivoice-a5bd24f6-ggml-const-d4aae3ae-cpu-avx2-abi4"
SCHEMA = "resonance-omnivoice-cpu-companion/1"
PYTHON_ARCHIVE_SHA256 = "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f"
SOURCE_COMMIT = "a5bd24f6b675335d1c9c0e945793d0de9fabe9a4"
GGML_COMMIT = "0d403add5cb6329935290f02462e1072045aacd2"
NUMPY_SHA256 = "cd25bcecc4974d09257ffcd1f098ee778f7834c3ad767fe5db785be9a4aa9cb2"
NUMPY_FILENAME = "numpy-1.26.4-cp311-cp311-win_amd64.whl"
WHEEL_LOCK = HERE / "windows-omnivoice-cpu-cp311.lock"
NATIVE_INPUTS = HERE / "omnivoice-cpu-native-inputs.json"
NATIVE_INPUTS_SHA256 = "19052720c3960ffe8cbc854d542f095ff37e3d33c01f0031c7775db367c99718"
MANIFEST = "companion-manifest.json"
ORIGINAL_ASSETS = {
    "binding/unified_model.py": "cbb8c5bcaab838b5a53c6a2662e81e19be71b93149e2302d83bb24a40fe311dc",
    "catalog/omnivoice_languages.tsv": "0dd1fe85553a32c7b303740065186e64941ea7571ad49c2708ca8c0aaa603a27",
    "native/libc++.dll": "a0f7544c848fd671657423163220de50c2cd3ade55344a30846679759a795d0e",
    "native/libunwind.dll": "609c7eec28fb7e53c49b6d9affd5c0332c2997824a1eb8ba064dbaf2013140c4",
    "models/omnivoice-base-Q4_K_M.gguf": "4836ba5affcb83c04d08b3e96b6e48ac839947ee3864188739807b68e0e159c6",
    "models/omnivoice-tokenizer-Q4_K_M.gguf": "988fc32bc699bce361c44e9af8383be9811960441f293eb5ab4ec6bf6386378d",
}
MAX_FILES = 40960
MAX_BYTES = 8 * 1024**3
MAX_MODEL_BYTES = 1024**3
MAX_NATIVE_BYTES = 256 * 1024**2


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError("OmniVoice CPU preparation cancelled.")


def _checksum(value):
    if type(value) is not str or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError("Supply the exact externally reviewed CPU native DLL SHA256.")
    return value


def _limit(name):
    if name.startswith("models/"):
        return MAX_MODEL_BYTES
    if name.startswith("native/"):
        return MAX_NATIVE_BYTES
    return 512 * 1024 if name.startswith("binding/") else 128 * 1024


def _native_inputs():
    raw = COMMON._snapshot(NATIVE_INPUTS, 65536)
    if hashlib.sha256(raw).hexdigest() != NATIVE_INPUTS_SHA256:
        raise ValueError("The independently reviewed native derivative input record changed.")
    record = json.loads(raw)
    if (record["schema"] != "resonance-omnivoice-cpu-native-inputs/1"
            or record["profile"] != PROFILE_ID or record["source_commit"] != SOURCE_COMMIT
            or record["ggml_commit"] != GGML_COMMIT):
        raise ValueError("The native derivative record belongs to another CPU profile.")
    return raw, record


def _verify_native_candidate(root, record, cancelled):
    root = checked_directory(local_path(root))
    files = record["files"]
    if _complete_inventory(root, None, cancelled=cancelled) != set(files):
        raise ValueError("The original native candidate has missing or unlisted files.")
    total = 0
    for name, expected in sorted(files.items()):
        _relative(name)
        actual, size = _digest_snapshot(root / name, cancelled=cancelled,
            expected_root=root, require_unlinked=True, max_bytes=expected["bytes"])
        if size != expected["bytes"] or actual != expected["sha256"]:
            raise ValueError("The retained native candidate changed: " + name)
        total += size
    return root, total


def _copy_input(source, destination, expected, *, maximum, cancelled):
    """Retain actual source identity and check cancellation at every copy block."""
    _cancel(cancelled)
    source = local_path(source)
    before = source.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or not 0 < before.st_size <= maximum:
        raise ValueError("Use a bounded independent ordinary OmniVoice input.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    digest, total = hashlib.sha256(), 0
    with verified_reader(source, expected_identity=file_identity(before)) as incoming, destination.open("xb") as outgoing:
        while True:
            _cancel(cancelled)
            block = incoming.read(1024**2)
            _cancel(cancelled)
            if not block:
                break
            total += len(block)
            if total > maximum:
                raise ValueError("An OmniVoice input exceeded its byte bound.")
            digest.update(block)
            outgoing.write(block)
    _cancel(cancelled)
    if (total != before.st_size or digest.hexdigest() != expected
            or source.lstat().st_nlink != 1):
        raise ValueError("An OmniVoice input differs from its independent reviewed SHA256: " + source.name)
    return total


def _write(stage, expected, name, raw):
    _relative(name)
    if name in expected:
        raise ValueError("A prepared OmniVoice output was declared twice.")
    destination = stage / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as stream:
        stream.write(raw)
    expected[name] = hashlib.sha256(raw).hexdigest()


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _captured_inventory(stage, cancelled):
    """Capture only the just-completed pinned Python/wheel/native transform."""
    names = _complete_inventory(stage, None, cancelled=cancelled)
    if not 1 <= len(names) <= MAX_FILES:
        raise ValueError("The prepared Python runtime exceeds its path allowance.")
    files, total = {}, 0
    for name in sorted(names):
        digest, size = _digest_snapshot(stage / name, cancelled=cancelled,
            expected_root=stage, require_unlinked=True, max_bytes=MAX_BYTES - total)
        files[name] = digest
        total += size
    return files


def _verify_staged(stage, expected, *, manifest=None, cancelled):
    """Compare against retained admissions; never seal changes by rehashing them."""
    _cancel(cancelled)
    if (not 1 <= len(expected) <= MAX_FILES
            or _complete_inventory(stage, manifest, cancelled=cancelled) != set(expected)):
        raise ValueError("The complete OmniVoice stage has missing or unlisted files.")
    total = 0
    for name, checksum in sorted(expected.items()):
        actual, size = _digest_snapshot(stage / name, cancelled=cancelled,
            expected_root=stage, require_unlinked=True, max_bytes=MAX_BYTES - total)
        if actual != checksum:
            raise ValueError("The admitted OmniVoice stage changed: " + name)
        total += size
    _cancel(cancelled)
    return total


@contextmanager
def _owned_work(parent, parent_identity):
    """Delete only our actual directory; retain ambiguous/replaced parents."""
    def identity(path):
        info = checked_directory(path).lstat()
        return info.st_dev, info.st_ino
    if identity(parent) != parent_identity:
        raise ValueError("The OmniVoice output parent changed before preparation.")
    work = Path(tempfile.mkdtemp(prefix=".resonance-omnivoice-cpu-", dir=parent))
    owned, primary = identity(work), None
    try:
        if identity(parent) != parent_identity:
            raise ValueError("The OmniVoice output parent changed during preparation.")
        yield work
    except BaseException as error:
        primary = error
        raise
    finally:
        try:
            same = identity(parent) == parent_identity and identity(work) == owned
        except (OSError, ValueError):
            same = False
        if not same:
            error = RuntimeError("Owned OmniVoice staging or its parent changed; ambiguous files were retained.")
            if primary is None:
                raise error
            primary.add_note(str(error))
        else:
            try:
                shutil.rmtree(work)
            except Exception as error:
                if primary is None:
                    raise
                primary.add_note("Owned OmniVoice staging cleanup also failed: " +
                                 type(error).__name__ + ": " + str(error))


def build(*, python_archive, native_runtime, wheelhouse, binding, catalog,
          model, tokenizer, libcxx, libunwind, native_dll, reviewed_native_dll_sha256,
          native_candidate, native_receipt, output, accept_model_license=False, trust_reviewed_runtime=False,
          notices=(), cancelled=lambda: False):
    """Publish one new complete, unqualified CPU package; never replace a copy."""
    if accept_model_license is not True or trust_reviewed_runtime is not True:
        raise PermissionError("Explicitly accept the supplied model license and reviewed local runtime.")
    native_hash = _checksum(reviewed_native_dll_sha256)
    _cancel(cancelled)
    output = local_path(output, must_exist=False)
    if os.path.lexists(output):
        raise FileExistsError(output)
    if output.is_relative_to(REPOSITORY):
        raise ValueError("Private OmniVoice output must stay outside the source repository.")
    parent_info = checked_directory(output.parent).lstat()
    parent_identity = parent_info.st_dev, parent_info.st_ino
    native_raw, native_record = _native_inputs()
    if native_hash != native_record["files"]["native/libomnivoice.dll"]["sha256"]:
        raise ValueError("Use only the independently reviewed const-load derivative native library.")
    native_candidate, native_bytes = _verify_native_candidate(native_candidate, native_record, cancelled)
    for supplied, name in ((native_dll, "libomnivoice.dll"), (libcxx, "libc++.dll"), (libunwind, "libunwind.dll")):
        if local_path(supplied) != native_candidate / "native" / name:
            raise ValueError("Native inputs must belong to the one exact retained derivative candidate.")
    receipt_raw = COMMON._snapshot(native_receipt, 1024**2)
    if (len(receipt_raw) != native_record["native_receipt"]["bytes"]
            or hashlib.sha256(receipt_raw).hexdigest() != native_record["native_receipt"]["sha256"]):
        raise ValueError("The original C ABI receipt differs from its independently retained bytes.")
    inputs = {
        "binding/unified_model.py": binding, "catalog/omnivoice_languages.tsv": catalog,
        "models/omnivoice-base-Q4_K_M.gguf": model,
        "models/omnivoice-tokenizer-Q4_K_M.gguf": tokenizer,
        "native/libc++.dll": libcxx, "native/libunwind.dll": libunwind,
        "native/libomnivoice.dll": native_dll,
    }
    if not isinstance(notices, (tuple, list)) or len(notices) > 16:
        raise ValueError("Supply at most sixteen separate retained notice files.")
    for source in (python_archive, native_runtime, wheelhouse, native_candidate, native_receipt,
                   *inputs.values(), *notices):
        source = local_path(source)
        boundary = source if source.is_dir() else source.parent
        if source.is_relative_to(output) or output.is_relative_to(boundary):
            raise ValueError("The OmniVoice output must be separate from every input directory.")
    wheel_lock = COMMON._snapshot(WHEEL_LOCK, 4096)
    required_lock = ("numpy==1.26.4 --hash=sha256:" + NUMPY_SHA256 + "\n").encode("ascii")
    if wheel_lock != required_lock:
        raise ValueError("Use only the fixed Windows NumPy 1.26.4 wheel lock.")
    python_record = COMMON._snapshot(COMMON.PYTHON_PIN, 1024**2)
    python_pin = json.loads(python_record)
    if python_pin["download"]["sha256"] != PYTHON_ARCHIVE_SHA256:
        raise ValueError("Use the original f317 standalone Python profile.")
    native_admission = NATIVE.verify_native_runtime(local_path(native_runtime))
    _cancel(cancelled)
    with _owned_work(output.parent, parent_identity) as work:
        stage = work / "companion"
        stage.mkdir()
        records = stage / "provenance"
        records.mkdir()
        frozen_lock = records / WHEEL_LOCK.name
        frozen_lock.write_bytes(wheel_lock)
        selected, wheel_inventory = COMMON._stage_wheels(
            wheelhouse, frozen_lock, work / "wheels",
            required_pins={"numpy": "1.26.4"}, shared_profile=None)
        if (set(selected) != {"numpy"} or set(wheel_inventory) != {NUMPY_FILENAME}
                or wheel_inventory[NUMPY_FILENAME] != NUMPY_SHA256):
            raise ValueError("Use exactly the pinned CPython 3.11 Windows x64 NumPy wheel.")
        python_snapshot = work / "python.tar.gz"
        _copy_input(python_archive, python_snapshot, PYTHON_ARCHIVE_SHA256,
                    maximum=512 * 1024**2, cancelled=cancelled)
        runtime = COMMON._extract_python(python_snapshot, work / "unpacked")
        _cancel(cancelled)
        COMMON._install_wheels(selected, runtime, required_packages=("numpy",))
        _cancel(cancelled)
        native_report = COMMON._stage_native_runtime(
            native_runtime, runtime, records / "native-runtime", native_admission)
        runtime.rename(stage / "runtime")
        expected = _captured_inventory(stage, cancelled)
        expected["provenance/" + WHEEL_LOCK.name] = hashlib.sha256(wheel_lock).hexdigest()
        # Capture this authority before any model/support acquisition. Later
        # changes to runtime files must fail, never become a new expected hash.
        for name, supplied in sorted(inputs.items()):
            checksum = native_hash if name == "native/libomnivoice.dll" else ORIGINAL_ASSETS[name]
            _copy_input(supplied, stage / name, checksum, maximum=_limit(name), cancelled=cancelled)
            expected[name] = checksum
        # Preserve all original native notices and derivative evidence with their
        # original relative paths, including repeated notice basenames.
        for name, admitted in sorted(native_record["files"].items()):
            if name.startswith("native/"):
                continue  # The same three exact DLLs were already copied above.
            target = "provenance/native-recovery/" + name
            _copy_input(native_candidate / name, stage / target, admitted["sha256"],
                        maximum=admitted["bytes"], cancelled=cancelled)
            expected[target] = admitted["sha256"]
        _verify_native_candidate(native_candidate, native_record, cancelled)
        _write(stage, expected, "provenance/omnivoice-cpu-native-inputs.json", native_raw)
        _write(stage, expected, "provenance/original-native-qualification.json", receipt_raw)
        # Static PE architecture only; compilation, ABI and inference are not run.
        for name in ("libomnivoice.dll", "libc++.dll", "libunwind.dll"):
            raw = COMMON._snapshot(stage / "native" / name, MAX_NATIVE_BYTES)
            NATIVE._pe_x64_bytes(raw)
        _write(stage, expected, "provenance/windows-python.json", python_record)
        _write(stage, expected, "provenance/wheel-inventory.json", _json_bytes(wheel_inventory))
        _write(stage, expected, "provenance/preparation.json", _json_bytes({
            "schema": "resonance-omnivoice-cpu-preparation/1", "status": "PREPARED",
            "profile": PROFILE_ID, "source_commit": SOURCE_COMMIT, "ggml_commit": GGML_COMMIT,
            "reviewed_native_dll_sha256": native_hash, "python_archive_sha256": PYTHON_ARCHIVE_SHA256,
            "numpy_wheel_sha256": NUMPY_SHA256, "native_runtime": native_report,
            "native_derivative_input_sha256": NATIVE_INPUTS_SHA256,
            "native_candidate_files": len(native_record["files"]), "native_candidate_bytes": native_bytes,
            "prior_native_receipt_sha256": native_record["native_receipt"]["sha256"],
            "prior_native_scope": "C_ABI_ONLY_NOT_PRODUCT_ADMISSION",
            "legacy_binary_identity": False,
            "native_execution": "NOT_RUN", "original_binding_execution": "NOT_RUN",
            "acoustic_acceptance": "NOT_RUN", "distribution": "owner-local-only",
            "qualified_manifest": False,
        }))
        notice_root = HERE / "runtime-notices"
        for name in sorted(_complete_inventory(notice_root, None, cancelled=cancelled)):
            raw = COMMON._snapshot(notice_root / name, 4 * 1024**2)
            _write(stage, expected, "notices/python/" + name, raw)
        names = set()
        for source in sorted(map(Path, notices), key=lambda path: path.name.casefold()):
            if source.name.casefold() in names:
                raise ValueError("Retained owner notices must have distinct plain names.")
            names.add(source.name.casefold())
            _relative(source.name)
            raw = COMMON._snapshot(source, 4 * 1024**2)
            _write(stage, expected, "notices/owner/" + source.name, raw)
        _write(stage, expected, "READ-ME-UK.txt", (
            "OmniVoice: окремий пакет для процесора\n\n"
            "Пакет підготовлено з перевірених локальних компонентів. Це ще не допуск\n"
            "до запуску: «Резонанс» приймає лише повний пакет після окремої фактичної\n"
            "перевірки у Windows з оригінальним модулем і моделями. Підготовка не\n"
            "підтверджує якість голосу, клонування або право публічного поширення.\n\n"
            "Зберігайте всю папку разом. Не змінюйте файли всередині й не переносіть\n"
            "моделі або DLL у папку програми. Журнали роботи мають бути поза пакетом.\n"
        ).encode("utf-8"))
        _verify_staged(stage, expected, cancelled=cancelled)
        manifest_value = {
            "schema": SCHEMA, "profile": PROFILE_ID,
            "python_archive_sha256": PYTHON_ARCHIVE_SHA256,
            "source_commit": SOURCE_COMMIT, "ggml_commit": GGML_COMMIT,
            "device": "CPU", "abi_version": 4, "files": expected,
        }
        manifest_raw = _json_bytes(manifest_value)
        manifest = stage / MANIFEST
        with manifest.open("xb") as stream:
            stream.write(manifest_raw)
        manifest_sha256 = hashlib.sha256(manifest_raw).hexdigest()
        stage_identity = _replacement_identity(stage.lstat())
        total = _verify_staged(stage, expected, manifest=manifest, cancelled=cancelled)
        if COMMON._snapshot(manifest, 16 * 1024**2) != manifest_raw:
            raise ValueError("The final OmniVoice manifest changed before publication.")
        def before_commit():
            _cancel(cancelled)
            return False
        publish_noreplace(stage, output, cancelled=before_commit,
            expected_stage_identity=stage_identity, expected_parent_identity=parent_identity)
    return {"status": "PREPARED", "output": str(output), "profile": PROFILE_ID,
            "manifest_sha256": manifest_sha256, "files": len(expected), "bytes": total,
            "reviewed_native_dll_sha256": native_hash, "native_execution": "NOT_RUN",
            "acoustic_acceptance": "NOT_RUN", "qualified_manifest": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("python-archive", "native-runtime", "wheelhouse", "binding", "catalog",
                 "model", "tokenizer", "libcxx", "libunwind", "native-dll",
                 "native-candidate", "native-receipt", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--reviewed-native-dll-sha256", required=True)
    parser.add_argument("--notice", action="append", type=Path, dest="notices", default=[])
    parser.add_argument("--accept-model-license", action="store_true")
    parser.add_argument("--trust-reviewed-runtime", action="store_true")
    print(json.dumps(build(**vars(parser.parse_args(argv))), ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
