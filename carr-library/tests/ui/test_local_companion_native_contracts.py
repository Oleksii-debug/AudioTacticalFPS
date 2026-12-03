"""Source contracts for the native GUI qualifier; no Windows/model claim."""
from dataclasses import replace
from pathlib import Path
import runpy
import sqlite3

import pytest

from carr_library.providers import BudgetLedger, ProviderProfile, LOCAL_TRANSLATION_PROVIDER
from carr_library import local_translation_runtime, local_planner_runtime

PROBE = runpy.run_path(str(Path(__file__).resolve().parents[2] /
                          "scripts/windows_local_companion_gui_smoke.py"))
CHECKSUM = "a" * 64
OWNERS = {mode: runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts" / filename))
          for mode, filename in (("translation", "madlad_companion.py"),
                                 ("planner", "qwen_companion.py"))}


def retained():
    return ProviderProfile("untouched", "Existing connection", "openai-compatible",
        "http://127.0.0.1:1/v1", "synthetic-unrequested", ("llm",), local=True)


def local_profile(mode):
    if mode == "translation":
        api = local_translation_runtime
        return ProviderProfile("new-local", "Qualified local model", LOCAL_TRANSLATION_PROVIDER,
            api.ORIGIN, api.MODEL + "@" + api.REVISION + "#" + CHECKSUM,
            ("translation",), local=True)
    api = local_planner_runtime
    return ProviderProfile("new-local", "Qualified local model", "openai-compatible",
        api.ORIGIN, api.MODEL, ("llm",), local=True)


def ready(mode):
    runtime = local_translation_runtime if mode == "translation" else local_planner_runtime
    row = dict(status="READY", manifest_sha256=CHECKSUM, pid=123,
               origin=runtime.ORIGIN, api_loaded_weight_attestation="NOT_ATTESTED")
    if mode == "translation":
        row.update(languages=[dict(item) for item in OWNERS[mode]["CATALOG"]],
                   professional_linguistic_acceptance="FAIL")
    else:
        row.update(model_id=OWNERS[mode]["MODEL_ID"], semantic_acceptance="NOT_ATTESTED")
    return row


@pytest.mark.parametrize("mode", ("translation", "planner"))
def test_exact_real_profile_and_existing_account_are_required(mode):
    before, expected = retained(), local_profile(mode)
    assert PROBE["require_profile"]((before, expected), (before,), mode, CHECKSUM) == expected
    assert before == retained()


@pytest.mark.parametrize("mode", ("translation", "planner"))
@pytest.mark.parametrize("change", ("existing", "missing", "duplicate", "extra", "model", "endpoint"))
def test_profile_oracle_rejects_different_accounts_and_qualifications(mode, change):
    before, expected = retained(), local_profile(mode)
    profiles = [before, expected]
    if change == "existing":
        profiles[0] = replace(before, name="Unexpected overwrite")
    elif change == "missing":
        profiles.pop()
    elif change == "duplicate":
        profiles.append(expected)
    elif change == "extra":
        profiles.append(replace(expected, id="extra-local"))
    elif change == "model":
        profiles[1] = replace(expected, model="a-different-valid-model")
    elif change == "endpoint":
        profiles[1] = replace(expected, endpoint="http://127.0.0.1:5999" +
                              ("/v1" if mode == "planner" else ""))
    with pytest.raises(AssertionError):
        PROBE["require_profile"](profiles, (before,), mode, CHECKSUM)


@pytest.mark.parametrize("mode", ("translation", "planner"))
def test_ready_receipt_preserves_original_native_limits(mode):
    row = ready(mode)
    assert PROBE["require_ready"](row, mode, CHECKSUM) == 123


