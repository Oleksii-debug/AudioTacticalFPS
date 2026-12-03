"""MusicGen setup admission/atomicity tests; no model or executable is run."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import zipfile

import pytest

from carr_library.audio import musicgen_setup as setup
from carr_library.audio.model_manifest import ModelManifestError
from carr_library.runtime_settings import EngineProfileStore


def make_runtime(root, payload=b"qualified runtime fixture"):
    archive = root / "runtime.zip"
    contents = {"runtime/python.exe": payload, "runtime/pythonw.exe": b"windowed fixture",
                "SOURCE-MATERIALS.json": b'{"scope":"unit fixture; no inference"}\n'}
    rows = {name: {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()} for name, raw in contents.items()}
    document = {"schema": setup.PACK_SCHEMA, "platform": "windows-x64", "engine": "musicgen",
                "source_commit": "a" * 40, "workflow_run_id": 123, "audiocraft_source": setup.AUDIOCRAFT_REVISION,
                "model_revision": setup.MODEL_REVISION, "model_id": "facebook/musicgen-small",
                "model_files_included": False, "generated_audio_included": False,
                "unpacked_bytes": sum(len(raw) for raw in contents.values()), "files": rows}
    raw = (json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n").encode()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as stream:
        for name, value in contents.items():
            stream.writestr(name, value)
        stream.writestr("runtime-pack.json", raw)
    runtime = {"archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
               "archive_bytes": archive.stat().st_size, "manifest_sha256": hashlib.sha256(raw).hexdigest(),
               "source_commit": "a" * 40, "workflow_run_id": 123, "files": len(rows),
               "unpacked_bytes": document["unpacked_bytes"]}
    return archive, runtime, contents


def selected_plan(monkeypatch, runtime):
    monkeypatch.setattr(setup, "WINDOWS_RUNTIME", runtime)
    monkeypatch.setattr(setup, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(setup.platform, "machine", lambda: "AMD64")
    return setup.plan()


def test_no_unqualified_runtime_identity_can_be_used(monkeypatch):
    monkeypatch.setattr(setup, "WINDOWS_RUNTIME", None)
    with pytest.raises(ModelManifestError, match="no qualified"):
        setup._runtime()


def test_plan_retains_all_six_original_model_pins_and_no_automatic_runtime_url(tmp_path, monkeypatch):
    _, runtime, _ = make_runtime(tmp_path)
    value = selected_plan(monkeypatch, runtime)
    assert len(value["files"]) == 6
    assert [row["sha256"] for row in value["files"]] == [row[5] for row in setup.ASSETS]
    assert value["download_bytes"] == sum(row[4] for row in setup.ASSETS)
    assert value["personal_noncommercial"] is True
    assert value["automatic_runtime_download"] is False


def test_exact_runtime_zip_is_verified_and_extracted_without_execution(tmp_path):
    archive, runtime, contents = make_runtime(tmp_path)
    stage = tmp_path / "stage"
    stage.mkdir()
    progress = Mock()
    result = setup._extract(archive, stage, runtime, cancelled=lambda: False, progress=progress)
    assert set(result) == set(contents) | {"runtime-pack.json"}
    for name, value in contents.items():
        assert (stage / name).read_bytes() == value
        assert result[name] == hashlib.sha256(value).hexdigest()
    assert progress.call_count >= len(contents)


def test_different_self_consistent_zip_cannot_replace_the_pinned_runtime(tmp_path):
    original = tmp_path / "original"
    other = tmp_path / "other"
    original.mkdir()
    other.mkdir()
    _, runtime, _ = make_runtime(original, b"AAAAAAAA")
    replacement, _, _ = make_runtime(other, b"BBBBBBBB")
    assert replacement.stat().st_size == runtime["archive_bytes"]
    stage = tmp_path / "stage"
    stage.mkdir()
    with pytest.raises(ModelManifestError, match="SHA-256"):
        setup._extract(replacement, stage, runtime, cancelled=lambda: False, progress=lambda *_: None)
    assert not list(stage.iterdir())


def test_inner_manifest_identity_is_required_even_with_the_right_archive_bytes(tmp_path):
    archive, runtime, _ = make_runtime(tmp_path)
    runtime["manifest_sha256"] = "0" * 64
    stage = tmp_path / "stage"
    stage.mkdir()
    with pytest.raises(ModelManifestError, match="manifest differs"):
        setup._extract(archive, stage, runtime, cancelled=lambda: False, progress=lambda *_: None)
    assert not list(stage.iterdir())


def test_cancelled_archive_review_never_extracts_files(tmp_path):
    archive, runtime, _ = make_runtime(tmp_path)
    stage = tmp_path / "stage"
    stage.mkdir()
    with pytest.raises(InterruptedError):
        setup._extract(archive, stage, runtime, cancelled=lambda: True, progress=lambda *_: None)
    assert not list(stage.iterdir())


def test_unsafe_windows_archive_members_are_rejected():
    for name in ("../escape", "runtime/../escape", "runtime/CON.txt", "runtime/stream:payload",
                 "runtime\\python.exe", "/runtime/python.exe", "runtime/trailing."):
        with pytest.raises((ValueError, ModelManifestError)):
            setup._name(name)


def test_declined_installation_does_not_touch_files_or_registration(tmp_path):
    with pytest.raises(PermissionError):
        setup.install(tmp_path / "library", tmp_path / "output", tmp_path / "runtime.zip", {},
                      approved=False)
    assert not list(tmp_path.iterdir())


def installation_fixture(tmp_path, monkeypatch):
    from carr_library import native_runtime
    archive, runtime, _ = make_runtime(tmp_path)
    library = tmp_path / "library"
    library.mkdir()
    database = library / "library.sqlite"
    database.write_bytes(b"owned synthetic library identity; no inference")
    value = selected_plan(monkeypatch, runtime)
    # Exercise the real archive, inventory and registry code using small model
    # fixtures. This is an installation protocol test, never an inference claim.
    fake_assets = tuple(("unit/model", setup.MODEL_REVISION, name, name, 5,
                         hashlib.sha256(b"model").hexdigest())
                        for name in ("state_dict.bin", "compression_state_dict.bin"))
    monkeypatch.setattr(setup, "ASSETS", fake_assets)
    value = setup.plan()
    monkeypatch.setattr(native_runtime, "_discover", lambda: None)
    @contextmanager
    def reserve(request, **kwargs):
        assert request.disk_bytes == value["disk_allowance_bytes"]
        yield SimpleNamespace(cancelled=kwargs["cancelled"])
    monkeypatch.setattr(setup.ResourceBroker, "for_app", lambda *args, **kwargs: SimpleNamespace(reserve=reserve))
    return archive, library, database, value


def test_cancelled_model_download_cleans_only_stage_and_publishes_no_profile(tmp_path, monkeypatch):
    archive, library, _, value = installation_fixture(tmp_path, monkeypatch)
    def cancelled_download(*args, **kwargs):
        raise InterruptedError("cancelled fixture download")
    monkeypatch.setattr(setup, "_download", cancelled_download)
    output = tmp_path / "new-musicgen"
    with pytest.raises(InterruptedError):
        setup.install(library, output, archive, value, approved=True)
    assert not output.exists()
    assert not list(tmp_path.glob(".musicgen-*"))
    assert not EngineProfileStore(library).snapshot().profiles


def test_library_replacement_during_setup_prevents_runtime_publication(tmp_path, monkeypatch):
    archive, library, database, value = installation_fixture(tmp_path, monkeypatch)
    def changed_library(row, target, **kwargs):
        target.write_bytes(b"model")
        previous = database.with_suffix(".old")
        if not previous.exists():
            database.rename(previous)
            database.write_bytes(b"replacement library")
    monkeypatch.setattr(setup, "_download", changed_library)
    output = tmp_path / "new-musicgen"
    with pytest.raises(ModelManifestError, match="library changed"):
        setup.install(library, output, archive, value, approved=True)
    assert not output.exists()
    assert not EngineProfileStore(library).snapshot().profiles
    assert (library / "library.old").read_bytes() == b"owned synthetic library identity; no inference"


def test_complete_small_installation_registers_only_the_verified_manifest(tmp_path, monkeypatch):
    archive, library, _, value = installation_fixture(tmp_path, monkeypatch)
    def local_model_fixture(row, target, **kwargs):
        target.write_bytes(b"model")
    monkeypatch.setattr(setup, "_download", local_model_fixture)
    output = tmp_path / "new-musicgen"
    profile = setup.install(library, output, archive, value, approved=True)
    assert profile.engine == "musicgen" and profile.enabled
    assert profile.manifest_path == str(output / "local-model.json")
    assert EngineProfileStore(library).snapshot().profile(profile.id) == profile
    manifest = EngineProfileStore(library).admit(profile.id, engine="musicgen").manifest
    assert manifest.trusted_weights and manifest.personal_noncommercial and manifest.license_accepted
    assert set(dict(manifest.files)) >= {"state_dict.bin", "compression_state_dict.bin", "runtime-pack.json"}
    assert not list(tmp_path.glob(".musicgen-*"))


def test_active_restore_marker_prevents_publication_before_database_replacement(tmp_path, monkeypatch):
    archive, library, _, value = installation_fixture(tmp_path, monkeypatch)
    def restore_started(row, target, **kwargs):
        target.write_bytes(b"model")
        (library / ".restore-incomplete").write_bytes(b"restore is active")
    monkeypatch.setattr(setup, "_download", restore_started)
    output = tmp_path / "new-musicgen"
    with pytest.raises(ModelManifestError, match="library changed"):
        setup.install(library, output, archive, value, approved=True)
    assert not output.exists()
    assert not EngineProfileStore(library).snapshot().profiles
    assert (library / ".restore-incomplete").read_bytes() == b"restore is active"


@pytest.mark.parametrize("change", ("restore-marker", "database-identity"))
def test_library_change_during_registration_retains_runtime_without_registering_profile(tmp_path, monkeypatch, change):
    archive, library, database, value = installation_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(setup, "_download", lambda row, target, **kwargs: target.write_bytes(b"model"))
    output = tmp_path / "new-musicgen"
    original_verify = setup.LocalModelManifest.verify
    changes = []
    def change_during_registration(manifest, *args, **kwargs):
        if manifest.root == output:
            changes.append(change)
            if change == "restore-marker":
                (library / ".restore-incomplete").write_bytes(b"restore began during registry verification")
            else:
                database.rename(database.with_suffix(".old"))
                database.write_bytes(b"replacement during registry verification")
        return original_verify(manifest, *args, **kwargs)
    monkeypatch.setattr(setup.LocalModelManifest, "verify", change_during_registration)
    with pytest.raises(ModelManifestError, match="retained at .*Registration did not finish: .*library changed"):
        setup.install(library, output, archive, value, approved=True)
    assert changes == [change]
    assert (output / "runtime/python.exe").is_file()
    assert (output / "local-model.json").is_file()
    assert not EngineProfileStore(library).snapshot().profiles
    assert not list(tmp_path.glob(".musicgen-*"))
