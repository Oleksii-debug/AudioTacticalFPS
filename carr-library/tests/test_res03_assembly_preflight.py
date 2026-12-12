"""PCM assembly cancellation and exact geometry, with real local WAV files."""
import hashlib
from pathlib import Path
import struct
import wave

import pytest

from carr_library.audio import ffmpeg
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import SAMPLE_RATES


def wav(path, rate, channels, frames, value):
    payload = struct.pack('<h', value) * (frames * channels)
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(payload)
    return payload


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('channels', (1, 2))
@pytest.mark.parametrize('layout', ('single', 'ordered', 'reverse', 'repeat', '24-parts', 'block-boundary'))
def test_exact_assembly(tmp_path, rate, channels, layout):
    lengths = {
        'single': (1,), 'ordered': (1, 257, 2049), 'reverse': (2049, 257, 1),
        'repeat': (257, 1, 257), '24-parts': tuple(range(1, 25)),
        'block-boundary': (1048576 // (channels * 2) + 1, 257),
    }[layout]
    inputs, expected = [], []
    for i, frames in enumerate(lengths):
        path = tmp_path / f'{i}.wav'
        if layout == 'repeat' and i == 2:
            path = inputs[0]
            data = expected[0]
        else:
            data = wav(path, rate, channels, frames, i + 17)
        inputs.append(path)
        expected.append(data)
    hashes = [digest(p) for p in inputs]
    progress = []
    output = tmp_path / 'out' / 'master.wav'
    assert ffmpeg.concatenate(iter(inputs), output, on_status=progress.append) == output
    info = ffmpeg.wav_info(output)
    assert (info.rate, info.channels, info.frames) == (rate, channels, sum(lengths))
    with wave.open(str(output), 'rb') as stream:
        assert stream.readframes(info.frames) == b''.join(expected)
    assert hashes == [digest(p) for p in inputs]
    assert len(progress) == len(inputs)
    assert list(output.parent.iterdir()) == [output]


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('channels', (1, 2))
@pytest.mark.parametrize('phase', ('pre', 'iterator', 'identity', 'header', 'status', 'fsync'))
def test_stop_at_assembly_boundary(tmp_path, monkeypatch, rate, channels, phase):
    sources = [tmp_path / f'{i}.wav' for i in range(24)]
    for i, path in enumerate(sources):
        wav(path, rate, channels, i + 1, i + 100)
    hashes = [digest(p) for p in sources]
    stopped = phase == 'pre'
    yielded, identities, headers, payloads, flushes = [], [], [], [], []
    def inputs():
        nonlocal stopped
        for i, path in enumerate(sources):
            yielded.append(path)
            if phase == 'iterator' and i == 11:
                stopped = True
            yield path
    original_identity, original_header = ffmpeg.file_identity, ffmpeg.wav_info
    def identity(info):
        nonlocal stopped
        identities.append(info)
        value = original_identity(info)
        if phase == 'identity' and len(identities) == 12:
            stopped = True
        return value
    reading_header = False
    def header(path, **kwargs):
        nonlocal stopped, reading_header
        headers.append(Path(path))
        reading_header = True
        try:
            result = original_header(path, **kwargs)
        finally:
            reading_header = False
        if phase == 'header' and len(headers) == 12:
            stopped = True
        return result
    original_reader = ffmpeg.verified_reader
    def reader(path, **kwargs):
        if not reading_header and kwargs.get("expected_identity") is not None:
            payloads.append(Path(path))
        return original_reader(path, **kwargs)
    def status(message):
        nonlocal stopped
        if phase == 'status':
            stopped = True
    original_fsync = ffmpeg.os.fsync
    def fsync(fd):
        nonlocal stopped
        flushes.append(fd)
        original_fsync(fd)
        if phase == 'fsync':
            stopped = True
    monkeypatch.setattr(ffmpeg, 'file_identity', identity)
    monkeypatch.setattr(ffmpeg, 'wav_info', header)
    monkeypatch.setattr(ffmpeg, 'verified_reader', reader)
    monkeypatch.setattr(ffmpeg.os, 'fsync', fsync)
    output = tmp_path / 'out' / 'master.wav'
    with pytest.raises(RenderCancelled):
        ffmpeg.concatenate(inputs(), output, cancelled=lambda: stopped, on_status=status)
    assert not output.exists()
    assert not list(tmp_path.rglob('.assemble-*'))
    assert hashes == [digest(p) for p in sources]
    if phase in ('pre', 'iterator', 'identity', 'header'):
        assert not output.parent.exists()
        limit = 0 if phase == 'pre' else 12
        assert len(yielded) == limit
        assert len(identities) == (limit - 1 if phase == 'iterator' else limit)
        assert len(headers) == (limit - 1 if phase in ('iterator', 'identity') else limit)
        assert not payloads
    elif phase == 'status':
        assert not payloads
        assert not flushes
    else:
        assert len(headers) == 24  # do not reopen output after Stop during flush


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('channels', (1, 2))
def test_silence_exact_and_pre_cancel(tmp_path, rate, channels):
    output = tmp_path / 'stop' / 'silent.wav'
    with pytest.raises(RenderCancelled):
        ffmpeg.silence(output, 257, sample_rate=rate, channels=channels, cancelled=lambda: True)
    assert not output.parent.exists()
    result = tmp_path / 'silent.wav'
    ffmpeg.silence(result, 257, sample_rate=rate, channels=channels)
    with wave.open(str(result), 'rb') as stream:
        assert (stream.getframerate(), stream.getnchannels(), stream.getnframes()) == (rate, channels, 257)
        assert stream.readframes(257) == bytes(257 * channels * 2)


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('channels', (1, 2))
@pytest.mark.parametrize('invalid', ('mismatch', 'malformed'))
def test_preflight_invalid_input_leaves_no_output(tmp_path, rate, channels, invalid):
    first, second = tmp_path / 'first.wav', tmp_path / 'second.wav'
    wav(first, rate, channels, 17, 200)
    if invalid == 'mismatch':
        wav(second, rate, 3 - channels, 17, 400)
    else:
        second.write_bytes(b'RIFF broken')
    hashes = [digest(first), digest(second)]
    output = tmp_path / 'out' / 'master.wav'
    with pytest.raises(ValueError):
        ffmpeg.concatenate((first, second), output)
    assert not output.parent.exists()
    assert hashes == [digest(first), digest(second)]


@pytest.mark.parametrize('kwargs', ({'frames': True}, {'frames': 0}, {'frames': -1},
    {'frames': 1.0}, {'sample_rate': 8000.0}, {'sample_rate': 12345},
    {'channels': True}, {'channels': 1.0}, {'channels': 3}))
def test_invalid_silence_arguments_do_not_create_output(tmp_path, kwargs):
    output = tmp_path / 'out' / 'silent.wav'
    with pytest.raises(ValueError):
        ffmpeg.silence(output, **({'frames': 1} | kwargs))
    assert not output.parent.exists()


@pytest.mark.parametrize('operation', ('empty', 'existing', 'changed'))
def test_assembly_retains_prior_output_or_refuses_invalid_inputs(tmp_path, operation):
    source, output = tmp_path / 'source.wav', tmp_path / 'master.wav'
    wav(source, 8000, 1, 17, 200)
    before = digest(source)
    if operation == 'empty':
        with pytest.raises(ValueError):
            ffmpeg.concatenate((), output)
    elif operation == 'existing':
        wav(output, 8000, 1, 19, 400)
        prior = digest(output)
        with pytest.raises(FileExistsError):
            ffmpeg.concatenate((source,), output)
        assert digest(output) == prior
    else:
        def change(_):
            replacement = tmp_path / 'replacement.wav'
            wav(replacement, 8000, 1, 17, 300)
            replacement.replace(source)
        with pytest.raises(RuntimeError, match='changed'):
            ffmpeg.concatenate((source,), output, on_status=change)
        assert not output.exists()
        assert digest(source) != before
    if operation != 'changed':
        assert digest(source) == before
    assert not list(tmp_path.rglob('.assemble-*'))


@pytest.mark.parametrize('geometry', ((16000, 1, 17), (8000, 2, 17), (8000, 1, 18)))
def test_assembly_rejects_wrong_published_geometry(tmp_path, monkeypatch, geometry):
    source, output = tmp_path / 'source.wav', tmp_path / 'master.wav'
    wav(source, 8000, 1, 17, 200)
    before = digest(source)
    original_header = ffmpeg.wav_info
    def corrupt_stage(path, **kwargs):
        if Path(path).name == 'assembled.wav':
            wav(path, *geometry, 300)
        return original_header(path, **kwargs)
    monkeypatch.setattr(ffmpeg, 'wav_info', corrupt_stage)
    with pytest.raises(RuntimeError, match='assembled duration'):
        ffmpeg.concatenate((source,), output)
    assert not output.exists()
    assert digest(source) == before
    assert not list(tmp_path.rglob('.assemble-*'))


def test_stop_at_iterator_exhaustion(tmp_path):
    source = tmp_path / 'source.wav'
    wav(source, 8000, 1, 17, 200)
    stopped = False
    def inputs():
        nonlocal stopped
        yield source
        stopped = True
    output = tmp_path / 'out' / 'master.wav'
    with pytest.raises(RenderCancelled):
        ffmpeg.concatenate(inputs(), output, cancelled=lambda: stopped)
    assert not output.parent.exists()


def test_mismatch_stops_enumerating_remaining_chapters(tmp_path):
    first, second = tmp_path / 'first.wav', tmp_path / 'second.wav'
    wav(first, 8000, 1, 17, 200)
    wav(second, 16000, 1, 17, 300)
    def inputs():
        yield first
        yield second
        pytest.fail('Read the next chapter after an incompatible format was found.')
    output = tmp_path / 'out' / 'master.wav'
    with pytest.raises(ValueError, match='different formats'):
        ffmpeg.concatenate(inputs(), output)
    assert not output.parent.exists()


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('channels', (1, 2))
def test_assembly_header_is_bound_to_original_file_identity(tmp_path, monkeypatch, rate, channels):
    """A transient directory replacement must not supply another file's header."""
    live, alternate, saved = (tmp_path / name for name in ('live', 'alternate', 'saved'))
    live.mkdir()
    alternate.mkdir()
    source = live / 'source.wav'
    other_rate = SAMPLE_RATES[(SAMPLE_RATES.index(rate) + 1) % len(SAMPLE_RATES)]
    wav(source, rate, channels, 257, 123)
    wav(alternate / source.name, other_rate, channels, 257, 456)
    before = digest(source)
    original_header = ffmpeg.wav_info

    def swapped_header(path, **kwargs):
        if Path(path) != source:
            return original_header(path, **kwargs)
        live.rename(saved)
        alternate.rename(live)
        try:
            return original_header(path, **kwargs)
        finally:
            live.rename(alternate)
            saved.rename(live)

    monkeypatch.setattr(ffmpeg, 'wav_info', swapped_header)
    output = tmp_path / 'out' / 'master.wav'
    with pytest.raises(RuntimeError, match='changed'):
        ffmpeg.concatenate((source,), output)
    assert not output.parent.exists()
    assert digest(source) == before
    assert not list(tmp_path.rglob('.assemble-*'))
