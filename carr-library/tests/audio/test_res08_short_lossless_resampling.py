"""Exercise the shared short-interval resample recipe at the converter boundary."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import shutil
import struct
import subprocess
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import media_worker as worker


@pytest.mark.parametrize('rates', [(8000, 48000), (48000, 8000), (44100, 8000), (48000, 44100), (96000, 8000), (8000, 96000)])
@pytest.mark.parametrize('mapping', [(1, 2), (2, 1)])
@pytest.mark.parametrize('fmt', ['wav', 'flac', 'aiff'])
@pytest.mark.parametrize('frames', [1, 17, 63])
def test_short_lossless_resample(tmp_path, monkeypatch, rates, mapping, fmt, frames):
    source_rate, rate = rates
    source_channels, channels = mapping
    result, raw, expected, reference, command, source, original = convert(
        tmp_path, monkeypatch, source_rate, rate, source_channels, channels, fmt, frames)
    assert result['decoded_frames'] == expected
    assert len(raw) == expected * channels * 2
    actual = struct.unpack('<' + 'h' * (len(raw) // 2), raw)
    ideal = struct.unpack('<' + 'h' * (len(reference) // 2), reference)
    assert max(map(abs, actual)) > 100
    assert len(actual) == len(ideal)
    assert max(abs(a - b) for a, b in zip(actual, ideal)) <= 2
    assert command.count('-af') == 1
    assert source.read_bytes() == original


@pytest.mark.parametrize('fmt', ['wav', 'aiff', 'flac'])
@pytest.mark.parametrize('scenario', ['short', 'long'])
def test_short_lossless_wrong_extent_rejected(tmp_path, monkeypatch, fmt, scenario):
    with pytest.raises(ValueError, match='lossless audio differs from the expected PCM frame count'):
        convert(tmp_path, monkeypatch, 8000, 48000, 1, 1, fmt, 17, scenario)


@pytest.mark.parametrize('source_rate,rate,frames,fmt,width,index,container,expected,filter_used', [
    (8000, 8000, 1, 'wav', 2, 0, 'wav', 1, False),
    (8000, 48000, 63, 'wav', 2, 0, 'wav', 378, True),
    (8000, 48000, 64, 'wav', 2, 0, 'wav', None, False),
    (48000, 8000, 383, 'flac', 2, 0, 'wav', 64, True),
    (48000, 8000, 384, 'flac', 2, 0, 'wav', None, False),
    (96000, 8000, 1, 'aiff', 2, 0, 'wav', 1, True),
    (8000, 48000, 17, 'mp3', 2, 0, 'wav', None, False),
    (8000, 48000, 17, 'wav', 3, 0, 'wav', None, False),
    (8000, 48000, 17, 'wav', 2, 1, 'wav', None, False),
    (8000, 48000, 17, 'wav', 2, 0, 'aiff', None, False),
])
def test_resample_recipe_scope(tmp_path, source_rate, rate, frames, fmt, width, index, container, expected, filter_used):
    source = tmp_path / 'source.wav'
    with wave.open(str(source), 'wb') as w:
        w.setparams((1, width, source_rate, 0, 'NONE', 'not compressed'))
        w.writeframes(b'\x11' * (width * frames))
    preset = worker.ConversionPreset(format=fmt, sample_rate=rate, channels=1)
    count, options = worker.lossless_pcm_recipe(source, {'container': container, 'stream_index': index}, preset, cancelled=lambda: False)
    assert count == expected
    assert bool(options) is filter_used
    if filter_used:
        assert options[0] == '-af' and len(options) == 2
        assert f'atrim=end_sample={expected}' in options[1]



PROJECT_RATES = (8000, 16000, 22050, 24000, 44100, 48000, 96000)


@pytest.mark.parametrize('pair', [(a, b) for a in PROJECT_RATES for b in PROJECT_RATES if a != b])
@pytest.mark.parametrize('offset', [-1, 0, 1])
def test_resample_threshold_24bit(tmp_path, monkeypatch, pair, offset):
    source_rate, rate = pair
    minimum = 64 * ((source_rate + rate - 1) // rate)
    frames = minimum + offset
    # Balance formats and channel changes across all directed project rates.
    i, j = PROJECT_RATES.index(source_rate), PROJECT_RATES.index(rate)
    fmt = ('wav', 'flac', 'aiff')[(i + j + offset) % 3]
    source_channels, channels = (1, 2) if (i + j) % 2 else (2, 1)
    result, raw, expected, reference, command, source, original = convert(
        tmp_path, monkeypatch, source_rate, rate, source_channels, channels, fmt,
        frames, bits=24, signed=True)
    assert result['pcm_bits'] == 24
    assert result['decoded_frames'] > 0
    assert source.read_bytes() == original
    if offset < 0:
        assert command.count('-af') == 1
        assert result['decoded_frames'] == expected
    else:
        # Outside the short recipe, retain the native resampler, not an
        # unqualified global exact-duration policy. This is a threshold probe.
        assert '-af' not in command
        assert abs(result['decoded_frames'] - expected) <= 1
    actual = struct.unpack('<' + 'h' * (len(raw) // 2), raw)
    ideal = struct.unpack('<' + 'h' * (len(reference) // 2), reference)
    assert max(map(abs, actual)) > 100
    assert min(len(actual), len(ideal)) > 0
    assert max(abs(a - b) for a, b in zip(actual, ideal)) <= 2

def convert(tmp_path, monkeypatch, source_rate, rate, source_channels, channels, fmt, frames, fault=None, *, bits=16, signed=False):
    binary, probe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not binary or not probe:
        pytest.skip('local FFmpeg/FFprobe unavailable')
    job = tmp_path / 'job'; job.mkdir()
    stage = tmp_path / 'stage'; stage.mkdir()
    source = job / 'джерело.wav'; target = stage / ('результат.' + fmt)
    # Deterministic nonzero PCM in both channels, never private media.
    def sample(i, c):
        if signed:
            return 12000 if i in (0, frames - 1) else (i*1877 + c*3137) % 21001 - 10500
        return 7000 + (i*197 + c*71) % 4000
    data = b''.join(struct.pack('<h', sample(i, c))
                    for i in range(frames) for c in range(source_channels))
    def write(path, samples):
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((source_channels, 2, source_rate, 0, 'NONE', 'not compressed'))
            stream.writeframes(samples)
    write(source, data)
    original = source.read_bytes()
    expected = max(1, round(frames * rate / source_rate))
    calls = []
    preset = worker.ConversionPreset(format=fmt, sample_rate=rate, channels=channels, pcm_bits=bits)
    @contextmanager
    def processors(*args, **kwargs):
        yield binary, probe, ('test', 'test')
    def run(command, *, cancelled, budget, watch=(), progress=None):
        worker.check(cancelled)
        args = [str(x) for x in command]
        if args[0] == binary:
            args[1:1] = ['-filter_threads', '1']
        if args[0] == binary and '-progress' in args and Path(args[-1]) == target:
            calls.append(args[:])
            if fault:
                pos = args.index('-af') + 1
                args[pos] += (f',atrim=end_sample={expected - 1}' if fault == 'short' else ',apad=pad_len=7')
        result = subprocess.run(args, check=True, capture_output=True, timeout=30)
        worker.check(cancelled)
        return result
    monkeypatch.setattr(worker, 'processors', processors)
    monkeypatch.setattr(worker, '_run', run)
    monkeypatch.setattr(worker, 'output_name', lambda row: target.name)
    row = dict(retained=source.name, bytes=len(original), sha256=sha256(original).hexdigest(), preset=preset.to_dict(), container='wav', stream_index=0)
    definition = {'processor': {'ffmpeg_sha256': 'test', 'ffprobe_sha256': 'test'}}
    budget = SimpleNamespace(timeout=30, threads=1, max_alloc_bytes=64 * 1024**2)
    result = worker.convert_item(job, definition, row, stage, cancelled=lambda: False, budget=budget)
    assert len(calls) == 1 and not (stage / 'verification.wav').exists()
    assert result['sha256'] == sha256(target.read_bytes()).hexdigest()
    assert result['sample_rate'] == rate and result['channels'] == channels
    def decode(path):
        return subprocess.check_output([binary, '-v', 'error', '-threads', '1', '-filter_threads', '1', '-i', str(path), '-map', '0:a:0', '-ar', str(rate), '-ac', str(channels), '-c:a', 'pcm_s16le', '-f', 's16le', 'pipe:1'], timeout=30)
    raw = decode(target)
    # Independent reference, no filter recipe: extend physical source with
    # silence to the reviewed minimum, resample normally and crop in Python.
    minimum = 64 * ((source_rate + rate - 1) // rate)
    ref = tmp_path / 'reference.wav'
    write(ref, data + bytes(max(0, minimum - frames) * source_channels * 2))
    reference = decode(ref)[:expected * channels * 2]
    return result, raw, expected, reference, calls[0], source, original
