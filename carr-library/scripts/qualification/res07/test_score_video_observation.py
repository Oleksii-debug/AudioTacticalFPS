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
        video.timeline({'streams': [a, dict(index=0, codec_type='video', start_pts=0)]})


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


@pytest.fixture(scope='module')
def decoded_clips(tmp_path_factory):
    root = tmp_path_factory.mktemp('decoded_video')
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    assert ffmpeg and ffprobe
    files = {}
    for name, codec, rate, channels, duration, ext in (
            ('aac16', 'aac', 16000, 1, '1.402', 'mp4'),
            ('aac48', 'aac', 48000, 2, '0.750', 'mp4'),
            ('pcm16', 'pcm_s16le', 16000, 1, '1.402', 'mov'),
            ('pcm24', 'pcm_s24le', 48000, 2, '0.750', 'mov'),
            ('alac', 'alac', 16000, 1, '1.402', 'mov')):
        path = root / (name + '.' + ext)
        subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-y',
                        '-f', 'lavfi', '-i', 'color=black:s=32x32:r=25:d=2',
                        '-f', 'lavfi', '-i', f'sine=frequency=440:sample_rate={rate}:duration={duration}',
                        '-c:v', 'mpeg4', '-c:a', codec, '-ac', str(channels),
                        '-movflags', '+faststart', str(path)], check=True, timeout=30)
        files[name] = path
    original = files['aac16'].read_bytes()
    truncated = root / 'truncated.mp4'
    truncated.write_bytes(original[:len(original) * 2 // 3])
    files['truncated'] = truncated
    return ffmpeg, ffprobe, files


@pytest.mark.parametrize('name,rate,channels,duration,expected', [
    ('aac16', 16000, 1, 1402, 22432),
    ('aac48', 48000, 2, 750, 36000),
    ('pcm16', 16000, 1, 1402, 22432),
    ('pcm24', 48000, 2, 750, 36000),
])
def test_actual_decoded_sample_frames(decoded_clips, tmp_path, name, rate, channels, duration, expected):
    ffmpeg, ffprobe, files = decoded_clips
    report = video.score_video(*annotations(tmp_path, files[name], duration),
                               ffprobe=ffprobe, ffmpeg=ffmpeg)
    observed = report['video_verification']
    assert observed['decoded_sample_duration'] == 'MEASURED_PCM_FRAMES'
    assert observed['decoded_sample_rate_hz'] == rate
    assert observed['decoded_channels'] == channels
    assert observed['declared_pcm_frames'] == expected
    assert observed['decoded_pcm_frames'] == expected + observed['decoded_extra_frames']
    assert 0 <= observed['decoded_extra_frames'] <= (2048 if name.startswith('aac') else 0)
    assert observed['decoded_gapless_accuracy'] == 'NOT_CERTIFIED'
    assert report['acceptance'] == 'NOT_CERTIFIED'
    assert report['inference'] == 'NOT_RUN'


def test_actual_faststart_truncation_not_certified_by_header(decoded_clips, tmp_path):
    ffmpeg, ffprobe, files = decoded_clips
    paths = annotations(tmp_path, files['truncated'], 1402)
    # A complete header survives the truncated payload and yields the original
    # timeline: the existing metadata-only check cannot establish decodability.
    header = video.score_video(*paths, ffprobe=ffprobe)
    assert header['video_verification']['decoded_sample_duration'] == 'NOT_RUN'
    with pytest.raises(ValueError, match='FFmpeg audio decode|frame count'):
        video.score_video(*paths, ffprobe=ffprobe, ffmpeg=ffmpeg)


def test_actual_unsupported_codec_is_not_silently_accepted(decoded_clips, tmp_path):
    ffmpeg, ffprobe, files = decoded_clips
    with pytest.raises(ValueError, match='supports AAC'):
        video.score_video(*annotations(tmp_path, files['alac'], 1402), ffprobe=ffprobe, ffmpeg=ffmpeg)


def test_decode_budget_is_enforced_before_decoder(decoded_clips, tmp_path, monkeypatch):
    ffmpeg, ffprobe, files = decoded_clips
    monkeypatch.setattr(video, 'MAX_DECODED_PCM', 8192)
    with pytest.raises(ValueError, match='budget'):
        video.score_video(*annotations(tmp_path, files['aac16'], 1402), ffprobe=ffprobe, ffmpeg=ffmpeg)


@pytest.mark.parametrize('field,value', [('sample_rate', '0'), ('sample_rate', '１６０００'),
    ('sample_rate', '1e4'), ('sample_rate', 16000), ('channels', True), ('channels', 3),
    ('index', True), ('index', -1), ('index', '1')])
def test_invalid_decode_geometry(field, value):
    a = dict(index=1, codec_type='audio', codec_name='aac', start_pts=0,
             duration_ts=16000, time_base='1/16000', sample_rate='16000', channels=1)
    a[field] = value
    probe = {'streams': [a, dict(index=0, codec_type='video', start_pts=0)]}
    with pytest.raises(ValueError, match='geometry'):
        video._decode_geometry(probe, video.timeline(probe))


def test_fractional_declared_frames_are_rejected():
    a = dict(index=1, codec_type='audio', codec_name='aac', start_pts=0,
             duration_ts=16001, time_base='1/32000', sample_rate='16000', channels=1)
    probe = {'streams': [a, dict(index=0, codec_type='video', start_pts=0)]}
    with pytest.raises(ValueError, match='integral'):
        video._decode_geometry(probe, video.timeline(probe))


def test_cancellation_between_probe_and_decode(decoded_clips, tmp_path, monkeypatch):
    ffmpeg, ffprobe, files = decoded_clips
    stopped = False
    original = video._run
    def run(command, cancelled, label):
        nonlocal stopped
        result = original(command, cancelled, label)
        if label == 'FFprobe':
            stopped = True
        return result
    monkeypatch.setattr(video, '_run', run)
    with pytest.raises(InterruptedError):
        video.score_video(*annotations(tmp_path, files['aac16'], 1402),
                          ffprobe=ffprobe, ffmpeg=ffmpeg, cancelled=lambda: stopped)


@pytest.mark.parametrize('decode', [False, True])
@pytest.mark.parametrize('new_text', ['', 'another output'])
def test_hypothesis_change_during_video_verification(decoded_clips, tmp_path, monkeypatch, decode, new_text):
    ffmpeg, ffprobe, files = decoded_clips
    paths = annotations(tmp_path, files['aac16'], 1402)
    real = video.probe_snapshot
    def modified(*args):
        result = real(*args)
        row = json.loads(paths[2].read_text())
        row['text'] = new_text
        paths[2].write_text(json.dumps(row))
        return result
    monkeypatch.setattr(video, 'probe_snapshot', modified)
    with pytest.raises(ValueError, match='changed between'):
        video.score_video(*paths, ffprobe=ffprobe, ffmpeg=ffmpeg if decode else None)


@pytest.mark.parametrize('depth', [33, 1500])
def test_probe_json_depth_rejected_before_decoder(monkeypatch, depth):
    raw = b'{"unused":' + b'[' * (depth - 1) + b'0' + b']' * (depth - 1) + b'}'
    def forbidden(*args, **kwargs):
        pytest.fail('over-depth probe reached JSON decoder')
    monkeypatch.setattr(json, 'loads', forbidden)
    with pytest.raises(ValueError, match='nested too deeply'):
        video._probe_json(raw)


def test_probe_json_at_exact_depth_limit():
    raw = b'{"unused":' + b'[' * 31 + b'0' + b']' * 31 + b'}'
    assert 'unused' in video._probe_json(raw)


@pytest.mark.parametrize('encoding', ['utf-16', 'utf-32', 'utf-8-sig'])
def test_probe_json_requires_plain_utf8(encoding):
    with pytest.raises(ValueError):
        video._probe_json('{"streams": []}'.encode(encoding))


@pytest.mark.parametrize('raw', [b'{"streams": [], "streams": []}', b'{"x": NaN}',
                                b'{"x": 1e309}', b'{"x": "\\ud800"}'])
def test_probe_json_rejects_ambiguous_values(raw):
    with pytest.raises(ValueError):
        video._probe_json(raw)


def test_probe_json_preserves_multiblock_escaped_utf8():
    prefix = b'{"metadata":"'
    padding = b'x' * (65535 - len(prefix))
    raw = prefix + padding + b'\\"' + b'[' * 64 + ' Україна English'.encode() + b'"}'
    assert video._probe_json(raw)['metadata'] == padding.decode() + '"' + '[' * 64 + ' Україна English'


def test_probe_json_cancels_during_long_quoted_input(monkeypatch):
    checks = []
    def cancelled():
        checks.append(True)
        return len(checks) >= 2
    def forbidden(*args, **kwargs):
        pytest.fail('cancelled probe reached JSON decoder')
    monkeypatch.setattr(json, 'loads', forbidden)
    with pytest.raises(InterruptedError):
        video._probe_json(b'{"metadata":"' + b'x' * 140000 + b'"}', cancelled=cancelled)


def test_probe_snapshot_cancels_before_json_decoder(monkeypatch):
    stopped = False
    def completed(*args):
        nonlocal stopped
        stopped = True
        return b'{"streams": []}'
    def forbidden(*args, **kwargs):
        pytest.fail('cancelled FFprobe output reached JSON decoder')
    monkeypatch.setattr(video, '_run', completed)
    monkeypatch.setattr(json, 'loads', forbidden)
    with pytest.raises(InterruptedError):
        video.probe_snapshot(b'fixture', Path('ffprobe'), lambda: stopped)


@pytest.mark.parametrize('codec,ext', [('aac', 'mp4'), ('pcm_s16le', 'mov')])
def test_probe_json_real_video_snapshot(tmp_path, codec, ext):
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    assert ffmpeg and ffprobe
    path = tmp_path / ('fixture.' + ext)
    subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-y',
                    '-f', 'lavfi', '-i', 'color=black:s=32x32:r=25:d=1',
                    '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000:duration=1',
                    '-c:v', 'mpeg4', '-c:a', codec, str(path)], check=True, timeout=30)
    result = video.probe_snapshot(path.read_bytes(), ffprobe, lambda: False, ffmpeg)
    assert result['duration_ms'] == 1000
    assert result['declared_pcm_frames'] == 16000
    assert result['decoded_sample_duration'] == 'MEASURED_PCM_FRAMES'
    assert result['decoded_gapless_accuracy'] == 'NOT_CERTIFIED'


