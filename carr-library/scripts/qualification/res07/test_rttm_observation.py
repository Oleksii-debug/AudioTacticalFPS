import hashlib
import io
import json
import wave

import pytest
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
