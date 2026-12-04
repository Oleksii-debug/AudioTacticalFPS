"""A corrupt chunk does not authorize quarantine of a newly published component."""
import hashlib
import json
import os
import wave

import pytest

from carr_library.audio import jobs


KEY = 'b' * 64


def make_cache(tmp_path, *, corrupt=True, companion=False):
    cache = jobs.ChunkCache(tmp_path / 'cache')
    wav = cache.root / (KEY + '.wav')
    with wave.open(str(wav), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16000)
        stream.writeframes(b'\x00\x00' * 32)
    digest = hashlib.sha256(wav.read_bytes()).hexdigest()
    receipt = cache.root / (KEY + '.json')
    receipt.write_text(json.dumps({
        'schema_version': 1, 'key': KEY, 'sha256': '0' * 64 if corrupt else digest,
        'size': wav.stat().st_size, 'frames': 32, 'sample_rate': 16000,
        'channels': 1, 'companions': [],
    }) + '\n', encoding='utf-8')
    mid = cache.root / (KEY + '.mid')
    if companion:
        mid.write_bytes(b'old companion')
    return cache, wav, receipt, mid


@pytest.mark.parametrize('change', ['wav', 'receipt', 'new_companion', 'removed_companion'])
def test_corrupt_hash_cannot_quarantine_changed_inventory(tmp_path, monkeypatch, change):
    cache, wav, receipt, mid = make_cache(tmp_path, companion=change == 'removed_companion')
    actual_hash = jobs.sha256_file
    before = {}
    calls = []

    def hash_then_change(path, **kwargs):
        digest = actual_hash(path, **kwargs)
        calls.append(path)
        if change in ('wav', 'receipt'):
            target = wav if change == 'wav' else receipt
            replacement = tmp_path / 'replacement'
            replacement.write_bytes(b'independent replacement')
            os.replace(replacement, target)
        elif change == 'new_companion':
            mid.write_bytes(b'independent companion')
        else:
            mid.unlink()
        before.update({p: p.read_bytes() for p in (wav, receipt, mid) if p.exists()})
        return digest

    monkeypatch.setattr(jobs, 'sha256_file', hash_then_change)
    with pytest.raises(RuntimeError, match='changed during verification'):
        cache.get(KEY)
    assert calls == [wav]
    assert {p: p.read_bytes() for p in (wav, receipt, mid) if p.exists()} == before
    assert not (cache.root / 'quarantine').exists()


def test_stable_corruption_still_quarantines(tmp_path):
    cache, wav, receipt, _ = make_cache(tmp_path)
    originals = sorted([wav.read_bytes(), receipt.read_bytes()])
    assert cache.get(KEY) is None
    assert not wav.exists() and not receipt.exists()
    assert sorted(p.read_bytes() for p in (cache.root / 'quarantine').iterdir()) == originals


def test_stable_interrupted_companion_still_quarantines(tmp_path):
    cache = jobs.ChunkCache(tmp_path / 'cache')
    mid = cache.root / (KEY + '.mid')
    mid.write_bytes(b'interrupted publication')
    assert cache.get(KEY) is None
    assert not mid.exists()
    assert [p.read_bytes() for p in (cache.root / 'quarantine').iterdir()] == [b'interrupted publication']


def test_valid_chunk_is_reused_without_quarantine(tmp_path):
    cache, wav, receipt, _ = make_cache(tmp_path, corrupt=False)
    before = (wav.read_bytes(), receipt.read_bytes())
    path, record = cache.get(KEY)
    assert path == wav and record['sha256'] == hashlib.sha256(before[0]).hexdigest()
    assert (wav.read_bytes(), receipt.read_bytes()) == before
    assert not (cache.root / 'quarantine').exists()