@pytest.mark.parametrize('which', range(3))
@pytest.mark.parametrize('stage', ['probe_snapshot', 'score'])
def test_same_bytes_replacement_during_video_settlement(decoded_clips, tmp_path, monkeypatch, which, stage):
    ffmpeg, ffprobe, files = decoded_clips
    media = tmp_path / 'fixture.mov'
    shutil.copyfile(files['pcm16'], media)
    paths = annotations(tmp_path, media, 1402)
    original = getattr(video, stage)

    def replaced(*args, **kwargs):
        result = original(*args, **kwargs)
        path = paths[which]
        staged = path.with_suffix('.replacement')
        staged.write_bytes(path.read_bytes())
        staged.replace(path)
        return result

    monkeypatch.setattr(video, stage, replaced)
    with pytest.raises(ValueError, match='changed during video qualification'):
        video.score_video(*paths, ffprobe=ffprobe, ffmpeg=ffmpeg)


@pytest.mark.parametrize('which', range(3))
def test_late_changed_content_during_video_settlement(decoded_clips, tmp_path, monkeypatch, which):
    ffmpeg, ffprobe, files = decoded_clips
    media = tmp_path / 'fixture.mov'
    shutil.copyfile(files['pcm16'], media)
    paths = annotations(tmp_path, media, 1402)
    original = video.score

    def modified(*args, **kwargs):
        result = original(*args, **kwargs)
        path = paths[which]
        path.write_bytes(path.read_bytes() + b'x')
        return result

    monkeypatch.setattr(video, 'score', modified)
    with pytest.raises(ValueError, match='changed during video qualification'):
        video.score_video(*paths, ffprobe=ffprobe, ffmpeg=ffmpeg)


