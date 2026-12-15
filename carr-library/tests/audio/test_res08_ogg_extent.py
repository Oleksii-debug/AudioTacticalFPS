import shutil
import subprocess

import pytest
from carr_library.audio.media_worker import check_ogg_extent
from carr_library.audio.capture_types import AudioError


def pages(raw):
    start = 0
    while start < len(raw):
        n = raw[start + 26]
        end = start + 27 + n + sum(raw[start + 27:start + 27 + n])
        yield raw[start:end]
        start = end


def with_crc(raw):
    # Independent MSB-first reference (not zlib/reflection).
    data = raw[:22] + bytes(4) + raw[26:]
    crc = 0
    for value in data:
        crc ^= value << 24
        for _ in range(8):
            crc = ((crc << 1) ^ (0x04c11db7 if crc & 0x80000000 else 0)) & 0xffffffff
    return data[:22] + crc.to_bytes(4, 'little') + data[26:]


def page(serial, sequence, flags, payload=b'x'):
    return with_crc(b'OggS\x00' + bytes([flags]) + bytes(8)
            + serial.to_bytes(4, 'little') + sequence.to_bytes(4, 'little')
            + bytes(4) + b'\x01' + bytes([len(payload)]) + payload)


def validate(tmp_path, raw, *, cancelled=lambda: False):
    path = tmp_path / 'перевірка.ogg'
    path.write_bytes(raw)
    with path.open('rb') as stream:
        stream.seek(2)
        try:
            check_ogg_extent(stream, cancelled=cancelled)
        finally:
            assert stream.tell() == 2


@pytest.mark.parametrize('raw', [page(1, 0, 6),
    page(1, 0, 2) + page(1, 1, 4),
    page(1, 0, 2) + page(2, 0, 2) + page(1, 1, 4) + page(2, 1, 4),
    page(1, 0, 6) + page(2, 0, 6)])
def test_valid_structural_layout(tmp_path, raw):
    validate(tmp_path, raw)


@pytest.mark.parametrize('raw', [b'', b'OggS', page(1, 0, 2),
    page(1, 0, 2) + page(1, 2, 4), page(1, 0, 6)[:-1],
    page(1, 0, 2) + page(2, 0, 6), page(1, 0, 2) + page(1, 0, 6),
    page(1, 1, 6), page(1, 0, 4), page(1, 0, 6) + b'junk'])
def test_incomplete_structural_layout(tmp_path, raw):
    with pytest.raises(AudioError, match='incomplete Ogg'):
        validate(tmp_path, raw)


def test_cancellation_restores_position(tmp_path):
    def cancelled():
        raise TimeoutError('cancelled')
    with pytest.raises(TimeoutError):
        validate(tmp_path, page(1, 0, 6), cancelled=cancelled)


@pytest.mark.parametrize('codec', ['libopus', 'libvorbis'])
@pytest.mark.parametrize('channels', [1, 2])
def test_real_ogg_and_complete_page_truncation(tmp_path, codec, channels):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('local FFmpeg unavailable')
    path = tmp_path / 'джерело.ogg'
    subprocess.run([ffmpeg, '-hide_banner', '-v', 'error', '-f', 'lavfi',
        '-i', 'sine=frequency=440:sample_rate=48000:duration=4', '-ac', str(channels),
        '-c:a', codec, str(path)], check=True, capture_output=True)
    raw = path.read_bytes()
    blocks = list(pages(raw))
    assert len(blocks) >= 4
    validate(tmp_path, raw)
    # Complete-page prefix: no incomplete header or payload to alert the decoder.
    truncated = b''.join(blocks[:-1])
    prefix = tmp_path / 'prefix.ogg'
    prefix.write_bytes(truncated)
    decode = subprocess.run([ffmpeg, '-hide_banner', '-v', 'error', '-xerror',
        '-i', str(prefix), '-f', 'null', '-'], capture_output=True)
    # Decoder behavior can vary by version; structural rejection must not.
    print(codec, channels, 'prefix ffmpeg exit', decode.returncode)
    with pytest.raises(AudioError, match='incomplete Ogg'):
        validate(tmp_path, truncated)
    with pytest.raises(AudioError, match='incomplete Ogg'):
        validate(tmp_path, b''.join(blocks[:2] + blocks[3:]))
    with pytest.raises(AudioError, match='incomplete Ogg'):
        validate(tmp_path, raw[:-1])


def test_active_stream_limit(tmp_path):
    raw = b''.join(page(i, 0, 2) for i in range(65))
    raw += b''.join(page(i, 1, 4) for i in range(65))
    with pytest.raises(AudioError, match='incomplete Ogg'):
        validate(tmp_path, raw)


def test_real_chained_and_multiplexed(tmp_path):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('local FFmpeg unavailable')
    source = 'sine=frequency=440:sample_rate=48000:duration=2'
    first, second, multi = (tmp_path / name for name in ('one.ogg', 'two.ogg', 'multi.ogg'))
    for path in (first, second):
        subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', source,
                        '-c:a', 'libopus', str(path)], check=True, capture_output=True)
    validate(tmp_path, first.read_bytes() + second.read_bytes())
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', source,
                    '-map', '0:a', '-map', '0:a', '-c:a', 'libopus', str(multi)],
                   check=True, capture_output=True)
    validate(tmp_path, multi.read_bytes())



