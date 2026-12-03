"""Source/receipt admission for the real Windows GUI probe; no native PASS claim."""
from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load():
    spec = importlib.util.spec_from_file_location(
        "asr_native_package_probe", ROOT / "scripts/windows_transcription_package_gui_smoke.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def probe():
    return load()


@pytest.fixture
def observed(probe):
    """Explicit synthetic evidence exercises only the receipt gate."""
    identity = {"source_commit": "a" * 40, "source_tree": "b" * 40, "python_files": 1}
    locale = {
        "status": "PASS", "recognition_jobs": 0, "owned_cleanup": "PASS", "errors": [],
        "actions": {"declined_install": 1, "installed": 1, "declined_select": 1,
                    "selected": 2, "stopped_install": 1, "closed_active_install": 1},
        "displayed": {"model": "small", "device": "cpu", "compute_type": "int8"},
        "keys": [{"synthetic_fixture": True}], "checks": ["synthetic receipt only"],
        "profile": {"id": "c" * 32, "engine": "supplied-whisper", "enabled": True,
                    "manifest_sha256": probe.MANIFEST_SHA256},
    }
    return {"source_commit": identity["source_commit"], "source_tree": identity["source_tree"],
        "package_sha256": probe.ARCHIVE_SHA256, "package_bytes": probe.ARCHIVE_BYTES,
        "runtime_manifest_sha256": probe.MANIFEST_SHA256,
        "installed_before": identity, "installed_after": dict(identity),
        "locales": {"en": deepcopy(locale), "uk": deepcopy(locale)}}


def test_complete_synthetic_receipt_is_only_admitted_without_modifying_it(probe, observed):
    before = deepcopy(observed)
    probe.require_report(observed)
    assert observed == before
    assert "status" not in observed  # This function cannot manufacture a native top-level PASS.


@pytest.mark.parametrize("damage", [
    "one-locale", "no-install", "no-active-close", "recognition-created",
    "cleanup-unknown", "wrong-package", "wrong-manifest", "missing-source",
    "different-installed-source", "wrong-profile", "no-keys", "native-error",
])
def test_partial_or_different_native_evidence_cannot_be_accepted(probe, observed, damage):
    if damage == "one-locale":
        del observed["locales"]["uk"]
    elif damage == "no-install":
        observed["locales"]["en"]["actions"]["installed"] = 0
    elif damage == "no-active-close":
        observed["locales"]["uk"]["actions"]["closed_active_install"] = 0
    elif damage == "recognition-created":
        observed["locales"]["uk"]["recognition_jobs"] = 1
    elif damage == "cleanup-unknown":
        observed["locales"]["en"]["owned_cleanup"] = "NOT_CONFIRMED"
    elif damage == "wrong-package":
        observed["package_sha256"] = "0" * 64
    elif damage == "wrong-manifest":
        observed["runtime_manifest_sha256"] = "0" * 64
    elif damage == "missing-source":
        del observed["installed_before"]
        del observed["installed_after"]
    elif damage == "different-installed-source":
        observed["installed_after"]["source_tree"] = "d" * 40
    elif damage == "wrong-profile":
        observed["locales"]["en"]["profile"]["manifest_sha256"] = "0" * 64
    elif damage == "no-keys":
        observed["locales"]["uk"]["keys"] = []
    else:
        observed["locales"]["en"]["errors"] = ["native failure"]
    with pytest.raises(AssertionError):
        probe.require_report(observed)


@pytest.mark.parametrize("line_endings", ["lf", "crlf"])
def test_only_the_actual_reviewed_neighboring_native_utilities_are_loaded(
        probe, tmp_path, monkeypatch, line_endings):
    source = (ROOT / "scripts/windows_local_companion_gui_smoke.py").read_bytes().replace(b"\r\n", b"\n")
    if line_endings == "crlf":
        source = source.replace(b"\n", b"\r\n")
    helper = tmp_path / "windows_local_companion_gui_smoke.py"
    helper.write_bytes(source)
    monkeypatch.setattr(probe, "__file__", str(tmp_path / "windows_transcription_package_gui_smoke.py"))
    windows, installed = probe.utilities()
    assert windows.__name__ == "NativeWindows"
    assert installed.__name__ == "installed_identity"
    assert callable(windows) and callable(installed)
    assert helper.read_bytes() == source


def test_a_changed_neighbor_is_rejected_before_its_code_is_executed(probe, tmp_path, monkeypatch):
    helper = tmp_path / "windows_local_companion_gui_smoke.py"
    helper.write_text("raise AssertionError('changed helper must not execute')\n", encoding="utf-8")
    monkeypatch.setattr(probe, "__file__", str(tmp_path / "windows_transcription_package_gui_smoke.py"))
    with pytest.raises(ValueError, match="exact reviewed"):
        probe.utilities()


class NativeObservation:
    """Synthetic Win32 responses exercise diagnostics, never chooser admission."""
    def __init__(self, records, foreground=20, focus=21):
        from types import SimpleNamespace
        self.records, self.foreground, self.focused = records, foreground, focus
        self.read_titles = []
        self.user = SimpleNamespace(
            GetForegroundWindow=lambda: self.foreground,
            GetWindow=lambda handle, relation: self.records[handle]["owner"],
            IsWindowEnabled=lambda handle: self.records[handle]["enabled"],
            IsWindowVisible=lambda handle: self.records[handle]["visible"])

    def process_id(self, handle):
        return self.records[handle]["pid"]

    def text(self, handle, *, class_name=False):
        self.read_titles.append((handle, class_name))
        return self.records[handle]["class_name" if class_name else "title"]

    def focus(self):
        return self.focused


def observed_windows(probe):
    def record(title, window_class, owner):
        return dict(pid=probe.os.getpid(), title=title, class_name=window_class,
                    owner=owner, enabled=True, visible=True)
    return {20: record("Choose the supplied recognition ZIP", "#32770", 10),
            10: record("Local speech transcription", "wxWindowNR", 0)}


def test_native_observation_preserves_exact_title_class_owner_and_focus(probe):
    native = NativeObservation(observed_windows(probe))
    snapshot = probe.native_window_snapshot(native, 10)
    assert snapshot["foreground"] == 20 and snapshot["focus"] == 21
    assert [row["hwnd"] for row in snapshot["owner_chain"]] == [20, 10]
    assert snapshot["owner_chain"][0]["class_name"] == "#32770"
    assert snapshot["owner_chain"][0]["title"] == "Choose the supplied recognition ZIP"
    assert snapshot["owner_chain"][1]["class_name"] == "wxWindowNR"
    assert snapshot["expected_owner"] == 10
    assert "status" not in snapshot  # Diagnostics grant no native acceptance.


def test_native_observation_keeps_an_unrecognized_real_class_instead_of_admitting_it(probe):
    records = observed_windows(probe)
    records[20].update(class_name="ObservedUnrecognizedClass", title="Observed title")
    snapshot = probe.native_window_snapshot(NativeObservation(records), 10)
    assert snapshot["owner_chain"][0]["class_name"] == "ObservedUnrecognizedClass"
    assert snapshot["owner_chain"][0]["title"] == "Observed title"
    assert "status" not in snapshot


def test_native_observation_does_not_read_foreign_window_text(probe):
    records = observed_windows(probe)
    records[20]["pid"] = probe.os.getpid() + 1
    native = NativeObservation(records)
    snapshot = probe.native_window_snapshot(native, 10)
    assert snapshot["owner_chain"] == [
        {"hwnd": 20, "pid": probe.os.getpid() + 1, "foreign_process": True}]
    assert native.read_titles == []
    assert "focus" not in snapshot


def test_native_observation_failure_cannot_replace_the_original_native_error(probe):
    native = NativeObservation({})
    snapshot = probe.native_window_snapshot(native, 10)
    assert snapshot["observation_error"].startswith("KeyError:")
    locale = {"errors": ["Original chooser timeout"]}
    probe.retain_window_snapshot(locale, snapshot)
    assert locale["errors"] == ["Original chooser timeout"]


def test_native_observations_are_deduplicated_bounded_and_keep_initial_rows(probe):
    locale = {}
    first = {"foreground": 20, "owner_chain": [{"hwnd": 20}]}
    probe.retain_window_snapshot(locale, first)
    probe.retain_window_snapshot(locale, deepcopy(first))
    assert locale["window_observations"] == [first]
    for index in range(1, 100):
        probe.retain_window_snapshot(locale, {"foreground": 20 + index})
    assert len(locale["window_observations"]) == 64
    assert locale["window_observations"][0] == first
    assert locale["window_observations"][-1] == {"foreground": 83}
    assert locale["window_observations_truncated"] is True


def test_native_observation_bounds_owner_chain_and_native_strings(probe):
    records = {index: dict(pid=probe.os.getpid(), title="T" * 2000,
                           class_name="C" * 1000, owner=index + 1,
                           enabled=True, visible=True) for index in range(20, 30)}
    snapshot = probe.native_window_snapshot(NativeObservation(records), 10)
    assert len(snapshot["owner_chain"]) == 8
    assert snapshot["owner_chain_truncated"] is True
    assert all(len(row["title"]) == 512 and len(row["class_name"]) == 128
               for row in snapshot["owner_chain"])


class ConsentObservation(NativeObservation):
    """Synthetic handle states exercise admission; no native result is claimed."""
    def __init__(self, probe):
        pid = probe.os.getpid()
        records = {handle: dict(pid=pid, title="", class_name=kind, owner=20,
                    enabled=True, visible=True)
                   for handle, kind in ((20, "#32770"), (21, "Button"), (22, "Button"))}
        super().__init__(records, foreground=20, focus=22)
        self.items, self.item_reads, self.roots = {6: 21, 7: 22}, [], {21: 20, 22: 20}
        self.user.GetDlgItem = self.get_item
        self.user.GetAncestor = lambda handle, relation: self.roots[handle]
        self.chooser = lambda owner, title: 20

    def get_item(self, handle, identifier):
        assert handle == 20
        self.item_reads.append(identifier)
        return self.items.get(identifier)

class TaskConsentObservation(ConsentObservation):
    """Replay the retained TaskDialog Win32 shape; this is not native evidence."""
    def __init__(self, probe):
        from types import SimpleNamespace
        super().__init__(probe)
        self.items = {}
        self.records[21].update(title="&Yes", control_id=0, style=1342177280)
        self.records[22].update(title="&No", control_id=0, style=1342177281)
        self.descendants = [21, 22]
        self.c = SimpleNamespace(WINFUNCTYPE=lambda *args: lambda callback: callback,
                                 c_int=int, c_ssize_t=int)
        self.w = SimpleNamespace(BOOL=bool, HWND=int, LPARAM=int)
        def enumerate_children(owner, callback, data):
            assert owner == 20
            for child in self.descendants:
                if not callback(child, data):
                    return False
            return True
        self.user.EnumChildWindows = enumerate_children
        self.user.GetDlgCtrlID = lambda child: self.records[child]["control_id"]
        self.user.GetWindowLongPtrW = lambda child, index: self.records[child]["style"]


def test_actual_zero_id_taskdialog_pair_is_found_without_input_or_direct_ids(probe):
    native = TaskConsentObservation(probe)
    assert probe.native_consent_buttons(native, 20) == (21, 22)
    assert set(native.item_reads) == {6, 7}
    assert native.items == {} and native.focus() == 22


@pytest.mark.parametrize("damage", [
    "missing-yes", "duplicate-no", "changed-no", "nonzero-id", "not-default",
    "foreign-button", "wrong-root", "disabled-no", "hidden-yes", "wrong-class",
])
def test_taskdialog_caption_alone_cannot_authorize_a_native_choice(probe, damage):
    native = TaskConsentObservation(probe)
    if damage == "missing-yes":
        native.descendants.remove(21)
    elif damage == "duplicate-no":
        native.records[21]["title"] = "&No"
    elif damage == "changed-no":
        native.records[22]["title"] = "&Continue"
    elif damage == "nonzero-id":
        native.records[22]["control_id"] = 99
    elif damage == "not-default":
        native.records[22]["style"] = 1342177280
    elif damage == "foreign-button":
        native.records[22]["pid"] += 1
    elif damage == "wrong-root":
        native.roots[22] = 99
    elif damage == "disabled-no":
        native.records[22]["enabled"] = False
    elif damage == "hidden-yes":
        native.records[21]["visible"] = False
    else:
        native.records[22]["class_name"] = "Edit"
    assert probe.native_consent_buttons(native, 20) is None
    assert native.focus() == 22


def test_taskdialog_foreign_descendant_is_refused_without_reading_its_title(probe):
    native = TaskConsentObservation(probe)
    native.records[21]["pid"] += 1
    assert probe.native_consent_buttons(native, 20) is None
    assert native.read_titles == []


def test_taskdialog_native_read_failure_never_becomes_readiness(probe):
    native = TaskConsentObservation(probe)
    def failed(_child, _index):
        raise OSError("Actual native read failed")
    native.user.GetWindowLongPtrW = failed
    assert probe.native_consent_buttons(native, 20) is None
    assert native.focus() == 22


def test_taskdialog_enumeration_is_bounded_and_duplicate_handles_are_refused(probe):
    native = TaskConsentObservation(probe)
    native.descendants.append(22)
    assert probe.native_consent_buttons(native, 20) is None
    native = TaskConsentObservation(probe)
    for child in range(1000, 1129):
        native.records[child] = dict(native.records[21], class_name="Static")
    native.descendants = list(range(1000, 1129)) + [21, 22]
    assert probe.native_consent_buttons(native, 20) is None
    assert len(native.read_titles) == 128


def test_native_consent_waits_for_dialog_and_controls_before_reading_choice(probe):
    native = ConsentObservation(probe)
    native.records[20]["visible"] = False
    assert probe.native_consent_buttons(native, 20) is None
    assert native.item_reads == []
    native.records[20]["visible"] = True
    native.records[22]["visible"] = False
    assert probe.native_consent_buttons(native, 20) is None
    native.records[22]["visible"] = True
    assert probe.native_consent_buttons(native, 20) == (21, 22)
    assert set(native.item_reads) == {6, 7}
    assert native.focus() == 22  # The readiness observer cannot choose or focus a button.


@pytest.mark.parametrize("damage", [
    "dialog-disabled", "missing-yes", "missing-no", "hidden-yes", "disabled-no",
    "wrong-class", "foreign-button", "wrong-root",
])
def test_native_consent_requires_the_exact_visible_enabled_owned_pair(probe, damage):
    native = ConsentObservation(probe)
    if damage == "dialog-disabled":
        native.records[20]["enabled"] = False
    elif damage == "missing-yes":
        del native.items[6]
    elif damage == "missing-no":
        del native.items[7]
    elif damage == "hidden-yes":
        native.records[21]["visible"] = False
    elif damage == "disabled-no":
        native.records[22]["enabled"] = False
    elif damage == "wrong-class":
        native.records[22]["class_name"] = "Edit"
    elif damage == "foreign-button":
        native.records[22]["pid"] += 1
    else:
        native.roots[22] = 99
    assert probe.native_consent_buttons(native, 20) is None
    assert native.focus() == 22


def test_native_consent_does_not_inspect_foreign_dialog_controls(probe):
    native = ConsentObservation(probe)
    native.records[20]["pid"] += 1
    assert probe.native_consent_buttons(native, 20) is None
    assert native.item_reads == [] and native.read_titles == []


@pytest.mark.parametrize("approved", [False, True])
@pytest.mark.parametrize("layout", ["ordinary", "taskdialog"])
def test_actual_permission_generator_waits_inside_its_original_deadline(probe, approved, layout):
    import ast
    from types import SimpleNamespace
    tree = ast.parse(Path(probe.__file__).read_text(encoding="utf-8"))
    names = {"chooser", "permission", "wait"}
    nodes = [node for node in ast.walk(tree)
             if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in nodes} == names and len(nodes) == 3
    native = (TaskConsentObservation if layout == "taskdialog" else ConsentObservation)(probe)
    native.records[20]["visible"] = False
    checks, inputs = [], []
    def checked(label, condition):
        assert condition, label
        checks.append(label)
    def focus(button, owner):
        assert owner == 20 and button in (21, 22)
        native.focused = button
        return button
    namespace = dict(native=native, native_consent_buttons=probe.native_consent_buttons,
        state={"view": SimpleNamespace(dialog=SimpleNamespace(GetHandle=lambda: 10))},
        translate=lambda value: value, observe_windows=lambda label: None,
        checked=checked, focus=focus, key=lambda *args: inputs.append(args),
        wx=SimpleNamespace(WXK_SPACE=32))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(probe.__file__), "exec"), namespace)
    sequence = namespace["permission"](approved)
    predicate, label, timeout = next(sequence)
    assert timeout == 20 and label == "actual owned chooser: Local recognition package"
    assert predicate() is False and inputs == [] and checks == []
    native.records[20]["visible"] = True
    native.records[22]["visible"] = False
    assert predicate() is False and inputs == [] and checks == []
    native.records[22]["visible"] = True
    assert predicate() is True and inputs == [] and checks == []
    focused, label, timeout = next(sequence)
    assert checks == ["the actual consent dialog defaults to No"]
    assert label == "explicit native permission choice" and timeout == 20
    assert focused() is True and native.focus() == (21 if approved else 22)
    with pytest.raises(StopIteration):
        next(sequence)
    assert inputs == [(32, 20)]


