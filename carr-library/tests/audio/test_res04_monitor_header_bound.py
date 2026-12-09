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
