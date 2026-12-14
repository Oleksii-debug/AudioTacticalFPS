import json
from pathlib import Path
import shutil
import subprocess

import pytest
from carr_library.audio.media_worker import check_mp3_extent
from carr_library.audio.capture_types import AudioError


def validate(path, *, cancelled=lambda: False):
    with path.open('rb') as stream:
        stream.seek(2)
        try:
            check_mp3_extent(stream, cancelled=cancelled)
        finally:
            assert stream.tell() == 2


@pytest.mark.parametrize('rate', [8000, 22050, 44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('vbr', [False, True])
@pytest.mark.parametrize('xing', [False, True])
def test_real_mp3_byte_extent(tmp_path, rate, channels, vbr, xing):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('local FFmpeg unavailable')
    ffprobe = Path(ffmpeg).with_name('ffprobe' + Path(ffmpeg).suffix)
    assert ffprobe.is_file(), 'FFprobe must accompany the selected FFmpeg runtime'
    path = tmp_path / 'джерело.mp3'
    options = ['-q:a', '4'] if vbr else ['-b:a', '32k' if rate < 32000 else '64k']
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        f'sine=frequency=440:sample_rate={rate}:duration=3', '-ac', str(channels),
        '-c:a', 'libmp3lame', *options, '-write_xing', str(int(xing)), str(path)],
        check=True, capture_output=True)
    original = path.read_bytes()
    validate(path)
    # Use the independent demuxer on the intact source, not a byte midpoint
    # or the production frame-size helper. Test both sides of the contract.
    probe = subprocess.run([str(ffprobe), '-v', 'error', '-select_streams', 'a:0',
        '-show_packets', '-show_entries', 'packet=pos,size', '-of', 'json', str(path)],
        check=True, capture_output=True)
    packets = json.loads(probe.stdout)['packets']
    assert len(packets) >= 4
    middle = len(packets) // 2
    boundary = int(packets[middle]['pos'])
    size = int(packets[middle]['size'])
    assert int(packets[middle-1]['pos']) + int(packets[middle-1]['size']) == boundary
    assert boundary + size == int(packets[middle+1]['pos'])
    assert size > 4 and 0 < boundary < boundary + size < len(original)
    prefix = original[:boundary]
    path.write_bytes(prefix)
    if xing:
        with pytest.raises(AudioError, match='declared MP3'):
            validate(path)
    else:
        validate(path)  # No independent total; a complete frame prefix is ambiguous.
    assert path.read_bytes() == prefix
    for cut in (boundary + 4, boundary + size - 1):
        damaged = original[:cut]
        path.write_bytes(damaged)
        with pytest.raises(AudioError, match='declared MP3'):
            validate(path)
        assert path.read_bytes() == damaged


@pytest.mark.parametrize('raw', [b'ID3\x03\x00\x00\x00\x00\x01\x00',
    b'ID3\x04\x00\x10\x00\x00\x00\x01'])
def test_truncated_id3_extent(tmp_path, raw):
    path = tmp_path / 'tag.mp3'
    path.write_bytes(raw)
    with pytest.raises(AudioError, match='declared MP3'):
        validate(path)


def test_cancellation_restores_position(tmp_path):
    path = tmp_path / 'cancel.mp3'
    path.write_bytes(b'unknown')
    def cancelled():
        raise TimeoutError('cancelled')
    with pytest.raises(TimeoutError):
        validate(path, cancelled=cancelled)


# MPEG-2 Layer III, mono, 24 kHz / 64 kbit/s: independently known 192-byte frame.
_FRAME_BYTES = 192
_FRAME = bytes.fromhex('fff384c0') + bytes(_FRAME_BYTES - 4)
_LONG_FRAMES = 4096


