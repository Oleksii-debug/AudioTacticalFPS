"""Stop propagation through the existing library and Studio admission boundaries."""
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library import library_backup as library
from carr_library.audio import backup as audio_backup
from carr_library.audio.jobs import RenderCancelled
from .test_backup_unified_audio import combined


@pytest.mark.parametrize('size', [0, 1, 16, 1000])
def test_pre_cancelled_reading_location_validation_does_not_query(size):
    class NoQuery:
        def execute(self, *args):
            pytest.fail('SQL must not run after Stop')
    with pytest.raises(InterruptedError):
        library._validate_reading_locations(NoQuery(), [None] * size, cancelled=lambda: True)


@pytest.mark.parametrize('size', [1, 2, 100, 1000])
def test_stop_during_query_does_not_admit_location_or_next_query(size):
    stopped = Event()
    calls = []
    location = SimpleNamespace(workspace='w', edition='e', revision='r', asset_sha256='a',
                               text_sha256='b', kind='logical_segment', index=1)
    class Query:
        def execute(self, *args):
            calls.append(args)
            stopped.set()
            return self
        def fetchone(self):
            return (1,)
    with pytest.raises(InterruptedError):
        library._validate_reading_locations(Query(), [location] * size, cancelled=stopped.is_set)
    assert len(calls) == 1


@pytest.mark.parametrize('present', [False, True])
def test_pre_cancelled_project_inventory_does_not_read_root(tmp_path, monkeypatch, present):
    if present:
        (tmp_path / 'audio-projects').mkdir()
    monkeypatch.setattr(library, 'optional_present', lambda *a: pytest.fail('root read after Stop'))
    with pytest.raises(InterruptedError):
        library._projects(tmp_path, cancelled=lambda: True)


@pytest.mark.parametrize('count', [0, 1, 16, 100])
def test_stop_after_directory_admission_does_not_iterate(tmp_path, monkeypatch, count):
    for i in range(count):
        (tmp_path / str(i)).touch()
    stopped = Event()
    original = library._plain
    def admit(*args, **kwargs):
        result = original(*args, **kwargs)
        stopped.set()
        return result
    monkeypatch.setattr(library, '_plain', admit)
    from pathlib import Path
    original_iterdir = Path.iterdir
    def iterdir(path):
        if path == tmp_path:
            pytest.fail('directory iterated after Stop')
        return original_iterdir(path)
    monkeypatch.setattr(Path, 'iterdir', iterdir)
    with pytest.raises(InterruptedError):
        library._children(tmp_path, 1000, cancelled=stopped.is_set)


@pytest.mark.parametrize('route', ['backup', 'verify', 'restore'])
def test_stop_reaches_existing_audio_input_validator(combined, tmp_path, monkeypatch, route):
    app, studio, *_ = combined
    target = tmp_path / 'target'
    saved = studio / 'studio' / 'project.json'
    original_bytes = saved.read_bytes()
    source = tmp_path / 'backup'
    digest = None if route == 'backup' else library.create_backup(app, source)
    stopped = Event()
    seen = []
    original = audio_backup.input_assets
    def input_assets(*args, cancelled=lambda: False, **kwargs):
        stopped.set()
        seen.append(bool(cancelled()))
        if seen[-1]:
            raise RenderCancelled('test Stop at audio validation admission')
        return original(*args, cancelled=cancelled, **kwargs)
    monkeypatch.setattr(audio_backup, 'input_assets', input_assets)
    with pytest.raises(InterruptedError):
        if route == 'backup':
            library.create_backup(app, target, cancelled=stopped.is_set)
        elif route == 'verify':
            library.verify_backup(source, digest, cancelled=stopped.is_set)
        else:
            library.restore_backup(source, target, digest, cancelled=stopped.is_set)
    assert seen == [True]
    assert not target.exists()
    assert saved.read_bytes() == original_bytes
    if digest is not None:
        from hashlib import sha256
        assert sha256((source / 'manifest.json').read_bytes()).hexdigest() == digest
    monkeypatch.setattr(audio_backup, 'input_assets', original)
    if route == 'backup':
        library.create_backup(app, target)
    else:
        library.verify_backup(source, digest)
