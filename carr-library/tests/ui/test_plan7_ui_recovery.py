"""Portable integrity/receipt tests; native keyboard/audio only qualifies in CI."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


def probe():
    path = Path(__file__).with_name("native_plan7_ui_recovery.py")
    spec = importlib.util.spec_from_file_location("plan7_ui_recovery_contract", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def receipts(module):
    source = "a" * 40
    rows = []
    for phase, pid in (("writer", 1721), ("recovery", 1722)):
        rows.append({"schema": 1, "phase": phase, "pid": pid, "source_commit": source,
            "ui_language": "uk", "status": "READY_FOR_CRASH" if phase == "writer" else "PASS",
            "ordinary_ui": True, "checks": sorted(module.REQUIRED_CHECKS[phase]),
            "speech_assertions": [{"sequences": [8, 11], "actual_text": ["Observed owned NVDA", "speech"]}],
            "native_key_events": [{"foreground_pid": pid, "wx_accepted": True}],
            "menu_commands": [{"command": "library.backup" if phase == "writer" else "library.restore_backup"}],
            "manifest_sha256": "d" * 64, "backup_inventory": {"manifest.json": {"sha256": "d" * 64, "size": 40}},
            "database_graph": {"research_evidence": {"rows": 1, "sha256": "b" * 64}},
            "module_origins": {name: "c" * 64 for name in module.REQUIRED_MODULES},
            "optional_provider_route": {"status": "PASS"}})
    crash = {"pid": 1721, "alive_before_termination": True, "terminated_owned_family": True,
             "exit_code": 1, "graceful_close_requested": False, "writer_normal_exit_receipt": False}
    return rows[0], rows[1], crash, source


def test_complete_distinct_process_contract_is_explicit_about_its_scope():
    module = probe()
    writer, recovery, crash, source = receipts(module)
    result = module.validate_journey(writer, recovery, crash, source_commit=source, language="uk")
    assert result["status"] == "PASS"
    assert result["writer_pid"] != result["recovery_pid"]
    assert result["physical_power_loss"] == result["human_listening"] == "NOT_RUN"
    assert "whole owned DesktopFrame application process" in result["crash_boundary"]


@pytest.mark.parametrize("damage", ["worker-only", "same-process", "normal-exit", "already-dead",
    "not-terminated", "wrong-source", "wrong-language", "changed-checksum", "changed-archive",
    "changed-graph", "empty-graph", "missing-ui-step", "no-speech", "invalid-speech-sequence",
    "foreign-window", "rejected-native-key", "provider-incomplete", "not-ordinary-ui", "missing-source-bytes"])
def test_acceptance_rejects_missing_or_incompatible_execution_evidence(damage):
    module = probe()
    writer, recovery, crash, source = receipts(module)
    if damage == "worker-only":
        crash["pid"] = 1723
    elif damage == "same-process":
        recovery["pid"] = writer["pid"]
        recovery["native_key_events"][0]["foreground_pid"] = writer["pid"]
    elif damage == "normal-exit":
        crash["writer_normal_exit_receipt"] = True
    elif damage == "already-dead":
        crash["alive_before_termination"] = False
    elif damage == "not-terminated":
        crash["exit_code"] = 0
    elif damage == "wrong-source":
        recovery["source_commit"] = "e" * 40
    elif damage == "wrong-language":
        recovery["ui_language"] = "en"
    elif damage == "changed-checksum":
        recovery["manifest_sha256"] = "e" * 64
    elif damage == "changed-archive":
        recovery["backup_inventory"]["manifest.json"]["size"] += 1
    elif damage == "changed-graph":
        recovery["database_graph"]["research_evidence"]["rows"] = 2
    elif damage == "empty-graph":
        writer["database_graph"] = recovery["database_graph"] = {}
    elif damage == "missing-ui-step":
        recovery["checks"].pop()
    elif damage == "no-speech":
        writer["speech_assertions"] = []
    elif damage == "invalid-speech-sequence":
        recovery["speech_assertions"][0]["sequences"] = [None]
    elif damage == "foreign-window":
        recovery["native_key_events"][0]["foreground_pid"] = 42
    elif damage == "rejected-native-key":
        writer["native_key_events"][0]["wx_accepted"] = False
    elif damage == "provider-incomplete":
        recovery["optional_provider_route"]["status"] = "NOT_RUN"
    elif damage == "not-ordinary-ui":
        writer["ordinary_ui"] = False
    elif damage == "missing-source-bytes":
        del writer["module_origins"]["carr_library.ui.desktop_app"]
    with pytest.raises(AssertionError):
        module.validate_journey(writer, recovery, crash, source_commit=source, language="uk")


def test_real_backup_preserves_exact_graph_and_does_not_restore_old_filesystem_approval(tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.library_backup import restore_backup
    module = probe()
    library, fixture = module.prepare_library(tmp_path)
    with library.evidence_transaction(fixture["workspace"]) as store:
        store.edit_note(fixture["topic"], fixture["evidence"], module.FINAL_NOTE)
    graph = module.database_graph(library.root)
    folder = tmp_path / "actual-backup"
    digest = library.backup(folder)
    manifest = json.loads((folder / "manifest.json").read_bytes())
    sidecars = {entry["path"]: entry["sha256"] for entry in manifest["sidecars"]}
    archive = module.file_inventory(folder)
    library.root.rename(tmp_path / "detached-original-library")
    shutil.rmtree(fixture["old_inputs"])
    shutil.rmtree(fixture["old_output"])
    restored_root = restore_backup(folder, tmp_path / "actual-restored-library", digest)
    restored = LibraryApp(restored_root)
    result = module.verify_restored(restored, fixture, graph, sidecars)
    assert result["database_integrity"] == result["foreign_keys"] == "ok"
    assert result["saved_note"] == module.FINAL_NOTE
    assert result["assistant_status"] == "attention"
    assert "PermissionError" in result["old_scope_resume"]
    assert "reading-state.json" in result["saved_state_files"]
    assert module.file_inventory(folder) == archive
    assert not Path(fixture["root"]).exists()
    # Permission refusal preserves intent bytes; a changed original must make
    # the same integrity verifier fail rather than accept a UI success banner.
    source = restored.assets.resolve(fixture["asset"])
    source.write_bytes(source.read_bytes() + b" changed")
    from carr_library.ingest.retained_assets import RetentionError
    with pytest.raises(RetentionError, match="digest mismatch"):
        module.verify_restored(restored, fixture, graph, sidecars)


def test_restored_graph_detects_changed_note_even_when_database_is_consistent(tmp_path):
    module = probe()
    library, fixture = module.prepare_library(tmp_path)
    original = module.database_graph(library.root)
    with library.evidence_transaction(fixture["workspace"]) as store:
        store.edit_note(fixture["topic"], fixture["evidence"], "Different but valid saved research")
    changed = module.database_graph(library.root)
    assert original != changed
    assert original["research_evidence"]["rows"] == changed["research_evidence"]["rows"] == 1
    assert original["research_evidence"]["sha256"] != changed["research_evidence"]["sha256"]


def test_phase_wait_rejects_an_actual_child_exit_without_a_ready_receipt(tmp_path):
    module = probe()
    process = subprocess.Popen([sys.executable, "-I", "-B", "-c", "raise SystemExit(73)"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        process.wait(timeout=10)
        with pytest.raises(AssertionError, match="exited before publishing"):
            module.wait_child(process, tmp_path / "absent.json", status="READY_FOR_CRASH", timeout=1)
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)


def test_phase_wait_does_not_promote_a_published_child_failure(tmp_path):
    module = probe()
    path = tmp_path / "failed.json"
    module.atomic_receipt(path, {"status": "FAIL", "error": "Native checksum dialog did not open"})
    with pytest.raises(AssertionError, match="Native checksum dialog did not open"):
        module.wait_child(None, path, status="PASS", timeout=1)
    assert not path.with_suffix(".json.tmp").exists()


def test_cli_cannot_promote_an_unadmitted_runtime_to_native_pass(tmp_path):
    module = probe()
    result = module.main(["--source", str(tmp_path), "--source-commit", "a" * 40,
        "--owned-source-receipt", str(tmp_path / "missing-runtime.json"),
        "--nvda-root", str(tmp_path / "nvda"), "--output", str(tmp_path / "native-result")])
    assert result == 1
    assert not (tmp_path / "native-result").exists()
