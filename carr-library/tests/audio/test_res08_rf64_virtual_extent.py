"""Exercise 64-bit RF64/BW64 offsets without multi-GiB disk allocations.

This is a header-only contract test, not decoder or physical-device evidence.
"""
import struct
from types import SimpleNamespace

import pytest
from carr_library.audio import media_worker as worker


FOUR_GIB = 1 << 32


class HeaderReader:
    def __init__(self, total, pieces):
        self.total = total
        self.pieces = pieces
        self.position = 7
        self.reads = []

    def tell(self):
        return self.position

    def seek(self, offset, whence=0):
        assert whence == 0
        assert offset >= 0
        self.position = offset
        return offset

    def fileno(self):
        return 17

    def read(self, size):
        assert 0 <= size <= 48, 'extent validation must not read audio payload'
        self.reads.append((self.position, size))
        end = min(self.position + size, self.total)
        result = bytearray(max(0, end - self.position))
        for start, data in self.pieces:
            lo, hi = max(start, self.position), min(start + len(data), end)
            if lo < hi:
                result[lo-self.position:hi-self.position] = data[lo-start:hi-start]
        self.position += len(result)
        return bytes(result)


def make_reader(signature, declared_data, physical_data, junk=0, outer_delta=0):
    fmt = b'fmt ' + struct.pack('<IHHIIHH', 16, 1, 1, 16000, 32000, 2, 16)
    prefix_len = 48 + len(fmt)
    data_header = prefix_len + (8 + junk + (junk & 1) if junk else 0)
    total = data_header + 8 + physical_data
    ds = struct.pack('<QQQI', total - 8 + outer_delta, declared_data, declared_data // 2, 0)
    prefix = signature + b'\xff'*4 + b'WAVEds64' + struct.pack('<I', len(ds)) + ds + fmt
    assert len(prefix) == prefix_len
    pieces = [(0, prefix), (data_header, b'data' + b'\xff'*4)]
    if junk:
        pieces.append((prefix_len, b'JUNK' + struct.pack('<I', junk)))
    return HeaderReader(total, pieces), data_header


@pytest.mark.parametrize('signature', [b'RF64', b'BW64'])
@pytest.mark.parametrize('mode', ['exact_64bit', 'one_frame_short', 'large_cut', 'outer_short',
    'offset_64bit', 'offset_64bit_short', 'cancel_after_large_seek'])
def test_rf64_virtual_extent(monkeypatch, signature, mode):
    args = dict(declared_data=FOUR_GIB+2, physical_data=FOUR_GIB+2)
    expected = None
    if mode == 'one_frame_short':
        args['physical_data'] -= 2
        expected = 'declared WAVE chunk is truncated'
    elif mode == 'large_cut':
        args['physical_data'] -= 65536
        expected = 'declared WAVE chunk is truncated'
    elif mode == 'outer_short':
        args['outer_delta'] = 2
        expected = 'declared media container is truncated'
    elif mode.startswith('offset_64bit') or mode == 'cancel_after_large_seek':
        args.update(declared_data=65536, physical_data=65536, junk=0xfffffffe)
        if mode == 'offset_64bit_short':
            args['physical_data'] -= 2
            expected = 'declared WAVE chunk is truncated'
    reader, data_header = make_reader(signature, **args)
    def fstat(fd):
        assert fd == 17
        return SimpleNamespace(st_size=reader.total)
    monkeypatch.setattr(worker, 'os', SimpleNamespace(fstat=fstat))
    if mode == 'cancel_after_large_seek':
        assert data_header > FOUR_GIB
        with pytest.raises(InterruptedError):
            worker.check_declared_extent(reader, 'wav', cancelled=lambda: reader.tell() > FOUR_GIB)
        assert all(position < FOUR_GIB for position, _ in reader.reads)
    elif expected:
        with pytest.raises(worker.AudioError, match=expected):
            worker.check_declared_extent(reader, 'wav')
    else:
        assert worker.check_declared_extent(reader, 'wav') is None
    assert reader.tell() == 7
    assert reader.reads[0] == (0, 48)
    assert len(reader.reads) <= 5  # Includes one bounded 16-byte PCM fmt prefix.
    assert all(position <= data_header for position, _ in reader.reads)
