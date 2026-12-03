"""Prepare a private, complete Windows supplied-ASR runtime without executing it.

The owner supplies the exact original V4.3 worker. Recognition stays in that
worker and the existing bridge; this script only assembles reviewed local bytes.
Windows execution and acoustic acceptance remain separate checks.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import importlib.util
from io import BytesIO
import json
from pathlib import Path
import shutil
import stat
import sys
import tarfile
import tempfile
from zipfile import ZipFile, ZipInfo

from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name, parse_wheel_filename


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
REPOSITORY = PROJECT.parent
sys.path.insert(0, str(PROJECT / "src"))

from carr_library import native_runtime as NATIVE
from carr_library.audio.jobs import file_identity, verified_reader
from carr_library.audio.model_manifest import (
    LocalModelManifest, _complete_inventory, _digest_snapshot, _relative,
    local_path,
)
from carr_library.transcription_receipt import PROTOCOL, validate_settings


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


PREPARER = _module("companion_supplied_preparer", PROJECT / "scripts/prepare_supplied_asr.py")
BUNDLE = _module("companion_windows_bundle", HERE / "build_windows_bundle.py")
BRIDGE = PROJECT / "scripts/supplied_asr_v43_bridge.py"
PYTHON_PIN = HERE / "windows-python.json"
ASR_PINS = {"faster-whisper": "1.2.1", "ctranslate2": "4.8.0", "av": "17.1.0"}
SHARED_PROFILE = "windows-semantic-cp311.lock"
INSTALLER_VERSION = "0.7.0"
MAX_INPUT_BYTES = 8 * 1024**3


def _json(path, value):
    with path.open("xb") as stream:
        stream.write((json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"))


def _copy(source, destination, expected, *, maximum=MAX_INPUT_BYTES):
    """Copy a single admitted snapshot, without following a substituted input."""
    source = local_path(source)
    before = source.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > maximum:
        raise ValueError("Companion inputs must be bounded independent regular files.")
    digest, count = hashlib.sha256(), 0
    destination.parent.mkdir(parents=True, exist_ok=True)
    with verified_reader(source, expected_identity=file_identity(before)) as incoming, destination.open("xb") as outgoing:
        for block in iter(lambda: incoming.read(1024 * 1024), b""):
            count += len(block)
            if count > maximum:
                raise ValueError("Companion input exceeds its byte allowance.")
            digest.update(block)
            outgoing.write(block)
    if count != before.st_size or digest.hexdigest() != expected:
        raise ValueError("Companion input differs from its reviewed SHA256: " + source.name)
    if source.stat().st_nlink != 1:
        raise ValueError("A companion input acquired a hard link during staging.")
    return count


def _snapshot(source, maximum):
    source = local_path(source)
    before = source.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > maximum:
        raise ValueError("Expected a bounded independent companion record.")
    with verified_reader(source, expected_identity=file_identity(before)) as stream:
        raw = stream.read(before.st_size + 1)
    if len(raw) != before.st_size or len(raw) > maximum or source.stat().st_nlink != 1:
        raise ValueError("A companion record changed while reading.")
    return raw


def _verify_wheel_members(path):
    """Let PyPA install wheels; admit portable ordinary archive paths first."""
    with ZipFile(path) as archive:
        members = archive.infolist()
        if len(members) > 40000 or sum(item.file_size for item in members) > 2 * 1024**3:
            raise ValueError("Wheel exceeds the companion build allowance.")
        names, files = set(), set()
        for item in members:
            name = item.filename.rstrip("/")
            relative = _relative(name)
            key = name.casefold()
            mode = stat.S_IFMT(item.external_attr >> 16)
            if (item.orig_filename != item.filename or key in names
                    or (item.create_system == 3 and mode not in (0, stat.S_IFDIR, stat.S_IFREG))
                    or (not item.is_dir() and mode == stat.S_IFDIR)):
                raise ValueError("Wheel contains an aliased or nonregular path.")
            names.add(key)
            if not item.is_dir():
                files.add(key)
            if any("/".join(relative.parts[:index]).casefold() in files for index in range(1, len(relative.parts))):
                raise ValueError("Wheel contains a file/directory conflict.")
        for name in names:
            parts = name.split("/")
            if any("/".join(parts[:index]) in files for index in range(1, len(parts))):
                raise ValueError("Wheel contains a file/directory conflict.")


def _stage_wheels(wheelhouse, lock, destination, *, required_pins=None,
                  shared_profile=SHARED_PROFILE):
    pins = BUNDLE.read_lock(lock)
    for name, version in (ASR_PINS if required_pins is None else required_pins).items():
        if name not in pins or pins[name][0] != version:
            raise ValueError("Use the pinned supplied-ASR dependency versions: " + name)
    # This isolated ASR interpreter uses the existing complete inference profile.
    # The core desktop profile is an alternative (including a different NumPy
    # pin), not a second set of simultaneous requirements for one interpreter.
    shared = BUNDLE.read_lock(HERE / shared_profile) if shared_profile is not None else {}
    for name, (version, _hashes) in shared.items():
        if name in pins and pins[name][0] != version:
            raise ValueError("A shared Windows dependency differs from the inference profile: " + name)
    selected, inventory = {}, {}
    for source in sorted(local_path(wheelhouse).iterdir()):
        if source.suffix != ".whl":
            raise ValueError("The companion wheelhouse must contain only reviewed wheels.")
        name, version, _build, _tags = parse_wheel_filename(source.name)
        # Bind the ordinary-file snapshot and its approved hash before any ZIP
        # parsing. The metadata validator receives the same immutable bytes.
        raw = _snapshot(source, 1024**3)
        digest = hashlib.sha256(raw).hexdigest()
        if name not in pins or str(version) != pins[name][0] or digest not in pins[name][1] or name in selected:
            raise ValueError("Wheel not uniquely admitted by the reviewed lock: " + source.name)
        BUNDLE.wheel_metadata(source, raw=raw)
        target = destination / source.name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(raw)
        del raw
        _verify_wheel_members(target)
        name, version, metadata = BUNDLE.wheel_metadata(target)
        selected[name] = (target, version, metadata)
        inventory[source.name] = digest
    if set(selected) != set(pins):
        raise ValueError("The companion wheelhouse differs from the complete reviewed lock.")
    environment = default_environment()
    environment.update(os_name="nt", sys_platform="win32", platform_system="Windows",
                       platform_machine="AMD64", python_version="3.11", python_full_version="3.11.18",
                       implementation_name="cpython", implementation_version="3.11.18",
                       platform_python_implementation="CPython")
    extras = {name: {""} for name in selected}
    pending = list(selected)
    while pending:
        name = pending.pop()
        metadata = selected[name][2]
        if metadata["Requires-Python"] and "3.11.18" not in SpecifierSet(metadata["Requires-Python"]):
            raise ValueError("A wheel does not support the pinned Windows Python: " + name)
        for raw in metadata.get_all("Requires-Dist", []):
            requirement = Requirement(raw)
            if requirement.marker and not any(requirement.marker.evaluate({**environment, "extra": extra}) for extra in extras[name]):
                continue
            child = canonicalize_name(requirement.name)
            if requirement.url or child not in selected or selected[child][1] not in requirement.specifier:
                raise ValueError("Unsatisfied Windows dependency: " + str(requirement))
            activated = requirement.extras - extras[child]
            if activated:
                extras[child].update(activated)
                pending.append(child)
    return selected, inventory


def _extract_python(archive_path, destination):
    with tarfile.open(archive_path, "r:gz") as archive:
        members = archive.getmembers()
        if len(members) > 50000 or sum(member.size for member in members) > 512 * 1024**2:
            raise ValueError("Python runtime archive exceeds the build allowance.")
        seen = set()
        for member in members:
            relative = _relative(member.name.rstrip("/"))
            key = str(relative).casefold()
            if (relative.parts[0] != "python" or key in seen or not (member.isfile() or member.isdir())):
                raise ValueError("Unexpected or aliased Python runtime archive member.")
            seen.add(key)
        archive.extractall(destination, members=members, filter="data")
    runtime = destination / "python"
    if not (runtime / "python.exe").is_file() or not (runtime / "Lib").is_dir():
        raise ValueError("The pinned Python archive has no Windows runtime.")
    return runtime


def _stable_launcher(data):
    """Keep PyPA's Windows launcher/code; remove generated ZIP clock metadata."""
    if not data.startswith(b"MZ"):
        raise ValueError("The pinned installer did not generate a Windows launcher.")
    with ZipFile(BytesIO(data)) as archive:
        members = archive.infolist()
        if len(members) != 1 or members[0].filename != "__main__.py":
            raise ValueError("The pinned Windows launcher's generated ZIP layout changed.")
        prefix = data[:members[0].header_offset]
        code = archive.read(members[0])
    # Generate the ZIP separately, retaining the original PE/shebang prefix and
    # concatenated-ZIP offsets. This touches no wheel-supplied executable.
    frozen = BytesIO()
    info = ZipInfo("__main__.py", date_time=(1980, 1, 1, 0, 0, 0))
    info.create_system = 0
    info.external_attr = 0o600 << 16
    with ZipFile(frozen, "w") as archive:
        archive.writestr(info, code)
    return prefix + frozen.getvalue()


