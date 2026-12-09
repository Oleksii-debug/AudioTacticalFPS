"""Source contracts only; these tests never claim native Windows/NVDA success."""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import shutil
import socket

import pytest

from carr_library.application import LibraryApp, open_existing_library
from carr_library.assistant.translation import TranslationService
from carr_library.library_backup import restore_backup, verify_backup
from carr_library.providers import ProfileStore
from tests.assistant.test_translation import Vault


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("ordinary_recovery_contract",
    ROOT / "scripts/qualification/res12/ordinary_recovery.py")
PROBE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROBE)


def witness(phase):
    value = dict(phase=phase, source_commit="a" * 40, challenge="b" * 64, ui_language="en",
        product_pid=101, status="CRASH_READY" if phase == "save-crash" else "PASS",
        failures=[], services_patched=False, native_keyboard=True, network_attempts=[],
        keyboard_events=[dict(key=83, accepted=True, foreground_hwnd=1001)], speech_assertions=[{}])
    if phase == "save-crash":
        value.update(durable_notes=[PROBE.SAVE_ONE, PROBE.SAVE_ALL],
            crash_method="os._exit from the live DesktopFrame process", desktop_alive_at_crash=True,
            backup_via_native_menu=True)
    else:
        value.update(default_no_refused_switch=True, explicit_native_open=True,
            recovered_note=PROBE.SAVE_ALL, exact_originals=True, credentials_excluded=True,
            original_root_absent=True,
            normal_close=dict(native_alt_f4=True, close_event=True, frame_destroyed=True),
            restored_job_permission=dict(completed_offline=True, queued_requires_new_consent=True,
                original_job_bytes=True, empty_operation_ledger=True,
                provider_fixture="synthetic archived receipts"))
    return value


def admit(value, **changes):
    args = dict(phase=value["phase"], source="a" * 40, challenge="b" * 64, process_id=101,
                exit_code=73 if value["phase"] == "save-crash" else 0)
    args.update(changes)
    PROBE.assert_phase_witness(value, **args)


@pytest.mark.parametrize("phase", ["save-crash", "restore"])
def test_exact_phase_identity_is_required(phase):
    value = witness(phase)
    admit(value)
    for changed in (dict(source="c" * 40), dict(challenge="d" * 64), dict(process_id=102),
                    dict(process_id=True), dict(exit_code=-1073741819), dict(exit_code=1), dict(exit_code=False)):
        with pytest.raises(AssertionError):
            admit(value, **changed)


@pytest.mark.parametrize("field,bad", [
    ("status", "PASS"), ("services_patched", True), ("native_keyboard", False),
    ("network_attempts", ["socket.connect"]), ("keyboard_events", []),
    ("speech_assertions", []), ("failures", ["native close failed"]),
    ("durable_notes", [PROBE.SAVE_ONE]), ("crash_method", "normal Close"),
    ("desktop_alive_at_crash", False), ("backup_via_native_menu", False),
])
def test_save_phase_cannot_admit_simulated_or_incomplete_death(field, bad):
    value = witness("save-crash")
    value[field] = bad
    with pytest.raises(AssertionError):
        admit(value)


def test_graceful_exit_is_not_abrupt_application_death():
    with pytest.raises(AssertionError):
        admit(witness("save-crash"), exit_code=0)


def test_unknown_phase_cannot_borrow_a_restore_witness():
    value = witness("restore")
    value["phase"] = "other"
    with pytest.raises(AssertionError):
        admit(value)


@pytest.mark.parametrize("field,bad", [
    ("default_no_refused_switch", False), ("explicit_native_open", False),
    ("recovered_note", PROBE.SAVE_ONE), ("exact_originals", False),
    ("credentials_excluded", False), ("original_root_absent", False),
    ("normal_close", dict(native_alt_f4=True, close_event=True, frame_destroyed=False)),
    ("restored_job_permission", dict(completed_offline=True)),
])
def test_restore_needs_actual_consent_data_permissions_and_close(field, bad):
    value = witness("restore")
    value[field] = bad
    with pytest.raises(AssertionError):
        admit(value)


def speech_fixture():
    value = witness("save-crash")
    rows = [dict(sequence=1, kind="synth_speech", pid=202, synth="espeak",
                 focus=dict(process_id=101), text=PROBE.SAVE_ALL),
            dict(sequence=2, kind="synth_speech", pid=202, synth="espeak",
                 focus=dict(process_id=101), text="Complete-backup capacity")]
    value["speech_assertions"] = [dict(name="saved note before crash", required_text=[PROBE.SAVE_ALL],
        sequences=[1], actual_text=[PROBE.SAVE_ALL]), dict(name="backup capacity",
        required_text=["Complete-backup capacity"], sequences=[2], actual_text=[rows[1]["text"]])]
    return value, rows


