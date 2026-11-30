"""Deterministic source admission tests; no parser or native Windows claim."""
from hashlib import sha256
from pathlib import Path
import os

import pytest
from carr_library.catalog import intake


@pytest.fixture
def source(tmp_path, monkeypatch):
    root = tmp_path / 'Бібліотека'
    root.mkdir()
    p = root / 'джерело.txt'
    data = 'Їжак, ґанок, café\r\n'.encode()
    p.write_bytes(data)
    monkeypatch.setattr(intake, 'classify', lambda raw, suffix: 'text/plain')
    return p, data


@pytest.mark.parametrize('limit', [True, False, 1.0, 100.0, None, '64', 0, -1, 2**80])
def test_invalid_limit_is_controlled_before_path_access(source, limit):
    p, _ = source
    with pytest.raises(intake.IntakeError, match='invalid size limit'):
        intake.snapshot(p.parent, 'missing.txt', max_bytes=limit)


@pytest.mark.parametrize('mode', ['observe', 'grow-before-open', 'rewrite-before-open',
                                  'replace-after-read', 'grow-during-read', 'link-during-read'])
def test_actual_read_and_identity(source, monkeypatch, mode):
    if os.name == "nt" and mode in ("replace-after-read", "grow-during-read", "link-during-read"):
        pytest.skip("POSIX concurrent mutation fixture; native Windows sharing is separate")
    p, data = source
    real_open = Path.open
    requested = []

    class Wrapped:
        def __init__(self, stream): self.stream = stream
        def __enter__(self): return self
        def __exit__(self, *args): self.stream.close()
        def fileno(self): return self.stream.fileno()
        def read(self, n):
            requested.append(n)
            if mode == 'grow-during-read':
                with real_open(p, 'ab') as out: out.write(b'x' * 200)
            result = self.stream.read(n)
            if mode == 'replace-after-read':
                other = p.with_name('replacement.txt')
                with real_open(other, 'wb') as out: out.write(data)
                os.replace(other, p)
            elif mode == 'link-during-read':
                os.link(p, p.with_name('alias.txt'))
            return result

    def opening(path, *args, **kwargs):
        if path != p or args != ('rb',):
            return real_open(path, *args, **kwargs)
        if mode == 'grow-before-open':
            with real_open(p, 'ab') as out: out.write(b'abc')
        elif mode == 'rewrite-before-open':
            with real_open(p, 'wb') as out: out.write(b'x' * len(data))
            os.utime(p, ns=(1_000_000_000, 1_000_000_000))
        return Wrapped(real_open(path, *args, **kwargs))

    monkeypatch.setattr(Path, 'open', opening)
    if mode == 'observe':
        value = intake.snapshot(p.parent, p.name, max_bytes=1000000)
        assert value.data == data and value.digest == sha256(data).hexdigest()
        assert requested == [len(data) + 1]
    else:
        with pytest.raises(intake.IntakeError):
            intake.snapshot(p.parent, p.name, max_bytes=1000000)
        if mode in ('grow-before-open', 'rewrite-before-open'):
            assert requested == []
        else:
            assert requested == [len(data) + 1]


def test_native_change_time_drift(source, monkeypatch):
    p, _ = source
    changes = iter((1, 2))
    monkeypatch.setattr(intake, 'stream_change_time', lambda stream: next(changes), raising=False)
    with pytest.raises(intake.IntakeError, match='changed during read'):
        intake.snapshot(p.parent, p.name)


@pytest.mark.parametrize('limit_offset', [0, 1, 128])
def test_exact_unchanged_bytes(source, limit_offset):
    p, data = source
    value = intake.snapshot(p.parent, p.name, max_bytes=len(data) + limit_offset)
    assert value.manifest() == {'sha256': sha256(data).hexdigest(),
                                'mime': 'text/plain', 'size': len(data)}
    assert p.read_bytes() == data
