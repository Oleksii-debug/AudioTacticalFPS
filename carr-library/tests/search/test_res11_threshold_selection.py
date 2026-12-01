"""Diagnostic policy tests; controlled evaluator, not neural inference."""
import sys
from hashlib import sha256
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import calibrate_retrieval as c


def result(recall=1., mrr=1., fp=.5, precision=.5, language_recall=None):
    overall = dict(recall=recall, mrr=mrr, negative_false_positive_rate=fp, precision=precision)
    by_language = {l: dict(overall) for l in ('en', 'uk', 'sk')}
    if language_recall is not None:
        by_language['uk']['recall'] = language_recall
    return {'modes': {'semantic': {'overall': overall, 'by_language': by_language}}}


def test_select_uses_negative_rate_then_precision_then_lower_threshold():
    r = {c.BASELINE: result(), .3: result(fp=.25), .35: result(fp=.25, precision=.6),
         .4: result(fp=.25, precision=.6), .45: result(fp=.0, recall=.8)}
    assert c.select(r) == .35


def test_reject_language_regression_even_with_good_overall():
    assert c.select({c.BASELINE: result(), .35: result(fp=0, language_recall=.8)}) == c.BASELINE


def test_reject_mrr_regression():
    assert c.select({c.BASELINE: result(), .35: result(fp=0, mrr=.8)}) == c.BASELINE


def test_empty_baseline_cannot_qualify():
    with pytest.raises(ValueError):
        c.select({c.BASELINE: result(recall=0)})


def split():
    root = Path(__file__).parent / 'fixtures'
    return tuple((root / f'res11_threshold_{name}_uk_en_sk.json').read_bytes() for name in ('calibration', 'holdout'))


def test_real_fixtures_are_distinct():
    a, b = split()
    c.check_split(a, b)
    with pytest.raises(ValueError, match='overlap'):
        c.check_split(a, a)


def test_holdout_only_after_selection(monkeypatch):
    a, b = split()
    calls = []
    def fake(raw, model, k, *, minimum_similarity):
        calls.append((raw == b, minimum_similarity))
        r = result(fp=0 if minimum_similarity == .35 and raw == a else .5)
        r.update(model_identity='model', harness_sha256='harness', module_sha256={}, versions={},
                 fixture_sha256=sha256(raw).hexdigest(), k=k, semantic_status='EXECUTED',
                 runtime_profile={'minimum_similarity': minimum_similarity},
                 source_evidence={'semantic': {'status': 'PASS', 'verified_hits': 1}})
        return r
    monkeypatch.setattr(c, 'evaluate', fake)
    out = c.run(a, b, Path('unused'), 5)
    assert calls == [(False, t) for t in c.GRID] + [(True, c.BASELINE), (True, .35)]
    assert out['selected_threshold'] == .35
    assert out['production_change'] is False
    assert out['qualification'] == 'NOT_DECIDED'


@pytest.mark.parametrize('bad', ['identity', 'fixture', 'threshold', 'status', 'source'])
def test_inconsistent_measurement_refused(monkeypatch, bad):
    a, b = split()
    def fake(raw, model, k, *, minimum_similarity):
        r = result()
        r.update(model_identity='different' if bad == 'identity' and minimum_similarity != c.BASELINE else 'model',
                 harness_sha256='harness', module_sha256={}, versions={},
                 fixture_sha256='wrong' if bad == 'fixture' else sha256(raw).hexdigest(), k=k,
                 semantic_status='NOT_RUN' if bad == 'status' else 'EXECUTED',
                 runtime_profile={'minimum_similarity': 0 if bad == 'threshold' else minimum_similarity},
                 source_evidence={'semantic': {'status': 'PASS', 'verified_hits': 0 if bad == 'source' else 1}})
        return r
    monkeypatch.setattr(c, 'evaluate', fake)
    with pytest.raises(RuntimeError):
        c.run(a, b, Path('unused'), 5)
