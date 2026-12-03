"""Synthetic private-input assembly using the real PyPA Windows installer.

No owner worker, model weights, real recognition or Windows execution is part
of these fixtures. The existing source preparer's identities are patched only
inside this test process; the production CLI has no identity override.
"""
import base64
import csv
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import struct
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from carr_library.audio.model_manifest import LocalModelManifest
from carr_library.transcription_service import review_runtime


ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wheel(root, name, version, *, requires=(), tag="py3-none-any", extra=None):
    directory = name + "-" + version + ".dist-info"
    path = root / (name + "-" + version + "-" + tag + ".whl")
    metadata = f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\nRequires-Python: >=3.11\n"
    metadata += "".join("Requires-Dist: " + item + "\n" for item in requires)
    files = {
        name + "/__init__.py": b"# Independent packaging fixture; no inference.\n",
        directory + "/METADATA": metadata.encode(),
        directory + "/WHEEL": ("Wheel-Version: 1.0\nGenerator: synthetic-test\nRoot-Is-Purelib: true\nTag: " + tag + "\n").encode(),
        directory + "/licenses/LICENSE": b"Independent test fixture.\n",
    }
    if name == "faster_whisper":
        files[directory + "/entry_points.txt"] = b"[console_scripts]\ncompanion-probe = faster_whisper:main\n"
    if extra:
        files.update(extra)
    record = io.StringIO(newline="")
    writer = csv.writer(record)
    for filename, raw in files.items():
        checksum = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).rstrip(b"=").decode()
        writer.writerow((filename, "sha256=" + checksum, str(len(raw))))
    writer.writerow((directory + "/RECORD", "", ""))
    files[directory + "/RECORD"] = record.getvalue().encode()
    with ZipFile(path, "w") as archive:
        for filename, raw in files.items():
            archive.writestr(filename, raw)
    return path


def native_fixture(module, inputs, monkeypatch):
    """Independent PE/header and notice fixtures; the real verifier stays active."""
    native = module.NATIVE
    root = inputs / "native-runtime"
    root.mkdir()
    binary = bytearray(134)
    binary[:2] = b"MZ"
    struct.pack_into("<I", binary, 60, 128)
    binary[128:] = b"PE\0\0\x64\x86"
    binary = bytes(binary)
    pins = {name: (len(binary), hashlib.sha256(binary).hexdigest()) for name in native.DLLS}
    monkeypatch.setattr(native, "DLLS", pins)
    host = {name: ("Independent host DLL fixture: " + name).encode() for name in native.HOST_DLLS}
    monkeypatch.setattr(native, "HOST_DLLS", {name: hashlib.sha256(raw).hexdigest() for name, raw in host.items()})
    selected = {}
    for name in sorted(native.FILES):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(binary if name.startswith("bin/") else b"Independent notice/provenance fixture.\n")
        if name.startswith("bin/"):
            original = "Library/" + name
        elif name.startswith("licenses/"):
            original = "info/" + name
        else:
            continue
        selected[original] = {"destination": name, "size": path.stat().st_size, "sha256": digest(path)}
    source = root / "provenance/source-lock.json"
    source.write_text(json.dumps({"selected_original_files": selected}), encoding="utf-8")
    monkeypatch.setattr(native, "SOURCE_LOCK_SHA256", digest(source))
    inner = {"schema": 1, "target": "Windows x64", "use_scope": "private-local-installation",
             "source_lock_sha256": native.SOURCE_LOCK_SHA256,
             "files": {name: digest(root / name) for name in sorted(native.FILES)}}
    (root / native.MANIFEST).write_text(json.dumps(inner), encoding="utf-8")
    return root, host


