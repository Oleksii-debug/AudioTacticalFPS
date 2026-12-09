"""Source setup consent, provenance and local assembly orchestration.

Synthetic archives and receipts exercise real local validation. Only process
and network boundaries are replaced; these cases never install the application.
Windows-only CMD cases, when collected, execute the actual refusal branch.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "resonance_source_setup_under_test", ROOT / "packaging/source_setup.py")
setup = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = setup
SPEC.loader.exec_module(setup)

COMMIT = "1234567890abcdef1234567890abcdef12345678"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    kit = tmp_path / "kit"
    kit.mkdir()
    for name in ("source_setup.py", "source-setup-tools.lock"):
        shutil.copyfile(ROOT / "packaging" / name, kit / name)
    (kit / "README_UK.txt").write_text("Public setup fixture.\n", encoding="utf-8")
    (kit / "StartFromSource.cmd").write_text("@echo off\r\nexit /b 0\r\n", encoding="utf-8")
    manifest = {"schema": 1, "repository": "https://github.com/Oleksii-debug/AudioTacticalFPS.git",
                "source_commit": COMMIT,
                "files": {p.name: sha(p) for p in kit.iterdir()}}
    metadata = kit / "source-setup.json"
    metadata.write_text(json.dumps(manifest), encoding="utf-8")
    local = tmp_path / "local"
    work = local / "ResonanceSetup" / ("a" * 32)
    executable = work / "python/python.exe"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"Public nonexecutable Python runtime fixture\n")
    archive = work / "python.tar.gz"
    with tarfile.open(archive, "w:gz") as payload:
        member = tarfile.TarInfo("python/python.exe")
        member.size = executable.stat().st_size
        payload.addfile(member, io.BytesIO(executable.read_bytes()))
    name = "source_setup_fixture_" + tmp_path.name.replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, kit / "source_setup.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    monkeypatch.setitem(module.PYTHON, "sha256", sha(archive))
    local_sys = SimpleNamespace(**vars(sys))
    local_sys.executable = str(executable)
    local_sys.platform = "win32"
    local_sys.version_info = (3, 11, 18)
    monkeypatch.setattr(module, "sys", local_sys)
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    return SimpleNamespace(module=module, kit=kit, work=work, executable=executable,
                           archive=archive, manifest=manifest, metadata=metadata)


def rewrite_manifest(prepared, **changes):
    value = json.loads(prepared.metadata.read_text(encoding="utf-8"))
    value.update(changes)
    prepared.metadata.write_text(json.dumps(value), encoding="utf-8")


def test_real_admission_reads_verified_kit_and_python_without_side_effects(prepared, monkeypatch):
    sut = prepared.module
    before = {p.relative_to(prepared.work).as_posix(): sha(p)
              for p in prepared.work.rglob("*") if p.is_file()}
    monkeypatch.setattr(sut, "_download", lambda *a, **k: pytest.fail("Admission cannot download."))
    monkeypatch.setattr(sut, "_run", lambda *a, **k: pytest.fail("Admission cannot execute."))
    plan = sut.load_plan(prepared.kit, prepared.work)
    assert plan is not None
    assert {p.relative_to(prepared.work).as_posix(): sha(p)
            for p in prepared.work.rglob("*") if p.is_file()} == before


@pytest.mark.parametrize("commit", ["main", "1" * 39, "1" * 41, "A" * 40, True, None, [COMMIT]])
def test_admission_requires_one_exact_lowercase_commit(prepared, commit):
    rewrite_manifest(prepared, source_commit=commit)
    with pytest.raises((ValueError, RuntimeError)):
        prepared.module.load_plan(prepared.kit, prepared.work)
    assert not (prepared.work / "downloads").exists()


@pytest.mark.parametrize("name", ["source_setup.py", "source-setup-tools.lock", "StartFromSource.cmd", "README_UK.txt"])
def test_changed_kit_member_is_rejected_before_any_acquisition(prepared, name):
    (prepared.kit / name).write_bytes(b"Changed after kit publication")
    with pytest.raises((ValueError, RuntimeError)):
        prepared.module.load_plan(prepared.kit, prepared.work)
    assert not (prepared.work / "downloads").exists()


@pytest.mark.parametrize("case", ["archive", "executable", "different-interpreter"])
def test_unverified_python_is_not_used(prepared, case):
    if case == "archive":
        prepared.archive.write_bytes(b"Unverified runtime archive")
    elif case == "executable":
        prepared.executable.write_bytes(b"Different extracted executable")
    else:
        alternate = prepared.kit.parent / "other-python.exe"
        alternate.write_bytes(prepared.executable.read_bytes())
        prepared.module.sys.executable = str(alternate)
    with pytest.raises((ValueError, RuntimeError)):
        prepared.module.load_plan(prepared.kit, prepared.work)
    assert not (prepared.work / "downloads").exists()


@pytest.mark.parametrize("name", ["downloads", "git", "source", "toolenv", "assembly"])
def test_existing_work_is_preserved_instead_of_overwritten(prepared, name):
    folder = prepared.work / name
    folder.mkdir()
    retained = folder / "user-file.txt"
    retained.write_bytes(b"Existing user data")
    with pytest.raises((FileExistsError, ValueError, RuntimeError)):
        prepared.module.load_plan(prepared.kit, prepared.work)
    assert retained.read_bytes() == b"Existing user data"


@pytest.mark.parametrize("name", ["CI", "GITHUB_ACTIONS"])
def test_ci_refusal_precedes_any_download_or_process(prepared, monkeypatch, name):
    monkeypatch.setenv(name, "true")
    monkeypatch.setattr(prepared.module, "_download", lambda *a, **k: pytest.fail("CI cannot acquire."))
    monkeypatch.setattr(prepared.module, "_run", lambda *a, **k: pytest.fail("CI cannot execute."))
    with pytest.raises(ValueError):
        prepared.module.load_plan(prepared.kit, prepared.work)
    assert set(p.name for p in prepared.work.iterdir()) == {"python", "python.tar.gz"}


@pytest.mark.parametrize("case", ["platform", "architecture", "python"])
def test_unsupported_host_refuses_before_mutation(prepared, monkeypatch, case):
    sut = prepared.module
    if case == "platform":
        sut.sys.platform = "linux"
    elif case == "architecture":
        monkeypatch.setattr(sut.struct, "calcsize", lambda fmt: 4)
    else:
        sut.sys.version_info = (3, 10, 0)
    with pytest.raises(ValueError):
        sut.load_plan(prepared.kit, prepared.work)
    assert set(p.name for p in prepared.work.iterdir()) == {"python", "python.tar.gz"}


@pytest.mark.parametrize("change", ["unhashed", "duplicate", "pip-option", "missing-tool"])
def test_resealed_but_invalid_tool_lock_is_refused(prepared, change):
    path = prepared.kit / "source-setup-tools.lock"
    original = path.read_text(encoding="utf-8")
    records = [line for line in original.splitlines() if line and not line.startswith("#")]
    if change == "unhashed":
        changed = original + "unreviewed==1.0\n"
    elif change == "duplicate":
        changed = original + records[0] + "\n"
    elif change == "pip-option":
        changed = original + "--extra-index-url https://example.invalid/simple\n"
    else:
        changed = "\n".join(line for line in original.splitlines() if not line.startswith("wheel==")) + "\n"
    path.write_text(changed, encoding="utf-8")
    manifest = json.loads(prepared.metadata.read_text(encoding="utf-8"))
    manifest["files"][path.name] = sha(path)
    prepared.metadata.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError):
        prepared.module.load_plan(prepared.kit, prepared.work)


@pytest.fixture
def execution(prepared, monkeypatch):
    sut, work = prepared.module, prepared.work
    system = prepared.kit.parent / "Windows"
    command = system / "System32/cmd.exe"
    command.parent.mkdir(parents=True)
    command.write_bytes(b"Nonexecuted Windows command processor fixture")
    monkeypatch.setenv("SystemRoot", str(system))
    monkeypatch.setenv("WINDIR", str(system))
    raw = io.BytesIO()
    with ZipFile(raw, "w") as archive:
        archive.writestr("cmd/git.exe", b"Nonexecuted selected Git fixture")
        archive.writestr("mingw64/bin/libfixture.dll", b"Nonexecuted Git dependency")
    git_bytes = raw.getvalue()
    monkeypatch.setitem(sut.MINGIT, "size", len(git_bytes))
    monkeypatch.setitem(sut.MINGIT, "sha256", hashlib.sha256(git_bytes).hexdigest())
    state = SimpleNamespace(prepared=prepared, calls=[], owned=[], downloads=[], fail=None,
                            head=COMMIT, dirty="", defect=None, receipt=None, source_defect=None,
                            job_process=object())
    def download(record, destination):
        assert record == sut.MINGIT
        assert destination == work / "mingit.zip"
        state.downloads.append(destination)
        destination.write_bytes(git_bytes)
    def run(arguments, *, cwd, env, log):
        arguments = list(map(str, arguments))
        label = log.stem
        state.calls.append((label, arguments, Path(cwd), dict(env)))
        log.write_text("Synthetic process boundary: " + label, encoding="utf-8")
        if label == state.fail:
            raise RuntimeError("Selected subprocess failed")
        source = work / "source"
        if label == "git-init":
            source.mkdir()
        elif label == "git-checkout":
            package = source / "carr-library/packaging"
            package.mkdir(parents=True)
            (package / "assemble_owner_delivery.py").write_text("# Nonexecuted assembler fixture\n")
            (package / "SetupOnThisPC.cmd").write_bytes(b"@echo off\r\nrem Existing installer fixture\r\n")
            for name in ("source_setup.py", "source-setup-tools.lock"):
                shutil.copyfile(prepared.kit / name, package / name)
            (package / "windows-python.json").write_text(json.dumps({"download": {
                "url": sut.PYTHON["url"], "sha256": sut.PYTHON["sha256"],
                "major": 3, "minor": 11, "os": "windows", "arch": {"family": "x86_64"}}}), encoding="utf-8")
            if state.source_defect:
                if state.source_defect == "windows-python.json":
                    definition = json.loads((package / state.source_defect).read_text(encoding="utf-8"))
                    definition["download"]["sha256"] = "0" * 64
                    (package / state.source_defect).write_text(json.dumps(definition), encoding="utf-8")
                else:
                    (package / state.source_defect).write_bytes(b"Different selected-source helper or lock")
        elif label == "git-head":
            return state.head
        elif label == "git-status":
            return state.dirty
        elif label == "create-tools":
            python = work / "toolenv/Scripts/python.exe"
            python.parent.mkdir(parents=True)
            python.write_bytes(b"Nonexecuted isolated build Python fixture")
        elif label == "assemble-local":
            base = work / "assembly/local-only-base"
            base.mkdir(parents=True)
            source_entrypoint = source / "carr-library/packaging/SetupOnThisPC.cmd"
            shutil.copyfile(source_entrypoint, base / "SetupOnThisPC.cmd")
            (base / "bundle-manifest.json").write_text(json.dumps({
                "source_commit": COMMIT, "files": {"SetupOnThisPC.cmd": sha(source_entrypoint)}}), encoding="utf-8")
            receipt = {"schema": 1, "status": "LOCAL_ONLY_ASSEMBLED_NOT_QUALIFIED",
                       "distribution": "PROHIBITED_LOCAL_ONLY", "source_commit": COMMIT,
                       "installation_route": "owner-local", "setup_entrypoint": "SetupOnThisPC.cmd",
                       "local_native_runtime": "NOT_TRANSFERRED", "local_audio_runtime": "NOT_TRANSFERRED",
                       "bundle": str(base), "manifest_sha256": sha(base / "bundle-manifest.json")}
            if state.defect == "commit": receipt["source_commit"] = "0" * 40
            elif state.defect == "status": receipt["status"] = "READY"
            elif state.defect == "distribution": receipt["distribution"] = "TRANSFER_GATE_PASSED"
            elif state.defect == "schema": receipt["schema"] = True
            elif state.defect == "bundle": receipt["bundle"] = str(work / "another-bundle")
            elif state.defect == "manifest": (base / "bundle-manifest.json").write_bytes(b"Different manifest")
            elif state.defect == "entrypoint": (base / "SetupOnThisPC.cmd").write_bytes(b"Different setup command")
            state.receipt = receipt
            (work / "assembly/assembly.json").write_text(json.dumps(receipt), encoding="utf-8")
        return ""
    def owned_run(arguments, *, cwd, env, log, job_process, timeout):
        assert job_process is state.job_process
        assert 0 < timeout <= 7200
        state.owned.append(log.stem)
        return run(arguments, cwd=cwd, env=env, log=log)
    monkeypatch.setattr(sut, "_download", download)
    monkeypatch.setattr(sut, "_run", run)
    monkeypatch.setattr(sut, "_job_process", lambda source: state.job_process)
    monkeypatch.setattr(sut, "_owned_run", owned_run)
    return state


def test_accepted_run_uses_hash_locked_tools_and_existing_local_assembler(execution, monkeypatch):
    p = execution.prepared
    monkeypatch.setenv("PIP_EXTRA_INDEX_URL", "https://example.invalid/private-index")
    monkeypatch.setenv("HF_TOKEN", "public-synthetic-test-value")
    plan = p.module.load_plan(p.kit, p.work)
    p.module.run_plan(plan)
    steps = {label: (arguments, cwd, env) for label, arguments, cwd, env in execution.calls}
    assert execution.downloads == [p.work / "mingit.zip"]
    fetch = steps["git-fetch"][0]
    assert fetch[-4:] == ["--depth=1", "--no-tags", "origin", COMMIT]
    assert steps["git-checkout"][0][-3:] == ["checkout", "--detach", "FETCH_HEAD"]
    pip, _, environment = steps["install-tools"]
    for argument in ("--isolated", "--only-binary=:all:", "--no-deps", "--require-hashes"):
        assert argument in pip
    assert pip[pip.index("-r") + 1] == str(p.kit / "source-setup-tools.lock")
    assert pip[pip.index("--cache-dir") + 1] == str(p.work / "pip-cache")
    assert "PIP_EXTRA_INDEX_URL" not in environment and "HF_TOKEN" not in environment
    assembler, cwd, _ = steps["assemble-local"]
    assert assembler[3] == str(p.work / "source/carr-library/packaging/assemble_owner_delivery.py")
    assert "--local-only" in assembler
    assert assembler[assembler.index("--source-commit") + 1] == COMMIT
    assert cwd == p.work / "source/carr-library"
    assert steps["installer"][1] == p.work / "assembly/local-only-base"
    assert [label for label, *_ in execution.calls].count("installer") == 1
    assert execution.owned == ["create-tools", "install-tools", "check-tools", "assemble-local"]
    receipt = json.loads((p.work / "source-setup-receipt.json").read_bytes())
    assert receipt["status"] == "INSTALLER_RETURNED"
    assert receipt["installation"] == "SEE_INSTALLER_RESULT_NOT_INFERRED"
    assert receipt["distribution"] == "PROHIBITED_LOCAL_ONLY"


@pytest.mark.parametrize("label", ["git-fetch", "create-tools", "install-tools", "check-tools", "assemble-local"])
def test_failed_preparation_never_opens_installer(execution, label):
    p = execution.prepared
    execution.fail = label
    with pytest.raises(RuntimeError, match="Selected subprocess failed"):
        p.module.run_plan(p.module.load_plan(p.kit, p.work))
    assert "installer" not in [step[0] for step in execution.calls]
    receipt = json.loads((p.work / "source-setup-receipt.json").read_bytes())
    assert receipt["status"] == "FAIL" and receipt["stage"] == label
    assert p.executable.is_file() and p.archive.is_file()


@pytest.fixture
def owned_process(monkeypatch):
    """Use actual log streams around a controlled native-process boundary."""
    state = SimpleNamespace(instances=[], waits=[], now=0.0, result=0,
                            payload="Перевірка завершена.\n".encode("utf-8"), close_error=None)
    class Process:
        def __init__(self, arguments, *, cwd, env, stdout, stderr,
                     stdin_pipe=False, stdin_file=None):
            assert stdin_pipe is False and stdin_file is None
            assert stdout is stderr and Path(stdout.name).is_file()
            assert stdout.writable() and not stdout.closed
            self.arguments, self.cwd, self.env = arguments, cwd, env
            self.output = stdout
            self.close_calls = 0
            self.wrote_remainder = False
            state.instances.append(self)
            # A split UTF-8 character exercises the real incremental display.
            stdout.write(state.payload[:1])
            stdout.flush()

        def wait(self, timeout=None):
            assert timeout is not None and 0 < timeout <= .2
            state.waits.append(timeout)
            state.now += timeout
            if not self.wrote_remainder:
                self.output.write(state.payload[1:])
                self.output.flush()
                self.wrote_remainder = True
            if isinstance(state.result, BaseException):
                raise state.result
            return state.result

        def close(self):
            self.close_calls += 1
            assert not self.output.closed
            if state.close_error is not None:
                raise state.close_error
            return True

    state.factory = Process
    monkeypatch.setattr(setup, "time", SimpleNamespace(monotonic=lambda: state.now))
    monkeypatch.setattr(setup, "_RETAINED_PROCESSES", [])
    return state


def test_owned_tool_streams_complete_log_and_closes_family_on_success(owned_process, tmp_path, capsys):
    log = tmp_path / "tool.log"
    executable = tmp_path / "python.exe"
    result = setup._owned_run([executable, "-I", "-B"], cwd=tmp_path, env={"TEST": "public"},
                              log=log, job_process=owned_process.factory)
    process, = owned_process.instances
    assert process.arguments == [str(executable), "-I", "-B"]
    assert process.cwd == str(tmp_path) and process.env == {"TEST": "public"}
    assert result == owned_process.payload.decode("utf-8").strip()
    assert capsys.readouterr().out == owned_process.payload.decode("utf-8")
    assert log.read_bytes() == owned_process.payload
    assert process.close_calls == 1 and process.output.closed
    assert not setup._RETAINED_PROCESSES


@pytest.mark.parametrize("outcome", ["nonzero", "interrupt", "deadline", "log-limit"])
def test_owned_tool_closes_family_on_every_aborted_wait(owned_process, tmp_path, monkeypatch, outcome):
    if outcome == "nonzero":
        owned_process.result, error = 19, RuntimeError
    elif outcome == "interrupt":
        owned_process.result, error = KeyboardInterrupt(), KeyboardInterrupt
    elif outcome == "deadline":
        owned_process.result = subprocess.TimeoutExpired(["selected-python.exe"], .1)
        error = TimeoutError
    else:
        monkeypatch.setattr(setup, "MAX_LOG_BYTES", 8)
        error = ValueError
    log = tmp_path / "tool.log"
    with pytest.raises(error):
        setup._owned_run([tmp_path / "python.exe"], cwd=tmp_path, env={}, log=log,
                         job_process=owned_process.factory, timeout=.1)
    process, = owned_process.instances
    assert process.close_calls == 1 and process.output.closed
    assert log.read_bytes() == owned_process.payload
    assert not setup._RETAINED_PROCESSES


@pytest.mark.parametrize("outcome", ["interrupt", "cleanup-failure"])
def test_owned_preparation_failure_records_outcome_without_opening_installer(
        execution, owned_process, monkeypatch, outcome):
    p = execution.prepared
    if outcome == "interrupt":
        owned_process.result = KeyboardInterrupt()
        error, status = KeyboardInterrupt, "CANCELLED"
    else:
        owned_process.close_error = RuntimeError("Selected family cleanup unconfirmed")
        error, status = RuntimeError, "FAIL"
    # Keep real orchestration and the real stream/ownership helper; replace only
    # the native constructor, with no executable fixture ever launched.
    monkeypatch.setattr(p.module, "_owned_run", setup._owned_run)
    monkeypatch.setattr(p.module, "_job_process", lambda source: owned_process.factory)
    monkeypatch.setattr(p.module, "_RETAINED_PROCESSES", setup._RETAINED_PROCESSES)
    with pytest.raises(error):
        p.module.run_plan(p.module.load_plan(p.kit, p.work))
    process, = owned_process.instances
    assert process.close_calls == 1 and process.output.closed
    assert "installer" not in [step[0] for step in execution.calls]
    receipt = json.loads((p.work / "source-setup-receipt.json").read_bytes())
    assert receipt["status"] == status and receipt["stage"] == "create-tools"
    if outcome == "cleanup-failure":
        assert receipt["process_cleanup"] == "UNCONFIRMED"
        assert setup._RETAINED_PROCESSES == [process]
    else:
        assert "process_cleanup" not in receipt
        assert not setup._RETAINED_PROCESSES


@pytest.mark.parametrize("case", ["wrong-head", "dirty"])
def test_unexpected_checkout_stops_before_build_tools(execution, case):
    p = execution.prepared
    if case == "wrong-head": execution.head = "0" * 40
    else: execution.dirty = " M carr-library/src/carr_library/__init__.py"
    with pytest.raises(ValueError):
        p.module.run_plan(p.module.load_plan(p.kit, p.work))
    assert not {"create-tools", "install-tools", "assemble-local", "installer"} & {step[0] for step in execution.calls}


@pytest.mark.parametrize("name", ["source_setup.py", "source-setup-tools.lock", "windows-python.json"])
def test_fetched_source_must_match_the_reviewed_kit_before_pip(execution, name):
    p = execution.prepared
    execution.source_defect = name
    with pytest.raises(ValueError):
        p.module.run_plan(p.module.load_plan(p.kit, p.work))
    assert not {"create-tools", "install-tools", "assemble-local", "installer"} & {step[0] for step in execution.calls}


@pytest.mark.parametrize("defect", ["commit", "status", "distribution", "schema", "bundle", "manifest", "entrypoint"])
def test_wrong_assembly_receipt_never_opens_installer(execution, defect):
    p = execution.prepared
    execution.defect = defect
    with pytest.raises(ValueError):
        p.module.run_plan(p.module.load_plan(p.kit, p.work))
    assert "installer" not in [step[0] for step in execution.calls]
    receipt = json.loads((p.work / "source-setup-receipt.json").read_bytes())
    assert receipt["status"] == "FAIL" and receipt["stage"] == "admit-assembly"


def test_default_cli_displays_plan_without_network_or_processes(tmp_path, monkeypatch):
    plan = SimpleNamespace()
    shown = []
    monkeypatch.setattr(setup, "load_plan", lambda *a, **k: plan)
    monkeypatch.setattr(setup, "show_plan", shown.append)
    monkeypatch.setattr(setup, "run_plan", lambda *a, **k: pytest.fail("No consent."))
    monkeypatch.setattr(setup, "_download", lambda *a, **k: pytest.fail("No download consent."))
    monkeypatch.setattr(setup, "_run", lambda *a, **k: pytest.fail("No process consent."))
    assert setup.main(["--kit", str(tmp_path / "kit"), "--work", str(tmp_path / "work")]) == 0
    assert shown == [plan]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("answer", ["NO", "", "yes", "Y", "YES please"])
def test_interactive_refusal_never_acquires_or_assembles(tmp_path, monkeypatch, answer):
    plan = SimpleNamespace()
    monkeypatch.setattr(setup, "load_plan", lambda *a, **k: plan)
    monkeypatch.setattr(setup, "show_plan", lambda p: None)
    monkeypatch.setattr("builtins.input", lambda prompt: answer)
    monkeypatch.setattr(setup, "run_plan", lambda *a, **k: pytest.fail("Exact YES is required."))
    monkeypatch.setattr(setup, "_download", lambda *a, **k: pytest.fail("Consent was refused."))
    monkeypatch.setattr(setup, "_run", lambda *a, **k: pytest.fail("Consent was refused."))
    assert setup.main(["--kit", str(tmp_path / "kit"), "--work", str(tmp_path / "work"), "--interactive"]) == 130
    assert not list(tmp_path.iterdir())


def test_exact_interactive_consent_runs_selected_plan_once(tmp_path, monkeypatch):
    plan = SimpleNamespace()
    calls = []
    monkeypatch.setattr(setup, "load_plan", lambda *a, **k: plan)
    monkeypatch.setattr(setup, "show_plan", lambda p: None)
    monkeypatch.setattr("builtins.input", lambda prompt: "YES")
    monkeypatch.setattr(setup, "run_plan", lambda p: calls.append(p))
    assert setup.main(["--kit", str(tmp_path / "kit"), "--work", str(tmp_path / "work"), "--interactive"]) == 0
    assert calls == [plan]


@pytest.mark.parametrize("error", [EOFError, KeyboardInterrupt])
def test_consent_interruption_is_cancellation_without_side_effects(tmp_path, monkeypatch, error):
    monkeypatch.setattr(setup, "load_plan", lambda *a, **k: SimpleNamespace())
    monkeypatch.setattr(setup, "show_plan", lambda p: None)
    def interrupt(prompt):
        raise error()
    monkeypatch.setattr("builtins.input", interrupt)
    monkeypatch.setattr(setup, "run_plan", lambda *a, **k: pytest.fail("Consent was interrupted."))
    assert setup.main(["--kit", str(tmp_path / "kit"), "--work", str(tmp_path / "work"), "--interactive"]) == 130
    assert not list(tmp_path.iterdir())


@pytest.fixture
def exporter(monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "resonance_source_setup_export_tests", ROOT / "packaging/export_source_setup.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    def selected_source(commit, relative):
        assert commit == COMMIT
        if relative == "source_setup.py":
            return b"# Public nonexecuted first-party helper fixture.\n"
        return (ROOT / "packaging" / relative).read_bytes()
    monkeypatch.setattr(module, "source_file", selected_source)
    return module


def test_exported_kit_contains_only_bound_first_party_text(exporter, tmp_path):
    target = tmp_path / "setup.zip"
    receipt = exporter.export(COMMIT, target)
    assert receipt["source_commit"] == COMMIT
    assert receipt["sha256"] == sha(target)
    assert receipt["application_build"] == receipt["installation"] == "NOT_RUN"
    expected = {"StartFromSource.cmd", "source_setup.py", "source-setup-tools.lock",
                "README_UK.txt", "source-setup.json"}
    with ZipFile(target) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == {"Resonance-Source-Setup/" + name for name in expected}
        files = {Path(name).name: archive.read(name) for name in archive.namelist()}
    manifest = json.loads(files["source-setup.json"])
    assert manifest["source_commit"] == COMMIT
    assert set(manifest["files"]) == expected - {"source-setup.json"}
    for name, digest in manifest["files"].items():
        assert hashlib.sha256(files[name]).hexdigest() == digest
    command = files["StartFromSource.cmd"]
    assert b"@@" not in command and COMMIT.encode() in command
    assert b"\n" not in command.replace(b"\r\n", b"")
    assert "YES" in files["README_UK.txt"].decode("utf-8")


def test_export_preserves_an_existing_download(exporter, tmp_path):
    target = tmp_path / "setup.zip"
    target.write_bytes(b"Already downloaded user file")
    with pytest.raises(FileExistsError):
        exporter.export(COMMIT, target)
    assert target.read_bytes() == b"Already downloaded user file"


def test_cmd_consent_precedes_acquisition_and_python_execution():
    command = (ROOT / "packaging/StartFromSource.cmd.in").read_text(encoding="utf-8")
    consent = command.index("if errorlevel 1 goto cancelled")
    for operation in ("curl.exe\" --fail", "tar.exe\" -xzf", "python.exe\" -I"):
        assert command.index(operation) > consent
    refusal = command.split(":cancelled\n", 1)[1].split(":not_owner\n", 1)[0]
    assert "exit /b 130" in refusal
    assert not any(token in refusal.lower() for token in ("curl", "tar.exe", "python.exe", "mkdir"))


if sys.platform == "win32":
    @pytest.mark.parametrize("answer", ["NO", "", "yes", "YES please"])
    def test_native_cmd_refusal_needs_no_runtime_or_kit(tmp_path, answer):
        command = tmp_path / "StartFromSource.cmd"
        raw = (ROOT / "packaging/StartFromSource.cmd.in").read_bytes()
        command.write_bytes(raw.replace(b"@@SOURCE_COMMIT@@", COMMIT.encode()))
        before = {path.name: sha(path) for path in tmp_path.iterdir()}
        result = subprocess.run(
            [os.environ["COMSPEC"], "/d", "/c", str(command)],
            input=(answer + "\r\n").encode("utf-8"), capture_output=True,
            cwd=tmp_path, timeout=30, check=False)
        assert result.returncode == 130, result.stdout.decode("utf-8", errors="replace")
        assert {path.name: sha(path) for path in tmp_path.iterdir()} == before

    def test_native_cmd_yes_in_ci_stops_before_acquisition(tmp_path):
        command = tmp_path / "StartFromSource.cmd"
        command.write_bytes((ROOT / "packaging/StartFromSource.cmd.in").read_bytes())
        local = tmp_path / "local"
        local.mkdir()
        environment = dict(os.environ, CI="true", LOCALAPPDATA=str(local))
        result = subprocess.run(
            [os.environ["COMSPEC"], "/d", "/c", str(command)],
            input=b"YES\r\nx\r\n", capture_output=True, env=environment,
            cwd=tmp_path, timeout=30, check=False)
        assert result.returncode == 1, result.stdout.decode("utf-8", errors="replace")
        assert not list(local.iterdir())
        assert set(p.name for p in tmp_path.iterdir()) == {"local", "StartFromSource.cmd"}

    def test_native_cmd_exact_workdir_command_creates_one_isolated_directory(tmp_path):
        template = (ROOT / "packaging/StartFromSource.cmd.in").read_text(encoding="utf-8")
        lines = [line for line in template.splitlines() if line.startswith("for /f ")]
        assert len(lines) == 1
        command = tmp_path / "new-workdir.cmd"
        command.write_text(
            '@echo off\r\nsetlocal DisableDelayedExpansion\r\nchcp 65001 >nul\r\n'
            'set "PSModulePath="\r\n'
            'set "RESONANCE_SETUP_ROOT="\r\n' + lines[0] + '\r\n'
            'if not defined RESONANCE_SETUP_ROOT exit /b 31\r\n'
            '>"%~dp0workdir.txt" set RESONANCE_SETUP_ROOT\r\nexit /b 0\r\n',
            encoding="utf-8", newline="")
        local = tmp_path / "Локальні дані %UNSET%! & parent"
        local.mkdir()
        environment = dict(os.environ, LOCALAPPDATA=str(local))
        result = subprocess.run([os.environ["COMSPEC"], "/d", "/c", str(command)],
            capture_output=True, cwd=tmp_path, env=environment, timeout=30, check=False)
        assert result.returncode == 0, (result.stdout + result.stderr).decode("utf-8", errors="replace")
        name, value = (tmp_path / "workdir.txt").read_text(encoding="utf-8").strip().split("=", 1)
        assert name == "RESONANCE_SETUP_ROOT"
        created = Path(value)
        assert created.parent == local / "ResonanceSetup"
        assert len(created.name) == 32 and all(c in "0123456789abcdef" for c in created.name)
        assert created.is_dir() and not list(created.iterdir())
        assert list((local / "ResonanceSetup").iterdir()) == [created]
