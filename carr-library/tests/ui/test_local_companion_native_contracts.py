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
    cleanup = next(node for node in probe.body if isinstance(node, ast.FunctionDef) and node.name == "failure_close_step")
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
        "approval_threads": [],
        "time": SimpleNamespace(monotonic=lambda: 10), "phase": phase,
        "native": SimpleNamespace(chooser=lambda owner, title: None),
        "translate": lambda value: value, "specification": {"chooser": "Synthetic chooser"},
        "wx": SimpleNamespace(CallAfter=lambda callback: events.append(("queued-close", callback)))}
    exec(compile(ast.Module(body=[cleanup, failure], type_ignores=[]), str(path), "exec"), namespace)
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


def _actual_directory_navigation(operation, tmp_path, *, retained_focus):
    """Run each real generator around a data-only native window observation."""
    import ast
    import os
    from types import SimpleNamespace
    path = (tmp_path / ("selected-" + operation))
    path.mkdir()
    path = path.resolve(strict=True)
    (path / "original.txt").write_bytes(b"unchanged")
    pid = os.getpid()
    rows = {
        20: dict(pid=pid, root=20, class_name="#32770", text="Owned folder",
                 visible=True, enabled=True),
        21: dict(pid=pid, root=20, class_name="Edit", text=str(path),
                 visible=True, enabled=True),
    }
    observation = {"foreground": 20, "focus": 21, "text_reads": []}
    native = object.__new__(PROBE["NativeWindows"])
    native.user = SimpleNamespace(
        GetForegroundWindow=lambda: observation["foreground"],
        IsWindowVisible=lambda hwnd: rows[hwnd]["visible"],
        IsWindowEnabled=lambda hwnd: rows[hwnd]["enabled"],
        GetAncestor=lambda hwnd, _flag: rows[hwnd]["root"])
    native.process_id = lambda hwnd: rows[hwnd]["pid"]
    def text(hwnd, *, class_name=False):
        observation["text_reads"].append(hwnd)
        return rows[hwnd]["class_name" if class_name else "text"]
    native.text = text
    native.chooser = lambda owner, title: 20 if owner == 10 else None
    native.address = lambda owner: 21 if owner == 20 else None
    native.focus = lambda: observation["focus"]
    native.confirmation = lambda owner: 22 if owner == 20 else None
    events, checks = [], []
    def key(code, owner, modifiers=0):
        assert owner == 20
        events.append((code, owner, modifiers))
        if code == 13:
            rows[21]["visible"] = False
            observation["focus"] = 21 if retained_focus else 23
    def focus(button, owner):
        assert (button, owner) == (22, 20)
        observation["focus"] = button
        return button
    def action(_name):
        if False:
            yield
    def checked(label, condition):
        assert condition, label
        checks.append(label)
    clipboard = SimpleNamespace(Open=lambda: True, Close=lambda: None,
        SetData=lambda value: value == str(path))
    owner = SimpleNamespace(GetHandle=lambda: 10)
    source = Path(__file__).resolve().parents[2] / "scripts/windows_local_companion_gui_smoke.py"
    names = {operation, "wait"}
    nodes = [node for node in ast.walk(ast.parse(source.read_text(encoding="utf-8")))
             if isinstance(node, ast.FunctionDef) and node.name in names]
    assert len(nodes) == 2 and {node.name for node in nodes} == names
    namespace = dict(native=native, os=os, companion=path,
        state={"panel": owner, "translation": owner},
        specification={"chooser": "Owned folder"}, translate=lambda value: value,
        translation_t=lambda value: value, capture_panel_state=lambda label: None,
        activate=action, translation_action=action, checked=checked,
        focus_native=focus, key=key,
        wx=SimpleNamespace(MOD_ALT=1, MOD_CONTROL=2, WXK_RETURN=13,
                           WXK_SPACE=32, TheClipboard=clipboard, TextDataObject=lambda value: value))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), "exec"), namespace)
    sequence = namespace[operation](*((path,) if operation == "choose_export" else ()))
    for _step in range(3):  # The actual chooser, address and exact pasted-path waits.
        predicate, _label, timeout = next(sequence)
        assert timeout == 15 and predicate() is True
    predicate, label, timeout = next(sequence)
    assert "navigation" in label and timeout == 15
    return sequence, predicate, native, rows, observation, events, checks, path


