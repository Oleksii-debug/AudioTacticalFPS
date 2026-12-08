"""Calibrated FFmpeg input measurements: channel energy and intersample peaks."""
from array import array
import hashlib
import math
import shutil
import subprocess
import sys
import wave

import pytest
from carr_library.audio.loudness_measurement import parse_loudnorm_input


def _measure(path, binary, rate, frames, channels, values):
    sample_peak = max(abs(value) for value in values) / 32768
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, frames, 'NONE', 'PCM'))
        stream.writeframes(values.tobytes())
    with wave.open(str(path), 'rb') as stream:
        assert (stream.getnframes(), stream.getframerate(), stream.getnchannels()) == (frames, rate, channels)
    before = hashlib.sha256(path.read_bytes()).digest()
    result = subprocess.run([binary, '-hide_banner', '-nostats', '-i', str(path),
        '-af', 'loudnorm=I=-18:TP=-1:LRA=11:print_format=json', '-f', 'null', '-'],
        capture_output=True, text=True, check=True, timeout=30)
    measured = parse_loudnorm_input(result.stderr)
    assert hashlib.sha256(path.read_bytes()).digest() == before
    return measured, 20 * math.log10(sample_peak)


@pytest.fixture
def binary():
    value = shutil.which('ffmpeg')
    if not value:
        pytest.skip('Requires actual local FFmpeg.')
    return value


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('layout', ['mono', 'dual', 'left', 'opposite'])
def test_calibrated_channel_energy_and_gain(tmp_path, binary, rate, layout):
    channels = 1 if layout == 'mono' else 2
    active_channels = 2 if layout in ('dual', 'opposite') else 1
    frames = rate * 3
    readings = []
    for amplitude in (4096, 8192):
        values = array('h')
        for i in range(frames):
            value = round(amplitude * math.sin(2 * math.pi * 1000 * i / rate))
            values.extend((value,) if channels == 1 else
                          (value, value if layout == 'dual' else -value if layout == 'opposite' else 0))
        measured, sample_peak = _measure(tmp_path / f'{amplitude}.wav', binary, rate, frames, channels, values)
        peak = 20 * math.log10(amplitude / 32768)
        # At 1 kHz, K weighting and the BS.1770 offset approximately cancel.
        expected_lufs = peak + 10 * math.log10(active_channels / 2)
        assert measured['integrated_lufs'] == pytest.approx(expected_lufs, abs=.30)
        # Allow modest boundary overshoot in low-rate resampling.
        assert measured['true_peak_dbfs'] == pytest.approx(peak, abs=.35)
        assert measured['true_peak_dbfs'] >= sample_peak - .10
        assert measured['loudness_range_lu'] == pytest.approx(0, abs=.10)
        readings.append(measured)
        print(rate, layout, amplitude, measured)
    for field in ('integrated_lufs', 'true_peak_dbfs'):
        assert readings[1][field] - readings[0][field] == pytest.approx(20 * math.log10(2), abs=.10)


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
def test_true_peak_is_not_pcm_sample_peak(tmp_path, binary, rate):
    # Fs/4 with a pi/4 phase has no sample at the continuous sine crest.
    # A short linear edge ramp removes the abrupt-start overshoot ambiguity.
    frames, amplitude = rate * 2, 8192
    values = array('h', (round(amplitude * math.sin(math.pi * i / 2 + math.pi / 4)
        * min(1, i / (rate * .05), (frames - 1 - i) / (rate * .05))) for i in range(frames)))
    measured, sample_peak = _measure(tmp_path / 'intersample.wav', binary, rate, frames, 1, values)
    assert sample_peak == pytest.approx(20 * math.log10(amplitude / 32768 / math.sqrt(2)), abs=.02)
    assert measured['true_peak_dbfs'] == pytest.approx(20 * math.log10(amplitude / 32768), abs=.35)
    assert measured['true_peak_dbfs'] - sample_peak > 2.5
    assert measured['integrated_lufs'] is not None
    print(rate, sample_peak, measured)


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('ratio', [2, 4])
@pytest.mark.parametrize('channels', [1, 2])
def test_calibrated_nonzero_loudness_range(tmp_path, binary, rate, ratio, channels):
    # Two equal-length stationary plateaus leave enough 3-second windows at
    # both levels for the 10th/95th percentiles used by EBU loudness range.
    # Both plateaus are far above the absolute and relative gates.
    seconds = 9
    loud = array('h', (round(8192 * math.sin(2 * math.pi * 1000 * i / rate))
                      for i in range(rate)))
    quiet = array('h', (round(v / ratio) for v in loud))
    values = array('h')
    for plateau in (quiet, loud):
        if channels == 1:
            values.extend(plateau * seconds)
        else:
            stereo = array('h', (sample for v in plateau for sample in (v, v)))
            values.extend(stereo * seconds)
    measured, sample_peak = _measure(tmp_path / 'dynamic.wav', binary, rate,
        rate * seconds * 2, channels, values)
    expected_lra = 20 * math.log10(ratio)
    assert measured['loudness_range_lu'] == pytest.approx(expected_lra, abs=.30)
    expected_peak = 20 * math.log10(8192 / 32768)
    assert measured['true_peak_dbfs'] == pytest.approx(expected_peak, abs=.35)
    assert measured['true_peak_dbfs'] >= sample_peak - .10
    # Integrated loudness uses gated overlapping blocks, not the raw
    # arithmetic mean of the two plateau energies. Test the independent
    # physical bounds here; stationary LUFS calibration is tested above.
    loud_lufs = expected_peak + 10 * math.log10(channels / 2)
    assert loud_lufs - expected_lra + .5 < measured['integrated_lufs'] < loud_lufs - .5
    print(rate, ratio, channels, measured)


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('channels', [1, 2])
def test_absolute_loudness_gate_retains_finite_peak(tmp_path, binary, rate, channels):
    # The low-level tone is below the -70 LUFS absolute gate even in stereo.
    # Its physical peak remains finite; silence and inaudibility are distinct.
    for amplitude in (4, 32):
        period = array('h', (round(amplitude * math.sin(2 * math.pi * 1000 * i / rate))
                             for i in range(rate)))
        values = array('h', (sample for v in period for sample in (v,) * channels)) * 4
        measured, sample_peak = _measure(tmp_path / f'gate-{amplitude}.wav', binary, rate,
                                         rate * 4, channels, values)
        assert measured['true_peak_dbfs'] == pytest.approx(sample_peak, abs=1.5)
        assert measured['loudness_range_lu'] == pytest.approx(0, abs=.10)
        if amplitude == 4:
            assert measured['integrated_lufs'] is None
        else:
            expected = 20 * math.log10(amplitude / 32768) + 10 * math.log10(channels / 2)
            assert measured['integrated_lufs'] == pytest.approx(expected, abs=.60)
        print(rate, channels, amplitude, measured)


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize('channels', [1, 2])
def test_relative_loudness_gate_excludes_quiet_sections(tmp_path, binary, rate, channels):
    # A quiet plateau is above the absolute gate but 30 dB below the main tone.
    # Compare against a separately measured stationary reference, not a raw
    # average over all samples. Transition windows may contribute to the gate.
    main = array('h', (round(8192 * math.sin(2 * math.pi * 1000 * i / rate))
                       for i in range(rate)))
    quiet = array('h', (round(v / 32) for v in main))
    def seconds(period, count):
        # Ramp programme edges so low-rate interpolation transients do not
        # dominate the comparison of stationary peaks.
        ramp = rate // 20
        values = period * count
        for i in range(ramp):
            gain = i / ramp
            values[i] = round(values[i] * gain)
            values[-1-i] = round(values[-1-i] * gain)
        return array('h', (sample for v in values for sample in (v,) * channels))
    reference, _ = _measure(tmp_path / 'reference.wav', binary, rate, rate * 9,
                            channels, seconds(main, 9))
    low, _ = _measure(tmp_path / 'quiet.wav', binary, rate, rate * 9,
                      channels, seconds(quiet, 9))
    assert low['integrated_lufs'] is not None
    assert reference['integrated_lufs'] - low['integrated_lufs'] == pytest.approx(20 * math.log10(32), abs=.15)
    for name, prefix in [('quiet', seconds(quiet, 9)), ('silence', array('h', [0]) * (9 * rate * channels))]:
        measured, _ = _measure(tmp_path / f'mixed-{name}.wav', binary, rate, rate * 18,
                               channels, prefix + seconds(main, 9))
        assert measured['integrated_lufs'] == pytest.approx(reference['integrated_lufs'], abs=.35)
        assert measured['true_peak_dbfs'] == pytest.approx(reference['true_peak_dbfs'], abs=.10)
        # Three-second LRA windows span the transition; allow that edge,
        # but not a spurious 30 dB range from the excluded plateau.
        assert measured['loudness_range_lu'] < 3.0
        print(rate, channels, name, measured)


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
def test_positive_true_peak_with_unclipped_pcm(tmp_path, binary, rate):
    # Fs/4 with phase pi/4: all stored samples are within int16, while the
    # reconstructed waveform exceeds full scale. A sample-peak check alone
    # must not be mistaken for true-peak headroom.
    frames, amplitude = rate * 2, 36000
    values = array('h', (round(amplitude * math.sin(math.pi * i / 2 + math.pi / 4)
        * min(1, i / (rate * .05), (frames - 1 - i) / (rate * .05))) for i in range(frames)))
    measured, sample_peak = _measure(tmp_path / 'overload.wav', binary, rate, frames, 1, values)
    assert sample_peak < -2
    assert measured['true_peak_dbfs'] == pytest.approx(20 * math.log10(amplitude / 32768), abs=.35)
    assert measured['true_peak_dbfs'] > .4
    assert measured['integrated_lufs'] is not None
