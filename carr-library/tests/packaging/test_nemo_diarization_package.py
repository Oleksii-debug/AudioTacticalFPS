"""Synthetic package preparation using the real product manifest verifier.

No downloaded runtime, native process, or model inference is used by these tests.
The resource worker is an explicit inert boundary double; its own complete
module tests the actual PE/resource and retained-process admission contract.
"""
import copy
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
    # This fixture isolates package wiring. It does not claim native resource
    # updates, Authenticode, or a qualified Windows executable.
    def derive(source, target, *, expected_sha256, expected_bytes):
        source, target = Path(source), Path(target)
        original = source.read_bytes()
        assert expected_sha256 == hashlib.sha256(original).hexdigest()
        assert expected_bytes == len(original)
        assert target.name == "nemo-speech.exe" and not target.exists()
        payload = original + b"\nInert UTF-8 derivative fixture; never executed.\n"
        with target.open("xb") as stream:
            assert stream.write(payload) == len(payload)
        receipt = dict(schema=1, kind="nemo-utf8-pack-derivation", status="DERIVED_ONLY",
            original=dict(bytes=len(original), sha256=expected_sha256),
            derived=dict(bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest()),
            two_independent_copies_equal=True, native_execution="NOT_RUN",
            unicode_model_path="NOT_RUN", synthetic_boundary="NO_NATIVE_OBSERVATION")
        derive.calls.append((source, target, copy.deepcopy(receipt)))
        return receipt
    derive.calls = []
    monkeypatch.setattr(builder.UTF8, "prepare_utf8_executable", derive)
    return dict(stage=stage, runtime_archive=archive, reviewed_model_card_sha256=checksum(card),
                output=tmp_path / "ready", license_reviewed=True, assets_reviewed=True)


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
        if name.startswith("runtime/") and name != builder.PUBLIC.EXE:
            assert checksum(inputs["output"] / name) == before[name]
    derivation_path = inputs["output"] / builder.UTF8_RECEIPT
    derivation = json.loads(derivation_path.read_text(encoding="utf-8"))
    assert derivation["synthetic_boundary"] == "NO_NATIVE_OBSERVATION"
    assert derivation["original"]["sha256"] == before[builder.PUBLIC.EXE]
    assert derivation["derived"]["sha256"] == checksum(inputs["output"] / builder.PUBLIC.EXE)
    assert derivation["derived"]["sha256"] != before[builder.PUBLIC.EXE]
    recorded = json.loads(manifest.read_text(encoding="utf-8"))
    assert recorded["files"][builder.PUBLIC.EXE] == derivation["derived"]["sha256"]
    assert recorded["files"][builder.UTF8_RECEIPT] == checksum(derivation_path)
    assert first["runtime_variant"] == "windows-utf8-manifest-v1"
    assert first["runtime_derivation"] == {
        "receipt": builder.UTF8_RECEIPT, "sha256": checksum(derivation_path),
        "original": derivation["original"], "derived": derivation["derived"]}
    assert first["native_resource_update"] == "TWO_MATCHING_COPIES_VERIFIED"
    assert first["native_signature_observation"] == "ORIGINAL_AND_TWO_COPIES_NOT_SIGNED"
    assert first["native_execution_scope"] == "NEMO_ENGINE_ONLY"
    prepared = json.loads((inputs["output"] / "provenance/preparation.json").read_text(encoding="utf-8"))
    assert prepared["runtime"] == builder.PUBLIC.RUNTIME
    assert prepared["runtime_derivation"] == first["runtime_derivation"]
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
    assert not builder.UTF8.prepare_utf8_executable.calls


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
    assert not builder.UTF8.prepare_utf8_executable.calls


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



@pytest.mark.parametrize("field", ["schema", "status", "original", "derived",
                                    "two_independent_copies_equal", "native_execution"])
def test_changed_utf8_receipt_refuses_publication(inputs, monkeypatch, field):
    actual = builder.UTF8.prepare_utf8_executable
    before = snapshot(inputs["stage"])
    def substitute(*args, **kwargs):
        value = actual(*args, **kwargs)
        changed = {"schema": True, "status": "PASS",
                   "original": {"bytes": 1, "sha256": "0" * 64},
                   "derived": {"bytes": 1, "sha256": "0" * 64},
                   "two_independent_copies_equal": False, "native_execution": "PASS"}
        value[field] = changed[field]
        return value
    monkeypatch.setattr(builder.UTF8, "prepare_utf8_executable", substitute)
    with pytest.raises(ValueError, match="receipt"):
        builder.prepare(**inputs)
    assert not inputs["output"].exists()
    assert snapshot(inputs["stage"]) == before
    assert not list(inputs["output"].parent.glob("res07-nemo-prepare-*"))


def test_settled_derivation_failure_keeps_originals_and_never_publishes(inputs, monkeypatch):
    actual = builder.UTF8.prepare_utf8_executable
    before, archive = snapshot(inputs["stage"]), inputs["runtime_archive"].read_bytes()
    failure = TimeoutError("Synthetic settled resource-worker deadline")
    def fail(*args, **kwargs):
        actual(*args, **kwargs)
        raise failure
    monkeypatch.setattr(builder.UTF8, "prepare_utf8_executable", fail)
    with pytest.raises(TimeoutError) as caught:
        builder.prepare(**inputs)
    assert caught.value is failure
    assert not inputs["output"].exists()
    assert snapshot(inputs["stage"]) == before
    assert inputs["runtime_archive"].read_bytes() == archive
    assert not list(inputs["output"].parent.glob("res07-nemo-prepare-*"))


@pytest.mark.parametrize("changed", ["dependency", "model", "original"])
def test_derivation_cannot_change_other_payload_or_pristine_extraction(inputs, monkeypatch, changed):
    actual = builder.UTF8.prepare_utf8_executable
    before = snapshot(inputs["stage"])
    def mutate(source, target, **kwargs):
        value = actual(source, target, **kwargs)
        depth = len(Path(builder.PUBLIC.EXE).parts) - 1
        selected = {"dependency": target.parent / "dependency.dll",
                    "model": target.parents[depth] / builder.PUBLIC.MODEL_FILE,
                    "original": source}[changed]
        selected.write_bytes(selected.read_bytes() + b"foreign mutation")
        return value
    monkeypatch.setattr(builder.UTF8, "prepare_utf8_executable", mutate)
    with pytest.raises(ValueError, match="another prepared payload|original extraction"):
        builder.prepare(**inputs)
    assert not inputs["output"].exists()
    assert snapshot(inputs["stage"]) == before


def test_late_original_archive_change_is_detected_before_publication(inputs, monkeypatch):
    actual = builder.UTF8.prepare_utf8_executable
    before = snapshot(inputs["stage"])
    def mutate(*args, **kwargs):
        value = actual(*args, **kwargs)
        archive = inputs["runtime_archive"]
        raw = archive.read_bytes()
        archive.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        return value
    monkeypatch.setattr(builder.UTF8, "prepare_utf8_executable", mutate)
    with pytest.raises(ValueError, match="SHA-256"):
        builder.prepare(**inputs)
    assert not inputs["output"].exists()
    assert snapshot(inputs["stage"]) == before
