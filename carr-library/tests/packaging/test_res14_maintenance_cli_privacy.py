"""Source-only synthetic coverage of the setup helper's CLI diagnostic boundary."""
import importlib.util
from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    'res14_maintenance_cli_privacy', ROOT / 'packaging/windows_installer/maintenance.py')
service = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(service)
SECRET = r'C:\Users\Synthetic\Private\voice.wav'


class Hostile(RuntimeError):
    def __str__(self):
        raise AssertionError('Exception text must not be evaluated')


@pytest.mark.parametrize('error, message', [
    (ValueError(SECRET), 'Setup input or integrity check failed.'),
    (PermissionError(13, 'denied', SECRET), 'Access denied.'),
    (FileExistsError(17, 'exists', SECRET), 'Destination already exists.'),
    (FileNotFoundError(2, 'missing', SECRET), 'Required file not found.'),
    (OSError(5, 'failed', SECRET), 'File or system operation failed.'),
    (TimeoutError(SECRET), 'Operation timed out.'),
    (subprocess.TimeoutExpired([SECRET], 1, stderr=SECRET), 'Operation timed out.'),
    (subprocess.CalledProcessError(1, [SECRET], stderr=SECRET), 'Setup subprocess failed.'),
    (RuntimeError(SECRET), 'Setup operation failed.'),
    (KeyError(SECRET), 'Setup operation failed.'),
    (Hostile(SECRET), 'Setup operation failed.'),
])
def test_operation_failure_emits_only_fixed_diagnostic(monkeypatch, capsys, error, message):
    error.add_note(SECRET)

    def fail():
        raise error

    monkeypatch.setattr(service, 'main', fail)
    assert service._cli() == 1
    captured = capsys.readouterr()
    assert captured.out == ''
    assert captured.err == 'Resonance setup: ' + message + '\n'


def test_success_keeps_stdout_and_exit_code(monkeypatch, capsys):
    def succeed():
        print('{"status":"PASS"}')
        return 0

    monkeypatch.setattr(service, 'main', succeed)
    assert service._cli() == 0
    captured = capsys.readouterr()
    assert captured.out == '{"status":"PASS"}\n'
    assert captured.err == ''


@pytest.mark.parametrize('error', [SystemExit(2), KeyboardInterrupt()])
def test_control_flow_is_not_swallowed(monkeypatch, capsys, error):
    def stop():
        raise error

    monkeypatch.setattr(service, 'main', stop)
    with pytest.raises(type(error)) as raised:
        service._cli()
    assert raised.value is error
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ('', '')
