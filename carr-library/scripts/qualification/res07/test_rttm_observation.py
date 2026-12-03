import hashlib
import io
import json
import wave

import pytest
import rttm_observation as rttm_module
import score_pcm_observation as pcm_module
from rttm_observation import rttm_observation
from score_pcm_observation import score_pcm


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def row(start='0.000', length='0.800', label='A', uri='sample', channel='1'):
    return f'SPEAKER {uri} {channel} {start} {length} <NA> <NA> {label} <NA> <NA>\n'


@pytest.fixture
def case(tmp_path):
    media = tmp_path / 'sample.wav'
    with wave.open(str(media), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\0\0' * 16000)
    rttm = tmp_path / 'sample.rttm'
    def convert(content, **overrides):
        rttm.write_bytes(content if isinstance(content, bytes) else content.encode('utf-8'))
        options = dict(expected_media_sha256=digest(media), expected_rttm_sha256=digest(rttm),
                       duration_ms=1000, recording_id='sample', role='reference',
                       origin='synthetic_control')
        options.update(overrides)
        return rttm_observation(media, rttm, **options)
    return media, convert


def test_pyannote_rttm_roundtrip(case, tmp_path):
    core = pytest.importorskip('pyannote.core')
    media, convert = case
    ref = core.Annotation(uri='sample')
    ref[core.Segment(0, .8), 'trackA'] = 'A'
    ref[core.Segment(.4, 1), 'trackB'] = 'B'
    hyp = core.Annotation(uri='sample')
    hyp[core.Segment(0, 1)] = 'X'
    paths = []
    for source, role in [(ref, 'reference'), (hyp, 'hypothesis')]:
        output = io.StringIO()
        source.write_rttm(output)
        ann = convert(output.getvalue(), role=role)
        p = tmp_path / (role + '.json')
        p.write_text(json.dumps(ann), encoding='utf-8')
        paths.append(p)
    metrics = score_pcm(media, *paths)['metrics']
    actual = metrics['der']['result']
    assert actual['reference_overlap_ms'] == 400
    assert actual['reference_speaker_ms'] == 1400
    assert actual['missed_speaker_ms'] == 400
    assert actual['confusion_speaker_ms'] == 200
    assert actual['der'] == pytest.approx(600 / 1400)
    assert metrics['wer']['status'] == metrics['cue_timing']['status'] == 'NOT_RUN'


def test_empty_and_duplicate(case):
    _, convert = case
    assert convert('')['speakers'] == []
    ann = convert(row(label='Мовець') * 2)
    assert ann['speakers'] == [dict(speaker='Мовець', start_ms=0, end_ms=800)] * 2


@pytest.mark.parametrize('content', [row(uri='other'), row(channel='2'), row(start='0.201'),
    row(length='0.000'), row(start='-0.1'), row(length='NaN'), row(length='0.0001'),
    row(label='<NA>'), row(label='a\u200bb'), row(label='a\x00b'), row() + row(uri='other'),
    row().replace('<NA>', 'other', 1), row().replace('SPEAKER', 'SPKR-INFO'),
    row().strip() + ' extra', b'\xff', ''.join(row(label=f'S{i}') for i in range(13))])
def test_reject_invalid(case, content):
    _, convert = case
    with pytest.raises(ValueError):
        convert(content)


@pytest.mark.parametrize('overrides', [dict(expected_media_sha256='0'*64),
    dict(expected_rttm_sha256='0'*64), dict(duration_ms=999), dict(role='other'),
    dict(role='hypothesis', origin='independent_review'), dict(recording_id='a b')])
def test_reject_binding(case, overrides):
    _, convert = case
    with pytest.raises(ValueError):
        convert(row(), **overrides)


def test_cancellation(case):
    _, convert = case
    with pytest.raises(InterruptedError):
        convert(row(), cancelled=lambda: True)


def test_stereo_rejected(case):
    media, convert = case
    with wave.open(str(media), 'wb') as stream:
        stream.setparams((2, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\0\0\0\0' * 16000)
    with pytest.raises(ValueError, match='mono'):
        convert(row())


@pytest.fixture
def media(tmp_path):
    path = tmp_path / 'голос.wav'
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(bytes(32000))
    return path


@pytest.fixture
def observations(media, tmp_path):
    ref, hyp = tmp_path / 'ref.json', tmp_path / 'hyp.json'
    base = dict(schema='res07-observation-v1', origin='synthetic_control',
                duration_ms=1000, media_sha256=digest(media),
                text='Привіт world', cues=None, speakers=None)
    ref.write_text(json.dumps(dict(base, role='reference')), encoding='utf-8')
    hyp.write_text(json.dumps(dict(base, role='hypothesis', text='Привіт hello')), encoding='utf-8')
    return media, ref, hyp


@pytest.mark.parametrize('depth', [33, 1500])
def test_pcm_depth_rejected_before_decoder_and_media(observations, monkeypatch, depth):
    _, ref, _ = observations
    raw = ref.read_bytes()
    ref.write_bytes(raw[:-1] + b',"unused":' + b'[' * depth + b'0' + b']' * depth + b'}')
    def forbidden(*args, **kwargs):
        pytest.fail('over-depth input reached JSON decoder or PCM verification')
    monkeypatch.setattr(json, 'loads', forbidden)
    monkeypatch.setattr(pcm_module, 'verify_pcm_observation', forbidden)
    with pytest.raises(ValueError, match='nested too deeply'):
        pcm_module.score_pcm(*observations)


@pytest.mark.parametrize('suffix', [b',"role":"reference"}', b',"unused":NaN}',
                                    b',"unused":1e309}', b',"unused":"\\ud800"}'])
def test_pcm_invalid_hints_rejected_before_media(observations, monkeypatch, suffix):
    _, ref, _ = observations
    ref.write_bytes(ref.read_bytes()[:-1] + suffix)
    monkeypatch.setattr(pcm_module, 'verify_pcm_observation',
                        lambda *a, **k: pytest.fail('invalid hints reached PCM verification'))
    with pytest.raises(ValueError):
        pcm_module.score_pcm(*observations)


def test_pcm_cancelled_after_read_before_decoder(observations, monkeypatch):
    real = pcm_module.read_bound
    stopped = False
    def read(*args, **kwargs):
        nonlocal stopped
        result = real(*args, **kwargs)
        stopped = True
        return result
    monkeypatch.setattr(pcm_module, 'read_bound', read)
    monkeypatch.setattr(json, 'loads', lambda *a, **k: pytest.fail('cancelled input decoded'))
    with pytest.raises(InterruptedError):
        pcm_module.score_pcm(*observations, cancelled=lambda: stopped)


def test_pcm_valid_multilingual_metrics(observations):
    report = pcm_module.score_pcm(*observations)
    assert report['pcm_verification']['frames'] == 16000
    assert report['metrics']['wer']['result']['word_error_rate'] == .5
    assert report['inference'] == 'NOT_RUN'


@pytest.fixture
def convert(media, tmp_path):
    path = tmp_path / 'source.rttm'
    def run(raw, **overrides):
        path.write_bytes(raw)
        options = dict(expected_media_sha256=digest(media), expected_rttm_sha256=digest(path),
                       duration_ms=1000, recording_id='sample', role='reference',
                       origin='synthetic_control')
        options.update(overrides)
        return rttm_module.rttm_observation(media, path, **options)
    return run


ROW = 'SPEAKER sample 1 0.000 0.800 <NA> <NA> Мовець <NA> <NA>'.encode()


@pytest.mark.parametrize('raw', [b'\r', b'\r\r\n', b' \t\r\r\n', ROW + b'\r',
                                 ROW + b'\r\r\n', b' ' * 1025 + b'\n',
                                 b'\t' * 4098, b'\x00\n', b'\xc2\x85\n'])
def test_rttm_malformed_silence_or_rows_rejected(convert, raw):
    with pytest.raises(ValueError):
        convert(raw)


@pytest.mark.parametrize('ending', [b'', b'\n', b'\r\n'])
def test_rttm_valid_multilingual_rows(convert, ending):
    assert convert(ROW + ending)['speakers'] == [dict(speaker='Мовець', start_ms=0, end_ms=800)]


@pytest.mark.parametrize('raw', [b'', b'\n', b'\r\n', b' \t\r\n\n', b' ' * 1024 + b'\n'])
def test_rttm_valid_silence(convert, raw):
    assert convert(raw)['speakers'] == []


def test_rttm_cancelled_after_read_before_decode(convert, monkeypatch):
    real = rttm_module.read_bound
    stopped = False
    def read(*args, **kwargs):
        nonlocal stopped
        result = real(*args, **kwargs)
        stopped = True
        return result
    monkeypatch.setattr(rttm_module, 'read_bound', read)
    with pytest.raises(InterruptedError):
        convert(b'\xff', cancelled=lambda: stopped)


def test_rttm_overlapping_labels_retained(convert):
    second = 'SPEAKER sample 1 0.400 0.600 <NA> <NA> Other <NA> <NA>'.encode()
    assert convert(ROW + b'\r\n' + second)['speakers'] == [
        dict(speaker='Мовець', start_ms=0, end_ms=800),
        dict(speaker='Other', start_ms=400, end_ms=1000)]
