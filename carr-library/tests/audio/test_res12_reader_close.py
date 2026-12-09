"""Fault injection at the shared immutable payload and mutable JSON read boundaries."""
import errno
import hashlib

import pytest

from carr_library.audio import jobs


@pytest.mark.parametrize('kind', ['payload', 'json'])
@pytest.mark.parametrize('mode', ['normal', 'read', 'close', 'read_close',
                                  'short', 'short_close', 'stop_close'])
def test_read_close_primary(tmp_path, monkeypatch, kind, mode):
    path = tmp_path / 'state.json'
    data = b'{"version":1}\n'
    path.write_bytes(data)
    opener = '_open_payload_file' if kind == 'payload' else '_open_json_file'
    original_open = getattr(jobs, opener)
    primary = (InterruptedError(errno.EINTR, 'injected stop') if mode == 'stop_close'
               else OSError(errno.EIO, 'injected read'))
    cleanup = OSError(errno.EBADF, 'injected close')
    close_calls = []

    class FaultyReader:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

        def fileno(self):
            return self.stream.fileno()

        def read(self, size):
            if mode in ('read', 'read_close', 'stop_close'):
                raise primary
            if mode in ('short', 'short_close'):
                return b''
            return self.stream.read(size)

        def close(self):
            close_calls.append(1)
            self.stream.close()
            if mode in ('close', 'read_close', 'short_close', 'stop_close'):
                raise cleanup

    monkeypatch.setattr(jobs, opener, lambda p: FaultyReader(original_open(p)))
    operation = jobs.sha256_file if kind == 'payload' else jobs.read_json_bytes
    if mode == 'normal':
        expected = hashlib.sha256(data).hexdigest() if kind == 'payload' else data
        assert operation(path) == expected
    else:
        expected_type = (RuntimeError if kind == 'payload' else ValueError) if mode.startswith('short') else OSError
        with pytest.raises(expected_type) as caught:
            operation(path)
        if mode in ('read', 'read_close', 'stop_close'):
            assert caught.value is primary
        elif mode == 'close':
            assert caught.value is cleanup
        if mode in ('read_close', 'short_close', 'stop_close'):
            assert any('close also failed' in note for note in caught.value.__notes__)
    assert close_calls == [1]
    assert path.read_bytes() == data
    # The source is not quarantined, deleted, or left locked by the failed read.
    monkeypatch.setattr(jobs, opener, original_open)
    assert operation(path) == (hashlib.sha256(data).hexdigest() if kind == 'payload' else data)