def _install_wheels(selected, runtime, *, required_packages=("faster_whisper", "ctranslate2", "av")):
    """Use PyPA's installer with an explicit Windows scheme, on either host OS."""
    if importlib.metadata.version("installer") != INSTALLER_VERSION:
        raise ValueError("Use pinned build dependency installer==" + INSTALLER_VERSION)
    from installer import install
    from installer.destinations import SchemeDictionaryDestination
    from installer.scripts import Script
    from installer.sources import WheelFile

    class StableWindowsDestination(SchemeDictionaryDestination):
        def write_script(self, name, module, attr, section):
            script_name, data = Script(name, module, attr, section).generate(
                self.interpreter, self.script_kind)
            # Normalize before write_to_fs hashes bytes for installed RECORD.
            # The pinned base destination's permission behavior is preserved.
            with BytesIO(_stable_launcher(data)) as stream:
                entry = self.write_to_fs("scripts", script_name, stream, is_executable=True)
            path = Path(self._path_with_destdir("scripts", script_name))
            mode = path.stat().st_mode
            path.chmod(mode | ((mode & 0o444) >> 2))
            return entry

    # Only the owned, freshly extracted tree is changed. Stock bootstrap pip
    # and setuptools are replaced by the exact locked inference closure.
    site = runtime / "Lib/site-packages"
    if site.exists():
        shutil.rmtree(site)
    scripts = runtime / "Scripts"
    if scripts.exists():
        shutil.rmtree(scripts)
    scheme = {"purelib": str(site), "platlib": str(site), "scripts": str(scripts),
              "headers": str(runtime / "Include"), "data": str(runtime)}
    destination = StableWindowsDestination(scheme,
        interpreter=r"<launcher_dir>\..\python.exe", script_kind="win-amd64",
        bytecode_optimization_levels=())
    for path, _version, _metadata in (value for _name, value in sorted(selected.items())):
        with WheelFile.open(path) as source:
            source.validate_record(validate_contents=True)
            install(source=source, destination=destination,
                    additional_metadata={"INSTALLER": ("installer " + INSTALLER_VERSION).encode("ascii")})
    for name in required_packages:
        if not (site / name / "__init__.py").is_file():
            raise ValueError("The installed companion is missing an inference package: " + name)


