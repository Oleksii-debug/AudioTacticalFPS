"""Declared ISO BMFF extents, independent of codec/presentation duration."""
import io
import json
import shutil
import struct
import subprocess
from types import SimpleNamespace

import pytest
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioError


def box(kind, data=b'', mode='normal'):
    if mode == 'extended':
        return struct.pack('>I4sQ', 1, kind, 16 + len(data)) + data
    if mode == 'eof':
        return struct.pack('>I4s', 0, kind) + data
    return struct.pack('>I4s', 8 + len(data), kind) + data


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 32000, 44100, 48000, 96000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('layout', ['faststart', 'fragmented'])
@pytest.mark.parametrize('codec', ['aac', 'alac'])
def test_real_mov_extents(tmp_path, rate, channels, layout, codec):
    binary, probe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not binary or not probe:
        pytest.skip('local FFmpeg unavailable')
    source = tmp_path / 'джерело.m4a'
    flags = '+faststart' if layout == 'faststart' else '+frag_keyframe+empty_moov'
    subprocess.run([binary, '-v', 'error', '-f', 'lavfi', '-i',
        f'sine=sample_rate={rate}:duration=2', '-ac', str(channels), '-c:a', codec,
        '-movflags', flags, str(source)], check=True, capture_output=True, timeout=30)
    original = source.read_bytes()
    with source.open('rb') as stream:
        stream.seek(3)
        worker.check_mov_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 3
    packets = json.loads(subprocess.check_output([probe, '-v', 'error', '-select_streams', 'a:0',
        '-show_packets', '-show_entries', 'packet=pos,size', '-of', 'json', str(source)], timeout=30))['packets']
    for index in ((len(packets)-1)//4, (len(packets)-1)//2, 3*(len(packets)-1)//4):
        packet = packets[index]
        end = int(packet['pos']) + int(packet['size'])
        assert end < len(original)
        damaged = tmp_path / 'обрізано.m4a'
        damaged.write_bytes(original[:end])
        with damaged.open('rb') as stream:
            stream.seek(2)
            with pytest.raises(AudioError, match='declared MOV box'):
                worker.check_mov_extent(stream, cancelled=lambda: False)
            assert stream.tell() == 2
    assert source.read_bytes() == original


@pytest.mark.parametrize('data', [
    box(b'ftyp', b'isom') + box(b'mdat', b'x'*8),
    box(b'free', b'x', 'extended') + box(b'mdat', b'x'*15, 'eof'),
    box(b'wide') + box(b'uuid', b'x'*16),
    box(b'uuid', b'x'*16, 'extended'),
    box(b'uuid', b'x'*16, 'eof'),
    box(b'free'),
    box(b'mdat', b'', 'eof'),
    box(b'free') + box(b'unknown'[:4], b'\x00'*7),
])
def test_valid_structural_box(tmp_path, data):
    p = tmp_path / 'box'; p.write_bytes(data)
    with p.open('rb') as stream:
        worker.check_mov_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 0


@pytest.mark.parametrize('data', [
    b'x'*n for n in range(1,8)
] + [
    struct.pack('>I4s', n, b'free') for n in range(2,8)
] + [
    struct.pack('>I4s', 1, b'free') + b'x'*n for n in range(8)
] + [
    struct.pack('>I4sQ', 1, b'free', n) for n in range(16)
] + [
    box(b'uuid', b'x'*n, mode) for n in range(16) for mode in ('normal','extended','eof')
] + [
    box(b'mdat', b'x'*20, mode)[:-1] for mode in ('normal','extended')
] + [
    box(b'free') + struct.pack('>I4sQ', 1, b'mdat', 2**64-1),
])
def test_invalid_structural_box(tmp_path, data):
    p = tmp_path / 'box'; p.write_bytes(data)
    with p.open('rb') as stream:
        stream.seek(1)
        with pytest.raises(AudioError, match='declared MOV box'):
            worker.check_mov_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 1


@pytest.mark.parametrize('stop_at', [1,2,3,4,5,6,7,8,9,10])
def test_cancellation_restores_position(tmp_path, stop_at):
    p = tmp_path / 'box'; p.write_bytes(box(b'free')*8)
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= stop_at
    with p.open('rb') as stream:
        stream.seek(3)
        with pytest.raises(InterruptedError):
            worker.check_mov_extent(stream, cancelled=cancelled)
        assert stream.tell() == 3
        assert calls == stop_at


@pytest.mark.parametrize('size', [2**32+16, 2**33+16, 2**36+16])
@pytest.mark.parametrize('short', [False, True])
def test_large_extended_box_geometry(monkeypatch, size, short):
    # Model the file geometry without allocating a multi-GiB file on Windows.
    class Header(io.BytesIO):
        def fileno(self):
            return 1
    monkeypatch.setattr(worker, 'os', SimpleNamespace(
        fstat=lambda _: SimpleNamespace(st_size=size - int(short))))
    with Header(struct.pack('>I4sQ', 1, b'mdat', size)) as stream:
        if short:
            with pytest.raises(AudioError, match='declared MOV box'):
                worker.check_mov_extent(stream, cancelled=lambda: False)
        else:
            worker.check_mov_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 0


@pytest.mark.parametrize('tail,read_offset,invalid', [
    (b'x' * 7, 0, True),
    (struct.pack('>I4s', 2, b'free'), 0, True),
    (box(b'mdat', b'x' * 20)[:-1], 0, True),
    (box(b'free'), 0, False),
    (box(b'mdat', b'x', 'eof'), 0, False),
    (box(b'uuid', b'x' * 16), 0, False),
    (box(b'free', b'x', 'extended'), 0, False),
    (struct.pack('>I4s', 1, b'free') + b'x' * 7, 0, True),
    (struct.pack('>I4s', 1, b'free') + b'x' * 7, 8, True),
    (struct.pack('>I4sQ', 1, b'free', 15), 8, True),
    (box(b'mdat', b'x' * 20, 'extended')[:-1], 8, True),
    (box(b'uuid', b'x' * 16, 'extended'), 8, False),
])
def test_stop_arriving_inside_mov_box_header_read(tmp_path, tail, read_offset, invalid):
    prefix = box(b'ftyp', b'isom')
    original = prefix + tail
    path = tmp_path / 'Україна Ω.m4a'
    path.write_bytes(original)

    class StopOnRead:
        def __init__(self, stream):
            self.stream = stream
            self.stopped = False
            self.extra_reads = 0

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def read(self, size):
            if self.stopped:
                self.extra_reads += 1
            offset = self.stream.tell()
            data = self.stream.read(size)
            if offset == len(prefix) + read_offset and size == 8:
                self.stopped = True
            return data

    with path.open('rb') as raw:
        raw.seek(3)
        wrapped = StopOnRead(raw)
        with pytest.raises(InterruptedError):
            worker.check_mov_extent(wrapped, cancelled=lambda: wrapped.stopped)
        assert wrapped.stopped and wrapped.extra_reads == 0
        assert raw.tell() == 3
        if invalid:
            with pytest.raises(AudioError, match='declared MOV box'):
                worker.check_mov_extent(raw, cancelled=lambda: False)
        else:
            worker.check_mov_extent(raw, cancelled=lambda: False)
        assert raw.tell() == 3
    assert path.read_bytes() == original


class _StopOnMovExtendedHeader(bytes):
    def __new__(cls, data, owner):
        value = super().__new__(cls, data)
        value.owner = owner
        return value

    def __getitem__(self, key):
        if key == slice(None, 4, None):
            self.owner.stopped = True
        return super().__getitem__(key)


class _StopDuringMovRead:
    def __init__(self, stream, *, stop_on_seek=False, extended_header=False):
        self.stream = stream
        self.stop_on_seek = stop_on_seek
        self.extended_header = extended_header
        self.stopped = False
        self.reads = 0

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def seek(self, offset, whence=0):
        result = self.stream.seek(offset, whence)
        if self.stop_on_seek and offset == 0 and whence == 0:
            self.stopped = True
        return result

    def read(self, size=-1):
        data = self.stream.read(size)
        self.reads += 1
        if self.extended_header and self.reads == 1:
            return _StopOnMovExtendedHeader(data, self)
        return data


def test_stop_after_mov_seek_precedes_header_read(tmp_path):
    raw = box(b'free')
    path = tmp_path / 'seek-stop.m4a'
    path.write_bytes(raw)
    with path.open('rb') as stream:
        stream.seek(3)
        observed = _StopDuringMovRead(stream, stop_on_seek=True)
        with pytest.raises(InterruptedError):
            worker.check_mov_extent(observed, cancelled=lambda: observed.stopped)
        assert observed.stopped and observed.reads == 0
        assert stream.tell() == 3
        worker.check_mov_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 3
    assert path.read_bytes() == raw


def test_stop_during_mov_extended_size_parse_precedes_extended_read(tmp_path):
    raw = box(b'mdat', b'', mode='extended')
    path = tmp_path / 'extended-stop.m4a'
    path.write_bytes(raw)
    with path.open('rb') as stream:
        stream.seek(3)
        observed = _StopDuringMovRead(stream, extended_header=True)
        with pytest.raises(InterruptedError):
            worker.check_mov_extent(observed, cancelled=lambda: observed.stopped)
        assert observed.stopped and observed.reads == 1
        assert stream.tell() == 3
        worker.check_mov_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 3
    assert path.read_bytes() == raw
