"""Pending snapshots must admit the bytes actually written to private stages."""
from hashlib import sha256
import os

import pytest

from carr_library import pending_backup as pending


@pytest.mark.parametrize('route', ['write', 'copy'])
@pytest.mark.parametrize('length', [31, 1024 * 1024 + 17])
@pytest.mark.parametrize('damage', ['flip', 'truncate', 'append'])
def test_written_bytes_rejected(tmp_path, monkeypatch, route, length, damage):
    raw = ('Резонанс'.encode('utf-8') * (length // 16 + 2))[:length]
    source = tmp_path / 'source'
    source.write_bytes(raw)
    target = tmp_path / 'stage'
    real = os.fsync
    calls = []

    def damaged_flush(fd):
        calls.append(fd)
        if damage == 'flip':
            os.lseek(fd, 0, os.SEEK_SET)
            os.write(fd, bytes([raw[0] ^ 1]))
        elif damage == 'truncate':
            os.ftruncate(fd, len(raw) - 1)
        else:
            os.lseek(fd, 0, os.SEEK_END)
            os.write(fd, b'!')
        real(fd)

    monkeypatch.setattr(pending.os, 'fsync', damaged_flush)
    entry = dict(filename=source.name, size_bytes=len(raw), sha256=sha256(raw).hexdigest())
    with pytest.raises(ValueError, match='Written pending import'):
        if route == 'write':
            pending._write(target, raw)
        else:
            pending._copy(source, target, entry, lambda: False)
    assert calls and source.read_bytes() == raw and target.read_bytes() != raw


@pytest.mark.parametrize('route', ['write', 'copy'])
@pytest.mark.parametrize('length', [0, 1, 1024 * 1024, 1024 * 1024 + 1])
def test_clean_stage_exact(tmp_path, route, length):
    raw = b'x' * length
    source, target = tmp_path / 'source', tmp_path / 'stage'
    source.write_bytes(raw)
    entry = dict(filename=source.name, size_bytes=len(raw), sha256=sha256(raw).hexdigest())
    if route == 'write':
        assert pending._write(target, raw) == dict(entry, filename=target.name)
    else:
        pending._copy(source, target, entry, lambda: False)
    assert target.read_bytes() == raw == source.read_bytes()


@pytest.mark.parametrize('route', ['write', 'copy'])
def test_stop_during_stage_readback(tmp_path, monkeypatch, route):
    raw = b'x' * (1024 * 1024 + 1)
    source, target = tmp_path / 'source', tmp_path / 'stage'
    source.write_bytes(raw)
    entry = dict(filename=source.name, size_bytes=len(raw), sha256=sha256(raw).hexdigest())
    original = pending._entry
    reading = False

    def track(*args, **kwargs):
        nonlocal reading
        reading = True
        return original(*args, **kwargs)

    monkeypatch.setattr(pending, '_entry', track)
    with pytest.raises(InterruptedError):
        if route == 'write':
            pending._write(target, raw, cancelled=lambda: reading)
        else:
            pending._copy(source, target, entry, lambda: reading)
    assert reading and source.read_bytes() == raw
