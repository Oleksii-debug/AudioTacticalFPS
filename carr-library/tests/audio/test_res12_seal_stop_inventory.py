"""Stop cannot authorize erasure of a same-inode edit to a published payload."""
import os
import wave

import pytest

from carr_library.audio import jobs


KEY = 'b' * 64


@pytest.mark.parametrize('point', ['payload', 'receipt_stage'])
@pytest.mark.parametrize('change', ['same_inode', 'replacement'])
def test_stop_preserves_edited_companion(tmp_path, monkeypatch, point, change):
    source = tmp_path / 'input.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 16000, 64, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x00' * 64)
    original_companion = source.with_suffix('.mid')
    original_companion.write_bytes(b'original companion')
    originals = [source.read_bytes(), original_companion.read_bytes()]
    stopped = False
    cache = jobs.ChunkCache(tmp_path / 'cache', cancelled=lambda: stopped)
    target = cache.root / (KEY + '.wav')
    companion = cache.root / (KEY + '.mid')
    receipt = cache.root / (KEY + '.json')
    changed = []

    def edit_and_stop():
        nonlocal stopped
        assert target.is_file() and companion.is_file()
        before = companion.stat()
        data = b'X' * before.st_size
        if change == 'same_inode':
            companion.write_bytes(data)
            os.utime(companion, ns=(before.st_atime_ns, before.st_mtime_ns))
        else:
            stage = tmp_path / 'replacement.mid'
            stage.write_bytes(data)
            os.replace(stage, companion)
        changed.append((data, companion.stat().st_ino))
        stopped = True

    if point == 'payload':
        real = jobs.publish_new

        def publish(*args, **kwargs):
            result = real(*args, **kwargs)
            if args[1] == target:
                edit_and_stop()
            return result

        monkeypatch.setattr(jobs, 'publish_new', publish)
    else:
        real = jobs._admit_json_stage

        def admit(*args, **kwargs):
            result = real(*args, **kwargs)
            edit_and_stop()
            return result

        monkeypatch.setattr(jobs, '_admit_json_stage', admit)

    with pytest.raises(jobs.RenderCancelled):
        cache.seal(KEY, source, companions=('.mid',))
    assert len(changed) == 1
    assert companion.exists(), 'Stop erased edited payload.'
    assert (companion.read_bytes(), companion.stat().st_ino) == changed[0]
    assert not target.exists() and not receipt.exists()
    assert not list(cache.root.glob('.checkpoint-*'))
    assert not list(cache.root.glob('.publish-*'))
    assert cache.used == jobs.storage_bytes(cache.root)
    assert [source.read_bytes(), original_companion.read_bytes()] == originals
    stopped = False
    assert jobs.ChunkCache(cache.root).get(KEY) is None
    assert any(p.read_bytes() == changed[0][0]
               for p in (cache.root / 'quarantine').iterdir())
