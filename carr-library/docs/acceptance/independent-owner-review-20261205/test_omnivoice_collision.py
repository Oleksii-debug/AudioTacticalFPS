"""Independent exact-source content and Stop checks for three OmniVoice paths."""
import os
import pytest
from carr_library import native_file_metadata
from carr_library.audio import jobs, kx47_omnivoice as omni, omnivoice_avx2 as avx2
from tests.audio.test_omnivoice_output_authority import (
    voice_case, at_boundary, enrolled, runtime, runtimes, local_toolkit, write_pcm,
)

@pytest.fixture
def collision(monkeypatch):
    creation = {}
    monkeypatch.setattr(jobs, 'identity_timestamp_ns', lambda info:
        creation.setdefault((info.st_dev, info.st_ino), info.st_ctime_ns))
    for module in (native_file_metadata, omni, avx2):
        monkeypatch.setattr(module, 'stream_change_time', lambda stream: 987654321)

def mutate(path):
    before = path.stat()
    identity = jobs.file_identity(before)
    original = path.read_bytes()
    write_pcm(path, sample=b'\x21\x22')
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.read_bytes() != original
    assert jobs.file_identity(path.stat()) == identity
    with jobs.verified_reader(path) as stream:
        assert native_file_metadata.stream_change_time(stream) == 987654321
    return False

@pytest.mark.parametrize('volume', [1, .5])
@pytest.mark.parametrize('boundary', ['after-reader-close', 'publisher-admission', 'post-flush'])
@pytest.mark.parametrize('stop', [False, True])
def test_exact_omni_bytes_or_primary_stop(voice_case, tmp_path, monkeypatch,
        collision, volume, boundary, stop):
    primary = InterruptedError('Independent OmniVoice Stop')
    def action(path):
        mutate(path)
        if stop:
            raise primary
        return False
    cancelled, events = at_boundary(voice_case, volume, boundary, monkeypatch, action)
    target = tmp_path / 'take.wav'
    with pytest.raises(InterruptedError if stop else (RuntimeError, ValueError)) as caught:
        voice_case.render(target, volume=volume, cancelled=cancelled)
    if stop:
        assert caught.value is primary
    else:
        assert 'changed' in str(caught.value)
    assert len(events) == 1 and not target.exists()
    assert not voice_case.stages[0].parent.exists()

@pytest.mark.parametrize('volume', [1, .5])
def test_unchanged_omni_bytes(voice_case, tmp_path, collision, volume):
    target = tmp_path / 'take.wav'
    assert voice_case.render(target, volume=volume) == target
    assert omni._wave_info(target)['frames'] == 2400
    assert not voice_case.stages[0].parent.exists()