@pytest.mark.parametrize('indexed', [False, True])
@pytest.mark.parametrize('mode', ['exact', 'partial', 'missing', 'cancel'])
def test_long_mp3_scan_bounded_checkpoints(tmp_path, indexed, mode):
    path = tmp_path / 'довгий потік.mp3'
    data = _FRAME * _LONG_FRAMES
    if indexed:
        # Mono MPEG-2 unprotected header: Xing starts at byte 13.
        info = bytearray(_FRAME)
        info[13:25] = b'Info' + (1).to_bytes(4, 'big') + _LONG_FRAMES.to_bytes(4, 'big')
        data = bytes(info) + data
    if mode == 'partial':
        data = data[:-1]
    elif mode == 'missing':
        data = data[:-_FRAME_BYTES]
    path.write_bytes(data)
    offsets = []
    with path.open('rb') as stream:
        stream.seek(2)

        # Fixed-header Stop checkpoints run before the bounded frame walk.
        stop_after = 36 + (4 if indexed else 3)

        def cancelled():
            offsets.append(stream.tell())
            return mode == 'cancel' and len(offsets) == stop_after

        if mode == 'cancel':
            with pytest.raises(InterruptedError):
                check_mp3_extent(stream, cancelled=cancelled)
            assert len(offsets) == stop_after
            assert 32 * _FRAME_BYTES < offsets[-1] <= 4 * 32 * _FRAME_BYTES + _FRAME_BYTES
        elif mode == 'partial' or (mode == 'missing' and indexed):
            with pytest.raises(AudioError, match='declared MP3'):
                check_mp3_extent(stream, cancelled=cancelled)
        else:
            check_mp3_extent(stream, cancelled=cancelled)
        assert stream.tell() == 2
    if mode == 'cancel':
        scan_offsets = offsets
    else:
        # The cursor-restoration settlement performs one final cancellation
        # poll after seek(position); it is not a frame-scan checkpoint.
        assert offsets[-1] == 2
        scan_offsets = offsets[:-1]
        # Eager first-block checks preserve short-scan Stop behavior; later
        # full checks are bounded to one per 32 frames, including final checks.
        assert 159 <= len(scan_offsets) <= 166
    assert all(
        b - a <= 32 * _FRAME_BYTES
        for a, b in zip(scan_offsets, scan_offsets[1:])
    )
    assert path.read_bytes() == data


@pytest.mark.parametrize('mode', ['exact', 'partial', 'cancel'])
def test_long_mp3_id3_boundary_bounded_checkpoints(mode):
    from io import BytesIO
    from carr_library.audio.media_worker import _mp3_id3v1_boundary

    data = _FRAME * _LONG_FRAMES
    if mode == 'partial':
        data = data[:-1]
    stream = BytesIO(data + b'TAG' + bytes(125))
    offsets = []

    def cancelled():
        offsets.append(stream.tell())
        return mode == 'cancel' and len(offsets) == 35

    if mode == 'cancel':
        with pytest.raises(InterruptedError):
            _mp3_id3v1_boundary(stream, 0, len(data), cancelled=cancelled)
        assert len(offsets) == 35
        assert 32 * _FRAME_BYTES < offsets[-1] <= 3 * 32 * _FRAME_BYTES
    else:
        assert _mp3_id3v1_boundary(stream, 0, len(data), cancelled=cancelled) is (mode == 'exact')
        assert 159 <= len(offsets) <= 162
    assert all(b - a <= 32 * _FRAME_BYTES for a, b in zip(offsets, offsets[1:]))


