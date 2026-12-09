"""Exercise the shipped CMD's arguments with a disposable installed probe.

These native Windows tests run the actual launcher through cmd.exe. The small
stdlib-only package records arguments instead of opening the GUI or accessing
user data. Installed application/command acceptance has a separate smoke gate.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import venv

import pytest


ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "packaging" / "ResearchLibrary.cmd"
COMMANDS = (
    "books", "backup-repository", "sync", "operations", "transcription",
    "translation", "assistant", "import-large", "import-text",
)
PREFIX = "CARR_LAUNCH_PROBE "
PROBE = """import json, os, sys
print('CARR_LAUNCH_PROBE ' + json.dumps({
    'arguments': sys.argv[1:],
    'isolated': bool(sys.flags.isolated),
    'dont_write_bytecode': sys.dont_write_bytecode,
    'utf8': bool(sys.flags.utf8_mode),
    'program': os.environ.get('CARR_PROGRAM_DIR'),
    'offline': {key: os.environ.get(key) for key in (
        'HF_HUB_OFFLINE', 'TRANSFORMERS_OFFLINE', 'DO_NOT_TRACK',
        'ORT_DISABLE_TELEMETRY', 'HF_HUB_DISABLE_TELEMETRY')},
}, ensure_ascii=True), flush=True)
raise SystemExit(int(os.environ.get('CARR_LAUNCH_PROBE_EXIT', '0')))
"""


@pytest.fixture
def native_launcher(tmp_path):
    if sys.platform != "win32":
        pytest.skip("The shipped CMD must be executed by native Windows cmd.exe.")
    # Spaces, Unicode and literal exclamation marks exercise actual CMD quoting,
    # including a parent CMD that has delayed expansion enabled.
    bundle = tmp_path / "Program ! & (Україна) with spaces"
    environment = bundle / ".venv"
    venv.EnvBuilder(with_pip=False, clear=False, symlinks=False).create(environment)
    package = environment / "Lib" / "site-packages" / "carr_library"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "__main__.py").write_text(PROBE, encoding="utf-8")
    marker = environment / ".installation-complete"
    marker.touch(exist_ok=False)
    (bundle / LAUNCHER.name).write_bytes(LAUNCHER.read_bytes())
    cmd = Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe"
    assert cmd.is_file()
    return bundle, marker, cmd


def _model(bundle):
    path = bundle / "models" / "minilm-manifest.json"
    path.parent.mkdir()
    path.write_text('{"synthetic_launcher_fixture":true}\n', encoding="utf-8")


def _invoke(native_launcher, arguments=(), *, code=0, delayed=False):
    bundle, _, cmd = native_launcher
    process_environment = dict(os.environ, CARR_LAUNCH_PROBE_EXIT=str(code))
    result = subprocess.run(
        [str(cmd), "/d", "/v:on" if delayed else "/v:off", "/c",
         ".\\" + LAUNCHER.name, *arguments],
        cwd=bundle, env=process_environment, input="\n", capture_output=True,
        text=True, encoding="utf-8", errors="replace", timeout=30,
    )
    records = [json.loads(line[len(PREFIX):]) for line in result.stdout.splitlines()
               if line.startswith(PREFIX)]
    return result, records


def _record(result, records, native_launcher, expected, *, code=0):
    assert result.returncode == code, result.stdout + result.stderr
    assert len(records) == 1, result.stdout + result.stderr
    record, = records
    assert record["arguments"] == list(expected)
    assert record["isolated"] and record["dont_write_bytecode"] and record["utf8"]
    assert Path(record["program"]) == native_launcher[0]
    assert set(record["offline"].values()) == {"1"}
    assert native_launcher[1].is_file()
    assert not list(native_launcher[0].rglob("*.pyc"))


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("bundled_model", [False, True])
def test_each_command_keeps_its_first_token(native_launcher, command, bundled_model):
    if bundled_model:
        _model(native_launcher[0])
    arguments = [command, "--help"]
    result, records = _invoke(native_launcher, arguments)
    _record(result, records, native_launcher, arguments)


@pytest.mark.parametrize("arguments", [
    [],
    ["--self-test"],
    ["--help"],
    ["--version"],
    ["--ui-language", "uk"],
    ["--search", "books", "--workspace", "synthetic-workspace"],
    ["--model-dir", "Chosen ! model", "--model-manifest", "chosen manifest.json"],
    ["--unknown-root-option"],
])
@pytest.mark.parametrize("bundled_model", [False, True])
def test_root_options_keep_model_defaults_and_exact_user_arguments(
        native_launcher, arguments, bundled_model):
    bundle, _, _ = native_launcher
    expected = list(arguments)
    if bundled_model:
        _model(bundle)
        expected = ["--model-dir", str(bundle / "models" / "minilm"),
                    "--model-manifest", str(bundle / "models" / "minilm-manifest.json"),
                    *expected]
    result, records = _invoke(native_launcher, arguments)
    _record(result, records, native_launcher, expected)


@pytest.mark.parametrize("delayed", [False, True])
def test_command_payload_is_not_rewritten(native_launcher, delayed):
    _model(native_launcher[0])
    arguments = ["assistant", "schedule", "--data-dir", "Приватні дані ! & (з пробілами)",
                 "--prompt", "Keep --model-dir and --model-manifest as literal text!",
                 "--", "--model-dir", "payload-only"]
    result, records = _invoke(native_launcher, arguments, delayed=delayed)
    _record(result, records, native_launcher, arguments)


def test_unknown_positional_command_reaches_python_unchanged(native_launcher):
    _model(native_launcher[0])
    arguments = ["unknown-command", "--help"]
    result, records = _invoke(native_launcher, arguments)
    _record(result, records, native_launcher, arguments)


@pytest.mark.parametrize("arguments", [["books", "--help"], ["--self-test"]])
def test_child_error_keeps_existing_failure_exit_and_message(native_launcher, arguments):
    _model(native_launcher[0])
    result, records = _invoke(native_launcher, arguments, code=17)
    assert result.returncode == 1
    assert len(records) == 1
    assert "The application could not start. The error is shown above." in result.stdout
    assert native_launcher[1].is_file()


def test_command_cannot_bypass_incomplete_install_guard(native_launcher):
    _model(native_launcher[0])
    native_launcher[1].unlink()
    result, records = _invoke(native_launcher, ["books", "--help"])
    assert result.returncode == 1
    assert "Installation is incomplete." in result.stdout
    assert not records
    assert not native_launcher[1].exists()
