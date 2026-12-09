"""Conventional Xing/Info frame-count extent, independent of byte extent."""
import shutil
import subprocess

import pytest
from carr_library.audio.media_worker import check_mp3_extent
from carr_library.audio.capture_types import AudioError


def _frame_size(word):
    # Independent MPEG geometry for the generated libmp3lame test corpus.
    version, layer = (word >> 19) & 3, (word >> 17) & 3
    bitrate, freq = (word >> 12) & 15, (word >> 10) & 3
    assert word >> 21 == 0x7ff and version in (0, 2, 3) and layer == 1
    assert 0 < bitrate < 15 and freq < 3
    rate = (44100, 48000, 32000)[freq] // {0: 4, 2: 2, 3: 1}[version]
    table = ([0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]
             if version == 3 else [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160])
    return (144000 if version == 3 else 72000) * table[bitrate] // rate + ((word >> 9) & 1)


def _layout(raw):
    start = 0
    if raw[:3] == b'ID3':
        for byte in raw[6:10]:
            start = (start << 7) | byte
        start += 10 + (10 if raw[3] == 4 and raw[5] & 16 else 0)
    word = int.from_bytes(raw[start:start + 4], 'big')
    version, mono = (word >> 19) & 3, (word >> 6) & 3 == 3
    marker = start + 4 + ((17 if mono else 32) if version == 3 else (9 if mono else 17))
    assert raw[marker:marker + 4] in (b'Xing', b'Info')
    assert int.from_bytes(raw[marker + 4:marker + 8], 'big') & 3 == 3
    ends = []
    offset = start
    while offset < len(raw):
        offset += _frame_size(int.from_bytes(raw[offset:offset + 4], 'big'))
        assert offset <= len(raw)
        ends.append(offset)
    count = int.from_bytes(raw[marker + 8:marker + 12], 'big')
    assert count == len(ends) - 1
    return start, marker, ends, count


@pytest.fixture(scope='module', params=[(r, c, mode) for r in (8000, 11025, 16000, 22050, 24000, 32000, 44100, 48000)
                                       for c in (1, 2) for mode in ('cbr', 'vbr')])
def corpus(request, tmp_path_factory):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('local FFmpeg unavailable')
    rate, channels, mode = request.param
    path = tmp_path_factory.mktemp('mp3-count') / 'джерело.mp3'
    options = ['-b:a', '32k'] if mode == 'cbr' else ['-q:a', '5']
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
                    f'sine=frequency=377:sample_rate={rate}:duration=2', '-ac', str(channels),
                    '-c:a', 'libmp3lame', *options, str(path)], check=True, capture_output=True)
    original = path.read_bytes()
    return original, _layout(original)


@pytest.mark.parametrize('case', ['original', 'count-only', 'count-only-trailer', 'count-only-short-one',
                                  'count-only-short-half', 'count-only-short-tag', 'count-only-partial',
                                  'shortened-byte-extent-one', 'shortened-byte-extent-half',
                                  'count-zero', 'no-declared-extent', 'unknown-trailer'])
def test_frame_count_extent(corpus, tmp_path, case):
    original, (start, marker, ends, count) = corpus
    raw = bytearray(original)
    if case.startswith('count-only') or case in ('count-zero', 'unknown-trailer'):
        raw[marker + 4:marker + 8] = (1).to_bytes(4, 'big')
    if case == 'count-zero':
        raw[marker + 8:marker + 12] = bytes(4)
        raw = raw[:ends[-2]]
    elif case == 'no-declared-extent':
        raw[marker + 4:marker + 8] = bytes(4)
        raw = raw[:ends[-2]]
    elif case == 'unknown-trailer':
        raw = raw[:ends[-2]] + b'UNRECOGNIZED TRAILER'
    elif case in ('count-only-short-one', 'shortened-byte-extent-one', 'count-only-short-tag'):
        raw = raw[:ends[-2]]
    elif case in ('count-only-short-half', 'shortened-byte-extent-half'):
        raw = raw[:ends[-1 - count // 2]]
    elif case == 'count-only-partial':
        raw = raw[:ends[-2] + 4]
    if case.startswith('shortened-byte-extent'):
        raw[marker + 12:marker + 16] = (len(raw) - start).to_bytes(4, 'big')
    if case in ('count-only-trailer', 'count-only-short-tag'):
        raw += b'TAG' + bytes(125)
    path = tmp_path / 'перевірка.mp3'
    path.write_bytes(raw)
    should_reject = case.startswith(('count-only-short', 'shortened-byte-extent')) or case == 'count-only-partial'
    with path.open('rb') as stream:
        stream.seek(2)
        if should_reject:
            with pytest.raises(AudioError, match='declared MP3 frame count'):
                check_mp3_extent(stream, cancelled=lambda: False)
        else:
            check_mp3_extent(stream, cancelled=lambda: False)
        assert stream.tell() == 2
    assert path.read_bytes() == raw


@pytest.mark.parametrize('cancel_at', [2, 3, 5, 12])
def test_frame_count_walk_cancellation(corpus, tmp_path, cancel_at):
    original, (_, marker, _, _) = corpus
    raw = bytearray(original)
    raw[marker + 4:marker + 8] = (1).to_bytes(4, 'big')
    path = tmp_path / 'скасування.mp3'
    path.write_bytes(raw)
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        if calls == cancel_at:
            raise TimeoutError('synthetic stop')
        return False
    with path.open('rb') as stream:
        stream.seek(5)
        with pytest.raises(TimeoutError, match='synthetic stop'):
            check_mp3_extent(stream, cancelled=cancelled)
        assert stream.tell() == 5
    assert calls == cancel_at
