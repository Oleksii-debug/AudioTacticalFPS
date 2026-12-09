"""Privacy contracts for the real standalone setup entry, no installation."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'packaging/windows_installer/maintenance.py'
PRIVATE = 'PRIVATE-SYNTHETIC-Україна-資料'
VALID = ['check', '--root', PRIVATE, '--bundle-sha256', 'a' * 64,
         '--setup-sha256', 'b' * 64]


@pytest.fixture
def service():
    spec = importlib.util.spec_from_file_location('res14_actual_standalone_privacy', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('bad', [
    [PRIVATE],
    VALID + [PRIVATE],
    VALID + ['--' + PRIVATE],
    VALID + ['--lease-owner', PRIVATE, '1'],
    ['check', '--root', PRIVATE],
    ['install', *VALID[1:]],
    ['upgrade', *VALID[1:]],
])
def test_parser_failure_is_private(service, capsys, monkeypatch, bad):
    def forbidden(*args, **kwargs):
        pytest.fail('Invalid input must not reach an operation.')
    for name in ('check', 'install', 'upgrade', 'preflight', 'uninstall', 'upgrade_check'):
        monkeypatch.setattr(service, name, forbidden)
    with pytest.raises(SystemExit) as exc:
        service._cli(bad)
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ''
    assert captured.err == 'Invalid setup arguments. Use --help for the supported options.\n'
    assert PRIVATE not in captured.err


@pytest.mark.parametrize('factory,public', [
    (lambda: ValueError(PRIVATE), 'Setup input or integrity check failed.'),
    (lambda: RuntimeError(PRIVATE), 'Setup operation failed.'),
    (lambda: TimeoutError(PRIVATE), 'Operation timed out.'),
    (lambda: PermissionError(PRIVATE), 'Access denied.'),
    (lambda: FileExistsError(PRIVATE), 'Destination already exists.'),
    (lambda: FileNotFoundError(PRIVATE), 'Required file not found.'),
    (lambda: OSError(PRIVATE), 'File or system operation failed.'),
    (lambda: subprocess.CalledProcessError(1, [PRIVATE], output=PRIVATE, stderr=PRIVATE),
     'Setup subprocess failed.'),
    (lambda: subprocess.TimeoutExpired([PRIVATE], 1, output=PRIVATE, stderr=PRIVATE),
     'Operation timed out.'),
    (lambda: ValueError('Choose a new local program folder.', PRIVATE),
     'Setup input or integrity check failed.'),
])
def test_operation_failure_uses_only_fixed_diagnostics(service, monkeypatch, capsys, factory, public):
    error = factory()
    error.add_note(PRIVATE)
    def fail(*args, **kwargs):
        raise error
    monkeypatch.setattr(service, 'check', fail)
    assert service._cli(VALID) == 1
    captured = capsys.readouterr()
    assert captured.out == ''
    assert captured.err == 'Resonance setup: ' + public + '\n'
    assert PRIVATE not in captured.err


@pytest.mark.parametrize('kind', [ValueError, RuntimeError])
def test_exact_public_recovery_advice_remains_available(service, monkeypatch, capsys, kind):
    expected = 'Choose a new local program folder.'
    def fail(*args, **kwargs):
        error = kind(expected)
        error.add_note(PRIVATE)
        raise error
    monkeypatch.setattr(service, 'check', fail)
    assert service._cli(VALID) == 1
    captured = capsys.readouterr()
    assert captured.out == ''
    assert captured.err == 'Resonance setup: ' + expected + '\n'


def test_interrupt_keeps_controlled_exit(service, monkeypatch, capsys):
    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt(PRIVATE)
    monkeypatch.setattr(service, 'check', interrupt)
    assert service._cli(VALID) == 130
    captured = capsys.readouterr()
    assert captured.out == ''
    assert captured.err == 'Resonance setup: Operation interrupted.\n'


def test_success_keeps_receipt_and_typed_arguments(service, monkeypatch, capsys):
    def check(root, bundle, setup, *, owner):
        assert root == Path(PRIVATE)
        assert bundle == 'a' * 64 and setup == 'b' * 64
        assert owner == [7, 9]
        return {'status': 'PASS', 'operation': 'check'}
    monkeypatch.setattr(service, 'check', check)
    assert service._cli(VALID + ['--lease-owner', '7', '9']) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {'status': 'PASS', 'operation': 'check'}
    assert captured.err == ''


def test_help_retains_public_usage(service, capsys):
    with pytest.raises(SystemExit) as exc:
        service._cli(['--help'])
    assert exc.value.code == 0
    captured = capsys.readouterr()
    assert 'resonance-setup' in captured.out
    assert '--upgrade-proof' in captured.out
    assert captured.err == ''


def test_real_standalone_entry_does_not_echo_private_invalid_operation():
    result = subprocess.run([sys.executable, '-I', '-B', str(SCRIPT), PRIVATE],
                            capture_output=True, timeout=60)
    assert result.returncode == 2
    assert result.stdout == b''
    assert result.stderr.strip() == b'Invalid setup arguments. Use --help for the supported options.'
