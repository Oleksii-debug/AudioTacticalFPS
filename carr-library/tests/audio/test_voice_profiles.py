"""Current consent/profile store against real passive APIs and finite files.

No synthetic sample or prepared vector is acoustic qualification. The shared
fixture runs the fixed package child and supplied data-only APIs, while all
source/manifest/CAS/native-lock checks are current production code.
"""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import threading
from types import SimpleNamespace
import wave
import zipfile

import pytest

from carr_library.audio import capture_process, jobs, voice_profiles as profiles
from carr_library.audio.capture_types import AudioCleanupPending
from carr_library.audio.model_manifest import LocalModelManifest
from carr_library.ingest.writer_guard import WriterBusy, exclusive_writer
from carr_library.sync.crypto import decrypt_file

from tests.audio.voice_profile_fixture import (
    CONSENT, TRANSCRIPT, environment, replace_same_bytes, tree_bytes, write_npy, write_pcm,
)


@pytest.mark.parametrize("channels", [1, 2])
def test_reference_retains_exact_pcm_permission_and_unreviewed_state(tmp_path, monkeypatch, channels):
    f = environment(tmp_path, monkeypatch)
    write_pcm(f.source, channels=channels)
    raw = f.source.read_bytes()
    before = f.store.snapshot()
    row = f.reference(approved=False)
    current = f.store.snapshot()
    assert current.document["revision"] == before.document["revision"] + 1
    assert current.references == (row,) and not row["reviewed"]
    assert not current.profiles and not f.runs
    directory = f.store.root / "references" / row["id"]
    assert (directory / "reference.wav").read_bytes() == raw == f.source.read_bytes()
    record = json.loads((directory / "reference.json").read_bytes())
    assert record["transcript"] == TRANSCRIPT and record["consent"] == CONSENT
    assert record["audio_sha256"] == sha256(raw).hexdigest()
    assert record["audio"]["channels"] == channels
    assert record["audio"]["frames"] == 6 // channels
    assert record["audio"]["peak"] == 32768
    assert record["audio"]["clipped_samples"] == 2
    assert record["audio"]["zero_samples"] == 2
    assert profiles.VoiceProfileStore(f.library).snapshot().document == current.document
    assert "quality" not in record["audio"] and "speaker_verified" not in record


@pytest.mark.parametrize("fault", [
    "missing", "not-confirmed", "integer-confirmation", "extra", "blank-authority", "integer-export",
])
def test_invalid_consent_never_retains_a_reference(tmp_path, monkeypatch, fault):
    f = environment(tmp_path, monkeypatch)
    consent = dict(CONSENT)
    if fault == "missing":
        del consent["source"]
    elif fault == "not-confirmed":
        consent["permission_confirmed"] = False
    elif fault == "integer-confirmation":
        consent["permission_confirmed"] = 1
    elif fault == "extra":
        consent["automatic"] = True
    elif fault == "blank-authority":
        consent["authority"] = " "
    else:
        consent["export_allowed"] = 1
    before, raw = f.store.snapshot(), f.source.read_bytes()
    with pytest.raises(ValueError):
        f.store.import_reference(f.source, name="Reference", transcript=TRANSCRIPT, consent=consent)
    assert f.store.snapshot() == before
    assert not f.store.root.exists() and f.source.read_bytes() == raw and not f.runs


@pytest.mark.parametrize("fault", ["width", "rate", "channels", "empty", "truncated", "oversized-header"])
def test_invalid_pcm_geometry_is_refused_before_retention(tmp_path, monkeypatch, fault):
    f = environment(tmp_path, monkeypatch)
    if fault == "width":
        write_pcm(f.source, width=1)
    elif fault == "rate":
        write_pcm(f.source, rate=4000)
    elif fault == "channels":
        write_pcm(f.source, channels=3)
    elif fault == "empty":
        write_pcm(f.source, samples=())
    elif fault == "truncated":
        f.source.write_bytes(f.source.read_bytes()[:-2])
    else:
        raw = bytearray(f.source.read_bytes())
        # The real RIFF data header declares >120 seconds without allocating it.
        struct.pack_into("<I", raw, 40, 24000 * 121 * 2)
        f.source.write_bytes(raw)
    before, raw = f.store.snapshot(), f.source.read_bytes()
    with pytest.raises((ValueError, EOFError, wave.Error)):
        f.reference(approved=False)
    assert f.store.snapshot() == before and not f.runs
    assert f.source.read_bytes() == raw and not f.store.root.exists()


