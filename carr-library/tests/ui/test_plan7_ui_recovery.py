"""Portable integrity/receipt tests; native keyboard/audio only qualifies in CI."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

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
    crash = {"pid": 1721, "launcher_pid": 1719, "alive_before_termination": True, "terminated_owned_family": True,
             "exit_code": 1, "graceful_close_requested": False, "writer_normal_exit_receipt": False,
             "process_identity": {"application_pid": 1721, "launcher_pid": 1719,
                 "member_of_exact_owned_job": True, "live_on_admission": True,
                 "identity_handle_retained": True, "loaded_python_image_sha256": "f" * 64}}
    return rows[0], rows[1], crash, source


def test_complete_distinct_process_contract_is_explicit_about_its_scope():
    module = probe()
    writer, recovery, crash, source = receipts(module)
    result = module.validate_journey(writer, recovery, crash, source_commit=source, language="uk")
    assert result["status"] == "PASS"
    assert result["writer_pid"] != result["recovery_pid"]
    assert result["physical_power_loss"] == result["human_listening"] == "NOT_RUN"
    assert "whole owned DesktopFrame application process" in result["crash_boundary"]


def test_observed_speech_wraps_preserve_required_words_but_do_not_invent_paths():
    module = probe()
    # Actual native read-all inserts extra spaces where a visible line wraps.
    observed = "Saved reading-copy projects are   included.  Keep this checksum\nseparately."
    assert module.speech_contains(observed, ["projects are included.", "Keep this checksum separately."])
    assert not module.speech_contains(observed, ["All settings are included."])
    assert not module.speech_contains(observed, ["Keep the new checksum separately."])
    # A Windows path's spoken rendering is not its literal source identity;
    # provider output paths require their independent UI/file-byte assertion.
    assert not module.speech_contains("D: a temp provider result.txt", [r"D:\a\temp\provider\result.txt"])


def note_focus_driver(module):
    control = SimpleNamespace(GetHandle=lambda: 131942)
    rows = []
    driver = module.NativeDriver.__new__(module.NativeDriver)
    driver.wx = SimpleNamespace(Window=SimpleNamespace(FindFocus=lambda: control))
    driver.helper = SimpleNamespace(read_events=lambda path: list(rows))
    driver.events, driver.marks, driver.nvda_pid = None, {"note": 0}, 7588
    observed = {"kind": "focus", "sequence": 260, "pid": 7588,
        "process_id": os.getpid(), "window_handle": 131942,
        "role": "EDITABLETEXT", "states": ["FOCUSABLE", "FOCUSED", "MULTILINE"]}
    return driver, control, rows, observed


def test_note_selection_waits_for_nvda_after_wx_already_has_focus():
    module = probe()
    driver, control, rows, observed = note_focus_driver(module)
    assert driver.wx.Window.FindFocus() is control
    assert driver.observed_focus("note", control) is None
    rows.append({**observed, "kind": "generated_speech", "text": module.FINAL_NOTE})
    assert driver.observed_focus("note", control) is None
    rows.append(observed)
    assert driver.observed_focus("note", control) == observed
    # Focus observation is an input-order barrier, never speech evidence.
    driver.marks["speech"] = 0
    assert driver.spoken("speech", [module.FINAL_NOTE]) == (False, [], "")
    rows.append({"kind": "synth_speech", "pid": driver.nvda_pid,
        "focus": {"process_id": os.getpid()}, "text": module.FINAL_NOTE})
    assert driver.spoken("speech", [module.FINAL_NOTE])[0]


@pytest.mark.parametrize("damage", ["prior-mark", "other-nvda", "other-application",
    "other-window", "other-role", "not-focused", "invisible", "later-foreign-focus", "wx-moved"])
def test_note_focus_refuses_stale_or_unowned_observations(damage):
    module = probe()
    driver, control, rows, observed = note_focus_driver(module)
    rows.append(observed)
    if damage == "prior-mark":
        driver.mark("note")
    elif damage == "other-nvda":
        observed["pid"] += 1
    elif damage == "other-application":
        observed["process_id"] += 1
    elif damage == "other-window":
        observed["window_handle"] += 1
    elif damage == "other-role":
        observed["role"] = "BUTTON"
    elif damage == "not-focused":
        observed["states"] = ["FOCUSABLE", "MULTILINE"]
    elif damage == "invisible":
        observed["states"].append("INVISIBLE")
    elif damage == "later-foreign-focus":
        rows.append({**observed, "window_handle": 2})
    elif damage == "wx-moved":
        driver.wx.Window.FindFocus = lambda: object()
    assert driver.observed_focus("note", control) is None


def test_observed_uk_menu_quotes_preserve_the_entire_later_open_instruction():
    from carr_library.ui.backup_dialog_labels import backup_caption
    module = probe()
    original = "You can open it later through Library, Open existing library folder."
    ukrainian = backup_caption("uk", original)
    # Actual owned native events 228/230 in artifact 16292449164. The whole
    # readonly instruction was spoken; only its guillemets became whitespace.
    observed = "Її можна відкрити пізніше через меню  Бібліотека ,  Відкрити наявну папку бібліотеки .  "
    required = module.later_open_spoken_instruction(ukrainian, "uk")
    assert not module.speech_contains(observed, [ukrainian])
    assert module.speech_contains(observed, [required])
    assert not module.speech_contains(observed.replace("пізніше", "зараз"), [required])
    assert not module.speech_contains(observed.replace("наявну ", ""), [required])
    assert not module.speech_contains("Відкрити наявну папку бібліотеки. Її можна відкрити пізніше через меню Бібліотека.", [required])
    assert module.later_open_spoken_instruction(original, "en") == original
    with pytest.raises(AssertionError, match="quoted menu captions changed"):
        module.later_open_spoken_instruction(ukrainian.replace("«", ""), "uk")


@pytest.mark.parametrize("damage", ["worker-only", "same-process", "normal-exit", "already-dead",
    "not-terminated", "wrong-source", "wrong-language", "changed-checksum", "changed-archive",
    "changed-graph", "empty-graph", "missing-ui-step", "no-speech", "invalid-speech-sequence",
    "foreign-window", "rejected-native-key", "provider-incomplete", "not-ordinary-ui", "missing-source-bytes",
    "unbound-interpreter"])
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
    elif damage == "unbound-interpreter":
        crash["process_identity"]["member_of_exact_owned_job"] = False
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


def test_crash_targets_and_observes_real_application_before_launcher_cleanup(tmp_path):
    """The launcher can retire a nested application with a zero exit code."""
    module = probe()
    writer, recovery, _, source = receipts(module)
    events = []
    application = SimpleNamespace(pid=writer["pid"], exit_code=None,
        observation={"launcher_pid": 1719, "application_pid": writer["pid"],
            "member_of_exact_owned_job": True, "live_on_admission": True,
            "identity_handle_retained": True, "loaded_python_image_sha256": "f" * 64})
    application.poll = lambda: application.exit_code

    def terminate_application():
        events.append("terminate actual application")
        application.exit_code = 73

    def wait_application(timeout=15):
        assert timeout == 15
        events.append("observe actual application exit")
        assert application.exit_code is not None
        return application.exit_code

    application.terminate = terminate_application
    application.wait = wait_application
    process = SimpleNamespace(pid=1719, returncode=None)

    def terminate_family():
        events.append("retire launcher family")
        if application.exit_code is None:
            application.exit_code = 0  # Observed UK outcome, not a normal receipt.
        process.returncode = 1

    def wait_launcher(timeout):
        assert timeout == 15 and process.returncode == 1
        events.append("observe launcher exit")
        return process.returncode

    process.terminate = terminate_family
    process.wait = wait_launcher
    crash = module.crash_writer(application, process, tmp_path / "normal-exit.json")
    assert module.validate_journey(writer, recovery, crash, source_commit=source, language="uk")["status"] == "PASS"
    assert crash["exit_code"] == 73 and crash["launcher_exit_code"] == 1
    assert events == ["terminate actual application", "observe actual application exit",
                      "retire launcher family", "observe launcher exit"]


@pytest.mark.parametrize("condition", ["live", "already-dead", "released", "native-refusal"])
def test_abrupt_application_termination_uses_only_the_retained_live_handle(condition):
    module = probe()
    application = module.OwnedApplication.__new__(module.OwnedApplication)
    application.handle = None if condition == "released" else 83
    application.poll = Mock(return_value=0 if condition == "already-dead" else None)
    application.kernel = SimpleNamespace(TerminateProcess=Mock(return_value=condition != "native-refusal"))
    if condition == "live":
        application.terminate()
        application.kernel.TerminateProcess.assert_called_once_with(83, 73)
    elif condition == "native-refusal":
        with pytest.raises(AssertionError, match="Cannot abruptly terminate"):
            application.terminate()
        application.kernel.TerminateProcess.assert_called_once_with(83, 73)
    else:
        with pytest.raises(AssertionError, match="was not live"):
            application.terminate()
        application.kernel.TerminateProcess.assert_not_called()


@pytest.mark.parametrize("condition", ["already-dead", "normal-receipt", "zero-exit", "wrong-exit", "wait-failed"])
def test_crash_cannot_promote_a_natural_exit_or_unobserved_termination(tmp_path, condition):
    module = probe()
    normal = tmp_path / "normal-exit.json"
    if condition == "normal-receipt":
        normal.write_text('{"status":"PASS"}', encoding="utf-8")
    application = SimpleNamespace(pid=81, observation={}, terminate=Mock(),
        poll=Mock(return_value=0 if condition == "already-dead" else None),
        wait=Mock(return_value=0 if condition == "zero-exit" else 74))
    if condition == "wait-failed":
        application.wait.side_effect = TimeoutError("Exact process remained live")
    process = SimpleNamespace(pid=80, terminate=Mock(), wait=Mock())
    with pytest.raises((AssertionError, TimeoutError)):
        module.crash_writer(application, process, normal)
    process.terminate.assert_not_called()
    process.wait.assert_not_called()
    if condition in {"already-dead", "normal-receipt"}:
        application.terminate.assert_not_called()
        application.wait.assert_not_called()
    else:
        application.terminate.assert_called_once_with()
        application.wait.assert_called_once_with(timeout=15)


def test_actual_windows_interpreter_is_bound_inside_owned_launcher_job(tmp_path):
    """Real Windows redirector/descendant handles; other hosts refuse admission."""
    module = probe()
    if os.name != "nt":
        with pytest.raises(AssertionError, match="production owned Windows job"):
            module.OwnedApplication(object(), {}, phase="writer", source_commit="a" * 40, language="en")
        return
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    path = tmp_path / "startup.json"
    script = tmp_path / "owned-interpreter.py"
    script.write_text(
        "import os,sys,time,runpy\nfrom pathlib import Path\n"
        "helper=runpy.run_path(sys.argv[1])\n"
        "helper['atomic_receipt'](sys.argv[2], dict(schema=1,status='APPLICATION_STARTED',phase='writer',"
        "source_commit='a'*40,ui_language='en',pid=os.getpid(),"
        "loaded_python_image=str(helper['loaded_python_image']()),"
        "logical_python_executable=str(Path(sys.executable).resolve(strict=True))))\n"
        "time.sleep(30)\n", encoding="utf-8")
    process = start_owned_process([sys.executable, "-I", "-B", "-X", "utf8", str(script),
        str(Path(module.__file__).resolve()), str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    application = None
    try:
        startup = module.wait_child(process, path, status="APPLICATION_STARTED", timeout=10)
        application = module.OwnedApplication(process, startup, phase="writer", source_commit="a" * 40, language="en")
        assert application.observation["member_of_exact_owned_job"] is True
        assert application.observation["launcher_pid"] == process.pid
        assert application.pid == startup["pid"] and application.poll() is None
        # A real, live foreign process is not admitted from a forged child PID.
        foreign = dict(startup, pid=os.getpid())
        with pytest.raises(AssertionError, match="not inside the exact owned launcher job"):
            module.OwnedApplication(process, foreign, phase="writer", source_commit="a" * 40, language="en")
        crash = module.crash_writer(application, process, tmp_path / "absent-normal-exit.json")
        assert crash["pid"] == application.pid and crash["exit_code"] == 73
        assert crash["alive_before_termination"] and crash["terminated_owned_family"]
        assert crash["writer_normal_exit_receipt"] is False
    finally:
        try:
            stop_owned_process(process)
        finally:
            if application is not None:
                application.close()
