"""A Stop before receipt commit cannot erase a competing committed inventory."""
import hashlib
import wave

import pytest

from carr_library.audio import jobs


KEY = 'e' * 64


def identity(path):
    stat = path.stat()
    return hashlib.sha256(path.read_bytes()).hexdigest(), stat.st_ino, stat.st_mtime_ns


@pytest.mark.parametrize('point', ['payload', 'stage'])
@pytest.mark.parametrize('foreign', [False, True])
def test_stop_at_receipt_boundary(tmp_path, monkeypatch, point, foreign):
    source = tmp_path / 'source.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 16000, 64, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x00' * 64)
    companion = source.with_suffix('.mid')
    companion.write_bytes(b'synthetic companion')
    before = [identity(source), identity(companion)]
    # Obtain an independently produced, valid receipt for the same payload.
    donor = jobs.ChunkCache(tmp_path / 'donor')
    donor.seal(KEY, source, companions=('.mid',))
    donor_receipt = (donor.root / (KEY + '.json')).read_bytes()

    stopped = False
    cache = jobs.ChunkCache(tmp_path / 'cache', cancelled=lambda: stopped)
    target = cache.root / (KEY + '.wav')
    target_companion = cache.root / (KEY + '.mid')
    receipt = cache.root / (KEY + '.json')
    observed = []

    def stop():
        nonlocal stopped
        assert target.is_file() and target_companion.is_file()
        if foreign:
            receipt.write_bytes(donor_receipt)
            observed.append(tuple(identity(p) for p in (target, target_companion, receipt)))
        else:
            observed.append(None)
        stopped = True

    if point == 'payload':
        original = jobs.publish_new

        def publish(*args, **kwargs):
            result = original(*args, **kwargs)
            if args[1] == target:
                stop()
            return result

        monkeypatch.setattr(jobs, 'publish_new', publish)
    else:
        original = jobs._admit_json_stage

        def admit(*args, **kwargs):
            result = original(*args, **kwargs)
            stop()
            return result

        monkeypatch.setattr(jobs, '_admit_json_stage', admit)

    with pytest.raises(jobs.RenderCancelled):
        cache.seal(KEY, source, companions=('.mid',))
    assert len(observed) == 1
    assert [identity(source), identity(companion)] == before
    assert not list(cache.root.glob('.checkpoint-*'))
    assert not list(cache.root.glob('.publish-*'))
    assert cache.used == jobs.storage_bytes(cache.root)
    restarted = jobs.ChunkCache(cache.root)
    if foreign:
        assert tuple(identity(p) for p in (target, target_companion, receipt)) == observed[0]
        assert restarted.get(KEY)[0] == target
        assert tuple(identity(p) for p in (target, target_companion, receipt)) == observed[0]
    else:
        assert not list(cache.root.iterdir())
        assert restarted.get(KEY) is None