@pytest.mark.parametrize("fault", ["acknowledgement", "digest", "reference-changed"])
def test_reference_review_requires_the_exact_displayed_sample(tmp_path, monkeypatch, fault):
    f = environment(tmp_path, monkeypatch)
    row = f.reference(approved=False)
    before = f.store.snapshot()
    selected = f.store.root / "references" / row["id"] / "reference.wav"
    if fault == "reference-changed":
        raw = selected.read_bytes()
        selected.write_bytes(raw[:-2] + b"\x01\x00")
    with pytest.raises(ValueError):
        f.store.review_reference(row["id"],
            "0" * 64 if fault == "digest" else row["sha256"],
            acknowledged=fault != "acknowledgement")
    assert f.store.snapshot() == before and not f.runs
    assert not f.store.snapshot().references[0]["reviewed"]


@pytest.mark.parametrize("engine", ["holos", "openvoice", "omnivoice"])
def test_actual_package_preparation_review_activation_are_distinct(tmp_path, monkeypatch, engine):
    f = environment(tmp_path, monkeypatch)
    row = f.prepared(engine=engine, languages=("uk",))
    directory = f.version_dir(row)
    frozen = tree_bytes(directory)
    assert row["state"] == "candidate" and row["reviewed"] is False
    assert [item["operation"] for item in f.runs] == ["prepare", "install", "activate"]
    assert all(item["completed"] and not item["stderr"] for item in f.runs)
    assert not list(directory.glob(".package-request-*.json"))
    receipt = json.loads((directory / "profile.json").read_bytes())
    assert sha256((directory / "profile.json").read_bytes()).hexdigest() == row["receipt_sha256"]
    assert receipt["package_manifest"]["engine"] == {"id": engine, "compatibility_version": 1}
    assert receipt["profile"]["reference_id"] == row["reference_id"]
    assert set(receipt["files"]) == set(frozen) - {"profile.json"}
    for name, entry in receipt["files"].items():
        assert entry == {"sha256": sha256(frozen[name]).hexdigest(), "size_bytes": len(frozen[name])}
    if engine == "omnivoice":
        installed = directory / "references" / "packages" / row["id"] / row["version"]
        assert (installed / "reference.wav").read_bytes() == f.source.read_bytes()
        assert (installed / "reference.txt").read_text(encoding="utf-8") == TRANSCRIPT
    with pytest.raises(ValueError, match="Review"):
        f.store.activate(row["id"], row["version"], expected_receipt_sha256=row["receipt_sha256"])
    with pytest.raises(ValueError):
        f.store.review_profile(row["id"], row["version"],
            expected_receipt_sha256="0" * 64, acknowledged=True)
    reviewed = f.store.review_profile(row["id"], row["version"],
        expected_receipt_sha256=row["receipt_sha256"], acknowledged=True)
    assert reviewed["reviewed"] and reviewed["state"] == "candidate"
    active = f.store.activate(row["id"], row["version"],
        expected_receipt_sha256=row["receipt_sha256"])
    assert active["state"] == "active" and tree_bytes(directory) == frozen
    reopened = profiles.VoiceProfileStore(f.library)
    assert reopened.verify_profile(row["id"], row["version"], active=True)[0] == active
    assert len(f.runs) == 3


@pytest.mark.parametrize("engine", ["holos", "openvoice"])
def test_missing_genuine_prepared_asset_stays_waiting_without_child(tmp_path, monkeypatch, engine):
    f = environment(tmp_path, monkeypatch)
    row = f.pending(engine=engine)
    before = f.store.snapshot()
    with pytest.raises(profiles.VoiceInputRequired, match="WAITING_INPUT"):
        f.store.prepare_profile(row["id"], row["version"])
    assert f.store.snapshot() == before and not f.version_dir(row).exists() and not f.runs