@pytest.mark.parametrize("mode", ("translation", "planner"))
@pytest.mark.parametrize("key,value", (
    ("status", "VERIFIED"), ("manifest_sha256", "b" * 64), ("pid", True),
    ("pid", 0), ("pid", "123"), ("origin", "http://127.0.0.1:19999"),
    ("api_loaded_weight_attestation", "PASS"),
))
def test_ready_oracle_refuses_another_scope_or_an_invented_attestation(mode, key, value):
    row = ready(mode)
    row[key] = value
    with pytest.raises(AssertionError):
        PROBE["require_ready"](row, mode, CHECKSUM)


@pytest.mark.parametrize("change", ("catalog", "quality", "reordered"))
def test_translation_oracle_does_not_turn_existing_linguistic_failure_into_pass(change):
    row = ready("translation")
    if change == "quality":
        row["professional_linguistic_acceptance"] = "PASS"
    elif change == "reordered":
        row["languages"] = list(reversed(row["languages"]))
    else:
        row["languages"] = [{"code": "en", "name": "English", "targets": ["en"]}]
    with pytest.raises(AssertionError):
        PROBE["require_ready"](row, "translation", CHECKSUM)


@pytest.mark.parametrize("field,value", (("model_id", "a-different-model"),
                                         ("semantic_acceptance", "PASS")))
def test_planner_oracle_requires_actual_model_and_separate_semantic_evidence(field, value):
    row = ready("planner")
    row[field] = value
    with pytest.raises(AssertionError):
        PROBE["require_ready"](row, "planner", CHECKSUM)


def test_normal_stop_requires_same_pid_and_exact_family_receipt():
    expected = {"status": "STOPPED", "pid": 123, "family_quiescent": True}
    PROBE["require_stopped"](expected, 123)
    for changed in ({**expected, "pid": 456}, {**expected, "family_quiescent": False},
                    {**expected, "status": "READY"}, {**expected, "unexpected": True}):
        with pytest.raises(AssertionError):
            PROBE["require_stopped"](changed, 123)


def test_process_identity_requires_both_real_ancestry_edges():
    PROBE["require_direct_family"]({123: 45, 45: 6}, 123, 45, 6)
    for parents, child, controller, current in (
            ({123: 45, 45: 99}, 123, 45, 6),
            ({123: 99, 45: 6}, 123, 45, 6),
            ({123: 45}, 123, 45, 6),
            ({123: 45, 45: 6}, 123, None, 6),
            ({123: 45, 45: 6}, True, 45, 6),
            ({123: 45, 45: 6}, 123, 45, 45)):
        with pytest.raises(AssertionError):
            PROBE["require_direct_family"](parents, child, controller, current)


def test_actual_readonly_ledger_oracle_does_not_create_or_hide_missing_data(tmp_path):
    missing = tmp_path / "missing.sqlite"
    with pytest.raises(sqlite3.OperationalError):
        PROBE["read_ledger"](missing)
    assert not missing.exists()
    ledger = BudgetLedger(tmp_path / "api-operations.sqlite")
    assert PROBE["read_ledger"](ledger.path) == {"approval": 0, "operation": 0}
    connection = sqlite3.connect(ledger.path)
    try:
        with connection:
            connection.execute("INSERT INTO approval VALUES (?, ?)", ("synthetic-task", "d" * 64))
            connection.execute("INSERT INTO operation VALUES (?, ?, ?, ?, ?, ?)",
                ("synthetic-operation", "synthetic-task", "e" * 64, 0, "reserved", None))
    finally:
        connection.close()
    before = ledger.path.read_bytes()
    assert PROBE["read_ledger"](ledger.path) == {"approval": 1, "operation": 1}
    assert ledger.path.read_bytes() == before


