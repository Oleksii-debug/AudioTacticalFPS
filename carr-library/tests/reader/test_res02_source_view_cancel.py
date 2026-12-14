"""Stop before new original-view I/O, not merely before native publication."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest
from carr_library.reader import source_file as m


def forbidden(*args, **kwargs):
    pytest.fail('A new I/O boundary was entered after Stop.')


@pytest.mark.parametrize('point', ['entry', 'stat', 'open', 'last_block', 'identity_check'])
def test_held_original_stops_before_next_boundary(tmp_path, monkeypatch, point):
    path = tmp_path / 'original.txt'
    data = b'Exact original.'
    path.write_bytes(data)
    stopped = [point == 'entry']
    real_regular = m._regular
    calls = []

    def regular(selected):
        if stopped[0]:
            forbidden()
        calls.append('stat')
        result = real_regular(selected)
        if point == 'stat' or (point == 'identity_check' and len(calls) == 2):
            stopped[0] = True
        return result

    @contextmanager
    def reader(selected, **kwargs):
        if stopped[0]:
            forbidden()
        with selected.open('rb') as stream:
            if point == 'open':
                stopped[0] = True
            class Observed:
                def fileno(self):
                    return stream.fileno()
                def read(self, size):
                    if stopped[0]:
                        forbidden()
                    result = stream.read(size)
                    if point == 'last_block' and result:
                        stopped[0] = True
                    return result
            yield Observed()

    def native(stream):
        if stopped[0] and point == 'open':
            forbidden()
        return 0

    monkeypatch.setattr(m, '_regular', regular)
    monkeypatch.setattr(m, 'verified_reader', reader)
    monkeypatch.setattr(m, 'stream_change_time', native)
    with pytest.raises(InterruptedError):
        with m._held_verified_file(path, sha256(data).hexdigest(), len(data), lambda: stopped[0]):
            pytest.fail('A cancelled original must not reach the native handoff.')
    assert path.read_bytes() == data


@pytest.mark.parametrize('point', ['entry', 'reader_exit', 'fsync', 'verify'])
def test_streamed_copy_stops_before_next_boundary(tmp_path, monkeypatch, point):
    path = tmp_path / 'original.txt'
    data = b'Exact original.'
    path.write_bytes(data)
    directory = tmp_path / 'views'
    directory.mkdir()
    target = directory / 'copy.txt'
    original = SimpleNamespace(path=path, identity=None, size=len(data), digest=sha256(data).hexdigest())
    stopped = [point == 'entry']
    real_fsync = m.os.fsync
    real_open = Path.open

    def guarded_open(self, *args, **kwargs):
        if self.parent == directory and stopped[0]:
            forbidden()
        return real_open(self, *args, **kwargs)

    @contextmanager
    def reader(selected, **kwargs):
        if stopped[0]:
            forbidden()
        with selected.open('rb') as stream:
            yield stream
        if point == 'reader_exit':
            stopped[0] = True

    def fsync(fd):
        if stopped[0]:
            forbidden()
        real_fsync(fd)
        if point == 'fsync':
            stopped[0] = True

    def verify(*args, **kwargs):
        if stopped[0]:
            forbidden()
        if point == 'verify':
            stopped[0] = True
        return True

    monkeypatch.setattr(Path, 'open', guarded_open)
    monkeypatch.setattr(m, 'verified_reader', reader)
    monkeypatch.setattr(m.os, 'fsync', fsync)
    monkeypatch.setattr(m, '_view_matches', verify)
    monkeypatch.setattr(m, 'publish_noreplace', forbidden)
    with pytest.raises(InterruptedError):
        m._prepare_streamed_view(directory, target, original, lambda: stopped[0])
    assert not list(directory.iterdir())
    assert path.read_bytes() == data


def test_successful_held_reader_preserves_bytes(tmp_path, monkeypatch):
    path = tmp_path / 'original.txt'
    data = 'Український текст. English.'.encode()
    path.write_bytes(data)
    @contextmanager
    def reader(selected, **kwargs):
        with selected.open('rb') as stream:
            yield stream
    monkeypatch.setattr(m, 'verified_reader', reader)
    monkeypatch.setattr(m, 'stream_change_time', lambda stream: 0)
    with m._held_verified_file(path, sha256(data).hexdigest(), len(data), lambda: False) as check:
        check()
    assert path.read_bytes() == data


@pytest.mark.parametrize('route', ['held', 'copy'])
@pytest.mark.parametrize('observation', ['short', 'extra', 'digest', 'valid'])
@pytest.mark.parametrize('stop', [False, True])
def test_original_read_settles_stop_before_classifying_bytes(tmp_path, monkeypatch, route, observation, stop):
    data = 'Український оригінал. English.\r\n'.encode()
    path = tmp_path / 'original.txt'
    path.write_bytes(data)
    directory = tmp_path / 'views'
    directory.mkdir()
    target = directory / 'copy.txt'
    digest = sha256(data).hexdigest()
    stopped, inject, seen, handed = [False], [True], [], []
    real_reader = m.verified_reader

    @contextmanager
    def reader(selected, **kwargs):
        with real_reader(selected, **kwargs) as stream:
            class Observed:
                def fileno(self):
                    return stream.fileno()

                def read(self, size):
                    if stopped[0]:
                        forbidden()
                    result = stream.read(size)
                    boundary = size != 1 if observation == 'short' else size == 1
                    if inject[0] and boundary:
                        seen.append(size)
                        stopped[0] = stop
                        if observation == 'short':
                            return b''
                        if observation == 'extra':
                            return b'!'
                    return result
            yield Observed()

    monkeypatch.setattr(m, 'verified_reader', reader)
    # The native timestamp API is independent of this injected read boundary.
    monkeypatch.setattr(m, 'stream_change_time', lambda stream: 0)

    def consume(expected):
        if route == 'held':
            with m._held_verified_file(path, expected, len(data), lambda: stopped[0]) as check:
                check()
                handed.append(True)
        else:
            original = m._FileOriginal(path, expected, 'text/plain', len(data), None,
                                       m.file_identity(path.stat()))
            m._prepare_streamed_view(directory, target, original, lambda: stopped[0])

    expected = '0' * 64 if observation == 'digest' else digest
    if stop or observation != 'valid':
        with pytest.raises(InterruptedError if stop else ValueError):
            consume(expected)
        assert not handed and not list(directory.iterdir())
    else:
        consume(expected)
        assert handed == ([True] if route == 'held' else [])
        if route == 'copy':
            assert target.read_bytes() == data
            target.unlink()
    assert len(seen) == 1
    assert path.read_bytes() == data

    # Explicit retry must still use the same intact source bytes.
    stopped[0], inject[0] = False, False
    handed.clear()
    consume(digest)
    if route == 'held':
        assert handed == [True] and not list(directory.iterdir())
    else:
        assert list(directory.iterdir()) == [target]
        assert target.read_bytes() == data and not target.samefile(path)
    assert path.read_bytes() == data


@pytest.mark.parametrize('route', ['streamed', 'small'])
@pytest.mark.parametrize('failure', ['read_error', 'stop'])
@pytest.mark.parametrize('cleanup', ['ordinary', 'unlink_error', 'replacement'])
def test_source_view_cleanup_retains_primary_and_only_owned_copy(tmp_path, monkeypatch, route, failure, cleanup):
    """Retain the real original and allow explicit retry after failed view preparation."""
    from carr_library.application import LibraryApp
    import errno

    data = 'Український оригінал. English.'.encode('utf-8')
    digest = sha256(data).hexdigest()
    if route == 'small':
        app = LibraryApp(tmp_path / 'library')
        workspace = app.create_workspace('Source view settlement')
        app.add_text(workspace, 'Original', data.decode('utf-8'))
        hit = app.search(workspace, 'English')[0]
        original_path = app.assets_dir / (digest + '.txt')
        def consume():
            return m.prepare_source_file(app, workspace, hit.ref, hit.revision,
                                         cancelled=lambda: stopped[0]).path
    else:
        original_path = tmp_path / 'оригінал.txt'
        original_path.write_bytes(data)
        directory = tmp_path / 'перегляд'
        directory.mkdir()
        destination = directory / 'copy.txt'
        original = m._FileOriginal(original_path, digest, 'text/plain', len(data), None,
                                   m.file_identity(original_path.stat()))
        def consume():
            m._prepare_streamed_view(directory, destination, original, lambda: stopped[0])
            return destination

    primary = ValueError('Injected verification error')
    stopped, observed = [False], []
    unrelated = b'Unrelated user-owned viewing file.'
    real_unlink = Path.unlink

    def verify(directory, path, original, **kwargs):
        observed.append(path)
        if cleanup == 'replacement':
            path.rename(tmp_path / 'previous-owned-copy.txt')
            path.write_bytes(unrelated)
        if failure == 'stop':
            stopped[0] = True
            return True
        raise primary

    def unlink(path, *args, **kwargs):
        if cleanup == 'unlink_error' and observed and path == observed[0]:
            raise PermissionError(errno.EACCES, 'Injected view cleanup error')
        return real_unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(m, '_view_matches', verify)
        patch.setattr(Path, 'unlink', unlink)
        with pytest.raises(InterruptedError if failure == 'stop' else ValueError) as caught:
            consume()
    if failure == 'read_error':
        assert caught.value is primary
    assert len(observed) == 1
    abandoned = observed[0]
    if cleanup == 'ordinary':
        assert not abandoned.exists()
    elif cleanup == 'unlink_error':
        assert any('Staging cleanup also failed' in note
                   for note in getattr(caught.value, '__notes__', ()))
        assert abandoned.read_bytes() == data
    else:
        assert abandoned.read_bytes() == unrelated
    assert original_path.read_bytes() == data

    stopped[0] = False
    retried = consume()
    assert retried.read_bytes() == data and not retried.samefile(original_path)
    assert original_path.read_bytes() == data
    if cleanup == 'replacement':
        assert abandoned.read_bytes() == unrelated
        assert retried != abandoned