@pytest.mark.parametrize("working,busy,finished,child,expected", [
    (True, False, True, False, False),
    (False, True, False, False, False),
    (False, True, True, True, False),
    (False, False, False, False, True),
    (False, False, True, False, True),
    (False, True, True, False, True),
])
def test_failure_unwind_cannot_replace_actual_worker_acknowledgement(
        probe, working, busy, finished, child, expected):
    from types import SimpleNamespace
    calls = []
    unwind = SimpleNamespace(fail=lambda reason: calls.append(reason))
    frame = SimpleNamespace(working=working)
    # Actual request_close may leave busy set after an already finished operation.
    view = SimpleNamespace(session=SimpleNamespace(busy=busy, operation_finished=finished))
    parents = {probe.os.getpid() + 100: probe.os.getpid()} if child else {}
    assert probe.unwind_after_worker_acknowledgement(
        unwind, frame, view, parents, "Original native failure") is expected
    assert calls == (["Original native failure"] if expected else [])


@pytest.mark.parametrize("line_endings", ["lf", "crlf"])
def test_actual_reviewed_modal_unwind_is_loaded_without_running_its_probe(
        probe, tmp_path, monkeypatch, line_endings):
    source = (ROOT / "tests/ui/native_nvda_research_smoke.py").read_bytes().replace(b"\r\n", b"\n")
    if line_endings == "crlf":
        source = source.replace(b"\n", b"\r\n")
    path = tmp_path / "tests/ui/native_nvda_research_smoke.py"
    path.parent.mkdir(parents=True)
    path.write_bytes(source)
    (tmp_path / "scripts").mkdir()
    monkeypatch.setattr(probe, "__file__", str(tmp_path / "scripts/windows_transcription_package_gui_smoke.py"))
    owns, unwind = probe.modal_failure_utilities()
    assert owns.__name__ == "native_window_belongs_to"
    assert unwind.__name__ == "NativeModalFailureUnwind"
    assert path.read_bytes() == source


