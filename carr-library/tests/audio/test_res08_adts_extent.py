"""ADTS frame extent checks do not infer missing complete frames."""
from hashlib import sha256
import json
import shutil
import subprocess

import pytest
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioError


def adts(size=16, crc=False, frequency=3):
    header = bytes((0xff, 0xf0 if crc else 0xf1, 0x40 | (frequency << 2),
        0x40 | ((size >> 11) & 3), (size >> 3) & 255, ((size & 7) << 5) | 31, 0xfc))
    return header + b'\x00' * max(0, size - len(header))


def id3(size=3, version=4, footer=False):
    header = b'ID3' + bytes((version, 0, 16 if footer else 0,
        (size >> 21) & 127, (size >> 14) & 127, (size >> 7) & 127, size & 127))
    return header + b'\x00'*size + (b'3DI'+header[3:] if footer else b'')


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 32000, 44100, 48000, 96000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('tagged', [False, True])
def test_real_adts_extents(tmp_path, rate, channels, tagged):
    binary, probe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not binary or not probe:
        pytest.skip('local FFmpeg unavailable')
    source = tmp_path / 'джерело.aac'
    metadata = ['-write_id3v2', '1', '-metadata', 'title=Тест'] if tagged else []
    subprocess.run([binary, '-v', 'error', '-f', 'lavfi', '-i',
        f'sine=sample_rate={rate}:duration=2', '-ac', str(channels), '-c:a', 'aac',
        *metadata, '-f', 'adts', str(source)], check=True, capture_output=True, timeout=30)
    original = source.read_bytes()
    with source.open('rb') as stream:
        stream.seek(3)
        worker.check_adts_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 3
    packets = json.loads(subprocess.check_output([probe, '-v', 'error', '-select_streams', 'a:0',
        '-show_packets', '-show_entries', 'packet=pos,size', '-of', 'json', str(source)], timeout=30))['packets']
    packet = packets[len(packets)//2]
    start, size = int(packet['pos']), int(packet['size'])
    assert size > 7 and start > 0
    damaged = tmp_path / 'обрізано.aac'
    for length in (1, 2, 3, 4, 5, 6, 7, size-1):
        damaged.write_bytes(original[:start+length])
        with damaged.open('rb') as stream:
            stream.seek(2)
            with pytest.raises(AudioError, match='declared ADTS frame'):
                worker.check_adts_extent(stream, cancelled=lambda: False)
            assert stream.tell() == 2
    # No total count is carried in ADTS, so an exact frame boundary is unknown.
    damaged.write_bytes(original[:start])
    with damaged.open('rb') as stream:
        worker.check_adts_extent(stream, cancelled=lambda: False)
    assert source.read_bytes() == original


@pytest.mark.parametrize('data', [
    adts(), adts(crc=True), adts(9, crc=True), adts(7),
    adts(8191), adts(7)+adts(19), id3()+adts(), id3(version=2)+adts(),
    id3(version=3)+adts(), id3(footer=True)+adts(),
    adts()+id3()+adts(), adts()+id3(footer=True)+adts(),
    adts()+b'TAG'+b'\x00'*125, adts()+b'unknown', b'other framing',
    adts()+adts(frequency=13),
], ids=lambda data: f'{len(data)}-bytes-{sha256(data).hexdigest()[:12]}')
def test_valid_or_unqualified_adts(tmp_path, data):
    p = tmp_path / 'frame.aac'; p.write_bytes(data)
    with p.open('rb') as stream:
        stream.seek(1)
        worker.check_adts_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 1


@pytest.mark.parametrize('data', [
    adts()+adts(16)[:n] for n in range(1,16)
] + [
    adts()+adts(18, crc=True)[:n] for n in range(1,18)
] + [
    adts(size) for size in range(7)
] + [
    adts(size, crc=True) for size in range(9)
] + [
    id3(300)[:n] for n in (10, 11, 100, 309)
] + [
    adts()+id3(300, footer=True)[:-1], adts()+adts(8191)[:-1],
], ids=lambda data: f'{len(data)}-bytes-{sha256(data).hexdigest()[:12]}')
def test_invalid_adts(tmp_path, data):
    p = tmp_path / 'frame.aac'; p.write_bytes(data)
    with p.open('rb') as stream:
        stream.seek(1)
        with pytest.raises(AudioError, match='declared ADTS frame'):
            worker.check_adts_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 1


@pytest.mark.parametrize('stop_at', list(range(1,11)))
def test_cancellation_restores_position(tmp_path, stop_at):
    p = tmp_path / 'frame.aac'; p.write_bytes(adts()*8)
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= stop_at
    with p.open('rb') as stream:
        stream.seek(3)
        with pytest.raises(InterruptedError):
            worker.check_adts_extent(stream, cancelled=cancelled)
        assert stream.tell() == 3
        assert calls == stop_at



@pytest.mark.parametrize('tail,invalid', [
    (b'unknown', False), (b'\xff', True), (b'\xff\x00', False),
    (adts(frequency=13), False), (adts(16)[:6], True),
    (adts(16)[:-1], True), (adts(6), True), (b'ID3', True),
    (id3(version=5), False), (id3(300)[:10], True),
    (adts(), False), (id3(footer=True), False),
])
def test_stop_arriving_inside_final_adts_header_read(tmp_path, tail, invalid):
    prefix = adts()
    original = prefix + tail
    path = tmp_path / 'Україна Ω.aac'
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
            if offset == len(prefix) and size == 10:
                self.stopped = True
            return data

    with path.open('rb') as raw:
        raw.seek(3)
        wrapped = StopOnRead(raw)
        with pytest.raises(InterruptedError):
            worker.check_adts_extent(wrapped, cancelled=lambda: wrapped.stopped)
        assert wrapped.stopped and wrapped.extra_reads == 0
        assert raw.tell() == 3
        if invalid:
            with pytest.raises(AudioError, match='declared ADTS frame'):
                worker.check_adts_extent(raw, cancelled=lambda: False)
        else:
            worker.check_adts_extent(raw, cancelled=lambda: False)
        assert raw.tell() == 3
    assert path.read_bytes() == original
