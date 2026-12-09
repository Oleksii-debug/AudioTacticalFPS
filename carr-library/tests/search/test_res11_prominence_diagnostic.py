"""Controlled scores and evaluator; no neural inference claim."""
import sys
from hashlib import sha256
from pathlib import Path
import pytest
from carr_library.search.semantic_prominence import passes_prominence, validate_prominence

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import diagnose_prominence as d


@pytest.mark.parametrize('bad', [True, -0.01, 2.01, float('nan'), float('inf'), '0.1'], ids=['bool','negative','large','nan','inf','str'])
def test_invalid_prominence(bad):
    with pytest.raises(ValueError):
        validate_prominence(bad)


@pytest.mark.parametrize('scores,minimum,expected', [
    ([.8,.7,.7,.6], None, True), ([.8,.7,.7,.6], 0, True),
    ([.8,.7,.7,.6], .15, False), ([.8,.2,.1,.0], .25, True),
    ([.3,.3,.3,.3], .05, False), ([.3,.3,.3], .5, True),
    ([], .5, True), ([.5,.25,.25,0], .25, True),
    ([.5,.4,.3,-.6], .25, False),
])
def test_score_gate(scores, minimum, expected):
    assert passes_prominence(scores, minimum) is expected
    assert passes_prominence(reversed(scores), minimum) is expected


def test_nonfinite_score_rejected():
    with pytest.raises(ValueError):
        passes_prominence([.5,.3,.2,float('nan')], .1)


def test_select_uses_calibration_only(monkeypatch):
    root = Path(__file__).parent / 'fixtures'
    a,b = [(root / f'res11_threshold_{name}_uk_en_sk.json').read_bytes() for name in ('calibration','holdout')]
    calls=[]
    def fake(raw, model, k, *, minimum_similarity, minimum_prominence):
        calls.append((raw==b, minimum_prominence))
        m=dict(recall=1., mrr=1., precision=.6, negative_false_positive_rate=0. if minimum_prominence==.15 and raw==a else .5)
        return dict(model_identity='model',harness_sha256='harness',module_sha256={},versions={},fixture_sha256=sha256(raw).hexdigest(),k=k,semantic_status='EXECUTED',runtime_profile=dict(minimum_similarity=minimum_similarity,minimum_prominence=minimum_prominence),source_evidence={'semantic':{'status':'PASS','verified_hits':1}},modes={'semantic':{'overall':m,'by_language':{'en':m,'uk':m,'sk':m}}})
    monkeypatch.setattr(d,'evaluate',fake)
    out=d.run(a,b,Path('unused'),5)
    assert calls==[(False,p) for p in d.GRID]+[(True,0.),(True,.15)]
    assert out['selected_prominence']==.15
    assert out['comparison_independence']=='PREVIOUSLY_OBSERVED'
    assert out['production_change'] is False
    assert out['qualification']=='NOT_DECIDED'


def test_real_rank_controlled_vectors():
    import math
    from types import SimpleNamespace
    from carr_library import semantic
    token = SimpleNamespace(ids=[1], attention_mask=[1], overflowing=[])
    tokenizer = SimpleNamespace(truncation=None, padding=None, encode=lambda *a, **k: token)
    obj = object.__new__(semantic.OfflineSemanticRanker)
    obj.tokenizer = tokenizer
    obj.minimum_similarity = .25
    def vector(score):
        return (score, math.sqrt(1-score*score), *([0.] * 382))
    values = [1., .8, .7, .7, .6]
    obj.engine = SimpleNamespace(model=SimpleNamespace(tokenizer=tokenizer),
                                 embed=lambda texts, batch_size: [vector(v) for v in values])
    candidates = tuple((str(i), 'text') for i in range(4))
    assert obj.rank('query', candidates) == ['0','1','2','3']
    obj.minimum_prominence = 0.
    assert obj.rank('query', candidates) == ['0','1','2','3']
    obj.minimum_prominence = .15
    assert obj.rank('query', candidates) == []
    values[:] = [1., .8, .2, .1, 0.]
    assert obj.rank('query', candidates) == ['0']


def test_fresh_identity_rejected_before_evaluation(monkeypatch):
    root = Path(__file__).parent / 'fixtures'
    a,b = [(root / f'res11_threshold_{name}_uk_en_sk.json').read_bytes() for name in ('calibration','holdout')]
    monkeypatch.setattr(d, 'evaluate', lambda *args, **kwargs: pytest.fail('must not evaluate'))
    with pytest.raises(ValueError, match='fixture identity'):
        d.run(a,b,Path('unused'),5,fresh=b)


@pytest.mark.parametrize('selected', [.25,.15])
def test_frozen_fresh_evaluation_never_reselects(monkeypatch, selected):
    root = Path(__file__).parent / 'fixtures'
    a,b = [(root / f'res11_threshold_{name}_uk_en_sk.json').read_bytes() for name in ('calibration','holdout')]
    fresh = (root / 'res11_prominence_fresh_uk_en_sk.json').read_bytes()
    calls=[]
    def fake(raw, model, k, *, minimum_similarity, minimum_prominence):
        calls.append((raw, minimum_prominence))
        # The fresh corpus prefers a different threshold; it cannot reselect.
        fp=0. if (raw==a and minimum_prominence==selected) or (raw==fresh and minimum_prominence==0.) else .5
        m=dict(recall=1.,mrr=1.,precision=.6,negative_false_positive_rate=fp)
        return dict(model_identity='model',harness_sha256='harness',module_sha256={},versions={},fixture_sha256=sha256(raw).hexdigest(),k=k,semantic_status='EXECUTED',runtime_profile=dict(minimum_similarity=minimum_similarity,minimum_prominence=minimum_prominence),source_evidence={'semantic':{'status':'PASS','verified_hits':1}},modes={'semantic':{'overall':m,'by_language':{'en':m,'uk':m,'sk':m}}})
    monkeypatch.setattr(d,'evaluate',fake)
    if selected != d.FROZEN_PROMINENCE:
        with pytest.raises(RuntimeError, match='frozen prominence'):
            d.run(a,b,Path('unused'),5,fresh=fresh)
        assert calls==[(a,p) for p in d.GRID]
    else:
        out=d.run(a,b,Path('unused'),5,fresh=fresh)
        assert calls==[(a,p) for p in d.GRID]+[(b,0.),(b,.25),(fresh,0.),(fresh,.25)]
        assert out['fresh']['selection_scope']=='NOT_USED_FOR_SELECTION'
        assert out['fresh']['negative_false_positive_rate_change']==.5
        assert out['selected_prominence']==.25 and out['production_change'] is False