def test_changed_modal_unwind_is_rejected_before_any_code_runs(probe, tmp_path, monkeypatch):
    path = tmp_path / "tests/ui/native_nvda_research_smoke.py"
    path.parent.mkdir(parents=True)
    path.write_text("raise AssertionError('unreviewed unwind must not execute')\n", encoding="utf-8")
    (tmp_path / "scripts").mkdir()
    monkeypatch.setattr(probe, "__file__", str(tmp_path / "scripts/windows_transcription_package_gui_smoke.py"))
    with pytest.raises(ValueError, match="exact reviewed"):
        probe.modal_failure_utilities()


class DirectoryObservation(ConsentObservation):
    """Native IDOK observations only; this fixture never opens a real dialog."""
    def __init__(self, probe):
        super().__init__(probe)
        self.items = {1: 21}
        self.records[20].update(title="Choose the installed recognition folder", owner=10)
        self.records[21].update(title="Select Folder")
        self.records[22].update(class_name="Edit", title="")
        self.records[10] = dict(self.records[20], class_name="wxWindowNR", owner=0)
        windows, _ = probe.utilities()
        self.require_foreground = lambda handle: windows.require_foreground(self, handle)
        self.chooser = lambda owner, title: windows.chooser(self, owner, title)
        self.address = lambda handle: windows.address(self, handle)
        self.confirmation = lambda handle: windows.confirmation(self, handle)