@pytest.fixture
def assembly(tmp_path, monkeypatch):
    module = load("supplied_companion_test", ROOT / "packaging/build_supplied_asr_companion.py")
    preparer_test = load("supplied_preparer_fixture", ROOT / "tests/test_supplied_asr_preparer.py")
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    native_dir, host_payloads = native_fixture(module, inputs, monkeypatch)
    worker = inputs / "worker.py"
    raw = preparer_test.SYNTHETIC.encode("utf-8")
    worker.write_bytes(raw)
    monkeypatch.setattr(module.PREPARER, "SOURCE_BYTES", len(raw))
    monkeypatch.setattr(module.PREPARER, "SOURCE_SHA256", digest(worker))
    prepared = module.PREPARER.prepare(raw)
    monkeypatch.setattr(module.PREPARER, "PREPARED_SHA256", hashlib.sha256(prepared).hexdigest())
    python_archive = inputs / "python.tar.gz"
    with tarfile.open(python_archive, "w:gz") as archive:
        for name, payload in {
            "python/python.exe": b"MZ independent Python placeholder, not executable",
            "python/Lib/os.py": b"# synthetic standard library\n",
            "python/Lib/site-packages/old-bootstrap.py": b"must not survive\n",
            "python/Scripts/old-tool.exe": b"must not survive\n",
            **{"python/" + name: raw for name, raw in host_payloads.items()},
        }.items():
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    pin = inputs / "python-pin.json"
    pin.write_text(json.dumps({"download": {"sha256": digest(python_archive)}}))
    monkeypatch.setattr(module, "PYTHON_PIN", pin)
    wheels = inputs / "wheels"
    wheels.mkdir()
    wheel(wheels, "faster_whisper", "1.2.1", requires=(
        "ctranslate2==4.8.0", "av==17.1.0",
        "companion-windows-only==1.0; sys_platform == 'win32'",
        "companion-linux-only==1.0; sys_platform == 'linux'"))
    wheel(wheels, "ctranslate2", "4.8.0", tag="cp311-cp311-win_amd64")
    wheel(wheels, "av", "17.1.0", tag="cp311-abi3-win_amd64")
    wheel(wheels, "companion_windows_only", "1.0")
    lock = inputs / "windows.lock"
    model_dir = inputs / "model"
    model_dir.mkdir()
    for name in ("model.bin", "config.json", "tokenizer.json"):
        (model_dir / name).write_bytes(("synthetic " + name).encode())
    model_path = model_dir / "model-review.json"
    model = {"schema_version": 1, "engine": "supplied-whisper", "model_id": "independent/small",
             "revision": "a" * 40, "license": "Synthetic test fixture", "license_accepted": True,
             "trusted_weights": True, "files": {p.name: digest(p) for p in model_dir.iterdir()},
             "settings": {"model": "small", "languages": ["en", "uk"]}}
    model_path.write_text(json.dumps(model))
    args = dict(worker=worker, python_archive=python_archive, native_runtime=native_dir, wheelhouse=wheels, lock=lock,
                reviewed_lock_sha256="", model_manifest=model_path, reviewed_model_sha256=digest(model_path),
                output=tmp_path / "private-output")

    def relock():
        rows = []
        for path in sorted(wheels.iterdir()):
            name, version, _metadata = module.BUNDLE.wheel_metadata(path)
            rows.append(f"{name}=={version} --hash=sha256:{digest(path)}")
        lock.write_text("\n".join(rows) + "\n")
        args["reviewed_lock_sha256"] = digest(lock)

    relock()
    return SimpleNamespace(module=module, args=args, inputs=inputs, wheels=wheels,
                           model_path=model_path, model=model, relock=relock)


def test_complete_companion_uses_real_windows_install_and_existing_runtime_review(assembly, tmp_path):
    receipt = assembly.module.build(**assembly.args)
    output = assembly.args["output"]
    manifest_path = output / "runtime-manifest.json"
    runtime = review_runtime(manifest_path, {"language": "uk"}, expected_sha256=receipt["manifest_sha256"])
    assert runtime.interpreter == output / "runtime/python.exe"
    assert receipt["status"] == "PREPARED"
    assert receipt["windows_runtime_execution"] == receipt["acoustic_acceptance"] == "NOT_RUN"
    assert not (output / "runtime/Lib/site-packages/old-bootstrap.py").exists()
    assert not (output / "runtime/Scripts/old-tool.exe").exists()
    launcher = (output / "runtime/Scripts/companion-probe.exe").read_bytes()
    assert launcher.startswith(b"MZ")
    assert b"#!<launcher_dir>\\..\\python.exe\n" in launcher
    assert not (output / "runtime/bin").exists()
    assert not list(output.rglob("*.pyc"))
    native = assembly.module.NATIVE
    copied = output / "provenance/native-runtime"
    assert native.verify_native_runtime(copied)["native_execution"] == "NOT_RUN"
    for name, (_size, checksum) in native.DLLS.items():
        assert digest(output / "runtime" / name) == checksum
        assert digest(copied / "bin" / name) == checksum
        assert (output / "runtime" / name).stat().st_nlink == 1
    for name, checksum in native.HOST_DLLS.items():
        assert digest(output / "runtime" / name) == checksum
    sealed = dict(runtime.manifest.files)
    assert all("provenance/native-runtime/" + name in sealed for name in native.FILES | {native.MANIFEST})
    assert all("runtime/" + name in sealed for name in native.DLLS)
    assert all(str(tmp_path).encode() not in path.read_bytes() for path in output.rglob("*") if path.is_file())
    relocated = tmp_path / "relocated companion"
    shutil.copytree(output, relocated)
    assert review_runtime(relocated / "runtime-manifest.json", {"language": "uk"}).manifest.manifest_sha256 == receipt["manifest_sha256"]
    assembly.args["output"] = tmp_path / "second-output"
    assert assembly.module.build(**assembly.args)["manifest_sha256"] == receipt["manifest_sha256"]


