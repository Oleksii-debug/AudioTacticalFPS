"""Finite RF64/BW64 audio data must survive unknown outer-size validation."""
import struct

import pytest
from carr_library.audio import media_worker as worker


@pytest.mark.parametrize('signature', [b'RF64', b'BW64'])
@pytest.mark.parametrize('outer', [0, 0xffffffffffffffff])
@pytest.mark.parametrize('mode', ['exact', 'short_ds64', 'short_raw', 'unknown_zero',
                                  'unknown_max', 'cancel'])
def test_finite_extent_with_unknown_outer(tmp_path, signature, outer, mode):
    size = 65536
    payload_size = size - 4096 if mode.startswith('short') else size
    ds_size = {'unknown_zero': 0, 'unknown_max': 0xffffffffffffffff}.get(mode, size)
    raw_size = size if mode == 'short_raw' else 0xffffffff
    ds = struct.pack('<QQQI', outer, ds_size, ds_size // 2, 0)
    fmt = b'fmt ' + struct.pack('<IHHIIHH', 16, 1, 1, 16000, 32000, 2, 16)
    junk = b'JUNK' + struct.pack('<I', 3) + b'abc\0'
    data = b'data' + struct.pack('<I', raw_size) + b'\x11\x00' * (payload_size // 2)
    original = signature + b'\xff'*4 + b'WAVEds64' + struct.pack('<I', len(ds)) + ds + fmt + junk + data
    source = tmp_path / 'Україна Ω.wav'
    source.write_bytes(original)
    with source.open('rb') as stream:
        stream.seek(7)
        if mode.startswith('short'):
            with pytest.raises(worker.AudioError, match='declared WAVE chunk is truncated'):
                worker.check_declared_extent(stream, 'wav')
        elif mode == 'cancel':
            with pytest.raises(InterruptedError):
                worker.check_declared_extent(stream, 'wav', cancelled=lambda: True)
        elif mode.startswith('unknown'):
            # Both unknown data lengths still defer to the decoder; the header
            # walk is needed to distinguish them from a finite raw data size.
            assert worker.check_declared_extent(stream, 'wav') is None
        else:
            assert worker.check_declared_extent(stream, 'wav') is None
        assert stream.tell() == 7
    assert source.read_bytes() == original


@pytest.mark.parametrize('signature', [b'RF64', b'BW64'])
@pytest.mark.parametrize('unknown_outer', [False, True])
@pytest.mark.parametrize('mode', ['short_ds64', 'zero_raw_short_ds64', 'exact_ds64', 'short_raw'])
def test_dual_data_extent(tmp_path, signature, unknown_outer, mode):
    ds_size = 32768 if mode == 'short_raw' else 65536
    raw_size = {'zero_raw_short_ds64': 0, 'short_raw': 65536}.get(mode, 32768)
    payload_size = 65536 if mode == 'exact_ds64' else 49152
    fmt = b'fmt ' + struct.pack('<IHHIIHH', 16, 1, 1, 16000, 32000, 2, 16)
    data = b'data' + struct.pack('<I', raw_size) + b'\x11\x00' * (payload_size // 2)
    ds = struct.pack('<QQQI', 0, ds_size, ds_size // 2, 0)
    original = signature + b'\xff'*4 + b'WAVEds64' + struct.pack('<I', len(ds)) + ds + fmt + data
    if not unknown_outer:
        original = original[:20] + struct.pack('<Q', len(original) - 8) + original[28:]
    source = tmp_path / 'Україна Ω.wav'
    source.write_bytes(original)
    with source.open('rb') as stream:
        stream.seek(7)
        if mode == 'exact_ds64':
            assert worker.check_declared_extent(stream, 'wav') is None
        else:
            with pytest.raises(worker.AudioError, match='declared WAVE chunk is truncated'):
                worker.check_declared_extent(stream, 'wav')
        assert stream.tell() == 7
    assert source.read_bytes() == original


@pytest.mark.parametrize('signature', [b'RF64', b'BW64'])
@pytest.mark.parametrize('outer', [0, 0xffffffffffffffff])
@pytest.mark.parametrize('ds_size', [0, 0xffffffffffffffff])
@pytest.mark.parametrize('mode', ['short_raw', 'exact_raw', 'unknown_raw', 'cancel'])
def test_unknown_ds64_preserves_raw_extent(tmp_path, signature, outer, ds_size, mode):
    size = 65536
    payload_size = size - 2 if mode == 'short_raw' else size
    raw_size = 0xffffffff if mode == 'unknown_raw' else size
    ds = struct.pack('<QQQI', outer, ds_size, 0, 0)
    fmt = b'fmt ' + struct.pack('<IHHIIHH', 16, 1, 1, 16000, 32000, 2, 16)
    junk = b'JUNK' + struct.pack('<I', 3) + b'abc\0'
    data = b'data' + struct.pack('<I', raw_size) + b'\x11\x00' * (payload_size // 2)
    original = signature + b'\xff'*4 + b'WAVEds64' + struct.pack('<I', len(ds)) + ds + fmt + junk + data
    source = tmp_path / 'Україна Ω.wav'
    source.write_bytes(original)
    with source.open('rb') as stream:
        stream.seek(7)
        if mode == 'short_raw':
            with pytest.raises(worker.AudioError, match='declared WAVE chunk is truncated'):
                worker.check_declared_extent(stream, 'wav')
        elif mode == 'cancel':
            with pytest.raises(InterruptedError):
                worker.check_declared_extent(stream, 'wav', cancelled=lambda: True)
        else:
            assert worker.check_declared_extent(stream, 'wav') is None
        assert stream.tell() == 7
    assert source.read_bytes() == original
