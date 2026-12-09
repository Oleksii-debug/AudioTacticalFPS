"""Bounded RIFF scanning must distinguish impossible headers from growing ones."""
from io import BytesIO
import struct

import pytest
from carr_library.audio.capture_types import AudioError
from carr_library.audio.recording_monitor import _capture_header


RATE = 24000
LIMIT = 65536


def header(size, channels=1):
    fmt = struct.pack('<HHIIHH', 1, channels, RATE, RATE * channels * 2,
                      channels * 2, 16)
    return (b'RIFF' + struct.pack('<I', 0xffffffff) + b'WAVE'
            + b'fmt ' + struct.pack('<I', len(fmt)) + fmt
            + b'JUNK' + struct.pack('<I', size))


@pytest.mark.parametrize('size', [65485, 65486, 65491, 65492])
@pytest.mark.parametrize('stage', ['declared', 'partial', 'complete'])
def test_impossible_data_header_fails_even_while_capture_is_growing(size, stage):
    prefix = header(size)
    payload = b'\x00' * (size + (size & 1))
    if stage == 'partial':
        prefix += payload[:100]
    elif stage == 'complete':
        prefix += payload + b'data' + struct.pack('<I', 0xffffffff)
    with pytest.raises(AudioError, match='bounded allowance'):
        _capture_header(BytesIO(prefix), RATE, 1)


@pytest.mark.parametrize('size', [65481, 65482, 65483, 65484])
@pytest.mark.parametrize('channels', [1, 2])
def test_data_header_inside_limit_survives_incremental_reads(size, channels):
    prefix = header(size, channels)
    payload = b'\x00' * (size + (size & 1))
    data = b'data' + struct.pack('<I', 0xffffffff)
    for growing in (prefix, prefix + payload[:100], prefix + payload,
                    prefix + payload + data[:7]):
        assert _capture_header(BytesIO(growing), RATE, channels) is None
    offset = len(prefix + payload + data)
    assert offset <= LIMIT
    assert _capture_header(BytesIO(prefix + payload + data + b'\x01\x02' * channels),
                           RATE, channels) == (offset, 0xffffffff)


def test_real_file_at_exact_limit_can_grow_without_losing_pcm_offset(tmp_path):
    path = tmp_path / 'capture.wav'
    prefix = header(65484, 2) + b'\x00' * 65484
    with path.open('wb') as writer:
        writer.write(prefix + b'data')
    with path.open('rb') as reader:
        assert _capture_header(reader, RATE, 2) is None
    frames = b'\x01\x02\x03\x04' * 4
    with path.open('ab') as writer:
        writer.write(struct.pack('<I', len(frames)) + frames)
    with path.open('rb') as reader:
        offset, size = _capture_header(reader, RATE, 2)
        assert (offset, size) == (LIMIT, len(frames))
        reader.seek(offset)
        assert reader.read(size) == frames


@pytest.mark.parametrize('rate', [16000, 24000, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('extensible', [False, True], ids=['pcm', 'extensible'])
def test_finite_monitor_extent_requires_whole_frames(rate, channels, extensible):
    width = channels * 2
    fmt = struct.pack('<HHIIHH', 65534 if extensible else 1, channels, rate,
                      rate * width, width, 16)
    if extensible:
        fmt += (struct.pack('<HHI', 22, 16, 4 if channels == 1 else 3)
                + bytes.fromhex('0100000000001000800000aa00389b71'))
    prefix = (b'RIFF' + struct.pack('<I', 0xffffffff) + b'WAVEfmt '
              + struct.pack('<I', len(fmt)) + fmt + b'data')
    # Finite extents describe whole frames, even if the body is still growing.
    # Zero and the unknown-length sentinel remain valid live-capture headers.
    for size in (0, width, 17 * width, 0xffffffff):
        declared = struct.pack('<I', size)
        assert _capture_header(BytesIO(prefix + declared[:3]), rate, channels) is None
        assert _capture_header(BytesIO(prefix + declared), rate, channels) == (len(prefix) + 4, size)
    for tail in range(1, width):
        for size in (tail, 17 * width + tail):
            declared = struct.pack('<I', size)
            for body in (b'', b'\x11' * size):
                with pytest.raises(AudioError, match='incomplete PCM frame'):
                    _capture_header(BytesIO(prefix + declared + body), rate, channels)


def chunk(name, size):
    return struct.pack('<4sI', name, size)


def prefix(rate, channels):
    width = channels * 2
    return (b'RIFF' + struct.pack('<I', 0xffffffff) + b'WAVE'
            + chunk(b'fmt ', 16)
            + struct.pack('<HHIIHH', 1, channels, rate, rate * width, width, 16))


@pytest.mark.parametrize('rate', [16000, 24000, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('name', [b'JUNK', b'LIST', b'fmt ', b'fact'])
def test_unknown_nondata_extent_is_not_a_pending_header(rate, channels, name):
    # The owned live WAV writer can use the sentinel on RIFF and data, but
    # no non-data chunk of that size can fit the 64 KiB scan budget.
    raw = prefix(rate, channels) + chunk(name, 0xffffffff)
    for available in (raw, raw + b'\x11' * 40, raw + b'\x22' * 65536):
        with pytest.raises(AudioError, match='bounded allowance'):
            _capture_header(BytesIO(available), rate, channels)
    # Before fmt must fail just as decisively; no PCM was admitted.
    with pytest.raises(AudioError, match='bounded allowance'):
        _capture_header(BytesIO(raw[:12] + chunk(name, 0xffffffff)), rate, channels)


@pytest.mark.parametrize('rate', [16000, 24000, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
def test_finite_metadata_may_grow_and_unknown_data_still_works(rate, channels):
    raw = prefix(rate, channels) + chunk(b'JUNK', 3)
    metadata = b'abc\x00'
    data = chunk(b'data', 0xffffffff)
    for available in (raw[:-1], raw, raw + metadata[:2], raw + metadata,
                      raw + metadata + data[:7]):
        assert _capture_header(BytesIO(available), rate, channels) is None
    whole = raw + metadata + data
    payload = b'\x01\x02' * channels * 7
    stream = BytesIO(whole + payload)
    assert _capture_header(stream, rate, channels) == (len(whole), 0xffffffff)
    stream.seek(len(whole))
    assert stream.read() == payload
    finite = raw + metadata + chunk(b'data', len(payload)) + payload
    assert _capture_header(BytesIO(finite), rate, channels) == (len(whole), len(payload))
