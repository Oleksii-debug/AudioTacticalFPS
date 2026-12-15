"""Finite RIFF/RIFX data remains authoritative with a streaming outer size."""
import struct

import pytest
from carr_library.audio import media_worker as worker


@pytest.mark.parametrize('order', ['little', 'big'])
@pytest.mark.parametrize('outer', [0, 0xffffffff])
@pytest.mark.parametrize('mode', ['exact', 'short_4k', 'short_16k', 'unknown_zero',
                                  'unknown_max', 'cancel'])
def test_riff_unknown_outer_extent(tmp_path, order, outer, mode):
    size = 65536
    removed = {'short_4k': 4096, 'short_16k': 16384}.get(mode, 0)
    raw_size = {'unknown_zero': 0, 'unknown_max': 0xffffffff}.get(mode, size)
    prefix = '<' if order == 'little' else '>'
    signature = b'RIFF' if order == 'little' else b'RIFX'
    fmt = b'fmt ' + struct.pack(prefix + 'IHHIIHH', 16, 1, 1, 16000, 32000, 2, 16)
    junk = b'JUNK' + struct.pack(prefix + 'I', 3) + b'abc\0'
    data = b'data' + struct.pack(prefix + 'I', raw_size) + b'\x11\x00' * ((size-removed)//2)
    original = signature + struct.pack(prefix + 'I', outer) + b'WAVE' + fmt + junk + data
    source = tmp_path / 'Україна Ω.wav'
    source.write_bytes(original)
    with source.open('rb') as stream:
        stream.seek(7)
        if removed:
            with pytest.raises(worker.AudioError, match='declared WAVE chunk is truncated'):
                worker.check_declared_extent(stream, 'wav')
        elif mode == 'cancel':
            checks = iter((False, True))
            with pytest.raises(InterruptedError):
                worker.check_declared_extent(stream, 'wav', cancelled=lambda: next(checks))
        else:
            assert worker.check_declared_extent(stream, 'wav') is None
        assert stream.tell() == 7
    assert source.read_bytes() == original
