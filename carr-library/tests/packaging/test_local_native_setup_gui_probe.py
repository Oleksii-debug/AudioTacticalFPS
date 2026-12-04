"""Portable refusal contracts for the real Inno GUI qualifier.

These actual-file and native-observation fixtures do not execute Windows,
synthesize an installer result, or replace the separate native lifecycle gate.
"""
import ast
import hashlib
from pathlib import Path
import runpy
import sqlite3
import time
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parents[2]
C = runpy.run_path(str(HERE / "scripts/windows_local_native_setup_gui_smoke.py"))
SETUP, PYTHON, NATIVE, CORE, TARGET, BOOTSTRAP = (character * 64 for character in "abcdef")


def build():
    return {
        "schema": 1, "status": "BUILT_NOT_INSTALLED", "setup_sha256": SETUP,
        "source_commit": "1" * 40, "bundle_manifest_sha256": TARGET,
        "release_status": "unsigned-private-candidate", "application_version": "0.1.0",
        "local_native_preparation": {
            "schema": 1, "core_manifest_sha256": CORE, "target_manifest_sha256": TARGET,
            "native_manifest_sha256": NATIVE, "bootstrap_sha256": BOOTSTRAP,
            "embedded_native_binaries": False, "explicit_download_consent_required": True,
            "repair_reuses_exact_owned_runtime": True, "native_preparation_verified": False,
        },
    }


def admit(value):
    return C["admit_build"](value, SETUP, PYTHON, NATIVE)


def observation(checked=False):
    return {"pid": 40, "root": 100, "hwnd": 101, "visible": True, "enabled": True,
            "class_name": "TNewCheckListBox", "self_role": 0x23, "child_count": 1,
            "child_id": 1, "role": 0x2c, "name": C["LABELS"]["uk"]["consent"],
            "state": 0x100004 | (0x10 if checked else 0), "focus": 101}


def consent(value, checked=False, focused=False):
    return C["check_consent"](value, pid=40, root=100, caption=C["LABELS"]["uk"]["consent"],
                              checked=checked, focused=focused)


def reserved(root, *, target=TARGET):
    root.mkdir()
    values = {"schema": "1", "product": "Resonance.StandardInstall.v1", "state": "preparing",
              "bundle_sha256": target, "setup_sha256": SETUP, "owner_sha256": "0" * 64}
    (root / "installation.lease").write_bytes(b"")
    (root / "managed-install.ini").write_bytes(("[installation]\n" + "".join(
        key + "=" + value + "\n" for key, value in values.items())).encode("utf-8"))
    return root


def uninstalled(root, shortcuts, registry=None):
    return C["unchanged_installation"](root, setup_sha256=SETUP, target_sha256=TARGET,
                                       registry=registry, shortcuts=shortcuts)


def test_exact_core_only_compiled_build_is_admitted():
    value = build()
    assert admit(value) is value["local_native_preparation"]


def test_exact_wizard_caption_uses_the_original_compiler_version_and_refuses_missing_version():
    record = build()
    for language, title in (("en", "Setup - Resonance version 0.1.0"),
                            ("uk", "Встановлення — Resonance, версія 0.1.0")):
        labels = C["wizard_labels"](language, record["application_version"])
        assert labels["wizard"] == title
        assert labels["consent"] == C["LABELS"][language]["consent"]
        assert C["wizard_labels"](language, "0.2.0")["wizard"] != title
        assert C["LABELS"][language]["wizard"] != title  # The unversioned title is not admitted.
    for invalid in (None, 1, "", "0.1.0\n", "0.1.0 /other"):
        record["application_version"] = invalid
        with pytest.raises(AssertionError, match="compiler's application version"):
            admit(record)


def test_another_setup_cannot_borrow_the_build_receipt():
    value = build()
    value["setup_sha256"] = "9" * 64
    with pytest.raises(AssertionError, match="original build"):
        admit(value)


def test_other_native_authority_is_refused():
    value = build()
    value["local_native_preparation"]["native_manifest_sha256"] = "9" * 64
    with pytest.raises(AssertionError, match="independent authority"):
        admit(value)


