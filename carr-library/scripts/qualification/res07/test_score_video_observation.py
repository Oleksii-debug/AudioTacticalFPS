import hashlib
import json
from pathlib import Path
import shutil
import subprocess

import pytest
import score_video_observation as video
from score_observation import SCHEMA, score


@pytest.fixture(scope='module')
def clips(tmp_path_factory):
    root = tmp_path_factory.mktemp('video')
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    assert ffmpeg and ffprobe, 'Qualification requires local FFmpeg and FFprobe'
    def make(name, options):
        path = root / name
        subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-y',
                        '-f', 'lavfi', '-i', 'color=black:s=32x32:r=25:d=2',
                        *options, '-c:v', 'mpeg4', '-c:a', 'aac', str(path)],
                       check=True, timeout=30)
        return path
    tone = ['-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000:duration=1.402']
    return ffprobe, {
        'ordinary': make('звук.mp4', tone),
        'offset': make('offset.mp4', ['-itsoffset', '0.5', *tone]),
        'multi': make('multi.mp4', [*tone, *tone, '-map', '0:v', '-map', '1:a', '-map', '2:a']),
        'silent_video': make('no-audio.mp4', ['-an']),
    }


def annotations(root, media, duration):
    ref = root / 'reference.json'
    hyp = root / 'hypothesis.json'
    common = dict(schema=SCHEMA, origin='synthetic_control', duration_ms=duration,
                  media_sha256=hashlib.sha256(media.read_bytes()).hexdigest(),
                  text='', cues=None, speakers=None)
    ref.write_text(json.dumps(dict(common, role='reference')), encoding='utf-8')
    hyp.write_text(json.dumps(dict(common, role='hypothesis', text='false word')), encoding='utf-8')
    return media, ref, hyp


def test_actual_aac_timeline(clips, tmp_path):
    ffprobe, files = clips
    paths = annotations(tmp_path, files['ordinary'], 1402)
    report = video.score_video(*paths, ffprobe=ffprobe)
    assert report['duration_ms'] == 1402
    assert report['video_verification']['duration_ms_exact'] == '1402'
    assert report['metrics']['wer']['result']['insertions'] == 2
    assert report['acceptance'] == 'NOT_CERTIFIED'
    assert report['inference'] == 'NOT_RUN'


@pytest.mark.parametrize('duration', [1, 1401, 1403, 2000, 1408])
def test_declared_duration_cannot_replace_actual_timeline(clips, tmp_path, duration):
    ffprobe, files = clips
    paths = annotations(tmp_path, files['ordinary'], duration)
    assert score(*paths)['duration_ms'] == duration
    with pytest.raises(ValueError, match='duration differs'):
        video.score_video(*paths, ffprobe=ffprobe)


@pytest.mark.parametrize('name,reason', [('offset', 'stream start'), ('multi', 'exactly one'),
                                         ('silent_video', 'exactly one')])
def test_actual_ambiguous_streams_rejected(clips, tmp_path, name, reason):
    ffprobe, files = clips
    with pytest.raises(ValueError, match=reason):
        video.score_video(*annotations(tmp_path, files[name], 1402), ffprobe=ffprobe)


@pytest.mark.parametrize('field,value', [('duration_ts', None), ('duration_ts', True),
                                        ('duration_ts', -1), ('time_base', '0/1'),
                                        ('time_base', '1/0'), ('start_pts', None)])
def test_invalid_exact_metadata(field, value):
    a = dict(index=1, codec_type='audio', codec_name='aac', start_pts=0,
             duration_ts=16000, time_base='1/16000')
    a[field] = value
    with pytest.raises(ValueError):
        video.timeline({'streams': [a, dict(codec_type='video', start_pts=0)]})


def test_cancel_and_mutation(clips, tmp_path, monkeypatch):
    ffprobe, files = clips
    paths = annotations(tmp_path, files['ordinary'], 1402)
    with pytest.raises(InterruptedError):
        video.score_video(*paths, ffprobe=ffprobe, cancelled=lambda: True)
    real = video.probe_snapshot
    def modified(*args):
        result = real(*args)
        row = json.loads(paths[1].read_text())
        row['text'] = 'changed'
        paths[1].write_text(json.dumps(row))
        return result
    monkeypatch.setattr(video, 'probe_snapshot', modified)
    with pytest.raises(ValueError, match='changed between'):
        video.score_video(*paths, ffprobe=ffprobe)
