"""CI-only prerequisite orchestration; these cases never install software."""
from contextlib import contextmanager
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

PROJECT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "ci_microsoft_provisioner_contract", PROJECT / "scripts/ci_prepare_microsoft_runtime.py")
ci = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ci)
COMMIT = "a" * 40


@pytest.fixture
def runner(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("CARR_DISPOSABLE_WINDOWS_CI", "1")
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    return tmp_path


@pytest.fixture
def native(runner, monkeypatch):
    events = []
    state = {"before": None, "exit": 0, "native": {"status": "PASS"}}

    def download(directory):
        events.append("download")
        path = directory / "synthetic-unexecuted.exe"
        path.write_bytes(b"synthetic fixture; never executed")
        return path

    @contextmanager
    def held(path):
        events.append("held")
        try:
            yield
        finally:
            events.append("released")

    def authenticity(path):
        events.append("authenticated")
        if state.get("bad_signature"):
            raise ValueError("signature rejected")
        return {"status": "Valid", "publisher": "Microsoft Corporation"}

    def execute(path, output):
        assert events[-1] == "authenticated"
        events.append("execute")
        return state["exit"]

    def check():
        events.append("native check")
        if state.get("bad_native"):
            raise RuntimeError("system DLL verification failed")
        return state["native"]

    def write(directory, name, report):
        (directory / name).write_text(json.dumps(report), encoding="utf-8")

    helper = SimpleNamespace(VERSION=(14, 52, 37029, 0), SHA256="b" * 64,
        _windows=lambda: None, _plain=lambda *a, **k: None,
        _installed_version=lambda: state["before"], _download=download,
        _held_installer=held, _authenticity=authenticity,
        _native_check=check, _write_report=write)
    monkeypatch.setattr(ci, "_source_identity", lambda expected: "c" * 64)
    monkeypatch.setattr(ci, "_load_helper", lambda: helper)
    monkeypatch.setattr(ci, "_run_installer", execute)
    return events, state, helper


@pytest.mark.parametrize("variable", ["GITHUB_ACTIONS", "CARR_DISPOSABLE_WINDOWS_CI"])
def test_unattended_install_cannot_run_without_both_explicit_ci_markers(
        runner, monkeypatch, variable):
    monkeypatch.delenv(variable)
    monkeypatch.setattr(ci, "_load_helper", lambda: pytest.fail("No prerequisite may be loaded."))
    with pytest.raises(RuntimeError, match="disposable CI"):
        ci.prepare(runner / "report", COMMIT)
    assert list(runner.iterdir()) == []


@pytest.mark.parametrize("destination", ["root", "outside", "parent-traversal"])
def test_ci_evidence_must_be_a_new_runner_child(runner, destination):
    output = {"root": runner, "outside": runner.parent / "outside-ci",
              "parent-traversal": runner / "a/../report"}[destination]
    with pytest.raises(ValueError, match="beneath RUNNER_TEMP"):
        ci._ci_destination(output)


def test_existing_verified_runtime_never_invokes_an_installer(runner, native):
    events, state, helper = native
    state["before"] = helper.VERSION
    report = ci.prepare(runner / "report", COMMIT)
    assert events == ["native check"]
    assert report["status"] == "PASS"
    assert report["installer_execution"] == "NOT_NEEDED"
    assert report["end_user_setup"] == "NOT_RUN"
    assert not list(runner.glob("resonance-msvc-ci-*"))


def test_new_runtime_requires_held_authenticated_installer_and_real_native_check(runner, native):
    events, state, helper = native
    output = runner / "report"
    report = ci.prepare(output, COMMIT)
    assert events == ["download", "held", "authenticated", "execute", "released", "native check"]
    assert report["status"] == report["installer_execution"] == "PASS"
    assert report["owner_terms_acceptance"] == "NOT_PERFORMED"
    assert {path.name for path in output.iterdir()} == {"prerequisite.json"}
    assert json.loads((output / "prerequisite.json").read_bytes()) == report
    assert len(list(runner.glob("resonance-msvc-ci-*/synthetic-unexecuted.exe"))) == 1


@pytest.mark.parametrize("code", [3010, 1602, 1603])
def test_restart_cancellation_and_installer_failure_cannot_advance(runner, native, code):
    events, state, helper = native
    state["exit"] = code
    output = runner / "report"
    with pytest.raises(RuntimeError):
        ci.prepare(output, COMMIT)
    assert "native check" not in events
    report = json.loads((output / "prerequisite.json").read_bytes())
    assert report["status"] == ("RESTART_REQUIRED" if code == 3010 else "FAIL")
    assert report["installer_execution"] != "PASS"


def test_invalid_signature_never_executes_installer(runner, native):
    events, state, helper = native
    state["bad_signature"] = True
    with pytest.raises(ValueError, match="signature rejected"):
        ci.prepare(runner / "report", COMMIT)
    assert events == ["download", "held", "authenticated", "released"]


@pytest.mark.parametrize("existing", [False, True])
def test_native_verification_failure_is_never_an_installation_pass(runner, native, existing):
    events, state, helper = native
    state["before"] = helper.VERSION if existing else None
    state["bad_native"] = True
    output = runner / "report"
    with pytest.raises(RuntimeError, match="system DLL"):
        ci.prepare(output, COMMIT)
    assert json.loads((output / "prerequisite.json").read_bytes())["status"] == "FAIL"


def test_existing_evidence_is_never_overwritten(runner, native):
    output = runner / "report"
    output.mkdir()
    keep = output / "original.txt"
    keep.write_text("keep", encoding="utf-8")
    with pytest.raises(FileExistsError):
        ci.prepare(output, COMMIT)
    assert keep.read_text(encoding="utf-8") == "keep"
    assert native[0] == []
