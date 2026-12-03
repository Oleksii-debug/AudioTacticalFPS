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
