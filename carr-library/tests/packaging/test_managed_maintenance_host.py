"""Read-only host-path and byte binding for the external maintenance command."""
from hashlib import sha256
import importlib.util
import os
from pathlib import Path
import shutil
from types import SimpleNamespace
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def host():
    spec = importlib.util.spec_from_file_location('actual_managed_host_entry',
                ROOT / 'packaging/windows_installer/managed_update.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('operation', ['existing', 'new-recovery'])
def test_parent_alias_is_refused_before_host_loading(host, tmp_path, operation):
    source = tmp_path / 'actual-host'
    source.mkdir()
    nested = source / 'child'
    nested.mkdir()
    selected = nested / '..' / ('new-recovery' if operation == 'new-recovery' else '.')
    with pytest.raises(RuntimeError, match='parent aliases'):
        host._owner(selected, allow_absent=operation == 'new-recovery')
    assert not (source / 'new-recovery').exists()


def test_only_absent_recovery_leaf_is_allowed_and_existing_identities_are_resolved(host, tmp_path):
    existing = tmp_path / 'Existing Ω'
    existing.mkdir()
    before = existing.lstat()
    selected = host._owner(existing)
    assert selected == existing.resolve()
    assert (selected.stat().st_dev, selected.stat().st_ino) == (before.st_dev, before.st_ino)
    future = existing / 'new-recovery'
    assert host._owner(future, allow_absent=True) == future
    assert not future.exists()
    with pytest.raises(RuntimeError, match='existing program'):
        host._owner(future)


@pytest.mark.parametrize('relation', ['host-inside-owner', 'owner-inside-host', 'equal'])
def test_both_host_containment_directions_are_refused(host, tmp_path, relation):
    outer = tmp_path / 'actual-tree'
    inner = outer / 'child'
    inner.mkdir(parents=True)
    if relation == 'host-inside-owner':
        selected, owner = inner, outer
    elif relation == 'owner-inside-host':
        selected, owner = outer, inner
    else:
        selected = owner = outer
    with pytest.raises(RuntimeError, match='disjoint'):
        host._outside(selected, (owner,))


@pytest.mark.parametrize('interruption', [OSError, KeyboardInterrupt, SystemExit])
def test_fdopen_transfer_failure_closes_the_actual_descriptor(host, tmp_path, monkeypatch, interruption):
    path = tmp_path / 'actual-reviewed-file.py'
    path.write_bytes(b'pass\n')
    actual_open, opened = os.open, []
    def record(*args, **kwargs):
        fd = actual_open(*args, **kwargs)
        opened.append(fd)
        return fd
    def interrupted(*args, **kwargs):
        raise interruption('Transfer of the real owned descriptor failed.')
    with monkeypatch.context() as patch:
        patch.setattr(host.os, 'open', record)
        patch.setattr(host.os, 'fdopen', interrupted)
        with pytest.raises(interruption, match='descriptor'):
            host._file(path)
    assert len(opened) == 1
    with pytest.raises(OSError):
        os.fstat(opened[0])
    assert path.read_bytes() == b'pass\n'


def test_hardlinked_host_file_is_not_accepted_as_an_independent_helper(host, tmp_path):
    original = tmp_path / 'original.py'
    linked = tmp_path / 'linked.py'
    original.write_bytes(b'pass\n')
    os.link(original, linked)
    with pytest.raises(RuntimeError, match='ordinary files'):
        host._file(linked)
    assert original.read_bytes() == linked.read_bytes() == b'pass\n'


@pytest.fixture
def inert_host(host, tmp_path, monkeypatch):
    """Real inert files exercise the binder; no fake package is imported."""
    project = tmp_path / 'reviewed-external-host'
    here = project / 'packaging/windows_installer'
    source = project / 'src/carr_library'
    installed = tmp_path / 'external-environment/carr_library'
    source.mkdir(parents=True)
    here.mkdir(parents=True)
    for name, raw in {
        '__init__.py': b'"""Inert package identity fixture."""\n',
        'installation_lease.py': b'pass # inert lease source\n',
        'managed_installation.py': b'pass # inert protocol source\n',
        'audio/windows_job.py': b'pass # inert job source\n',
        'audio/cleanup.py': b'pass # inert cleanup source\n',
        'audio/capture_types.py': b'pass # inert types source\n',
        'notice.txt': b'Reviewed notice fixture.\n',
    }.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    (here / 'maintenance.py').write_bytes(b'pass # inert current helper\n')
    (here / 'managed_update.py').write_bytes(b'pass # inert wrapper identity\n')
    (project / 'packaging/install_windows.py').write_bytes(b'pass # inert verifier\n')
    shutil.copytree(source, installed)
    owners = tuple(tmp_path / name for name in ('program', 'research', 'recovery'))
    for path in owners:
        path.mkdir()
    monkeypatch.setattr(host, 'HERE', here)
    monkeypatch.setattr(host, 'PROJECT', project)
    monkeypatch.setattr(host, '__file__', str(here / 'managed_update.py'))
    # The file itself remains the actual interpreter; resolve a POSIX launcher
    # alias so this portable binder test does not stand in for Windows execution.
    monkeypatch.setattr(host.sys, 'executable', str(Path(sys.executable).resolve()))
    monkeypatch.setattr(host.importlib.util, 'find_spec', lambda name:
        SimpleNamespace(origin=str(installed / '__init__.py'),
                        submodule_search_locations=[str(installed)]))
    return host, source, installed, here, owners


def test_host_requires_complete_installed_package_equality_before_loading_helpers(inert_host):
    host, source, installed, here, owners = inert_host
    selected, helpers, before = host._host(owners)
    assert selected == installed.resolve()
    assert before['package'] == host._inventory(source) == host._inventory(installed)
    assert set(helpers) == {'maintenance.py', 'installation_lease.py', 'bundle_verifier.py',
                           'managed_installation.py', 'windows_job.py', 'cleanup.py', 'capture_types.py'}
    (installed / 'notice.txt').write_bytes(b'Replaced notice.\n')
    with pytest.raises(RuntimeError, match='differs'):
        host._host(owners)


@pytest.mark.parametrize('change', ['extra', 'missing', 'override'])
def test_extra_missing_and_adjacent_override_files_cannot_change_host_authority(inert_host, change):
    host, source, installed, here, owners = inert_host
    if change == 'extra':
        (installed / 'foreign.py').write_bytes(b'pass\n')
    elif change == 'missing':
        (installed / 'notice.txt').unlink()
    else:
        (here / 'installation_lease.py').write_bytes((source / 'installation_lease.py').read_bytes())
    with pytest.raises(RuntimeError, match='differs|override'):
        host._host(owners)
