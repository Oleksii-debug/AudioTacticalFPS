import hashlib
import json
from pathlib import Path

import pytest
from supplied_json_observation import supplied_observation
from score_pcm_observation import score_pcm
from fixture_text_reference import fixture_reference


@pytest.fixture
def inputs(tmp_path):
    media = tmp_path / 'input.wav'
    media.write_bytes(b'controlled media bytes')
    output = tmp_path / 'output.json'
    meta = dict(duration=2.0, text='Привіт world', segments=[
        dict(start=0.1, end=0.8, text='Привіт', speaker='unverified'),
        dict(start=0.9, end=1.5555, text='world')])
    return media, output, meta


def invoke(inputs, mapping=None, **options):
    media, output, meta = inputs
    output.write_text(json.dumps(meta, ensure_ascii=True), encoding='utf-8')
    hashes = dict(expected_media_sha256=hashlib.sha256(media.read_bytes()).hexdigest(),
                  expected_output_sha256=hashlib.sha256(output.read_bytes()).hexdigest())
    hashes.update(options)
    return supplied_observation(media, output, cue_map=mapping, **hashes)


def test_text_only(inputs):
    row = invoke(inputs)
    assert row['text'] == 'Привіт world' and row['duration_ms'] == 2000
    assert row['cues'] is None and row['speakers'] is None


def test_explicit_cues(inputs):
    assert invoke(inputs, ['ref-2', 'unmatched-1'])['cues'] == [
        dict(id='ref-2', start_ms=100, end_ms=800),
        dict(id='unmatched-1', start_ms=900, end_ms=1556)]


@pytest.mark.parametrize('mapping', [[], ['a'], ['a', 'a'], ['a', ''], ['a', '\n'], {'0': 'a'}])
def test_reject_mapping(inputs, mapping):
    with pytest.raises(ValueError):
        invoke(inputs, mapping)


@pytest.mark.parametrize('key', ['expected_media_sha256', 'expected_output_sha256'])
def test_digest_mismatch(inputs, key):
    with pytest.raises(ValueError):
        invoke(inputs, **{key: '0' * 64})


@pytest.mark.parametrize('start,end', [(-1, .5), (.7, .7), (.8, .7), (.9, 2.001),
                                      (True, 1.5), (.9001, .9002), (.05, .7)])
def test_reject_bad_timing(inputs, start, end):
    inputs[2]['segments'][1].update(start=start, end=end)
    with pytest.raises(ValueError):
        invoke(inputs)


@pytest.mark.parametrize('duration', [0, -1, True, float('nan'), float('inf')])
def test_bad_duration(inputs, duration):
    inputs[2]['duration'] = duration
    with pytest.raises(ValueError):
        invoke(inputs)


def test_duplicate_key(inputs):
    media, output, _ = inputs
    raw = b'{"duration":2,"duration":1,"text":"","segments":[]}'
    output.write_bytes(raw)
    with pytest.raises(ValueError, match='Duplicate'):
        supplied_observation(media, output,
            expected_media_sha256=hashlib.sha256(media.read_bytes()).hexdigest(),
            expected_output_sha256=hashlib.sha256(raw).hexdigest())


def test_silence(inputs):
    inputs[2].update(text='', segments=[])
    row = invoke(inputs, [])
    assert row['text'] == '' and row['cues'] == [] and row['speakers'] is None


def test_cancellation(inputs):
    with pytest.raises(InterruptedError):
        invoke(inputs, cancelled=lambda: True)


def test_composed_pcm_scoring(tmp_path):
    import wave
    media = tmp_path / 'silence.wav'
    with wave.open(str(media), 'wb') as out:
        out.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        out.writeframes(bytes(32000))
    manifest = tmp_path / 'manifest.json'
    sha = hashlib.sha256(media.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(dict(schema='res07-synthetic-corpus-v1', fixtures=[
        dict(file=media.name, source_sample_count=16000, sample_rate=16000, sha256=sha, utterances=[])])))
    reference = tmp_path / 'reference.json'
    reference.write_text(json.dumps(fixture_reference(manifest, media)))
    meta = dict(duration=1, text='extra words', segments=[dict(start=.1, end=.5, text='extra words')])
    hyp = tmp_path / 'hyp.json'
    hyp.write_text(json.dumps(invoke((media, tmp_path / 'native.json', meta))))
    result = score_pcm(media, reference, hyp)
    assert result['metrics']['wer']['result']['insertions'] == 2
    assert result['metrics']['cue_timing']['status'] == result['metrics']['der']['status'] == 'NOT_RUN'
    assert result['inference'] == 'NOT_RUN'


def test_aligned_timing_scoring(inputs, tmp_path):
    from score_observation import score
    media, _, _ = inputs
    hypothesis = invoke(inputs, ['a', 'extra'])
    reference = dict(hypothesis, role='reference', origin='synthetic_control', cues=[
        dict(id='a', start_ms=120, end_ms=780), dict(id='missing', start_ms=950, end_ms=1400)])
    a, b = tmp_path / 'ref.json', tmp_path / 'hyp.json'
    a.write_text(json.dumps(reference))
    b.write_text(json.dumps(hypothesis))
    metrics = score(media, a, b)['metrics']
    timing = metrics['cue_timing']['result']
    assert timing['mean_absolute_boundary_error_ms'] == 20
    assert timing['missing_ids'] == ['missing'] and timing['extra_ids'] == ['extra']
    assert metrics['der']['status'] == 'NOT_RUN'


def test_bad_unicode(inputs):
    inputs[2]['segments'][0]['text'] = '\ud800'
    with pytest.raises(UnicodeError):
        invoke(inputs)


@pytest.mark.parametrize('bad', ['\x00', '\x0b', '\x0c', '\x1c', '\x7f', '\x80', '\x85', '\x9f'])
def test_supplied_text_and_segments_cannot_collude_on_controls(inputs, bad):
    meta = inputs[2]
    meta['segments'][0]['text'] += bad
    meta['text'] = 'Привіт' + bad + ' world'
    with pytest.raises(ValueError, match='Unexpected control'):
        invoke(inputs)


@pytest.mark.parametrize('bad', ['\x0b', '\x0c', '\x1c', '\x85'])
@pytest.mark.parametrize('field', ['transcript', 'segment'])
def test_supplied_rejects_controls_hidden_by_whitespace_normalization(inputs, bad, field):
    meta = inputs[2]
    if field == 'transcript':
        meta['text'] = meta['text'].replace(' ', bad)
    else:
        meta['segments'][0]['text'] += bad
    with pytest.raises(ValueError, match='Unexpected control'):
        invoke(inputs)


def test_supplied_preserves_multilingual_text_and_allowed_whitespace(inputs):
    meta = inputs[2]
    meta['segments'][0]['text'] = '  Привіт\t'
    meta['segments'][1]['text'] = '\r\nworld! café 😀 '
    meta['text'] = 'Привіт\r\nworld! café 😀'
    assert invoke(inputs)['text'] == meta['text']


def test_supplied_preserves_blank_segment_policy(inputs):
    meta = inputs[2]
    meta['segments'].insert(1, dict(start=.8, end=.9, text=' \t'))
    assert invoke(inputs)['text'] == 'Привіт world'
