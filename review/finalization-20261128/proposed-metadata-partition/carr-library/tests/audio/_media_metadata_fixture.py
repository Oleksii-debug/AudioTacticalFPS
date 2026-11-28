"""Actual current media-owner tag/cover exports, packet parity and publication."""
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import struct
from threading import Event
from types import SimpleNamespace
import wave
import zlib

import pytest

from carr_library.application import LibraryApp
from carr_library.audio.capture_types import AudioBudget, AudioCancelled, AudioError
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio import media_metadata as metadata
from carr_library.audio import media_worker
from carr_library.audio.media_metadata import MetadataChanges

TAGS = {'title': 'Reviewed α 😀 =;# title', 'artist': 'Author and narrator',
        'album': 'Book album', 'album_artist': 'Book author', 'composer': 'Composer',
        'genre': 'Audiobook', 'date': '2026-11-28', 'track': '2/3', 'disc': '1/2',
        'comment': 'Exact comment 😀\nsecond line', 'copyright': 'Authored fixture'}


def png(width=32, height=24):
    def chunk(kind, data):
        return (struct.pack('>I', len(data)) + kind + data
                + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff))
    return (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress((b'\0' + bytes((30, 70, 140)) * width) * height))
            + chunk(b'IEND', b''))


@pytest.fixture
def actual(tmp_path):
    binary = Path(resolve_ffmpeg()).resolve(strict=True)
    assert binary.is_file()
    assert binary.with_name('ffprobe.exe' if binary.suffix == '.exe' else 'ffprobe').is_file()
    app = LibraryApp(tmp_path / 'library')
    service = MediaConversionService(app.root, ffmpeg=binary)
    budget = AudioBudget(timeout=120, max_output_bytes=32 * 1024**2, reserve_disk_bytes=0)
    original = tmp_path / 'оригінал.wav'
    with wave.open(str(original), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b''.join(struct.pack('<h', (n % 100 - 50) * 100)
                                    for n in range(24000)))
    exports = tmp_path / 'exports'
    exports.mkdir()
    cover = tmp_path / 'обкладинка.png'
    cover.write_bytes(png())
    value = SimpleNamespace(app=app, service=service, binary=binary, original=original,
                            exports=exports, cover=cover, budget=budget)
    yield value
    if hasattr(app, 'close_search'):
        assert app.close_search()


def run(actual, arguments):
    return media_worker._run([actual.binary, '-hide_banner', '-v', 'error', '-nostdin',
        '-n', '-threads', '1', *arguments], cancelled=lambda: False, budget=actual.budget)


def encoded(actual, suffix='.flac'):
    source = actual.original.with_name('source' + suffix)
    codec = {'.flac': 'flac', '.mp3': 'libmp3lame', '.m4a': 'aac', '.m4b': 'aac'}[suffix]
    arguments = ['-f', 'wav', '-i', actual.original]
    if suffix == '.m4b':
        chapters = actual.original.with_name('chapters.ffmeta')
        chapters.write_text(';FFMETADATA1\n'
            '[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=375\ntitle=First 😀\n'
            '[CHAPTER]\nTIMEBASE=1/1000\nSTART=375\nEND=1000\ntitle=Second α\n',
            encoding='utf-8')
        arguments += ['-f', 'ffmetadata', '-i', chapters, '-map_metadata', '1', '-map_chapters', '1']
    arguments += ['-map', '0:a:0', '-c:a', codec]
    if suffix != '.flac':
        arguments += ['-b:a', '64k']
    arguments += ['-f', metadata.FORMATS[suffix][1], source]
    run(actual, arguments)
    return source


def plan(actual, source, name='reviewed', changes=None):
    return actual.service.review_metadata(source, actual.exports / name,
        changes or MetadataChanges({'title': 'Reviewed'}),
        budget=actual.budget)


def inspect(actual, source):
    return actual.service.inspect_metadata(source, budget=actual.budget)


def packet_hash(actual, path):
    result = run(actual, [*media_worker.input_options(metadata.FORMATS[path.suffix][0]),
        '-i', path, '-map', '0:a:0', '-c', 'copy', '-f', 'streamhash', '-hash', 'sha256', '-'])
    return metadata._parse_stream_hash(result.stdout)


def assert_complete(actual, result):
    assert result.output.parent == result.receipt_path.parent
    assert set(p.name for p in result.output.parent.iterdir()) == {result.output.name, 'metadata.json'}
    assert result.receipt_path.read_bytes() == metadata.encode(result.receipt)
    assert result.receipt['output']['sha256'] == sha256(result.output.read_bytes()).hexdigest()
    assert result.receipt['output']['size'] == result.output.stat().st_size
    assert result.receipt['audio_reencoded'] is False
    assert not list(actual.exports.glob('.media-metadata-*'))