@pytest.fixture
def accepted_qwen_translation(tmp_path):
    """Real service/ledger/export with synthetic wire bytes; never a model claim."""
    import json
    from types import SimpleNamespace
    from carr_library.application import LibraryApp
    from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
    from carr_library.providers import ProfileStore, ProviderGateway
    from tests.loopback.test_translation_qwen_adapter import discovery, reply, profile

    source = "The library stores report QX-17."
    translated = "Бібліотека зберігає звіт QX-17."
    calls = []
    class Wire:
        def get(self, selected, route, headers, **options):
            assert route == "/v1/models" and headers == {}
            calls.append(("GET", route))
            return json.dumps(discovery()).encode()
        def post(self, selected, route, body, headers, **options):
            assert route == "/completion" and headers == {}
            calls.append(("POST", route))
            assert type(body) is bytes
            result = reply(json.loads(body.decode("utf-8")))
            result["content"] = json.dumps({"translation": translated}, ensure_ascii=False)
            return json.dumps(result, ensure_ascii=False).encode("utf-8")

    app = LibraryApp(tmp_path / "library")
    original = app.add_text(app.create_workspace("Native oracle fixture"), "Retained original", source)
    source_path = app.assets.resolve(original["asset"])
    before_source = source_path.read_bytes()
    profiles = ProfileStore(app.root / "api-connections.json")
    selected = profiles.save(profile())
    ledger = BudgetLedger(app.root / "api-operations.sqlite")
    service = TranslationService(app.root, profiles=profiles,
                                 gateway=ProviderGateway(ledger, transport=Wire()))
    service.refresh_languages(selected, approval=language_approval(selected))
    permit = translation_approval(selected, source, "en", "uk", 0)
    identity = service.submit(selected, source, "en", "uk", approval=permit)
    assert service.resume(identity)["status"] == "complete"
    job = service.jobs.load(identity)
    target = tmp_path / "export"
    service.export(identity, target)
    assert calls == [("GET", "/v1/models"), ("POST", "/completion")]
    assert source_path.read_bytes() == before_source
    return SimpleNamespace(service=service, ledger=ledger, profile=selected, job=job,
        operations=ledger.report(identity), source=source, translated=translated, export=target,
        source_path=source_path, before_source=before_source, calls=calls)


def test_qwen_native_oracles_admit_real_saved_gateway_receipts_and_structured_export(accepted_qwen_translation):
    fixture = accepted_qwen_translation
    row = PROBE["require_qwen_translation_result"](fixture.job, fixture.operations, fixture.profile,
        fixture.source, "en", "uk", fixture.translated)
    exported = PROBE["require_qwen_translation_export"](fixture.export, fixture.job)
    assert row["operation_count"] == 1 and row["status"] == "PASS"
    assert row["source"] == "en" and row["target"] == "uk"
    assert exported["export_count"] == 1 and len(exported["export_files"]) == 7
    assert fixture.source_path.read_bytes() == fixture.before_source
    assert fixture.calls == [("GET", "/v1/models"), ("POST", "/completion")]


@pytest.mark.parametrize("damage", (
    "source", "pair", "profile", "approval", "incomplete", "display",
    "receipt", "response-hash", "missing-operation", "uncertain", "duplicate-operation"))
def test_qwen_native_oracle_rejects_false_completion(accepted_qwen_translation, damage):
    from copy import deepcopy
    fixture = accepted_qwen_translation
    job, operations, displayed = deepcopy(fixture.job), deepcopy(fixture.operations), fixture.translated
    if damage == "source":
        job["source_text"] += " changed"
    elif damage == "pair":
        job["target_language"] = "en"
    elif damage == "profile":
        job["profile"]["id"] = "another-profile"
    elif damage == "approval":
        job["approval"]["max_calls"] = 2
    elif damage == "incomplete":
        job["status"] = "paused"
    elif damage == "display":
        displayed = fixture.source
    elif damage == "receipt":
        job["receipts"][0]["text"] += " changed"
    elif damage == "response-hash":
        job["receipts"][0]["response_sha256"] = "0" * 64
    elif damage == "missing-operation":
        operations.clear()
    elif damage == "uncertain":
        operations[0]["state"] = "uncertain"
    else:
        operations.append(deepcopy(operations[0]))
    with pytest.raises(AssertionError):
        PROBE["require_qwen_translation_result"](job, operations, fixture.profile,
            fixture.source, "en", "uk", displayed)
    assert fixture.service.jobs.load(fixture.job["id"]) == fixture.job
    assert fixture.source_path.read_bytes() == fixture.before_source


