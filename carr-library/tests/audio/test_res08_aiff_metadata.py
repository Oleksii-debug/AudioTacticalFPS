"""AIFF ID3 must preserve the reviewed metadata without altering PCM."""
import json
from pathlib import Path
import struct
import subprocess
import wave

import pytest

from carr_library.audio.media_types import ConversionPreset
from carr_library.audio.media_worker import encoding_options
from carr_library.audio.runtime import resolve_ffmpeg


TAGS = {'title': '  Розділ 😀  ', 'artist': 'Автор Ω', 'album': 'Альбом 日本語'}


@pytest.mark.parametrize('field', ['title', 'artist', 'album'])
def test_aiff_explicit_tag_enables_id3(field):
    options = encoding_options(ConversionPreset(format='aiff', **{field: TAGS[field]}))
    assert options.count('-write_id3v2') == 1
    assert options[options.index('-write_id3v2') + 1] == '1'


@pytest.mark.parametrize('format', ['wav', 'flac', 'mp3', 'opus', 'm4a', 'm4b', 'ogg', 'wma'])
def test_aiff_id3_switch_is_not_applied_to_other_muxers(format):
    assert '-write_id3v2' not in encoding_options(ConversionPreset(format=format, **TAGS))


def test_aiff_without_reviewed_tags_does_not_add_id3():
    assert '-write_id3v2' not in encoding_options(ConversionPreset(format='aiff'))


@pytest.mark.parametrize('bits,channels', [(16, 1), (16, 2), (24, 1), (24, 2)])
@pytest.mark.parametrize('keys', [(), ('title',), ('artist',), ('album',), tuple(TAGS)])
def test_aiff_metadata_roundtrip(tmp_path, bits, channels, keys):
    ffmpeg = Path(resolve_ffmpeg())
    probe = ffmpeg.with_name('ffprobe.exe' if ffmpeg.suffix.lower() == '.exe' else 'ffprobe')
    tags = {key: TAGS[key] for key in keys}
    source = tmp_path / 'Джерело Ω.wav'
    target = tmp_path / 'Результат 日本語.aiff'
    # Distinct signed samples, including both extrema, exercise endian/channel handling.
    samples = (-32768, -1234, 0, 1234, 32767, 8192, -8192)
    frames = 137
    pcm = b''.join(struct.pack('<h', samples[(i + 2*c) % len(samples)])
                   for i in range(frames) for c in range(channels))
    with wave.open(str(source), 'wb') as output:
        output.setparams((channels, 2, 48000, 0, 'NONE', 'not compressed'))
        output.writeframes(pcm)
    original = source.read_bytes()
    preset = ConversionPreset(format='aiff', pcm_bits=bits, channels=channels, **tags)
    subprocess.run([str(ffmpeg), '-hide_banner', '-nostdin', '-v', 'error', '-n',
                    '-xerror', '-i', str(source), '-map', '0:a:0', '-vn', '-sn', '-dn',
                    '-map_metadata', '-1', '-map_chapters', '-1',
                    *encoding_options(preset), str(target)], check=True, capture_output=True, timeout=30)
    data = json.loads(subprocess.check_output([str(probe), '-v', 'error',
        '-show_entries', 'stream=codec_name,sample_rate,channels,bits_per_sample,duration_ts:format_tags',
        '-of', 'json', str(target)], timeout=30))
    assert len(data['streams']) == 1
    stream = data['streams'][0]
    assert stream['codec_name'] == f'pcm_s{bits}be'
    assert int(stream['sample_rate']) == 48000
    assert stream['channels'] == channels and stream['bits_per_sample'] == bits
    assert stream['duration_ts'] == frames
    observed = {key.casefold(): value for key, value in data['format'].get('tags', {}).items()}
    assert {key: observed.get(key) for key in tags} == tags
    assert all(key not in observed for key in TAGS if key not in tags)
    reopened = subprocess.check_output([str(ffmpeg), '-hide_banner', '-nostdin', '-v', 'error',
        '-xerror', '-i', str(target), '-map', '0:a:0', '-f', 's16le', '-c:a', 'pcm_s16le', 'pipe:1'], timeout=30)
    assert reopened == pcm
    assert source.read_bytes() == original


@pytest.mark.parametrize('field', ['title', 'artist', 'album'])
def test_aac_id3_remains_enabled(field):
    options = encoding_options(ConversionPreset(format='aac', **{field: TAGS[field]}))
    assert options.count('-write_id3v2') == 1
    assert options[options.index('-write_id3v2') + 1] == '1'
