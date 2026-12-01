"""Exercise the offline bootstrap without creating a real venv or invoking pip."""
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit
import os
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
INSTALLER = ROOT / 'packaging/install_windows.py'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('offline_bootstrap', INSTALLER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    root = tmp_path / 'готова поставка #1'
    root.mkdir()
    wheel = 'wheelhouse/universal_research_library-1.0-py3-none-any.whl'
    dependency = 'wheelhouse/fixture-1.2.3-py3-none-any.whl'
    for name in ('install_windows.py', 'Install.cmd', 'ResearchLibrary.cmd', 'CheckInstallation.cmd', 'README.txt', wheel, dependency):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(('fixture ' + name).encode())
    lock = (f'fixture==1.2.3 --hash=sha256:{digest((root / dependency).read_bytes())}\n'
            f'universal-research-library==1.0 --hash=sha256:{digest((root / wheel).read_bytes())}\n').encode()
    (root / 'install.lock').write_bytes(lock)
    def seal():
        files = {path.relative_to(root).as_posix(): digest(path.read_bytes())
                 for path in root.rglob('*') if path.is_file() and path.name != 'bundle-manifest.json'}
        (root / 'bundle-manifest.json').write_text(json.dumps({'schema': 1, 'files': files}), encoding='utf-8')
        return files
    files = seal()
    local = tmp_path / 'data'
    local.mkdir()
    env = dict(os.environ, LOCALAPPDATA=str(local), PIP_CONFIG_FILE='synthetic-global.ini',
               PIP_EXTRA_INDEX_URL='https://invalid.example/', PYTHONPATH='synthetic')
    monkeypatch.setattr(mod, 'os', SimpleNamespace(**{**vars(os), 'name': 'nt', 'environ': env}))
    monkeypatch.setattr(mod, 'sys', SimpleNamespace(**{**vars(sys), 'version_info': (3, 11)}))
    monkeypatch.setattr(mod, 'platform', SimpleNamespace(architecture=lambda: ('64bit', '')))
    monkeypatch.setattr(mod, '__file__', str(root / 'install_windows.py'))
    calls = []
    monkeypatch.setattr(mod, 'venv', SimpleNamespace(EnvBuilder=lambda **kw: SimpleNamespace(create=lambda dest: None)))
    def invoke(cmd, **kwargs):
        calls.append((list(cmd), kwargs))
        if 'install' in cmd and '-r' in cmd:
            calls[-1] += (Path(cmd[cmd.index('-r')+1]).read_bytes(),)
    monkeypatch.setattr(mod, 'subprocess', SimpleNamespace(run=invoke))
    return SimpleNamespace(mod=mod, root=root, lock=lock, files=files, seal=seal, calls=calls,
                           wheel=wheel, dependency=dependency, invoke=invoke)


def main_install(s):
    assert s.mod.main() == 0
    return next(row for row in s.calls if 'install' in row[0] and '-r' in row[0])


def test_actual_pip_admission_is_local_exact_and_configuration_free(bundle):
    s = bundle
    command, kwargs, plan = main_install(s)
    assert '--no-deps' in command and '--no-index' in command and '--require-hashes' in command
    assert '--find-links' not in command
    assert kwargs['env']['PIP_CONFIG_FILE'] == os.devnull
    assert 'PIP_EXTRA_INDEX_URL' not in kwargs['env'] and 'PYTHONPATH' not in kwargs['env']
    assert Path(command[command.index('-r')+1]).parent.parent == s.root / '.venv'
    lines = plan.decode('ascii').splitlines()
    links = [line.removeprefix('--find-links ') for line in lines if line.startswith('--find-links ')]
    assert len(links) == 2
    assert all(urlsplit(link).scheme == 'file' and not urlsplit(link).netloc for link in links)
    assert {unquote(urlsplit(link).path) for link in links} == {str(s.root / name) for name in (s.wheel, s.dependency)}
    assert plan.endswith(s.lock)
    assert any('check' in call[0] and 'pip' in call[0] for call in s.calls)
    assert (s.root / '.venv/.installation-complete').is_file()
    assert not list((s.root / '.venv').glob('carr-install-*'))


@pytest.mark.parametrize('kind', ['root-lock', 'extra-html', 'missing-wheel', 'linked-wheel', 'directory-wheel'])
def test_change_during_bootstrap_blocks_pip(bundle, monkeypatch, kind):
    s = bundle
    def invoke(cmd, **kwargs):
        s.invoke(cmd, **kwargs)
        if 'ensurepip' not in cmd:
            return
        if kind == 'root-lock':
            (s.root / 'install.lock').write_bytes(b'--find-links https://invalid.example/\n')
        elif kind == 'extra-html':
            (s.root / 'wheelhouse/index.html').write_bytes(b'<a href="https://invalid.example/">foreign</a>')
        elif kind == 'missing-wheel':
            (s.root / s.wheel).unlink()
        elif kind == 'linked-wheel':
            path = s.root / s.wheel
            path.unlink()
            try:
                path.symlink_to(s.root / s.dependency)
            except OSError as exc:
                pytest.skip(f'symlink unavailable: {exc}')
        else:
            path = s.root / s.wheel
            path.unlink()
            path.mkdir()
    monkeypatch.setattr(s.mod.subprocess, 'run', invoke)
    with pytest.raises((ValueError, OSError)):
        s.mod.main()
    assert not any('install' in call[0] and '-r' in call[0] for call in s.calls)
    assert not (s.root / '.venv/.installation-complete').exists()


# The source builder emits exactly one canonical name/version and one admitted
# wheel digest per line. Each independent input attacks a different parser edge.
@pytest.mark.parametrize('kind,line', [
    ('index-url', '--index-url https://invalid.example/'),
    ('extra-index', '--extra-index-url https://invalid.example/'),
    ('find-links', '--find-links https://invalid.example/'),
    ('nested-requirements', '-r foreign.txt'),
    ('constraint', '-c foreign.txt'),
    ('editable', '-e .'),
    ('direct-url', 'fixture @ https://invalid.example/a.whl --hash=sha256:{h}'),
    ('vcs', 'git+https://invalid.example/repo'),
    ('local-reference', 'fixture @ file:///tmp/a.whl --hash=sha256:{h}'),
    ('range', 'fixture>=1.2.3 --hash=sha256:{h}'),
    ('wildcard', 'fixture==1.* --hash=sha256:{h}'),
    ('marker', 'fixture==1.2.3; python_version=="3.11" --hash=sha256:{h}'),
    ('extras', 'fixture[remote]==1.2.3 --hash=sha256:{h}'),
    ('trailing-option', 'fixture==1.2.3 --hash=sha256:{h} --trusted-host invalid.example'),
    ('extra-hash', 'fixture==1.2.3 --hash=sha256:{h} --hash=sha256:{h}'),
    ('wrong-hash-kind', 'fixture==1.2.3 --hash=md5:{h}'),
    ('uppercase-hash', 'fixture==1.2.3 --hash=sha256:{H}'),
    ('short-hash', 'fixture==1.2.3 --hash=sha256:abc'),
    ('missing-hash', 'fixture==1.2.3'),
    ('missing-version', 'fixture== --hash=sha256:{h}'),
    ('uppercase-name', 'Fixture==1.2.3 --hash=sha256:{h}'),
    ('noncanonical-name', 'fixt_ure==1.2.3 --hash=sha256:{h}'),
    ('unicode-name', 'фікстура==1.2.3 --hash=sha256:{h}'),
    ('leading-space', ' fixture==1.2.3 --hash=sha256:{h}'),
    ('tab', 'fixture==1.2.3\t--hash=sha256:{h}'),
    ('carriage-return', 'fixture==1.2.3 --hash=sha256:{h}\r'),
    ('continuation', 'fixture==1.2.3 --hash=sha256:{h}\\'),
    ('comment', 'fixture==1.2.3 --hash=sha256:{h} # unexpected'),
    ('nul', 'fixture==1.2.3 --hash=sha256:{h}\0'),
    ('unknown-digest', 'fixture==1.2.3 --hash=sha256:' + '0'*64),
])
def test_unsigned_resealed_lock_never_authorizes_pip_options(bundle, kind, line):
    s = bundle
    h = s.files[s.dependency]
    bad = line.format(h=h, H=h.upper()).encode() + b'\n' + s.lock.splitlines(keepends=True)[1]
    (s.root / 'install.lock').write_bytes(bad)
    s.seal()
    with pytest.raises(ValueError):
        s.mod.main()
    assert not s.calls and not (s.root / '.venv').exists()


@pytest.mark.parametrize('kind', ['duplicate-name', 'duplicate-digest', 'missing-line', 'empty', 'blank-line', 'no-final-newline', 'unannounced-wheel', 'non-wheel'])
def test_exact_lock_and_wheel_inventory(bundle, kind):
    s = bundle
    lines = s.lock.splitlines(keepends=True)
    raw = s.lock
    if kind == 'duplicate-name':
        raw = lines[0] + lines[1].replace(b'universal-research-library', b'fixture')
    elif kind == 'duplicate-digest':
        raw = lines[0] + lines[1].replace(s.files[s.wheel].encode(), s.files[s.dependency].encode())
    elif kind == 'missing-line':
        raw = lines[0]
    elif kind == 'empty':
        raw = b''
    elif kind == 'blank-line':
        raw += b'\n'
    elif kind == 'no-final-newline':
        raw = raw[:-1]
    elif kind == 'unannounced-wheel':
        (s.root / 'wheelhouse/extra-1-py3-none-any.whl').write_bytes(b'unannounced')
    else:
        (s.root / 'wheelhouse/index.html').write_bytes(b'external source')
    (s.root / 'install.lock').write_bytes(raw)
    s.seal()
    with pytest.raises(ValueError):
        s.mod.main()
    assert not s.calls


@pytest.mark.parametrize('phase', ['install', 'check'])
def test_failed_pip_phase_never_creates_ready_marker(bundle, monkeypatch, phase):
    s = bundle
    def invoke(cmd, **kwargs):
        s.invoke(cmd, **kwargs)
        if phase in cmd and 'pip' in cmd:
            raise subprocess.CalledProcessError(1, cmd)
    monkeypatch.setattr(s.mod.subprocess, 'run', invoke)
    with pytest.raises(subprocess.CalledProcessError):
        s.mod.main()
    assert not (s.root / '.venv/.installation-complete').exists()
    assert not list((s.root / '.venv').glob('carr-install-*'))
