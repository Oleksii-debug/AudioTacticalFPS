"""Verify same-rate PCM source extent independently of a successful encoder."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import subprocess
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import media_worker as worker


@pytest.mark.parametrize('rate', [8000, 44100, 48000])
@pytest.mark.parametrize('source_channels', [1, 2])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('fmt', ['wav', 'flac', 'aiff'])
@pytest.mark.parametrize('bits', [16, 24])
@pytest.mark.parametrize('scenario', ['complete', 'short', 'long'])
def test_same_rate_pcm_result_extent(tmp_path, monkeypatch, rate, source_channels, channels, fmt, bits, scenario):
    binary, probe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not binary or not probe:
        pytest.skip('local FFmpeg/FFprobe unavailable')
    job = tmp_path / 'job'; job.mkdir()
    stage = tmp_path / 'stage'; stage.mkdir()
    source = job / 'джерело.wav'
    target = stage / ('результат.' + fmt)
    frames = 1025 if bits == 16 else 32769
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((source_channels, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(b''.join(struct.pack('<h', (i * 197 + c * 71) % 20001 - 10000)
                                    for i in range(frames) for c in range(source_channels)))
    original = source.read_bytes()
    digest = sha256(original).hexdigest()
    preset = worker.ConversionPreset(format=fmt, sample_rate=rate, channels=channels, pcm_bits=bits)
    calls = []

    @contextmanager
    def processors(*args, **kwargs):
        yield binary, probe, ('test', 'test')

    def run(command, *, cancelled, budget, watch=(), progress=None):
        worker.check(cancelled)
        args = [str(x) for x in command]
        if args[0] == binary and '-progress' in args and Path(args[-1]) == target:
            calls.append('encode')
            # Fault injection at the encoder boundary. The result remains a
            # fully valid, independently decodable file of the selected type.
            if scenario != 'complete':
                expr = (f'atrim=end_sample={frames // 2}' if scenario == 'short' else 'apad=pad_len=7')
                args[-1:-1] = ['-af', expr]
        elif args[0] == binary and Path(args[-1]) == stage / 'verification.wav':
            calls.append('verify')
        result = subprocess.run(args, check=True, capture_output=True, timeout=30)
        worker.check(cancelled)
        return result

    monkeypatch.setattr(worker, 'processors', processors)
    monkeypatch.setattr(worker, '_run', run)
    monkeypatch.setattr(worker, 'output_name', lambda row: target.name)
    row = dict(retained=source.name, bytes=len(original), sha256=digest, preset=preset.to_dict(),
               container='wav', stream_index=0)
    definition = {'processor': {'ffmpeg_sha256': 'test', 'ffprobe_sha256': 'test'}}
    budget = SimpleNamespace(timeout=30, threads=1, max_alloc_bytes=64 * 1024**2)
    if scenario == 'complete':
        result = worker.convert_item(job, definition, row, stage, cancelled=lambda: False, budget=budget)
        assert result['decoded_frames'] == frames
        assert result['sha256'] == sha256(target.read_bytes()).hexdigest()
        assert (result['sample_rate'], result['channels'], result['pcm_bits']) == (rate, channels, bits)
        assert not (stage / 'verification.wav').exists()
    else:
        with pytest.raises(ValueError, match='lossless audio differs from the expected PCM frame count'):
            worker.convert_item(job, definition, row, stage, cancelled=lambda: False, budget=budget)
        # Prove that the injected defect is not simply a corrupt container.
        pcm = subprocess.check_output([binary, '-v', 'error', '-threads', '1', '-filter_threads', '1',
                                       '-i', str(target), '-map', '0:a:0', '-threads', '1',
                                       '-c:a', 'pcm_s16le', '-f', 's16le', 'pipe:1'], timeout=30)
        expected = frames // 2 if scenario == 'short' else frames + 7
        assert len(pcm) == expected * channels * 2
    assert calls == ['encode', 'verify']
    assert source.read_bytes() == original


@pytest.mark.parametrize('container,index,fmt,rate,width,expected', [
    ('wav', 0, 'wav', 8000, 2, 257),
    ('wav', 0, 'flac', 8000, 2, 257),
    ('wav', 0, 'aiff', 8000, 2, 257),
    ('wav', 0, 'wav', 16000, 2, None),
    ('wav', 0, 'm4a', 8000, 2, None),
    ('wav', 0, 'mp3', 8000, 2, None),
    ('wav', 1, 'wav', 8000, 2, None),
    ('aiff', 0, 'wav', 8000, 2, None),
    ('wav', 0, 'wav', 8000, 1, 257),
    ('wav', 0, 'wav', 8000, 3, 257),
    ('wav', 0, 'wav', 8000, 4, 257),
])
def test_extent_scope(tmp_path, container, index, fmt, rate, width, expected):
    source = tmp_path / 'scope.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, width, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11' * (257 * width))
    preset = worker.ConversionPreset(format=fmt, sample_rate=rate, channels=1)
    assert worker.lossless_pcm_recipe(source, {'container': container, 'stream_index': index},
                                               preset, cancelled=lambda: False) == (expected, ())


@pytest.mark.parametrize('cancel_at', [1, 2])
def test_extent_cancellation(tmp_path, cancel_at):
    source = tmp_path / 'source.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x00' * 257)
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= cancel_at
    with pytest.raises(InterruptedError):
        worker.lossless_pcm_recipe(source, {'container': 'wav', 'stream_index': 0},
            worker.ConversionPreset(format='wav', sample_rate=8000), cancelled=cancelled)
