"""Stop in actual retained-PCM reads, across canonical snapshot operations."""
from contextlib import contextmanager
import errno
from hashlib import sha256
import json
from pathlib import Path
import shutil
from threading import Event

import pytest

from carr_library.application import LibraryApp
from carr_library import incremental_backup as incremental
from carr_library.audio import media_backup, media_conversion as conversion
from carr_library.audio.media_types import digest, output_name
from tests.audio.test_res12_media_graph import fixture, write_json, write_pcm


def add_completed_media(app, tmp_path):
    """Use a real typed three-item graph, with one PCM input larger than 1 MiB."""
    seed = tmp_path / 'media-seed'
    job, definition = fixture(seed, committed=3, acknowledged=3, status='complete')
    definition['allowance']['disk_bytes'] = 32 * 1024**2
    first = definition['inputs'][0]
    first.update(write_pcm(job / first['retained'], 1, frames=600000))
    first['streams'][0]['duration_seconds'] = 75.0
    write_json(job / 'definition.json', definition)
    for row in definition['inputs']:
        directory = job / 'results' / f"{row['index']:06d}"
        receipt = json.loads((directory / 'receipt.json').read_bytes())
        receipt['definition_sha256'] = digest(definition)
        receipt['source'] = {key: row[key] for key in ('name', 'bytes', 'sha256')}
        if row['index'] == 1:
            receipt['output'].update(write_pcm(directory / output_name(row), -1, frames=600000))
            receipt['output']['decoded_frames'] = 600000
        write_json(directory / 'receipt.json', receipt)
    state = json.loads((job / 'job.json').read_bytes())
    state['definition_sha256'] = digest(definition)
    write_json(job / 'job.json', state)
    shutil.copytree(seed / media_backup.DIRECTORY, app.root / media_backup.DIRECTORY)
    return app.root / media_backup.DIRECTORY / job.name


def media_bytes(root):
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in media_backup.state_paths(root)}


def stop_during_content_read(monkeypatch, signal_stop, *, fence_number=1):
    """Keep the real verifier; observe its reads and signal a genuine Stop."""
    recheck, reader = conversion._recheck_results, conversion.verified_reader
    active, visits, reads = [], [], []

    def checked(*args, **kwargs):
        visits.append(True)
        selected = len(visits) == fence_number
        if selected:
            active.append(True)
        try:
            return recheck(*args, **kwargs)
        finally:
            if selected:
                active.clear()

    class ObservedReader:
        def __init__(self, stream):
            self.stream = stream

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def read(self, size):
            assert not reads, 'Media verification continued reading after Stop.'
            data = self.stream.read(size)
            assert data
            reads.append(len(data))
            signal_stop()
            return data

    @contextmanager
    def opened(path, **kwargs):
        with reader(path, **kwargs) as stream:
            yield ObservedReader(stream) if active else stream

    monkeypatch.setattr(conversion, '_recheck_results', checked)
    monkeypatch.setattr(conversion, 'verified_reader', opened)
    return active, visits, reads


@pytest.mark.parametrize('operation,fence_number', [
    ('create', 1), ('create', 2), ('parent-create', 1), ('verify', 1),
    ('materialize', 1), ('restore', 1), ('restore', 2),
])
def test_incremental_stop_reaches_final_media_fence_without_publishing(
        tmp_path, monkeypatch, operation, fence_number):
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Retained PCM')
    add_completed_media(app, tmp_path)
    repository, destination = tmp_path / 'repository', tmp_path / 'destination'
    incremental.initialize_repository(repository)
    first = incremental.create_snapshot(app, repository) if operation != 'create' else None
    before = media_bytes(app.root)
    snapshots = {path.name: path.read_bytes() for path in (repository / 'snapshots').iterdir()}
    stop, observations = Event(), []
    active, visits, reads = stop_during_content_read(monkeypatch, stop.set, fence_number=fence_number)

    def observed_cancel():
        assert not active, 'A mutation-capable observer entered the content fence.'
        observations.append(True)
        return stop.is_set()

    # This closure cannot be auto-detected as a bound Event.is_set method.
    queries = {'cancelled': observed_cancel, 'content_cancelled': lambda: stop.is_set()}
    with pytest.raises(InterruptedError, match='stopped'):
        if operation in ('create', 'parent-create'):
            incremental.create_snapshot(app, repository,
                parent=first['snapshot_sha256'] if first else None, **queries)
        elif operation == 'verify':
            incremental.verify_snapshot(repository, first['snapshot_sha256'], **queries)
        else:
            getattr(incremental, operation + '_snapshot')(
                repository, first['snapshot_sha256'], destination, **queries)
    assert observations and len(visits) == fence_number and reads == [1024**2]
    assert not destination.exists()
    assert media_bytes(app.root) == before
    assert {path.name: path.read_bytes() for path in (repository / 'snapshots').iterdir()} == snapshots
    assert not list(tmp_path.glob('.carr-incremental-*'))


