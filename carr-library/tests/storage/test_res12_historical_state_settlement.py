"""Historical backup reader settles cancellation and primary errors before classification."""
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path

import pytest

from carr_library import backup_legacy_state as legacy


@pytest.mark.parametrize('phase', [1, 2])
@pytest.mark.parametrize('boundary', ['eof', 'close'])
def test_stop_after_retained_read_settlement(tmp_path, monkeypatch, phase, boundary):
    source = tmp_path / 'джерело'
    source.mkdir()
    original = source / 'архів.json'
    payload = b'unchanged historical bytes'
    original.write_bytes(payload)
    target = tmp_path / 'приватна-чернетка'
    entries = [dict(filename=original.name, size_bytes=len(payload), sha256=sha256(payload).hexdigest())]
    actual_open = legacy._open_state_file
    actual_time = legacy.stream_change_time
    opened = []
    stopped = False
    metadata_after_stop = []

    class Reader:
        def __init__(self, stream, selected):
            self.stream = stream
            self.selected = selected

        def fileno(self):
            return self.stream.fileno()

        def read(self, size):
            nonlocal stopped
            block = self.stream.read(size)
            if self.selected and boundary == 'eof' and not block:
                stopped = True
            # Distinct received bytes at the selected boundary, without changing
            # the real source: Stop must take precedence over classification.
            if self.selected and block:
                return bytes([block[0] ^ 1]) + block[1:]
            return block

    @contextmanager
    def observed_open(path, expected):
        nonlocal stopped
        opened.append(path)
        selected = len(opened) == phase
        with actual_open(path, expected) as stream:
            yield Reader(stream, selected)
        if selected and boundary == 'close':
            stopped = True

    def observed_time(stream):
        if stopped:
            metadata_after_stop.append(True)
        return actual_time(stream)

    with monkeypatch.context() as patch:
        patch.setattr(legacy, '_open_state_file', observed_open)
        patch.setattr(legacy, 'stream_change_time', observed_time)
        with pytest.raises(InterruptedError, match='cancelled'):
            legacy.verify_state(source, target, entries, cancelled=lambda: stopped)
    assert len(opened) == phase
    assert not metadata_after_stop
    assert original.read_bytes() == payload
    # The caller owns incomplete private staging. Retry in a fresh stage.
    retry = tmp_path / 'повтор'
    legacy.verify_state(source, retry, entries)
    assert (retry / original.name).read_bytes() == payload


@pytest.mark.parametrize('primary', [InterruptedError('primary Stop'), ValueError('primary validation'), OSError(5, 'primary read'), None])
def test_retained_reader_close_preserves_primary(tmp_path, monkeypatch, primary):
    path = tmp_path / 'historical.json'
    path.write_bytes(b'original')
    stamp = legacy._stamp(path.stat())
    actual_open = Path.open
    actual_fdopen = os.fdopen
    settled = []

    class Reader:
        def __init__(self, stream):
            self.stream = stream

        def fileno(self):
            return self.stream.fileno()

        def close(self):
            settled.append(True)
            self.stream.close()
            raise OSError(5, 'secondary close')

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    with monkeypatch.context() as patch:
        if os.name == 'nt':
            patch.setattr(Path, 'open', lambda self, *a, **k: Reader(actual_open(self, *a, **k)))
        else:
            patch.setattr(os, 'fdopen', lambda *a, **k: Reader(actual_fdopen(*a, **k)))
        expected = type(primary) if primary is not None else OSError
        with pytest.raises(expected) as observed:
            with legacy._open_state_file(path, stamp):
                if primary is not None:
                    raise primary
        if primary is not None:
            assert observed.value is primary
            assert any('close also failed' in note for note in observed.value.__notes__)
        else:
            assert 'secondary close' in str(observed.value)
    assert settled == [True]
    assert path.read_bytes() == b'original'
    with legacy._open_state_file(path, stamp) as stream:
        assert stream.read() == b'original'


def test_historical_checksum_failure_not_suppressed(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'state.json').write_bytes(b'actual')
    entries = [dict(filename='state.json', size_bytes=6, sha256=sha256(b'wanted').hexdigest())]
    with pytest.raises(ValueError, match='checksum mismatch'):
        legacy.verify_state(source, None, entries)
