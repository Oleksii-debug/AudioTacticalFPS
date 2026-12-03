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