def test_incremental_media_keeps_mutation_observer_outside_final_fence(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Retained PCM')
    job = add_completed_media(app, tmp_path)
    repository = tmp_path / 'repository'
    incremental.initialize_repository(repository)
    hashed, changed = [], []
    original = conversion._hash
    target = job / 'inputs' / '000001.media'

    def hashed_file(path, *args, **kwargs):
        result = original(path, *args, **kwargs)
        hashed.append(Path(path))
        return result

    def observer():
        if target in hashed and not changed:
            raw = target.read_bytes()
            target.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
            changed.append(target)
        return False

    monkeypatch.setattr(conversion, '_hash', hashed_file)
    with pytest.raises((ValueError, RuntimeError), match='changed|differs'):
        incremental.create_snapshot(app, repository, cancelled=observer,
                                    content_cancelled=Event().is_set)
    assert changed == [target]
    assert not list((repository / 'snapshots').iterdir())


@pytest.mark.parametrize('explicit_content_query', [False, True])
def test_incremental_direct_event_survives_resource_admission(
        tmp_path, monkeypatch, explicit_content_query):
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Retained PCM')
    add_completed_media(app, tmp_path)
    repository = tmp_path / 'repository'
    incremental.initialize_repository(repository)
    before = media_bytes(app.root)
    stop = Event()
    _, visits, reads = stop_during_content_read(monkeypatch, stop.set)
    queries = {'cancelled': stop.is_set}
    if explicit_content_query:
        queries['content_cancelled'] = stop.is_set
    with pytest.raises(InterruptedError, match='stopped'):
        incremental.create_snapshot(app, repository, **queries)
    assert len(visits) == 1 and reads == [1024**2]
    assert not list((repository / 'snapshots').iterdir())
    assert media_bytes(app.root) == before
    assert not list(tmp_path.glob('.carr-incremental-*'))


@pytest.mark.parametrize('operation', ['verify', 'parent-create'])
@pytest.mark.parametrize('primary_stop', [True, False])
def test_incremental_verification_cleanup_preserves_primary_stop(
        tmp_path, monkeypatch, operation, primary_stop):
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Retained PCM')
    add_completed_media(app, tmp_path)
    repository = tmp_path / 'repository'
    incremental.initialize_repository(repository)
    first = incremental.create_snapshot(app, repository)
    before = media_bytes(app.root)
    snapshots = {path.name: path.read_bytes() for path in (repository / 'snapshots').iterdir()}
    stop = Event()
    primary = InterruptedError('The primary caller stopped media verification.')
    secondary = OSError(errno.EIO, 'Injected temporary-directory cleanup failure.')
    real_temporary = incremental.TemporaryDirectory
    selected_prefix = '.carr-incremental-' if operation == 'verify' else 'parent-'
    opened, closed = [], []

    class FailedCleanup(real_temporary):
        def cleanup(self):
            super().cleanup()
            closed.append(self.name)
            raise secondary

    def temporary(*args, **kwargs):
        if kwargs.get('prefix') == selected_prefix:
            directory = FailedCleanup(*args, **kwargs)
            opened.append(directory.name)
            return directory
        return real_temporary(*args, **kwargs)

    def pure_stop():
        if stop.is_set():
            raise primary
        return False

    if primary_stop:
        _, visits, reads = stop_during_content_read(monkeypatch, stop.set)
    monkeypatch.setattr(incremental, 'TemporaryDirectory', temporary)
    expected = primary if primary_stop else secondary
    with pytest.raises(type(expected)) as caught:
        if operation == 'verify':
            incremental.verify_snapshot(repository, first['snapshot_sha256'],
                cancelled=lambda: False, content_cancelled=pure_stop)
        else:
            incremental.create_snapshot(app, repository, parent=first['snapshot_sha256'],
                cancelled=lambda: False, content_cancelled=pure_stop)
    assert caught.value is expected
    if primary_stop:
        assert stop.is_set() and len(visits) == 1 and reads == [1024**2]
        assert any('close also failed' in note for note in primary.__notes__)
    assert opened == closed and len(opened) == 1
    assert media_bytes(app.root) == before
    assert {path.name: path.read_bytes() for path in (repository / 'snapshots').iterdir()} == snapshots
    assert incremental._vault(repository).head() == first['snapshot_sha256']
    assert not list(tmp_path.glob('.carr-incremental-*'))
