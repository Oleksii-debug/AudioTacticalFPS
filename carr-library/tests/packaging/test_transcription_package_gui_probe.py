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