@pytest.mark.parametrize("fault", [
    "shape", "object-dtype", "fortran", "version", "nan", "infinity", "extra-payload", "truncated",
])
def test_prepared_npy_is_real_bounded_finite_data_and_never_pickle(tmp_path, monkeypatch, fault):
    f = environment(tmp_path, monkeypatch)
    row = f.pending()
    options = {}
    if fault == "shape":
        options["shape"] = (2, 128, 1)
    elif fault == "object-dtype":
        options["dtype"] = "|O"
    elif fault == "fortran":
        options["fortran"] = True
    elif fault == "version":
        options["major"] = 4
    elif fault in {"nan", "infinity"}:
        options["values"] = (float("nan" if fault == "nan" else "inf"),) + (0.125,) * 255
    elif fault == "extra-payload":
        options["suffix"] = b"foreign"
    asset = write_npy(tmp_path / "invalid.npy", **options)
    if fault == "truncated":
        asset.write_bytes(asset.read_bytes()[:-1])
    raw, before = asset.read_bytes(), f.store.snapshot()
    with pytest.raises((ValueError, EOFError, struct.error)):
        f.store.prepare_profile(row["id"], row["version"], prepared_assets={"target_embedding": asset})
    assert asset.read_bytes() == raw and f.store.snapshot() == before and not f.runs
    assert f.row(row)["state"] == "waiting-input" and f.row(row)["receipt_sha256"] is None
    assert not (f.version_dir(row) / "profile.json").exists()


@pytest.mark.parametrize("major,dtype", [(1, "<f4"), (2, "<f8"), (3, "<f4")])
def test_observed_npy_versions_are_copied_exactly_through_supplied_api(tmp_path, monkeypatch, major, dtype):
    f = environment(tmp_path, monkeypatch)
    row = f.pending()
    asset = f.asset(major=major, dtype=dtype)
    raw = asset.read_bytes()
    result = f.store.prepare_profile(row["id"], row["version"], prepared_assets={"target_embedding": asset})
    installed = f.version_dir(row) / "references" / "packages" / row["id"] / row["version"]
    assert (installed / "target_embedding.npy").read_bytes() == raw
    assert result["state"] == "candidate" and not result["reviewed"]
    assert len(f.runs) == 3 and asset.read_bytes() == raw


