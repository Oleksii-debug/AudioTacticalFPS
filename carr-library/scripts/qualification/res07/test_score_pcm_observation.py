import hashlib
import json
import wave
import pytest
import score_pcm_observation as combined
from score_observation import score, SCHEMA


@pytest.fixture
def inputs(tmp_path):
    media = tmp_path / 'голос.wav'
    with wave.open(str(media), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(bytes(32000))
    base = dict(schema=SCHEMA, origin='synthetic_control', duration_ms=1000,
                media_sha256=hashlib.sha256(media.read_bytes()).hexdigest(),
                text='Привіт world', cues=None, speakers=None)
    ref = dict(base, role='reference')
    hyp = dict(base, role='hypothesis', text='Привіт hello')
    paths = (media, tmp_path / 'ref.json', tmp_path / 'hyp.json')
    def save():
        for path, obj in zip(paths[1:], (ref, hyp)):
            path.write_text(json.dumps(obj), encoding='utf-8')
    save()
    return paths, ref, hyp, save


def test_bound_metrics(inputs):
    paths, *_ = inputs
    result = combined.score_pcm(*paths)
    assert result.pop('pcm_verification')['frames'] == 16000
    assert result == score(*paths)
    assert result['metrics']['wer']['result']['word_error_rate'] == .5
    assert result['acceptance'] == 'NOT_CERTIFIED'
    assert result['inference'] == 'NOT_RUN'


@pytest.mark.parametrize('duration', [1, 999, 1001, 3500])
def test_false_duration_rejected_before_metrics(inputs, monkeypatch, duration):
    paths, ref, hyp, save = inputs
    ref['duration_ms'] = hyp['duration_ms'] = duration
    save()
    assert score(*paths)['duration_ms'] == duration
    def forbidden(*args, **kwargs):
        pytest.fail('Scoring called for unverified media')
    monkeypatch.setattr(combined, 'score', forbidden)
    with pytest.raises(ValueError, match='duration'):
        combined.score_pcm(*paths)


@pytest.mark.parametrize('alteration', ['reference', 'media', 'duration'])
def test_change_between_passes(inputs, monkeypatch, alteration):
    paths, ref, hyp, save = inputs
    real = combined.verify_pcm_observation
    def changed(*args, **kwargs):
        result = real(*args, **kwargs)
        if alteration == 'reference':
            ref['text'] = 'another reference'
        elif alteration == 'media':
            paths[0].write_bytes(paths[0].read_bytes()[:-2] + b'xx')
            ref['media_sha256'] = hyp['media_sha256'] = hashlib.sha256(paths[0].read_bytes()).hexdigest()
        else:
            ref['duration_ms'] = hyp['duration_ms'] = 999
        save()
        return result
    monkeypatch.setattr(combined, 'verify_pcm_observation', changed)
    with pytest.raises(ValueError, match='changed between'):
        combined.score_pcm(*paths)


def test_cancelled_between_passes(inputs, monkeypatch):
    paths, *_ = inputs
    real = combined.verify_pcm_observation
    cancelled = False
    def verify(*args, **kwargs):
        nonlocal cancelled
        result = real(*args, **kwargs)
        cancelled = True
        return result
    monkeypatch.setattr(combined, 'verify_pcm_observation', verify)
    with pytest.raises(InterruptedError):
        combined.score_pcm(*paths, cancelled=lambda: cancelled)


def test_cancelled_after_scoring(inputs, monkeypatch):
    paths, *_ = inputs
    cancelled = False
    def run(*args, **kwargs):
        nonlocal cancelled
        result = score(*args, **kwargs)
        cancelled = True
        return result
    monkeypatch.setattr(combined, 'score', run)
    with pytest.raises(InterruptedError):
        combined.score_pcm(*paths, cancelled=lambda: cancelled)


def test_strict_annotation_retained(inputs):
    paths, *_ = inputs
    paths[1].write_text(paths[1].read_text()[:-1] + ',"role":"reference"}', encoding='utf-8')
    with pytest.raises(ValueError, match='Duplicate'):
        combined.score_pcm(*paths)


def test_not_pcm_rejected(inputs):
    paths, ref, hyp, save = inputs
    paths[0].write_bytes(b'not PCM WAV')
    ref['media_sha256'] = hyp['media_sha256'] = hashlib.sha256(paths[0].read_bytes()).hexdigest()
    save()
    with pytest.raises(ValueError, match='RIFF'):
        combined.score_pcm(*paths)


def test_silence_and_missing_metrics(inputs):
    paths, ref, hyp, save = inputs
    ref['text'] = ''
    hyp['text'] = 'hallucination'
    save()
    metrics = combined.score_pcm(*paths)['metrics']
    assert metrics['wer']['result']['word_error_rate'] is None
    assert metrics['wer']['result']['insertions'] == 1
    assert metrics['der']['status'] == metrics['cue_timing']['status'] == 'NOT_RUN'


@pytest.mark.parametrize('new_text', ['Привіт world', '', 'other output'])
def test_hypothesis_change_during_pcm_verification(inputs, monkeypatch, new_text):
    paths, ref, hyp, save = inputs
    real = combined.verify_pcm_observation
    def changed(*args, **kwargs):
        result = real(*args, **kwargs)
        hyp['text'] = new_text
        save()
        return result
    monkeypatch.setattr(combined, 'verify_pcm_observation', changed)
    with pytest.raises(ValueError, match='changed between'):
        combined.score_pcm(*paths)


@pytest.mark.parametrize('boundary', ['verify_pcm_observation', 'score'])
@pytest.mark.parametrize('index', range(3))
def test_identical_replacement(inputs, monkeypatch, boundary, index):
    paths, *_ = inputs
    original = getattr(combined, boundary)
    def replace(*args, **kwargs):
        result = original(*args, **kwargs)
        path = paths[index]
        other = path.with_suffix('.replacement')
        other.write_bytes(path.read_bytes())
        other.replace(path)
        return result
    monkeypatch.setattr(combined, boundary, replace)
    with pytest.raises(ValueError, match='changed'):
        combined.score_pcm(*paths)


@pytest.mark.parametrize('index', range(3))
def test_edit_after_score(inputs, monkeypatch, index):
    paths, *_ = inputs
    original = combined.score
    def replace(*args, **kwargs):
        result = original(*args, **kwargs)
        path = paths[index]
        path.write_bytes(path.read_bytes() + b'x')
        return result
    monkeypatch.setattr(combined, 'score', replace)
    with pytest.raises(ValueError, match='changed'):
        combined.score_pcm(*paths)
