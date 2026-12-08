"""RES-14: malformed local verification arguments must never enter diagnostics."""
import sys

import pytest

from carr_library.security import __main__ as cli


PRIVATE = 'PRIVATE-RES14-дані\nsynthetic-path'
UPDATE = ['--repository', 'repository', '--bootstrap', 'root.json',
          '--bootstrap-sha256', 'a' * 64, '--product', 'resonance',
          '--channel', 'stable', '--current-build', '1', '--cache', 'cache',
          '--target', 'release.zip']
PERMISSION = ['permission.json', '--public-key-hex', 'a' * 64,
              '--product', 'resonance', '--subject', 'owner',
              '--policy-version', '1']


def invalid_build(command):
    args = list(UPDATE)
    args[args.index('--current-build') + 1] = PRIVATE
    return [command, *args, *(['--reviewed-sha256', 'b' * 64]
                             if command == 'download-update' else [])]


@pytest.mark.parametrize('args', [
    [PRIVATE],
    ['status', PRIVATE],
    ['status', '--' + PRIVATE],
    ['verify-permission', *PERMISSION, PRIVATE],
    ['verify-permission', *PERMISSION, '--' + PRIVATE],
    ['verify-permission', *PERMISSION, '--device', '--' + PRIVATE],
    invalid_build('check-update'),
    invalid_build('download-update'),
    ['check-update', *UPDATE, PRIVATE],
    ['download-update', *UPDATE, '--reviewed-sha256', 'b' * 64, PRIVATE],
    [],
    ['verify-permission'],
])
def test_parse_failure_is_private(args, capsys, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('Operation entered after invalid argument admission')

    for name in ('TrustController', 'TrustPolicy', 'UpdatePolicy', 'read_bytes',
                 'LocalRepositoryClient', 'verify_envelope'):
        monkeypatch.setattr(cli, name, forbidden)
    monkeypatch.setattr(sys, 'argv', [PRIVATE])
    # The installed-entrypoint lease is a separate boundary; exercise parser directly.
    with pytest.raises(SystemExit) as exc:
        cli.main.__wrapped__(args)
    output = capsys.readouterr()
    assert exc.value.code == 2
    assert output.out == ''
    assert 'usage:' in output.err
    assert 'invalid arguments; use --help' in output.err
    assert 'PRIVATE-RES14' not in output.err
    assert 'synthetic-path' not in output.err


@pytest.mark.parametrize('command', [[], ['status'], ['verify-permission'],
                                     ['check-update'], ['download-update']])
def test_help_keeps_public_usage(command, capsys, monkeypatch):
    monkeypatch.setattr(sys, 'argv', [PRIVATE])
    with pytest.raises(SystemExit) as exc:
        cli.main.__wrapped__([*command, '--help'])
    output = capsys.readouterr()
    assert exc.value.code == 0
    assert output.err == ''
    assert 'usage: python -m carr_library.security' in output.out
    assert '--help' in output.out
    assert 'PRIVATE-RES14' not in output.out


def test_valid_status_still_reaches_controller(capsys, monkeypatch):
    class Controller:
        def status_text(self):
            return 'synthetic status'

    monkeypatch.setattr(cli, 'TrustController', Controller)
    assert cli.main.__wrapped__(['status']) == 0
    output = capsys.readouterr()
    assert output.out == 'synthetic status\n'
    assert output.err == ''