@pytest.mark.parametrize("kind", ["worker", "python", "lock", "model"])
def test_changed_reviewed_inputs_publish_nothing(assembly, kind):
    key = {"worker": "worker", "python": "python_archive", "lock": "lock", "model": "model_manifest"}[kind]
    path = assembly.args[key]
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError):
        assembly.module.build(**assembly.args)
    assert not assembly.args["output"].exists()


@pytest.mark.parametrize("kind", ["unlisted", "hardlink", "untrusted"])
def test_unreviewed_model_tree_is_rejected(assembly, kind):
    if kind == "unlisted":
        (assembly.model_path.parent / "extra.py").write_text("unreviewed")
    elif kind == "hardlink":
        os.link(assembly.model_path.parent / "model.bin", assembly.inputs / "model-alias.bin")
    else:
        assembly.model["trusted_weights"] = False
        assembly.model_path.write_text(json.dumps(assembly.model))
        assembly.args["reviewed_model_sha256"] = digest(assembly.model_path)
    with pytest.raises(ValueError):
        assembly.module.build(**assembly.args)
    assert not assembly.args["output"].exists()


def test_missing_windows_only_dependency_is_not_hidden_by_linux_host(assembly):
    next(assembly.wheels.glob("companion_windows_only-*.whl")).unlink()
    assembly.relock()
    with pytest.raises(ValueError, match="Unsatisfied Windows dependency"):
        assembly.module.build(**assembly.args)
    assert not assembly.args["output"].exists()


def test_transitive_extra_dependency_is_checked(assembly):
    wheel(assembly.wheels, "ctranslate2", "4.8.0", requires=("companion-windows-only[feature]==1.0",), tag="cp311-cp311-win_amd64")
    wheel(assembly.wheels, "companion_windows_only", "1.0", requires=("missing-extra==1.0; extra == 'feature'",))
    assembly.relock()
    with pytest.raises(ValueError, match="missing-extra"):
        assembly.module.build(**assembly.args)
    assert not assembly.args["output"].exists()


def test_linux_wheel_cannot_be_used_in_windows_companion(assembly):
    original = next(assembly.wheels.glob("av-*.whl"))
    original.rename(assembly.wheels / "av-17.1.0-cp311-cp311-manylinux_2_17_x86_64.whl")
    with pytest.raises(ValueError, match="does not target"):
        assembly.module.build(**assembly.args)
    assert not assembly.args["output"].exists()


def test_reviewed_wheel_with_unsafe_member_is_not_extracted(assembly):
    wheel(assembly.wheels, "companion_windows_only", "1.0", extra={"../escape.py": b"escape"})
    assembly.relock()
    with pytest.raises(ValueError, match="relative paths"):
        assembly.module.build(**assembly.args)
    assert not assembly.args["output"].exists()
    assert not (assembly.args["output"].parent / "escape.py").exists()


def test_existing_destination_is_untouched(assembly):
    output = assembly.args["output"]
    output.mkdir()
    marker = output / "existing.txt"
    marker.write_text("keep")
    with pytest.raises(FileExistsError):
        assembly.module.build(**assembly.args)
    assert marker.read_text() == "keep"
    assert list(output.iterdir()) == [marker]


