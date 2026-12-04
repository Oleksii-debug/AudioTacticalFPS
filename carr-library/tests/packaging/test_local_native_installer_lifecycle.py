"""Real bounded Inno log/reservation contracts; no native installation is simulated."""
import hashlib
import importlib.util
import os
import json
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "local_native_lifecycle_contracts", ROOT / "scripts/windows_standard_installer_smoke.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def build():
    return dict(bundle_manifest_sha256="b" * 64, setup_sha256="a" * 64,
        local_native_preparation=dict(schema=1, core_manifest_sha256="c" * 64,
            target_manifest_sha256="b" * 64, native_manifest_sha256="d" * 64,
            embedded_native_binaries=False, explicit_download_consent_required=True,
            repair_reuses_exact_owned_runtime=True))


def outcome(*, reused=False):
    return dict(schema=1, status="PREPARED_NOT_INSTALLED", core_manifest_sha256="c" * 64,
        bundle_manifest_sha256="b" * 64, native_manifest_sha256="d" * 64,
        reused_installed_runtime=reused, owned_pid=123, owned_cleanup="PASS",
        original_core_unchanged=True, installed_application_modified=False)


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-16"])
def test_actual_bounded_inno_log_record_encoding(tmp_path, encoding):
    log = tmp_path / "install.log"
    expected = outcome()
    text = "2026-12-03 21:00:00.000   " + json.dumps(expected) + "\n"
    log.write_bytes(text.encode(encoding))
    actual = probe.local_native_result(log, expected_status="PREPARED_NOT_INSTALLED")
    assert actual == expected
    assert probe.require_local_native_result(actual, build(), reused=False) == expected


@pytest.mark.parametrize("payload", [
    "",
    json.dumps(outcome()) + "\n" + json.dumps(outcome()),
    '{"schema":1,"status":"FAIL","status":"PREPARED_NOT_INSTALLED"}',
    '{"schema":1,"status":"CANCELLED"}',
])
def test_ambiguous_or_missing_real_log_outcome_refused(tmp_path, payload):
    log = tmp_path / "bad.log"
    log.write_bytes(payload.encode("utf-8"))
    with pytest.raises(RuntimeError, match="single actual"):
        probe.local_native_result(log, expected_status="PREPARED_NOT_INSTALLED")


@pytest.mark.parametrize("field,value", [
    ("core_manifest_sha256", "e" * 64),
    ("bundle_manifest_sha256", "e" * 64),
    ("native_manifest_sha256", "e" * 64),
    ("reused_installed_runtime", True),
    ("owned_pid", True),
    ("owned_pid", 0),
    ("owned_cleanup", "NOT_CONFIRMED"),
    ("original_core_unchanged", False),
    ("installed_application_modified", True),
])
def test_receipt_cannot_widen_qualified_native_authority(field, value):
    result = outcome()
    result[field] = value
    with pytest.raises(RuntimeError):
        probe.require_local_native_result(result, build(), reused=False)


def test_repair_requires_actual_reuse_without_an_acquisition_result():
    assert probe.require_local_native_result(outcome(reused=True), build(), reused=True)
    with pytest.raises(RuntimeError):
        probe.require_local_native_result(outcome(), build(), reused=True)


def reservation(root, *, state="preparing"):
    root.mkdir()
    values = dict(schema="1", product="Resonance.StandardInstall.v1", state=state,
        bundle_sha256=build()["bundle_manifest_sha256"], setup_sha256=build()["setup_sha256"],
        owner_sha256="0" * 64)
    (root / "managed-install.ini").write_bytes(("[installation]\n" +
        "".join(key + "=" + value + "\n" for key, value in values.items())).encode("utf-8"))
    (root / "installation.lease").write_bytes(b"")
    return root


def test_real_declined_reservation_remains_exact_and_unmodified(tmp_path):
    root = reservation(tmp_path / "declined")
    before = {path.name: path.read_bytes() for path in root.iterdir()}
    report = probe.require_fresh_refusal(root, build())
    assert set(report) == set(before)
    assert {path.name: path.read_bytes() for path in root.iterdir()} == before


