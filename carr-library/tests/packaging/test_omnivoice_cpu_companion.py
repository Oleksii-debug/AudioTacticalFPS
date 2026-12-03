"""Actual small-file CPU companion assembly; never runs native code or a model.

Only this test process replaces the original input pins with independent inert
fixtures. The real tar reader, PyPA Windows installer, native-supplement verifier,
full inventory and no-replace publisher all remain active.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import struct
import tarfile
from types import SimpleNamespace

import pytest

from tests.packaging.test_supplied_asr_companion import load, wheel, native_fixture


ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pe(payload=b""):
    value = bytearray(134)
    value[:2] = b"MZ"
    struct.pack_into("<I", value, 60, 128)
    value[128:] = b"PE\0\0\x64\x86"
    return bytes(value) + payload


@pytest.fixture
def assembly(tmp_path, monkeypatch):
    builder = load("omnivoice_cpu_builder_test", ROOT / "packaging/build_omnivoice_cpu_companion.py")
    inputs, destination = tmp_path / "inputs", tmp_path / "outputs"
    inputs.mkdir()
    destination.mkdir()
    native, host = native_fixture(builder, inputs, monkeypatch)
    archive_path = inputs / "python.tar.gz"
    python_files = {
        "python/python.exe": b"MZ inert Python fixture, must never execute",
        "python/Lib/os.py": b"# Inert original standard library.\n",
        "python/Lib/site-packages/old-bootstrap.py": b"remove only this new bootstrap\n",
        "python/Scripts/old-tool.exe": b"remove only this new bootstrap\n",
        **{"python/" + name: payload for name, payload in host.items()},
    }
    with tarfile.open(archive_path, "w:gz") as archive:
        for name, payload in python_files.items():
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    python_hash = digest(archive_path)
    python_record = inputs / "python-profile.json"
    python_record.write_text(json.dumps({"download": {"sha256": python_hash}}), encoding="utf-8")
    monkeypatch.setattr(builder, "PYTHON_ARCHIVE_SHA256", python_hash)
    monkeypatch.setattr(builder.COMMON, "PYTHON_PIN", python_record)
    wheels = inputs / "wheels"
    wheels.mkdir()
    numpy = wheel(wheels, "numpy", "1.26.4", tag="cp311-cp311-win_amd64",
                  extra={"numpy/_core/_multiarray_umath.pyd": b"inert extension fixture"})
    numpy_hash = digest(numpy)
    lock = inputs / "windows-omnivoice-cpu-cp311.lock"
    lock.write_bytes(("numpy==1.26.4 --hash=sha256:" + numpy_hash + "\n").encode("ascii"))
    monkeypatch.setattr(builder, "NUMPY_SHA256", numpy_hash)
    monkeypatch.setattr(builder, "WHEEL_LOCK", lock)
    payloads = {
        "binding/unified_model.py": b"raise RuntimeError('The builder must not import the binding')\n",
        "catalog/omnivoice_languages.tsv": b"en\tEnglish\nuk\tUkrainian\n",
        "models/omnivoice-base-Q4_K_M.gguf": b"GGUF independent base fixture\n",
        "models/omnivoice-tokenizer-Q4_K_M.gguf": b"GGUF independent tokenizer fixture\n",
        "native/libc++.dll": pe(b"original C++ support fixture"),
        "native/libunwind.dll": pe(b"original unwind support fixture"),
        "native/libomnivoice.dll": pe(b"new independent CPU candidate fixture"),
    }
    assets = {}
    native_candidate = inputs / "native-candidate"
    native_candidate.mkdir()
    for name, raw in payloads.items():
        path = (native_candidate if name.startswith("native/") else inputs) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        assets[name] = path
    monkeypatch.setattr(builder, "ORIGINAL_ASSETS", {
        name: digest(path) for name, path in assets.items() if name != "native/libomnivoice.dll"})
    # All native candidate paths are real independent files. Only this process
    # gives their inert fixture bytes independent pins; no native result is used.
    native_record = json.loads((ROOT / "packaging/omnivoice-cpu-native-inputs.json").read_text(encoding="utf-8"))
    for name in native_record["files"]:
        path = native_candidate / name
        if not name.startswith("native/"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(("Synthetic retained native input: " + name + "\n").encode("utf-8"))
        native_record["files"][name] = {"bytes": path.stat().st_size, "sha256": digest(path)}
    native_receipt = inputs / "original-native-receipt.json"
    native_receipt.write_text('{"scope":"SYNTHETIC_SMALL_FILE_FIXTURE_NOT_NATIVE_EVIDENCE"}\n', encoding="utf-8")
    native_record["native_receipt"].update(
        bytes=native_receipt.stat().st_size, sha256=digest(native_receipt))
    native_input_path = inputs / "independent-native-inputs.json"
    monkeypatch.setattr(builder, "NATIVE_INPUTS", native_input_path)

    def seal_native_fixture():
        native_input_path.write_text(json.dumps(native_record, sort_keys=True), encoding="utf-8")
        monkeypatch.setattr(builder, "NATIVE_INPUTS_SHA256", digest(native_input_path))
    seal_native_fixture()
    notice = inputs / "OWNER-NOTICE.txt"
    notice.write_text("Synthetic owner notice; no distribution or quality claim.\n", encoding="utf-8")
    args = {
        "python_archive": archive_path, "native_runtime": native, "wheelhouse": wheels,
        "binding": assets["binding/unified_model.py"], "catalog": assets["catalog/omnivoice_languages.tsv"],
        "model": assets["models/omnivoice-base-Q4_K_M.gguf"],
        "tokenizer": assets["models/omnivoice-tokenizer-Q4_K_M.gguf"],
        "libcxx": assets["native/libc++.dll"], "libunwind": assets["native/libunwind.dll"],
        "native_dll": assets["native/libomnivoice.dll"],
        "native_candidate": native_candidate, "native_receipt": native_receipt,
        "reviewed_native_dll_sha256": digest(assets["native/libomnivoice.dll"]),
        "output": destination / "пакет Ω", "notices": (notice,),
        "accept_model_license": True, "trust_reviewed_runtime": True,
    }
    return SimpleNamespace(builder=builder, args=args, inputs=inputs, destination=destination,
                           assets=assets, host=host, lock=lock, numpy=numpy, python_record=python_record,
                           native_record=native_record, seal_native_fixture=seal_native_fixture)


def no_publication(assembly):
    assert not assembly.args["output"].exists()
    assert list(assembly.destination.glob(".resonance-omnivoice-cpu-*")) == []


def test_real_install_seals_exact_inputs_and_preserves_original_host(assembly):
    result = assembly.builder.build(**assembly.args)
    output = assembly.args["output"]
    manifest_path = output / "companion-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert set(manifest) == {
        "schema", "profile", "python_archive_sha256", "source_commit", "ggml_commit",
        "device", "abi_version", "files"}
    assert manifest["device"] == "CPU" and manifest["abi_version"] == 4
    assert result["status"] == "PREPARED" and result["qualified_manifest"] is False
    assert result["native_execution"] == result["acoustic_acceptance"] == "NOT_RUN"
    assert result["manifest_sha256"] == digest(manifest_path)
    actual = {path.relative_to(output).as_posix(): digest(path)
              for path in output.rglob("*") if path.is_file() and path != manifest_path}
    assert actual == manifest["files"]
    assert result["files"] == len(actual)
    assert result["bytes"] == sum((output / name).stat().st_size for name in actual)
    for name, source in assembly.assets.items():
        assert (output / name).read_bytes() == source.read_bytes()
        assert manifest["files"][name] == digest(source)
        assert (output / name).stat().st_nlink == 1
    assert set(path.name for path in (output / "native").iterdir()) == {
        "libomnivoice.dll", "libc++.dll", "libunwind.dll"}
    assert not (output / "runtime/Lib/site-packages/old-bootstrap.py").exists()
    assert not (output / "runtime/Scripts/old-tool.exe").exists()
    assert (output / "runtime/Lib/site-packages/numpy/__init__.py").is_file()
    assert (output / "runtime/Lib/site-packages/numpy-1.26.4.dist-info/RECORD").is_file()
    assert not list(output.rglob("*.pyc"))
    for name, payload in assembly.host.items():
        assert (output / "runtime" / name).read_bytes() == payload
    native = assembly.builder.NATIVE
    assert native.verify_native_runtime(output / "provenance/native-runtime")["native_execution"] == "NOT_RUN"
    for name, (_size, checksum) in native.DLLS.items():
        assert digest(output / "runtime" / name) == checksum
    assert (output / "provenance" / assembly.lock.name).read_bytes() == assembly.lock.read_bytes()
    preparation = json.loads((output / "provenance/preparation.json").read_text(encoding="utf-8"))
    assert preparation["reviewed_native_dll_sha256"] == assembly.args["reviewed_native_dll_sha256"]
    assert preparation["original_binding_execution"] == "NOT_RUN"
    assert preparation["qualified_manifest"] is False
    assert all(str(assembly.inputs).encode() not in (output / name).read_bytes() for name in actual)
    assembly.args["output"] = assembly.destination / "second package"
    again = assembly.builder.build(**assembly.args)
    assert again["manifest_sha256"] == result["manifest_sha256"]


@pytest.mark.parametrize("flag", ["accept_model_license", "trust_reviewed_runtime"])
def test_explicit_acceptance_is_required_before_assembly(assembly, flag):
    assembly.args[flag] = False
    with pytest.raises(PermissionError):
        assembly.builder.build(**assembly.args)
    no_publication(assembly)


@pytest.mark.parametrize("value", ["", "a" * 63, "A" * 64, None, "0" * 64])
def test_native_candidate_needs_independent_exact_hash(assembly, value):
    assembly.args["reviewed_native_dll_sha256"] = value
    with pytest.raises(ValueError):
        assembly.builder.build(**assembly.args)
    no_publication(assembly)


@pytest.mark.parametrize("key", ["python_archive", "binding", "catalog", "model", "tokenizer",
                                  "libcxx", "libunwind", "native_dll"])
def test_changed_original_or_candidate_bytes_publish_nothing(assembly, key):
    source = assembly.args[key]
    source.write_bytes(source.read_bytes() + b"unreviewed change")
    with pytest.raises(ValueError):
        assembly.builder.build(**assembly.args)
    no_publication(assembly)


@pytest.mark.parametrize("kind", ["changed", "extra", "lock"])
def test_wheel_closure_cannot_expand_or_repin_itself(assembly, kind):
    if kind == "changed":
        assembly.numpy.write_bytes(assembly.numpy.read_bytes() + b"unreviewed ZIP trailer")
    elif kind == "extra":
        wheel(assembly.args["wheelhouse"], "unapproved", "1.0")
    else:
        assembly.lock.write_text("numpy==1.26.4 --hash=sha256:" + "0" * 64 + "\n", encoding="ascii")
    with pytest.raises(ValueError):
        assembly.builder.build(**assembly.args)
    no_publication(assembly)


def test_existing_destination_and_source_are_untouched(assembly):
    output = assembly.args["output"]
    output.mkdir()
    marker = output / "existing.txt"
    marker.write_bytes(b"another complete package")
    before = {name: path.read_bytes() for name, path in assembly.assets.items()}
    with pytest.raises(FileExistsError):
        assembly.builder.build(**assembly.args)
    assert list(output.iterdir()) == [marker]
    assert marker.read_bytes() == b"another complete package"
    assert before == {name: path.read_bytes() for name, path in assembly.assets.items()}


@pytest.mark.parametrize("kind", ["hardlink", "symlink", "directory", "repository", "input-tree"])
def test_aliases_and_private_output_boundaries_are_refused(assembly, monkeypatch, kind):
    source = assembly.args["model"]
    if kind == "hardlink":
        os.link(source, assembly.inputs / "model-alias.gguf")
    elif kind == "symlink":
        alias = assembly.inputs / "model-link.gguf"
        alias.symlink_to(source)
        assembly.args["model"] = alias
    elif kind == "directory":
        source.unlink()
        source.mkdir()
    elif kind == "repository":
        monkeypatch.setattr(assembly.builder, "REPOSITORY", assembly.destination)
    else:
        assembly.args["output"] = assembly.inputs / "nested-output"
    with pytest.raises((ValueError, OSError)):
        assembly.builder.build(**assembly.args)
    no_publication(assembly)


def test_cancel_before_io_leaves_all_sources_unchanged(assembly):
    before = {name: path.read_bytes() for name, path in assembly.assets.items()}
    with pytest.raises(InterruptedError):
        assembly.builder.build(**assembly.args, cancelled=lambda: True)
    no_publication(assembly)
    assert before == {name: path.read_bytes() for name, path in assembly.assets.items()}


def test_cancel_during_actual_model_copy_is_bounded_and_unpublished(assembly, monkeypatch):
    model = assembly.args["model"]
    raw = b"GGUF" + b"x" * (2 * 1024**2 + 17)
    model.write_bytes(raw)
    pins = dict(assembly.builder.ORIGINAL_ASSETS)
    pins["models/omnivoice-base-Q4_K_M.gguf"] = digest(model)
    monkeypatch.setattr(assembly.builder, "ORIGINAL_ASSETS", pins)
    observed = []

    def cancel():
        paths = list(assembly.destination.glob(
            ".resonance-omnivoice-cpu-*/companion/models/omnivoice-base-Q4_K_M.gguf"))
        if paths and paths[0].stat().st_size >= 1024**2:
            observed.append(paths[0].stat().st_size)
            return True
        return False

    with pytest.raises(InterruptedError):
        assembly.builder.build(**assembly.args, cancelled=cancel)
    assert observed and max(observed) <= 1024**2
    assert model.read_bytes() == raw
    no_publication(assembly)


@pytest.mark.parametrize("kind", ["runtime", "first-model", "unlisted", "lock"])
def test_later_copy_cannot_reseal_changed_admitted_stage(assembly, monkeypatch, kind):
    original = assembly.builder._copy_input
    changed = []

    def copying(source, destination, expected, **kwargs):
        result = original(source, destination, expected, **kwargs)
        if Path(destination).name == "omnivoice-tokenizer-Q4_K_M.gguf":
            stage = Path(destination).parents[1]
            target = {
                "runtime": stage / "runtime/python.exe",
                "first-model": stage / "models/omnivoice-base-Q4_K_M.gguf",
                "unlisted": stage / ".no-manifest",
                "lock": stage / "provenance" / assembly.lock.name,
            }[kind]
            target.write_bytes(b"mutation after independent admission")
            changed.append(target.name)
        return result

    monkeypatch.setattr(assembly.builder, "_copy_input", copying)
    with pytest.raises(ValueError):
        assembly.builder.build(**assembly.args)
    assert changed
    no_publication(assembly)


def test_static_native_architecture_is_checked_without_execution(assembly, monkeypatch):
    source = assembly.args["native_dll"]
    source.write_bytes(b"not an AMD64 PE")
    assembly.args["reviewed_native_dll_sha256"] = digest(source)
    assembly.native_record["files"]["native/libomnivoice.dll"] = {
        "bytes": source.stat().st_size, "sha256": digest(source)}
    assembly.seal_native_fixture()
    original = assembly.builder.NATIVE._pe_x64_bytes
    observed = []
    def check_actual_bytes(raw):
        if raw == source.read_bytes():
            observed.append(raw)
        return original(raw)
    monkeypatch.setattr(assembly.builder.NATIVE, "_pe_x64_bytes", check_actual_bytes)
    with pytest.raises(ValueError):
        assembly.builder.build(**assembly.args)
    assert observed == [source.read_bytes()]
    no_publication(assembly)


def test_competing_publication_retains_the_other_complete_output(assembly, monkeypatch):
    publish = assembly.builder.publish_noreplace

    def competing(stage, output, **kwargs):
        output.mkdir()
        (output / "winner.txt").write_bytes(b"existing winner")
        return publish(stage, output, **kwargs)

    monkeypatch.setattr(assembly.builder, "publish_noreplace", competing)
    with pytest.raises(FileExistsError):
        assembly.builder.build(**assembly.args)
    assert (assembly.args["output"] / "winner.txt").read_bytes() == b"existing winner"
    assert list(assembly.destination.glob(".resonance-omnivoice-cpu-*")) == []


def test_parent_replacement_is_refused_and_ambiguous_files_retained(assembly, monkeypatch):
    publish = assembly.builder.publish_noreplace
    original_parent = assembly.destination
    moved = original_parent.with_name("moved-owned-parent")
    primary = []

    def replaced(stage, output, **kwargs):
        original_parent.rename(moved)
        original_parent.mkdir()
        (original_parent / "unrelated.txt").write_bytes(b"new directory owner")
        try:
            return publish(stage, output, **kwargs)
        except (ValueError, OSError) as error:
            primary.append(error)
            raise

    monkeypatch.setattr(assembly.builder, "publish_noreplace", replaced)
    with pytest.raises((ValueError, OSError)) as caught:
        assembly.builder.build(**assembly.args)
    assert primary == [caught.value]
    assert any("ambiguous files were retained" in note for note in caught.value.__notes__)
    assert not assembly.args["output"].exists()
    assert (original_parent / "unrelated.txt").read_bytes() == b"new directory owner"
    retained = list(moved.glob(".resonance-omnivoice-cpu-*/companion"))
    assert len(retained) == 1 and (retained[0] / "companion-manifest.json").is_file()


def test_cleanup_failure_keeps_primary_input_rejection(assembly, monkeypatch):
    source = assembly.args["binding"]
    source.write_bytes(source.read_bytes() + b"wrong")
    remove = shutil.rmtree

    def cleanup(path, *args, **kwargs):
        if Path(path).name.startswith(".resonance-omnivoice-cpu-"):
            raise OSError("injected cleanup failure")
        return remove(path, *args, **kwargs)

    monkeypatch.setattr(assembly.builder.shutil, "rmtree", cleanup)
    with pytest.raises(ValueError, match="independent reviewed SHA256") as caught:
        assembly.builder.build(**assembly.args)
    assert any("injected cleanup failure" in note for note in caught.value.__notes__)
    assert not assembly.args["output"].exists()
    assert list(assembly.destination.glob(".resonance-omnivoice-cpu-*"))


@pytest.mark.parametrize("kind", ["parent", "work"])
def test_post_publication_identity_change_is_reported_without_removing_any_result(assembly, monkeypatch, kind):
    publish = assembly.builder.publish_noreplace
    observed = {}

    def replaced_after_commit(stage, output, **kwargs):
        work, parent = Path(stage).parent, Path(output).parent
        result = publish(stage, output, **kwargs)
        observed["manifest"] = (output / "companion-manifest.json").read_bytes()
        original = parent if kind == "parent" else work
        moved = original.with_name(original.name + "-retained")
        original.rename(moved)
        original.mkdir()
        marker = original / "unrelated.txt"
        marker.write_bytes(b"new directory owner after committed publication")
        observed.update(marker=marker, retained=moved,
                        committed=moved / output.name if kind == "parent" else output)
        return result

    monkeypatch.setattr(assembly.builder, "publish_noreplace", replaced_after_commit)
    with pytest.raises(RuntimeError, match="ambiguous files were retained"):
        assembly.builder.build(**assembly.args)
    assert observed["marker"].read_bytes() == b"new directory owner after committed publication"
    assert observed["retained"].is_dir()
    committed = observed["committed"]
    assert (committed / "companion-manifest.json").read_bytes() == observed["manifest"]
    assert (committed / "models/omnivoice-base-Q4_K_M.gguf").read_bytes() == assembly.args["model"].read_bytes()


def test_complete_native_notices_and_const_patch_keep_original_relative_paths(assembly):
    assembly.builder.build(**assembly.args)
    output, original = assembly.args["output"], assembly.args["native_candidate"]
    preserved = {name for name in assembly.native_record["files"] if not name.startswith("native/")}
    observed = {path.relative_to(output / "provenance/native-recovery").as_posix()
                for path in (output / "provenance/native-recovery").rglob("*") if path.is_file()}
    assert observed == preserved and len(preserved) == 34
    notices = [name for name in preserved if name.startswith("notices/")]
    assert len(notices) == 31
    assert len({Path(name).name for name in notices}) < len(notices)
    for name in preserved:
        target = output / "provenance/native-recovery" / name
        assert target.read_bytes() == (original / name).read_bytes()
        assert digest(target) == assembly.native_record["files"][name]["sha256"]
    assert (output / "provenance/omnivoice-cpu-native-inputs.json").read_bytes() == assembly.builder.NATIVE_INPUTS.read_bytes()
    assert (output / "provenance/original-native-qualification.json").read_bytes() == assembly.args["native_receipt"].read_bytes()
    report = json.loads((output / "provenance/preparation.json").read_text(encoding="utf-8"))
    assert report["native_candidate_files"] == 37
    assert report["prior_native_scope"] == "C_ABI_ONLY_NOT_PRODUCT_ADMISSION"
    assert report["legacy_binary_identity"] is False


@pytest.mark.parametrize("change", ["notice", "extra", "record", "receipt", "rehash-native"])
def test_retained_derivative_authority_cannot_be_replaced_by_caller_bytes(assembly, change):
    root = assembly.args["native_candidate"]
    if change == "notice":
        name = next(name for name in assembly.native_record["files"] if name.startswith("notices/"))
        (root / name).write_bytes(b"changed retained notice")
    elif change == "extra":
        (root / "unadmitted.py").write_bytes(b"never execute")
    elif change == "record":
        assembly.builder.NATIVE_INPUTS.write_bytes(assembly.builder.NATIVE_INPUTS.read_bytes() + b" ")
    elif change == "receipt":
        assembly.args["native_receipt"].write_bytes(b'{"invented":"PASS"}')
    else:
        source = assembly.args["native_dll"]
        source.write_bytes(pe(b"caller replacement"))
        assembly.args["reviewed_native_dll_sha256"] = digest(source)
    with pytest.raises(ValueError):
        assembly.builder.build(**assembly.args)
    no_publication(assembly)


def test_long_model_copy_cannot_reseal_a_changed_original_native_notice(assembly, monkeypatch):
    original = assembly.builder._copy_input
    name = next(name for name in assembly.native_record["files"] if name.startswith("notices/"))
    changed = []
    def copying(source, target, expected, **options):
        result = original(source, target, expected, **options)
        if Path(target).name == "omnivoice-tokenizer-Q4_K_M.gguf":
            (assembly.args["native_candidate"] / name).write_bytes(b"changed during model copy")
            changed.append(name)
        return result
    monkeypatch.setattr(assembly.builder, "_copy_input", copying)
    with pytest.raises(ValueError):
        assembly.builder.build(**assembly.args)
    assert changed == [name]
    no_publication(assembly)