@pytest.fixture(scope='module')
def selected_stream_fixture(tmp_path_factory):
    root = tmp_path_factory.mktemp('selected_audio')
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    assert ffmpeg and ffprobe
    path = root / 'selected.mov'
    subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-y',
                    '-f', 'lavfi', '-i', 'color=black:s=32x32:r=25:d=2',
                    '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000:duration=1',
                    '-f', 'lavfi', '-i', 'sine=frequency=880:sample_rate=48000:duration=1.5',
                    '-f', 'lavfi', '-i', 'sine=frequency=660:sample_rate=16000:duration=1',
                    '-map', '0:v', '-map', '1:a', '-map', '2:a', '-map', '3:a',
                    '-c:v', 'mpeg4', '-c:a', 'pcm_s16le', str(path)], check=True, timeout=30)
    return path, ffprobe, ffmpeg, hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize('index,rate,frames,ms', [(1, 16000, 16000, 1000),
                                                    (2, 48000, 72000, 1500),
                                                    (3, 16000, 16000, 1000)])
def test_selected_track_exact_pcm(selected_stream_fixture, index, rate, frames, ms):
    path, ffprobe, ffmpeg, digest = selected_stream_fixture
    report = video.verify_selected_audio(path, digest, index, ffprobe=ffprobe, ffmpeg=ffmpeg)
    raw = subprocess.check_output([ffmpeg, '-nostdin', '-v', 'error', '-i', str(path),
                                  '-map', '0:' + str(index), '-c:a', 'pcm_s16le',
                                  '-f', 's16le', '-'], timeout=30)
    assert report['media_sha256'] == digest
    assert report['audio_stream_index'] == index
    assert report['decoded_sample_rate_hz'] == rate
    assert report['decoded_pcm_frames'] == frames
    assert report['duration_ms'] == ms
    assert report['decoded_pcm_s16le_sha256'] == hashlib.sha256(raw).hexdigest()
    assert report['annotation_binding'] == report['inference'] == 'NOT_RUN'
    assert report['acceptance'] == 'NOT_CERTIFIED'


