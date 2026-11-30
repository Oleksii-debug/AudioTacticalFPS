from dataclasses import asdict
from copy import deepcopy
import pytest
from carr_library.audio import recording


def _receipt(version, frames, completion, last_reason):
    identity = 'a' * 32
    options = recording.RecordingOptions(max_seconds=1, sample_rate=24000)
    runtime_key = 'runtime_sha256' if version == 3 else 'ffmpeg_sha256'
    backend = 'winmm' if version == 3 else 'dshow'
    value = {'schema': f'carr-recording/{version}', 'id': identity,
        'filename': identity + '.wav', 'title': 'Контрольний запис',
        'created': '2026-11-30T00:00:00+00:00',
        'source': {'kind': 'microphone', 'backend': backend, 'device_id': 'b' * 64, 'name': 'Input'},
        runtime_key: 'c' * 64, 'limits': asdict(options), 'completion': completion,
        'audio': {'sha256': 'd' * 64, 'size_bytes': 44 + frames * 2,
                  'sample_rate': 24000, 'channels': 1, 'frames': frames,
                  'sample_width': 2, 'duration_seconds': frames / 24000}}
    if version != 1:
        value.update(timeline=recording._FRAME_NOTICE,
            segments=[{'start_frame': 0, 'frames': 100, 'pcm_sha256': 'e' * 64, 'ended_by': 'paused'},
                      {'start_frame': 100, 'frames': frames - 100, 'pcm_sha256': 'f' * 64,
                       'ended_by': last_reason}],
            monitoring={'enabled': False, 'output_identity': None, 'submitted_frames': 0, 'dropped_frames': 0})
    return value


@pytest.mark.parametrize('version', [2, 3])
@pytest.mark.parametrize('frames,completion,last_reason', [
    (200, 'duration-limit', 'duration-limit'),
    (24000, 'duration-limit', 'paused'),
    (24000, 'device-ended', 'device-ended'),
    (24000, 'stopped', 'paused'),
    (200, 'stopped', 'device-ended'),
    (200, 'device-ended', 'stopped'),
    (200, 'duration-limit', 'paused'),
])
def test_controlled_completion_rejects_impossible_state(version, frames, completion, last_reason):
    value = _receipt(version, frames, completion, last_reason)
    before = deepcopy(value)
    with pytest.raises(ValueError, match='completion'):
        recording.validate_recording_receipt(value)
    assert value == before


@pytest.mark.parametrize('version', [2, 3])
@pytest.mark.parametrize('frames,completion,last_reason', [
    (200, 'stopped', 'stopped'),
    (200, 'device-ended', 'device-ended'),
    (200, 'stopped', 'paused'),
    (200, 'device-ended', 'paused'),
    (24000, 'duration-limit', 'duration-limit'),
    (24000, 'stopped', 'stopped'),
])
def test_controlled_completion_accepts_reachable_state(version, frames, completion, last_reason):
    value = _receipt(version, frames, completion, last_reason)
    before = deepcopy(value)
    assert recording.validate_recording_receipt(value) == before
    assert value == before


def test_legacy_duration_tolerance_unchanged():
    value = _receipt(1, 23900, 'duration-limit', None)
    assert recording.validate_recording_receipt(value) == value
