"""Fault injection at the existing ChunkCache receipt/rollback boundary."""
import errno
from pathlib import Path
import wave

import pytest

from carr_library.audio import jobs


KEY = 'a' * 64


def _fixture(tmp_path):
    source = tmp_path / 'source.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16000)
        stream.writeframes(b'\x00\x00' * 64)
    companion = source.with_suffix('.mid')
    companion.write_bytes(b'synthetic companion')
    cache = jobs.ChunkCache(tmp_path / 'cache')
    return source, companion, cache


def test_precommit_rollback_continues_and_preserves_enospc(tmp_path, monkeypatch):
    source, companion, cache = _fixture(tmp_path)
    source_digest = jobs.sha256_file(source)
    companion_digest = jobs.sha256_file(companion)
    primary = OSError(errno.ENOSPC, 'injected receipt write failure')
    retained = cache.root / (KEY + '.mid')
    audio = cache.root / (KEY + '.wav')
    receipt = cache.root / (KEY + '.json')
    unlink = Path.unlink

    def fail_receipt(*args, **kwargs):
        raise primary

    def fail_one_unlink(self, *args, **kwargs):
        if self == retained:
            raise OSError(errno.EIO, 'injected rollback failure')
        return unlink(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(jobs, 'atomic_json', fail_receipt)
        patch.setattr(Path, 'unlink', fail_one_unlink)
        with pytest.raises(OSError) as exc:
            cache.seal(KEY, source, companions=('.mid',))
        assert exc.value is primary
        assert any('rollback also failed' in note for note in primary.__notes__)
        assert retained.is_file()
        assert not audio.exists()
        assert not receipt.exists()
        assert cache.used == jobs.storage_bytes(cache.budget_root)

    assert jobs.sha256_file(source) == source_digest
    assert jobs.sha256_file(companion) == companion_digest
    assert cache.get(KEY) is None  # Existing quarantine path admits the retry.
    target, metadata = cache.seal(KEY, source, companions=('.mid',))
    assert jobs.sha256_file(target) == metadata['sha256'] == source_digest
    assert cache.get(KEY)[1] == metadata


@pytest.mark.parametrize('published', [False, True])
def test_accounting_error_does_not_replace_receipt_failure(tmp_path, monkeypatch, published):
    source, _, cache = _fixture(tmp_path)
    primary = OSError(errno.ENOSPC, 'injected receipt failure')
    atomic_json = jobs.atomic_json
    storage_bytes = jobs.storage_bytes
    failed = False

    def fail_receipt(path, value, **kwargs):
        nonlocal failed
        if published:
            atomic_json(path, value, **kwargs)
        failed = True
        raise primary

    def fail_accounting(root, **kwargs):
        if failed:
            raise OSError(errno.EIO, 'injected accounting failure')
        return storage_bytes(root, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(jobs, 'atomic_json', fail_receipt)
        patch.setattr(jobs, 'storage_bytes', fail_accounting)
        with pytest.raises(OSError) as exc:
            cache.seal(KEY, source)
        assert exc.value is primary
        assert any('storage accounting also failed' in note for note in primary.__notes__)

    receipt = cache.root / (KEY + '.json')
    audio = cache.root / (KEY + '.wav')
    assert receipt.exists() is published
    assert audio.exists() is published
    if published:
        target, metadata = cache.get(KEY)
    else:
        assert cache.get(KEY) is None
        target, metadata = cache.seal(KEY, source)
    assert jobs.sha256_file(target) == metadata['sha256'] == jobs.sha256_file(source)
    assert cache.get(KEY)[1] == metadata


def test_stop_remains_primary_after_rollback_error(tmp_path, monkeypatch):
    source, _, cache = _fixture(tmp_path)
    primary = jobs.RenderCancelled('injected Stop at receipt boundary')
    audio = cache.root / (KEY + '.wav')
    unlink = Path.unlink

    def stop_receipt(*args, **kwargs):
        raise primary

    def fail_unlink(self, *args, **kwargs):
        if self == audio:
            raise PermissionError(errno.EACCES, 'injected rollback failure')
        return unlink(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(jobs, 'atomic_json', stop_receipt)
        patch.setattr(Path, 'unlink', fail_unlink)
        with pytest.raises(jobs.RenderCancelled) as exc:
            cache.seal(KEY, source)
        assert exc.value is primary
        assert any('rollback also failed' in note for note in primary.__notes__)
    assert audio.is_file()
    assert not (cache.root / (KEY + '.json')).exists()
    assert cache.get(KEY) is None
    target, metadata = cache.seal(KEY, source)
    assert jobs.sha256_file(target) == metadata['sha256']
