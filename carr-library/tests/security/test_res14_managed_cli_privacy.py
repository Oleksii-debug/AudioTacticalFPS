"""Confidentiality of the public external maintenance command, without activation."""
import importlib.util
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from carr_library.security import maintenance as entry

SECRET = 'PRIVATE-SYNTHETIC-Ω-12345'
HOST = Path(__file__).resolve().parents[2] / 'packaging/windows_installer/managed_update.py'


@pytest.fixture
def host():
    spec = importlib.util.spec_from_file_location('res14_private_maintenance_host', HOST)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def valid_args():
    pairs = dict(program='p', data='d', recovery='r', repository='repo',
                 bootstrap='b', bootstrap_sha256='h', product='product',
                 channel='stable', current_build='1', cache='c', target='t',
                 anchor_profile='ap', anchor_reference='ar')
    return ['apply'] + [item for key, value in pairs.items()
                        for item in ('--' + key.replace('_', '-'), value)]


@pytest.mark.parametrize('bad', [
    ['--' + SECRET], [SECRET], ['--current-build', SECRET],
    ['--data-migration', SECRET], ['--' + SECRET + '=' + SECRET],
    ['--current-build'],
])
def test_private_arguments_are_never_reflected(bad, capsys, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('Invalid command must not reach maintenance.')
    monkeypatch.setattr(entry, 'run_maintenance', forbidden)
    with pytest.raises(SystemExit) as stopped:
        entry.main(valid_args() + bad, maintenance=object())
    assert stopped.value.code == 2
    output = capsys.readouterr()
    assert SECRET not in output.out + output.err
    assert 'Invalid maintenance arguments.' in output.err


def test_private_invalid_action(capsys):
    with pytest.raises(SystemExit) as stopped:
        entry.argument_parser().parse_args([SECRET] + valid_args()[1:])
    assert stopped.value.code == 2
    assert SECRET not in capsys.readouterr().err


def test_missing_required_args(capsys):
    with pytest.raises(SystemExit) as stopped:
        entry.argument_parser().parse_args(['apply'])
    assert stopped.value.code == 2
    assert 'Invalid maintenance arguments.' in capsys.readouterr().err


def test_success_parser_retains_explicit_fields():
    options = entry.argument_parser().parse_args(valid_args())
    assert options.current_build == 1 and options.action == 'apply'
    assert not hasattr(options, 'data_migration')


def test_help_remains_available(host, capsys):
    assert host._cli(['--help']) == 0
    assert '--anchor-reference' in capsys.readouterr().out
    with pytest.raises(SystemExit) as stopped:
        entry.argument_parser().parse_args(['--help'])
    assert stopped.value.code == 0
    assert '--anchor-reference' in capsys.readouterr().out


@pytest.mark.parametrize('failure', [OSError, PermissionError, ValueError, RuntimeError,
                                    subprocess.CalledProcessError])
def test_top_level_operation_failure_never_renders_exception(host, capsys, monkeypatch, failure):
    error = (failure(1, [SECRET], output=SECRET, stderr=SECRET)
             if failure is subprocess.CalledProcessError else failure(SECRET))
    def fail(argv):
        raise error
    monkeypatch.setattr(host, 'main', fail)
    assert host._cli([]) == 1
    output = capsys.readouterr()
    assert SECRET not in output.out + output.err
    assert 'Maintenance failed.' in output.err


def test_keyboard_interrupt_and_success_keep_exit_status(host, capsys, monkeypatch):
    def stop(argv):
        raise KeyboardInterrupt(SECRET)
    monkeypatch.setattr(host, 'main', stop)
    assert host._cli([]) == 130
    assert SECRET not in capsys.readouterr().err
    monkeypatch.setattr(host, 'main', lambda argv: 0)
    assert host._cli([]) == 0


def test_host_preflight_parser_does_not_render_bad_argument(host, capsys, monkeypatch):
    monkeypatch.setattr(host, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(host, 'sys', SimpleNamespace(flags=SimpleNamespace(isolated=True)))
    def forbidden(*args, **kwargs):
        pytest.fail('Invalid preflight must not bind a host.')
    monkeypatch.setattr(host, '_owner', forbidden)
    with pytest.raises(SystemExit) as stopped:
        host.main(['apply', '--program', '--' + SECRET])
    assert stopped.value.code == 2
    output = capsys.readouterr()
    assert SECRET not in output.out + output.err
    assert 'Invalid maintenance arguments.' in output.err
