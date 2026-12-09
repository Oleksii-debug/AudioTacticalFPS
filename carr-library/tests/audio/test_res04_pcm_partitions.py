"""RES-04: exact PCM partition ownership and shared extensible-format bounds."""
from contextlib import contextmanager
from pathlib import Path
import struct
import wave

import pytest

from carr_library.audio.capture_types import AudioError
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio import mastering
from carr_library.audio.mastering import split_master
from carr_library.audio.recording_monitor import _capture_header


PCM_GUID = bytes.fromhex('0100000000001000800000aa00389b71')


def _chunk(name, data):
    return name + struct.pack('<I', len(data)) + data + b'\0' * (len(data) % 2)


def _extensible(path, *, channels, extra, tail=b'', valid_bits=16):
    rate = 24000
    fmt = (struct.pack('<HHIIHHHHI', 65534, channels, rate, rate * channels * 2,
                       channels * 2, 16, extra, valid_bits, 4 if channels == 1 else 3)
           + PCM_GUID + tail)
    payload = struct.pack('<h', 1234) * channels * 16
    body = b'WAVE' + _chunk(b'fmt ', fmt) + _chunk(b'data', payload)
    path.write_bytes(b'RIFF' + struct.pack('<I', len(body)) + body)
    return payload


@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('extra,tail', [(23, b''), (65535, b''), (25, b'\0\0')])
def test_extensible_declared_extension_cannot_exceed_format_payload(tmp_path, channels, extra, tail):
    path = tmp_path / 'пошкоджений.wav'
    _extensible(path, channels=channels, extra=extra, tail=tail)
    with pytest.raises(ValueError, match='integer PCM'):
        wav_info(path)


@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('extra,tail', [(23, b''), (65535, b''), (25, b'\0\0')])
def test_live_monitor_rejects_same_invalid_extension(tmp_path, channels, extra, tail):
    path = tmp_path / 'мікрофон.wav'
    _extensible(path, channels=channels, extra=extra, tail=tail)
    with path.open('rb') as stream, pytest.raises(AudioError, match='integer PCM'):
        _capture_header(stream, 24000, channels)


@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('extra,tail,valid_bits', [(22, b'', 16), (22, b'', 0), (24, b'\0\0', 16)])
def test_legal_extensible_format_keeps_exact_payload_and_geometry(tmp_path, channels, extra, tail, valid_bits):
    path = tmp_path / 'стерео.wav'
    pcm = _extensible(path, channels=channels, extra=extra, tail=tail, valid_bits=valid_bits)
    info = wav_info(path)
    assert (info.frames, info.rate, info.channels, info.data_size) == (16, 24000, channels, len(pcm))
    with path.open('rb') as stream:
        assert _capture_header(stream, 24000, channels) == (info.data_offset, len(pcm))
        stream.seek(info.data_offset)
        assert stream.read(len(pcm)) == pcm


def _stereo(path):
    pcm = b''.join(struct.pack('<hh', i * 7 - 6000, 5000 - i * 5) for i in range(1200))
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, 24000, 0, 'NONE', 'PCM'))
        stream.writeframes(pcm)
    return pcm


def _pcm(path):
    info = wav_info(path)
    with Path(path).open('rb') as stream:
        stream.seek(info.data_offset)
        return stream.read(info.data_size)