@pytest.mark.parametrize("operation", ("choose_package", "choose_export"))
@pytest.mark.parametrize("retained_focus", (False, True))
def test_actual_package_and_export_generators_accept_the_observed_hidden_address(
        tmp_path, operation, retained_focus):
    sequence, ready, native, _rows, _observation, events, checks, path = _actual_directory_navigation(
        operation, tmp_path, retained_focus=retained_focus)
    assert native.focus() == (21 if retained_focus else 23) and ready() is True
    focused, label, timeout = next(sequence)
    assert "confirmation focus" in label and timeout == 15 and focused() is True
    _returned, label, timeout = next(sequence)
    assert "returned" in label and timeout == (180 if operation == "choose_package" else 15)
    sequence.close()
    assert events == [(68, 20, 1), (65, 20, 2), (86, 20, 2), (13, 20, 0), (32, 20, 0)]
    assert len(checks) == 1 and "directory identity is unchanged" in checks[0]
    assert (path / "original.txt").read_bytes() == b"unchanged"


@pytest.mark.parametrize("damage", (
    "foreign-picker", "foreign-address", "wrong-root", "wrong-class", "wrong-path",
    "visible-address", "hidden-picker", "wrong-foreground", "disabled-picker",
))
def test_shared_native_navigation_refuses_false_completion_before_any_confirmation(tmp_path, damage):
    sequence, ready, _native, rows, observation, events, checks, _path = _actual_directory_navigation(
        "choose_package", tmp_path, retained_focus=True)
    observation["text_reads"].clear()
    if damage == "foreign-picker":
        rows[20]["pid"] += 1
    elif damage == "foreign-address":
        rows[21]["pid"] += 1
    elif damage == "wrong-root":
        rows[21]["root"] = 99
    elif damage == "wrong-class":
        rows[21]["class_name"] = "Button"
    elif damage == "wrong-path":
        rows[21]["text"] += "-different"
    elif damage == "visible-address":
        rows[21]["visible"] = True
    elif damage == "hidden-picker":
        rows[20]["visible"] = False
    elif damage == "wrong-foreground":
        observation["foreground"] = 99
    else:
        rows[20]["enabled"] = False
    assert ready() is False and checks == [] and all(row[0] != 32 for row in events)
    if damage.startswith("foreign-"):
        assert observation["text_reads"] == []
    sequence.close()


@pytest.mark.parametrize("operation", ("choose_package", "choose_export"))
def test_actual_native_folder_generators_refuse_parent_replacement_before_confirmation(tmp_path, operation):
    sequence, ready, _native, _rows, _observation, events, checks, path = _actual_directory_navigation(
        operation, tmp_path, retained_focus=True)
    assert ready() is True
    retained = tmp_path / "original-retained"
    path.rename(retained)
    path.mkdir()
    with pytest.raises(AssertionError, match="directory identity is unchanged"):
        next(sequence)
    assert all(row[0] != 32 for row in events) and checks == []
    assert (retained / "original.txt").read_bytes() == b"unchanged"


@pytest.mark.parametrize("visible,enabled", ((False, False), (False, True), (True, False), (True, True)))
def test_owned_native_chooser_waits_for_visible_enabled_before_any_keyboard_input(visible, enabled):
    import os
    from types import SimpleNamespace
    observed = {"visible": visible, "enabled": enabled, "keys": []}
    native = object.__new__(PROBE["NativeWindows"])
    native.user = SimpleNamespace(
        GetForegroundWindow=lambda: 20,
        GetWindow=lambda handle, flag: 10 if (handle, flag) == (20, 4) else 0,
        IsWindowVisible=lambda handle: observed["visible"] if handle == 20 else True,
        IsWindowEnabled=lambda handle: observed["enabled"] if handle == 20 else True,
    )
    native.process_id = lambda handle: os.getpid() if handle in (10, 20) else -1
    native.text = lambda handle, class_name=False: "#32770" if class_name else "Exact owned picker"
    result = native.chooser(10, "Exact owned picker")
    assert result == (20 if visible and enabled else None)
    assert observed["keys"] == []
    observed.update(visible=True, enabled=True)
    assert native.chooser(10, "Exact owned picker") == 20
    with pytest.raises(AssertionError, match="different native dialog"):
        native.chooser(10, "Different picker")