@pytest.mark.parametrize("damage", ("missing", "extra", "source", "translation", "quality", "structured", "narration"))
def test_actual_export_is_not_accepted_when_a_member_or_provenance_changes(accepted_qwen_translation, damage):
    from hashlib import sha256
    import json
    fixture = accepted_qwen_translation
    folder = fixture.export
    provenance = folder / "translation-provenance.json"
    receipt = json.loads(provenance.read_text(encoding="utf-8"))
    if damage == "missing":
        (folder / "bilingual.txt").unlink()
    elif damage == "extra":
        (folder / "extra.txt").write_text("unlisted", encoding="utf-8")
    elif damage in ("source", "translation"):
        filename = "original.txt" if damage == "source" else "translated.txt"
        raw = b"modified and rehashed"
        (folder / filename).write_bytes(raw)
        receipt["files"][filename] = sha256(raw).hexdigest()
    elif damage == "quality":
        receipt["automated_translation_quality"] = "PASS"
    elif damage == "structured":
        path = folder / "structured-translation.json"
        value = json.loads(path.read_text(encoding="utf-8"))
        value["documents"][0]["sections"][0]["text"] += " changed"
        raw = json.dumps(value, ensure_ascii=False).encode("utf-8")
        path.write_bytes(raw)
        receipt["files"][path.name] = sha256(raw).hexdigest()
    else:
        from carr_library.reader.narration_text import NarrationDraft
        draft = NarrationDraft(fixture.source, source_id="translation-source:" + fixture.job["source_sha256"])
        draft.replace_range(0, len(draft.text), "Changed narration", reason="Synthetic negative control")
        raw = json.dumps(draft.to_dict(), ensure_ascii=False).encode("utf-8")
        path = folder / "translation.narration.json"
        path.write_bytes(raw)
        receipt["files"][path.name] = sha256(raw).hexdigest()
    provenance.write_text(json.dumps(receipt, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(AssertionError):
        PROBE["require_qwen_translation_export"](folder, fixture.job)
    assert fixture.source_path.read_bytes() == fixture.before_source


@pytest.mark.parametrize("damage", ("none", "planner", "old-account", "extra", "endpoint", "provider", "credentials"))
def test_translation_handoff_preserves_the_owned_planner_and_all_prior_accounts(damage):
    previous, planner = retained(), local_profile("planner")
    from carr_library.providers import QWEN_TRANSLATION_PROVIDER
    translated = ProviderProfile("translation-new", "Local Qwen translation", QWEN_TRANSLATION_PROVIDER,
        "http://127.0.0.1:18089", local_planner_runtime.MODEL, ("translation",), local=True)
    rows = [previous, planner, translated]
    if damage == "none":
        assert PROBE["require_qwen_translation_profile"](rows, (previous,), planner) == translated
        return
    if damage == "planner":
        rows[1] = replace(planner, name="Changed planner")
    elif damage == "old-account":
        rows[0] = replace(previous, name="Changed old connection")
    elif damage == "extra":
        rows.append(replace(translated, id="extra-translator"))
    elif damage == "endpoint":
        rows[2] = replace(translated, endpoint="http://127.0.0.1:18090")
    elif damage == "provider":
        rows[2] = replace(translated, provider="openai-compatible", endpoint=local_planner_runtime.ORIGIN,
                          capabilities=("llm",))
    else:
        # A foreign credential cannot be silently ignored even before a request.
        rows[2] = replace(translated)
        object.__setattr__(rows[2], "credential_ref", "synthetic-unexpected-reference")
    with pytest.raises(AssertionError):
        PROBE["require_qwen_translation_profile"](rows, (previous,), planner)


def test_readonly_ledger_snapshot_detects_same_count_receipt_mutation(tmp_path):
    ledger = BudgetLedger(tmp_path / "operations.sqlite")
    connection = sqlite3.connect(ledger.path)
    try:
        with connection:
            connection.execute("INSERT INTO approval VALUES (?, ?)", ("synthetic", "a" * 64))
            connection.execute("INSERT INTO operation VALUES (?, ?, ?, ?, ?, ?)",
                ("synthetic-operation", "synthetic", "b" * 64, 0, "complete", "c" * 64))
        before_bytes = ledger.path.read_bytes()
        first = PROBE["ledger_snapshot"](ledger.path)
        assert ledger.path.read_bytes() == before_bytes
        with connection:
            connection.execute("UPDATE operation SET output_sha256=?", ("d" * 64,))
        second = PROBE["ledger_snapshot"](ledger.path)
        assert first != second
        assert len(first["approval"]) == len(second["approval"]) == 1
        assert len(first["operation"]) == len(second["operation"]) == 1
    finally:
        connection.close()


def test_native_class_buffer_preserves_the_actual_dialog_class():
    """Replay the observed oversize class-API failure; native execution is separate."""
    import ctypes
    from types import SimpleNamespace
    observed = []
    def read_class(window, buffer, count):
        observed.append((window, count))
        if count >= 32768:
            return 0
        buffer.value = "#32770"
        return len(buffer.value)
    native = object.__new__(PROBE["NativeWindows"])
    native.c = SimpleNamespace(create_unicode_buffer=ctypes.create_unicode_buffer,
                               get_last_error=lambda: 87)
    native.user = SimpleNamespace(GetClassNameW=read_class)
    assert native.text(123, class_name=True) == "#32770"
    assert observed == [(123, 512)]


def test_native_class_failure_propagates_its_real_error():
    import ctypes
    from types import SimpleNamespace
    native = object.__new__(PROBE["NativeWindows"])
    native.c = SimpleNamespace(create_unicode_buffer=ctypes.create_unicode_buffer,
                               get_last_error=lambda: 1400)
    native.user = SimpleNamespace(GetClassNameW=lambda *args: 0)
    with pytest.raises(OSError, match="GetClassNameW") as caught:
        native.text(123, class_name=True)
    assert caught.value.errno == 1400


def test_native_class_truncation_cannot_satisfy_any_chooser_predicate():
    import ctypes
    from types import SimpleNamespace
    def truncated(window, buffer, count):
        buffer.value = "x" * (count - 1)
        return count - 1
    native = object.__new__(PROBE["NativeWindows"])
    native.c = SimpleNamespace(create_unicode_buffer=ctypes.create_unicode_buffer,
                               get_last_error=lambda: 0)
    native.user = SimpleNamespace(GetClassNameW=truncated)
    with pytest.raises(ValueError, match="truncated"):
        native.text(123, class_name=True)


def test_native_empty_title_keeps_its_existing_independent_buffer():
    import ctypes
    from types import SimpleNamespace
    calls = []
    def empty_title(window, buffer, count):
        calls.append((window, count))
        return 0
    native = object.__new__(PROBE["NativeWindows"])
    native.c = SimpleNamespace(create_unicode_buffer=ctypes.create_unicode_buffer)
    native.user = SimpleNamespace(GetWindowTextW=empty_title)
    assert native.text(123) == ""
    assert calls == [(123, 32768)]


def test_panel_observation_distinguishes_foreground_and_selection_without_actions():
    state = {"foreground": 10, "panel": 20, "working": False, "busy": False,
             "selected": True, "folder": "C:/synthetic Qwen"}
    before = dict(state)
    report = {"status": "FAIL"}
    PROBE["record_panel_observation"](report, "selection-timeout", {
        "foreground_hwnd": lambda: state["foreground"], "panel_hwnd": lambda: state["panel"],
        "frame_working": lambda: state["working"], "panel_busy": lambda: state["busy"],
        "selection_matches": lambda: state["selected"], "displayed_folder": lambda: state["folder"]})
    assert report["status"] == "FAIL" and state == before
    row = report["panel_observations"][0]
    assert row["selection_matches"] is True and not row["frame_working"] and not row["panel_busy"]
    assert row["foreground_hwnd"] != row["panel_hwnd"]


def test_panel_observation_preserves_other_fields_when_a_control_is_gone():
    def gone():
        raise RuntimeError("deleted native control")
    report = {}
    PROBE["record_panel_observation"](report, "before-close", {
        "panel_status": gone, "frame_working": lambda: True, "selected_root": lambda: None})
    assert report["panel_observations"] == [{
        "label": "before-close", "panel_status": None, "frame_working": True,
        "selected_root": None, "observation_errors": {"panel_status": "RuntimeError"}}]


def test_panel_observation_caps_text_and_rows_without_repr():
    class NoDiagnosticRepr:
        def __repr__(self):
            raise AssertionError("must not inspect arbitrary objects")
    report = {}
    for index in range(20):
        PROBE["record_panel_observation"](report, "x" * 200, {
            "panel_status": lambda: "z" * 10000, "unexpected": NoDiagnosticRepr})
    assert len(report["panel_observations"]) == 10
    assert all(len(row["label"]) == 160 and len(row["panel_status"]) == 4096
               and row["unexpected"] is None
               and row["observation_errors"] == {"unexpected": "TypeError"}
               for row in report["panel_observations"])


def _actual_failure_callback(observe):
    import ast
    from types import SimpleNamespace
    path = Path(__file__).resolve().parents[2] / "scripts/windows_local_companion_gui_smoke.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    probe = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "run_probe")
    failure = next(node for node in probe.body if isinstance(node, ast.FunctionDef) and node.name == "fail")
    events = []
    window = SimpleNamespace(IsBeingDeleted=lambda: False, GetHandle=lambda: 20,
                             Close=lambda: events.append("actual-close-callback"))
    state = {"panel": window, "translation": None, "failure_cleanup": False, "phase": "selection-wait"}
    report = {"status": "FAIL", "errors": []}
    def capture(label):
        events.append(("observe", label, state["failure_cleanup"], state["phase"]))
        observe(report)
    def phase(label):
        events.append(("phase", label))
        state["phase"] = report["phase"] = label
    namespace = {"state": state, "report": report, "capture_panel_state": capture,
        "time": SimpleNamespace(monotonic=lambda: 10), "phase": phase,
        "native": SimpleNamespace(chooser=lambda owner, title: None),
        "translate": lambda value: value, "specification": {"chooser": "Synthetic chooser"},
        "wx": SimpleNamespace(CallAfter=lambda callback: events.append(("queued-close", callback)))}
    exec(compile(ast.Module(body=[failure], type_ignores=[]), str(path), "exec"), namespace)
    return namespace["fail"], state, report, events, window


@pytest.mark.parametrize("observer_raises", (False, True))
def test_pre_cleanup_observation_preserves_first_error_and_normal_close(observer_raises):
    def observation(report):
        assert report["errors"] == ["original selection timeout"]
        if observer_raises:
            raise ValueError("read-only observation failed")
    fail, state, report, events, window = _actual_failure_callback(observation)
    fail("original selection timeout")
    assert events[0] == ("observe", "first-failure-before-normal-close", False, "selection-wait")
    assert state["failure_cleanup"] is True and state["failure_deadline"] == 70
    assert report["errors"] == ["original selection timeout"]
    assert ("queued-close", window.Close) in events
    assert report.get("panel_observation_error") == ("ValueError" if observer_raises else None)


def test_secondary_failure_does_not_replace_first_panel_observation():
    fail, state, report, events, _window = _actual_failure_callback(lambda report: None)
    fail("original selection timeout")
    original = list(events)
    fail("secondary cleanup error")
    assert events == original
    assert report["errors"] == ["original selection timeout", "secondary cleanup error"]
