"""Managed Studio save and chooser regressions with actual temporary files."""
from hashlib import sha256
import json
import os
import stat
from threading import Event

import pytest
from carr_library.audio import managed


def project(tmp_path, *, exists=False):
    value = managed.ManagedProjects(tmp_path)
    project_id = 'a' * 32
    root, path, _ = value.paths(project_id)
    old = 'Оригінальний проєкт'.encode()
    if exists:
        value.write(project_id, path, old.decode())
    return value, project_id, root, path, old


def test_already_cancelled_first_save_creates_no_project(tmp_path):
    value, key, root, path, _ = project(tmp_path)
    with pytest.raises(TimeoutError):
        value.write(key, path, 'New', cancelled=lambda: True)
    assert not root.exists()
    assert not (tmp_path / '.carr-ingest-writer.lock').exists()


@pytest.mark.parametrize('exists', [False, True])
@pytest.mark.parametrize('boundary', ['initial_state', 'final_state'])
def test_stop_after_state_does_not_publish(tmp_path, monkeypatch, exists, boundary):
    value, key, root, path, old = project(tmp_path, exists=exists)
    stopped = Event()
    calls = 0
    original = value._state
    def state(selected):
        nonlocal calls
        result = original(selected)
        calls += 1
        if calls == (1 if boundary == 'initial_state' else 2):
            stopped.set()
        return result
    monkeypatch.setattr(value, '_state', state)
    if boundary == 'initial_state':
        def unexpected(*args, **kwargs):
            pytest.fail('A stopped save must not create a temporary file')
        monkeypatch.setattr(managed.tempfile, 'mkstemp', unexpected)
    with pytest.raises(TimeoutError):
        value.write(key, path, 'New', expected_sha256=sha256(old).hexdigest() if exists else None,
                    cancelled=stopped.is_set)
    assert path.read_bytes() == old if exists else not path.exists()
    assert not list(path.parent.glob('.studio-save-*'))


def test_first_save_stop_during_publication_flush(tmp_path, monkeypatch):
    value, key, root, path, _ = project(tmp_path)
    stopped = Event()
    calls = 0
    original = os.fsync
    def sync(fd):
        nonlocal calls
        original(fd)
        if stat.S_ISREG(os.fstat(fd).st_mode):
            calls += 1
            if calls == 2:
                stopped.set()
    monkeypatch.setattr(os, 'fsync', sync)
    with pytest.raises(TimeoutError):
        value.write(key, path, 'New', cancelled=stopped.is_set)
    assert calls == 2
    assert not path.exists()
    assert not list(path.parent.glob('.studio-save-*'))


def test_stop_after_committed_replace_is_not_a_rollback(tmp_path, monkeypatch):
    value, key, root, path, old = project(tmp_path, exists=True)
    stopped = Event()
    original = managed._sync_directory
    def sync(folder):
        stopped.set()
        original(folder)
    monkeypatch.setattr(managed, '_sync_directory', sync)
    assert value.write(key, path, 'Новий', expected_sha256=sha256(old).hexdigest(),
                       cancelled=stopped.is_set) == path
    assert path.read_text(encoding='utf-8') == 'Новий'


def make_document(value, project_id, title):
    _, path, _ = value.paths(project_id)
    payload = json.dumps({'kind': 'research-audio-studio', 'project_id': project_id,
                          'title': title}, ensure_ascii=False)
    value.write(project_id, path, payload)
    return path


@pytest.mark.parametrize('budget', [True, False, 0, -1, 1.5, '100', None])
def test_invalid_metadata_budget_rejected_even_on_empty_library(tmp_path, budget):
    with pytest.raises(ValueError, match='budget'):
        managed.ManagedProjects(tmp_path).projects(metadata_budget=budget)


def test_two_projects_exact_aggregate_boundary_and_reopen(tmp_path):
    value = managed.ManagedProjects(tmp_path)
    first = make_document(value, 'a' * 32, 'Проєкт 🎵')
    second = make_document(value, 'b' * 32, 'Second')
    total = first.stat().st_size + second.stat().st_size
    assert managed.ManagedProjects(tmp_path).projects(metadata_budget=total) == (
        ('Проєкт 🎵', first), ('Second', second))
    with pytest.raises(ValueError, match='budget'):
        value.projects(metadata_budget=total - 1)
    assert first.is_file() and second.is_file()


@pytest.mark.parametrize('direction', ['grow', 'shrink'])
def test_changed_file_size_between_admission_and_read_is_rejected(tmp_path, monkeypatch, direction):
    value = managed.ManagedProjects(tmp_path)
    first = make_document(value, 'a' * 32, 'First')
    second = make_document(value, 'b' * 32, 'Second')
    initial = first.stat().st_size + second.stat().st_size
    original = managed.read_document
    def read(path, **kwargs):
        if path == second:
            data = json.loads(path.read_bytes())
            data['title'] = 'X' * 10 if direction == 'grow' else 'X'
            path.write_text(json.dumps(data), encoding='utf-8')
        return original(path, **kwargs)
    monkeypatch.setattr(managed, 'read_document', read)
    with pytest.raises(ValueError):
        value.projects(metadata_budget=initial)


def test_metadata_read_is_bounded_by_each_admitted_size(tmp_path, monkeypatch):
    value = managed.ManagedProjects(tmp_path)
    paths = [make_document(value, key * 32, title) for key, title in [('a', 'Short'), ('b', 'Довший')]]
    budgets = []
    original = managed.read_document
    def read(path, *, byte_budget):
        budgets.append(byte_budget)
        return original(path, byte_budget=byte_budget)
    monkeypatch.setattr(managed, 'read_document', read)
    assert len(value.projects(metadata_budget=100000)) == 2
    assert budgets == [path.stat().st_size for path in paths]


def test_save_and_reopen_output_settings_without_changing_original(tmp_path):
    value = managed.ManagedProjects(tmp_path)
    key = 'a' * 32
    _, path, _ = value.paths(key)
    initial = {'kind': 'research-audio-studio', 'project_id': key, 'title': 'Діалог',
               'draft': {'source': 'Оригінал', 'script': 'Оригінал'}, 'output_settings': {'export_stems': True}}
    old = json.dumps(initial, ensure_ascii=False)
    value.write(key, path, old)
    initial['draft']['script'] = 'Редагована репліка'
    initial['output_settings']['sample_rate'] = 48000
    changed = json.dumps(initial, ensure_ascii=False)
    value.write(key, path, changed, expected_sha256=sha256(old.encode()).hexdigest())
    reopened = managed.ManagedProjects(tmp_path)
    assert reopened.projects() == (('Діалог', path),)
    assert json.loads(path.read_bytes()) == initial
    assert path.stat().st_nlink == 1
    assert not list(path.parent.glob('.studio-save-*'))
