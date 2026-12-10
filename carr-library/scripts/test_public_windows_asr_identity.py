import pytest
from public_windows_asr_identity import views, select, acceptable
from public_windows_asr_robustness import RATE

def p(lang, prob=.9):
    return {'language':lang,'probability':prob}

def test_views_preserve_disjoint_speech_samples():
    raw=[{'start':0,'end':RATE},{'start':2*RATE,'end':5*RATE}]
    assert views(raw,5*RATE)==[[{'start':0,'end':RATE},{'start':2*RATE,'end':3*RATE}],[{'start':3*RATE,'end':5*RATE}]]

def test_no_short_views():
    assert views([{'start':0,'end':2*RATE-1}],2*RATE)==[]

def test_any_unanimous_alternative_not_only_uk_en():
    assert select('ru',[p('pl'),p('pl')])=='pl'
    assert select('ru',[p('uk'),p('uk')])=='uk'

@pytest.mark.parametrize('probes', [[],[p('uk')],[p('uk'),p('ru')],[p('uk',.79),p('uk')],[p('ru'),p('ru')]])
def test_refuse_uncertain_or_same(probes):
    assert select('ru',probes) is None

def test_invalid_probability_rejected():
    with pytest.raises(ValueError):
        select('ru',[p('uk',float('nan')),p('uk')])

def test_candidate_geometry_and_empty():
    assert acceptable({'segments':[{'text':'word','end':1.0}]},RATE)
    assert not acceptable({'segments':[{'text':'word','end':1.1}]},RATE)
    assert not acceptable({'segments':[{'text':' ','end':1.0}]},RATE)
