"""RES-08: explicit stream index and stereo signal identity, using the existing service.

The AAC decoded PCM length can include up to one codec frame of tail padding;
presentation duration and raw decoded frames are separate observations.
"""
import array
import hashlib
import json
from pathlib import Path
import math
import sys
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio.capture_process import run_process
from carr_library.audio.capture_types import AudioBudget
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio.media_types import ConversionAllowance, ConversionPreset, MediaChoice
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceLimits


RATE = 48000
TONES = (440, 660, 880, 1320)
TAGS = {'title': 'Розділ Ω', 'artist': 'Автор Україна', 'album': 'Альбом 日本語'}


def _tone_file(path, frequencies, frames):
    samples = array.array('h')
    for index in range(frames):
        samples.extend(round(12000 * math.sin(2 * math.pi * f * index / RATE))
                       for f in frequencies)
    if sys.byteorder != 'little':
        samples.byteswap()
    pcm = samples.tobytes()
    with wave.open(str(path), 'wb') as output:
        output.setparams((2, 2, RATE, 0, 'NONE', 'not compressed'))
        output.writeframes(pcm)
    return pcm


def _power(samples, channel, frequency):
    middle = samples[channel::2][12000:36000]
    real = sum(x * math.sin(2 * math.pi * frequency * i / RATE)
               for i, x in enumerate(middle))
    imag = sum(x * math.cos(2 * math.pi * frequency * i / RATE)
               for i, x in enumerate(middle))
    return real * real + imag * imag


@pytest.fixture
def stereo_video(tmp_path):
    ffmpeg = resolve_ffmpeg()
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Synthetic stereo stream qualification')
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256 * 1024**2, min_free_disk_bytes=0))
    service = MediaConversionService(app.root, ffmpeg=ffmpeg, broker=broker)
    first, second = tmp_path / 'Перша.wav', tmp_path / 'Друга.wav'
    signals = {
        1: (_tone_file(first, TONES[:2], RATE), TONES[:2]),
        2: (_tone_file(second, TONES[2:], 2 * RATE), TONES[2:]),
    }
    source = tmp_path / 'Відео Ω.mkv'
    run_process([str(ffmpeg), '-hide_banner', '-nostdin', '-v', 'error', '-n',
        '-f', 'lavfi', '-i', 'color=c=black:s=16x16:r=1:d=2',
        '-i', str(first), '-i', str(second), '-map', '0:v:0', '-map', '1:a:0',
        '-map', '2:a:0', '-c:v', 'ffv1', '-c:a', 'pcm_s16le', str(source)],
        budget=AudioBudget(timeout=30, max_output_bytes=4 * 1024**2),
        owned_tree=True, watch=(source,))
    return service, broker, ffmpeg, source, signals


@pytest.mark.parametrize('format', ['wav', 'flac', 'mp3', 'opus', 'm4a', 'ogg'])
@pytest.mark.parametrize('stream_index', [1, 2])
def test_explicit_stereo_stream_identity(stereo_video, tmp_path, format, stream_index):
    service, broker, ffmpeg, source, signals = stereo_video
    original = hashlib.sha256(source.read_bytes()).hexdigest()
    inspected = service.inspect([source])[0]
    assert inspected.has_video
    assert {s.index for s in inspected.streams} == {1, 2}
    assert all(s.channels == 2 and s.sample_rate == RATE for s in inspected.streams)
    preset = ConversionPreset(format=format, sample_rate=RATE, channels=2, **TAGS)
    job = service.prepare([MediaChoice(inspected, stream_index, preset)],
                          allowance=ConversionAllowance(disk_bytes=32 * 1024**2))
    assert service.run(job)['completed'] == 1
    receipt = service.verify(job)['outputs'][0]
    assert receipt['sample_rate'] == RATE and receipt['channels'] == 2
    target = service.root / job / 'results/000001' / receipt['path']
    assert hashlib.sha256(target.read_bytes()).hexdigest() == receipt['sha256']
    # Read actual container/stream tags from the retained encoded file, not the
    # preset or receipt. Ogg/Opus carry tags on the audio stream.
    binary = Path(ffmpeg)
    probe = binary.with_name('ffprobe.exe' if binary.suffix.lower() == '.exe' else 'ffprobe')
    inventory = json.loads(run_process([str(probe), '-v', 'error', '-show_entries',
        'stream=codec_name,codec_type,sample_rate,channels:stream_tags:format_tags:format=duration',
        '-of', 'json', str(target)],
        budget=AudioBudget(timeout=30, max_output_bytes=4 * 1024**2),
        owned_tree=True).stdout)
    assert len(inventory['streams']) == 1
    stream = inventory['streams'][0]
    assert (stream['codec_type'], int(stream['sample_rate']), stream['channels']) == ('audio', RATE, 2)
    observed = {key.casefold(): value for key, value in {
        **inventory['format'].get('tags', {}), **stream.get('tags', {})}.items()}
    assert {key: observed.get(key) for key in TAGS} == TAGS
    decoded = tmp_path / 'Повторне відкриття.wav'
    run_process([str(ffmpeg), '-hide_banner', '-nostdin', '-v', 'error', '-n',
        '-i', str(target), '-map', '0:a:0', '-c:a', 'pcm_s16le',
        '-f', 'wav', str(decoded)],
        budget=AudioBudget(timeout=30, max_output_bytes=4 * 1024**2),
        owned_tree=True, watch=(decoded,))
    with wave.open(str(decoded), 'rb') as result:
        assert (result.getframerate(), result.getnchannels(), result.getsampwidth()) == (RATE, 2, 2)
        frames = result.getnframes()
        raw = result.readframes(frames)
    expected, frequencies = signals[stream_index]
    expected_frames = len(expected) // 4
    assert frames == receipt['decoded_frames']
    if format == 'm4a':
        assert expected_frames <= frames < expected_frames + 1024
    else:
        assert frames == expected_frames
    if format in ('wav', 'flac'):
        assert raw == expected
    samples = array.array('h')
    samples.frombytes(raw)
    if sys.byteorder != 'little':
        samples.byteswap()
    for channel, frequency in enumerate(frequencies):
        # A wrong stream or channel swap must fail even when geometry matches.
        competing = max(_power(samples, channel, f) for f in TONES if f != frequency)
        assert _power(samples, channel, frequency) > 100 * max(1, competing)
    assert hashlib.sha256(source.read_bytes()).hexdigest() == original
    assert broker.snapshot()['leases'] == []
