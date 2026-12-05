"""Late cache hits must bind contents even with colliding filesystem timestamps."""
import os

import pytest

from carr_library import native_file_metadata
from carr_library.audio import jobs
from tests.audio.test_res12_cache_native_stamps import KEY, _seed, _mutate


def _colliding_stamps(monkeypatch):
    file_identity = jobs.file_identity
    monkeypatch.setattr(jobs, 'file_identity', lambda info: (*file_identity(info)[:-1], 0))
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 0)
    # Force the Windows settlement route also on POSIX, where the regression
    # masks ctime instead of claiming native NTFS timestamp behavior.
    monkeypatch.setattr(jobs, '_needs_final_cache_digest', lambda: True, raising=False)


def _change_receipt(path):
    stamp = path.stat()
    raw = path.read_bytes()
    changed = raw.replace(b'"frames": 32', b'"frames": 33')
    assert changed != raw and len(changed) == len(raw)
    path.write_bytes(changed)
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert path.stat().st_mtime_ns == stamp.st_mtime_ns


@pytest.mark.parametrize('point', ['wav', 'companion', 'receipt'])
@pytest.mark.parametrize('boundary', ['after-read', 'stop-callback'])
def test_colliding_stamp_cache_never_returns_changed_hit(tmp_path, monkeypatch, point, boundary):
    cache, wav, companion, meta = _seed(tmp_path)
    _colliding_stamps(monkeypatch)
    selected = {'wav': wav, 'companion': companion, 'receipt': meta}[point]
    sha256_file, read_json = jobs.sha256_file, jobs.read_json
    changed = False
    ready = False

    def change():
        nonlocal changed
        if not changed:
            (_change_receipt if selected == meta else _mutate)(selected)
            changed = True

    def hash_then_change(path, **kwargs):
        nonlocal ready
        result = sha256_file(path, **kwargs)
        if boundary == 'after-read' and path == selected:
            change()
        if path == companion:
            ready = True
        return result

    def read_then_change(path, **kwargs):
        result = read_json(path, **kwargs)
        if boundary == 'after-read' and path == selected:
            change()
        return result

    def stopped():
        if boundary == 'stop-callback' and ready:
            change()
        return False

    monkeypatch.setattr(jobs, 'sha256_file', hash_then_change)
    monkeypatch.setattr(jobs, 'read_json', read_then_change)
    cache.cancelled = stopped
    with pytest.raises(RuntimeError, match='changed'):
        cache.get(KEY)
    assert changed
    assert all(path.is_file() for path in (wav, companion, meta))
    assert not (cache.root / 'quarantine').exists()


def test_colliding_stamp_unchanged_hit_still_reuses_cache(tmp_path, monkeypatch):
    cache, wav, companion, meta = _seed(tmp_path)
    _colliding_stamps(monkeypatch)
    before = {p: p.read_bytes() for p in (wav, companion, meta)}
    assert cache.get(KEY)[0] == wav
    assert cache.get(KEY)[0] == wav
    assert {p: p.read_bytes() for p in before} == before
    assert not (cache.root / 'quarantine').exists()


@pytest.mark.skipif(os.name != 'nt', reason='Native Windows write-sharing contract')
def test_windows_lease_blocks_writes_and_releases_after_hit(tmp_path, monkeypatch):
    cache, wav, companion, meta = _seed(tmp_path)
    sha256_file = jobs.sha256_file
    attempts = []

    def hash_with_conflict(path, **kwargs):
        if 'cancelled' not in kwargs:
            for member in (wav, companion, meta):
                with pytest.raises(OSError):
                    with member.open('r+b'):
                        pass
                attempts.append(member)
        return sha256_file(path, **kwargs)

    monkeypatch.setattr(jobs, 'sha256_file', hash_with_conflict)
    assert cache.get(KEY)[0] == wav
    assert len(attempts) == 6
    # A successful hit releases all extra native handles.
    for member in (wav, companion, meta):
        with member.open('r+b'):
            pass
