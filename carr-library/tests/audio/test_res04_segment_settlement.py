"""Exercise the real pause/resume segment controller and immutable PCM join.

Only the microphone/process and runtime identity are substituted; all WAV
parsing, capture validation, filesystem readers, PCM joining and hashes are real.
"""
from hashlib import sha256
from types import SimpleNamespace
import os
import struct
import wave

import pytest
from carr_library.audio import recording
from carr_library.audio.capture_types import AudioCancelled
from carr_library.audio.ffmpeg import wav_info

RATES = (16000, 24000, 44100, 48000)
CHANNELS = (1, 2)
COUNTS = (1, 17, 257)


def write_pcm(path, rate, channels, count, value):
    frame = struct.pack('<h', value) + (struct.pack('<h', -value) if channels == 2 else b'')
    data = frame * count
    with wave.open(str(path), 'wb') as writer:
        writer.setparams((channels, 2, rate, count, 'NONE', 'PCM'))
        writer.writeframes(data)
    return data


def controlled(tmp_path, monkeypatch, rate, channels, count, mode):
    service = recording.RecordingService(tmp_path)
    options = recording.RecordingOptions(max_seconds=1, sample_rate=rate, channels=channels)
    service._engine_hash = 'b' * 64
    staged = tmp_path / 'take.wav'
    state = dict(paused=False, stopped=False, cancelled=False)
    opened, notices, samples, progress = [], [], [], []
    monkeypatch.setattr(service, '_command', lambda device, path, *args, **kwargs: path, raising=False)

    def process(path, **kwargs):
        opened.append(path)
        n = len(opened)
        frames = (0 if mode == 'empty-first' else count) if n == 1 else count + 3
        samples.append(write_pcm(path, rate, channels, frames, 1000 * n))
        kwargs['progress'](frames / rate)
        if n == 1:
            state['paused'] = True
            assert kwargs['stop_requested']()
        else:
            state['stopped'] = True
            assert kwargs['stop_requested']()

    def notice(event):
        notices.append(event)
        if event.state == 'paused':
            state['paused'] = False
            if mode == 'stop-paused':
                state['stopped'] = True
            if mode == 'cancel-paused':
                state['cancelled'] = True

    monkeypatch.setattr(recording, 'run_process', process)

    def run():
        return service._capture_segments(SimpleNamespace(backend='dshow'), staged, options,
            lambda: state['stopped'], lambda: state['cancelled'], progress.append,
            lambda: state['paused'], notice, None, tmp_path / 'runtime',
            lambda path, cancel: service._engine_hash)
    return service, staged, opened, notices, samples, progress, run


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('channels', CHANNELS)
@pytest.mark.parametrize('count', COUNTS)
@pytest.mark.parametrize('mode', ['resume', 'empty-first', 'stop-paused', 'cancel-paused'])
def test_controlled_segment_join(tmp_path, monkeypatch, rate, channels, count, mode):
    service, staged, opened, notices, samples, progress, run = controlled(
        tmp_path, monkeypatch, rate, channels, count, mode)
    if mode == 'cancel-paused':
        with pytest.raises(AudioCancelled):
            run()
        assert len(opened) == 1 and not staged.exists()
        return
    completion, extra = run()
    assert completion == 'stopped'
    assert len(opened) == (1 if mode == 'stop-paused' else 2)
    assert any(event.state == 'paused' for event in notices)
    assert notices[-1].state == 'finalizing'
    assert progress == sorted(progress)
    expected = b''.join(samples)
    info = wav_info(staged)
    assert (info.rate, info.channels, info.frames) == (rate, channels, len(expected) // (2 * channels))
    with staged.open('rb') as stream:
        stream.seek(info.data_offset)
        assert stream.read(len(expected)) == expected
    pos = 0
    for part, data in zip(extra['segments'], [data for data in samples if data], strict=True):
        assert part['start_frame'] == pos
        assert part['frames'] == len(data) // (2 * channels)
        assert part['pcm_sha256'] == sha256(data).hexdigest()
        pos += part['frames']
    assert extra['segments'][-1]['ended_by'] == ('paused' if mode == 'stop-paused' else 'stopped')
    assert extra['monitoring'] == dict(enabled=False, output_identity=None, submitted_frames=0, dropped_frames=0)


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('channels', CHANNELS)
@pytest.mark.parametrize('count', COUNTS)
@pytest.mark.parametrize('mutation', ['resize', 'rewrite', 'replace'])
def test_segment_preflight_and_audio_validation_are_one_snapshot(tmp_path, monkeypatch, rate, channels, count, mutation):
    service, staged, opened, notices, samples, progress, run = controlled(
        tmp_path, monkeypatch, rate, channels, count, 'resume')
    original_audio = service._audio
    attempted = []

    def mutate_before_audio(path, options, cancelled):
        if not attempted:
            try:
                if mutation == 'replace':
                    replacement = path.with_suffix('.replacement')
                    write_pcm(replacement, rate, channels, count, 2222)
                    os.replace(replacement, path)
                else:
                    write_pcm(path, rate, channels, count + (mutation == 'resize'), 2222)
            except OSError:
                attempted.append(False)  # Native Windows reader prevented the write.
            else:
                attempted.append(True)
        return original_audio(path, options, cancelled)

    monkeypatch.setattr(service, '_audio', mutate_before_audio)
    rejected = False
    try:
        run()
    except (OSError, ValueError, RuntimeError):
        rejected = True
    assert attempted, 'Mutation hook was not exercised'
    if attempted[0]:
        assert rejected and len(opened) == 1 and not staged.exists(), 'Changed segment reached the next microphone acquisition'
    else:
        assert not rejected and len(opened) == 2 and staged.exists()


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('channels', CHANNELS)
@pytest.mark.parametrize('count', COUNTS)
@pytest.mark.parametrize('mode', ['existing-output', 'cancel-before-join'])
def test_join_never_replaces_existing_take_or_starts_cancelled_take(tmp_path, rate, channels, count, mode):
    service = recording.RecordingService(tmp_path)
    options = recording.RecordingOptions(max_seconds=1, sample_rate=rate, channels=channels)
    part = tmp_path / 'segment-000.wav'
    data = write_pcm(part, rate, channels, count, 1000)
    audio = service._audio(part, options, lambda: False)
    staged = tmp_path / 'take.wav'
    if mode == 'existing-output':
        previous = write_pcm(staged, rate, channels, count + 1, 2000)
        original = staged.read_bytes()
        with pytest.raises(FileExistsError):
            service._join_segments([(part, audio, 'stopped')], staged, options, lambda: False)
        assert staged.read_bytes() == original
        assert previous != data
    else:
        with pytest.raises(AudioCancelled):
            service._join_segments([(part, audio, 'stopped')], staged, options, lambda: True)
        assert not staged.exists()
    assert service._audio(part, options, lambda: False) == audio
