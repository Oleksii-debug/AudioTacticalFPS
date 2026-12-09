import hashlib
import json
import wave
import pytest
from fixture_text_reference import fixture_reference
from score_pcm_observation import score_pcm


@pytest.fixture
def fixture(tmp_path):
    media = tmp_path / 'зразок.wav'
    with wave.open(str(media), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(bytes(32000))
    row = dict(file=media.name, sha256=hashlib.sha256(media.read_bytes()).hexdigest(),
               source_sample_count=16000, sample_rate=16000,
               utterances=[dict(start_sample=8000, end_sample=12000, text='world'),
                           dict(start_sample=1000, end_sample=5000, text='Привіт')])
    doc = dict(schema='res07-synthetic-corpus-v1', fixtures=[row])
    manifest = tmp_path / 'manifest.json'
    def save():
        manifest.write_text(json.dumps(doc), encoding='utf-8')
    save()
    return manifest, media, row, doc, save


def test_text_order_and_scoring(fixture, tmp_path):
    manifest, media, *_ = fixture
    ref = fixture_reference(manifest, media)
    assert ref['text'] == 'Привіт world'
    assert ref['origin'] == 'synthetic_control'
    assert ref['cues'] is ref['speakers'] is None
    a, b = tmp_path / 'a.json', tmp_path / 'b.json'
    a.write_text(json.dumps(ref), encoding='utf-8')
    b.write_text(json.dumps(dict(ref, role='hypothesis', text='Привіт hello')), encoding='utf-8')
    assert score_pcm(media, a, b)['metrics']['wer']['result']['word_error_rate'] == .5


def test_overlap_is_not_ordered_text(fixture):
    manifest, media, row, _, save = fixture
    row['utterances'][0]['start_sample'] = 3000
    save()
    result = fixture_reference(manifest, media)
    assert result['text'] is result['cues'] is result['speakers'] is None


def test_silence_is_explicit_empty_text(fixture):
    manifest, media, row, _, save = fixture
    row['utterances'] = []
    save()
    assert fixture_reference(manifest, media)['text'] == ''


@pytest.mark.parametrize('field,value', [('source_sample_count', 16001), ('sample_rate', 15999),
    ('source_sample_count', True), ('sha256', '0'*64), ('derived_from', 'other.wav'),
    ('utterances', None), ('utterances', [{'start_sample': 10, 'end_sample': 16001, 'text': 'x'}]),
    ('utterances', [{'start_sample': 10, 'end_sample': 11, 'text': ' '}])])
def test_invalid_manifest(fixture, field, value):
    manifest, media, row, _, save = fixture
    row[field] = value
    save()
    with pytest.raises(ValueError):
        fixture_reference(manifest, media)


def test_duplicate_fixture(fixture):
    manifest, media, row, doc, save = fixture
    doc['fixtures'].append(dict(row))
    save()
    with pytest.raises(ValueError, match='exactly one'):
        fixture_reference(manifest, media)


def test_duplicate_json_key(fixture):
    manifest, media, *_ = fixture
    manifest.write_text(manifest.read_text()[:-1] + ',"fixtures":[]}', encoding='utf-8')
    with pytest.raises(ValueError, match='Duplicate'):
        fixture_reference(manifest, media)


def test_cancelled(fixture):
    manifest, media, *_ = fixture
    with pytest.raises(InterruptedError):
        fixture_reference(manifest, media, cancelled=lambda: True)


@pytest.mark.parametrize('which', ['manifest', 'media'])
@pytest.mark.parametrize('mutation', ['delete', 'append', 'same_size', 'replace'])
def test_source_changes_after_pcm_validation(fixture, monkeypatch, which, mutation):
    import fixture_text_reference as subject
    manifest, media, *_ = fixture
    path = manifest if which == 'manifest' else media
    original = subject.verify_pcm_observation

    def verify(*args, **kwargs):
        result = original(*args, **kwargs)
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
        return result

    monkeypatch.setattr(subject, 'verify_pcm_observation', verify)
    with pytest.raises((ValueError, FileNotFoundError)):
        fixture_reference(manifest, media)


@pytest.mark.parametrize('depth', [32, 10000])
def test_reject_excessive_manifest_nesting(fixture, depth):
    manifest, media, *_ = fixture
    manifest.write_text(manifest.read_text()[:-1] + ',"metadata":' + '['*depth + '0' + ']'*depth + '}', encoding='utf-8')
    with pytest.raises(ValueError, match='nested too deeply'):
        fixture_reference(manifest, media)


def test_accept_boundary_and_quoted_brackets(fixture):
    manifest, media, row, doc, save = fixture
    row['utterances'][0]['text'] = '[{' * 40 + '"\\' + '}]' * 40
    save()
    manifest.write_text(manifest.read_text()[:-1] + ',"metadata":' + '['*31 + '0' + ']'*31 + '}', encoding='utf-8')
    assert fixture_reference(manifest, media)['text'] == 'Привіт ' + row['utterances'][0]['text']


def test_cancelled_before_pcm_after_json_decode(fixture, monkeypatch):
    import fixture_text_reference as subject
    manifest, media, *_ = fixture
    stopped = False
    loads = subject.json.loads

    def load(*a, **kw):
        nonlocal stopped
        result = loads(*a, **kw)
        stopped = True
        return result

    def no_pcm(*a, **kw):
        pytest.fail('PCM validation was entered after cancellation')

    monkeypatch.setattr(subject.json, 'loads', load)
    monkeypatch.setattr(subject, 'verify_pcm_observation', no_pcm)
    with pytest.raises(InterruptedError):
        fixture_reference(manifest, media, cancelled=lambda: stopped)


def test_cancelled_during_row_selection(fixture, monkeypatch):
    import fixture_text_reference as subject
    manifest, media, row, doc, save = fixture
    doc['fixtures'][:0] = [dict(file=f'other-{i}.wav') for i in range(10)]
    save()
    stopped = False
    polls = 0
    original = subject.check

    def check(cancelled):
        nonlocal stopped, polls
        polls += 1
        if polls == 3:
            stopped = True
        original(cancelled)

    def no_pcm(*a, **kw):
        pytest.fail('PCM validation was entered before row-selection cancellation')

    monkeypatch.setattr(subject, 'check', check)
    monkeypatch.setattr(subject, 'verify_pcm_observation', no_pcm)
    with pytest.raises(InterruptedError):
        fixture_reference(manifest, media, cancelled=lambda: stopped)
    assert polls == 3
