"""Vorbis muxing must preserve decoded frame count at short/page boundaries."""
import array
import json
import math
from pathlib import Path
import subprocess
import sys
import wave

import pytest

from carr_library.audio.media_types import ConversionPreset
from carr_library.audio.media_worker import encoding_options
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.mark.parametrize('format', ['wav', 'flac', 'mp3', 'opus', 'm4a', 'm4b', 'aiff', 'aac', 'wma'])
def test_other_muxers_keep_page_options_unchanged(format):
    assert '-page_duration' not in encoding_options(ConversionPreset(format=format))


def test_vorbis_uses_short_pages():
    options = encoding_options(ConversionPreset(format='ogg'))
    assert options.count('-page_duration') == 1
    assert options[options.index('-page_duration') + 1] == '1000'


CASES = [(48000, 1, 96, n) for n in
         (1, 127, 128, 129, 1023, 1024, 1025, 2047, 2048, 2049, 47999, 48000, 48001, 480137)]
CASES += [(rate, channels, bitrate, n)
          for rate, channels, bitrate in ((8000, 1, 32), (16000, 2, 64), (22050, 1, 48),
              (24000, 2, 64), (44100, 2, 192), (48000, 2, 192))
          for n in (129, rate, rate * 3 + 137)]


@pytest.mark.parametrize('rate,channels,bitrate,frames', CASES)
def test_vorbis_exact_reopened_frames(tmp_path, rate, channels, bitrate, frames):
    ffmpeg = Path(resolve_ffmpeg())
    probe = ffmpeg.with_name('ffprobe.exe' if ffmpeg.suffix.lower() == '.exe' else 'ffprobe')
    source, target = tmp_path / 'Джерело Ω.wav', tmp_path / 'Результат 日本語.ogg'
    samples = array.array('h', (round(11000 * math.sin(2 * math.pi * f * i / rate))
        for i in range(frames) for f in (440, 880)[:channels]))
    if sys.byteorder != 'little':
        samples.byteswap()
    with wave.open(str(source), 'wb') as output:
        output.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
        output.writeframes(samples.tobytes())
    original = source.read_bytes()
    preset = ConversionPreset(format='ogg', sample_rate=rate, channels=channels,
                              bitrate_kbps=bitrate, title='Назва Ω', artist='Автор')
    subprocess.run([str(ffmpeg), '-hide_banner', '-nostdin', '-v', 'error', '-n', '-xerror',
        '-i', str(source), '-map', '0:a:0', '-map_metadata', '-1', '-map_chapters', '-1',
        *encoding_options(preset), str(target)], check=True, capture_output=True, timeout=30)
    observed = json.loads(subprocess.check_output([str(probe), '-v', 'error', '-show_entries',
        'stream=codec_name,sample_rate,channels,duration_ts,time_base:stream_tags',
        '-of', 'json', str(target)], timeout=30))['streams']
    assert len(observed) == 1
    stream = observed[0]
    assert stream['codec_name'] == 'vorbis' and int(stream['sample_rate']) == rate
    assert stream['channels'] == channels
    assert stream['time_base'] == f'1/{rate}' and stream['duration_ts'] == frames
    assert stream['tags']['title'] == preset.title and stream['tags']['artist'] == preset.artist
    raw = subprocess.check_output([str(ffmpeg), '-hide_banner', '-nostdin', '-v', 'error',
        '-xerror', '-i', str(target), '-map', '0:a:0', '-f', 's16le', '-c:a', 'pcm_s16le',
        'pipe:1'], timeout=30)
    assert len(raw) == frames * channels * 2
    assert source.read_bytes() == original