def _stage_native_runtime(source, runtime, provenance, expected):
    """Reuse the reviewed private supplement; leave CPython's DLLs untouched."""
    source = local_path(source)
    admitted = NATIVE.verify_native_runtime(source)
    if admitted != expected:
        raise ValueError("The private native supplement changed after admission.")
    inner, inner_hash = NATIVE._read_snapshot(source / NATIVE.MANIFEST)
    if inner_hash != admitted["manifest_sha256"]:
        raise ValueError("The private native manifest changed after admission.")
    for name, checksum in NATIVE.HOST_DLLS.items():
        actual, _size = _digest_snapshot(runtime / name, require_unlinked=True, max_bytes=NATIVE.MAX_BYTES)
        if actual != checksum:
            raise ValueError("The pinned bundled Python host DLL changed: " + name)
    existing = {path.name.casefold() for path in runtime.iterdir()}
    if any(name.casefold() in existing for name in NATIVE.DLLS):
        raise ValueError("An app-local native supplement DLL collides with existing runtime content.")
    # Keep the entire approved supplement, including original Microsoft notices,
    # its inner manifest, source lock and static compatibility record.
    inventory = {**inner["files"], NATIVE.MANIFEST: inner_hash}
    for name, checksum in sorted(inventory.items()):
        _copy(source / name, provenance / name, checksum, maximum=NATIVE.MAX_BYTES)
    if NATIVE.verify_native_runtime(provenance) != admitted:
        raise ValueError("The private native supplement changed while being copied.")
    # A parent process's AddDllDirectory does not apply to the ASR subprocess.
    # Place only the admitted MSVCP files beside its python.exe. Windows loader
    # behavior still requires actual target execution; no DLL is loaded here.
    for name, (_size, checksum) in sorted(NATIVE.DLLS.items()):
        _copy(provenance / "bin" / name, runtime / name, checksum, maximum=NATIVE.MAX_BYTES)
    for name, checksum in NATIVE.HOST_DLLS.items():
        if _digest_snapshot(runtime / name, require_unlinked=True, max_bytes=NATIVE.MAX_BYTES)[0] != checksum:
            raise ValueError("The bundled Python host DLL changed during native staging: " + name)
    return admitted


