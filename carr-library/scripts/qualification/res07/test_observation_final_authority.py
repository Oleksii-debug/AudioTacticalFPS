"""Final qualification authority, with deterministic edits between validated reads."""
from hashlib import sha256
import json
from pathlib import Path
import wave

import pytest
import score_observation as scoring
import supplied_json_observation as supplied
import rttm_observation as rttm


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def evidence(tmp_path):
    media = tmp_path / 'recording.wav'
    with wave.open(str(media), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(bytes(32000))
    ref, hyp = tmp_path / 'reference.json', tmp_path / 'hypothesis.json'
    native, labels = tmp_path / 'native.json', tmp_path / 'speakers.rttm'
    for role, path in [('reference', ref), ('hypothesis', hyp)]:
        path.write_text(json.dumps(dict(schema=scoring.SCHEMA, role=role, origin='synthetic_control',
            media_sha256=digest(media), duration_ms=1000, text='Привіт world',
            cues=[dict(id='cue', start_ms=100, end_ms=800)],
            speakers=[dict(speaker='A', start_ms=100, end_ms=800)])), encoding='utf-8')
    native.write_text(json.dumps(dict(duration=1, text='Привіт world', segments=[
        dict(start=.1, end=.5, text='Привіт'), dict(start=.5, end=.8, text='world')])), encoding='utf-8')
    labels.write_text('SPEAKER recording 1 0.100 0.700 <NA> <NA> A <NA> <NA>\n', encoding='utf-8')
    return dict(media=media, reference=ref, hypothesis=hyp, native=native, labels=labels)


def alter(path, mutation):
    data = path.read_bytes()
    if mutation == 'delete':
        path.unlink()
    elif mutation == 'append':
        path.write_bytes(data + b' ')
    elif mutation == 'same_size':
        path.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    else:
        other = path.with_suffix('.replacement')
        other.write_bytes(bytes([data[0] ^ 1]) + data[1:])
        other.replace(path)


@pytest.mark.parametrize('which', ['media', 'reference', 'hypothesis'])
@pytest.mark.parametrize('mutation', ['delete', 'append', 'same_size', 'replace'])
def test_score_changes_during_metric(evidence, monkeypatch, which, mutation):
    original = scoring.review_recognized_words
    def evaluate(*args, **kw):
        result = original(*args, **kw)
        alter(evidence[which], mutation)
        return result
    monkeypatch.setattr(scoring, 'review_recognized_words', evaluate)
    with pytest.raises((ValueError, FileNotFoundError)):
        scoring.score(evidence['media'], evidence['reference'], evidence['hypothesis'])


@pytest.mark.parametrize('which', ['media', 'native'])
@pytest.mark.parametrize('mutation', ['delete', 'append', 'same_size', 'replace'])
def test_supplied_changes_after_json_read(evidence, monkeypatch, which, mutation):
    original = supplied._read_json
    media, native = evidence['media'], evidence['native']
    hashes = dict(expected_media_sha256=digest(media), expected_output_sha256=digest(native))
    def read(*args, **kw):
        result = original(*args, **kw)
        alter(evidence[which], mutation)
        return result
    monkeypatch.setattr(supplied, '_read_json', read)
    with pytest.raises((ValueError, FileNotFoundError)):
        supplied.supplied_observation(media, native, **hashes)


@pytest.mark.parametrize('which', ['media', 'labels'])
@pytest.mark.parametrize('mutation', ['delete', 'append', 'same_size', 'replace'])
def test_rttm_changes_after_read(evidence, monkeypatch, which, mutation):
    original = rttm.read_bound
    media, labels = evidence['media'], evidence['labels']
    hashes = dict(expected_media_sha256=digest(media), expected_rttm_sha256=digest(labels))
    def read(path, *args, **kw):
        result = original(path, *args, **kw)
        if Path(path) == labels and kw.get('retain'):
            alter(evidence[which], mutation)
        return result
    monkeypatch.setattr(rttm, 'read_bound', read)
    with pytest.raises((ValueError, FileNotFoundError)):
        rttm.rttm_observation(media, labels, duration_ms=1000, recording_id='recording',
                              role='hypothesis', origin='observed_output', **hashes)


@pytest.mark.parametrize('text', ['Привіт', 'world Привіт', 'Привіт world!', 'привіт world', '', 'Привіт world extra'])
@pytest.mark.parametrize('mapping', [None, ['first', 'second']])
def test_global_text_must_match_segments(evidence, text, mapping):
    media, native = evidence['media'], evidence['native']
    row = json.loads(native.read_text(encoding='utf-8'))
    row['text'] = text
    native.write_text(json.dumps(row), encoding='utf-8')
    with pytest.raises(ValueError, match='text differs'):
        supplied.supplied_observation(media, native, cue_map=mapping,
            expected_media_sha256=digest(media), expected_output_sha256=digest(native))


@pytest.mark.parametrize('text', ['Привіт world', '  Привіт\nworld\t', 'Привіт\u00a0world'])
def test_whitespace_normalization_only(evidence, text):
    media, native = evidence['media'], evidence['native']
    row = json.loads(native.read_text(encoding='utf-8'))
    row['text'] = text
    native.write_text(json.dumps(row), encoding='utf-8')
    result = supplied.supplied_observation(media, native,
        expected_media_sha256=digest(media), expected_output_sha256=digest(native))
    assert result['text'] == text
