import hashlib
import json
import wave

import pytest
from verify_subtitle_exports import parse_plain_subtitles, verify_exports


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def exports(tmp_path):
    media = tmp_path / 'звук.wav'
    with wave.open(str(media), 'wb') as out:
        out.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        out.writeframes(bytes(64000))
    files = {f: tmp_path / ('test.' + f) for f in ('txt', 'srt', 'vtt', 'json')}
    files['json'].write_text(json.dumps(dict(duration=2, text='Привіт world!', segments=[
        dict(start=.1, end=.6, text='Привіт'), dict(start=.5, end=1.5, text='world!')])), encoding='utf-8')
    files['txt'].write_bytes('Привіт world!\r\n'.encode())
    files['srt'].write_bytes('1\r\n00:00:00,100 --> 00:00:00,600\r\nПривіт\r\n\r\n2\r\n00:00:00,500 --> 00:00:01,500\r\nworld!\r\n'.encode())
    files['vtt'].write_bytes('WEBVTT\n\n00:00.100 --> 00:00.600\nПривіт\n\n00:00.500 --> 00:01.500\nworld!\n'.encode())
    return media, files


def verify(exports, **options):
    media, files = exports
    hashes = {'media': digest(media), **{f: digest(p) for f, p in files.items()}}
    return verify_exports(media, files, hashes, **options)


def test_exact_unicode_and_overlap(exports):
    report = verify(exports)
    assert report['formats']['srt']['cues'] == report['formats']['vtt']['cues'] == 2
    assert report['formats']['srt']['max_boundary_delta_ms'] == 0
    assert report['inference'] == 'NOT_RUN'
    assert report['receipt_authentication'] == 'NOT_RUN'


@pytest.mark.parametrize('format,old,new', [
    ('txt','Привіт','Привeт'), ('txt','world!','world'), ('txt','world!','World!'),
    ('srt','00:00:00,100','00:00:00,102'), ('srt','00:00:00,600','00:00:00,099'),
    ('srt','00:00:01,500','00:00:02,001'), ('srt','00:00:00,500','00:00:00,050'),
    ('srt','\n2\r','\n3\r'), ('srt','Привіт','<i>Привіт</i>'), ('srt','world!',''),
    ('srt','00:00:00,100','00:00:00.100'), ('srt','00:00:00,100','00:60:00,100'),
    ('vtt','WEBVTT','WEBVT'), ('vtt','WEBVTT\n\n','WEBVTT\n'),
    ('vtt','00:00.100','00:00,100'), ('vtt','00:00.600','00:00.100'),
    ('vtt','00:01.500','00:02.001'), ('vtt','world!','world?'),
    ('vtt','Привіт','Привіт &amp;'), ('vtt','00:00.600','00:00.600 align:start'),
    ('vtt','\n\n00:00.500','\n\nNOTE extra\n\n00:00.500'),
])
def test_wrong_bytes_even_with_correct_hash(exports, format, old, new):
    path = exports[1][format]
    path.write_bytes(path.read_bytes().replace(old.encode(), new.encode()))
    with pytest.raises(ValueError):
        verify(exports)


@pytest.mark.parametrize('format,old,new', [('srt','00:00:00,100','00:00:00,101'),('vtt','00:00.100','00:00.099')])
def test_one_ms_rounding(exports, format, old, new):
    path = exports[1][format]
    path.write_bytes(path.read_bytes().replace(old.encode(), new.encode()))
    assert verify(exports)['formats'][format]['max_boundary_delta_ms'] == 1


@pytest.mark.parametrize('key',['media','txt','srt','vtt','json'])
def test_digest_pin(exports, key):
    media, files = exports
    hashes = {'media': digest(media), **{f: digest(p) for f,p in files.items()}}
    hashes[key] = '0'*64
    with pytest.raises(ValueError):
        verify_exports(media, files, hashes)


@pytest.mark.parametrize('duration',[0,1.9,2.1,True,float('nan')])
def test_false_duration(exports,duration):
    path = exports[1]['json']
    meta = json.loads(path.read_bytes()); meta['duration'] = duration
    path.write_text(json.dumps(meta))
    with pytest.raises(ValueError):
        verify(exports)


