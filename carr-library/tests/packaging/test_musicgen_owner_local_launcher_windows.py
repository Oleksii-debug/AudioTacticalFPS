"""Actual Windows CMD route to an owner-local bundle; setup is explicitly inert.

The original source-built application and neural worker are not executed here.
These four contracts use a disposable real venv and the original owned CMD
runner. The native MusicGen workflow requires the same suite before weights.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import venv

import pytest

from carr_library.audio import capture_process as process, windows_job


ROOT = Path(__file__).resolve().parents[2]
NAME = "SetupMusicGenOnThisPC.cmd"
PROBE_BLOB = "0ba2ab49c2f5fbd1d5300bc56b7b13dfc7a5d0a9"
pytestmark = pytest.mark.skipif(os.name != "nt", reason="Actual Windows CMD and JobProcess route")


def probe():
    path = ROOT / "scripts/windows_installer_launchers_smoke.py"
    raw = path.read_bytes()
    assert hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() == PROBE_BLOB
    spec = importlib.util.spec_from_file_location("musicgen_original_cmd_runner", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert path.read_bytes() == raw
    return module


def snapshot(root):
    return {p.relative_to(root).as_posix(): None if p.is_dir() else hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*")}


def run_case(tmp_path, monkeypatch, *, exit_code=0, marker=True, legacy_only=False):
    assert os.name == "nt"
    cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
    assert cmd.is_file()
    parent = tmp_path / "Chosen owner output Україна"
    companion = parent / "MusicGen-CPU"
    tools = companion / "tools"
    tools.mkdir(parents=True)
    application = parent / ("Universal-Research-Library" if legacy_only else "bundle")
    environment = application / ".venv"
    # Stdlib creates a real Windows interpreter without pip or network.
    venv.EnvBuilder(with_pip=False, symlinks=False).create(environment)
    assert (environment / "Scripts/python.exe").is_file()
    if marker:
        (environment / ".installation-complete").write_bytes(b"Explicit inert fixture marker only.\n")
    launcher = companion / NAME
    original_launcher = (ROOT / "packaging" / NAME).read_bytes()
    launcher.write_bytes(original_launcher)
    original_legacy = (ROOT / "packaging/SetupMusicGenModels.cmd").read_bytes()
    (companion / "SetupMusicGenModels.cmd").write_bytes(original_legacy)
    helper = tools / "setup_musicgen_models.py"
    helper.write_text(
        "import json, sys\n"
        "from pathlib import Path\n"
        "print(json.dumps({'scope': 'EXPLICIT_INERT_SETUP_STUB', "
        "'python': str(Path(sys.executable).resolve()), 'prefix': str(Path(sys.prefix).resolve()), "
        "'base_prefix': str(Path(sys.base_prefix).resolve()), "
        "'helper': str(Path(__file__).resolve()), 'argv': sys.argv[1:], "
        "'isolated': sys.flags.isolated, 'dont_write_bytecode': sys.dont_write_bytecode, "
        "'utf8_mode': sys.flags.utf8_mode}, ensure_ascii=True), flush=True)\n"
        f"raise SystemExit({exit_code})\n", encoding="utf-8")
    before = snapshot(tmp_path)
    runner = probe()
    actual_start, actual_stop = process.start_owned_process, process.stop_owned_process
    streams, children, settled = [], [], []

    def observed_start(command, **options):
        assert command == [str(cmd), "/d", "/c", ".\\" + NAME]
        assert options["cwd"] == companion
        incoming = options["stdin_file"]
        assert incoming.readable() and not incoming.writable()
        assert not options.get("stdin_pipe", False)
        assert Path(incoming.name).read_bytes() == b"\n\n"
        streams.extend((incoming, options["stdout"], options["stderr"]))
        child = actual_start(command, **options)
        children.append(child)
        return child

    def observed_stop(child):
        assert streams and all(not item.closed for item in streams)
        result = actual_stop(child)
        assert result is True and child._carr_family_quiescent is True
        settled.append(result)
        assert all(not item.closed for item in streams)
        return result

    monkeypatch.setattr(process, "start_owned_process", observed_start)
    monkeypatch.setattr(process, "stop_owned_process", observed_stop)
    try:
        code, output = runner._run_model_decline(cmd, companion, NAME, "\n\n", dict(os.environ), tmp_path)
        records = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
        if marker and not legacy_only:
            assert code == exit_code and len(records) == 1
            row, = records
            assert row["scope"] == "EXPLICIT_INERT_SETUP_STUB"
            assert Path(row["python"]).resolve() == (environment / "Scripts/python.exe").resolve()
            assert Path(row["prefix"]).resolve() == environment.resolve()
            assert Path(row["base_prefix"]).resolve() == Path(sys.base_prefix).resolve()
            assert Path(row["helper"]).resolve() == helper.resolve()
            assert row["argv"][0] == "--companion" and row["argv"][2:] == ["--interactive"]
            assert Path(row["argv"][1]).resolve() == companion.resolve()
            assert (row["isolated"], row["dont_write_bytecode"], row["utf8_mode"]) == (1, True, 1)
        else:
            assert code == 1 and records == []
            expected = "Place MusicGen-CPU next to the installed bundle" if legacy_only else "Finish SetupOnThisPC"
            assert expected in output
        assert len(children) == 1 and type(children[0]) is windows_job.JobProcess
        assert children[0].pid > 0 and children[0].poll() == code
        assert children[0]._carr_family_quiescent is True and settled == [True]
        assert all(item.closed for item in streams)
        assert launcher.read_bytes() == original_launcher
        assert (companion / "SetupMusicGenModels.cmd").read_bytes() == original_legacy
        assert snapshot(tmp_path) == before
    finally:
        for child in children:
            actual_stop(child)


@pytest.mark.parametrize("exit_code", [0, 7], ids=["completed-setup", "original-setup-failure"])
def test_actual_owner_local_cmd_selects_completed_bundle_and_preserves_exit(tmp_path, monkeypatch, exit_code):
    run_case(tmp_path, monkeypatch, exit_code=exit_code)


def test_actual_owner_local_cmd_refuses_uncompleted_bundle_before_setup(tmp_path, monkeypatch):
    run_case(tmp_path, monkeypatch, marker=False)


def test_actual_owner_local_cmd_does_not_substitute_original_input_or_legacy_venv(tmp_path, monkeypatch):
    run_case(tmp_path, monkeypatch, legacy_only=True)
