import hashlib
import json
from pathlib import Path
import sys
from unittest import mock
import wave
import pytest
# Keep sibling script admission local to these fixture imports.
with mock.patch.object(sys, 'path', [str(Path(__file__).resolve().parent), *sys.path]):
    import score_observation as scoring
    from score_observation import score, SCHEMA


@pytest.fixture
def case(tmp_path):
    media = tmp_path / 'sample.wav'
    with wave.open(str(media), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\0\0' * 16000)
    def speaker(label, start, end):
        return dict(speaker=label, start_ms=start, end_ms=end)
    base = dict(schema=SCHEMA, origin='synthetic_control',
                media_sha256=hashlib.sha256(media.read_bytes()).hexdigest(),
                duration_ms=1000, text='Привіт world',
                cues=[dict(id='a', start_ms=100, end_ms=400)],
                speakers=[speaker('A', 100, 500), speaker('B', 300, 500)])
    ref = dict(base, role='reference')
    hyp = dict(base, role='hypothesis', text='Привіт hello',
               cues=[dict(id='a', start_ms=120, end_ms=390)],
               speakers=[speaker('x', 100, 500)])
    paths = (media, tmp_path/'ref.json', tmp_path/'hyp.json')
    def save():
        for path, obj in zip(paths[1:], (ref, hyp)):
            path.write_text(json.dumps(obj), encoding='utf-8')
    save()
    return paths, ref, hyp, save


def test_independent_metrics(case):
    paths, *_ = case
    result = score(*paths)
    m = result['metrics']
    assert m['wer']['result']['word_error_rate'] == .5
    assert m['cue_timing']['result']['mean_absolute_boundary_error_ms'] == 15
    assert m['der']['result']['der'] == pytest.approx(1/3)
    assert m['der']['result']['missed_speaker_ms'] == 200
    assert result['inference'] == 'NOT_RUN' and result['acceptance'] == 'NOT_CERTIFIED'
    assert result['reference_sha256'] == hashlib.sha256(paths[1].read_bytes()).hexdigest()
    assert result['hypothesis_sha256'] == hashlib.sha256(paths[2].read_bytes()).hexdigest()


def test_empty_and_absent_are_distinct(case):
    paths, ref, hyp, save = case
    ref.update(text='', cues=None, speakers=[])
    hyp.update(text='hello', cues=None, speakers=[])
    save()
    m = score(*paths)['metrics']
    assert m['wer']['result']['word_error_rate'] is None
    assert m['wer']['result']['insertions'] == 1
    assert m['cue_timing']['status'] == 'NOT_RUN'
    assert m['der']['status'] == 'MEASURED' and m['der']['result']['der'] is None


@pytest.mark.parametrize('key,value', [('media_sha256','0'*64), ('duration_ms',True),
    ('duration_ms',999), ('role','reference'), ('origin','independent_review'),
    ('text',42), ('cues',{}), ('speakers',None), ('schema','wrong'), ('extra',1)])
def test_reject_mismatches(case, key, value):
    paths, ref, hyp, save = case
    hyp[key] = value
    save()
    with pytest.raises(ValueError):
        score(*paths)


@pytest.mark.parametrize('extra', ['"role":"hypothesis"', '"unused":NaN', '"unused":1e999'])
def test_strict_json(case, extra):
    paths, *_ = case
    p = paths[2]
    p.write_text(p.read_text()[:-1]+','+extra+'}', encoding='utf-8')
    with pytest.raises(ValueError):
        score(*paths)


def test_media_changed(case):
    paths, *_ = case
    paths[0].write_bytes(paths[0].read_bytes()+b'x')
    with pytest.raises(ValueError, match='media bytes'):
        score(*paths)


def test_cancelled(case):
    paths, *_ = case
    with pytest.raises(InterruptedError):
        score(*paths, cancelled=lambda: True)


def test_surrogate_rejected(case):
    paths, _, hyp, save = case
    hyp['speakers'][0]['speaker'] = '\ud800'
    save()
    with pytest.raises(UnicodeError):
        score(*paths)


def test_symlink_rejected(case, tmp_path):
    paths, *_ = case
    link = tmp_path/'link.json'
    link.symlink_to(paths[2])
    with pytest.raises(ValueError):
        score(paths[0], paths[1], link)


def test_cer_opt_in_preserves_existing_metrics_and_identity(case):
    paths, ref, hyp, save = case
    hyp['text'] = 'Привіт word'
    save()
    baseline = score(*paths, speaker_diagnostics=True)
    assert 'cer' not in baseline['metrics']
    result = score(*paths, speaker_diagnostics=True, include_cer=True)
    cer = result['metrics'].pop('cer')
    assert cer['status'] == 'MEASURED'
    assert cer['result']['character_error_rate'] == pytest.approx(1/11)
    assert cer['result']['deletions'] == 1
    assert result['metrics']['wer']['result']['word_error_rate'] == .5
    assert result == baseline


@pytest.mark.parametrize('reference,hypothesis,expected_status,insertions', [
    ('', 'hello', 'MEASURED', 5), ('', '', 'MEASURED', 0),
    (None, None, 'NOT_RUN', None),
])
def test_cer_silence_and_missing(case, reference, hypothesis, expected_status, insertions):
    paths, ref, hyp, save = case
    ref['text'], hyp['text'] = reference, hypothesis
    save()
    cer = score(*paths, include_cer=True)['metrics']['cer']
    assert cer['status'] == expected_status
    if expected_status == 'MEASURED':
        assert cer['result']['character_error_rate'] is None
        assert cer['result']['insertions'] == insertions
    else:
        assert 'result' not in cer


def test_cer_opt_in_keeps_existing_word_only_length_contract(case):
    paths, ref, hyp, save = case
    ref['text'] = hyp['text'] = 'a' * 2001
    save()
    assert score(*paths)['metrics']['wer']['result']['word_error_rate'] == 0
    with pytest.raises(ValueError, match='2,000 characters'):
        score(*paths, include_cer=True)


def test_cer_rechecks_bound_annotations(case, monkeypatch):
    import score_observation as scoring
    paths, ref, hyp, save = case
    original = scoring.review_recognized_characters
    def mutate(*args, **kwargs):
        result = original(*args, **kwargs)
        hyp['text'] = 'changed after CER'
        save()
        return result
    monkeypatch.setattr(scoring, 'review_recognized_characters', mutate)
    with pytest.raises(ValueError, match='changed during qualification'):
        score(*paths, include_cer=True)


def test_cer_cli(case, monkeypatch, capsys):
    import score_observation as scoring
    paths, ref, hyp, save = case
    hyp['text'] = 'Привіт word'
    save()
    monkeypatch.setattr('sys.argv', ['score_observation.py', *map(str, paths), '--cer'])
    scoring.main()
    result = json.loads(capsys.readouterr().out)
    assert result['metrics']['cer']['result']['character_errors'] == 1
    assert result['inference'] == 'NOT_RUN'


@pytest.mark.parametrize('which', range(3))
@pytest.mark.parametrize('stage', ['before_digest', 'after_digest'])
def test_score_rejects_identical_input_replacement(case, monkeypatch, which, stage):
    import os
    paths, *_ = case
    original = scoring.require_bound_digests
    path = paths[which]

    def replace_input():
        old = path.with_suffix('.original')
        info = path.stat()
        path.rename(old)
        path.write_bytes(old.read_bytes())
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
        assert path.read_bytes() == old.read_bytes()

    def settle(records, cancelled):
        if stage == 'before_digest':
            replace_input()
        original(records, cancelled)
        if stage == 'after_digest':
            replace_input()

    monkeypatch.setattr(scoring, 'require_bound_digests', settle)
    with pytest.raises(ValueError, match='changed during qualification'):
        score(*paths)


@pytest.mark.parametrize('which', range(3))
def test_score_rejects_late_changed_input(case, monkeypatch, which):
    paths, *_ = case
    original = scoring.require_bound_digests

    def settle(records, cancelled):
        original(records, cancelled)
        paths[which].write_bytes(paths[which].read_bytes() + b' ')

    monkeypatch.setattr(scoring, 'require_bound_digests', settle)
    with pytest.raises(ValueError, match='changed during qualification'):
        score(*paths)


def test_score_cancels_after_digest_settlement(case, monkeypatch):
    paths, *_ = case
    original = scoring.require_bound_digests
    stopped = False

    def settle(records, cancelled):
        nonlocal stopped
        original(records, cancelled)
        stopped = True

    monkeypatch.setattr(scoring, 'require_bound_digests', settle)
    with pytest.raises(InterruptedError, match='cancelled'):
        score(*paths, cancelled=lambda: stopped)