def test_private_payload_cannot_be_published_inside_repository(assembly, monkeypatch):
    monkeypatch.setattr(assembly.module, "REPOSITORY", assembly.args["output"].parent)
    with pytest.raises(ValueError, match="outside the public repository"):
        assembly.module.build(**assembly.args)
    assert not assembly.args["output"].exists()


def test_competing_publication_is_preserved(assembly, monkeypatch):
    publish = assembly.module.BUNDLE.publish_bundle

    def competing(stage, output):
        output.mkdir()
        (output / "winner.txt").write_text("another complete publication")
        return publish(stage, output)

    monkeypatch.setattr(assembly.module.BUNDLE, "publish_bundle", competing)
    with pytest.raises(FileExistsError):
        assembly.module.build(**assembly.args)
    assert [path.name for path in assembly.args["output"].iterdir()] == ["winner.txt"]


def test_complete_manifest_covers_provenance_and_rejects_later_addition(assembly):
    assembly.module.build(**assembly.args)
    output = assembly.args["output"]
    manifest = LocalModelManifest.load(output / "runtime-manifest.json")
    assert "provenance/owner-original.py" in dict(manifest.files)
    assert "provenance/preparation.json" in dict(manifest.files)
    (output / "runtime/unlisted.py").write_text("unreviewed")
    with pytest.raises(ValueError, match="missing from its reviewed manifest"):
        manifest.verify(require_complete=True, require_unlinked=True)


@pytest.mark.parametrize("kind", ["hardlink", "directory"])
def test_wheel_file_admission_precedes_zip_parsing(assembly, monkeypatch, kind):
    path = next(assembly.wheels.glob("av-*.whl"))
    if kind == "hardlink":
        os.link(path, assembly.inputs / "wheel-alias.whl")
    else:
        path.unlink()
        path.mkdir()
    monkeypatch.setattr(assembly.module.BUNDLE, "wheel_metadata",
                        lambda *args, **kwargs: pytest.fail("An unadmitted wheel reached ZIP parsing"))
    with pytest.raises(ValueError, match="bounded independent"):
        assembly.module.build(**assembly.args)
    assert not assembly.args["output"].exists()


def test_unapproved_wheel_bytes_are_rejected_before_zip_parsing(assembly, monkeypatch):
    path = next(assembly.wheels.glob("av-*.whl"))
    path.write_bytes(path.read_bytes() + b"unreviewed appended bytes")
    monkeypatch.setattr(assembly.module.BUNDLE, "wheel_metadata",
                        lambda *args, **kwargs: pytest.fail("Unapproved bytes reached ZIP parsing"))
    with pytest.raises(ValueError, match="not uniquely admitted"):
        assembly.module.build(**assembly.args)
    assert not assembly.args["output"].exists()


def test_missing_explicit_native_input_publishes_nothing(assembly):
    shutil.rmtree(assembly.args["native_runtime"])
    with pytest.raises(FileNotFoundError):
        assembly.module.build(**assembly.args)
    assert not assembly.args["output"].exists()


def test_missing_native_dll_is_rejected(assembly):
    (assembly.args["native_runtime"] / "bin/msvcp140_1.dll").unlink()
    with pytest.raises(ValueError, match="missing"):
        assembly.module.build(**assembly.args)
    assert not assembly.args["output"].exists()


@pytest.mark.parametrize("name", ["bin/msvcp140.dll", "licenses/LICENSE.TXT"])
def test_regenerated_native_manifest_cannot_admit_tampering(assembly, name):
    root = assembly.args["native_runtime"]
    path = root / name
    path.write_bytes(path.read_bytes() + b"unreviewed")
    manifest = root / assembly.module.NATIVE.MANIFEST
    inner = json.loads(manifest.read_text())
    inner["files"][name] = digest(path)
    manifest.write_text(json.dumps(inner))
    with pytest.raises(ValueError):
        assembly.module.build(**assembly.args)
    assert not assembly.args["output"].exists()


