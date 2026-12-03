"""Synthetic capture backends; real immutable PCM/receipt publication boundary."""
from hashlib import sha256
from types import SimpleNamespace
import struct
import wave

import pytest
from carr_library.audio import recording
from carr_library.audio.capture_types import AudioError
from tests.audio.test_res04_recording_reopen import mutate, RATES, VERSIONS, CHANNELS, IDENTITY


def prepared_capture(tmp_path, monkeypatch, version, rate, channels):
    service = recording.RecordingService(tmp_path)
    options = recording.RecordingOptions(max_seconds=1, sample_rate=rate, channels=channels)
    device = SimpleNamespace(backend='winmm' if version == 3 else 'dshow', id='b' * 64, name='Synthetic device')
    service._engine_hash = 'c' * 64
    stage = tmp_path / 'capture-stage'
    stage.mkdir()
    reservation = SimpleNamespace(bind_runtime=lambda path: None, release_runtime=lambda: None,
                                  staging=lambda: stage)
    monkeypatch.setattr(service, '_capture_runtime', lambda device: (tmp_path/'runtime', lambda path, cancel: service._engine_hash), raising=False)
    first = struct.pack('<h', 1234) * channels * 17
    second = struct.pack('<h', -2345) * channels * 240
    def write(path):
        with wave.open(str(path), 'wb') as writer:
            writer.setparams((channels, 2, rate, 257, 'NONE', 'not compressed'))
            writer.writeframes(first + second)
    def capture_segments(device, staged, *args):
        write(staged)
        return 'stopped', dict(segments=[dict(start_frame=0, frames=17, pcm_sha256=sha256(first).hexdigest(), ended_by='paused'),
                                         dict(start_frame=17, frames=240, pcm_sha256=sha256(second).hexdigest(), ended_by='stopped')],
                               monitoring=dict(enabled=False, output_identity=None, submitted_frames=0, dropped_frames=0),
                               timeline=recording._FRAME_NOTICE)
    def run_process(command, **kwargs):
        write(command)
        return SimpleNamespace(stopped=True)
    monkeypatch.setattr(service, '_capture_segments', capture_segments, raising=False)
    monkeypatch.setattr(service, '_command', lambda device, staged, *args: staged, raising=False)
    monkeypatch.setattr(recording, 'run_process', run_process)
    def capture(cancelled=lambda: False):
        return service._capture(IDENTITY, device, 'Recording test', options, lambda: False,
                                cancelled, None, reservation,
                                pause_requested=(lambda: False) if version == 2 else None)
    return service, capture, service.root/(IDENTITY+'.json'), service.root/(IDENTITY+'.wav')


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('version', VERSIONS)
@pytest.mark.parametrize('channels', CHANNELS)
@pytest.mark.parametrize('target', ['receipt', 'pcm'])
@pytest.mark.parametrize('mode', ['overwrite', 'replace'])
def test_capture_publication_settles_receipt_and_pcm(tmp_path, monkeypatch, version, rate, channels, target, mode):
    service, capture, marker, output = prepared_capture(tmp_path, monkeypatch, version, rate, channels)
    real_publish = recording.atomic_json
    attempted = []
    def publish_then_mutate(path, value):
        result = real_publish(path, value)
        attempted.append(mutate(marker if target == 'receipt' else output, mode))
        return result
    monkeypatch.setattr(recording, 'atomic_json', publish_then_mutate)
    rejected = False
    try:
        value = capture()
    except AudioError:
        rejected = True
    assert len(attempted) == 1
    assert output.exists() and marker.exists(), 'Never erase published material on a late verification failure'
    assert rejected or attempted == [False], 'Capture acknowledged a changed retained WAV or receipt'
    if not rejected:
        assert service.get(IDENTITY) == value


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('version', VERSIONS)
@pytest.mark.parametrize('channels', CHANNELS)
def test_capture_publication_late_cancel_preserves_original(tmp_path, monkeypatch, version, rate, channels):
    service, capture, marker, output = prepared_capture(tmp_path, monkeypatch, version, rate, channels)
    real_publish = recording.atomic_json
    stopped = False
    def publish_then_cancel(path, value):
        nonlocal stopped
        result = real_publish(path, value)
        stopped = True
        return result
    monkeypatch.setattr(recording, 'atomic_json', publish_then_cancel)
    value = capture(cancelled=lambda: stopped)
    assert stopped and marker.exists() and output.exists()
    assert service.get(IDENTITY) == value
    assert value['audio']['frames'] == 257