def test_owned_directory_confirmation_does_not_require_address_focus_to_move(probe):
    native = DirectoryObservation(probe)
    assert native.focus() == 22
    assert probe.native_directory_confirmation(native, 20) == 21
    assert native.item_reads == [1]
    assert native.focus() == 22  # Readiness does not move focus or select anything.


@pytest.mark.parametrize("damage", [
    "dialog-hidden", "dialog-disabled", "dialog-class", "foreign-dialog",
    "other-foreground", "missing-button", "hidden-button", "disabled-button",
    "button-class", "foreign-button", "button-root", "empty-caption",
])
def test_directory_confirmation_requires_actual_owned_visible_enabled_idok(probe, damage):
    native = DirectoryObservation(probe)
    if damage == "dialog-hidden":
        native.records[20]["visible"] = False
    elif damage == "dialog-disabled":
        native.records[20]["enabled"] = False
    elif damage == "dialog-class":
        native.records[20]["class_name"] = "Edit"
    elif damage == "foreign-dialog":
        native.records[20]["pid"] += 1
    elif damage == "other-foreground":
        native.foreground = 10
    elif damage == "missing-button":
        native.items.clear()
    elif damage == "hidden-button":
        native.records[21]["visible"] = False
    elif damage == "disabled-button":
        native.records[21]["enabled"] = False
    elif damage == "button-class":
        native.records[21]["class_name"] = "Edit"
    elif damage == "foreign-button":
        native.records[21]["pid"] += 1
    elif damage == "button-root":
        native.roots[21] = 10
    else:
        native.records[21]["title"] = ""
    assert probe.native_directory_confirmation(native, 20) is None
    assert native.focus() == 22
    if damage in ("foreign-dialog", "other-foreground"):
        assert native.item_reads == [] and native.read_titles == []
    if damage == "foreign-button":
        assert (21, True) not in native.read_titles and (21, False) not in native.read_titles