@pytest.mark.parametrize("name", ["msvcp140.dll", "MSVCP140.DLL"])
def test_native_app_local_collision_is_rejected(assembly, name):
    wheel(assembly.wheels, "companion_windows_only", "1.0", extra={
        "companion_windows_only-1.0.data/data/" + name: b"existing independent wheel data"})
    assembly.relock()
    with pytest.raises(ValueError, match="collides"):
        assembly.module.build(**assembly.args)
    assert not assembly.args["output"].exists()


def test_changed_python_host_dll_is_rejected_without_replacement(assembly, monkeypatch):
    extract = assembly.module._extract_python
    observed = {}

    def corrupt(archive, destination):
        runtime = extract(archive, destination)
        path = runtime / "vcruntime140.dll"
        path.write_bytes(b"changed after admitted Python extraction")
        observed["changed_hash"] = digest(path)
        return runtime

    monkeypatch.setattr(assembly.module, "_extract_python", corrupt)
    with pytest.raises(ValueError, match="host DLL changed"):
        assembly.module.build(**assembly.args)
    assert observed["changed_hash"] != assembly.module.NATIVE.HOST_DLLS["vcruntime140.dll"]
    assert not assembly.args["output"].exists()


def test_complete_rebuild_survives_launcher_clock_changes(assembly, monkeypatch, tmp_path):
    import zipfile

    monkeypatch.setattr(zipfile.time, "localtime", lambda *args: (2020, 1, 1, 0, 0, 0, 2, 1, -1))
    first = assembly.module.build(**assembly.args)
    output = assembly.args["output"]
    first_inventory = json.loads((output / "runtime-manifest.json").read_text())["files"]
    launcher = output / "runtime/Scripts/companion-probe.exe"
    with ZipFile(launcher) as archive:
        info = archive.getinfo("__main__.py")
        assert info.date_time == (1980, 1, 1, 0, 0, 0)
        assert info.create_system == 0
        assert b"faster_whisper" in archive.read(info)
    record = output / "runtime/Lib/site-packages/faster_whisper-1.2.1.dist-info/RECORD"
    with record.open(newline="", encoding="utf-8") as stream:
        rows = [row for row in csv.reader(stream) if row[0].endswith("/companion-probe.exe")]
    checksum = base64.urlsafe_b64encode(hashlib.sha256(launcher.read_bytes()).digest()).rstrip(b"=").decode()
    assert len(rows) == 1
    assert rows[0][1:] == ["sha256=" + checksum, str(launcher.stat().st_size)]

    monkeypatch.setattr(zipfile.time, "localtime", lambda *args: (2026, 12, 3, 1, 30, 0, 3, 337, -1))
    assembly.args["output"] = tmp_path / "different-clock-output"
    second = assembly.module.build(**assembly.args)
    second_inventory = json.loads((assembly.args["output"] / "runtime-manifest.json").read_text())["files"]
    assert second_inventory == first_inventory
    assert second["manifest_sha256"] == first["manifest_sha256"]


def test_complete_rebuild_survives_host_text_newline_changes(assembly, monkeypatch, tmp_path):
    """Exercise both host defaults without rewriting any generated payload."""
    original_open = Path.open
    default_newline = "\n"

    def host_text_open(path, mode="r", buffering=-1, encoding=None, errors=None, newline=None):
        if "b" not in mode and any(flag in mode for flag in "wax") and newline is None:
            newline = default_newline
        return original_open(path, mode, buffering, encoding, errors, newline)

    monkeypatch.setattr(Path, "open", host_text_open)
    first = assembly.module.build(**assembly.args)
    first_root = assembly.args["output"]
    first_manifest = (first_root / "runtime-manifest.json").read_bytes()
    first_readme = (first_root / "READ-ME.txt").read_bytes()
    assert b"\n" in first_readme and b"\r\n" not in first_readme

    default_newline = "\r\n"
    assembly.args["output"] = tmp_path / "windows-text-default-output"
    second = assembly.module.build(**assembly.args)
    second_root = assembly.args["output"]
    assert (second_root / "READ-ME.txt").read_bytes() == first_readme
    assert (second_root / "runtime-manifest.json").read_bytes() == first_manifest
    assert second["manifest_sha256"] == first["manifest_sha256"]
    assert LocalModelManifest.load(second_root / "runtime-manifest.json").verify(
        require_complete=True, require_unlinked=True)["manifest_sha256"] == first["manifest_sha256"]