def test_equal_duration_tracks_have_distinct_pcm_identity(selected_stream_fixture):
    path, ffprobe, ffmpeg, digest = selected_stream_fixture
    first, third = [video.verify_selected_audio(path, digest, i, ffprobe=ffprobe, ffmpeg=ffmpeg)
                    for i in (1, 3)]
    assert first['duration_ms'] == third['duration_ms']
    assert first['decoded_pcm_s16le_sha256'] != third['decoded_pcm_s16le_sha256']


@pytest.mark.parametrize('index', [0, 4, True, '1', -1, 65536, None])
def test_invalid_selected_track_rejected(selected_stream_fixture, index):
    path, ffprobe, ffmpeg, digest = selected_stream_fixture
    with pytest.raises(ValueError):
        video.verify_selected_audio(path, digest, index, ffprobe=ffprobe, ffmpeg=ffmpeg)


def test_unselected_multi_track_still_rejected(selected_stream_fixture):
    path, ffprobe, ffmpeg, _ = selected_stream_fixture
    with pytest.raises(ValueError, match='exactly one'):
        video.probe_snapshot(path.read_bytes(), ffprobe, lambda: False, ffmpeg)


def test_duplicate_absolute_stream_indices_rejected():
    a = dict(index=1, codec_type='audio', codec_name='pcm_s16le', start_pts=0,
             duration_ts=16000, time_base='1/16000')
    v = dict(index=0, codec_type='video', start_pts=0)
    with pytest.raises(ValueError, match='ambiguous stream indices'):
        video.timeline({'streams': [v, a, dict(a, codec_type='subtitle')]}, audio_stream_index=1)


def test_selected_track_wrong_digest_rejected(selected_stream_fixture, monkeypatch):
    path, ffprobe, ffmpeg, _ = selected_stream_fixture
    monkeypatch.setattr(video, 'probe_snapshot', lambda *args, **kwargs: pytest.fail('decoder reached'))
    with pytest.raises(ValueError, match='digest mismatch'):
        video.verify_selected_audio(path, '0' * 64, 1, ffprobe=ffprobe, ffmpeg=ffmpeg)


def test_selected_track_cancellation(selected_stream_fixture, monkeypatch):
    path, ffprobe, ffmpeg, digest = selected_stream_fixture
    original = video._run
    stopped = False
    def run(command, cancelled, label):
        nonlocal stopped
        result = original(command, cancelled, label)
        if label == 'FFprobe':
            stopped = True
        return result
    monkeypatch.setattr(video, '_run', run)
    with pytest.raises(InterruptedError):
        video.verify_selected_audio(path, digest, 1, ffprobe=ffprobe, ffmpeg=ffmpeg,
                                    cancelled=lambda: stopped)


def test_selected_track_requires_both_decoders(selected_stream_fixture):
    path, ffprobe, ffmpeg, digest = selected_stream_fixture
    with pytest.raises(ValueError, match='requires FFprobe and FFmpeg'):
        video.verify_selected_audio(path, digest, 1, ffprobe=ffprobe, ffmpeg=None)