def test_silence(exports):
    files = exports[1]
    files['json'].write_text(json.dumps(dict(duration=2,text='',segments=[])))
    files['txt'].write_bytes(b''); files['srt'].write_bytes(b''); files['vtt'].write_bytes(b'WEBVTT\n\n')
    assert verify(exports)['formats']['vtt']['cues'] == 0


def test_bom_and_numeric_vtt():
    assert parse_plain_subtitles(b'\xef\xbb\xbfWEBVTT\r\n\r\n1\r\n00:00:01.000 --> 00:00:02.000\r\na\r\n', 'vtt') == [(1000,2000,'a')]


def test_cancel(exports):
    with pytest.raises(InterruptedError):
        verify(exports,cancelled=lambda: True)


def test_change_after_parsing(exports, monkeypatch):
    import verify_subtitle_exports as module
    original = module.parse_plain_subtitles
    def modified(raw, format, **kwargs):
        result = original(raw, format, **kwargs)
        if format == 'vtt':
            exports[1]['srt'].write_bytes(b'changed')
        return result
    monkeypatch.setattr(module,'parse_plain_subtitles',modified)
    with pytest.raises(ValueError,match='changed during'):
        verify(exports)


def test_text_and_txt_cannot_collude_against_segments(exports):
    files = exports[1]
    meta = json.loads(files['json'].read_bytes())
    meta['text'] = 'another text'
    files['json'].write_text(json.dumps(meta))
    files['txt'].write_text('another text')
    with pytest.raises(ValueError, match='ordered segments'):
        verify(exports)


@pytest.mark.parametrize('format,raw', [('vtt',b'WEBVTT'),('vtt',b'WEBVTT\nNOTE x'),
    ('srt',b'1\n00:00:00,000 --> 00:00:00,001\n\xff'),
    ('vtt',b'WEBVTT\n\n00:00.000 --> 00:00.001\na\x00')])
def test_invalid_raw(format,raw):
    with pytest.raises(ValueError):
        parse_plain_subtitles(raw,format)


def test_ffprobe_independent_timing(exports):
    import shutil
    import subprocess
    from decimal import Decimal
    probe = shutil.which('ffprobe')
    assert probe, 'Local FFprobe required for independent decoder evidence'
    for format in ('srt','vtt'):
        path = exports[1][format]
        raw = subprocess.check_output([probe,'-v','error','-show_packets','-select_streams','s:0',
            '-show_entries','packet=pts_time,duration_time','-of','json',str(path)], timeout=15)
        packets = json.loads(raw)['packets']
        def ms(value):
            return int(Decimal(value)*1000)
        actual = [(ms(p['pts_time']),ms(p['pts_time'])+ms(p['duration_time'])) for p in packets]
        expected = [(a,b) for a,b,_ in parse_plain_subtitles(path.read_bytes(),format)]
        assert actual == expected == [(100,600),(500,1500)]