def _observed_approval_rows():
    # Shape observed by actual f909 on Windows2022 in both locales. This fixture
    # verifies only the oracle; it does not claim Windows or inference execution.
    return [
        dict(hwnd=100, pid=10, role=50032, name="Approve supported-language discovery"),
        dict(hwnd=101, pid=10, role=50033, name="Approve supported-language discovery"),
        dict(hwnd=0, pid=10, role=50020,
             name="Check the selected Qwen model at http://127.0.0.1:18089? No selected text is sent."),
    ]


def test_actual_taskdialog_body_shape_uses_text_provider_not_window_title():
    rows = _observed_approval_rows()
    assert PROBE["uia_scope"](rows, 100, 10) == rows[2]["name"]
    rows[0]["name"] += " fabricated endpoint"
    assert "fabricated endpoint" not in PROBE["uia_scope"](rows, 100, 10)


@pytest.mark.parametrize("change", ("foreign_pid", "other_root", "name_type", "role_type",
                                    "oversize_text", "empty", "too_many"))
def test_owned_uia_body_refuses_changed_scope_or_excess_evidence(change):
    rows = _observed_approval_rows()
    if change == "foreign_pid":
        rows[2]["pid"] = 11
    elif change == "other_root":
        rows[0]["hwnd"] = 200
    elif change == "name_type":
        rows[2]["name"] = None
    elif change == "role_type":
        rows[2]["role"] = "50020"
    elif change == "oversize_text":
        rows[2]["name"] = "Ω" * 16385
    elif change == "empty":
        rows = []
    elif change == "too_many":
        rows *= 44
    with pytest.raises(ValueError):
        PROBE["uia_scope"](rows, 100, 10)


def _observed_native_buttons():
    return [
        dict(hwnd=106, pid=10, root=100, class_name="Button", control_id=0,
             visible=True, enabled=True, title="&Yes", style=0x50000000),
        dict(hwnd=107, pid=10, root=100, class_name="Button", control_id=0,
             visible=True, enabled=True, title="&No", style=0x50000001),
    ]


def test_actual_zero_id_taskdialog_pair_requires_default_no():
    assert PROBE["taskdialog_button_pair"](_observed_native_buttons(), 100, 10) == (106, 107)


@pytest.mark.parametrize("change", ("foreign_pid", "other_root", "visible", "default_yes",
                                    "not_default_no", "extra", "wrong_caption"))
def test_taskdialog_pair_never_selects_position_or_weakened_default(change):
    rows = _observed_native_buttons()
    if change == "foreign_pid":
        rows[0]["pid"] = 11
    elif change == "other_root":
        rows[0]["root"] = 200
    elif change == "visible":
        rows[1]["visible"] = False
    elif change == "default_yes":
        rows[0]["style"] |= 1
    elif change == "not_default_no":
        rows[1]["style"] &= ~1
    elif change == "extra":
        rows.append(dict(rows[0], hwnd=108))
    elif change == "wrong_caption":
        rows[1]["title"] = "&Cancel"
    assert PROBE["taskdialog_button_pair"](rows, 100, 10) is None


def _actual_failed_translation():
    import os
    from types import SimpleNamespace
    fail, state, report, events, panel = _actual_failure_callback(lambda report: None)
    scope = fail.__globals__
    observed = {"prompt_alive": True, "translation_alive": True, "foreground": 100,
                "focus": 107, "pid": os.getpid(), "read_titles": []}
    translation = SimpleNamespace(GetHandle=lambda: 90,
        IsBeingDeleted=lambda: not observed["translation_alive"],
        Close=lambda: events.append("translation-close"))
    state["translation"] = translation
    def caption(handle, *, class_name=False):
        observed["read_titles"].append(handle)
        return "Button" if class_name else "Approve supported-language discovery"
    def focus(target, window):
        events.append(("native-focus", target, window))
        observed["focus"] = target
        return target
    native = SimpleNamespace(process_id=lambda handle: observed["pid"], text=caption,
        focus=lambda: observed["focus"],
        chooser=lambda owner, title: 100 if owner == 90 and observed["prompt_alive"] else None,
        require_foreground=lambda handle: None,
        user=SimpleNamespace(GetForegroundWindow=lambda: observed["foreground"],
            IsWindow=lambda handle: observed["prompt_alive"] if handle == 100 else True,
            GetDlgItem=lambda handle, identifier: {6: 106, 7: 107}[identifier],
            IsWindowVisible=lambda handle: True, IsWindowEnabled=lambda handle: True,
            GetAncestor=lambda handle, flag: 100))
    scope.update(native=native, frame=object(), os=os,
        dialog_translator=lambda frame, labels: lambda text: text,
        native_consent_buttons=PROBE["native_consent_buttons"],
        focus_native=focus, key=lambda code, window: events.append(("native-key", code, window)))
    scope["wx"].WXK_SPACE = 32
    scope["wx"].WXK_ESCAPE = 27
    return fail, state, report, events, panel, translation, observed