def _selected_annotations(tmp_path, fixture, index):
    path, ffprobe, ffmpeg, digest = fixture
    receipt = video.verify_selected_audio(path, digest, index, ffprobe=ffprobe, ffmpeg=ffmpeg)
    keys = ('audio_stream_index', 'decoded_pcm_s16le_sha256', 'decoded_sample_rate_hz',
            'decoded_channels', 'decoded_pcm_frames')
    row = dict(schema='res07-selected-video-observation-v1', origin='synthetic_control',
               media_sha256=digest, duration_ms=receipt['duration_ms'], text='добрий день',
               cues=None, speakers=None, selected_audio={key: receipt[key] for key in keys})
    paths = [tmp_path / (role + '.json') for role in ('reference', 'hypothesis')]
    for target, role in zip(paths, ('reference', 'hypothesis')):
        target.write_text(json.dumps(dict(row, role=role)), encoding='utf-8')
    return paths


def _score_selected(fixture, paths, index, **kwargs):
    media, ffprobe, ffmpeg, digest = fixture
    return video.score_selected_video(media, *paths, expected_media_sha256=digest,
                                      audio_stream_index=index, ffprobe=ffprobe, ffmpeg=ffmpeg,
                                      **kwargs)


@pytest.mark.parametrize('index', [1, 2, 3])
def test_score_selected_track_bound_annotations(selected_stream_fixture, tmp_path, index):
    paths = _selected_annotations(tmp_path, selected_stream_fixture, index)
    report = _score_selected(selected_stream_fixture, paths, index, include_cer=True)
    assert report['selected_audio']['audio_stream_index'] == index
    assert report['video_verification']['annotation_binding'] == 'MATCHED_DECLARED_IDENTITY'
    assert report['metrics']['wer']['status'] == report['metrics']['cer']['status'] == 'MEASURED'
    assert report['inference'] == report['listening'] == 'NOT_RUN'
    assert report['acceptance'] == 'NOT_CERTIFIED'


@pytest.mark.parametrize('which', [0, 1])
@pytest.mark.parametrize('key,value', [('audio_stream_index', True), ('audio_stream_index', 3),
                                       ('decoded_pcm_s16le_sha256', '0' * 64),
                                       ('decoded_sample_rate_hz', 48000), ('decoded_channels', 2),
                                       ('decoded_pcm_frames', 16001), ('unexpected', 1)])
def test_score_selected_rejects_wrong_binding(selected_stream_fixture, tmp_path, which, key, value):
    paths = _selected_annotations(tmp_path, selected_stream_fixture, 1)
    row = json.loads(paths[which].read_text(encoding='utf-8'))
    row['selected_audio'][key] = value
    paths[which].write_text(json.dumps(row), encoding='utf-8')
    with pytest.raises(ValueError, match='different selected audio'):
        _score_selected(selected_stream_fixture, paths, 1)


def test_score_selected_rejects_equal_duration_other_track(selected_stream_fixture, tmp_path):
    paths = _selected_annotations(tmp_path, selected_stream_fixture, 1)
    with pytest.raises(ValueError, match='different selected audio'):
        _score_selected(selected_stream_fixture, paths, 3)


def test_score_selected_rejects_legacy_annotation(selected_stream_fixture, tmp_path):
    paths = _selected_annotations(tmp_path, selected_stream_fixture, 1)
    row = json.loads(paths[0].read_text(encoding='utf-8'))
    row['schema'] = 'res07-observation-v1'
    del row['selected_audio']
    paths[0].write_text(json.dumps(row), encoding='utf-8')
    with pytest.raises(ValueError, match='annotation schema'):
        _score_selected(selected_stream_fixture, paths, 1)


def test_score_selected_rejects_wrong_duration(selected_stream_fixture, tmp_path):
    paths = _selected_annotations(tmp_path, selected_stream_fixture, 1)
    for path in paths:
        row = json.loads(path.read_text(encoding='utf-8'))
        row['duration_ms'] = 999
        path.write_text(json.dumps(row), encoding='utf-8')
    with pytest.raises(ValueError, match='duration differs'):
        _score_selected(selected_stream_fixture, paths, 1)


