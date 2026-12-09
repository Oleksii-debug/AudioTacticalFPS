"""Batch staging cleanup must not remove files owned by another operation."""
import json
import os
from types import SimpleNamespace

import pytest
from carr_library.ingest import batches
from carr_library.audio import jobs


@pytest.fixture
def store(tmp_path, monkeypatch):
    result = batches.ImportBatchStore(SimpleNamespace(root=tmp_path))
    monkeypatch.setattr(result, '_refresh', lambda *args, **kwargs: None)
    monkeypatch.setattr(result, '_validate', lambda *args, **kwargs: None)
    monkeypatch.setattr(batches, 'uuid4', lambda: SimpleNamespace(hex='b' * 32))
    return result


def record(value='old'):
    return dict(batch_id='a' * 32, value=value)


def stage_for(store):
    return store._directory() / ('a' * 32 + '-' + 'b' * 32 + '.tmp')


@pytest.mark.parametrize('create', [False, True])
def test_exclusive_open_collision_preserves_foreign_stage(store, create):
    if not create:
        store._store(record(), create=True)
    path = store._path(record()['batch_id'])
    previous = path.read_bytes() if path.exists() else None
    stage = stage_for(store)
    stage.write_bytes(b'foreign stage')
    with pytest.raises(FileExistsError):
        store._store(record('new'), create=create)
    assert stage.read_bytes() == b'foreign stage'
    assert (path.read_bytes() if path.exists() else None) == previous


def test_failed_flush_removes_only_owned_stage(store, monkeypatch):
    store._store(record(), create=True)
    path = store._path(record()['batch_id'])
    previous = path.read_bytes()
    def fail(_):
        raise OSError('synthetic flush failure')
    monkeypatch.setattr(batches.os, 'fsync', fail)
    with pytest.raises(OSError, match='synthetic flush'):
        store._store(record('new'))
    assert not stage_for(store).exists()
    assert path.read_bytes() == previous


def test_replacement_during_failed_publication_is_preserved(store, monkeypatch):
    stage = stage_for(store)
    original = stage.with_suffix('.owned')
    def fail(source, destination, **kwargs):
        os.rename(source, original)
        stage.write_bytes(b'replacement stage')
        raise OSError('synthetic publication failure')
    monkeypatch.setattr(jobs, 'publish_noreplace', fail)
    with pytest.raises(OSError, match='synthetic publication'):
        store._store(record(), create=True)
    assert stage.read_bytes() == b'replacement stage'
    assert json.loads(original.read_text()) == record()
    assert not store._path(record()['batch_id']).exists()


def test_normal_atomic_create_and_replace(store):
    store._store(record(), create=True)
    store._store(record('new'))
    assert json.loads(store._path(record()['batch_id']).read_text()) == record('new')
    assert not stage_for(store).exists()


def test_failed_stream_adoption_closes_owned_descriptor(store, monkeypatch):
    captured = []
    def fail(descriptor, *args, **kwargs):
        captured.append(descriptor)
        raise OSError('synthetic stream adoption failure')
    monkeypatch.setattr(batches.os, 'fdopen', fail)
    with pytest.raises(OSError, match='synthetic stream adoption'):
        store._store(record(), create=True)
    assert len(captured) == 1
    try:
        with pytest.raises(OSError):
            os.fstat(captured[0])
    finally:
        try:
            os.close(captured[0])
        except OSError:
            pass
    assert not stage_for(store).exists()
    assert not store._path(record()['batch_id']).exists()