def test_directory_confirmation_read_failure_is_not_native_readiness(probe):
    native = DirectoryObservation(probe)
    def failed(_handle, _identifier):
        raise OSError("Actual IDOK observation failed")
    native.user.GetDlgItem = failed
    with pytest.raises(OSError, match="Actual IDOK observation failed"):
        probe.native_directory_confirmation(native, 20)
    assert native.focus() == 22


@pytest.mark.parametrize("retained_address_focus", [True, False])
def test_actual_directory_generator_waits_for_idok_and_preserves_exact_paste(
        probe, retained_address_focus):
    import ast
    from types import SimpleNamespace
    tree = ast.parse(Path(probe.__file__).read_text(encoding="utf-8"))
    names = {"chooser", "choose_directory", "paste", "wait"}
    nodes = [node for node in ast.walk(tree)
             if isinstance(node, ast.FunctionDef) and node.name in names]
    assert len(nodes) == 4 and {node.name for node in nodes} == names
    native = DirectoryObservation(probe)
    native.records[21]["enabled"] = False
    inputs, pasted, observations = [], [], []
    wx = SimpleNamespace(MOD_ALT=1, MOD_CONTROL=2, WXK_RETURN=13, WXK_SPACE=32)
    def focus(target, owner):
        native.require_foreground(owner)
        assert target in (21, 22)
        native.focused = target
        return target
    def key(code, owner, modifiers=0):
        native.require_foreground(owner)
        inputs.append((code, owner, modifiers))
        if (code, modifiers) == (ord("D"), wx.MOD_ALT):
            native.focused = 22
        elif (code, modifiers) == (ord("V"), wx.MOD_CONTROL):
            native.records[22]["title"] = pasted[-1]
        elif code == wx.WXK_RETURN and not retained_address_focus:
            native.focused = 20
    namespace = dict(native=native,
        native_directory_confirmation=probe.native_directory_confirmation,
        state={"view": SimpleNamespace(dialog=SimpleNamespace(GetHandle=lambda: 10))},
        translate=lambda value: value, observe_windows=observations.append,
        focus=focus, key=key, clipboard=pasted.append, wx=wx)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(probe.__file__), "exec"), namespace)
    destination = Path("Пакети розпізнавання 🧪") / "Готове розпізнавання 🧪"
    sequence = namespace["choose_directory"]("Choose the installed recognition folder", destination)
    for expected_label in (
            "actual owned chooser: Choose the installed recognition folder",
            "native directory address edit", "native text focus",
            "exact common-dialog Unicode text"):
        predicate, label, timeout = next(sequence)
        assert label == expected_label and timeout == 20
        assert predicate() is True
    predicate, label, timeout = next(sequence)
    assert label == "native directory confirmation available" and timeout == 20
    assert pasted == [str(destination)] and native.text(22) == str(destination)
    assert native.focus() == (22 if retained_address_focus else 20)
    assert predicate() is False  # Enter alone cannot bypass the real disabled button.
    assert not any(code == wx.WXK_SPACE for code, _, _ in inputs)
    native.records[21]["enabled"] = True
    native.records[30] = dict(native.records[20])
    native.foreground = 30
    assert predicate() is False  # Another otherwise valid owned chooser is not this chooser.
    assert not any(code == wx.WXK_SPACE for code, _, _ in inputs)
    native.foreground = 20
    native.records[10]["pid"] += 1
    with pytest.raises(AssertionError, match="owner escaped"):
        predicate()
    assert not any(code == wx.WXK_SPACE for code, _, _ in inputs)
    native.records[10]["pid"] -= 1
    assert predicate() is True
    predicate, label, timeout = next(sequence)
    assert label == "native directory confirmation focus" and timeout == 20
    assert predicate() is True and native.focus() == 21
    with pytest.raises(StopIteration):
        next(sequence)
    assert inputs == [
        (ord("D"), 20, wx.MOD_ALT), (ord("A"), 20, wx.MOD_CONTROL),
        (ord("V"), 20, wx.MOD_CONTROL), (wx.WXK_RETURN, 20, 0), (wx.WXK_SPACE, 20, 0)]
    assert observations == [
        "chooser: Choose the installed recognition folder",
    ]
