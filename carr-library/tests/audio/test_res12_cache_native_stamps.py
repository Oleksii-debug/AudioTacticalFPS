"""Cache lookup must not accept or quarantine timestamp-preserving late writes."""
import hashlib
import json
import os
import wave

import pytest

from carr_library.audio import jobs


KEY = 'a' * 64


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _seed(tmp_path):
    cache = jobs.ChunkCache(tmp_path / 'cache')
    wav = cache.root / (KEY + '.wav')
    with wave.open(str(wav), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(8000)
        stream.writeframes(b'\x01\x00' * 32)
    companion = cache.root / (KEY + '.mid')
    companion.write_bytes(b'synthetic companion')
    meta = cache.root / (KEY + '.json')
    receipt = {'schema_version': 1, 'key': KEY, 'size': wav.stat().st_size,
               'sha256': _digest(wav), 'frames': 32, 'sample_rate': 8000,
               'channels': 1, 'companions': [{'name': companion.name,
                   'size': companion.stat().st_size, 'sha256': _digest(companion)}]}
    meta.write_text(json.dumps(receipt), encoding='utf-8')
    return cache, wav, companion, meta


def _mutate(path):
    stamp = path.stat()
    data = path.read_bytes()
    path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert path.stat().st_size == stamp.st_size
    assert path.stat().st_mtime_ns == stamp.st_mtime_ns


@pytest.mark.parametrize('point', ['wav', 'companion', 'receipt'])
def test_cache_refuses_late_change(tmp_path, monkeypatch, point):
    cache, wav, companion, meta = _seed(tmp_path)
    chosen = {'wav': wav, 'companion': companion, 'receipt': meta}[point]
    sha256_file, read_json = jobs.sha256_file, jobs.read_json
    changed = False

    def hash_then_change(path, **kwargs):
        nonlocal changed
        result = sha256_file(path, **kwargs)
        if path == chosen and not changed:
            _mutate(path)
            changed = True
        return result

    def read_then_change(path, **kwargs):
        nonlocal changed
        result = read_json(path, **kwargs)
        if path == chosen and not changed:
            _mutate(path)
            changed = True
        return result

    monkeypatch.setattr(jobs, 'sha256_file', hash_then_change)
    monkeypatch.setattr(jobs, 'read_json', read_then_change)
    with pytest.raises(RuntimeError, match='changed'):
        cache.get(KEY)
    assert changed
    assert all(path.is_file() for path in (wav, companion, meta))
    assert not (cache.root / 'quarantine').exists()


def test_cache_unchanged_hit(tmp_path):
    cache, wav, companion, meta = _seed(tmp_path)
    path, receipt = cache.get(KEY)
    assert path == wav
    assert receipt['sha256'] == _digest(wav)


def test_cache_known_corruption_is_quarantined(tmp_path):
    cache, wav, companion, meta = _seed(tmp_path)
    _mutate(companion)
    assert cache.get(KEY) is None
    assert not any(path.exists() for path in (wav, companion, meta))
    assert len(list((cache.root / 'quarantine').iterdir())) == 3
