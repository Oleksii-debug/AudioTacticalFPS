"""Real FFmpeg selected-track conversion through the media worker boundary.

Processor resolution, file leases, process ownership and verification WAV reader
are controlled here; the actual probe, preset, encoder and conversion code run.
No physical playback, native Windows or NVDA assertion is made.
"""
from array import array
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioBudget, AudioError
from carr_library.audio.media_types import ConversionPreset, output_name

FORMATS = ('wav', 'flac', 'mp3', 'opus', 'm4a', 'm4b', 'aiff', 'ogg', 'aac', 'wma')
PROFILES = [(fmt, rate, channels, bits)
            for fmt in FORMATS for rate in (22050, 44100, 48000)
            if fmt not in ('opus', 'wma') or rate == 48000
            for channels in (1, 2)
            for bits in ((16, 24) if fmt in ('wav', 'flac', 'aiff') else (16,))]
TAGS = {'title': 'Назва — Žilina 日本語', 'artist': 'Автор — O’Neil', 'album': 'Альбом 2026'}


@pytest.fixture(scope='module')
def media(tmp_path_factory):
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        pytest.skip('local FFmpeg and FFprobe required')
    root = tmp_path_factory.mktemp('відео')
    source = root / 'Дві доріжки.mkv'
    subprocess.run([ffmpeg, '-v', 'error', '-threads', '1', '-filter_threads', '1',
        '-f', 'lavfi', '-i', 'color=c=black:s=16x16:r=10:d=2',
        '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=1',
        '-f', 'lavfi', '-i', 'sine=frequency=880:sample_rate=48000:duration=1.5',
        '-map', '0:v', '-map', '1:a', '-map', '2:a', '-c:v', 'mpeg4', '-c:a', 'pcm_s16le',
        '-ac:a:0', '1', '-ac:a:1', '2', '-metadata', 'title=PRIVATE-SOURCE-TITLE',
        '-metadata:s:a:0', 'title=PRIVATE-FIRST-TRACK', '-metadata:s:a:1', 'title=PRIVATE-SECOND-TRACK',
        '-metadata:s:a:0', 'language=ukr', '-metadata:s:a:1', 'language=eng', str(source)],
        check=True, capture_output=True, timeout=30)
    return source, ffmpeg, ffprobe


def set_adapters(monkeypatch, ffmpeg, ffprobe):
    @contextmanager
    def processors(*args, **kwargs):
        yield ffmpeg, ffprobe, ('test', 'test')

    @contextmanager
    def reader(path, **kwargs):
        with path.open('rb') as stream:
            yield stream

    def run(command, *, cancelled, budget, watch=(), progress=None):
        worker.check(cancelled)
        result = subprocess.run([str(x) for x in command], capture_output=True, timeout=30)
        if result.returncode:
            raise AudioError(result.stderr.decode('utf-8', errors='replace'))
        worker.check(cancelled)
        return result

    def wav_info(path):
        with wave.open(str(path), 'rb') as f:
            return SimpleNamespace(rate=f.getframerate(), channels=f.getnchannels(), frames=f.getnframes())

    for k, v in dict(processors=processors, verified_reader=reader,
            regular=lambda p: p.stat(), file_identity=lambda st: (st.st_ino, st.st_size),
            _run=run, wav_info=wav_info).items():
        monkeypatch.setattr(worker, k, v)


@pytest.mark.parametrize('profile', PROFILES, ids=lambda p: '-'.join(map(str, p)))
@pytest.mark.parametrize('stream_index,frequency,seconds', [(1, 440, 1), (2, 880, 1.5)])
def test_selected_video_track_conversion(tmp_path, monkeypatch, media, profile, stream_index, frequency, seconds):
    source, ffmpeg, ffprobe = media
    set_adapters(monkeypatch, ffmpeg, ffprobe)
    fmt, rate, channels, bits = profile
    budget = AudioBudget(timeout=30, threads=1, max_alloc_bytes=64 * 1024**2)
    container, video, streams = worker.probe_media(ffprobe, source, cancelled=lambda: False, budget=budget)
    assert container == 'matroska' and video
    assert [(s.index, s.channels, s.language) for s in streams] == [(1, 1, 'ukr'), (2, 2, 'eng')]
    assert [s.title for s in streams] == ['PRIVATE-FIRST-TRACK', 'PRIVATE-SECOND-TRACK']
    assert all(s.duration_seconds is None for s in streams)
    original = sha256(source.read_bytes()).hexdigest()
    stage = tmp_path / 'результат'; stage.mkdir()
    bitrate = 48 if fmt == 'ogg' and rate == 22050 and channels == 1 else 96
    preset = ConversionPreset(format=fmt, sample_rate=rate, channels=channels, pcm_bits=bits,
                              bitrate_kbps=bitrate, **TAGS)
    row = dict(index=1, name=source.name, retained=source.name, bytes=source.stat().st_size, sha256=original,
               preset=preset.to_dict(), container=container, stream_index=stream_index)
    definition = {'processor': {'ffmpeg_sha256': 'test', 'ffprobe_sha256': 'test'}}
    result = worker.convert_item(source.parent, definition, row, stage, cancelled=lambda: False, budget=budget)
    target = stage / output_name(row)
    assert result['path'] == target.name and result['sha256'] == sha256(target.read_bytes()).hexdigest()
    assert result['sample_rate'] == rate and result['channels'] == channels
    assert result['pcm_bits'] == (bits if fmt in ('wav', 'flac', 'aiff') else 0)
    assert not (stage / 'verification.wav').exists()
    assert sha256(source.read_bytes()).hexdigest() == original
    # An independent decode verifies actual tone identity, not merely the map argument.
    raw = subprocess.check_output([ffmpeg, '-v', 'error', '-xerror', '-i', str(target),
        '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 's16le', 'pipe:1'], timeout=30)
    samples = array('h'); samples.frombytes(raw)
    if sys.byteorder != 'little':
        samples.byteswap()
    first_channel = samples[::channels]
    assert len(first_channel) == result['decoded_frames']
    # Measure over a central quarter-second, excluding codec priming and tails.
    middle = first_channel[rate//4:rate//2]
    crossings = sum(a <= 0 < b for a, b in zip(middle, middle[1:]))
    measured = crossings * rate / max(1, len(middle)-1)
    assert abs(measured-frequency) < 15
    if fmt in ('wav', 'flac', 'aiff', 'mp3', 'opus', 'ogg'):
        assert len(first_channel) == round(rate*seconds)
    else:
        # AAC and WMA are explicitly unqualified for exact raw decoded duration.
        assert abs(len(first_channel) - round(rate*seconds)) <= 4096
    inventory = json.loads(subprocess.check_output([ffprobe, '-v', 'error', '-show_streams',
        '-show_format', '-of', 'json', str(target)], timeout=30))
    assert len(inventory['streams']) == 1 and inventory['streams'][0]['codec_type'] == 'audio'
    tags = {k.lower(): v for scope in (inventory['format'].get('tags', {}), inventory['streams'][0].get('tags', {}))
            for k, v in scope.items()}
    assert all(tags.get(k) == v for k, v in TAGS.items())
    assert 'PRIVATE-' not in json.dumps(inventory)
