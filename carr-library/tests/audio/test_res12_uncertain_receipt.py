"""A visible but unconfirmed cache receipt must not lose its payload."""
import errno
import hashlib
from pathlib import Path
import wave

import pytest
from carr_library.audio import jobs


def make_wave(path):
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16000)
        stream.writeframes(b'\x11\x00' * 160)


def identity(path):
    return (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_ino,
            path.stat().st_mtime_ns)


@pytest.mark.parametrize('companion', [False, True])
def test_receipt_sync_failure_preserves_reusable_chunk(tmp_path, monkeypatch, companion):
    source = tmp_path / 'дубль.wav'
    make_wave(source)
    companions = ('.music.json',) if companion else ()
    if companion:
        source.with_suffix('.music.json').write_text('{"cue":1}')
    root = tmp_path / 'cache'
    cache = jobs.ChunkCache(root)
    key = 'a' * 64
    receipt = root / (key + '.json')
    original = jobs._sync_directory
    def sync(path):
        if Path(path) == root and receipt.exists():
            raise OSError(errno.ENOSPC, 'injected sync failure after receipt rename')
        return original(path)
    with monkeypatch.context() as patch:
        patch.setattr(jobs, '_sync_directory', sync)
        with pytest.raises(OSError) as exc:
            cache.seal(key, source, companions=companions)
        assert exc.value.errno == errno.ENOSPC
    assert receipt.exists()
    paths = [root / (key + '.wav'), receipt]
    if companion:
        paths.append(root / (key + '.music.json'))
    assert all(p.exists() for p in paths)
    before = [identity(p) for p in paths]
    restarted = jobs.ChunkCache(root)
    result = restarted.get(key)
    assert result is not None
    assert result[1]['sha256'] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert [identity(p) for p in paths] == before
    assert cache.used == restarted.used == sum(p.stat().st_size for p in paths)


def test_pre_receipt_failure_cleans_uncommitted_payload(tmp_path, monkeypatch):
    source = tmp_path / 'source.wav'
    make_wave(source)
    source.with_suffix('.music.json').write_text('{}')
    root = tmp_path / 'cache'
    cache = jobs.ChunkCache(root)
    key = 'b' * 64
    def fail(*args, **kwargs):
        raise OSError(errno.ENOSPC, 'injected failure before receipt publication')
    with monkeypatch.context() as patch:
        patch.setattr(jobs, 'atomic_json', fail)
        with pytest.raises(OSError):
            cache.seal(key, source, companions=('.music.json',))
    assert list(root.iterdir()) == []
    assert cache.used == 0
    cache.seal(key, source, companions=('.music.json',))
    assert jobs.ChunkCache(root).get(key) is not None


def test_stop_before_receipt_cleans_uncommitted_payload(tmp_path, monkeypatch):
    source = tmp_path / 'source.wav'
    make_wave(source)
    root = tmp_path / 'cache'
    stopped = False
    cache = jobs.ChunkCache(root, cancelled=lambda: stopped)
    original = jobs.publish_new
    def publish(*args, **kwargs):
        nonlocal stopped
        ownership = original(*args, **kwargs)
        stopped = True
        return ownership
    before = identity(source)
    with monkeypatch.context() as patch:
        patch.setattr(jobs, 'publish_new', publish)
        with pytest.raises(jobs.RenderCancelled):
            cache.seal('c' * 64, source)
    assert list(root.iterdir()) == []
    assert cache.used == 0
    assert identity(source) == before
    restarted = jobs.ChunkCache(root)
    assert restarted.used == 0
    assert restarted.get('c' * 64) is None
    restarted.seal('c' * 64, source)
    assert restarted.get('c' * 64) is not None
    assert identity(source) == before


def test_invalid_visible_receipt_is_not_accepted(tmp_path, monkeypatch):
    source = tmp_path / 'source.wav'
    make_wave(source)
    root = tmp_path / 'cache'
    cache = jobs.ChunkCache(root)
    key = 'd' * 64
    def corrupt(path, value, **kwargs):
        Path(path).write_bytes(b'invalid JSON')
        raise OSError(errno.EIO, 'injected receipt failure')
    with monkeypatch.context() as patch:
        patch.setattr(jobs, 'atomic_json', corrupt)
        with pytest.raises(OSError):
            cache.seal(key, source)
    assert (root / (key + '.wav')).exists()
    restarted = jobs.ChunkCache(root)
    assert restarted.get(key) is None
    retained = list((root / 'quarantine').iterdir())
    assert len(retained) == 2
    assert restarted.used == sum(p.stat().st_size for p in retained)
