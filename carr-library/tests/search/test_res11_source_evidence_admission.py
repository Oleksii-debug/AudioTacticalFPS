"""Fail closed on invalid source-verification receipts before tuning."""
import json
import sys
from hashlib import sha256
from pathlib import Path

import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import calibrate_retrieval as c
import diagnose_prominence as d


def fixture(prefix):
    return json.dumps({'schema': 'carr-retrieval-gold/1',
        'documents': [{'id': 'a', 'text': prefix+' archive'}, {'id': 'b', 'text': prefix+' plant'}],
        'queries': [{'language': 'en', 'text': prefix+' archive question', 'relevant': ['a']},
                    {'language': 'en', 'text': prefix+' unknown question', 'relevant': []}]}).encode()


def report(raw, k, similarity, prominence, status, hits, metrics):
    return dict(model_identity='model', harness_sha256='harness', module_sha256={}, versions={},
                fixture_sha256=sha256(raw).hexdigest(), k=k, semantic_status='EXECUTED',
                runtime_profile=dict(minimum_similarity=similarity, minimum_prominence=prominence),
                source_evidence={'semantic': {'status': status, 'verified_hits': hits}},
                modes={'semantic': {'overall': dict(metrics), 'by_language': {'en': dict(metrics)}}})


@pytest.mark.parametrize('runner', [c, d], ids=['threshold','prominence'])
@pytest.mark.parametrize('status,hits', [('PASS', True), ('PASS', 1.5), ('PASS', float('inf')),
    ('NOT_EXERCISED', -1), ('NOT_EXERCISED', False), ('NOT_EXERCISED', float('nan')),
    ('PASS', 201), ('NOT_EXERCISED', 0)], ids=['bool-positive','fraction','infinite','negative','bool-zero','nan','over-limit','zero-contradiction'])
def test_invalid_receipt_stops_before_selection(monkeypatch, runner, status, hits):
    calls=[]
    def fake(raw, model, k, *, minimum_similarity, minimum_prominence=None):
        calls.append(raw)
        return report(raw,k,minimum_similarity,minimum_prominence,status,hits,
                      dict(recall=1.,mrr=1.,precision=.2,negative_false_positive_rate=0.))
    monkeypatch.setattr(runner,'evaluate',fake)
    a,b=fixture('alpha'),fixture('beta')
    with pytest.raises(RuntimeError, match='[Ss]ource verification'):
        runner.run(a,b,Path('unused'),5)
    assert calls == [a]


@pytest.mark.parametrize('runner',[c,d],ids=['threshold','prominence'])
def test_zero_hits_with_zero_metrics_allowed_for_nonbaseline(monkeypatch,runner):
    def fake(raw,model,k,*,minimum_similarity,minimum_prominence=None):
        baseline=minimum_similarity==c.BASELINE and minimum_prominence in (None,0.)
        return report(raw,k,minimum_similarity,minimum_prominence,'PASS' if baseline else 'NOT_EXERCISED',1 if baseline else 0,
                      dict(recall=1. if baseline else 0.,mrr=1. if baseline else 0.,precision=.2 if baseline else 0.,negative_false_positive_rate=0.))
    monkeypatch.setattr(runner,'evaluate',fake)
    out=runner.run(fixture('alpha'),fixture('beta'),Path('unused'),5)
    assert out['qualification']=='NOT_DECIDED'
    assert out.get('selected_threshold',out.get('selected_prominence')) == (c.BASELINE if runner is c else 0.)
