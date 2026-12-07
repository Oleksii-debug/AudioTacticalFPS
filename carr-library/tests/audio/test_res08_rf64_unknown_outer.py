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


@pytest.mark.parametrize('signature', [b'RF64', b'BW64'])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('bits', [8, 16, 24, 32])
@pytest.mark.parametrize('finite_outer', [False, True])
@pytest.mark.parametrize('mode', ['valid', 'short', 'unknown_count_zero',
    'unknown_count_max', 'unknown_data_zero', 'unknown_data_max',
    'lower_count', 'non_pcm'])
def test_finite_pcm_sample_count_bounds(tmp_path, signature, channels, bits,
                                        finite_outer, mode):
    align = channels * (bits // 8)
    frames = 16
    size = (frames - 1 if mode == 'short' else frames) * align
    ds_size = {'unknown_data_zero': 0,
               'unknown_data_max': 0xffffffffffffffff}.get(mode, size)
    count = {'unknown_count_zero': 0, 'unknown_count_max': 0xffffffffffffffff,
             'lower_count': frames - 1}.get(mode, frames)
    ds = struct.pack('<QQQI', 0, ds_size, count, 0)
    tag = 6 if mode == 'non_pcm' else 1
    fmt = b'fmt ' + struct.pack('<IHHIIHH', 16, tag, channels, 16000,
                                16000 * align, align, bits)
    data = b'data' + b'\xff'*4 + bytes(frames * align)
    original = signature + b'\xff'*4 + b'WAVEds64' + struct.pack('<I', len(ds)) + ds + fmt + data
    if finite_outer:
        original = original[:20] + struct.pack('<Q', len(original) - 8) + original[28:]
    source = tmp_path / 'Україна Ω.wav'
    source.write_bytes(original)
    with source.open('rb') as stream:
        stream.seek(7)
        if mode == 'short':
            with pytest.raises(worker.AudioError, match='RF64 PCM payload is shorter'):
                worker.check_declared_extent(stream, 'wav')
        else:
            assert worker.check_declared_extent(stream, 'wav') is None
        assert stream.tell() == 7
    assert source.read_bytes() == original


@pytest.mark.parametrize('signature', [b'RF64', b'BW64'])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('bits', [8, 16, 24, 32])
@pytest.mark.parametrize('finite_outer', [False, True])
@pytest.mark.parametrize('mode', ['valid', 'short', 'unknown_data', 'unknown_count',
    'float', 'bad_cb', 'bad_align', 'bad_valid', 'other_guid', 'short_ext'])
def test_extensible_pcm_sample_count_bounds(tmp_path, signature, channels, bits,
                                            finite_outer, mode):
    align = channels * (bits // 8)
    frames = 16
    size = (frames if mode in ('valid', 'unknown_count') else frames - 1) * align
    ds_size = 0xffffffffffffffff if mode == 'unknown_data' else size
    count = 0 if mode == 'unknown_count' else frames
    ds = struct.pack('<QQQI', 0, ds_size, count, 0)
    fmt = struct.pack('<HHIIHH', 0xfffe, channels, 16000, 16000 * align,
                      align + 1 if mode == 'bad_align' else align, bits)
    pcm_guid = bytes.fromhex('0100000000001000800000aa00389b71')
    float_guid = bytes.fromhex('0300000000001000800000aa00389b71')
    guid = float_guid if mode == 'float' else bytes(16) if mode == 'other_guid' else pcm_guid
    extra = struct.pack('<HHI', 21 if mode == 'bad_cb' else 22,
                        bits + 1 if mode == 'bad_valid' else bits, 0) + guid
    if mode == 'short_ext':
        extra = extra[:-2]
    fmt += extra
    original = (signature + b'\xff'*4 + b'WAVEds64' + struct.pack('<I', len(ds))
                + ds + b'fmt ' + struct.pack('<I', len(fmt)) + fmt
                + b'data' + b'\xff'*4 + bytes(frames * align))
    if finite_outer:
        original = original[:20] + struct.pack('<Q', len(original) - 8) + original[28:]
    source = tmp_path / 'Україна Ω.wav'
    source.write_bytes(original)
    with source.open('rb') as stream:
        stream.seek(7)
        if mode == 'short' or (mode == 'float' and bits == 32):
            with pytest.raises(worker.AudioError, match='RF64 PCM payload is shorter'):
                worker.check_declared_extent(stream, 'wav')
        else:
            assert worker.check_declared_extent(stream, 'wav') is None
        assert stream.tell() == 7
    assert source.read_bytes() == original


@pytest.mark.parametrize('signature', [b'RF64', b'BW64'])
@pytest.mark.parametrize('channels', [1, 2, 6])
@pytest.mark.parametrize('bits', [16, 24, 32, 64])
@pytest.mark.parametrize('finite_outer', [False, True])
@pytest.mark.parametrize('extensible,mode', [
    (extensible, mode)
    for extensible in (False, True)
    for mode in ('valid', 'short', 'unknown_data', 'unknown_count',
                 'bad_align', 'bad_cb', 'bad_valid')
    if extensible or mode not in ('bad_cb', 'bad_valid')
])
def test_float_pcm_sample_count_bounds(tmp_path, signature, channels, bits,
                                       finite_outer, extensible, mode):
    align = channels * (bits // 8)
    frames = 16
    data_size = (frames if mode == 'valid' else frames - 1) * align
    if mode == 'unknown_data':
        data_size = 0xffffffffffffffff
    count = 0 if mode == 'unknown_count' else frames
    ds = struct.pack('<QQQI', 0, data_size, count, 0)
    fmt = struct.pack('<HHIIHH', 0xfffe if extensible else 3, channels,
                      16000, 16000 * align,
                      align + 1 if mode == 'bad_align' else align, bits)
    if extensible:
        fmt += (struct.pack('<HHI', 21 if mode == 'bad_cb' else 22,
                            bits - 1 if mode == 'bad_valid' else bits, 0)
                + bytes.fromhex('0300000000001000800000aa00389b71'))
    original = (signature + b'\xff'*4 + b'WAVEds64' + struct.pack('<I', len(ds))
                + ds + b'fmt ' + struct.pack('<I', len(fmt)) + fmt
                + b'data' + b'\xff'*4 + bytes(frames * align))
    if finite_outer:
        original = original[:20] + struct.pack('<Q', len(original) - 8) + original[28:]
    source = tmp_path / 'Україна Ω.wav'
    source.write_bytes(original)
    with source.open('rb') as stream:
        stream.seek(7)
        if mode == 'short' and bits in (32, 64):
            with pytest.raises(worker.AudioError, match='RF64 PCM payload is shorter'):
                worker.check_declared_extent(stream, 'wav')
        else:
            assert worker.check_declared_extent(stream, 'wav') is None
        assert stream.tell() == 7
    assert source.read_bytes() == original


@pytest.mark.parametrize('bits', [32, 64])
@pytest.mark.parametrize('channels', [1, 2, 6])
def test_real_rf64_float_declared_sample_prefix(tmp_path, bits, channels):
    import os
    import shutil
    import subprocess
    binary = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not binary:
        pytest.skip('local FFmpeg unavailable')
    source = tmp_path / 'Україна Ω.wav'
    subprocess.run([binary, '-hide_banner', '-nostdin', '-v', 'error',
        '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=0.1',
        '-ac', str(channels), '-c:a', f'pcm_f{bits}le', '-rf64', 'always',
        str(source)], check=True, capture_output=True, timeout=30)
    raw = bytearray(source.read_bytes())
    assert raw[:4] == b'RF64' and raw[12:16] == b'ds64'
    assert struct.unpack_from('<Q', raw, 36)[0] == 4800
    for corrupt in (False, True):
        sample = raw[:]
        if corrupt:
            struct.pack_into('<Q', sample, 28, channels * (bits // 8))
        source.write_bytes(sample)
        with source.open('rb') as stream:
            stream.seek(7)
            if corrupt:
                with pytest.raises(worker.AudioError, match='RF64 PCM payload is shorter'):
                    worker.check_declared_extent(stream, 'wav')
            else:
                assert worker.check_declared_extent(stream, 'wav') is None
            assert stream.tell() == 7
        assert source.read_bytes() == sample