@pytest.mark.parametrize("change", ["new_application", "foreign_note", "wrong_state", "nonempty_lease"])
def test_actual_refused_install_cannot_hide_unowned_or_committed_files(tmp_path, change):
    root = reservation(tmp_path / "declined",
                       state="complete" if change == "wrong_state" else "preparing")
    if change == "new_application":
        (root / "app").mkdir()
    elif change == "foreign_note":
        (root / "do-not-delete.txt").write_bytes(b"unrelated retained data")
    elif change == "nonempty_lease":
        (root / "installation.lease").write_bytes(b"changed")
    before = {path.name: path.read_bytes() for path in root.iterdir() if path.is_file()}
    with pytest.raises(RuntimeError):
        probe.require_fresh_refusal(root, build())
    assert {path.name: path.read_bytes() for path in root.iterdir() if path.is_file()} == before


def damaged_runtime_fixture(tmp_path):
    root = tmp_path / "owned-installed"
    native = root / "app/native-runtime/bin"
    native.mkdir(parents=True)
    (root / "maintenance").mkdir()
    payload = native / "msvcp140.dll"
    payload.write_bytes(b"SYNTHETIC-NOT-EXECUTABLE exact fixture")
    (root / "maintenance/maintenance.py").write_bytes(b"synthetic inert helper")
    (root / "managed-install.ini").write_bytes(b"synthetic owned marker")
    (root / "owned-files.json").write_bytes(b"synthetic owned inventory")
    manifest = {"files": {"native-runtime/bin/msvcp140.dll":
        hashlib.sha256(payload.read_bytes()).hexdigest()}}
    raw = (json.dumps(manifest, sort_keys=True) + "\n").encode("utf-8")
    (root / "app/bundle-manifest.json").write_bytes(raw)
    return root, payload, {"bundle_manifest_sha256": hashlib.sha256(raw).hexdigest()}


def test_real_damage_fixture_changes_only_one_byte_of_the_independently_bound_file(tmp_path):
    root, payload, record = damaged_runtime_fixture(tmp_path)
    before = probe.snapshot_native_repair(root)
    name, original, changed = probe.damage_native_fixture(root, record)
    assert name == "native-runtime/bin/msvcp140.dll"
    assert payload.read_bytes() == changed
    assert len(original) == len(changed)
    assert sum(first != last for first, last in zip(original, changed)) == 1
    after = probe.snapshot_native_repair(root)
    assert set(after) == set(before)
    assert {key for key in before if before[key] != after[key]} == {"app/" + name}


def test_real_damage_fixture_refuses_a_different_complete_target(tmp_path):
    root, payload, record = damaged_runtime_fixture(tmp_path)
    original = payload.read_bytes()
    record["bundle_manifest_sha256"] = "0" * 64
    with pytest.raises(RuntimeError, match="target differs"):
        probe.damage_native_fixture(root, record)
    assert payload.read_bytes() == original


def test_real_damage_fixture_refuses_an_already_changed_native_file(tmp_path):
    root, payload, record = damaged_runtime_fixture(tmp_path)
    payload.write_bytes(b"foreign original bytes must not be edited")
    original = payload.read_bytes()
    with pytest.raises(RuntimeError, match="exact installed original"):
        probe.damage_native_fixture(root, record)
    assert payload.read_bytes() == original


def test_real_damage_fixture_refuses_a_multiply_linked_file(tmp_path):
    root, payload, record = damaged_runtime_fixture(tmp_path)
    alias = tmp_path / "unrelated-link"
    os.link(payload, alias)
    original = alias.read_bytes()
    with pytest.raises(RuntimeError, match="ordinary sealed"):
        probe.damage_native_fixture(root, record)
    assert alias.read_bytes() == original and payload.read_bytes() == original


def test_refused_repair_snapshot_records_extra_application_and_maintenance_bytes(tmp_path):
    root, _payload, _record = damaged_runtime_fixture(tmp_path)
    first = probe.snapshot_native_repair(root)
    (root / "app/foreign-note.txt").write_bytes(b"retained user note")
    (root / "maintenance/retained.log").write_bytes(b"retained diagnostic")
    second = probe.snapshot_native_repair(root)
    assert set(second) - set(first) == {"app/foreign-note.txt", "maintenance/retained.log"}
    assert all(second[key] == value for key, value in first.items())
    assert {"managed-install.ini", "owned-files.json"} <= set(second)


def test_refused_repair_snapshot_refuses_a_hardlink_instead_of_following_it(tmp_path):
    root, payload, _record = damaged_runtime_fixture(tmp_path)
    os.link(payload, root / "app/linked-copy")
    with pytest.raises(RuntimeError, match="unexpected entry"):
        probe.snapshot_native_repair(root)
