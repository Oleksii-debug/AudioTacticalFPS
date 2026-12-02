"""Controlled vectors and complete synthetic receipts; not native inference."""
from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

import pytest
from carr_library import semantic

# The source scripts are not installed with the application.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import diagnose_scope_centering as diagnostic
from evaluate_retrieval import evaluate, load_gold, score, aggregate, source_summary


@pytest.mark.parametrize('bad', [True, False, None, '0.5', -.01, 1.01, float('nan'), float('inf'), -float('inf')])
def test_invalid_weights_fail_closed(bad):
    with pytest.raises(ValueError):
        semantic._validate_scope_centering(bad)


@pytest.mark.parametrize('weight', [0., .25, .5, .75, 1.])
def test_interpolation_is_bounded_and_removes_shared_component(weight):
    # All documents have the same generic component. The query's secondary
    # component determines contrast instead of that common component.
    q = (.8,.6,0.)
    d = [(0.8,.6,0.), (.8,0.,.6), (.8,-.6,0.), (.8,0.,-.6)]
    raw = [math.fsum(a*b for a,b in zip(q,v)) for v in d]
    actual = semantic._scope_centered_scores(q,d,raw,weight)
    assert actual == pytest.approx([(1-weight)*x+weight*y for x,y in zip(raw,[1.,0.,-1.,0.])])
    assert all(-1.000000000001 <= s <= 1.000000000001 for s in actual)


@pytest.mark.parametrize('scope', [[],[(1.,0.)],[(1.,0.),(0.,1.)],[(1.,0.)]*3])
def test_small_and_degenerate_scopes_keep_original_scores(scope):
    original = [0.4]*len(scope)
    assert semantic._scope_centered_scores((1.,0.),scope,original,.75)==original


def test_centering_cancellation_is_not_swallowed():
    checks=[]
    def check():
        checks.append(True)
        if len(checks)==3:
            raise TimeoutError('cancelled')
    with pytest.raises(TimeoutError):
        semantic._scope_centered_scores((1.,0.),[(1.,0.),(0.,1.),(-1.,0.)],[1.,0.,-1.],.5,check=check)


def test_model_free_mode_rejects_diagnostic_override():
    with pytest.raises(ValueError,match='requires a model'):
        evaluate(b'',None,5,thematic_only=True,scope_centering=.5)


def fixture(prefix):
    docs=[{'id':'fact','text':prefix+' fact'}, {'id':'topic','text':prefix+' related but unknown'}]
    queries=[]
    for lang in ('uk','en','sk'):
        queries.extend([{'language':lang,'text':prefix+lang+' fact query','topic':['fact','topic'],'answer':['fact']},
                        {'language':lang,'text':prefix+lang+' missing query','topic':['topic'],'answer':[]},
                        {'language':lang,'text':prefix+lang+' off topic query','topic':[],'answer':[]}])
    return json.dumps({'schema':'carr-retrieval-intents/1','documents':docs,'queries':queries}).encode()


def receipt(raw,k,weight,*,regression=False):
    docs,queries=load_gold(raw)
    rows=[]
    for i,(lang,_,_) in enumerate(queries,1):
        kind=(i-1)%3
        order=([1,2] if kind==0 else [2] if kind==1 else [1] if weight==0. else [])
        if regression and weight and kind==0:
            order=[]
        rows.append({'ordinal':i,'language':lang,'milliseconds':1.,'source_verified_hits':len(order),
                     'returned_document_ordinals':order,**score([list(docs)[n-1] for n in order],queries[i-1][2],k)})
    mode={'overall':aggregate(rows),'cases':rows,'by_language':{lang:aggregate([r for r in rows if r['language']==lang]) for lang in ('uk','en','sk')}}
    evidence={mode:source_summary(rows) for mode in ('thematic','semantic')}
    return {'schema':'carr-retrieval-evaluation/1','ranking_evidence':'FIXTURE_DOCUMENT_ORDINALS_V1',
            'fixture_sha256':sha256(raw).hexdigest(),'documents':len(docs),'k':k,
            'executed_modes':['thematic','semantic'],'semantic_status':'EXECUTED',
            'modes':{'thematic':mode,'semantic':deepcopy(mode)},'model_identity':'fixture-model','model':{},
            'harness_sha256':'fixture','module_sha256':{},'versions':{},'source_evidence':evidence,
            'executed_source_checks':'PASS','source_checks':'PASS',
            'runtime_profile':{'diagnostic_scope_centering':weight,'minimum_similarity':.25,
                               'diagnostic_threshold_override':False,'minimum_prominence':None}}


@pytest.mark.parametrize('regression',[False,True])
def test_selection_uses_calibration_only_and_holdout_gate(monkeypatch,regression):
    calibration,holdout=fixture('calibration'),fixture('new holdout')
    monkeypatch.setattr(diagnostic,'HOLDOUT_SHA256',sha256(holdout).hexdigest())
    calls=[]
    def measure(raw,model,k,*,scope_centering):
        is_holdout=b'new holdout' in raw
        calls.append((is_holdout,scope_centering))
        return receipt(raw,k,scope_centering,regression=regression and is_holdout)
    monkeypatch.setattr(diagnostic,'evaluate',measure)
    result=diagnostic.run(calibration,holdout,'model',5)
    assert result['selected_weight']==.25
    assert calls[:5]==[(False,w) for w in diagnostic.GRID]
    assert calls[5:]==[(True,0.),(True,0.),(True,.25),(True,.25)]
    assert result['holdout']['diagnostic_gate']==('FAIL' if regression else 'PASS')
    assert result['production_change'] is False


def test_frozen_holdout_identity_required():
    with pytest.raises(ValueError,match='Unexpected frozen'):
        diagnostic.run(fixture('calibration'),fixture('different'),'unused',5)