def test_unreviewed_reference_and_duplicate_versions_never_gain_authority(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    reference = f.reference(approved=False)
    before = f.store.snapshot()
    with pytest.raises(ValueError, match="review"):
        f.pending(reference=reference)
    assert f.store.snapshot() == before
    f.store.review_reference(reference["id"], reference["sha256"], acknowledged=True)
    first = f.pending(reference=reference)
    before = f.store.snapshot()
    with pytest.raises(ValueError, match="already exists"):
        f.pending(reference=reference)
    assert f.store.snapshot() == before and f.row(first)["state"] == "waiting-input"
    assert not f.runs


def test_real_metadata_compare_and_swap_retains_external_update(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    f.reference()
    old = f.store.snapshot()
    path = f.store.root / "index.json"
    changed = json.loads(path.read_bytes())
    changed["revision"] += 1
    path.write_text(json.dumps(changed, ensure_ascii=True), encoding="utf-8")
    external = path.read_bytes()
    with f.store.writer(), pytest.raises(ValueError, match="changed"):
        f.store._save(old, old.document)
    assert path.read_bytes() == external and f.store.snapshot().document == changed


@pytest.mark.parametrize("fault", ["reference-file", "index-file"])
def test_actual_hardlinks_are_rejected_without_reading_alias_authority(tmp_path, monkeypatch, fault):
    f = environment(tmp_path, monkeypatch)
    row = f.reference()
    path = (f.store.root / "references" / row["id"] / "reference.wav"
            if fault == "reference-file" else f.store.root / "index.json")
    alias = tmp_path / "outside-alias"
    os.link(path, alias)
    raw = alias.read_bytes()
    with pytest.raises((ValueError, OSError)):
        if fault == "reference-file":
            f.pending(reference=row)
        else:
            f.store.snapshot()
    assert alias.read_bytes() == raw == path.read_bytes()
    alias.unlink()
    assert f.store.snapshot().references[0]["id"] == row["id"]


def test_failed_import_is_indexed_unreviewed_and_explicitly_removable(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    original = profiles._copy
    failure = OSError("original controlled copy failure")
    def fail_copy(source, target, cancelled, maximum):
        if Path(target).name == "reference.wav":
            Path(target).write_bytes(b"private incomplete PCM")
            raise failure
        return original(source, target, cancelled, maximum)
    monkeypatch.setattr(profiles, "_copy", fail_copy)
    with pytest.raises(OSError) as caught:
        f.reference(approved=False)
    assert caught.value is failure
    rows = f.store.snapshot().references
    assert len(rows) == 1 and not rows[0]["reviewed"] and not rows[0]["revoked"]
    assert any("retained" in note for note in failure.__notes__)
    row = rows[0]
    with pytest.raises((ValueError, wave.Error)):
        f.store.review_reference(row["id"], row["sha256"], acknowledged=True)
    f.store.revoke_reference(row["id"], reason="Incomplete fixture import")
    selected = f.store.inspect_reference_deletion(row["id"])
    f.store.delete_reference(row["id"], acknowledged=True,
        expected_tree_sha256=selected["tree_sha256"])
    assert not (f.store.root / "references" / row["id"]).exists()
    assert f.store.snapshot().references[0]["revoked"] and not f.runs


def test_first_save_respects_actual_library_and_namespace_writers(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    with exclusive_writer(f.library, timeout=0):
        with pytest.raises(WriterBusy):
            f.reference(approved=False)
        assert not (f.store.root / "index.json").exists()
    row = f.reference(approved=False)
    before = f.store.snapshot()
    with f.store.writer():
        with pytest.raises((WriterBusy, RuntimeError)):
            f.store.review_reference(row["id"], row["sha256"], acknowledged=True)
    assert f.store.snapshot() == before
    assert f.store.review_reference(row["id"], row["sha256"], acknowledged=True)["reviewed"]


@pytest.mark.parametrize("action", ["stop", "error"])
def test_original_cancellation_prevents_retention_and_releases_actual_locks(tmp_path, monkeypatch, action):
    f = environment(tmp_path, monkeypatch)
    stop = LookupError("original observer")
    def cancelled():
        if action == "error":
            raise stop
        return True
    with pytest.raises(InterruptedError if action == "stop" else LookupError) as caught:
        f.store.import_reference(f.source, name="Reference", transcript=TRANSCRIPT,
            consent=CONSENT, cancelled=cancelled)
    if action == "error":
        assert caught.value is stop
    assert not f.store.snapshot().references and not f.runs
    assert f.reference(approved=False)["reviewed"] is False


def test_live_lease_prevents_deletion_but_revocation_stops_the_owner(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    row = f.prepared(active=True)
    original = tree_bytes(f.version_dir(row))
    with pytest.raises(InterruptedError, match="changed"):
        with f.store.use(row["id"], row["version"]) as use:
            f.store.revoke(row["id"], row["version"], reason="Explicit fixture revocation")
            with pytest.raises(RuntimeError, match="active owner"):
                f.store.delete(row["id"], row["version"], acknowledged=True)
            assert tree_bytes(f.version_dir(row)) == original
            use.cancelled()
    assert f.row(row)["state"] == "revoked"
    with f.store.profile_lock(row["id"], row["version"]):
        pass
    f.store.delete(row["id"], row["version"], acknowledged=True)
    assert f.row(row)["state"] == "deleted" and not f.version_dir(row).exists()


def test_reference_revocation_stops_every_bound_version_and_cannot_be_reviewed_away(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    reference = f.reference()
    first = f.prepared(reference=reference, active=True)
    second = f.pending(reference=reference, version="2.0.0")
    f.store.revoke_reference(reference["id"], reason="Withdraw synthetic permission")
    assert {row["state"] for row in f.store.snapshot().profiles} == {"revoked"}
    assert all(not row["reviewed"] for row in f.store.snapshot().profiles)
    with pytest.raises(ValueError):
        f.store.review_reference(reference["id"], reference["sha256"], acknowledged=True)
    with pytest.raises(ValueError):
        f.store.review_profile(first["id"], first["version"],
            expected_receipt_sha256=first["receipt_sha256"], acknowledged=True)
    with pytest.raises(ValueError, match="Delete every"):
        f.store.inspect_reference_deletion(reference["id"])
    for row in (first, second):
        f.store.delete(row["id"], row["version"], acknowledged=True)
    plan = f.store.inspect_reference_deletion(reference["id"])
    f.store.delete_reference(reference["id"], acknowledged=True,
        expected_tree_sha256=plan["tree_sha256"])
    assert not (f.store.root / "references" / reference["id"]).exists()
    assert f.store.snapshot().references[0]["revoked"]


def test_pcm_polling_uses_small_authority_checks_and_finalization_rechecks_assets(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    row = f.prepared(active=True)
    directory = f.version_dir(row)
    selected = directory / "references" / "packages" / row["id"] / row["version"] / "target_embedding.npy"
    with pytest.raises(ValueError, match="changed"):
        with f.store.use(row["id"], row["version"]) as use:
            with monkeypatch.context() as controls:
                controls.setattr(f.store, "verify_profile",
                    lambda *a, **k: pytest.fail("Full verification is not a PCM polling operation"))
                controls.setattr(profiles, "_hash_file",
                    lambda *a, **k: pytest.fail("Full hashes are not PCM polling operations"))
                assert all(use.cancelled() is False for _ in range(20))
            before = selected.stat()
            raw = bytearray(selected.read_bytes())
            raw[-4:] = struct.pack("<f", 0.25)
            selected.write_bytes(raw)
            os.utime(selected, ns=(before.st_atime_ns, before.st_mtime_ns))
            use.verify_final()
    with f.store.profile_lock(row["id"], row["version"]):
        pass


@pytest.mark.parametrize("phase,target", [
    ("prepare", "asset"), ("prepare", "reference"), ("prepare", "runtime"),
    ("review", "asset"), ("activate", "reference"), ("activate", "runtime"),
])
def test_returning_observer_cannot_publish_changed_assets_or_admission(tmp_path, monkeypatch, phase, target):
    f = environment(tmp_path, monkeypatch)
    row = f.pending() if phase == "prepare" else f.prepared(reviewed=phase == "activate")
    if phase == "prepare":
        asset = f.asset()
    before = f.store.snapshot()
    state = {"armed": False, "changed": False}
    directory = f.version_dir(row)
    # Observe completed actual verification, never a numeric callback position.
    # The next returning caller callback attempts the late mutation.
    if phase == "prepare":
        real_tree = profiles._tree
        def complete_tree(path, cancelled, **kwargs):
            result = real_tree(path, cancelled, **kwargs)
            if Path(path) == directory and (directory / "references" / "packages").exists():
                state["armed"] = True
            return result
        monkeypatch.setattr(profiles, "_tree", complete_tree)
    else:
        real_verify = f.store.verify_profile
        def completed_verify(*args, **kwargs):
            result = real_verify(*args, **kwargs)
            state["armed"] = True
            return result
        monkeypatch.setattr(f.store, "verify_profile", completed_verify)
    def cancelled():
        if state["armed"] and not state["changed"]:
            state["changed"] = True
            if target == "asset":
                selected = directory / "references" / "packages" / row["id"] / row["version"] / "target_embedding.npy"
                raw = bytearray(selected.read_bytes())
                raw[-4:] = struct.pack("<f", 0.5)
                selected.write_bytes(raw)
            elif target == "reference":
                selected = f.store.root / "references" / row["reference_id"] / "reference.wav"
                raw = selected.read_bytes()
                selected.write_bytes(raw[:-2] + b"\x07\x00")
            else:
                replace_same_bytes(f.runtimes.path)
        return False
    with pytest.raises((ValueError, InterruptedError)):
        if phase == "prepare":
            f.store.prepare_profile(row["id"], row["version"],
                prepared_assets={"target_embedding": asset}, cancelled=cancelled)
        elif phase == "review":
            f.store.review_profile(row["id"], row["version"], acknowledged=True,
                expected_receipt_sha256=row["receipt_sha256"], cancelled=cancelled)
        else:
            f.store.activate(row["id"], row["version"],
                expected_receipt_sha256=row["receipt_sha256"], cancelled=cancelled)
    assert state["changed"] and f.store.snapshot() == before
    if phase == "prepare":
        assert not (directory / "profile.json").exists()


def test_package_pending_owner_keeps_real_readers_until_quiescent_and_preserves_error(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    row = f.pending()
    work = f.version_dir(row)
    work.mkdir(parents=True)
    source = work / "prepared"
    source.mkdir()
    asset = write_npy(source / "target_embedding.npy")
    owner = SimpleNamespace(quiescent_event=threading.Event())
    pending = AudioCleanupPending("original pending fixture owner", cleanup_owner=owner)
    held, observations = [], []
    real_reader = jobs.verified_reader
    @contextmanager
    def observed_reader(*args, **kwargs):
        with real_reader(*args, **kwargs) as stream:
            held.append(stream)
            yield stream
    def pending_run(*args, **kwargs):
        assert kwargs["owned_tree"] is True
        assert len(held) == 2 and all(not stream.closed for stream in held)
        raise pending
    def settle(error):
        assert error is pending and all(not stream.closed for stream in held)
        observations.append("held")
        if len(observations) == 1:
            raise KeyboardInterrupt("controlled interrupted cleanup observation")
        owner.quiescent_event.set()
    monkeypatch.setattr(jobs, "verified_reader", observed_reader)
    monkeypatch.setattr(capture_process, "run_process", pending_run)
    monkeypatch.setattr(capture_process, "wait_for_cleanup", settle)
    args = {"source": str(source), "recipe": {"roles": {"target_embedding.npy": "target_embedding"}},
            "output": str(work / "never-published.package")}
    with pytest.raises(AudioCleanupPending) as caught:
        f.store._package(LocalModelManifest.load(f.manifest), "prepare", args, work, lambda: False)
    assert caught.value is pending and owner.quiescent_event.is_set()
    assert observations == ["held", "held"] and all(stream.closed for stream in held)
    assert asset.exists() and not list(work.glob(".package-request-*.json"))
    assert any("KeyboardInterrupt" in note for note in pending.__notes__)


def test_request_replaced_by_returning_cleanup_observer_is_retained(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    row = f.pending()
    asset = f.asset()
    original = capture_process.run_process
    observed = {}
    def ran(argv, **kwargs):
        result = original(argv, **kwargs)
        observed["path"] = Path(argv[4])
        return result
    monkeypatch.setattr(capture_process, "run_process", ran)
    foreign = b"foreign private request bytes must remain"
    def cancelled():
        path = observed.get("path")
        if path is not None and not observed.get("changed"):
            replacement = path.with_name("replacement.json")
            replacement.write_bytes(foreign)
            replacement.replace(path)
            observed["changed"] = True
        return False
    with pytest.raises(ValueError, match="private package request changed"):
        f.store.prepare_profile(row["id"], row["version"],
            prepared_assets={"target_embedding": asset}, cancelled=cancelled)
    assert observed["changed"] and observed["path"].read_bytes() == foreign
    assert f.row(row)["state"] == "waiting-input" and not (f.version_dir(row) / "profile.json").exists()


def test_interrupted_version_deletion_requires_exact_inspection_and_keeps_unknown_bytes(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    row = f.pending()
    directory = f.version_dir(row)
    directory.mkdir(parents=True)
    retained = directory / "interrupted.bin"
    retained.write_bytes(b"retained private incomplete preparation")
    before = tree_bytes(directory)
    with pytest.raises(ValueError, match="inventory"):
        f.store.delete(row["id"], row["version"], acknowledged=True)
    plan = f.store.inspect_deletion(row["id"], row["version"])
    foreign = directory / "arrived-later.bin"
    foreign.write_bytes(b"foreign later file")
    with pytest.raises(ValueError, match="changed"):
        f.store.delete(row["id"], row["version"], acknowledged=True,
            expected_tree_sha256=plan["tree_sha256"])
    assert retained.read_bytes() == before["interrupted.bin"] and foreign.read_bytes() == b"foreign later file"
    fresh = f.store.inspect_deletion(row["id"], row["version"])
    deleted = f.store.delete(row["id"], row["version"], acknowledged=True,
        expected_tree_sha256=fresh["tree_sha256"])
    assert deleted["state"] == "deleted" and not directory.exists()


@pytest.mark.parametrize("permission", [False, True])
def test_export_is_explicit_encrypted_create_only_custom_data(tmp_path, monkeypatch, permission):
    f = environment(tmp_path, monkeypatch)
    row = f.prepared(export_allowed=permission)
    directory = f.version_dir(row)
    before = tree_bytes(directory)
    encrypted = tmp_path / "protected.voice"
    passphrase = "Synthetic fixture passphrase only"
    with pytest.raises(ValueError, match="confirm"):
        f.store.export_profile(row["id"], row["version"], encrypted, passphrase, acknowledged=False)
    assert not encrypted.exists()
    if not permission:
        with pytest.raises(ValueError, match="does not allow export"):
            f.store.export_profile(row["id"], row["version"], encrypted, passphrase, acknowledged=True)
        assert not encrypted.exists()
    else:
        f.store.export_profile(row["id"], row["version"], encrypted, passphrase, acknowledged=True)
        raw = encrypted.read_bytes()
        plaintext = tmp_path / "decrypted.dordiai-voice"
        decrypt_file(encrypted, plaintext, passphrase)
        assert plaintext.read_bytes() == before["voice.dordiai-voice"]
        with zipfile.ZipFile(plaintext) as archive:
            assert set(archive.namelist()) == {"voice-package.json", "target_embedding.npy"}
        with pytest.raises((ValueError, FileExistsError)):
            f.store.export_profile(row["id"], row["version"], encrypted, passphrase, acknowledged=True)
        assert encrypted.read_bytes() == raw
    assert tree_bytes(directory) == before and f.row(row) == row


@pytest.mark.parametrize("field,value", [
    ("id", 123), ("version", 123), ("runtime_id", 1), ("reference_id", 1),
    ("runtime_sha256", 1), ("receipt_sha256", 1),
])
def test_strict_index_identity_does_not_coerce_metadata_types(tmp_path, monkeypatch, field, value):
    f = environment(tmp_path, monkeypatch)
    row = f.pending()
    path = f.store.root / "index.json"
    current = json.loads(path.read_bytes())
    current["profiles"][0][field] = value
    path.write_text(json.dumps(current), encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(ValueError):
        f.store.snapshot()
    assert path.read_bytes() == before and not f.runs


def test_protected_reference_roundtrip_requires_new_local_consent_and_review(tmp_path, monkeypatch):
    f = environment(tmp_path / "sender", monkeypatch)
    row = f.reference()
    package = tmp_path / "reference.encrypted"
    phrase = "Synthetic reference transfer phrase"
    f.store.export_reference(row["id"], package, phrase, acknowledged=True)
    archive = tmp_path / "reference-plain.zip"
    decrypt_file(package, archive, phrase)
    digest = sha256(archive.read_bytes()).hexdigest()
    with zipfile.ZipFile(archive) as incoming:
        assert len(incoming.infolist()) == 3
        assert {"reference.json", "reference.wav"} <= set(incoming.namelist())
        assert incoming.read("reference.wav") == f.source.read_bytes()
        assert all(item.compress_type == zipfile.ZIP_STORED for item in incoming.infolist())
    other = environment(tmp_path / "recipient", monkeypatch)
    consent = {**CONSENT, "authority": "Explicit receiving-machine fixture permission",
               "export_allowed": False}
    imported = other.store.import_protected_reference(package, phrase,
        expected_plaintext_sha256=digest, name="New local reference", consent=consent)
    assert imported["id"] != row["id"] and not imported["reviewed"] and not imported["revoked"]
    details = other.store.reference_details(imported["id"])
    assert details["record"]["consent"] == consent
    assert details["record"]["transcript"] == TRANSCRIPT
    assert Path(details["path"]).read_bytes() == f.source.read_bytes()
    assert not list((other.store.root / "transfer").glob(".voice-transfer-*"))
    assert not list((f.store.root / "transfer").glob(".voice-transfer-*"))
    with pytest.raises(ValueError, match="review"):
        other.pending(reference=imported, export_allowed=False)
    reviewed = other.store.review_reference(imported["id"], imported["sha256"], acknowledged=True)
    assert reviewed["reviewed"] and not f.runs and not other.runs


@pytest.mark.parametrize("fault", ["digest", "passphrase", "new-consent"])
def test_protected_reference_failure_retains_source_and_grants_no_local_permission(
        tmp_path, monkeypatch, fault):
    f = environment(tmp_path / "sender", monkeypatch)
    row = f.reference()
    source = tmp_path / "reference.encrypted"
    phrase = "Synthetic reference refusal phrase"
    f.store.export_reference(row["id"], source, phrase, acknowledged=True)
    plain = tmp_path / "reference.zip"
    decrypt_file(source, plain, phrase)
    digest = sha256(plain.read_bytes()).hexdigest()
    other = environment(tmp_path / "recipient", monkeypatch)
    before, encrypted = other.store.snapshot(), source.read_bytes()
    consent = dict(CONSENT)
    if fault == "new-consent":
        consent["permission_confirmed"] = False
    with pytest.raises(ValueError):
        other.store.import_protected_reference(source,
            "Wrong synthetic phrase" if fault == "passphrase" else phrase,
            expected_plaintext_sha256="0" * 64 if fault == "digest" else digest,
            name="Refused reference", consent=consent)
    assert other.store.snapshot() == before and source.read_bytes() == encrypted
    transfer = other.store.root / "transfer"
    assert not transfer.exists() or not list(transfer.glob(".voice-transfer-*"))
    assert not other.runs


def test_protected_profile_import_remains_candidate_with_new_local_reference(tmp_path, monkeypatch):
    f = environment(tmp_path / "sender", monkeypatch)
    row = f.prepared(active=True)
    package = f.version_dir(row) / "voice.dordiai-voice"
    expected = sha256(package.read_bytes()).hexdigest()
    encrypted = tmp_path / "profile.encrypted"
    phrase = "Synthetic profile transfer phrase"
    f.store.export_profile(row["id"], row["version"], encrypted, phrase, acknowledged=True)
    other = environment(tmp_path / "recipient", monkeypatch)
    pending = other.pending(export_allowed=False)
    imported = other.store.import_protected_profile(encrypted, phrase,
        pending["id"], pending["version"], expected_plaintext_sha256=expected)
    assert imported["state"] == "candidate" and imported["reviewed"] is False
    assert imported["reference_id"] == pending["reference_id"] != row["reference_id"]
    assert imported["export_allowed"] is False
    assert (other.version_dir(imported) / "voice.dordiai-voice").read_bytes() == package.read_bytes()
    assert profiles.managed_engines(other.library) == ()
    assert [item["operation"] for item in other.runs] == ["inspect", "install", "activate"]
    assert not list((other.store.root / "transfer").glob(".voice-transfer-*"))


def test_real_reference_preview_lease_blocks_deletion_until_owner_releases(tmp_path, monkeypatch):
    f = environment(tmp_path, monkeypatch)
    row = f.reference()
    f.store.revoke_reference(row["id"], reason="Explicit fixture withdrawal")
    selected = f.store.inspect_reference_deletion(row["id"])
    directory = f.store.root / "references" / row["id"]
    original = tree_bytes(directory)
    with f.store.reference_lock(row["id"]):
        with pytest.raises(RuntimeError, match="active preview owner"):
            f.store.delete_reference(row["id"], acknowledged=True,
                expected_tree_sha256=selected["tree_sha256"])
        assert tree_bytes(directory) == original
    f.store.delete_reference(row["id"], acknowledged=True,
        expected_tree_sha256=selected["tree_sha256"])
    assert not directory.exists() and f.store.snapshot().references[0]["revoked"]
