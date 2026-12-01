"""Synthetic regression evidence: never load an unverified staged checkpoint."""
from pathlib import Path
import os
import subprocess
import sys

import pytest
import run_local_diarization as runner
from test_run_local_diarization import fixture, run, annotation


@pytest.mark.parametrize('name', sorted(runner.ASSETS))
@pytest.mark.parametrize('mutation', ['changed', 'deleted'])
def test_stage_checked_before_model_loader(fixture, monkeypatch, name, mutation):
    original = runner.verify_pack
    calls = []
    def stage_then_damage(*args, **kwargs):
        result = original(*args, **kwargs)
        snapshot = kwargs.get('snapshot')
        if snapshot is not None:
            path = snapshot / name
            if mutation == 'changed':
                path.write_bytes(b'changed staged asset')
            else:
                path.unlink()
        return result
    def infer(*args):
        calls.append(True)
        return annotation([(0, 1, 'A')]), {'synthetic': True}
    monkeypatch.setattr(runner, 'verify_pack', stage_then_damage)
    monkeypatch.setattr(runner, '_infer', infer)
    with pytest.raises((ValueError, FileNotFoundError)):
        run(fixture, trust_reviewed_checkpoints=True)
    assert not calls, 'Unverified staged assets reached the model loader'
    assert not fixture.output.exists()


@pytest.mark.parametrize('extra', ['unexpected.bin', 'embedding/alternate.bin', 'extra-dir/file'])
@pytest.mark.parametrize('phase', ['before', 'after'])
def test_private_snapshot_exact_inventory(fixture, monkeypatch, extra, phase):
    original = runner.verify_pack
    calls = []
    def add(snapshot):
        p = snapshot / extra
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b'unreviewed')
    def stage(*args, **kwargs):
        result = original(*args, **kwargs)
        if phase == 'before' and kwargs.get('snapshot') is not None:
            add(kwargs['snapshot'])
        return result
    def infer(config, *args):
        calls.append(True)
        if phase == 'after':
            add(Path(config['pipeline']['params']['embedding']['checkpoint']))
        return annotation([(0, 1, 'A')]), {'synthetic': True}
    monkeypatch.setattr(runner, 'verify_pack', stage)
    monkeypatch.setattr(runner, '_infer', infer)
    with pytest.raises(ValueError):
        run(fixture, trust_reviewed_checkpoints=True)
    assert bool(calls) == (phase == 'after')
    assert not fixture.output.exists()


@pytest.mark.parametrize('mutation', ['content', 'truncate', 'delete'])
def test_verified_rttm_staging_is_checked_before_publication(fixture, monkeypatch, mutation):
    monkeypatch.setattr(runner, '_infer', lambda *args: (annotation([(0, 1, 'A')]), {'synthetic': True}))
    original = runner.rttm_observation
    def verify_then_damage(media, staged, **kwargs):
        result = original(media, staged, **kwargs)
        if mutation == 'content':
            staged.write_bytes(staged.read_bytes().replace(b' A ', b' B '))
        elif mutation == 'truncate':
            staged.write_bytes(b'')
        else:
            staged.unlink()
        return result
    monkeypatch.setattr(runner, 'rttm_observation', verify_then_damage)
    with pytest.raises((ValueError, FileNotFoundError)):
        run(fixture, trust_reviewed_checkpoints=True)
    assert not fixture.output.exists(), 'A damaged staged RTTM was made public'


@pytest.mark.parametrize('event', ['socket.gethostbyname', 'socket.gethostbyaddr',
    'socket.getnameinfo', 'socket.sendmsg', 'os.exec', 'os.spawn', 'os.fork',
    'os.forkpty', 'os.startfile', 'os.startfile/2'])
def test_additional_audit_routes_deny(event):
    with pytest.raises(PermissionError):
        runner._deny_egress(event, ())


@pytest.mark.parametrize('expression', ["socket.gethostbyname('localhost')",
    "socket.gethostbyname_ex('localhost')", "socket.gethostbyaddr('127.0.0.1')",
    "socket.getnameinfo(('127.0.0.1', 0), socket.NI_NUMERICHOST | socket.NI_NUMERICSERV)"])
def test_live_local_name_lookup_denied(expression):
    # Only loopback/local-name arguments; no external DNS query is needed.
    source = ('import socket, sys\nfrom run_local_diarization import _deny_egress\n'
              'sys.addaudithook(_deny_egress)\ntry:\n    ' + expression +
              '\nexcept PermissionError:\n    sys.exit(0)\nsys.exit(1)\n')
    script_dir = Path(runner.__file__).resolve().parent
    src_dir = script_dir.parents[2] / 'src'
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (script_dir, src_dir))))
    result = subprocess.run([sys.executable, '-B', '-c', source], capture_output=True, timeout=10, env=env)
    assert result.returncode == 0, result.stderr.decode(errors='replace')


def test_system_temp_root_is_canonicalized_before_creation(fixture, monkeypatch, tmp_path):
    root = tmp_path / 'system-temp'
    (root / 'nested').mkdir(parents=True)
    alias = root / 'nested' / '..'
    assert alias != root.resolve(strict=True)
    monkeypatch.setattr(runner, 'gettempdir', lambda: str(alias), raising=False)
    real_temp = runner.TemporaryDirectory
    created = []

    def allocate(*args, **kwargs):
        if kwargs.get('prefix') == 'res07-diarization-':
            assert kwargs.get('dir') == root.resolve(strict=True)
            created.append(True)
        return real_temp(*args, **kwargs)

    monkeypatch.setattr(runner, 'TemporaryDirectory', allocate)
    monkeypatch.setattr(runner, '_infer', lambda *args: (annotation([(0, 1, 'A')]), {'synthetic': True}))
    run(fixture, trust_reviewed_checkpoints=True)
    assert created and fixture.output.is_file()
    assert list(root.iterdir()) == [root / 'nested']


@pytest.mark.parametrize('which', ['pack', 'output'])
def test_external_path_alias_remains_rejected(fixture, monkeypatch, which):
    root = fixture.pack.parent
    (root / 'alias-parent').mkdir()
    alias = root / 'alias-parent' / '..'
    setattr(fixture, which, alias / getattr(fixture, which).name)
    monkeypatch.setattr(runner, '_infer', lambda *args: pytest.fail('aliased input reached inference'))
    with pytest.raises(ValueError, match='independent ordinary local path'):
        run(fixture, trust_reviewed_checkpoints=True)
