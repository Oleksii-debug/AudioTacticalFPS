"""The installed launcher gate must distinguish command help from root help."""
import importlib.util
from pathlib import Path
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/windows_installer_launchers_smoke.py'
SPEC = importlib.util.spec_from_file_location('installer_command_help', SCRIPT)
smoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)


@pytest.mark.parametrize('command,description', smoke.COMMAND_HELP,
                         ids=['-'.join(row[0]) for row in smoke.COMMAND_HELP])
def test_current_command_parsers_provide_distinctive_help(source_child_env, command, description):
    result = subprocess.run([sys.executable, '-B', '-m', 'carr_library', *command, '--help'],
                            capture_output=True, text=True, encoding='utf-8',
                            env=source_child_env, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert description in ' '.join(result.stdout.split())
    assert 'Resonance — offline libraries, reading and audio' not in result.stdout


@pytest.fixture
def completed_bundle(tmp_path):
    marker = tmp_path / '.venv/.installation-complete'
    marker.parent.mkdir()
    marker.write_bytes(b'original completion marker')
    return tmp_path


def test_gate_rejects_successful_root_help(monkeypatch, completed_bundle):
    result = subprocess.CompletedProcess([], 0,
        'usage: carr_library [-h] [--model-dir MODEL_DIR]\n'
        'Resonance — offline libraries, reading and audio\n', '')
    monkeypatch.setattr(smoke, '_run_launcher', lambda *args, **kwargs: result)
    with pytest.raises(AssertionError, match='books did not reach its command parser'):
        smoke._command_helps(Path('cmd.exe'), completed_bundle)


def test_gate_rejects_command_failure_even_with_help(monkeypatch, completed_bundle):
    result = subprocess.CompletedProcess([], 1, smoke.COMMAND_HELP[0][1], 'original error')
    monkeypatch.setattr(smoke, '_run_launcher', lambda *args, **kwargs: result)
    with pytest.raises(AssertionError, match='exit=1'):
        smoke._command_helps(Path('cmd.exe'), completed_bundle)


def test_gate_detects_changed_completion_marker(monkeypatch, completed_bundle):
    def run(*args, **kwargs):
        (completed_bundle / '.venv/.installation-complete').write_bytes(b'changed')
        return subprocess.CompletedProcess([], 0, smoke.COMMAND_HELP[0][1], '')
    monkeypatch.setattr(smoke, '_run_launcher', run)
    with pytest.raises(AssertionError, match='completion marker'):
        smoke._command_helps(Path('cmd.exe'), completed_bundle)