@pytest.mark.parametrize('mutation', ['clear', 'replace', 'pair', 'reverse'])
def test_chapter_partitions_cannot_change_after_validation(tmp_path, mutation, monkeypatch):
    source = tmp_path / 'майстер.wav'
    pcm = _stereo(source)
    original = source.read_bytes()
    bounds = [[0, 400], [400, 800], [800, 1200]]
    changed = False
    real_reader = mastering.verified_reader

    @contextmanager
    def during_copy(*args, **kwargs):
        # The production reader is acquired after partition admission. Earlier
        # cancellation polls must not trigger this post-validation mutation.
        nonlocal changed
        if not changed:
            changed = True
            if mutation == 'clear':
                bounds.clear()
            elif mutation == 'replace':
                bounds[1] = [400, 401]
            elif mutation == 'pair':
                bounds[1][:] = [401, 800]
            else:
                bounds.reverse()
        with real_reader(*args, **kwargs) as stream:
            yield stream

    monkeypatch.setattr(mastering, 'verified_reader', during_copy)
    parts = split_master(source, bounds, tmp_path)
    assert changed
    assert len(parts) == 3
    assert [wav_info(part).frames for part in parts] == [400, 400, 400]
    assert b''.join(_pcm(part) for part in parts) == pcm
    assert source.read_bytes() == original


@pytest.mark.parametrize('bounds', [((0, 1), (1, 1200)), [[0, 1199], [1199, 1200]], [(0, 1200)]])
def test_ordinary_partition_frame_counts_and_source_are_unchanged(tmp_path, bounds):
    source = tmp_path / 'source.wav'
    pcm = _stereo(source)
    original = source.read_bytes()
    parts = split_master(source, bounds, tmp_path)
    assert [wav_info(part).frames for part in parts] == [end - start for start, end in bounds]
    assert b''.join(_pcm(part) for part in parts) == pcm
    assert source.read_bytes() == original


@pytest.mark.parametrize('bounds', [[], [[0, 400], [401, 1200]], [[0, 400], [399, 1200]],
                                    [[0, 1199]], [[False, 1200]], [[0, 1201]]])
def test_invalid_partition_never_publishes_any_chapter(tmp_path, bounds):
    source = tmp_path / 'source.wav'
    _stereo(source)
    with pytest.raises(ValueError):
        split_master(source, bounds, tmp_path)
    assert not list(tmp_path.glob('chapter-*.wav'))


@pytest.mark.parametrize('point', ['first-poll', 'first-destination'])
@pytest.mark.parametrize('mutation', ['clear', 'replace', 'pair', 'reverse', 'retime'])
def test_partition_intent_is_frozen_before_external_callbacks(tmp_path, monkeypatch, point, mutation):
    source = tmp_path / 'майстер.wav'
    pcm = _stereo(source)
    original = source.read_bytes()
    bounds = [[0, 400], [400, 800], [800, 1200]]
    changed = False

    def mutate():
        nonlocal changed
        if changed:
            return
        changed = True
        if mutation == 'clear':
            bounds.clear()
        elif mutation == 'replace':
            bounds[1] = [400, 401]
        elif mutation == 'pair':
            bounds[1][:] = [401, 800]
        elif mutation == 'reverse':
            bounds.reverse()
        else:
            # Even a different but valid partition must not replace the request.
            bounds[0][1] = 399
            bounds[1][0] = 399

    def cancelled():
        if point == 'first-poll':
            mutate()
        return False

    real_destination = mastering.audio._destination

    def destination(path):
        if point == 'first-destination':
            mutate()
        return real_destination(path)

    monkeypatch.setattr(mastering.audio, '_destination', destination)
    parts = split_master(source, bounds, tmp_path, cancelled=cancelled)
    assert changed
    assert [wav_info(part).frames for part in parts] == [400, 400, 400]
    assert b''.join(_pcm(part) for part in parts) == pcm
    assert source.read_bytes() == original


@pytest.mark.parametrize('stop', range(1, 8))
def test_cancelled_before_partition_copy(tmp_path, stop):
    from carr_library.audio.jobs import RenderCancelled
    source = tmp_path / 'source.wav'
    _stereo(source)
    original = source.read_bytes()
    calls = 0

    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= stop

    with pytest.raises(RenderCancelled):
        split_master(source, [[0, 400], [400, 800], [800, 1200]], tmp_path,
                     cancelled=cancelled)
    assert not list(tmp_path.glob('chapter-*.wav'))
    assert source.read_bytes() == original