@pytest.fixture(scope='module')
def export_videos(tmp_path_factory):
    import shutil
    import subprocess
    root = tmp_path_factory.mktemp('export-videos')
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    assert ffmpeg and ffprobe
    files = {}
    for name, codec in [('aac.mp4', 'aac'), ('pcm.mov', 'pcm_s16le')]:
        path = root / name
        subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-y',
                        '-f', 'lavfi', '-i', 'color=black:s=32x32:r=25:d=2',
                        '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000:duration=2',
                        '-c:v', 'mpeg4', '-c:a', codec, '-movflags', '+faststart', str(path)],
                       check=True, timeout=30)
        files[name] = path
    original = files['aac.mp4'].read_bytes()
    truncated = root / 'truncated.mp4'
    truncated.write_bytes(original[:len(original) * 2 // 3])
    files['truncated.mp4'] = truncated
    return files, ffprobe, ffmpeg


@pytest.mark.parametrize('name', ['aac.mp4', 'pcm.mov'])
def test_four_exports_bound_to_real_decoded_video(exports, export_videos, name):
    files, ffprobe, ffmpeg = export_videos
    report = verify((files[name], exports[1]), ffprobe=ffprobe, ffmpeg=ffmpeg)
    assert report['schema'] == 'res07-plain-video-export-comparison-v1'
    assert 'pcm' not in report
    assert report['video']['decoded_sample_duration'] == 'MEASURED_PCM_FRAMES'
    assert report['video']['duration_ms'] == 2000
    assert report['formats']['txt']['status'] == 'MATCH'
    assert report['formats']['srt']['cues'] == report['formats']['vtt']['cues'] == 2
    assert report['inference'] == report['receipt_authentication'] == 'NOT_RUN'
    assert report['acceptance'] == 'NOT_CERTIFIED'


@pytest.mark.parametrize('missing', ['both', 'ffmpeg', 'ffprobe'])
def test_video_requires_explicit_both_decoders(exports, export_videos, missing):
    files, ffprobe, ffmpeg = export_videos
    opts = {'ffprobe': ffprobe, 'ffmpeg': ffmpeg}
    if missing == 'both':
        opts = {}
    else:
        opts.pop(missing)
    with pytest.raises(ValueError, match='requires both'):
        verify((files['aac.mp4'], exports[1]), **opts)


def test_video_exports_reject_truncated_audio(exports, export_videos):
    files, ffprobe, ffmpeg = export_videos
    with pytest.raises(ValueError, match='FFmpeg audio decode|frame count'):
        verify((files['truncated.mp4'], exports[1]), ffprobe=ffprobe, ffmpeg=ffmpeg)


@pytest.mark.parametrize('duration', [1.9, 2.1])
def test_video_exports_reject_wrong_json_duration(exports, export_videos, duration):
    files, ffprobe, ffmpeg = export_videos
    path = exports[1]['json']
    meta = json.loads(path.read_bytes()); meta['duration'] = duration
    path.write_text(json.dumps(meta))
    with pytest.raises(ValueError, match='video audio timeline'):
        verify((files['aac.mp4'], exports[1]), ffprobe=ffprobe, ffmpeg=ffmpeg)


def test_video_exports_reject_wrong_srt_payload(exports, export_videos):
    files, ffprobe, ffmpeg = export_videos
    path = exports[1]['srt']
    path.write_bytes(path.read_bytes().replace(b'world!', b'world?'))
    with pytest.raises(ValueError, match='cue differs'):
        verify((files['pcm.mov'], exports[1]), ffprobe=ffprobe, ffmpeg=ffmpeg)


def test_video_export_media_change_after_decode(exports, export_videos, tmp_path, monkeypatch):
    import verify_subtitle_exports as module
    files, ffprobe, ffmpeg = export_videos
    media = tmp_path / 'mutable.mp4'
    media.write_bytes(files['aac.mp4'].read_bytes())
    original = module.probe_snapshot
    def modified(*args):
        result = original(*args)
        media.write_bytes(b'changed')
        return result
    monkeypatch.setattr(module, 'probe_snapshot', modified)
    with pytest.raises(ValueError, match='changed during'):
        verify((media, exports[1]), ffprobe=ffprobe, ffmpeg=ffmpeg)


def test_video_decoder_options_not_accepted_for_wav(exports, export_videos):
    _, ffprobe, ffmpeg = export_videos
    with pytest.raises(ValueError, match='require MOV or MP4'):
        verify(exports, ffprobe=ffprobe, ffmpeg=ffmpeg)


@pytest.mark.parametrize('bad', ['\x00', '\x0b', '\x0c', '\x1c', '\x7f', '\x80', '\x85', '\x9f', '\ud800', '\udfff'])
def test_plain_rejects_controls_before_normalization(bad):
    from verify_subtitle_exports import _plain
    with pytest.raises(ValueError):
        _plain('Привіт' + bad + 'world!')


@pytest.mark.parametrize('format', ['srt', 'vtt'])
@pytest.mark.parametrize('bad', ['\x80', '\x85', '\x9f'])
def test_subtitle_rejects_c1_payload(format, bad):
    header = ('1\n00:00:00,100 --> 00:00:00,600\n' if format == 'srt'
              else 'WEBVTT\n\n00:00.100 --> 00:00.600\n')
    with pytest.raises(ValueError):
        parse_plain_subtitles((header + 'Привіт' + bad + 'world!\n').encode(), format)


@pytest.mark.parametrize('bad', ['\x0b', '\x0c', '\x1c', '\x85'])
@pytest.mark.parametrize('format', ['srt', 'vtt'])
def test_subtitle_rejects_control_only_structure(format, bad):
    raw = bad if format == 'srt' else 'WEBVTT\n' + bad + '\n'
    with pytest.raises(ValueError):
        parse_plain_subtitles(raw.encode(), format)


def test_plain_keeps_valid_multilingual_text():
    from verify_subtitle_exports import _plain
    assert _plain('  Привіт\tworld!\r\nЇжак  café 😀  ') == 'Привіт world! Їжак café 😀'


@pytest.mark.parametrize('format', ['srt', 'vtt'])
def test_valid_bom_crlf_and_unicode(format):
    header = ('1\r\n00:00:00,100 --> 00:00:00,600\r\n' if format == 'srt'
              else 'WEBVTT\r\n\r\n00:00.100 --> 00:00.600\r\n')
    raw = ('\ufeff' + header + 'Привіт\tworld! 😀\r\n').encode()
    assert parse_plain_subtitles(raw, format) == [(100, 600, 'Привіт world! 😀')]


@pytest.mark.parametrize('format,raw', [('srt', b''), ('vtt', b'WEBVTT\n\n')])
def test_valid_silence(format, raw):
    assert parse_plain_subtitles(raw, format) == []


@pytest.mark.parametrize('format', ['txt', 'json', 'srt', 'vtt'])
def test_pinned_exports_cannot_hide_nel_as_whitespace(exports, format):
    files = exports[1]
    # An independently pinned but corrupted export must not qualify as exact.
    if format == 'json':
        meta = json.loads(files['json'].read_bytes())
        meta['text'] = meta['text'].replace(' ', '\x85')
        files['json'].write_text(json.dumps(meta), encoding='utf-8')
    elif format == 'txt':
        files['txt'].write_bytes(files['txt'].read_bytes().replace(b' ', '\x85'.encode()))
    elif format == 'srt':
        files['srt'].write_bytes(files['srt'].read_bytes().replace('Привіт'.encode(), 'Привіт\x85'.encode()))
    else:
        files['vtt'].write_bytes(files['vtt'].read_bytes().replace('Привіт'.encode(), 'Привіт\x85'.encode()))
    with pytest.raises(ValueError):
        verify(exports)



@pytest.mark.parametrize('depth', [33, 1500])
def test_pinned_export_depth_rejected_before_decoder_and_media(exports, monkeypatch, depth):
    import verify_subtitle_exports as module
    path = exports[1]['json']
    raw = path.read_bytes()
    path.write_bytes(raw[:-1] + b',"unused":' + b'[' * depth + b'0' + b']' * depth + b'}')
    def forbidden(*args, **kwargs):
        pytest.fail('over-depth export reached decoder or media verification')
    monkeypatch.setattr(json, 'loads', forbidden)
    monkeypatch.setattr(module, 'verify_pcm_observation', forbidden)
    with pytest.raises(ValueError, match='nested too deeply'):
        verify(exports)


def test_pinned_export_at_exact_json_depth_limit(exports):
    path = exports[1]['json']
    raw = path.read_bytes()
    # The outer object counts as one container; the unused field adds 31.
    path.write_bytes(raw[:-1] + b',"unused":' + b'[' * 31 + b'0' + b']' * 31 + b'}')
    assert verify(exports)['formats']['vtt']['cues'] == 2


def test_pinned_export_multiblock_escaped_metadata(exports):
    path = exports[1]['json']
    raw = path.read_bytes()
    prefix = raw[:-1] + b',"unused":"'
    # Position an escaping backslash at the last byte of a scan block.
    padding = b'x' * (65535 - len(prefix))
    path.write_bytes(prefix + padding + b'\\"' + b'[' * 64 + ' Україна English'.encode() + b'"}')
    assert verify(exports)['formats']['srt']['cues'] == 2


@pytest.mark.parametrize('operation', ['edit', 'remove', 'replace-identical'])
def test_earlier_export_cannot_change_during_final_json_digest(exports, monkeypatch, operation):
    import os
    import verify_subtitle_exports as module
    files = exports[1]
    original = module.read_bound

    def modified(path, limit, cancelled, **kwargs):
        result = original(path, limit, cancelled, **kwargs)
        if path == files['json'] and not kwargs.get('retain', False):
            if operation == 'edit':
                files['txt'].write_bytes(b'changed after its final digest')
            elif operation == 'remove':
                files['txt'].unlink()
            else:
                replacement = files['txt'].with_suffix('.replacement')
                replacement.write_bytes(files['txt'].read_bytes())
                os.replace(replacement, files['txt'])
        return result

    monkeypatch.setattr(module, 'read_bound', modified)
    with pytest.raises(ValueError, match='changed during export qualification: txt'):
        verify(exports)


def test_unchanged_separate_empty_silence_exports_remain_valid(exports):
    files = exports[1]
    files['json'].write_text(json.dumps(dict(duration=2, text='', segments=[])))
    files['txt'].write_bytes(b'')
    files['srt'].write_bytes(b'')
    files['vtt'].write_bytes(b'WEBVTT\n\n')
    assert not files['txt'].samefile(files['srt'])
    report = verify(exports)
    assert report['formats']['txt']['status'] == 'MATCH'
    assert report['formats']['srt']['cues'] == report['formats']['vtt']['cues'] == 0
    assert report['acceptance'] == 'NOT_CERTIFIED'


@pytest.mark.parametrize('stop_at', ['media', 'txt', 'srt', 'vtt', 'json'])
def test_cancel_after_final_export_snapshot(exports, monkeypatch, stop_at):
    import verify_subtitle_exports as module
    media, files = exports
    keys = ['media', 'txt', 'srt', 'vtt', 'json']
    labels = {path: key for key, path in [('media', media), *files.items()]}
    original = module._export_snapshot
    seen = []
    stopped = False

    def observed(path):
        nonlocal stopped
        result = original(path)
        seen.append(labels[path])
        if len(seen) > len(keys) and labels[path] == stop_at:
            stopped = True
        return result

    monkeypatch.setattr(module, '_export_snapshot', observed)
    with pytest.raises(InterruptedError, match='cancelled'):
        verify(exports, cancelled=lambda: stopped)
    assert seen == keys + keys[:keys.index(stop_at) + 1]


def _make_silence_exports(files):
    files['json'].write_text(json.dumps(dict(duration=2, text='', segments=[])), encoding='utf-8')
    files['txt'].write_bytes(b'')
    files['srt'].write_bytes(b'')
    files['vtt'].write_bytes(b'WEBVTT\n\n')


@pytest.mark.parametrize('alias', ['same_path', 'hardlink'])
def test_silence_export_roles_require_distinct_files(exports, alias):
    import os
    files = exports[1]
    _make_silence_exports(files)
    if alias == 'same_path':
        files['srt'] = files['txt']
    else:
        files['srt'].unlink()
        os.link(files['txt'], files['srt'])
    assert files['srt'].samefile(files['txt'])
    with pytest.raises(ValueError, match='separate media and export files'):
        verify(exports)


def test_unchanged_distinct_silence_and_unrelated_hardlink(exports):
    import os
    files = exports[1]
    _make_silence_exports(files)
    os.link(files['txt'], files['txt'].with_suffix('.other'))
    assert not files['srt'].samefile(files['txt'])
    report = verify(exports)
    assert report['formats']['srt']['cues'] == report['formats']['vtt']['cues'] == 0
    assert report['formats']['txt']['status'] == 'MATCH'


@pytest.mark.parametrize('stop_at', ['media', 'txt', 'srt', 'vtt', 'json'])
def test_cancel_during_initial_export_snapshot(exports, monkeypatch, stop_at):
    import verify_subtitle_exports as module
    media, files = exports
    keys = ['media', 'txt', 'srt', 'vtt', 'json']
    labels = {path: key for key, path in [('media', media), *files.items()]}
    original = module._export_snapshot
    seen = []
    stopped = False

    def observed(path):
        nonlocal stopped
        result = original(path)
        seen.append(labels[path])
        stopped = labels[path] == stop_at
        return result

    def forbidden(*args, **kwargs):
        pytest.fail('Cancelled snapshot admission reached JSON reading')

    monkeypatch.setattr(module, '_export_snapshot', observed)
    monkeypatch.setattr(module, '_read_json', forbidden)
    with pytest.raises(InterruptedError, match='cancelled'):
        verify(exports, cancelled=lambda: stopped)
    assert seen == keys[:keys.index(stop_at) + 1]
