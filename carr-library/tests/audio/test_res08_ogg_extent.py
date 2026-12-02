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


def page(serial, sequence, flags, payload=b'x'):
    return (b'OggS\x00' + bytes([flags]) + bytes(8)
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
