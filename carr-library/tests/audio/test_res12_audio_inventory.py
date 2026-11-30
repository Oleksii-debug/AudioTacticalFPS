"""Exercise the existing audio backup inventory with real local filesystem I/O."""
from pathlib import Path
import errno
import json
import os

import pytest
from carr_library.audio import backup, jobs


@pytest.fixture
def project_tree(tmp_path, monkeypatch):
    project = tmp_path / 'project.json'; project.write_text('{}')
    root = tmp_path / 'audio'; root.mkdir()
    cache = root / 'cache'; cache.mkdir()
    (cache / ('a' * 64 + '.wav')).write_bytes(b'cache')
    render = root / 'renders' / ('b' * 64); render.mkdir(parents=True)
    (render / 'master.wav').write_bytes(b'render')
    (root / 'private-key.json').write_text('{}')
    monkeypatch.setattr(backup, 'input_assets', lambda *a, **kw: {})
    return project, root


def test_inventory_does_not_ignore_directory_scan_error(project_tree, monkeypatch):
    project, root = project_tree
    original = os.scandir
    def scan(path):
        if Path(path) == root / 'cache':
            raise PermissionError(errno.EACCES, 'injected inaccessible cache')
        return original(path)
    monkeypatch.setattr(os, 'scandir', scan)
    with pytest.raises(PermissionError):
        backup._inventory(project, root, include_cache=True, include_audio=True)


def test_inventory_checks_budget_before_reading_excess_member(project_tree, monkeypatch):
    project, root = project_tree
    original = backup._safe
    touched = []
    def observe(path, **kw):
        if path.suffix == '.wav': touched.append(path)
        return original(path, **kw)
    monkeypatch.setattr(backup, '_safe', observe)
    with pytest.raises(ValueError, match='file budget'):
        backup._inventory(project, root, include_cache=True, include_audio=True, file_budget=1)
    assert touched == []


def test_inventory_includes_recovery_in_budget_without_assets(project_tree):
    project, _ = project_tree
    project.with_name(project.name + '.recovery.json').write_text('{}')
    with pytest.raises(ValueError, match='file budget'):
        backup._inventory(project, None, include_cache=False, include_audio=False, file_budget=1)


def test_inventory_honors_cancel_before_reading_assets(project_tree, monkeypatch):
    project, root = project_tree
    def forbidden(*a, **kw):
        pytest.fail('A cancelled operation started input inventory')
    monkeypatch.setattr(backup, 'input_assets', forbidden)
    with pytest.raises(jobs.RenderCancelled):
        backup._inventory(project, root, include_cache=True, include_audio=True, cancelled=lambda: True)


def test_inventory_honors_cancel_inside_directory_walk(project_tree, monkeypatch):
    project, root = project_tree
    original = backup._safe
    reads = []
    stop = False
    def observe(path, **kw):
        nonlocal stop
        reads.append(path)
        result = original(path, **kw)
        stop = True
        return result
    monkeypatch.setattr(backup, '_safe', observe)
    with pytest.raises(jobs.RenderCancelled):
        backup._inventory(project, root, include_cache=True, include_audio=True, cancelled=lambda: stop)
    assert len(reads) == 1


@pytest.mark.parametrize('cache,audio', [(False, False), (True, False), (False, True), (True, True)])
def test_inventory_keeps_inclusion_flags_and_excludes_private_files(project_tree, cache, audio):
    project, root = project_tree
    files = backup._inventory(project, root, include_cache=cache, include_audio=audio)
    expected = {'studio/project.json'}
    if cache: expected.add('audio/cache/' + 'a' * 64 + '.wav')
    if audio: expected.add('audio/renders/' + 'b' * 64 + '/master.wav')
    assert set(files) == expected


@pytest.mark.parametrize('phase', ['admission', 'final_inventory'])
def test_backup_stops_between_file_identity_checks(project_tree, monkeypatch, phase):
    project, root = project_tree
    project.write_text(json.dumps({'project_id': 'a' * 32, 'source_reference': None}))
    asset = root / 'cache' / ('a' * 64 + '.wav')
    second = root / 'renders' / ('b' * 64) / 'master.wav'
    monkeypatch.setattr(backup, '_studio', lambda data: data)
    scans = 0
    def inventory(*a, **kw):
        nonlocal scans
        scans += 1
        return {'studio/project.json': project, 'audio/cache/' + asset.name: asset,
                'audio/renders/' + second.parent.name + '/' + second.name: second}
    monkeypatch.setattr(backup, '_inventory', inventory)
    original = backup._safe
    stopped = False
    later = []
    def observe(path, **kw):
        nonlocal stopped
        if stopped and path == second: later.append(path)
        result = original(path, **kw)
        if path == asset and scans == (1 if phase == 'admission' else 2): stopped = True
        return result
    monkeypatch.setattr(backup, '_safe', observe)
    target = project.parent / 'snapshot.zip'
    with pytest.raises(jobs.RenderCancelled):
        backup.backup_project(project, target, cancelled=lambda: stopped)
    assert not later
    assert not target.exists()
    assert not list(project.parent.glob('.audio-snapshot-*'))