def test_score_selected_rejects_late_replacement(selected_stream_fixture, tmp_path, monkeypatch):
    paths = _selected_annotations(tmp_path, selected_stream_fixture, 1)
    original = video.score
    def replaced(*args, **kwargs):
        report = original(*args, **kwargs)
        staged = tmp_path / 'replacement.json'
        staged.write_bytes(paths[1].read_bytes())
        staged.replace(paths[1])
        return report
    monkeypatch.setattr(video, 'score', replaced)
    with pytest.raises(ValueError, match='changed during selected video'):
        _score_selected(selected_stream_fixture, paths, 1)


def test_score_selected_cancelled_after_scoring(selected_stream_fixture, tmp_path, monkeypatch):
    paths = _selected_annotations(tmp_path, selected_stream_fixture, 1)
    original = video.score
    stopped = False
    def stopped_score(*args, **kwargs):
        nonlocal stopped
        report = original(*args, **kwargs)
        stopped = True
        return report
    monkeypatch.setattr(video, 'score', stopped_score)
    with pytest.raises(InterruptedError):
        _score_selected(selected_stream_fixture, paths, 1, cancelled=lambda: stopped)


def test_generic_score_refuses_selected_schema(selected_stream_fixture, tmp_path):
    from score_observation import score
    paths = _selected_annotations(tmp_path, selected_stream_fixture, 1)
    with pytest.raises(ValueError, match='annotation schema'):
        score(selected_stream_fixture[0], *paths)


@pytest.mark.parametrize('selection', [None, 1])
@pytest.mark.parametrize('extra_indices', [(0,), (1,), (2, 2), (True,), ('2',),
                                          (-1,), (65536,), (None,)])
def test_all_stream_indices_are_valid_and_unique(selection, extra_indices):
    audio = dict(index=1, codec_type='audio', codec_name='pcm_s16le', start_pts=0,
                 duration_ts=16000, time_base='1/16000')
    picture = dict(index=0, codec_type='video', start_pts=0)
    extra = [dict(index=index, codec_type='subtitle') for index in extra_indices]
    with pytest.raises(ValueError, match='ambiguous stream indices'):
        video.timeline({'streams': [picture, audio, *extra]}, audio_stream_index=selection)


@pytest.mark.parametrize('selection', [None, 1])
@pytest.mark.parametrize('extra_indices', [(), (2,), (65535, 2)])
def test_nonconflicting_auxiliary_streams_remain_supported(selection, extra_indices):
    audio = dict(index=1, codec_type='audio', codec_name='pcm_s16le', start_pts=0,
                 duration_ts=16000, time_base='1/16000')
    picture = dict(index=0, codec_type='video', start_pts=0)
    extra = [dict(index=index, codec_type='subtitle') for index in extra_indices]
    result = video.timeline({'streams': [picture, audio, *extra]}, audio_stream_index=selection)
    assert result['audio_stream_index'] == 1
    assert result['duration_ms'] == 1000


def test_actual_subtitle_track_does_not_change_audio_binding(tmp_path):
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    assert ffmpeg and ffprobe
    subtitle = tmp_path / 'subtitle.srt'
    subtitle.write_text('1\n00:00:00,000 --> 00:00:00,750\nДобрий день / Hello\n',
                        encoding='utf-8')
    media = tmp_path / 'with-subtitles.mp4'
    subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-y',
                    '-f', 'lavfi', '-i', 'color=black:s=32x32:r=25:d=1',
                    '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000:duration=1',
                    '-i', str(subtitle), '-map', '0:v', '-map', '1:a', '-map', '2:s',
                    '-c:v', 'mpeg4', '-c:a', 'aac', '-c:s', 'mov_text', str(media)],
                   check=True, timeout=30)
    raw = media.read_bytes()
    implicit = video.probe_snapshot(raw, ffprobe, lambda: False, ffmpeg)
    explicit = video.probe_snapshot(raw, ffprobe, lambda: False, ffmpeg, audio_stream_index=1)
    assert implicit == explicit
    assert implicit['duration_ms'] == 1000
    assert implicit['decoded_sample_duration'] == 'MEASURED_PCM_FRAMES'
    pcm = subprocess.check_output([ffmpeg, '-nostdin', '-v', 'error', '-i', str(media),
                                   '-map', '0:1', '-c:a', 'pcm_s16le', '-f', 's16le', '-'],
                                  timeout=30)
    assert implicit['decoded_pcm_frames'] == len(pcm) // 2
    assert implicit['decoded_pcm_s16le_sha256'] == hashlib.sha256(pcm).hexdigest()