def test_embedded_native_payload_or_implicit_consent_is_refused():
    for field, value in (("embedded_native_binaries", True),
                         ("explicit_download_consent_required", False),
                         ("repair_reuses_exact_owned_runtime", False),
                         ("native_preparation_verified", True)):
        record = build()
        record["local_native_preparation"][field] = value
        with pytest.raises(AssertionError, match="core-only"):
            admit(record)


def test_the_predetermined_target_must_match_the_setup():
    record = build()
    record["bundle_manifest_sha256"] = "9" * 64
    with pytest.raises(AssertionError, match="independent authority"):
        admit(record)


def test_partial_hash_or_missing_source_is_refused():
    for field in ("core_manifest_sha256", "target_manifest_sha256", "bootstrap_sha256"):
        record = build()
        record["local_native_preparation"][field] = "abc"
        with pytest.raises(AssertionError, match="SHA256"):
            admit(record)
    record = build()
    record["source_commit"] = None
    with pytest.raises(AssertionError, match="build source"):
        admit(record)


def test_real_msaa_default_off_has_no_checked_bit():
    row = observation()
    assert consent(row) is row
    assert not row["state"] & 0x10


def test_actual_checked_consent_requires_native_keyboard_focus():
    row = observation(True)
    assert consent(row, True, True) is row
    row["focus"] = 102
    with pytest.raises(AssertionError, match="keyboard focus"):
        consent(row, True, True)


def test_wrong_checkbox_state_cannot_be_a_default_or_opt_in():
    for actual, expected in ((True, False), (False, True)):
        with pytest.raises(AssertionError, match="checked state"):
            consent(observation(actual), expected)


def test_another_process_or_native_root_cannot_authorize_input():
    for field, value in (("pid", 41), ("root", 200), ("visible", False), ("enabled", False)):
        row = observation()
        row[field] = value
        with pytest.raises(AssertionError, match="one-item Inno"):
            consent(row)


def test_only_the_exact_single_msaa_checkbutton_is_admitted():
    for field, value in (("class_name", "Button"), ("child_count", 2), ("child_id", 0),
                         ("self_role", 0x21), ("role", 0x2b), ("name", "Other checkbox")):
        row = observation()
        row[field] = value
        with pytest.raises(AssertionError, match="one-item Inno"):
            consent(row)


def test_mixed_or_unavailable_msaa_state_is_not_consent():
    for flag in (0x1, 0x20):
        row = observation()
        row["state"] |= flag
        with pytest.raises(AssertionError, match="unavailable, mixed"):
            consent(row)


def test_original_cancelled_receipt_is_required():
    value = {"schema": 1, "status": "CANCELLED", "error": "PreparationCancelled: stopped", "notes": []}
    assert C["cancelled_result"](C["encoded"](value)) == value
    for field, replacement in (("status", "FAIL"), ("status", "PREPARED_NOT_INSTALLED"),
                               ("error", "TimeoutError: cancelled"), ("notes", "hidden")):
        changed = dict(value)
        changed[field] = replacement
        with pytest.raises(AssertionError, match="cancellation receipt"):
            C["cancelled_result"](C["encoded"](changed))


def test_duplicate_receipt_fields_cannot_change_the_interpretation():
    with pytest.raises(AssertionError, match="Duplicate"):
        C["exact_json"](b'{"status":"CANCELLED","status":"PASS"}')


def test_actual_setup_bytes_and_read_limits_are_preserved(tmp_path):
    path = tmp_path / "compiled.exe"
    original = b"MZ" + bytes(range(256)) * 8
    path.write_bytes(original)
    assert C["read_file"](path, len(original)) == original
    assert C["file_hash"](path) == hashlib.sha256(original).hexdigest()
    with pytest.raises(AssertionError, match="read bound"):
        C["read_file"](path, len(original) - 1)
    assert path.read_bytes() == original


def test_hard_linked_input_is_refused(tmp_path):
    import os
    path, alias = tmp_path / "original", tmp_path / "alias"
    path.write_bytes(b"original")
    os.link(path, alias)
    with pytest.raises(AssertionError, match="singly linked"):
        C["read_file"](alias)
    assert path.read_bytes() == alias.read_bytes() == b"original"