def _model_input(path, expected_sha256):
    model = LocalModelManifest.load(path, engine="supplied-whisper", expected_sha256=expected_sha256)
    model.verify(require_complete=True, require_unlinked=True)
    if set(model.settings) != {"model", "languages"}:
        raise ValueError("The model-only review must declare model and languages.")
    name = model.settings["model"]
    validate_settings({"model": name})
    languages = model.settings["languages"]
    if (type(languages) is not list or not 1 <= len(languages) <= 200
            or any(type(value) is not str or len(value) > 64 or not value or value == "auto" for value in languages)
            or len(set(languages)) != len(languages)):
        raise ValueError("Declare explicit reviewed language codes; automatic detection is implicit.")
    if not {"model.bin", "config.json", "tokenizer.json"} <= set(dict(model.files)):
        raise ValueError("The local Whisper model is incomplete.")
    return model


def build(*, worker, python_archive, native_runtime, wheelhouse, lock, reviewed_lock_sha256,
          model_manifest, reviewed_model_sha256, output, provenance=()):
    """Publish one new sealed companion. Never alter an existing installation."""
    output = local_path(output, must_exist=False)
    if output.exists():
        raise FileExistsError(output)
    if output.is_relative_to(REPOSITORY):
        raise ValueError("Private runtime output must stay outside the public repository.")
    if not output.parent.is_dir():
        raise ValueError("Create the private output parent before building.")
    for source in (worker, python_archive, native_runtime, wheelhouse, lock, model_manifest, *provenance):
        source = local_path(source)
        if source.is_relative_to(output) or output.is_relative_to(source if source.is_dir() else source.parent):
            raise ValueError("The companion output must be separate from all input directories.")
    native_admission = NATIVE.verify_native_runtime(local_path(native_runtime))
    original = PREPARER._read_source(local_path(worker))
    prepared = PREPARER.prepare(original)
    if hashlib.sha256(prepared).hexdigest() != PREPARER.PREPARED_SHA256:
        raise ValueError("The prepared private worker differs from the reviewed transformation.")
    bridge = _snapshot(BRIDGE, 2 * 1024**2)
    model = _model_input(model_manifest, reviewed_model_sha256)
    python_record = _snapshot(PYTHON_PIN, 1024**2)
    python_pin = json.loads(python_record)
    shared_profile_record = _snapshot(HERE / SHARED_PROFILE, 1024**2)
    with tempfile.TemporaryDirectory(prefix="res07-private-", dir=output.parent) as temp:
        scratch = Path(temp)
        staged = scratch / "companion"
        staged.mkdir()
        records = staged / "provenance"
        records.mkdir()
        frozen_lock = records / "windows-asr-cp311.lock"
        _copy(lock, frozen_lock, reviewed_lock_sha256, maximum=1024**2)
        selected, inventory = _stage_wheels(wheelhouse, frozen_lock, scratch / "wheels")
        if _snapshot(HERE / SHARED_PROFILE, 1024**2) != shared_profile_record:
            raise ValueError("The selected Windows inference profile changed during assembly.")
        (records / SHARED_PROFILE).write_bytes(shared_profile_record)
        python_source = scratch / "python.tar.gz"
        _copy(python_archive, python_source, python_pin["download"]["sha256"], maximum=512 * 1024**2)
        runtime = _extract_python(python_source, scratch / "unpacked")
        _install_wheels(selected, runtime)
        native_report = _stage_native_runtime(native_runtime, runtime, records / "native-runtime", native_admission)
        runtime.rename(staged / "runtime")
        (staged / "supplied_v43.py").write_bytes(prepared)
        (staged / "supplied_asr_v43_bridge.py").write_bytes(bridge)
        (records / "owner-original.py").write_bytes(original)
        (records / "windows-python.json").write_bytes(python_record)
        _json(records / "windows-wheel-inventory.json", inventory)
        _copy(model.path, records / "model-review.json", reviewed_model_sha256, maximum=16 * 1024**2)
        for name, digest in model.files:
            _copy(model.asset(name), staged / "models" / model.settings["model"] / name, digest)
        for index, source in enumerate(provenance, 1):
            raw = _snapshot(source, 16 * 1024**2)
            (records / (str(index) + "-" + Path(source).name)).write_bytes(raw)
        for source in sorted((HERE / "runtime-notices").iterdir()):
            raw = _snapshot(source, 4 * 1024**2)
            target = staged / "notices/python" / source.name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        preparation = {
            "schema": "res07-private-companion-preparation-v1", "target": BUNDLE.TARGET,
            "worker_source_sha256": PREPARER.SOURCE_SHA256,
            "prepared_worker_sha256": PREPARER.PREPARED_SHA256,
            "bridge_sha256": hashlib.sha256(bridge).hexdigest(),
            "model_manifest_sha256": reviewed_model_sha256, "dependency_lock_sha256": reviewed_lock_sha256,
            "shared_dependency_profile": SHARED_PROFILE,
            "shared_dependency_profile_sha256": hashlib.sha256(shared_profile_record).hexdigest(),
            "python_archive_sha256": python_pin["download"]["sha256"],
            "wheel_installer": "PyPA installer " + INSTALLER_VERSION,
            "native_runtime": native_report,
            "native_app_local_dlls": sorted(NATIVE.DLLS),
            "windows_runtime_execution": "NOT_RUN", "acoustic_acceptance": "NOT_RUN",
            "redistribution_permission": "not_granted_by_this_builder",
        }
        _json(records / "preparation.json", preparation)
        (staged / "READ-ME.txt").write_text(
            "Приватне локальне середовище розпізнавання для «Резонансу».\n"
            "\n"
            "Підключення у Windows\n"
            "1. Збережіть усю папку разом. Не змінюйте її файли й не встановлюйте всередину додаткові пакети.\n"
            "2. У вікні «Локальне розпізнавання мовлення» натисніть «Вибрати маніфест середовища» "
            "та виберіть runtime-manifest.json із цієї папки.\n"
            "3. Виберіть модель із маніфесту, пристрій CPU, обчислення INT8 і транскрипцію. "
            "Мову виберіть серед зазначених у маніфесті або використайте автоматичне визначення (auto).\n"
            "4. Додайте аудіо- або відеофайли, натисніть «Підготувати збережені джерела», "
            "перевірте налаштування й натисніть «Запустити підготовлене завдання». "
            "Зберігайте результати поза папкою цього середовища.\n"
            "\n"
            "Походження файлів\n"
            "У provenance/ збережено оригінальний приватний код власника, дані перевірки моделі, "
            "точні списки залежностей, квитанцію підготовки та оригінальні ліцензійні файли. "
            "runtime-manifest.json охоплює весь склад папки.\n"
            "\n"
            "Межі підготовки\n"
            "Статус PREPARED підтверджує складання та перевірку локальних файлів. "
            "Саме складання не запускає розпізнавання і не підтверджує роботу у Windows: "
            "ці перевірки в квитанції підготовки мають статус NOT_RUN та потребують окремих результатів. "
            "Підготовка не надає дозволу на публічне поширення приватного коду чи інших матеріалів.\n",
            encoding="utf-8")
        manifest_path = staged / "runtime-manifest.json"
        names = _complete_inventory(staged, manifest_path, cancelled=lambda: False)
        files = {name: _digest_snapshot(staged / name, require_unlinked=True)[0] for name in sorted(names)}
        _json(manifest_path, {
            "schema_version": 1, "engine": "supplied-whisper", "model_id": model.model_id,
            "revision": model.revision, "license": "Private owner-supplied V4.3; model: " + model.license + "; dependency licenses included",
            "files": files, "license_accepted": model.license_accepted, "trusted_weights": model.trusted_weights,
            "settings": {"protocol": PROTOCOL, "interpreter": "runtime/python.exe",
                         "worker": "supplied_asr_v43_bridge.py", "models_dir": "models",
                         "model": model.settings["model"], "languages": model.settings["languages"],
                         "devices": ["cpu"], "compute_types": ["int8"], "tasks": ["transcribe"]},
        })
        manifest = LocalModelManifest.load(manifest_path, engine="supplied-whisper")
        receipt = manifest.verify(require_complete=True, require_unlinked=True)
        BUNDLE.publish_bundle(staged, output)
    return {"status": "PREPARED", "output": str(output), **receipt,
            "windows_runtime_execution": "NOT_RUN", "acoustic_acceptance": "NOT_RUN"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("worker", "python-archive", "native-runtime", "wheelhouse", "lock", "model-manifest", "output"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--reviewed-lock-sha256", required=True)
    parser.add_argument("--reviewed-model-sha256", required=True)
    parser.add_argument("--provenance", action="append", type=Path, default=[])
    args = vars(parser.parse_args(argv))
    print(json.dumps(build(**args), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
