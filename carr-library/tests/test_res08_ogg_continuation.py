"""Ogg packet boundary regression; independent CRC, no private audio."""
import shutil
import subprocess
import struct
import pytest
from carr_library.audio.media_worker import check_ogg_extent
from carr_library.audio.capture_types import AudioError


def _table():
    out = []
    for value in range(256):
        n = value << 24
        for _ in range(8):
            n = ((n << 1) ^ (0x04c11db7 if n & 0x80000000 else 0)) & 0xffffffff
        out.append(n)
    return out


TABLE = _table()


def with_crc(raw):
    raw = raw[:22] + bytes(4) + raw[26:]
    crc = 0
    for b in raw:
        crc = ((crc << 8) & 0xffffffff) ^ TABLE[(crc >> 24) ^ b]
    return raw[:22] + crc.to_bytes(4, 'little') + raw[26:]


def page(serial, sequence, flags, lacing):
    return with_crc(b'OggS\x00' + bytes([flags]) + bytes(8)
                    + struct.pack('<II', serial, sequence) + bytes(4)
                    + bytes([len(lacing), *lacing]) + b'X' * sum(lacing))


def validate(tmp_path, raw, *, cancelled=lambda: False):
    path = tmp_path / 'перевірка.ogg'
    path.write_bytes(raw)
    with path.open('rb') as stream:
        stream.seek(3)
        try:
            check_ogg_extent(stream, cancelled=cancelled)
        finally:
            assert stream.tell() == 3
    assert path.read_bytes() == raw


# Different packet geometries, including maximum page segment table and
# zero-length packet terminators; interleaving must not leak pending state.
@pytest.mark.parametrize('first', [(0,), (1,), (254,), (255,), (255,0),
    (255,254), (1,255), (255,255), (255,)*255])
@pytest.mark.parametrize('last', [(0,), (1,), (254,), (255,0), (255,255,1)])
@pytest.mark.parametrize('interleaved', [False, True])
@pytest.mark.parametrize('flip', [False, True])
def test_continuation_geometry(tmp_path, first, last, interleaved, flip):
    needs_continuation = first[-1] == 255
    a = page(10, 0, 2, first)
    # Other stream has opposite pending state to detect global-state bugs.
    b = page(20, 0, 2, (0,) if needs_continuation else (255,)) if interleaved else b''
    c = page(10, 1, 4 | (needs_continuation ^ flip), last)
    d = page(20, 1, 4 | (not needs_continuation), (0,)) if interleaved else b''
    if flip:
        with pytest.raises(AudioError, match='continuation mismatch'):
            validate(tmp_path, a + b + c + d)
    else:
        validate(tmp_path, a + b + c + d)


@pytest.mark.parametrize('unfinished', [(255,), (0,255), (255,255), (255,)*255])
@pytest.mark.parametrize('split', [False, True])
def test_eos_rejects_unterminated_packet(tmp_path, unfinished, split):
    raw = (page(1,0,2,(255,)) + page(1,1,5,unfinished) if split
           else page(1,0,6,unfinished))
    with pytest.raises(AudioError, match='incomplete at end'):
        validate(tmp_path, raw)


@pytest.mark.parametrize('pending', [False, True])
@pytest.mark.parametrize('empty_count', [1,2,4])
def test_empty_page_preserves_pending_state(tmp_path, pending, empty_count):
    raw = page(1,0,2,(255,) if pending else (0,))
    raw += b''.join(page(1,i+1,0,()) for i in range(empty_count))
    raw += page(1,empty_count+1,4|pending,(0,))
    validate(tmp_path,raw)


@pytest.mark.parametrize('pending', [False, True])
def test_empty_eos(tmp_path, pending):
    raw = page(1,0,2,(255,) if pending else (0,)) + page(1,1,4,())
    if pending:
        with pytest.raises(AudioError, match='incomplete at end'):
            validate(tmp_path, raw)
    else:
        validate(tmp_path, raw)


def pages(raw):
    offset = 0
    while offset < len(raw):
        n = raw[offset+26]
        end = offset+27+n+sum(raw[offset+27:offset+27+n])
        yield raw[offset:end]
        offset = end


@pytest.mark.parametrize('codec', ['libopus','libvorbis'])
@pytest.mark.parametrize('channels', [1,2])
@pytest.mark.parametrize('rate', [24000,44100,48000])
def test_real_rechecks_valid_crc_wrong_continuation(tmp_path,codec,channels,rate):
    ffmpeg=shutil.which('ffmpeg')
    if not ffmpeg: pytest.skip('local FFmpeg unavailable')
    path=tmp_path/'source.ogg'
    subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i',
        f'sine=frequency=440:sample_rate={rate}:duration=3','-ac',str(channels),
        '-c:a',codec,str(path)],check=True,capture_output=True)
    raw=path.read_bytes()
    validate(tmp_path,raw)
    blocks=list(pages(raw))
    index=next(i for i,p in enumerate(blocks) if i>=2 and not p[5]&7 and p[26])
    p=blocks[index]
    blocks[index]=with_crc(p[:5]+bytes([p[5]^1])+p[6:])
    with pytest.raises(AudioError,match='continuation mismatch'):
        validate(tmp_path,b''.join(blocks))


@pytest.mark.parametrize('codec', ['libopus','libvorbis'])
def test_real_large_metadata_continues_across_pages(tmp_path,codec):
    ffmpeg=shutil.which('ffmpeg')
    if not ffmpeg: pytest.skip('local FFmpeg unavailable')
    path=tmp_path/'large.ogg'
    # Windows CreateProcess limits the entire command line to 32767 UTF-16
    # units. Keep the 70 KB comment in a local FFmetadata input, not argv.
    metadata = tmp_path / 'metadata.txt'
    metadata.write_text(';FFMETADATA1\ncomment=' + 'x'*70000 + '\n', encoding='utf-8')
    subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i',
        'sine=frequency=440:sample_rate=48000:duration=1','-f','ffmetadata',
        '-i',str(metadata),'-map','0:a','-map_metadata','1','-c:a',codec,str(path)],
        check=True,capture_output=True)
    raw=path.read_bytes()
    validate(tmp_path,raw)
    blocks=list(pages(raw)); i=next(i for i,p in enumerate(blocks) if p[5]&1)
    p=blocks[i]; blocks[i]=with_crc(p[:5]+bytes([p[5]^1])+p[6:])
    with pytest.raises(AudioError,match='continuation mismatch'):
        validate(tmp_path,b''.join(blocks))
