from contextlib import contextmanager
from hashlib import sha256
from types import SimpleNamespace

import pytest
from carr_library.reader import legacy_reading as legacy, narration
from carr_library.audio import jobs

RAW = b'{"synthetic":true}'
DIGEST = sha256(RAW).hexdigest()
NAME = legacy.DIRECTORY + '/' + DIGEST + '.json'


@pytest.mark.parametrize('boundary', ['initial', 'directory', 'presence', 'regular', 'read', 'validate'])
def test_inventory_stop(tmp_path, monkeypatch, boundary):
    folder = tmp_path / legacy.DIRECTORY
    folder.mkdir()
    (folder / (DIGEST + '.json')).write_bytes(RAW)
    stopped = boundary == 'initial'
    calls = []

    def step(name, value):
        nonlocal stopped
        assert not stopped, 'continued after Stop: ' + name
        calls.append(name)
        if boundary == name:
            stopped = True
        return value

    monkeypatch.setattr(legacy, '_directory', lambda root: step('directory', folder))
    monkeypatch.setattr(legacy, 'optional_present', lambda path: step('presence', True))
    monkeypatch.setattr(legacy, 'regular', lambda path: step('regular', None))
    monkeypatch.setattr(narration, '_read_bytes', lambda path: step('read', path.read_bytes()))
    monkeypatch.setattr(legacy, 'validate_archive_payload', lambda *a, **k: step('validate', None))
    with pytest.raises(InterruptedError):
        legacy.snapshot_import_files(tmp_path, cancelled=lambda: stopped)
    assert calls == [] if boundary == 'initial' else calls[-1] == boundary


@pytest.mark.parametrize('boundary', ['initial', 'directory', 'read', 'validate'])
def test_load_stop(tmp_path, monkeypatch, boundary):
    folder = tmp_path / legacy.DIRECTORY
    folder.mkdir()
    (folder / (DIGEST + '.json')).write_bytes(RAW)
    store = legacy.LegacyReadingStore(tmp_path)
    stopped = boundary == 'initial'

    def step(name, value):
        nonlocal stopped
        assert not stopped, 'continued after Stop: ' + name
        if name == boundary:
            stopped = True
        return value

    monkeypatch.setattr(legacy, '_directory', lambda root: step('directory', folder))
    monkeypatch.setattr(narration, '_read_bytes', lambda path: step('read', path.read_bytes()))
    monkeypatch.setattr(legacy, 'validate_archive_payload', lambda *a, **k: step('validate', object()))
    with pytest.raises(InterruptedError):
        store.load(DIGEST, cancelled=lambda: stopped)


@pytest.mark.parametrize('boundary', ['decode', 'lock', 'inventory', 'directory', 'existing'])
def test_retain_stop_before_publication(tmp_path, monkeypatch, boundary):
    folder = tmp_path / legacy.DIRECTORY
    folder.mkdir()
    store = legacy.LegacyReadingStore(tmp_path)
    stopped = False
    existing = boundary == 'existing'
    path = folder / (DIGEST + '.json')
    if existing:
        path.write_bytes(RAW)

    def step(name, value):
        nonlocal stopped
        assert not stopped, 'continued after Stop: ' + name
        if boundary == name:
            stopped = True
        return value

    @contextmanager
    def lock(root):
        step('lock', None)
        yield

    monkeypatch.setattr(legacy, 'decode_snapshot', lambda *a, **k: step('decode', SimpleNamespace(archive_sha256=DIGEST)))
    monkeypatch.setattr(legacy, 'exclusive_writer', lock)
    monkeypatch.setattr(legacy, 'snapshot_import_files', lambda *a, **k: step('existing' if existing else 'inventory', {NAME: RAW} if existing else {}))
    monkeypatch.setattr(legacy, '_directory', lambda *a, **k: step('directory', folder))
    monkeypatch.setattr(legacy, 'NamedTemporaryFile', lambda *a, **k: pytest.fail('temporary created after Stop'))
    monkeypatch.setattr(jobs, '_sync_directory', lambda *a: pytest.fail('sync started after Stop'))
    monkeypatch.setattr(jobs, 'publish_noreplace', lambda *a: pytest.fail('published after Stop'))
    with pytest.raises(InterruptedError):
        store.retain(RAW, cancelled=lambda: stopped)
    assert list(folder.iterdir()) == ([path] if existing else [])
    if existing:
        assert path.read_bytes() == RAW


def test_inventory_preserves_original(tmp_path, monkeypatch):
    folder = tmp_path / legacy.DIRECTORY
    folder.mkdir()
    path = folder / (DIGEST + '.json')
    path.write_bytes(RAW)
    monkeypatch.setattr(legacy, 'validate_archive_payload', lambda *a, **k: None)
    assert legacy.snapshot_import_files(tmp_path) == {NAME: RAW}
    assert path.read_bytes() == RAW
