"""Actual synthetic PCM geometry and amplitude warnings, not acoustic qualification."""
from array import array
import random
import sys
import wave

import pytest
from carr_library.audio.ffmpeg import measure_peak
from carr_library.audio.voice_profiles import quality_warnings
from carr_library.audio.kx47_voice_profile import _read_wav

RATE = 8000


def pcm(path, frames, pattern, *, channels=1):
    samples = array('h', pattern * frames)
    if sys.byteorder != 'little':
        samples.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, RATE, frames, 'NONE', 'not compressed'))
        stream.writeframes(samples.tobytes())
    return path


@pytest.mark.parametrize('frames,pattern,channels,peak,expected', [
    (3*RATE, [0], 1, 0, ('silent_reference',)),
    (3*RATE, [327], 1, 327, ('quiet_reference',)),
    (3*RATE, [328], 1, 328, ()),
    (3*RATE, [32767], 1, 32767, ('clipped_reference',)),
    (3*RATE, [-32768], 1, 32768, ('clipped_reference',)),
    (3*RATE, [32766], 1, 32766, ()),
    (3*RATE-1, [4000], 1, 4000, ('short_reference',)),
    (3*RATE, [4000], 1, 4000, ()),
    (3*RATE-1, [200, -32768], 2, 32768,
     ('clipped_reference', 'short_reference', 'stereo_reference')),
], ids=['silence','quiet','above-quiet','positive-clip','negative-clip','under-clip',
        'short','three-seconds','stereo-second-channel'])
def test_actual_pcm_quality(tmp_path, frames, pattern, channels, peak, expected):
    path = pcm(tmp_path / 'референс.wav', frames, pattern, channels=channels)
    info = measure_peak(path)
    assert info == dict(peak=peak/32768, clipped=peak>=32767, frames=frames,
                        sample_rate=RATE, channels=channels, duration_seconds=frames/RATE)
    assert quality_warnings(info) == expected


def test_deterministic_noise_peak_is_measured(tmp_path):
    rng = random.Random(2026)
    samples = [rng.randint(-6000, 6000) for _ in range(3*RATE)]
    path = pcm(tmp_path / 'noise.wav', 1, samples)
    info = measure_peak(path)
    assert info['frames'] == 3*RATE
    assert info['peak'] == max(map(abs, samples))/32768
    assert info['clipped'] is False
    # Peak and duration alone cannot qualify speech or identify background noise.
    warnings = quality_warnings(info)
    assert not {'silent_reference', 'quiet_reference', 'clipped_reference', 'short_reference'} & set(warnings)


@pytest.mark.parametrize('frames,accepted', [(11999,False),(12000,True),(480000,True),(480001,False)])
def test_real_openvoice_duration_boundaries(tmp_path, frames, accepted):
    path = pcm(tmp_path / 'duration.wav', frames, [4000])
    if accepted:
        _read_wav(path, minimum=1.5, maximum=60)
    else:
        with pytest.raises(ValueError):
            _read_wav(path, minimum=1.5, maximum=60)


def test_truncated_pcm_rejected_by_both_routes(tmp_path):
    path = pcm(tmp_path / 'truncated.wav', 3*RATE, [1000])
    path.write_bytes(path.read_bytes()[:-1])
    with pytest.raises(ValueError):
        measure_peak(path)
    with pytest.raises(ValueError):
        _read_wav(path, minimum=1.5, maximum=60)