def test_absent_application_is_a_valid_unchanged_state(tmp_path):
    assert uninstalled(tmp_path / "new", tmp_path / "shortcuts") == {"state": "ABSENT", "files": []}


def test_only_the_real_preparing_reservation_can_remain(tmp_path):
    root = reserved(tmp_path / "root")
    before = {path.name: path.read_bytes() for path in root.iterdir()}
    result = uninstalled(root, tmp_path / "shortcuts")
    assert result == {"state": "FRESH_RESERVATION_ONLY", "files": ["installation.lease", "managed-install.ini"]}
    assert {path.name: path.read_bytes() for path in root.iterdir()} == before


def test_an_installed_application_or_maintenance_tree_is_not_a_cancel_pass(tmp_path):
    for name in ("app", "maintenance", "unins000.exe"):
        root = tmp_path / name.replace(".", "-")
        reserved(root)
        (root / name).write_bytes(b"not allowed after stopped setup")
        with pytest.raises(AssertionError, match="must not create"):
            uninstalled(root, tmp_path / "shortcuts")
        assert (root / name).read_bytes() == b"not allowed after stopped setup"


def test_another_target_reservation_is_refused_and_retained(tmp_path):
    root = reserved(tmp_path / "root", target="9" * 64)
    original = (root / "managed-install.ini").read_bytes()
    with pytest.raises(AssertionError, match="predetermined identity"):
        uninstalled(root, tmp_path / "shortcuts")
    assert (root / "managed-install.ini").read_bytes() == original


def test_registry_or_start_menu_mutation_is_not_a_cancel_pass(tmp_path):
    with pytest.raises(AssertionError, match="registration or Start-menu"):
        uninstalled(tmp_path / "root", tmp_path / "shortcuts", {"InstallLocation": "other"})
    shortcuts = tmp_path / "shortcuts"
    shortcuts.mkdir()
    sentinel = shortcuts / "foreign"
    sentinel.write_bytes(b"retained")
    with pytest.raises(AssertionError, match="registration or Start-menu"):
        uninstalled(tmp_path / "root", shortcuts)
    assert sentinel.read_bytes() == b"retained"


def test_real_sqlite_library_bytes_are_compared_without_rewriting(tmp_path):
    root = tmp_path / "library"
    root.mkdir()
    database = root / "library.sqlite"
    with sqlite3.connect(database) as connection:
        connection.execute("create table source (text text)")
        connection.execute("insert into source values (?)", ("Оригінал Ω",))
    before = C["tree_hashes"](root)
    assert C["tree_hashes"](root) == before
    with sqlite3.connect(database) as connection:
        connection.execute("insert into source values (?)", ("changed",))
    assert C["tree_hashes"](root) != before


class Keyboard:
    def __init__(self):
        self.current = 101
        self.calls = []
        self.base = SimpleNamespace(focus=lambda: self.current)
    def foreground(self, root):
        assert root == 100
    def key(self, code, root):
        self.calls.append((code, root))
        if code == 9:
            self.current = {101: 102, 102: 103, 103: 101}[self.current]
    def button(self, root, caption):
        assert root == 100 and caption == "Actual Stop"
        return 103


def test_actual_focus_route_uses_tab_without_setting_foreign_focus():
    native = Keyboard()
    wx = SimpleNamespace(WXK_TAB=9, WXK_SPACE=32, Yield=lambda: None)
    C["focus_control"](native, 100, 103, time.monotonic() + 1, wx)
    assert native.current == 103 and native.calls == [(9, 100), (9, 100)]


def test_button_activation_sends_one_space_only_after_its_observed_focus():
    native = Keyboard()
    wx = SimpleNamespace(WXK_TAB=9, WXK_SPACE=32, Yield=lambda: None)
    C["press_button"](native, 100, "Actual Stop", time.monotonic() + 1, wx)
    assert native.calls == [(9, 100), (9, 100), (32, 100)]


