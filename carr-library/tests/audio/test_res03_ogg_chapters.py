"""RES-03: retain native chapter navigation without changing the PCM timeline."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import ffmpeg as audio
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import SAMPLE_RATES, FORMATS
from carr_library.audio.production import (
    _chapter_metadata_document, _chapter_metadata_revision,
    _delivery_chapter_metadata, _validate_chaptered_export,
)


@pytest.fixture(scope='module')
def binaries():
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        pytest.skip('Local FFmpeg and ffprobe are required')
    return Path(ffmpeg).absolute(), Path(ffprobe).absolute()


def probe(binary, path, *args):
    return json.loads(subprocess.check_output([str(binary), '-v', 'error',
        *args, '-of', 'json', str(path)], timeout=45))


def snapshot(path):
    return sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns


def plan_for(fmt, rate, count, title='Book'):
    return SimpleNamespace(output_format=fmt, sample_rate=rate, title=title,
        scenes=[SimpleNamespace(title=f'Chapter {i}') for i in range(count)])


def expected_title(value):
    value = value.replace('\r\n', '\n').replace('\r', '\n')
    return value + ' ' if value.endswith('\\') else value


def make_book(tmp_path, fmt, rate, count, name):
    plan = plan_for(fmt, rate, count, title=name)
    frames = 0
    chapters = []
    for i, scene in enumerate(plan.scenes):
        scene.title = f'{i+1}: {name}'
        end = frames + rate // 100 + (i % 7) + 1
        if i == count - 1:
            end += rate // 3
        chapters.append(dict(start_frame=frames, end_frame=end, title=scene.title))
        frames = end
    master = tmp_path / 'master.wav'
    with wave.open(str(master), 'wb') as stream:
        stream.setparams((2, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x01\x22\x02' * frames)
    sidecar = tmp_path / 'chapters.ffmeta'
    sidecar.write_text(_chapter_metadata_document(plan.title, chapters, rate), encoding='utf-8', newline='\n')
    return plan, chapters, master, sidecar


TITLES = ['Plain', 'Украї́нська назва 🎵', 'a=b;#\\', 'two\r\nlines\\']


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('fmt', ['ogg', 'opus'])
@pytest.mark.parametrize('count', [3, 5, 24, 256])
@pytest.mark.parametrize('name', TITLES)
def test_native_chapter_roundtrip(tmp_path, binaries, rate, fmt, count, name):
    ffmpeg, ffprobe = binaries
    plan, chapters, master, sidecar = make_book(tmp_path, fmt, rate, count, name)
    before = snapshot(master), snapshot(sidecar)
    work = tmp_path / 'work'; work.mkdir()
    delivery = _delivery_chapter_metadata(plan, chapters, sidecar, work)
    output = tmp_path / ('master.' + fmt)
    audio.transcode(master, output, ffmpeg=ffmpeg, format=fmt, metadata=delivery)
    native = probe(ffprobe, output, '-show_chapters')['chapters']
    assert len(native) == count
    assert [row['tags']['title'] for row in native] == [expected_title(c['title']) for c in chapters]
    for row, chapter in zip(native, chapters):
        assert abs(float(row['start_time']) - chapter['start_frame'] / rate) <= .000501
    for row, successor in zip(native, native[1:]):
        assert row['end_time'] == successor['start_time']
    # Ogg chapter comments store starts only; last end is decoder/container
    # duration and need not equal the PCM frame duration. Do not invent it.
    assert float(native[-1]['end_time']) > float(native[-1]['start_time'])
    exact = probe(ffprobe, sidecar, '-f', 'ffmetadata', '-show_chapters')['chapters']
    assert [(r['start'], r['end']) for r in exact] == [(c['start_frame'], c['end_frame']) for c in chapters]
    assert (snapshot(master), snapshot(sidecar)) == before
    assert delivery.parent == work and delivery.name == 'delivery-chapters.ffmeta'


@pytest.mark.parametrize('fmt', ['ogg', 'opus'])
@pytest.mark.parametrize('count', [999, 1000])
def test_maximum_native_comments(tmp_path, binaries, fmt, count):
    ffmpeg, ffprobe = binaries
    plan, chapters, master, sidecar = make_book(tmp_path, fmt, 8000, count, 'Boundary')
    work = tmp_path / 'work'; work.mkdir()
    _validate_chaptered_export(plan)
    metadata = _delivery_chapter_metadata(plan, chapters, sidecar, work)
    output = tmp_path / ('master.' + fmt)
    audio.transcode(master, output, ffmpeg=ffmpeg, format=fmt, metadata=metadata)
    native = probe(ffprobe, output, '-show_chapters')['chapters']
    assert len(native) == count
    assert [r['id'] for r in native] == list(range(count))
    assert native[-1]['tags']['title'] == chapters[-1]['title']
    assert abs(float(native[-1]['start_time']) - chapters[-1]['start_frame']/8000) <= .000501


@pytest.mark.parametrize('fmt', ['ogg', 'opus'])
@pytest.mark.parametrize('count', [1001, 1024, 2000])
def test_explicit_limit(fmt, count):
    plan = plan_for(fmt, 8000, count)
    with pytest.raises(ValueError, match='at most 1000 chapters'):
        _validate_chaptered_export(plan)


@pytest.mark.parametrize('fmt', [f for f in FORMATS if f not in ('ogg', 'opus')])
def test_other_formats_unchanged(tmp_path, fmt):
    plan = plan_for(fmt, 48000, 3)
    sidecar = tmp_path / 'chapters.ffmeta'
    sidecar.write_text('existing sidecar')
    work = tmp_path / 'work'; work.mkdir()
    before = snapshot(sidecar)
    assert _delivery_chapter_metadata(plan, [], sidecar, work) == sidecar
    assert not list(work.iterdir()) and snapshot(sidecar) == before
    assert _chapter_metadata_revision(plan) == (2 if fmt == 'mp3' else None)


@pytest.mark.parametrize('fmt', ['ogg', 'opus'])
@pytest.mark.parametrize('count', [1, 3, 24, 1000])
def test_selective_export_revision(fmt, count):
    assert _chapter_metadata_revision(plan_for(fmt, 48000, count)) == 3


@pytest.mark.parametrize('fmt', ['ogg', 'opus'])
@pytest.mark.parametrize('stop_at', [1, 2, 3, 10, 25, 26, 27])
def test_cancellation_boundaries(tmp_path, fmt, stop_at):
    plan, chapters, master, sidecar = make_book(tmp_path, fmt, 8000, 24, 'Stop')
    work = tmp_path / 'work'; work.mkdir()
    before = snapshot(master), snapshot(sidecar)
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= stop_at
    with pytest.raises(RenderCancelled):
        _delivery_chapter_metadata(plan, chapters, sidecar, work, cancelled=cancelled)
    assert (snapshot(master), snapshot(sidecar)) == before
    if stop_at <= 26:
        assert not list(work.iterdir())


@pytest.mark.parametrize('fmt', ['ogg', 'opus'])
def test_inconsistent_measured_count(tmp_path, fmt):
    plan = plan_for(fmt, 8000, 1)
    chapters = [dict(title='Extra', start_frame=i, end_frame=i+1) for i in range(1001)]
    work = tmp_path / 'work'; work.mkdir()
    with pytest.raises(ValueError, match='Too many measured chapters'):
        _delivery_chapter_metadata(plan, chapters, tmp_path/'chapters.ffmeta', work)
    assert not list(work.iterdir())
