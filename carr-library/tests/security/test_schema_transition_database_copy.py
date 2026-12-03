"""Fault evidence for owned retained-database streams, without live updates."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

import pytest

import carr_library.security.schema_transition_managed as transaction


def test_copy_write_failure_survives_both_owned_stream_closures(tmp_path, monkeypatch):
    source, target = tmp_path / 'source.sqlite', tmp_path / 'retained.sqlite'
    raw = b'Explicit byte-copy fixture; never opened as SQLite'
    source.write_bytes(raw)
    write_failure = OSError('primary database copy write failure')
    close_failure = OSError('secondary output close failure')
    closed = []
    open_path, reader = Path.open, transaction.snapshot_reader

    class BrokenOutput:
        def __init__(self, stream):
            self.stream = stream

        def write(self, block):
            self.stream.write(block[:4])
            raise write_failure

        def close(self):
            self.stream.close()
            closed.append('output')
            raise close_failure

    def opening(path, mode='r', *args, **kwargs):
        stream = open_path(path, mode, *args, **kwargs)
        return BrokenOutput(stream) if path == target and mode == 'xb' else stream

    @contextmanager
    def observing(path, before):
        with reader(path, before) as stream:
            try:
                yield stream
            finally:
                closed.append('input')

    monkeypatch.setattr(Path, 'open', opening)
    monkeypatch.setattr(transaction, 'snapshot_reader', observing)
    expected = dict(bytes=len(raw), sha256=sha256(raw).hexdigest())
    with pytest.raises(OSError) as raised:
        transaction._copy_database(source, target, expected, lambda: None)
    assert raised.value is write_failure
    assert closed == ['output', 'input']
    assert any('secondary output close failure' in note for note in raised.value.__notes__)
    assert source.read_bytes() == raw
    assert target.read_bytes() == raw[:4]
