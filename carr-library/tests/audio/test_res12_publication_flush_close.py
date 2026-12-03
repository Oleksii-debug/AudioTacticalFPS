"""A stage flush must report the original failure, even if close fails too."""
import errno
from pathlib import Path

import pytest

from carr_library.audio import jobs


@pytest.mark.parametrize('scenario', [
    'first-stat', 'flush-enospc', 'flush-cancel', 'second-stat',
    'close-only', 'flush-only', 'success', 'target-exists',
])
def test_publication_flush_close(tmp_path, monkeypatch, scenario):
    source = tmp_path / 'stage.bin'
    destination = tmp_path / 'output.bin'
    payload = 'Синтетичний фрагмент\n'.encode()
    source.write_bytes(payload)
    if scenario == 'target-exists':
        destination.write_bytes(b'foreign destination')
    primary = (KeyboardInterrupt('stop') if scenario == 'flush-cancel' else
               OSError(errno.ENOSPC, 'primary staging failure'))
    cleanup = OSError(errno.EIO, 'stage close failed')
    close_failure = scenario not in ('flush-only', 'success', 'target-exists')
    original_open = Path.open
    original_stat = jobs.os.fstat
    original_sync = jobs.os.fsync
    active_fd = None
    closes = []
    opened = []
    stats = 0

    class Stream:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *_):
            self.close()

        def fileno(self):
            return self.stream.fileno()

        def close(self):
            nonlocal active_fd
            closes.append(self.stream.fileno())
            self.stream.close()
            active_fd = None
            if close_failure:
                raise cleanup

    def opening(path, *args, **kwargs):
        nonlocal active_fd
        stream = original_open(path, *args, **kwargs)
        if path == source and args == ('r+b',):
            active_fd = stream.fileno()
            opened.append(stream)
            return Stream(stream)
        return stream

    def fstat(fd):
        nonlocal stats
        if fd == active_fd:
            stats += 1
            if ((scenario == 'first-stat' and stats == 1) or
                    (scenario == 'second-stat' and stats == 2)):
                raise primary
        return original_stat(fd)

    def fsync(fd):
        if fd == active_fd and scenario in ('flush-enospc', 'flush-cancel', 'flush-only'):
            raise primary
        return original_sync(fd)

    monkeypatch.setattr(Path, 'open', opening)
    monkeypatch.setattr(jobs.os, 'fstat', fstat)
    monkeypatch.setattr(jobs.os, 'fsync', fsync)
    if scenario == 'success':
        jobs.publish_noreplace(source, destination)
        assert not source.exists()
        assert destination.read_bytes() == payload
    elif scenario == 'target-exists':
        with pytest.raises(FileExistsError):
            jobs.publish_noreplace(source, destination)
        assert destination.read_bytes() == b'foreign destination'
        assert source.read_bytes() == payload
    else:
        expected = cleanup if scenario == 'close-only' else primary
        with pytest.raises(type(expected)) as caught:
            jobs.publish_noreplace(source, destination)
        assert caught.value is expected
        if close_failure and expected is primary:
            assert any('close also failed' in note for note in getattr(primary, '__notes__', ()))
        assert source.read_bytes() == payload
        assert not destination.exists()
    assert len(closes) == len(opened) == (0 if scenario == 'target-exists' else 1)
    assert all(stream.closed for stream in opened)
