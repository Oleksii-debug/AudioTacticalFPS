"""Independent review: real changed WAV bytes despite colliding metadata."""
import os
import pytest
from carr_library.audio import jobs
from carr_library.audio import kx47_named_voice as named
from carr_library import native_file_metadata
from tests.audio.test_res01_named_openvoice_output_authority import (
    local_voice, at_publication_boundary, write_pcm,
)

@pytest.fixture
def colliding_metadata(monkeypatch):
    creation = {}
    monkeypatch.setattr(jobs, 'identity_timestamp_ns', lambda info:
        creation.setdefault((info.st_dev, info.st_ino), info.st_ctime_ns))
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 123456789)
    monkeypatch.setattr(named, 'stream_change_time', lambda stream: 123456789)

def mutate_real_bytes(path):
    before = path.stat()
    identity = jobs.file_identity(before)
    original = path.read_bytes()
    write_pcm(path, sample=b'\x21\x22')
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.read_bytes() != original
    assert jobs.file_identity(path.stat()) == identity
    with jobs.verified_reader(path) as stream:
        assert native_file_metadata.stream_change_time(stream) == 123456789
    return False

@pytest.mark.parametrize('volume', [1, .5])
@pytest.mark.parametrize('boundary', ['after-reader-close', 'publisher-admission', 'post-flush'])
@pytest.mark.parametrize('stop', [False, True])
def test_exact_admitted_bytes_and_primary_stop(local_voice, tmp_path, monkeypatch,
        colliding_metadata, volume, boundary, stop):
    engine, stages = local_voice
    primary = InterruptedError('Independent requested Stop')
    def action(path):
        mutate_real_bytes(path)
        if stop:
            raise primary
        return False
    cancelled, events = at_publication_boundary(engine, stages, volume, boundary, monkeypatch, action)
    target = tmp_path / 'take.wav'
    expected = InterruptedError if stop else (RuntimeError, ValueError)
    with pytest.raises(expected) as caught:
        engine.synthesize('Тест', target, voice=engine.voice_id, language='uk',
                          volume=volume, cancelled=cancelled)
    if stop:
        assert caught.value is primary
    else:
        assert 'changed' in str(caught.value)
    assert len(events) == 1
    assert not target.exists()
    assert not stages[0].parent.exists()

@pytest.mark.parametrize('volume', [1, .5])
def test_unchanged_bytes_with_colliding_metadata_remain_usable(local_voice, tmp_path,
        colliding_metadata, volume):
    engine, stages = local_voice
    target = tmp_path / 'take.wav'
    assert engine.synthesize('Тест', target, voice=engine.voice_id, language='uk', volume=volume) == target
    assert named._wave_info(target)['frames'] == 2400
    assert not stages[0].parent.exists()