@pytest.mark.parametrize('rate,channels,side', [(24000, 1, 13), (44100, 2, 36)])
@pytest.mark.parametrize('metadata', ['no-count-or-bytes', 'unknown-flags', 'zero-count', 'bytes-only'])
@pytest.mark.parametrize('partial', [False, True])
def test_real_mp3_with_unusable_xing_count_retains_frame_extent(tmp_path, rate, channels, side, metadata, partial):
    ffmpeg = shutil.which('ffmpeg')
    assert ffmpeg, 'local FFmpeg required for this test'
    ffprobe = Path(ffmpeg).with_name('ffprobe' + Path(ffmpeg).suffix)
    assert ffprobe.is_file()
    path = tmp_path / 'реальний потік Ω.mp3'
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        f'sine=frequency=440:sample_rate={rate}:duration=2', '-ac', str(channels),
        '-c:a', 'libmp3lame', '-b:a', '64k', '-write_xing', '1', str(path)],
        check=True, capture_output=True)
    original = path.read_bytes()
    validate(path)
    assert original[:3] == b'ID3'
    tag_size = 0
    for b in original[6:10]:
        assert b < 128
        tag_size = (tag_size << 7) | b
    start = 10 + tag_size + (10 if original[3] == 4 and original[5] & 16 else 0)
    marker = start + side
    assert original[marker:marker + 4] in (b'Info', b'Xing')
    probe = subprocess.run([str(ffprobe), '-v', 'error', '-select_streams', 'a:0',
        '-show_packets', '-show_entries', 'packet=pos,size', '-of', 'json', str(path)],
        check=True, capture_output=True)
    packets = json.loads(probe.stdout)['packets']
    last = packets[-1]
    boundary, size = int(last['pos']), int(last['size'])
    assert size > 4 and boundary + size == len(original)
    data = bytearray(original[:boundary + size - 1] if partial else original)
    flags = {'no-count-or-bytes': 0, 'unknown-flags': 16, 'zero-count': 1, 'bytes-only': 2}[metadata]
    data[marker + 4:marker + 8] = flags.to_bytes(4, 'big')
    data[marker + 8:marker + 12] = (len(data) - start if flags == 2 else 0).to_bytes(4, 'big')
    path.write_bytes(data)
    if partial:
        with pytest.raises(AudioError, match='declared MP3 frame extent is truncated'):
            validate(path)
    else:
        validate(path)
    assert path.read_bytes() == data

class _StopAfterMP3HeaderRead:
    def __init__(self, stream, at, short):
        self.stream = stream
        self.at = at
        self.short = short
        self.reads = 0
        self.stopped = False

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def read(self, size):
        self.reads += 1
        raw = self.stream.read(size)
        if self.reads == self.at:
            self.stopped = True
            return raw[:-1] if self.short else raw
        return raw


@pytest.mark.parametrize('at', [1, 2, 3, 4], ids=['id3', 'frame', 'info', 'lengths'])
@pytest.mark.parametrize('short', [False, True], ids=['full', 'short'])
def test_stop_during_mp3_fixed_header_read(tmp_path, at, short):
    ffmpeg = shutil.which('ffmpeg')
    assert ffmpeg, 'local FFmpeg required for this test'
    path = tmp_path / 'реальний потік Ω.mp3'
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        'sine=frequency=440:sample_rate=24000:duration=2', '-ac', '1',
        '-c:a', 'libmp3lame', '-b:a', '64k', '-write_xing', '1', str(path)],
        check=True, capture_output=True)
    original = path.read_bytes()
    assert original[:3] == b'ID3'
    with path.open('rb') as stream:
        stream.seek(2)
        wrapped = _StopAfterMP3HeaderRead(stream, at, short)
        with pytest.raises(InterruptedError):
            check_mp3_extent(wrapped, cancelled=lambda: wrapped.stopped)
        assert wrapped.stopped and wrapped.reads == at
        assert stream.tell() == 2
        check_mp3_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 2
    assert path.read_bytes() == original


@pytest.mark.parametrize('flags', [1, 3])
@pytest.mark.parametrize('cut', [29, _FRAME_BYTES - 1])
def test_indexed_first_frame_cannot_be_physically_partial(tmp_path, flags, cut):
    # The first MPEG-2 frame itself has a known 192-byte extent, even
    # when the Info count describes only following audio frames.
    info = bytearray(_FRAME)
    info[13:29] = (b'Info' + flags.to_bytes(4, 'big')
                   + (1).to_bytes(4, 'big') + bytes(4))
    path = tmp_path / 'неповний початковий кадр.mp3'
    full = bytes(info) + _FRAME
    path.write_bytes(full)
    validate(path)
    damaged = bytes(info[:cut])
    path.write_bytes(damaged)
    with pytest.raises(AudioError, match='declared MP3 byte extent is truncated'):
        validate(path)
    assert path.read_bytes() == damaged
    path.write_bytes(full)
    validate(path)
    assert path.read_bytes() == full