@pytest.mark.parametrize("version", ["2.3.5", "2.4.6", "9.9.9"])
def test_shared_packages_use_one_exact_inference_profile(assembly, version):
    inference = assembly.module.BUNDLE.read_lock(assembly.module.HERE / "windows-semantic-cp311.lock")
    core = assembly.module.BUNDLE.read_lock(assembly.module.HERE / "windows-cp311.lock")
    assert inference["numpy"][0] == "2.3.5"
    assert core["numpy"][0] == "2.4.6"
    wheel(assembly.wheels, "numpy", version, tag="cp311-cp311-win_amd64")
    assembly.relock()
    if version != inference["numpy"][0]:
        with pytest.raises(ValueError, match="inference profile: numpy"):
            assembly.module.build(**assembly.args)
        assert not assembly.args["output"].exists()
        return
    assembly.module.build(**assembly.args)
    output = assembly.args["output"]
    preparation = json.loads((output / "provenance/preparation.json").read_text())
    profile = output / "provenance/windows-semantic-cp311.lock"
    assert preparation["shared_dependency_profile"] == "windows-semantic-cp311.lock"
    assert preparation["shared_dependency_profile_sha256"] == digest(profile)
    assert profile.read_bytes() == (assembly.module.HERE / "windows-semantic-cp311.lock").read_bytes()
    assert "provenance/windows-semantic-cp311.lock" in dict(LocalModelManifest.load(output / "runtime-manifest.json").files)


def test_public_probe_preserves_os_rows_and_accepts_bundled_prerequisites(monkeypatch, tmp_path):
    probe = load("public_probe_native_closure_test", ROOT / "scripts/public_windows_asr_probe.py")
    rows = []
    for name in ("msvcrt.dll", "ucrtbase.dll", "msvcp_win.dll"):
        flags = probe.native_module_flags(name)
        assert flags == {"windows_baseline_crt": True, "vc_or_openmp": False}
        rows.append({"name": name, "path": "Windows/System32/" + name,
                     "sha256": "a" * 64, "in_bundled_runtime": False, **flags})
    for name in ("msvcp140.dll", "vcruntime140_1.dll", "libiomp5md.dll"):
        flags = probe.native_module_flags(name)
        assert flags == {"windows_baseline_crt": False, "vc_or_openmp": True}
        rows.append({"name": name, "path": "acquired/runtime/" + name,
                     "sha256": "b" * 64, "in_bundled_runtime": True, **flags})
    monkeypatch.setattr(probe, "loaded_modules", lambda runtime: rows)
    report = {}
    probe.require_bundled_native_modules(report, tmp_path, phase="synthetic_observation")
    assert report["loaded_native_modules"] == rows
    assert report["loaded_vc_or_openmp_all_bundled"] is True
    assert report["external_vc_or_openmp_modules"] == []
    assert report["native_closure_observations"][0]["loaded_native_modules"] == rows


@pytest.mark.parametrize("name", ["MSVCP140_1.DLL", "libomp.dll"])
def test_public_probe_rejects_borrowed_prerequisite_even_with_identical_bytes(monkeypatch, tmp_path, name):
    probe = load("public_probe_external_native_test", ROOT / "scripts/public_windows_asr_probe.py")
    flags = probe.native_module_flags(name)
    assert flags["vc_or_openmp"] and not flags["windows_baseline_crt"]
    # Matching bytes cannot authorize a different loader origin. Both rows stay
    # visible in the failed observation, including the borrowed prerequisite.
    rows = [
        {"name": name, "path": "acquired/runtime/" + name, "sha256": "c" * 64,
         "in_bundled_runtime": True, **flags},
        {"name": name, "path": "Windows/System32/" + name, "sha256": "c" * 64,
         "in_bundled_runtime": False, **flags},
    ]
    monkeypatch.setattr(probe, "loaded_modules", lambda runtime: rows)
    report = {}
    with pytest.raises(ValueError, match="loaded outside"):
        probe.require_bundled_native_modules(report, tmp_path, phase="synthetic_observation")
    assert report["loaded_native_modules"] == rows
    assert report["external_vc_or_openmp_modules"] == [rows[1]]
    assert report["loaded_vc_or_openmp_all_bundled"] is False
    assert report["native_closure_observations"][0]["loaded_native_modules"] == rows
