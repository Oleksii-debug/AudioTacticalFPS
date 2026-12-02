"""Measure music/studio PCM under a continuous input lease and cancellation."""
from array import array
import math
from pathlib import Path
import shutil
import sys
import wave

import pytest
from carr_library.audio import ffmpeg as audio, jobs
from carr_library import native_file_metadata


def write_pcm(path, *, frames=48000, amplitude=4000, rate=24000):
    values = array('h', (int(amplitude * math.sin(2 * math.pi * 440 * n / rate))
                         for n in range(frames) for _ in range(2)))
    if sys.byteorder != 'little':
        values.byteswap()
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(2)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(values.tobytes())
    return path


@pytest.mark.parametrize('kind', ['peak', 'loudness'])
def test_cancelled_before_any_file_access(tmp_path, monkeypatch, kind):
    def forbidden(*args, **kwargs):
        pytest.fail('A stopped measurement inspected a file')
    monkeypatch.setattr(audio, 'regular_file', forbidden)
    kw = {'ffmpeg': 'unused'} if kind == 'loudness' else {}
    with pytest.raises(jobs.RenderCancelled):
        getattr(audio, 'measure_' + kind)(tmp_path / 'unused.wav', cancelled=lambda: True, **kw)


@pytest.mark.parametrize('kind', ['peak', 'loudness'])
def test_admission_and_measurement_share_native_freshness(tmp_path, monkeypatch, kind):
    source = write_pcm(tmp_path / 'music.wav')
    clock = [1]
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: clock[0])
    old = audio.wav_info
    def admit(path, **kwargs):
        result = old(path, **kwargs)
        # Simulate a change immediately after the inner preflight lease closes.
        # Ordinary stat stays identical; the native freshness witness changes.
        clock[0] += 1
        return result
    monkeypatch.setattr(audio, 'wav_info', admit)
    monkeypatch.setattr(audio, 'run_ffmpeg', lambda *args, **kwargs:
                        '{"input_i":"-18","input_tp":"-1","input_lra":"0"}')
    kw = {'ffmpeg': 'unused'} if kind == 'loudness' else {}
    with pytest.raises(RuntimeError, match='changed'):
        getattr(audio, 'measure_' + kind)(source, **kw)


def test_loudness_native_freshness_through_process(tmp_path, monkeypatch):
    source = write_pcm(tmp_path / 'music.wav')
    clock = [1]
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: clock[0])
    def run(*args, **kwargs):
        clock[0] += 1
        return '{"input_i":"-18","input_tp":"-1","input_lra":"0"}'
    monkeypatch.setattr(audio, 'run_ffmpeg', run)
    with pytest.raises(RuntimeError, match='changed'):
        audio.measure_loudness(source, ffmpeg='unused')


def test_loudness_stop_after_process(tmp_path, monkeypatch):
    source = write_pcm(tmp_path / 'music.wav')
    stopped = [False]
    def run(*args, **kwargs):
        stopped[0] = True
        return '{"input_i":"-18","input_tp":"-1","input_lra":"0"}'
    monkeypatch.setattr(audio, 'run_ffmpeg', run)
    with pytest.raises(jobs.RenderCancelled):
        audio.measure_loudness(source, ffmpeg='unused', cancelled=lambda: stopped[0])


@pytest.mark.parametrize('amplitude', [0, 4000, 12000, 32767])
@pytest.mark.parametrize('rate', [24000, 48000])
def test_native_music_measurement(tmp_path, amplitude, rate):
    binary = shutil.which('ffmpeg')
    if not binary:
        pytest.skip('Requires installed FFmpeg')
    source = write_pcm(tmp_path / 'музика.wav', frames=rate * 2, amplitude=amplitude, rate=rate)
    original = source.read_bytes()
    peak = audio.measure_peak(source)
    loudness = audio.measure_loudness(source, ffmpeg=Path(binary))
    assert peak['frames'] == rate * 2 and peak['sample_rate'] == rate and peak['channels'] == 2
    assert abs(peak['peak'] - amplitude / 32768) < .001
    assert peak['clipped'] == (amplitude == 32767)
    if amplitude == 0:
        assert loudness['integrated_lufs'] is None and loudness['true_peak_dbfs'] is None
    else:
        assert math.isfinite(loudness['integrated_lufs']) and math.isfinite(loudness['true_peak_dbfs'])
    assert source.read_bytes() == original
