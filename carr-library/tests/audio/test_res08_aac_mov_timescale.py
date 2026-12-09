"""Real AAC/MOV presentation and chapter timing, not physical playback."""
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import wave

import pytest
from carr_library.audio.ffmpeg import transcode

FFMPEG = Path(os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg') or '/missing-ffmpeg')
FFPROBE = FFMPEG.with_name('ffprobe.exe' if FFMPEG.suffix.lower() == '.exe' else 'ffprobe')
pytestmark = pytest.mark.skipif(not FFMPEG.is_file() or not FFPROBE.is_file(), reason='Requires local FFmpeg and FFprobe')
RATES = (8000, 16000, 22050, 24000, 44100, 48000, 96000)


def make_wave(path, rate, channels, frames):
    with wave.open(str(path), 'wb') as out:
        out.setparams((channels, 2, rate, frames, 'NONE', ''))
        for start in range(0, frames, 4096):
            end = min(frames, start + 4096)
            out.writeframesraw(b''.join(struct.pack('<h', (i * (73 + 34*c)) % 20001 - 10000)
                                        for i in range(start, end) for c in range(channels)))


def probe(path):
    result = subprocess.run([str(FFPROBE), '-v', 'error', '-select_streams', 'a:0',
        '-show_entries', 'stream=codec_name,channels,sample_rate,time_base,duration_ts:chapter=start,end,time_base:chapter_tags=title',
        '-of', 'json', str(path)], check=True, capture_output=True, timeout=30)
    return json.loads(result.stdout)


def decode_frames(path, channels):
    result = subprocess.run([str(FFMPEG), '-hide_banner', '-nostdin', '-v', 'error', '-xerror',
        '-i', str(path), '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 's16le', '-'],
        check=True, capture_output=True, timeout=30)
    assert len(result.stdout) % (2 * channels) == 0
    return len(result.stdout) // (2 * channels)


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('format', ('m4a', 'm4b'))
@pytest.mark.parametrize('channels', (1, 2))
@pytest.mark.parametrize('frames', (1, 17, 257, 1025, 2049, 44117))
def test_aac_mov_exact_presentation(tmp_path, rate, format, channels, frames):
    source = tmp_path / 'сцена.wav'
    target = tmp_path / ('копія.' + format)
    make_wave(source, rate, channels, frames)
    before = sha256(source.read_bytes()).digest()
    transcode(source, target, ffmpeg=FFMPEG, format=format)
    stream, = probe(target)['streams']
    assert stream['codec_name'] == 'aac'
    assert (int(stream['sample_rate']), stream['channels']) == (rate, channels)
    assert Fraction(stream['time_base']) * int(stream['duration_ts']) == Fraction(frames, rate)
    # AAC coding frames are padded. This is a separate decoder observation,
    # not a claim that decoded sample count equals the presentation extent.
    assert frames <= decode_frames(target, channels) < frames + 1024
    assert sha256(source.read_bytes()).digest() == before


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('format', ('m4a', 'm4b'))
@pytest.mark.parametrize('channels', (1, 2))
def test_aac_mov_chapters_exact_frames(tmp_path, rate, format, channels):
    source, metadata = tmp_path / 'сцена.wav', tmp_path / 'глави.ffmeta'
    target = tmp_path / ('книга.' + format)
    frames, split = rate + 17, rate // 3 + 3
    make_wave(source, rate, channels, frames)
    metadata.write_text(f';FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/{rate}\nSTART=0\nEND={split}\n'
                        f'title=Початок\n[CHAPTER]\nTIMEBASE=1/{rate}\nSTART={split}\nEND={frames}\n'
                        'title=Кінець\n', encoding='utf-8')
    before = [sha256(p.read_bytes()).digest() for p in (source, metadata)]
    transcode(source, target, ffmpeg=FFMPEG, format=format, metadata=metadata)
    inventory = probe(target)
    stream, = inventory['streams']
    assert Fraction(stream['time_base']) * int(stream['duration_ts']) == Fraction(frames, rate)
    actual = [(Fraction(c['time_base']) * int(c['start']), Fraction(c['time_base']) * int(c['end']), c['tags']['title'])
              for c in inventory['chapters']]
    assert actual == [(Fraction(0), Fraction(split, rate), 'Початок'),
                      (Fraction(split, rate), Fraction(frames, rate), 'Кінець')]
    assert before == [sha256(p.read_bytes()).digest() for p in (source, metadata)]


def file_digest(path):
    checksum = sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024**2), b''):
            checksum.update(chunk)
    return checksum.digest()


@pytest.mark.parametrize('rate,channels,seconds,format', (
    (48000, 2, 120, 'm4a'), (8000, 1, 600, 'm4b'),
    (96000, 1, 120, 'm4a'), (44100, 2, 120, 'm4b')))
def test_aac_mov_streaming_long_programme(tmp_path, rate, channels, seconds, format):
    source, metadata = tmp_path / 'довгий.wav', tmp_path / 'глави.ffmeta'
    target, decoded = tmp_path / ('довгий.' + format), tmp_path / 'перевірка.pcm'
    frames, split = rate * seconds + 17, rate * seconds // 3 + 3
    # A bounded repeating synthetic signal; never allocate the full programme.
    block = b''.join(struct.pack('<h', (i * (73 + 34*c)) % 20001 - 10000)
                     for i in range(4096) for c in range(channels))
    with wave.open(str(source), 'wb') as out:
        out.setparams((channels, 2, rate, frames, 'NONE', ''))
        for start in range(0, frames, 4096):
            out.writeframesraw(block[:min(4096, frames - start) * channels * 2])
    metadata.write_text(f';FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/{rate}\nSTART=0\nEND={split}\n'
                        f'title=Початок\n[CHAPTER]\nTIMEBASE=1/{rate}\nSTART={split}\nEND={frames}\n'
                        'title=Кінець\n', encoding='utf-8')
    before = [file_digest(p) for p in (source, metadata)]
    transcode(source, target, ffmpeg=FFMPEG, format=format, metadata=metadata)
    inventory = probe(target)
    stream, = inventory['streams']
    assert (int(stream['sample_rate']), stream['channels']) == (rate, channels)
    assert Fraction(stream['time_base']) * int(stream['duration_ts']) == Fraction(frames, rate)
    actual = [(Fraction(c['time_base']) * int(c['start']), Fraction(c['time_base']) * int(c['end']))
              for c in inventory['chapters']]
    assert actual == [(Fraction(0), Fraction(split, rate)), (Fraction(split, rate), Fraction(frames, rate))]
    subprocess.run([str(FFMPEG), '-hide_banner', '-nostdin', '-v', 'error', '-xerror', '-n',
                    '-i', str(target), '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 's16le', str(decoded)],
                   check=True, capture_output=True, timeout=120)
    assert decoded.stat().st_size % (2 * channels) == 0
    assert frames <= decoded.stat().st_size // (2 * channels) < frames + 1024
    assert before == [file_digest(p) for p in (source, metadata)]
