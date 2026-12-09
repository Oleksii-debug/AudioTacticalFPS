"""Real abrupt child-process death at immutable chunk publication boundaries."""
import hashlib
import multiprocessing
import os
import wave

import pytest

from carr_library.audio import jobs


KEY = 'f' * 64
EXIT_CODE = 79


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def identity(path):
    info = path.stat()
    return digest(path), info.st_ino, info.st_mtime_ns


def _crash_worker(root, source, boundary):
    cache = jobs.ChunkCache(root)
    if boundary in ('companion', 'payload'):
        real = jobs.publish_new
        suffix = '.mid' if boundary == 'companion' else '.wav'

        def publish(*args, **kwargs):
            result = real(*args, **kwargs)
            if args[1].name == KEY + suffix:
                os._exit(EXIT_CODE)
            return result

        jobs.publish_new = publish
    elif boundary == 'stage':
        real = jobs._admit_json_stage

        def admit(*args, **kwargs):
            real(*args, **kwargs)
            os._exit(EXIT_CODE)

        jobs._admit_json_stage = admit
    elif boundary == 'committed':
        real = jobs.atomic_json

        def publish_receipt(*args, **kwargs):
            real(*args, **kwargs)
            os._exit(EXIT_CODE)

        jobs.atomic_json = publish_receipt
    else:
        raise AssertionError(boundary)

    cache.seal(KEY, source, companions=('.mid',))
    raise AssertionError('Expected abrupt termination was not reached.')


@pytest.mark.parametrize('boundary', ['companion', 'payload', 'stage', 'committed'])
def test_native_process_death_at_receipt_boundary(tmp_path, boundary):
    root = tmp_path / 'cache'
    source = tmp_path / 'source.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 16000, 64, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x00' * 64)
    companion = source.with_suffix('.mid')
    companion.write_bytes(b'local synthetic companion')
    originals = [identity(source), identity(companion)]

    # spawn exercises a fresh interpreter on both Windows and Linux. os._exit
    # bypasses Python cleanup and unwinding; this is not a power-loss test.
    child = multiprocessing.get_context('spawn').Process(
        target=_crash_worker, args=(root, source, boundary))
    child.start()
    try:
        child.join(30)
        if child.is_alive():
            child.kill()
            child.join(10)
            pytest.fail('Abrupt-exit worker did not terminate.')
        assert child.exitcode == EXIT_CODE
    finally:
        if child.is_alive():
            child.kill()
            child.join(10)
        child.close()

    target = root / (KEY + '.wav')
    target_companion = root / (KEY + '.mid')
    receipt = root / (KEY + '.json')
    assert target_companion.is_file()
    assert target.is_file() == (boundary != 'companion')
    assert receipt.is_file() == (boundary == 'committed')
    assert not list(root.glob('.publish-*'))
    stages = list(root.glob('.checkpoint-*'))
    assert len(stages) == (1 if boundary == 'stage' else 0)
    stage_identities = [identity(p) for p in stages]

    restarted = jobs.ChunkCache(root)
    assert restarted.used == jobs.storage_bytes(root)
    before = {p.name: identity(p) for p in root.iterdir() if p.is_file()}
    resumed = restarted.get(KEY)
    retries = 0
    if resumed is None:
        retries += 1
        quarantined = list((root / 'quarantine').iterdir())
        expected = [digest(companion)]
        if boundary != 'companion':
            expected.append(digest(source))
        assert sorted(digest(p) for p in quarantined) == sorted(expected)
        assert [identity(p) for p in stages] == stage_identities
        resumed = restarted.seal(KEY, source, companions=('.mid',))
    assert retries == (0 if boundary == 'committed' else 1)
    assert resumed[0] == target
    assert resumed[1]['sha256'] == digest(source)
    assert resumed[1]['companions'][0]['sha256'] == digest(companion)
    assert target.read_bytes() == source.read_bytes()
    assert target_companion.read_bytes() == companion.read_bytes()
    assert restarted.used == jobs.storage_bytes(root)

    # Reopen again: no repeated publication of an already accepted chunk.
    final = {p.name: identity(p) for p in root.iterdir() if p.is_file()}
    assert jobs.ChunkCache(root).get(KEY) == resumed
    assert {p.name: identity(p) for p in root.iterdir() if p.is_file()} == final
    if boundary == 'committed':
        assert final == before
        assert not (root / 'quarantine').exists()
    assert [identity(p) for p in stages] == stage_identities
    assert [identity(source), identity(companion)] == originals
