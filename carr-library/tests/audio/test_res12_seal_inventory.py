"""Admission of the actual published inventory at immutable receipt commit."""
import os
import wave

import pytest

from carr_library.audio import jobs


KEY = 'a' * 64


def fixture(tmp_path):
    source = tmp_path / 'input.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 16000, 64, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x00' * 64)
    source.with_suffix('.mid').write_bytes(b'original companion')
    cache = jobs.ChunkCache(tmp_path / 'cache')
    return source, cache


@pytest.mark.parametrize('point', ['payload', 'receipt_stage'])
@pytest.mark.parametrize('change', ['replacement', 'same_inode', 'extra'])
def test_seal_rejects_changed_published_inventory(tmp_path, monkeypatch, point, change):
    source, cache = fixture(tmp_path)
    target = cache.root / (KEY + '.wav')
    companion = cache.root / (KEY + '.mid')
    extra = cache.root / (KEY + '.music.json')
    receipt = cache.root / (KEY + '.json')
    originals = [source.read_bytes(), source.with_suffix('.mid').read_bytes()]
    observed = []

    def mutate():
        assert target.is_file() and companion.is_file()
        if change == 'replacement':
            stage = tmp_path / 'replacement.wav'
            stage.write_bytes(target.read_bytes())
            os.replace(stage, target)
            changed = target
        elif change == 'same_inode':
            before = companion.stat()
            companion.write_bytes(b'X' * before.st_size)
            os.utime(companion, ns=(before.st_atime_ns, before.st_mtime_ns))
            changed = companion
        else:
            extra.write_bytes(b'foreign companion')
            changed = extra
        observed.append((changed, changed.read_bytes(), changed.stat().st_ino))

    if point == 'payload':
        real = jobs.publish_new

        def publish(*args, **kwargs):
            result = real(*args, **kwargs)
            if args[1] == target:
                mutate()
            return result

        monkeypatch.setattr(jobs, 'publish_new', publish)
    else:
        real = jobs._admit_json_stage

        def admit(*args, **kwargs):
            result = real(*args, **kwargs)
            mutate()
            return result

        monkeypatch.setattr(jobs, '_admit_json_stage', admit)

    with pytest.raises(RuntimeError, match='[Ii]nventory|[Cc]ompanion'):
        cache.seal(KEY, source, companions=('.mid',))
    assert len(observed) == 1
    changed, data, inode = observed[0]
    assert changed.read_bytes() == data and changed.stat().st_ino == inode
    assert target.is_file() and companion.is_file()
    assert not receipt.exists()
    assert not list(cache.root.glob('.checkpoint-*'))
    assert not list(cache.root.glob('.publish-*'))
    assert cache.used == jobs.storage_bytes(cache.root)
    assert [source.read_bytes(), source.with_suffix('.mid').read_bytes()] == originals


def test_seal_rejects_mutation_during_receipt_commit(tmp_path, monkeypatch):
    source, cache = fixture(tmp_path)
    target = cache.root / (KEY + '.wav')
    receipt = cache.root / (KEY + '.json')
    real = jobs.atomic_json

    def commit(*args, **kwargs):
        real(*args, **kwargs)
        target.write_bytes(b'X' * target.stat().st_size)

    monkeypatch.setattr(jobs, 'atomic_json', commit)
    with pytest.raises(RuntimeError, match='[Ii]nventory'):
        cache.seal(KEY, source, companions=('.mid',))
    assert receipt.is_file() and target.is_file()
    assert jobs.ChunkCache(cache.root).get(KEY) is None
    assert any(p.read_bytes() == b'X' * source.stat().st_size
               for p in (cache.root / 'quarantine').iterdir())


def test_unchanged_inventory_commits_and_is_reusable(tmp_path):
    source, cache = fixture(tmp_path)
    result = cache.seal(KEY, source, companions=('.mid',))
    assert jobs.ChunkCache(cache.root).get(KEY) == result
    assert result[0].read_bytes() == source.read_bytes()
