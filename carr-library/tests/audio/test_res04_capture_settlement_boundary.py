"""Cancellation at header/immutable-reader boundaries cannot account a take.

Use real PCM files, the existing capture controller and verified reader;
substitute only the capture process and inject deterministic control requests.
"""
from contextlib import contextmanager
from types import SimpleNamespace
import wave
import pytest
from carr_library.audio import recording as rec


@pytest.mark.parametrize('rate', [16000, 24000, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('frames', [0, 1, 101, 257])
@pytest.mark.parametrize('boundary', ['header-close', 'reader-close'])
def test_cancelled_segment_is_not_accounted(tmp_path, monkeypatch, rate, channels, frames, boundary):
    service = object.__new__(rec.RecordingService)
    service._engine_hash = 'runtime'
    service._validate_root = lambda: None
    options = rec.RecordingOptions(max_seconds=1, sample_rate=rate, channels=channels)
    flags = SimpleNamespace(cancel=False, stop=False)
    progress, audio_calls, notices, acquisitions = [], [], [], []
    original_reader = rec.verified_reader
    original_open = wave.open
    original_audio = service._audio
    depth = 0

    @contextmanager
    def reader(path, **kwargs):
        nonlocal depth
        depth += 1
        try:
            with original_reader(path, **kwargs) as stream:
                yield stream
        finally:
            depth -= 1
        if boundary == 'reader-close' and depth == 0:
            flags.cancel = True

    @contextmanager
    def header(file, mode=None):
        with original_open(file, mode) as stream:
            yield stream
        if boundary == 'header-close' and mode == 'rb':
            flags.cancel = True

    def capture(path, **kwargs):
        acquisitions.append(path)
        with original_open(str(path), 'wb') as writer:
            writer.setparams((channels, 2, rate, 0, 'NONE', 'PCM'))
            writer.writeframes(b'\x11\x22' * channels * frames)
        flags.stop = True

    def audio(*args):
        audio_calls.append(args)
        return original_audio(*args)

    monkeypatch.setattr(rec, 'verified_reader', reader)
    monkeypatch.setattr(rec.wave, 'open', header)
    monkeypatch.setattr(rec, 'run_process', capture)
    monkeypatch.setattr(service, '_command', lambda device, path, *args, **kwargs: path, raising=False)
    monkeypatch.setattr(service, '_audio', audio)
    staged = tmp_path / 'capture.wav'
    with pytest.raises(rec.AudioCancelled):
        service._capture_segments(SimpleNamespace(backend='dshow'), staged, options,
            lambda: flags.stop, lambda: flags.cancel, progress.append, lambda: False,
            lambda state: notices.append(state.state), None, 'runtime',
            lambda path, cancelled: 'runtime')
    assert len(acquisitions) == 1
    assert not progress and 'finalizing' not in notices and not staged.exists()
    assert acquisitions[0].exists(), 'Cancellation must precede segment accounting or removal'
    assert len(audio_calls) == (1 if boundary == 'reader-close' and frames else 0)
