"""Real file/ZIP admission and transaction contracts; no engine is executed.

Only the qualified byte identities and installed-host boundary are synthetic.
The existing complete manifest verifier, registry and no-replace publisher run.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import socket
import stat
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest

from carr_library import local_transcription_setup as setup
from carr_library.runtime_settings import EngineProfileStore
from carr_library.transcription_receipt import DEFAULT_SETTINGS, PROTOCOL


def digest(raw):
    return sha256(raw).hexdigest()


def files_under(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


@pytest.fixture
def package(tmp_path, monkeypatch):
    application = tmp_path / "application"
    library = tmp_path / "Бібліотека 🧪"
    parent = tmp_path / "Мої програми 🧪"
    application.mkdir()
    library.mkdir()
    parent.mkdir()
    (library / "original.txt").write_bytes("Незмінне джерело 🧪".encode("utf-8"))
    assets = {
        "runtime/python.exe": b"INERT TEST INTERPRETER; NEVER EXECUTED",
        "worker/worker.py": b"raise AssertionError('The installer must never execute me.')\n",
        "models/small/model.bin": b"INERT TEST MODEL",
        "models/small/config.json": b"{}",
        "models/small/tokenizer.json": b"{}",
        "notices/README.txt": "Синтетичний тестовий пакет".encode("utf-8"),
    }
    manifest = {
        "schema_version": 1, "engine": "supplied-whisper",
        "model_id": "Synthetic recognition transaction fixture",
        "revision": "a" * 40, "license": "Synthetic fixture; no weights",
        "license_accepted": True, "trusted_weights": True,
        "files": {name: digest(raw) for name, raw in assets.items()},
        "settings": {
            "protocol": PROTOCOL, "interpreter": "runtime/python.exe",
            "worker": "worker/worker.py", "models_dir": "models", "model": "small",
            "languages": ["en", "uk"], "devices": ["cpu"], "compute_types": ["int8"],
            "tasks": ["transcribe"],
        },
    }
    raw = json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode("utf-8")
    manifest_sha = digest(raw)
    payload = {**assets, setup.MANIFEST: raw}
    archive = tmp_path / "Наданий пакет 🧪.zip"
    output = parent / "Локальне розпізнавання 🧪"
    host = Mock(return_value=application)
    monkeypatch.setattr(setup, "_host", host)
    monkeypatch.setattr(setup, "QUALIFIED_MANIFESTS", frozenset((manifest_sha,)))
    # A transaction must not execute any carrier, worker or network request.
    launch = Mock(side_effect=AssertionError("Installation started a process."))
    connect = Mock(side_effect=AssertionError("Installation accessed the network."))
    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr(socket, "create_connection", connect)

    def repack(rows=None, *, pin=True):
        rows = [(setup.ARCHIVE_PREFIX + name, data, 0)
                for name, data in payload.items()] if rows is None else rows
        with ZipFile(archive, "w") as zipped:
            for name, data, mode in rows:
                entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                entry.compress_type = ZIP_DEFLATED
                entry.create_system = 3 if mode else 0
                if mode:
                    entry.external_attr = mode << 16
                zipped.writestr(entry, data)
        encoded = archive.read_bytes()
        if pin:
            # Explicit synthetic known-byte admission reaches real inner gates.
            monkeypatch.setattr(setup, "QUALIFIED_ARCHIVES", {
                digest(encoded): {"bytes": len(encoded), "manifest_sha256": manifest_sha},
            })
        return encoded

    original = repack()

    def unpack(root=output):
        root.mkdir()
        for relative, data in payload.items():
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        return root

    return SimpleNamespace(application=application, library=library, parent=parent,
        output=output, archive=archive, assets=assets, payload=payload, manifest=manifest,
        manifest_sha=manifest_sha, original=original, host=host, launch=launch,
        connect=connect, repack=repack, unpack=unpack)


def assert_unpublished(package):
    assert not package.output.exists()
    assert not (package.library / "state/audio/engines.json").exists()
    assert not tuple(package.parent.glob(".resonance-recognition-*"))
    assert (package.library / "original.txt").read_bytes() == "Незмінне джерело 🧪".encode("utf-8")
    package.launch.assert_not_called()
    package.connect.assert_not_called()


def test_real_archive_installs_and_registers_without_starting_recognition(package):
    progress = []
    chosen = dict(DEFAULT_SETTINGS, model="large-v3", device="cuda",
        compute_type="float16", task="translate", language="fr", beam_size=3, output_vtt=True)
    result = setup.install_package(package.archive, package.output, package.library,
        approved=True, settings=chosen, name="Моє розпізнавання 🧪", progress=progress.append)
    assert result["status"] == "VERIFIED" and result["outcome"] == "INSTALLED"
    assert result["recognition_started"] is False
    assert files_under(package.output) == package.payload
    assert package.archive.read_bytes() == package.original
    assert not tuple(package.parent.glob(".resonance-recognition-*"))
    profile = EngineProfileStore(package.library).snapshot().profiles
    assert profile == (result["profile"],) and profile[0].enabled
    assert profile[0].manifest_path == str(package.output / setup.MANIFEST)
    assert profile[0].manifest_sha256 == package.manifest_sha
    assert result["settings"] == dict(chosen, model="small", device="cpu",
        compute_type="int8", task="transcribe", language="auto")
    assert [row["phase"] for row in progress if row["phase"] in ("verifying", "registering")] == [
        "verifying", "registering"]
    for phase in ("checking", "extracting"):
        rows = [row for row in progress if row["phase"] == phase]
        assert rows and rows[-1]["completed"] == rows[-1]["total"] > 0
    assert (package.library / "original.txt").read_bytes() == "Незмінне джерело 🧪".encode("utf-8")
    package.launch.assert_not_called()
    package.connect.assert_not_called()


def test_selecting_an_existing_package_reuses_identity_without_renaming_it(package):
    package.unpack()
    first = setup.select_installed(package.output, package.library, approved=True, name="Мій рушій")
    before = files_under(package.output)
    second = setup.select_installed(package.output, package.library, approved=True, name="Ignored rename")
    assert first["profile"] == second["profile"]
    assert second["outcome"] == "SELECTED" and second["recognition_started"] is False
    assert second["profile"].name == "Мій рушій"
    assert len(EngineProfileStore(package.library).snapshot().profiles) == 1
    assert files_under(package.output) == before == package.payload
    package.launch.assert_not_called()
    package.connect.assert_not_called()


def test_existing_different_profile_is_preserved_when_default_name_is_occupied(package):
    first_root = package.parent / "previous"
    package.unpack(first_root)
    first = setup.select_installed(first_root, package.library, approved=True, name="Рушій")
    package.unpack()
    second = setup.select_installed(package.output, package.library, approved=True, name="Рушій")
    snapshot = EngineProfileStore(package.library).snapshot()
    assert snapshot.profile(first["profile"].id) == first["profile"]
    assert second["profile"].id != first["profile"].id
    assert second["profile"].name == "Рушій (2)" and len(snapshot.profiles) == 2
    assert files_under(first_root) == package.payload


@pytest.mark.parametrize("operation", ["install", "select"])
def test_consent_precedes_all_installation_or_registry_access(package, operation):
    with pytest.raises(PermissionError, match="Approve"):
        if operation == "install":
            setup.install_package(package.archive, package.output, package.library)
        else:
            setup.select_installed(package.output, package.library)
    package.host.assert_not_called()
    assert_unpublished(package)


def test_unqualified_archive_cannot_write_even_when_size_is_preserved(package):
    raw = bytearray(package.original)
    raw[-1] ^= 1
    package.archive.write_bytes(raw)
    with pytest.raises(ValueError, match="differs from the qualified"):
        setup.install_package(package.archive, package.output, package.library, approved=True)
    assert_unpublished(package)


@pytest.mark.parametrize("change", ["asset", "manifest", "extra"])
def test_selected_runtime_must_still_match_the_independent_qualified_identity(package, change):
    package.unpack()
    if change == "asset":
        (package.output / "models/small/model.bin").write_bytes(b"DIFFERENT")
    elif change == "extra":
        (package.output / "unlisted.py").write_bytes(b"raise SystemExit")
    else:
        value = dict(package.manifest, model_id="Self-rehashed replacement")
        (package.output / setup.MANIFEST).write_text(json.dumps(value), encoding="utf-8")
    before = files_under(package.output)
    with pytest.raises(ValueError):
        setup.select_installed(package.output, package.library, approved=True)
    assert files_under(package.output) == before
    assert not (package.library / "state/audio/engines.json").exists()
    package.launch.assert_not_called()


@pytest.mark.parametrize("change", ["outside-prefix", "case-alias", "symlink", "extra-file", "asset-bytes"])
def test_real_zip_member_admission_rejects_unsafe_or_changed_payload(package, change):
    rows = [(setup.ARCHIVE_PREFIX + name, raw, 0) for name, raw in package.payload.items()]
    if change == "outside-prefix":
        rows[0] = ("../escape.exe", rows[0][1], 0)
    elif change == "case-alias":
        rows.append((rows[0][0].upper().replace(setup.ARCHIVE_PREFIX.upper(), setup.ARCHIVE_PREFIX),
                     rows[0][1], 0))
    elif change == "symlink":
        rows[0] = (rows[0][0], b"elsewhere", stat.S_IFLNK | 0o777)
    elif change == "extra-file":
        rows.append((setup.ARCHIVE_PREFIX + "extra.py", b"raise SystemExit", 0))
    else:
        rows[0] = (rows[0][0], b"CHANGED INTERPRETER", 0)
    package.repack(rows)
    with pytest.raises(ValueError):
        setup.install_package(package.archive, package.output, package.library, approved=True)
    assert_unpublished(package)


def test_existing_destination_is_never_replaced(package):
    package.output.mkdir()
    (package.output / "mine.txt").write_bytes(b"retain")
    with pytest.raises(FileExistsError):
        setup.install_package(package.archive, package.output, package.library, approved=True)
    assert files_under(package.output) == {"mine.txt": b"retain"}
    assert not (package.library / "state/audio/engines.json").exists()
    assert not tuple(package.parent.glob(".resonance-recognition-*"))


def test_archive_with_hardlink_alias_is_refused_before_extraction(package):
    alias = package.archive.with_name("archive-alias.zip")
    os.link(package.archive, alias)
    with pytest.raises(ValueError, match="complete qualified"):
        setup.install_package(package.archive, package.output, package.library, approved=True)
    assert alias.read_bytes() == package.original
    assert_unpublished(package)


@pytest.mark.parametrize("phase", ["checking", "extracting", "verifying"])
def test_stop_before_publication_cleans_only_the_owned_temporary_tree(package, phase):
    cancelled = False
    sentinel = package.parent / "existing.txt"
    sentinel.write_bytes(b"mine")
    def progress(row):
        nonlocal cancelled
        if row["phase"] == phase and (phase == "verifying" or row["completed"]):
            cancelled = True
    with pytest.raises(InterruptedError):
        setup.install_package(package.archive, package.output, package.library, approved=True,
            progress=progress, cancelled=lambda: cancelled)
    assert sentinel.read_bytes() == b"mine"
    assert_unpublished(package)


def test_stop_after_publication_retains_verified_files_without_registering(package):
    cancelled = False
    def progress(row):
        nonlocal cancelled
        if row["phase"] == "registering":
            cancelled = True
    with pytest.raises(InterruptedError):
        setup.install_package(package.archive, package.output, package.library, approved=True,
            progress=progress, cancelled=lambda: cancelled)
    assert files_under(package.output) == package.payload
    assert not (package.library / "state/audio/engines.json").exists()
    assert not tuple(package.parent.glob(".resonance-recognition-*"))
    package.launch.assert_not_called()


def test_parent_replacement_cannot_redirect_publication_or_cleanup(package, monkeypatch):
    original_review = setup._review
    moved = package.parent.with_name("retained-original-parent")
    def replace_after_real_review(*args, **kwargs):
        reviewed = original_review(*args, **kwargs)
        package.parent.rename(moved)
        package.parent.mkdir()
        (package.parent / "new-owner.txt").write_bytes(b"do not delete")
        return reviewed
    monkeypatch.setattr(setup, "_review", replace_after_real_review)
    with pytest.raises((ValueError, RuntimeError)):
        setup.install_package(package.archive, package.output, package.library, approved=True)
    assert files_under(package.parent) == {"new-owner.txt": b"do not delete"}
    assert not (package.library / "state/audio/engines.json").exists()
    retained = tuple(moved.glob(".resonance-recognition-*/package"))
    assert len(retained) == 1 and files_under(retained[0]) == package.payload
    package.launch.assert_not_called()


def test_replacement_stage_cannot_receive_the_original_review_authority(package, monkeypatch):
    original_review = setup._review
    def replace_after_real_review(path, *args, **kwargs):
        reviewed = original_review(path, *args, **kwargs)
        stage = Path(path).parent
        retained = stage.with_name("original-package")
        stage.rename(retained)
        shutil.copytree(retained, stage)
        (stage / "worker/worker.py").write_bytes(b"unreviewed")
        return reviewed
    monkeypatch.setattr(setup, "_review", replace_after_real_review)
    with pytest.raises((ValueError, RuntimeError)):
        setup.install_package(package.archive, package.output, package.library, approved=True)
    assert_unpublished(package)


def test_registration_failure_keeps_completed_installation_for_explicit_retry(package, monkeypatch):
    original_register = EngineProfileStore.register
    monkeypatch.setattr(EngineProfileStore, "register", Mock(side_effect=OSError("Registry unavailable")))
    with pytest.raises(RuntimeError, match="files remain.*Select that installed folder"):
        setup.install_package(package.archive, package.output, package.library, approved=True)
    assert files_under(package.output) == package.payload
    assert not (package.library / "state/audio/engines.json").exists()
    monkeypatch.setattr(EngineProfileStore, "register", original_register)
    result = setup.select_installed(package.output, package.library, approved=True)
    assert result["outcome"] == "SELECTED" and result["recognition_started"] is False
    package.launch.assert_not_called()


def test_presentation_observer_cannot_turn_a_verified_installation_into_failure(package):
    observer = Mock(side_effect=RuntimeError("Closed presentation"))
    result = setup.install_package(package.archive, package.output, package.library,
                                   approved=True, progress=observer)
    assert result["status"] == "VERIFIED" and observer.call_count
    assert files_under(package.output) == package.payload
    package.launch.assert_not_called()