def test_actual_transcript_must_match_every_saved_speech_claim():
    value, rows = speech_fixture()
    PROBE.validate_speech(value, rows, 202)
    with pytest.raises(AssertionError):
        PROBE.validate_speech(value, rows, 203)


@pytest.mark.parametrize("change", ["other-focus", "other-synth", "other-kind", "substitute-text",
    "duplicate-sequence", "missing-checkpoint", "empty-required-text", "missing-required-text"])
def test_wrong_or_incomplete_speech_cannot_pass(change):
    value, rows = speech_fixture()
    if change == "other-focus":
        rows[0]["focus"]["process_id"] = 303
    elif change == "other-synth":
        rows[0]["synth"] = "silence"
    elif change == "other-kind":
        rows[0]["kind"] = "focus"
    elif change == "substitute-text":
        value["speech_assertions"][0]["actual_text"] = ["A label is not actual speech."]
    elif change == "duplicate-sequence":
        rows.append(deepcopy(rows[0]))
    elif change == "missing-checkpoint":
        value["speech_assertions"].pop()
    elif change == "empty-required-text":
        value["speech_assertions"][0]["required_text"] = []
    elif change == "missing-required-text":
        value["speech_assertions"][0]["required_text"] = ["words not actually spoken"]
    with pytest.raises(AssertionError):
        PROBE.validate_speech(value, rows, 202)


def test_synthetic_fixture_survives_real_complete_backup_without_remote_authority(tmp_path, monkeypatch):
    def reject_network(*args, **kwargs):
        pytest.fail("The archived-fixture source contract must remain offline.")
    monkeypatch.setattr(socket, "getaddrinfo", reject_network)
    config, profile, vault, secret = PROBE.fixture(tmp_path, source_test_vault=Vault())
    original = LibraryApp(config["original_root"])
    assert len(config["originals"]) == 8
    assert vault.get(profile.credential_ref, profile.credential_binding) == secret
    for note in (PROBE.SAVE_ONE, PROBE.SAVE_ALL):
        with original.evidence_transaction(config["workspace"]) as store:
            store.edit_note(config["topic"], config["evidence_id"], note)
    archive = tmp_path / "complete-archive"
    checksum = original.backup(archive)
    before = PROBE.inventory(archive)
    assert len(verify_backup(archive, checksum)["assets"]) == 8
    shutil.rmtree(original.root)
    destination = tmp_path / "restored-library"
    assert restore_backup(archive, destination, checksum) == destination
    restored = open_existing_library(destination)
    assert not original.root.exists()
    assert PROBE.inventory(archive) == before
    saved, = restored.evidence(config["workspace"], config["topic"])
    assert saved.evidence_id == config["evidence_id"] and saved.note == PROBE.SAVE_ALL
    assert {name: sha256(restored.assets.resolve(name).read_bytes()).hexdigest()
            for name in config["originals"]} == config["originals"]
    assert not (destination / "api-connections.json").exists()
    assert not (destination / "api-operations.sqlite").exists()
    assert ProfileStore(destination / "api-connections.json", vault).profiles() == ()
    assert not any(secret.encode() in p.read_bytes() for p in destination.rglob("*") if p.is_file())
    service = TranslationService(destination)
    job_hashes = lambda: {job: sha256(service.jobs.path(job).read_bytes()).hexdigest()
                          for job in config["translation_job_hashes"]}
    assert job_hashes() == config["translation_job_hashes"]
    assert service.resume(config["translation_complete"])["status"] == "complete"
    export = tmp_path / "completed-offline-export"
    assert service.export(config["translation_complete"], export)["status"] == "complete"
    assert PROBE.inventory(export) == config["translation_export_hashes"]
    with pytest.raises(PermissionError, match="moved/restored"):
        service.resume(config["translation_queued"])
    assert job_hashes() == config["translation_job_hashes"]
    assert service.gateway.ledger.report(config["translation_complete"]) == []
    assert service.gateway.ledger.report(config["translation_queued"]) == []
    assert vault.get(profile.credential_ref, profile.credential_binding) == secret


def test_fixture_failure_removes_its_synthetic_credential(tmp_path, monkeypatch):
    vault = Vault()
    def reject_preparation(*args, **kwargs):
        raise ValueError("fixture preparation refused")
    monkeypatch.setattr(PROBE, "fixture_after_profile", reject_preparation)
    with pytest.raises(ValueError, match="fixture preparation refused"):
        PROBE.fixture(tmp_path, source_test_vault=vault)
    assert vault.values == {}


def test_atomic_witness_is_complete_utf8_and_preserves_exact_unicode(tmp_path):
    target = tmp_path / "witness.json"
    PROBE.write_json(target, {"source": PROBE.SOURCE})
    assert json.loads(target.read_text(encoding="utf-8")) == {"source": PROBE.SOURCE}
    assert not target.with_suffix(".json.tmp").exists()