@pytest.mark.parametrize('offset', [6, 22, 23, 24, 25, 28])
def test_ogg_crc_rejects_mutated_header_or_payload(tmp_path, offset):
    raw = bytearray(page(1, 0, 6))
    raw[offset] ^= 1
    with pytest.raises(AudioError, match='CRC mismatch'):
        validate(tmp_path, raw)


@pytest.mark.parametrize('codec', ['libopus', 'libvorbis'])
def test_real_ogg_crc_rejects_payload_mutation(tmp_path, codec):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('local FFmpeg unavailable')
    source = tmp_path / 'original.ogg'
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        'sine=frequency=440:sample_rate=48000:duration=4', '-c:a', codec,
        str(source)], check=True, capture_output=True)
    blocks = list(pages(source.read_bytes()))
    validate(tmp_path, b''.join(blocks))
    broken = bytearray(blocks[2]); broken[-1] ^= 1
    blocks[2] = bytes(broken)
    raw = b''.join(blocks)
    damaged = tmp_path / 'damaged.ogg'
    damaged.write_bytes(raw)
    result = subprocess.run([ffmpeg, '-v', 'error', '-xerror', '-i', str(damaged),
        '-f', 'null', '-'], capture_output=True)
    print(codec, 'damaged page ffmpeg exit', result.returncode)
    with pytest.raises(AudioError, match='CRC mismatch'):
        validate(tmp_path, raw)


def test_maximum_page_payload(tmp_path):
    raw = (b'OggS\x00\x06' + bytes(8) + (1).to_bytes(4, 'little')
           + bytes(8) + b'\xff' + bytes([255])*254 + b'\xfe' + bytes(255*254+254))
    validate(tmp_path, with_crc(raw))


class _StopAfterRead:
    def __init__(self, stream, stop_at):
        self.stream, self.stop_at = stream, stop_at
        self.reads = 0
        self.stopped = False

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def read(self, size=-1):
        data = self.stream.read(size)
        self.reads += 1
        if self.reads == self.stop_at:
            self.stopped = True
        return data


@pytest.mark.parametrize('raw,stop_at', [
    (b'OggS', 1),
    (page(1, 0, 6)[:27], 2),
    (page(1, 0, 6)[:-1] + b'y', 3),
])
def test_stop_wins_over_late_invalid_read(tmp_path, raw, stop_at):
    path = tmp_path / 'перевірка Ω.ogg'
    path.write_bytes(raw)
    with path.open('rb') as stream:
        stream.seek(1)
        observed = _StopAfterRead(stream, stop_at)
        try:
            with pytest.raises(InterruptedError):
                check_ogg_extent(observed, cancelled=lambda: observed.stopped)
        finally:
            assert stream.tell() == 1
        assert observed.reads == stop_at
        with pytest.raises(AudioError):
            check_ogg_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 1
    assert path.read_bytes() == raw


@pytest.mark.parametrize('stop_at', [1, 2, 3])
def test_stop_at_valid_read_and_fresh_retry(tmp_path, stop_at):
    raw = page(1, 0, 6)
    path = tmp_path / 'повтор Ω.ogg'
    path.write_bytes(raw)
    with path.open('rb') as stream:
        stream.seek(1)
        observed = _StopAfterRead(stream, stop_at)
        with pytest.raises(InterruptedError):
            check_ogg_extent(observed, cancelled=lambda: observed.stopped)
        assert stream.tell() == 1
        assert observed.reads == stop_at
        check_ogg_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 1
    assert path.read_bytes() == raw


class _StopOnOggField(bytes):
    def __new__(cls, data, owner, trigger):
        value = super().__new__(cls, data)
        value.owner = owner
        value.trigger = trigger
        return value

    def __getitem__(self, key):
        if self.trigger == 'segment-count' and key == 26:
            self.owner.stopped = True
        return super().__getitem__(key)

    def __iter__(self):
        if self.trigger == 'payload-size':
            self.owner.stopped = True
        return super().__iter__()


class _StopDuringOggSizing:
    def __init__(self, stream, trigger):
        self.stream = stream
        self.trigger = trigger
        self.reads = 0
        self.stopped = False

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def read(self, size=-1):
        data = self.stream.read(size)
        self.reads += 1
        if self.trigger == 'segment-count' and self.reads == 1:
            return _StopOnOggField(data, self, self.trigger)
        if self.trigger == 'payload-size' and self.reads == 2:
            return _StopOnOggField(data, self, self.trigger)
        return data


@pytest.mark.parametrize(('trigger', 'expected_reads'), [
    ('segment-count', 1),
    ('payload-size', 2),
])
def test_stop_during_ogg_size_derivation_precedes_next_read(tmp_path, trigger, expected_reads):
    raw = page(1, 0, 6)
    path = tmp_path / 'зупинка Ω.ogg'
    path.write_bytes(raw)
    with path.open('rb') as stream:
        stream.seek(2)
        observed = _StopDuringOggSizing(stream, trigger)
        with pytest.raises(InterruptedError):
            check_ogg_extent(observed, cancelled=lambda: observed.stopped)
        assert observed.stopped
        assert observed.reads == expected_reads
        assert stream.tell() == 2
        check_ogg_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 2
    assert path.read_bytes() == raw
