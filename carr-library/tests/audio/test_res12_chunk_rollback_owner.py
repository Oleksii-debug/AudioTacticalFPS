"""Ownership boundaries of an interrupted cache publication."""
import errno
import os
import wave

import pytest

from carr_library.audio import jobs


KEY = 'b' * 64
FOREIGN = b'foreign bytes: never remove during this rollback'


def fixture(tmp_path):
    source = tmp_path / 'input.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16000)
        stream.writeframes(b'\x00\x00' * 64)
    source.with_suffix('.mid').write_bytes(b'original companion')
    cache = jobs.ChunkCache(tmp_path / 'cache')
    return source, cache


@pytest.mark.parametrize('suffix', ['.wav', '.mid'])
def test_rollback_preserves_replaced_component(tmp_path, monkeypatch, suffix):
    source, cache = fixture(tmp_path)
    destination = cache.root / (KEY + suffix)
    other = cache.root / (KEY + ('.mid' if suffix == '.wav' else '.wav'))
    moved = tmp_path / 'original-moved'
    primary = OSError(errno.ENOSPC, 'injected checkpoint failure')

    def replace_before_failure(*args, **kwargs):
        destination.rename(moved)
        destination.write_bytes(FOREIGN)
        raise primary

    monkeypatch.setattr(jobs, 'atomic_json', replace_before_failure)
    with pytest.raises(OSError) as exc:
        cache.seal(KEY, source, companions=('.mid',))
    assert exc.value is primary
    assert destination.read_bytes() == FOREIGN
    assert not other.exists()
    assert moved.read_bytes() == source.with_suffix(suffix).read_bytes()
    assert not (cache.root / (KEY + '.json')).exists()
    assert cache.used == jobs.storage_bytes(cache.budget_root)


def test_rollback_preserves_replaced_cache_directory(tmp_path, monkeypatch):
    source, cache = fixture(tmp_path)
    moved = tmp_path / 'old-cache'
    primary = OSError(errno.ENOSPC, 'injected checkpoint failure')

    def replace_parent(*args, **kwargs):
        cache.root.rename(moved)
        cache.root.mkdir()
        for suffix in ('.wav', '.mid'):
            (cache.root / (KEY + suffix)).write_bytes(FOREIGN)
        raise primary

    monkeypatch.setattr(jobs, 'atomic_json', replace_parent)
    with pytest.raises(OSError) as exc:
        cache.seal(KEY, source, companions=('.mid',))
    assert exc.value is primary
    for suffix in ('.wav', '.mid'):
        assert (cache.root / (KEY + suffix)).read_bytes() == FOREIGN
        assert (moved / (KEY + suffix)).read_bytes() == source.with_suffix(suffix).read_bytes()


def test_rollback_preserves_foreign_hardlink(tmp_path, monkeypatch):
    source, cache = fixture(tmp_path)
    audio = cache.root / (KEY + '.wav')
    moved = tmp_path / 'old-audio'
    foreign = tmp_path / 'foreign'
    foreign.write_bytes(FOREIGN)
    primary = OSError(errno.ENOSPC, 'injected checkpoint failure')

    def replace_with_link(*args, **kwargs):
        audio.rename(moved)
        os.link(foreign, audio)
        raise primary

    monkeypatch.setattr(jobs, 'atomic_json', replace_with_link)
    with pytest.raises(OSError) as exc:
        cache.seal(KEY, source)
    assert exc.value is primary
    assert audio.read_bytes() == foreign.read_bytes() == FOREIGN
    assert os.path.samefile(audio, foreign)
    assert moved.read_bytes() == source.read_bytes()


def test_rollback_preserves_foreign_output_after_write_conflict(tmp_path, monkeypatch):
    source, cache = fixture(tmp_path)
    audio = cache.root / (KEY + '.wav')
    companion = cache.root / (KEY + '.mid')
    moved = tmp_path / 'old-companion'
    publish = jobs.publish_new

    def conflict(source_path, destination, **kwargs):
        if destination == audio:
            companion.rename(moved)
            companion.write_bytes(FOREIGN)
            audio.write_bytes(FOREIGN)
        return publish(source_path, destination, **kwargs)

    monkeypatch.setattr(jobs, 'publish_new', conflict)
    with pytest.raises(FileExistsError):
        cache.seal(KEY, source, companions=('.mid',))
    assert audio.read_bytes() == companion.read_bytes() == FOREIGN
    assert moved.read_bytes() == source.with_suffix('.mid').read_bytes()
    assert not (cache.root / (KEY + '.json')).exists()
