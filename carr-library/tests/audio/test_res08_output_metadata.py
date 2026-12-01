"""Verify reviewed output metadata using actual muxers and the production probe."""
import json
from hashlib import sha256
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from carr_library.audio import media_worker as worker

FORMATS = {'wav': ('pcm_s16le', 'wav'), 'aiff': ('pcm_s16be', 'aiff'),
    'flac': ('flac', 'flac'), 'mp3': ('libmp3lame', 'mp3'), 'ogg': ('libvorbis', 'ogg'),
    'opus': ('libopus', 'opus'), 'm4a': ('aac', 'ipod'), 'm4b': ('aac', 'ipod'),
    'aac': ('aac', 'adts'), 'wma': ('wmav2', 'asf')}
NAMES = ('title', 'artist', 'album')
UNICODE = ('Тест 🎵', 'Автор', 'Альбом')
CASES = {
    'unicode': (UNICODE, UNICODE),
    'spaces': ((' title ', 'Český autor', ' 앨범 '), (' title ', 'Český autor', ' 앨범 ')),
    'empty': (('', '', ''), ('', '', '')),
    'partial': (('Title', '', 'Only album'), ('Title', '', 'Only album')),
    'missing-title': (UNICODE, ('', UNICODE[1], UNICODE[2])),
    'wrong-artist': (UNICODE, (UNICODE[0], 'Other artist', UNICODE[2])),
    'unexpected-album': (('', '', ''), ('', '', 'Unexpected album')),
}


@pytest.mark.parametrize('format', FORMATS)
@pytest.mark.parametrize('channels', (1, 2))
@pytest.mark.parametrize('case', CASES)
def test_real_output_metadata_probe(tmp_path, monkeypatch, format, channels, case):
    ffmpeg, probe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not probe:
        pytest.skip('Local FFmpeg and FFprobe required.')
    codec, muxer = FORMATS[format]
    expected, actual = CASES[case]
    source = tmp_path / 'Оригінал.wav'
    target = tmp_path / 'Результат.media'
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
        'sine=frequency=377:sample_rate=48000:duration=0.25', '-ac', str(channels),
        '-metadata', 'title=Unselected source title', '-metadata', 'artist=Unselected source artist',
        '-metadata', 'album=Unselected source album', str(source)], check=True, timeout=30)
    original = sha256(source.read_bytes()).digest()
    args = [ffmpeg, '-hide_banner', '-nostdin', '-v', 'error', '-xerror', '-n', '-i', str(source),
        '-map', '0:a:0', '-vn', '-sn', '-dn', '-map_metadata', '-1', '-map_chapters', '-1',
        '-c:a', codec, '-ar', '48000', '-ac', str(channels)]
    if format not in ('wav', 'aiff', 'flac'):
        args += ['-b:a', '128k']
    for key, value in zip(NAMES, actual):
        if value:
            args += ['-metadata', key + '=' + value]
    if format == 'ogg':
        args += ['-page_duration', '1000']
    if format == 'wav':
        args += ['-rf64', 'auto']
    if format in ('aiff', 'aac') and any(actual):
        args += ['-write_id3v2', '1']
    if format in ('m4a', 'm4b'):
        args += ['-movie_timescale', '48000']
    subprocess.run([*args, '-f', muxer, str(target)], check=True, timeout=30)
    calls = []
    def run(command, *, cancelled, budget, **kwargs):
        calls.append(command)
        worker.check(cancelled)
        return subprocess.run([str(x) for x in command], check=True, capture_output=True, timeout=30)
    monkeypatch.setattr(worker, '_run', run)
    budget = SimpleNamespace(max_alloc_bytes=64*1024**2)
    metadata = dict(zip(NAMES, expected))
    if expected != actual:
        with pytest.raises(ValueError, match='encoded output.*reviewed.*tag'):
            worker.probe_media(probe, target, cancelled=lambda: False, budget=budget, expected_tags=metadata)
    else:
        container, video, streams = worker.probe_media(probe, target, cancelled=lambda: False,
            budget=budget, expected_tags=metadata)
        assert not video and len(streams) == 1
        assert streams[0].sample_rate == 48000 and streams[0].channels == channels
    assert len(calls) == 1  # Same bounded inventory command, not a second subprocess.
    assert sha256(source.read_bytes()).digest() == original


@pytest.mark.parametrize('scope,expected,error', [
    ({'format': {'tags': {'TITLE': 'T'}}, 'streams': [{'codec_type': 'audio', 'tags': {'title': 'T'}}]}, 'T', False),
    ({'format': {'tags': {'TITLE': 'T'}}, 'streams': [{'codec_type': 'audio', 'tags': {'title': 'wrong'}}]}, 'T', True),
    ({'format': {'tags': {'TITLE': 'T', 'title': 'wrong'}}, 'streams': [{'codec_type': 'audio'}]}, 'T', True),
    ({'format': {}, 'streams': [{'codec_type': 'audio', 'tags': {'TITLE': 'T'}}]}, 'T', False),
    ({'format': {}, 'streams': [{'codec_type': 'audio'}]}, 'T', True),
    ({'format': {'tags': {'title': 42}}, 'streams': [{'codec_type': 'audio'}]}, 'T', True),
    ({'format': {}, 'streams': [{'codec_type': 'audio'}]}, '', False),
    ({'format': {'tags': {'title': 'T'}}, 'streams': [{'codec_type': 'audio'}]}, '', True),
])
def test_scope_and_case_conflicts(scope, expected, error):
    tags = {'title': expected, 'artist': '', 'album': ''}
    if error:
        with pytest.raises(ValueError):
            worker.check_output_metadata(scope, tags, cancelled=lambda: False)
    else:
        worker.check_output_metadata(scope, tags, cancelled=lambda: False)


def test_metadata_cancellation():
    with pytest.raises(InterruptedError):
        worker.check_output_metadata({'format': {}, 'streams': [{'codec_type': 'audio'}]},
            {'title': '', 'artist': '', 'album': ''}, cancelled=lambda: True)