def test_expired_native_wait_cannot_execute_its_predicate():
    called = []
    with pytest.raises(AssertionError, match="Timed out"):
        C["wait_for"](lambda: called.append(True), "original deadline", time.monotonic() - 1,
                      SimpleNamespace(Yield=lambda: None))
    assert called == []


@pytest.mark.parametrize(("language", "title"), [
    ("en", "Setup - Resonance version 0.2.0.dev3"),
    ("uk", "Встановлення — Resonance, версія 0.2.0.dev3"),
])
def test_real_initial_predicate_requires_the_pinned_language_title(language, title):
    # These strings come from the exact is-6_7_4 NameAndVersion and
    # SetupWindowTitle messages used by the retained unmodified compiler.
    # Execute the actual qualifier predicate; this is a source contract, not
    # an observation of Windows or a substitute for its native wizard gate.
    tree = ast.parse((HERE / "scripts/windows_local_native_setup_gui_smoke.py").read_text(encoding="utf-8"))
    flow = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "run_locale")
    predicate = next(node for node in ast.walk(flow)
                     if isinstance(node, ast.FunctionDef) and node.name == "wizard_ready")
    rows = []
    scope = {"native": SimpleNamespace(rows=lambda: rows),
             "labels": C["wizard_labels"](language, "0.2.0.dev3"), "require": C["require"]}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[predicate], type_ignores=[])),
                 "actual_initial_wizard_predicate", "exec"), scope)
    ready = scope["wizard_ready"]
    expected = {"hwnd": 100, "class_name": "TWizardForm", "text": title,
                "visible": True, "enabled": True}
    old = dict(expected, hwnd=200, text=C["LABELS"][language]["wizard"] + " 0.2.0.dev3")
    rows[:] = [old]
    assert ready() is None
    for field, wrong in (("class_name", "TApplication"), ("visible", False), ("enabled", False),
                         ("text", title.replace("0.2.0.dev3", "0.2.0.dev4"))):
        rows[:] = [dict(expected, **{field: wrong})]
        assert ready() is None
    rows[:] = [old, expected]
    assert ready() == expected["hwnd"]
    rows.append(dict(expected, hwnd=300))
    with pytest.raises(AssertionError, match="additional live setup wizard"):
        ready()


@pytest.mark.parametrize(("language", "caption"), [
    ("en", "&Next"),
    ("uk", "&Далі"),
])
def test_real_button_predicate_uses_the_activated_inno_next_caption(language, caption):
    # is-6_7_4 Setup.MainFunc.SetActiveLanguage strips the legacy " >";
    # Setup.WizardForm assigns that activated message directly to NextButton.
    # Exercise the actual method without creating or claiming a native control.
    assert C["wizard_labels"](language, "0.2.0.dev3")["next"] == caption
    rows, roots = [], []
    def observed(root):
        roots.append(root)
        return rows
    native = SimpleNamespace(rows=observed)
    def button():
        return C["Native"].button(native, 100, caption)
    expected = {"hwnd": 101, "class_name": "TNewButton", "text": caption,
                "visible": True, "enabled": True}
    obsolete = dict(expected, hwnd=201, text=caption + " >")
    rows[:] = [obsolete]
    assert button() is None
    for field, value in (("class_name", "TNewStaticText"), ("visible", False),
                         ("enabled", False), ("text", caption.replace("&", ""))):
        rows[:] = [dict(expected, **{field: value})]
        assert button() is None
    for class_name in ("TNewButton", "Button"):
        rows[:] = [obsolete, dict(expected, class_name=class_name)]
        assert button() == expected["hwnd"]
    rows[:] = [expected, dict(expected, hwnd=301)]
    with pytest.raises(AssertionError, match="button caption is ambiguous"):
        button()
    assert roots and set(roots) == {100}


def test_real_adjacent_support_module_passes_its_pinned_loader():
    support = HERE / "scripts/windows_standard_installer_smoke.py"
    module = C["load_checked"](support.name, C["STANDARD_BLOB"])
    assert Path(module.__file__).resolve() == support.resolve()
    assert Path(module.owned_process.__code__.co_filename).resolve() == support.resolve()
