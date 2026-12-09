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
