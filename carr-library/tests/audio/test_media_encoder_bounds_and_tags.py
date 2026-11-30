"""Encoder admission and actual ADTS ID3v2 metadata roundtrip."""
import json
from pathlib import Path
import subprocess
import wave

import pytest

from carr_library.audio.media_types import ConversionPreset
from carr_library.audio.media_worker import encoding_options
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.mark.parametrize('bitrate', [257, 288, 320])
def test_legacy_mono_opus_preset_is_readable_but_cannot_start_encoding(bitrate):
    preset = ConversionPreset(format='opus', channels=1, bitrate_kbps=bitrate)
    reopened = ConversionPreset.from_dict(preset.to_dict())
    assert reopened == preset
    with pytest.raises(ValueError, match='256 kbit/s'):
        encoding_options(reopened)


@pytest.mark.parametrize('channels,bitrate', [(1, 32), (1, 256), (2, 257), (2, 320)])
def test_supported_opus_boundary_options_unchanged(channels, bitrate):
    preset = ConversionPreset(format='opus', channels=channels, bitrate_kbps=bitrate)
    options = encoding_options(preset)
    assert options[options.index('-b:a') + 1] == f'{bitrate}k'
    assert options[options.index('-ac') + 1] == str(channels)


@pytest.mark.parametrize('field,value', [('title', 'Українська назва'), ('artist', 'Автор 😀'), ('album', 'Альбом')])
def test_requested_adts_tag_enables_id3v2(field, value):
    options = encoding_options(ConversionPreset(format='aac', **{field: value}))
    assert options[options.index('-write_id3v2') + 1] == '1'
    assert field + '=' + value in options


@pytest.mark.parametrize('format', ['wav', 'mp3', 'flac', 'opus', 'm4a', 'ogg', 'aac'])
def test_no_adts_tag_option_when_not_requested_or_other_format(format):
    options = encoding_options(ConversionPreset(format=format, title='' if format == 'aac' else 'Title'))
    assert '-write_id3v2' not in options


def test_actual_adts_tags_survive_reopening(tmp_path):
    ffmpeg = resolve_ffmpeg()
    assert ffmpeg is not None, 'Prepare the reviewed FFmpeg runtime.'
    ffmpeg = Path(ffmpeg)
    ffprobe = ffmpeg.with_name('ffprobe.exe' if ffmpeg.suffix.lower() == '.exe' else 'ffprobe')
    source = tmp_path / 'Джерело.wav'
    target = tmp_path / 'Результат.aac'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 48000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x01' * 48000)
    original = source.read_bytes()
    preset = ConversionPreset(format='aac', title='Українська назва', artist='Автор 😀', album='Альбом')
    subprocess.run([str(ffmpeg), '-hide_banner', '-nostdin', '-v', 'error', '-n', '-threads', '1',
                    '-i', str(source), '-map', '0:a:0', '-map_metadata', '-1', '-map_chapters', '-1',
                    *encoding_options(preset), str(target)], check=True, capture_output=True, timeout=30)
    result = subprocess.run([str(ffprobe), '-v', 'error', '-show_format', '-show_streams',
                             '-of', 'json', str(target)], check=True, capture_output=True, timeout=30)
    info = json.loads(result.stdout)
    tags = info['format'].get('tags', {})
    for key in ('title', 'artist', 'album'):
        assert tags.get(key) == getattr(preset, key)
    assert int(info['streams'][0]['sample_rate']) == preset.sample_rate
    assert info['streams'][0]['channels'] == preset.channels
    subprocess.run([str(ffmpeg), '-hide_banner', '-nostdin', '-v', 'error', '-xerror', '-i', str(target),
                    '-map', '0:a:0', '-f', 'null', '-'], check=True, capture_output=True, timeout=30)
    assert source.read_bytes() == original
