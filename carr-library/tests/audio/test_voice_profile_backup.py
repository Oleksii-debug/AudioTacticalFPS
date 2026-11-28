"""Actual complete-library backup of passive, consented voice profile data.

The fixture uses real supplied package APIs and synthetic PCM/NPY, with no
acoustic engine. Backup, read-only verification, restore, local runtime
registration, review and native locks are the current production owners.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import struct

import pytest

from carr_library.application import LibraryApp
from carr_library import library_backup as backup
from carr_library.audio import capture_process, voice_profile_backup
from carr_library.audio.voice_profiles import VoiceProfileStore, managed_engines
from carr_library.backup_capacity import LARGE_SOURCE_PROFILE
from carr_library.runtime_settings import EngineProfileStore

from tests.audio.voice_profile_fixture import environment, tree_bytes


def _library(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    app = LibraryApp(f.library)
    workspace = app.create_workspace("Synthetic voice backup library")
    app.add_text(workspace, "Retained original", "Synthetic retained source.")
    return f, app, workspace


def _data(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in voice_profile_backup.state_paths(root)}


def _no_process(*args, **kwargs):
    pytest.fail("Passive backup, verification and restore must never start a voice or runtime worker.")


@pytest.mark.parametrize("capacity_profile", [None, LARGE_SOURCE_PROFILE])
def test_complete_backup_preserves_source_reviews_and_restores_dormant_until_explicit_rebind(
        tmp_path, monkeypatch, capacity_profile):
    f, app, workspace = _library(tmp_path, monkeypatch)
    row = f.prepared(active=True)
    source_state = f.store.snapshot()
    source_data = _data(f.library)
    source_runtime = f.runtimes.path.read_bytes()
    version_data = tree_bytes(f.version_dir(row))
    package_calls = len(f.runs)
    folder, target = tmp_path / "Backup", tmp_path / "Restored"

    with monkeypatch.context() as passive:
        passive.setattr(capture_process, "run_process", _no_process)
        digest = backup.create_backup(app, folder, capacity_profile=capacity_profile)
        assert digest == sha256((folder / "manifest.json").read_bytes()).hexdigest()
        archived = tree_bytes(folder)
        manifest = backup.verify_backup(folder, digest)
        if capacity_profile is None:
            assert manifest["version"] in (4, 5)
            assert "capacity_profile" not in manifest
        else:
            assert manifest["version"] == 6 and manifest["capacity_profile"] == LARGE_SOURCE_PROFILE
        names = {entry["path"] for entry in manifest["sidecars"]}
        assert "voice-profiles/index.json" in names
        assert not any(name.startswith("state/audio/") or "/leases/" in name for name in names)
        assert not any(name.endswith((".exe", ".py", ".pyd", ".dll", ".so")) for name in names)
        assert f.runtimes.path.relative_to(f.library).as_posix() not in names
        assert _data(f.library) == source_data and f.store.snapshot() == source_state
        assert f.runtimes.path.read_bytes() == source_runtime
        assert backup.restore_backup(folder, target, digest) == target
        assert tree_bytes(folder) == archived

    assert len(f.runs) == package_calls
    restored_app = LibraryApp(target)
    assert [item.id for item in restored_app.workspaces()] == [workspace]
    assert len(restored_app.search(workspace, "Synthetic")) == 1
    store = VoiceProfileStore(target)
    state = store.snapshot()
    restored, = state.profiles
    reference, = state.references
    assert restored == {**row, "state": "dormant", "reviewed": False}
    assert reference == {**source_state.references[0], "reviewed": False, "dormant": True}
    assert state.document["revision"] == source_state.document["revision"] + 1
    assert tree_bytes(store.root / "profiles" / row["id"] / row["version"]) == version_data
    assert _data(f.library) == source_data and f.store.snapshot() == source_state
    assert managed_engines(target) == ()
    runtimes = EngineProfileStore(target)
    assert runtimes.snapshot().profiles == () and not runtimes.path.exists()
    with pytest.raises(ValueError, match="dormant"):
        with store.use(row["id"], row["version"]):
            pass

    registration = runtimes.register(f.manifest, name="Explicitly reviewed restored runtime")
    assert registration.id != row["runtime_id"]
    assert registration.manifest_sha256 == row["runtime_sha256"]
    # A new local runtime registration does not review the restored reference.
    with pytest.raises(ValueError):
        store.review_profile(row["id"], row["version"], runtime_id=registration.id,
            expected_receipt_sha256=row["receipt_sha256"], acknowledged=True)
    assert store.snapshot().profiles[0]["state"] == "dormant"
    accepted_reference = store.review_reference(reference["id"], reference["sha256"], acknowledged=True)
    assert accepted_reference["reviewed"] is True and accepted_reference["dormant"] is False
    with pytest.raises(ValueError, match="dormant"):
        store.activate(row["id"], row["version"], expected_receipt_sha256=row["receipt_sha256"])
    reviewed = store.review_profile(row["id"], row["version"], runtime_id=registration.id,
        expected_receipt_sha256=row["receipt_sha256"], acknowledged=True)
    assert reviewed["state"] == "candidate" and reviewed["reviewed"] is True
    assert reviewed["runtime_id"] == registration.id and managed_engines(target) == ()
    receipt_path = store.root / "profiles" / row["id"] / row["version"] / "profile.json"
    assert receipt_path.read_bytes() == version_data["profile.json"]
    assert json.loads(receipt_path.read_bytes())["profile"]["runtime_id"] == row["runtime_id"]
    activated = store.activate(row["id"], row["version"], expected_receipt_sha256=row["receipt_sha256"])
    assert activated["state"] == "active"
    with store.use(row["id"], row["version"]) as use:
        assert use.cancelled() is False
        assert use.reviewed.manifest.manifest_sha256 == row["runtime_sha256"]
    assert len(f.runs) == package_calls  # Re-admission does not run inference or recreate a package.
    assert tree_bytes(folder) == archived and _data(f.library) == source_data


@pytest.mark.parametrize("state", ["revoked", "deleted"])
def test_restore_preserves_reference_withdrawal_and_revoked_or_deleted_profile_refusal(
        tmp_path, monkeypatch, state):
    f, app, _ = _library(tmp_path, monkeypatch)
    row = f.prepared(active=True)
    f.store.revoke_reference(row["reference_id"], reason="Synthetic permission withdrawn before backup")
    if state == "deleted":
        f.store.delete(row["id"], row["version"], acknowledged=True)
    before = f.store.snapshot()
    original_data = _data(f.library)
    folder, target = tmp_path / "Backup", tmp_path / "Restored"
    digest = backup.create_backup(app, folder)
    archived = tree_bytes(folder)
    backup.restore_backup(folder, target, digest)
    store = VoiceProfileStore(target)
    current = store.snapshot()
    saved, = current.profiles
    reference, = current.references
    assert saved["state"] == state and not saved["reviewed"]
    assert reference["revoked"] is True and not reference["reviewed"] and reference["dormant"] is True
    assert saved["revocation_reason"] == before.profiles[0]["revocation_reason"]
    assert (store.root / "profiles" / row["id"] / row["version"]).exists() is (state != "deleted")
    registration = EngineProfileStore(target).register(f.manifest, name="Current runtime cannot undo withdrawal")
    token = store.snapshot().token
    with pytest.raises(ValueError):
        store.review_reference(reference["id"], reference["sha256"], acknowledged=True)
    with pytest.raises(ValueError):
        store.review_profile(row["id"], row["version"], runtime_id=registration.id,
            expected_receipt_sha256=row["receipt_sha256"], acknowledged=True)
    with pytest.raises(ValueError):
        store.activate(row["id"], row["version"], expected_receipt_sha256=row["receipt_sha256"])
    with pytest.raises(ValueError):
        with store.use(row["id"], row["version"]):
            pass
    assert store.snapshot().token == token and managed_engines(target) == ()
    assert f.store.snapshot() == before and _data(f.library) == original_data
    assert tree_bytes(folder) == archived


@pytest.mark.parametrize("owner", ["profile", "reference"])
def test_actual_live_voice_or_reference_owner_prevents_complete_backup_until_released(
        tmp_path, monkeypatch, owner):
    f, app, _ = _library(tmp_path, monkeypatch)
    row = f.prepared(active=True)
    before = f.store.snapshot()
    original_data = _data(f.library)
    destination = tmp_path / "Refused backup"
    held = (f.store.use(row["id"], row["version"]) if owner == "profile"
            else f.store.reference_lock(row["reference_id"]))
    with held:
        with pytest.raises(RuntimeError, match="active"):
            backup.create_backup(app, destination)
        assert not destination.exists()
        assert f.store.snapshot() == before and _data(f.library) == original_data
    assert not list(tmp_path.glob(".carr-library-backup-*"))
    folder = tmp_path / "After owner settled"
    digest = backup.create_backup(app, folder)
    assert backup.verify_backup(folder, digest)["kind"] == "carr-library"
    assert f.store.snapshot() == before and _data(f.library) == original_data
    with f.store.profile_lock(row["id"], row["version"]), f.store.reference_lock(row["reference_id"]):
        pass


@pytest.mark.parametrize("target", ["reference", "asset"])
def test_same_size_restored_mtime_change_after_validation_never_publishes_backup(
        tmp_path, monkeypatch, target):
    f, app, _ = _library(tmp_path, monkeypatch)
    row = f.prepared(active=True)
    selected = (f.store.root / "references" / row["reference_id"] / "reference.wav"
                if target == "reference" else f.version_dir(row) / "references" /
                "packages" / row["id"] / row["version"] / "target_embedding.npy")
    name = selected.relative_to(f.library).as_posix()
    before, raw = selected.stat(), selected.read_bytes()
    original_token = f.store.snapshot().token
    phase = {"validated": False, "changed": False}
    validate, copy = backup._validate_voices, backup._copy_sidecar

    def observed_validation(db, root, **kwargs):
        result = validate(db, root, **kwargs)
        if Path(root) == f.library:
            phase["validated"] = True
        return result

    def change_before_real_copy(root, relative, destination, identity, cancelled):
        if Path(root) == f.library and relative == name and not phase["changed"]:
            assert phase["validated"]
            phase["changed"] = True
            changed = bytearray(raw)
            if target == "reference":
                changed[-2:] = struct.pack("<h", 123)
            else:
                changed[-4:] = struct.pack("<f", 0.75)
            selected.write_bytes(changed)
            os.utime(selected, ns=(before.st_atime_ns, before.st_mtime_ns))
            assert selected.stat().st_size == before.st_size
            assert selected.stat().st_mtime_ns == before.st_mtime_ns
        return copy(root, relative, destination, identity, cancelled)

    monkeypatch.setattr(backup, "_validate_voices", observed_validation)
    monkeypatch.setattr(backup, "_copy_sidecar", change_before_real_copy)
    destination = tmp_path / "Never complete"
    with pytest.raises(ValueError):
        backup.create_backup(app, destination)
    assert phase == {"validated": True, "changed": True}
    assert selected.read_bytes() != raw and selected.stat().st_size == before.st_size
    assert not destination.exists() and not list(tmp_path.glob(".carr-library-backup-*"))
    assert f.store.snapshot().token == original_token
    with pytest.raises(ValueError):
        f.store.verify_profile(row["id"], row["version"], active=True)
    with f.store.profile_lock(row["id"], row["version"]), f.store.reference_lock(row["reference_id"]):
        pass