def test_failure_uses_actual_no_then_waits_prompt_and_translation_return_before_panel_close():
    fail, state, report, events, panel, translation, observed = _actual_failed_translation()
    fail("original scope observation failed")
    step = fail.__globals__["failure_close_step"]
    assert ("native-key", 32, 100) in events
    assert not any(isinstance(item, tuple) and item[0] == "queued-close" for item in events)
    step()
    assert events.count(("native-key", 32, 100)) == 1
    observed.update(prompt_alive=False, foreground=90)
    step()
    assert ("queued-close", translation.Close) in events
    assert ("queued-close", panel.Close) not in events
    step()
    assert events.count(("queued-close", translation.Close)) == 1
    observed["translation_alive"] = False
    step()
    assert ("queued-close", panel.Close) in events
    assert report["errors"] == ["original scope observation failed"]


def test_failure_never_closes_a_provider_while_its_read_only_observer_is_live():
    from types import SimpleNamespace
    fail, state, report, events, _panel, _translation, _observed = _actual_failed_translation()
    fail.__globals__["approval_threads"] = [SimpleNamespace(is_alive=lambda: True)]
    fail("original observer timeout")
    assert not any(isinstance(item, tuple) and item[0] in {"native-key", "queued-close"}
                   for item in events)
    assert report["errors"] == ["original observer timeout"]


def test_failure_refuses_foreign_prompt_before_any_foreign_caption_or_input():
    fail, state, report, events, _panel, _translation, observed = _actual_failed_translation()
    observed["pid"] += 1
    fail("original scope observation failed")
    assert observed["read_titles"] == []
    assert not any(isinstance(item, tuple) and item[0] in {"native-key", "queued-close"}
                   for item in events)
    assert report["errors"][0] == "original scope observation failed"
    assert "foreign native prompt" in report["errors"][1]


def test_late_failure_diagnostics_remain_bounded_and_do_not_replace_the_first_error():
    fail, _state, report, _events, _panel = _actual_failure_callback(lambda report: None)
    fail("first")
    for index in range(100):
        fail("secondary " + str(index))
    assert report["errors"][0] == "first"
    assert len(report["errors"]) == 8


def test_failure_tick_drains_owned_cleanup_after_normal_aggregate_deadline():
    import ast
    from types import SimpleNamespace
    path = Path(__file__).resolve().parents[2] / "scripts/windows_local_companion_gui_smoke.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    probe = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "run_probe")
    tick = next(node for node in probe.body if isinstance(node, ast.FunctionDef) and node.name == "tick")
    events = []
    namespace = dict(state={"failure_cleanup": True, "failure_deadline": 160},
        time=SimpleNamespace(monotonic=lambda: 100), global_deadline=99,
        failure_close_step=lambda: events.append("normal-owned-cleanup"),
        frame=SimpleNamespace(working=False), panel_closed=lambda: True,
        native=SimpleNamespace(exited=lambda handle: True), retained_handles=[],
        approval_threads=[], gui=SimpleNamespace(ExitMainLoop=lambda: events.append("settled-loop-exit")),
        fail=lambda error: events.append(("unexpected-failure", error)), traceback=__import__("traceback"),
        timers=[], wx=SimpleNamespace(CallLater=lambda *_args: events.append("unexpected-reschedule")))
    exec(compile(ast.Module(body=[tick], type_ignores=[]), str(path), "exec"), namespace)
    namespace["tick"]()
    assert events == ["normal-owned-cleanup", "settled-loop-exit"]
