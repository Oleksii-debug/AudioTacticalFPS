"""Synthetic package preparation using the real product manifest verifier.

No downloaded runtime, native process, or model inference is used by these tests.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).parents[2]
SPEC = importlib.util.spec_from_file_location(
    "tested_nemo_preparer", ROOT / "packaging/prepare_nemo_diarization.py")
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


def checksum(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def snapshot(root):
    return {p.relative_to(root).as_posix(): checksum(p) for p in root.rglob("*") if p.is_file()}


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    archive = tmp_path / "runtime.zip"
    prefix = builder.PUBLIC.ARCHIVE_NAME.removesuffix(".zip") + "/"
    with ZipFile(archive, "w") as output:
        output.writestr(prefix + "bin/nemo-speech.exe", b"MZ synthetic executable; never run")
        output.writestr(prefix + "bin/dependency.dll", b"synthetic DLL; never loaded")
        output.writestr(prefix + "share/licenses/nemo-speech/LICENSE", b"Original runtime license\n")
        output.writestr(prefix + "share/licenses/nemo-speech/NOTICE", b"Original runtime attribution\n")
        output.writestr(prefix + "share/licenses/nemo-speech/THIRD_PARTY_NOTICES.md", b"Original third-party notices\n")
    stage = tmp_path / "stage"
    stage.mkdir()
    builder.PUBLIC.extract_runtime(archive, stage / "runtime")
    model = stage / builder.PUBLIC.MODEL_FILE
    model.parent.mkdir()
    model.write_bytes(b"GGUF synthetic reviewed fixture\n")
    licenses = stage / "licenses"
    licenses.mkdir()
    license_bytes = b"Original synthetic model license\n"
    (stage / builder.LICENSE).write_bytes(license_bytes)
    card = stage / builder.MODEL_CARD
    card.write_bytes(b"---\nlicense: openmdw-1.1\n---\nSynthetic original model card.\n")
    monkeypatch.setattr(builder.PUBLIC, "RUNTIME", dict(builder.PUBLIC.RUNTIME,
        archive_sha256=checksum(archive), archive_bytes=archive.stat().st_size))
    monkeypatch.setattr(builder.PUBLIC, "MODEL", dict(builder.PUBLIC.MODEL,
        sha256=checksum(model), bytes=model.stat().st_size))
    git_blob = hashlib.sha1(b"blob " + str(len(license_bytes)).encode() + b"\0" + license_bytes).hexdigest()
    monkeypatch.setattr(builder.PUBLIC, "ASSETS", tuple(
        (row[0], row[1], len(license_bytes), None, git_blob) if row[0] == builder.LICENSE else row
        for row in builder.PUBLIC.ASSETS))
    (stage / "provenance").mkdir()
    (stage / builder.INPUT_RECEIPT).write_text(json.dumps({
        "runtime": builder.PUBLIC.RUNTIME, "model": builder.PUBLIC.MODEL}), encoding="utf-8")

    def no_download(*args, **kwargs):
        raise AssertionError("Package preparation must never download inputs.")
    monkeypatch.setattr(builder.PUBLIC, "_download", no_download)
    return dict(stage=stage, runtime_archive=archive, reviewed_model_card_sha256=checksum(card),
                output=tmp_path / "ready", license_reviewed=True, assets_reviewed=True,
                runtime_profile=builder.UPSTREAM_PROFILE)


def test_complete_deterministic_relocatable_package_uses_product_verifier(inputs, tmp_path):
    before = snapshot(inputs["stage"])
    first = builder.prepare(**inputs)
    assert first["status"] == "PREPARED"
    assert first["native_execution_by_preparer"] == first["product_adapter_execution"] == "NOT_RUN"
    manifest = inputs["output"] / "runtime-manifest.json"
    reviewed = builder.inspect_runtime(manifest, expected_sha256=first["manifest_sha256"])
    assert reviewed.platform == "windows-x86_64"
    assert reviewed.manifest.engine == "nemo-diarization"
    assert reviewed.manifest.settings == {
        "protocol": "nemo-speech-diarize/1", "executable": builder.PUBLIC.EXE,
        "model": builder.PUBLIC.MODEL_FILE, "platform": "windows-x86_64",
    }
    assert reviewed.manifest.verify(require_complete=True, require_unlinked=True)["files"] == first["files"]
    assert (inputs["output"] / builder.LICENSE).read_bytes() == (inputs["stage"] / builder.LICENSE).read_bytes()
    for name in before:
        if name.startswith("runtime/"):
            assert checksum(inputs["output"] / name) == before[name]
    assert "Резонансу" in (inputs["output"] / "READ-ME.txt").read_text(encoding="utf-8")
    second = builder.prepare(**dict(inputs, output=tmp_path / "second"))
    assert second["manifest_sha256"] == first["manifest_sha256"]
    relocated = tmp_path / "relocated"
    inputs["output"].rename(relocated)
    assert builder.inspect_runtime(relocated / "runtime-manifest.json").manifest.manifest_sha256 == first["manifest_sha256"]
    assert snapshot(inputs["stage"]) == before


@pytest.mark.parametrize("license_reviewed,assets_reviewed", [(False, False), (False, True), (True, False)])
def test_explicit_review_is_required_before_output(inputs, license_reviewed, assets_reviewed):
    with pytest.raises(ValueError, match="review"):
        builder.prepare(**dict(inputs, license_reviewed=license_reviewed, assets_reviewed=assets_reviewed))
    assert not inputs["output"].exists()


@pytest.mark.parametrize("name", ["runtime", "model", "license", "card", "archive"])
def test_changed_input_is_rejected_without_publication(inputs, name):
    paths = {"runtime": inputs["stage"] / builder.PUBLIC.EXE,
             "model": inputs["stage"] / builder.PUBLIC.MODEL_FILE,
             "license": inputs["stage"] / builder.LICENSE,
             "card": inputs["stage"] / builder.MODEL_CARD,
             "archive": inputs["runtime_archive"]}
    target = paths[name]
    data = target.read_bytes()
    target.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    with pytest.raises(ValueError):
        builder.prepare(**inputs)
    assert not inputs["output"].exists()


def test_existing_destination_is_never_replaced(inputs):
    inputs["output"].mkdir()
    sentinel = inputs["output"] / "keep.txt"
    sentinel.write_bytes(b"Existing owner files")
    with pytest.raises(FileExistsError):
        builder.prepare(**inputs)
    assert snapshot(inputs["output"]) == {"keep.txt": checksum(sentinel)}


def test_output_cannot_be_nested_inside_the_source_stage(inputs):
    with pytest.raises(ValueError, match="separate"):
        builder.prepare(**dict(inputs, output=inputs["stage"] / "new-output"))
    assert not (inputs["stage"] / "new-output").exists()


@pytest.mark.parametrize("name", ["model", "archive"])
def test_hard_linked_inputs_are_rejected(inputs, tmp_path, name):
    source = inputs["stage"] / builder.PUBLIC.MODEL_FILE if name == "model" else inputs["runtime_archive"]
    os.link(source, tmp_path / "alias")
    with pytest.raises(ValueError, match="independent|hard link"):
        builder.prepare(**inputs)
    assert not inputs["output"].exists()


def test_publication_failure_preserves_inputs_and_removes_only_private_stage(inputs, monkeypatch):
    before = snapshot(inputs["stage"])

    def fail_publication(source, target):
        assert (source / "runtime-manifest.json").is_file()
        raise OSError("Synthetic publication failure")
    monkeypatch.setattr(builder, "publish_directory_no_replace", fail_publication)
    with pytest.raises(OSError, match="Synthetic publication"):
        builder.prepare(**inputs)
    assert not inputs["output"].exists()
    assert not list(inputs["output"].parent.glob("res07-nemo-prepare-*"))
    assert snapshot(inputs["stage"]) == before


def test_late_source_change_is_detected_before_publication(inputs, monkeypatch):
    inspect = builder.inspect_runtime
    calls = []

    def change_after_review(path, **kwargs):
        result = inspect(path, **kwargs)
        calls.append(path)
        if len(calls) == 1:
            (inputs["stage"] / builder.PUBLIC.MODEL_FILE).write_bytes(b"Changed while preparing")
        return result
    monkeypatch.setattr(builder, "inspect_runtime", change_after_review)
    with pytest.raises(ValueError, match="changed during preparation"):
        builder.prepare(**inputs)
    assert calls and not inputs["output"].exists()


def test_extra_stage_payload_is_not_silently_packaged(inputs):
    extra = inputs["stage"] / "unexpected.wav"
    extra.write_bytes(b"Unrelated content")
    with pytest.raises(ValueError, match="unlisted"):
        builder.prepare(**inputs)
    assert extra.read_bytes() == b"Unrelated content"
    assert not inputs["output"].exists()


@pytest.mark.parametrize("name", ["model", "notice", "license"])
def test_missing_required_payload_or_notice_is_rejected(inputs, name):
    notice = Path(builder.PUBLIC.EXE).parents[1] / "share/licenses/nemo-speech/NOTICE"
    target = {"model": builder.PUBLIC.MODEL_FILE, "notice": notice.as_posix(),
              "license": builder.LICENSE}[name]
    (inputs["stage"] / target).unlink()
    with pytest.raises(ValueError, match="missing"):
        builder.prepare(**inputs)
    assert not inputs["output"].exists()



@pytest.fixture
def utf8_helper():
    spec = importlib.util.spec_from_file_location(
        "tested_nemo_windows_utf8", ROOT / "packaging/nemo_windows_utf8.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ORIGINAL_PROCESS_MANIFEST = "<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\r\n<assembly xmlns='urn:schemas-microsoft-com:asm.v1' manifestVersion='1.0'>\r\n  <trustInfo xmlns=\"urn:schemas-microsoft-com:asm.v3\">\r\n    <security>\r\n      <requestedPrivileges>\r\n        <requestedExecutionLevel level='asInvoker' uiAccess='false' />\r\n      </requestedPrivileges>\r\n    </security>\r\n  </trustInfo>\r\n</assembly>\r\n".encode("utf-8")


def test_utf8_manifest_reproduces_the_actual_fixed_resource_without_changing_privileges(utf8_helper):
    from xml.etree import ElementTree as ET
    original = ORIGINAL_PROCESS_MANIFEST
    derived = utf8_helper.utf8_manifest(original)
    assert hashlib.sha256(original).hexdigest() == utf8_helper.ORIGINAL_MANIFEST_SHA256
    assert hashlib.sha256(derived).hexdigest() == utf8_helper.DERIVATIVE_MANIFEST_SHA256
    before, after = ET.fromstring(original), ET.fromstring(derived)
    namespace = "{urn:schemas-microsoft-com:asm.v3}"
    assert ET.tostring(before.find(namespace + "trustInfo")) == ET.tostring(after.find(namespace + "trustInfo"))
    page = after.find(namespace + "application/" + namespace + "windowsSettings/"
                      "{http://schemas.microsoft.com/SMI/2019/WindowsSettings}activeCodePage")
    assert page is not None and page.text == "UTF-8"
    assert original == ORIGINAL_PROCESS_MANIFEST


@pytest.mark.parametrize("damage", ("declaration", "existing-codepage", "duplicate-application"))
def test_utf8_manifest_refuses_unreviewed_structure(utf8_helper, damage):
    original = ORIGINAL_PROCESS_MANIFEST
    if damage == "declaration":
        original = b"<!DOCTYPE assembly []>" + original
    elif damage == "existing-codepage":
        original = utf8_helper.utf8_manifest(original)
    else:
        extra = (b'<application xmlns="urn:schemas-microsoft-com:asm.v3" />' * 2)
        original = original.replace(b"</assembly>", extra + b"</assembly>")
    with pytest.raises(ValueError):
        utf8_helper.utf8_manifest(original)


@pytest.mark.parametrize("damage", ("length", "digest", "hard-link"))
def test_fixed_executable_reader_refuses_changed_or_aliased_bytes(utf8_helper, tmp_path, damage):
    path = tmp_path / "nemo-speech.exe"
    original = b"Independent original; never executed"
    path.write_bytes(original)
    expected = hashlib.sha256(original).hexdigest()
    if damage == "length":
        path.write_bytes(original + b"extra")
    elif damage == "digest":
        path.write_bytes(b"X" + original[1:])
    else:
        os.link(path, tmp_path / "alias.exe")
    with pytest.raises(ValueError):
        utf8_helper._read(path, size=len(original), checksum=expected)


def synthetic_resource_backend(utf8_helper, monkeypatch, tmp_path):
    """Control only the Win32 resource seam; this is no native execution claim."""
    from types import SimpleNamespace
    original = b"MZ synthetic original resource fixture"
    derived = b"MZ synthetic derived resource fixture"
    target = tmp_path / "nemo-speech.exe"
    target.write_bytes(original)
    events = []
    state = {"replacement": False, "language": 1033, "source": ORIGINAL_PROCESS_MANIFEST,
             "derived": derived}
    class Resources:
        def read(self, path):
            assert Path(path) == target
            events.append("read")
            return (state["language"], utf8_helper.utf8_manifest(ORIGINAL_PROCESS_MANIFEST)
                    if state["replacement"] else state["source"])
        def replace(self, path, language, raw):
            assert Path(path) == target and language == 1033
            assert hashlib.sha256(raw).hexdigest() == utf8_helper.DERIVATIVE_MANIFEST_SHA256
            events.append("replace")
            target.write_bytes(state["derived"])
            state["replacement"] = True
    monkeypatch.setattr(utf8_helper, "os", SimpleNamespace(name="nt", path=os.path))
    monkeypatch.setattr(utf8_helper, "Resources", Resources)
    monkeypatch.setattr(utf8_helper, "ORIGINAL_BYTES", len(original))
    monkeypatch.setattr(utf8_helper, "ORIGINAL_SHA256", hashlib.sha256(original).hexdigest())
    monkeypatch.setattr(utf8_helper, "DERIVATIVE_BYTES", len(derived))
    monkeypatch.setattr(utf8_helper, "DERIVATIVE_SHA256", hashlib.sha256(derived).hexdigest())
    def identity(raw):
        assert raw in (original, derived)
        return {"unchanged_synthetic_code": True, "signature": "ABSENT"}
    monkeypatch.setattr(utf8_helper, "pe_identity", identity)
    return target, original, derived, state, events


def test_resource_preparation_binds_original_and_derived_complete_file_hashes(
        utf8_helper, monkeypatch, tmp_path):
    target, original, derived, state, events = synthetic_resource_backend(
        utf8_helper, monkeypatch, tmp_path)
    report = utf8_helper.prepare(target)
    assert target.read_bytes() == derived and events == ["read", "replace", "read"]
    assert report["original_sha256"] == hashlib.sha256(original).hexdigest()
    assert report["derived_sha256"] == hashlib.sha256(derived).hexdigest()
    assert bytes.fromhex(report["original_manifest_hex"]) == ORIGINAL_PROCESS_MANIFEST
    assert report["profile"] == builder.UTF8_PROFILE
    assert report["native_execution_by_preparer"] == "NOT_RUN"
    assert report["signing"] == "NOT_SIGNED"


@pytest.mark.parametrize("damage", ("language", "original-resource", "derived-bytes"))
def test_resource_replacement_cannot_accept_unreviewed_language_resource_or_output(
        utf8_helper, monkeypatch, tmp_path, damage):
    target, original, derived, state, events = synthetic_resource_backend(
        utf8_helper, monkeypatch, tmp_path)
    if damage == "language":
        state["language"] = 0
    elif damage == "original-resource":
        state["source"] = ORIGINAL_PROCESS_MANIFEST.replace(b"asInvoker", b"requireAdministrator")
    else:
        state["derived"] = b"X" + derived[1:]
    with pytest.raises(ValueError):
        utf8_helper.prepare(target)
    if damage != "derived-bytes":
        assert target.read_bytes() == original and events == ["read"]
    else:
        assert events == ["read", "replace"]


def test_default_product_preparation_changes_only_the_private_executable_and_records_derivative(
        inputs, monkeypatch):
    before = snapshot(inputs["stage"])
    calls = []
    def synthetic_derivative(path):
        calls.append(path)
        assert not path.is_relative_to(inputs["stage"])
        original = path.read_bytes()
        path.write_bytes(original + b" synthetic UTF8 resource")
        return {"profile": builder.UTF8_PROFILE, "original_sha256": hashlib.sha256(original).hexdigest(),
                "derived_sha256": checksum(path), "native_execution_by_preparer": "NOT_RUN"}
    monkeypatch.setattr(builder, "_prepare_utf8_runtime", synthetic_derivative)
    selected = {key: value for key, value in inputs.items() if key != "runtime_profile"}
    receipt = builder.prepare(**selected)
    assert len(calls) == 1 and snapshot(inputs["stage"]) == before
    result = inputs["output"]
    report = json.loads((result / "provenance/windows-utf8-runtime.json").read_text(encoding="utf-8"))
    preparation = json.loads((result / "provenance/preparation.json").read_text(encoding="utf-8"))
    assert preparation["runtime_profile"] == builder.UTF8_PROFILE
    assert preparation["runtime_derivative"] == report
    assert report["original_sha256"] == before[builder.PUBLIC.EXE]
    assert report["derived_sha256"] == checksum(result / builder.PUBLIC.EXE)
    assert report["derived_sha256"] != report["original_sha256"]
    for name, value in before.items():
        if name.startswith("runtime/") and name != builder.PUBLIC.EXE:
            assert checksum(result / name) == value
    reviewed = builder.inspect_runtime(result / "runtime-manifest.json",
                                       expected_sha256=receipt["manifest_sha256"])
    assert "provenance/windows-utf8-runtime.json" in dict(reviewed.manifest.files)
    reviewed.manifest.verify(require_complete=True, require_unlinked=True)
    assert builder.UTF8_NOTICE in (result / "READ-ME.txt").read_text(encoding="utf-8")


def test_resource_failure_never_publishes_or_changes_original_inputs(inputs, monkeypatch):
    before = snapshot(inputs["stage"])
    def fail_after_private_change(path):
        path.write_bytes(b"Changed only inside disposable private staging")
        raise OSError("original Win32 resource failure")
    monkeypatch.setattr(builder, "_prepare_utf8_runtime", fail_after_private_change)
    with pytest.raises(OSError, match="original Win32 resource"):
        builder.prepare(**dict(inputs, runtime_profile=builder.UTF8_PROFILE))
    assert snapshot(inputs["stage"]) == before and not inputs["output"].exists()
    assert not list(inputs["output"].parent.glob("res07-nemo-prepare-*"))


def test_unknown_runtime_profile_is_refused_before_preparation(inputs):
    with pytest.raises(ValueError, match="exact reviewed"):
        builder.prepare(**dict(inputs, runtime_profile="unreviewed"))
    assert not inputs["output"].exists()


def test_cli_defaults_to_the_explicit_fixed_utf8_profile(monkeypatch, tmp_path, capsys):
    received = []
    monkeypatch.setattr(builder, "prepare", lambda **args: received.append(args) or {"status": "CAPTURED"})
    builder.main(["--stage", str(tmp_path / "stage"), "--runtime-archive", str(tmp_path / "runtime.zip"),
                  "--reviewed-model-card-sha256", "a" * 64, "--output", str(tmp_path / "out"),
                  "--license-reviewed", "--assets-reviewed"])
    assert len(received) == 1 and received[0]["runtime_profile"] == builder.UTF8_PROFILE
    assert received[0]["license_reviewed"] is received[0]["assets_reviewed"] is True
    assert json.loads(capsys.readouterr().out) == {"status": "CAPTURED"}
