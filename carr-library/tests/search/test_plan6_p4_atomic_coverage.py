"""Inert P4 safety/capacity contracts; no model construction or inference."""
import math
import pytest
from carr_library.search import semantic_atomic_coverage as a
from carr_library.search.semantic_windows import SemanticCapacityExceeded

def unit(index):
    return tuple(float(i==index) for i in range(384))

@pytest.mark.parametrize("text,expected",[
    ("How is photon-x not ready at 12?",("photon-x","not","ready","12")),
    ("Як фотонний клапан не відкриває 17 камер?",("фотонний","клапан","не","відкриває","17","камер")),
    ("Ako studený ventil nikdy neotvorí 23 komôr?",("studený","ventil","nikdy","neotvorí","23","komôr")),
    ("Where A DNA-based 12 without eXample?",("A","DNA-based","12","without","eXample")),
])
def test_every_content_atom_survives_language_and_unknown_spelling(text,expected):
    assert a.query_terms(text)==expected

def test_25th_content_atom_is_retained_and_26th_rejected():
    words=["term"+str(i) for i in range(26)]
    assert a.query_terms(" ".join(words[:25]))==tuple(words[:25])
    with pytest.raises(SemanticCapacityExceeded):a.query_terms(" ".join(words))

@pytest.mark.parametrize("text,forbidden,required",[
    ("calm light. Rough stone",("light. Rough",),("calm light","Rough stone","light","Rough")),
    ("тихе світло; грубий камінь",("світло; грубий",),("тихе світло","грубий камінь")),
    ("tiché svetlo: drsný kameň",("svetlo: drsný",),("tiché svetlo","drsný kameň")),
    ("first phrase\r\nsecond phase",("phrase\r\nsecond",),("first phrase","second phase")),
])
def test_source_supports_never_cross_hard_clause(text,forbidden,required):
    got=a.source_supports(text)
    assert all(x not in got for x in forbidden)
    assert all(x in got and x in text for x in required)

def test_decimal_period_and_clock_colon_are_not_clause_breaks():
    got=a.source_supports("value 12.5 clock 09:30")
    assert "12.5" in got and "09:30" in got
    assert {"12","5","09","30"}<=set(got)

def test_unchanged_capacity_implies_259_support_bound_without_word_trimming():
    text=" ".join("term"+str(i) for i in range(130))
    assert len(a.source_supports(text))==259
    with pytest.raises(SemanticCapacityExceeded):
        a.source_supports(text+" extra")
    # Repeated content can legitimately use the old384-word allowance.
    assert a.source_supports(" ".join(["echo"]*384))==("echo","echo echo")

def test_25th_query_vector_is_obligatory_in_separate_bounded_chunk():
    query=[unit(0)]*24+[unit(1)]
    assert a.minimum_coverage(query,[unit(0)])==0.
    assert a.minimum_coverage(query,[unit(0),unit(1)])==1.

def test_missing_atom_cannot_be_hidden_by_another_strong_atom():
    assert a.minimum_coverage([unit(0),unit(1)],[unit(0)])==0.
    assert a.minimum_coverage([unit(0),unit(1)],[unit(0),unit(1)])==1.

def test_source_259_allowed_but_260_refused_before_matrix_work():
    assert a.minimum_coverage([unit(0)],[unit(0)]*259)==1.
    with pytest.raises(SemanticCapacityExceeded):
        a.minimum_coverage([unit(0)],[unit(0)]*260)

@pytest.mark.parametrize("query,source",[
    ([unit(0)]*26,[unit(0)]),
    ([(1.,)*383],[unit(0)]),
    ([(float("nan"),)+unit(0)[1:]],[unit(0)]),
    ([(0.,)*384],[unit(0)]),
    ([unit(0)],[(2.,)+(0.,)*383]),
])
def test_invalid_or_unbounded_vectors_fail(query,source):
    with pytest.raises((ValueError,SemanticCapacityExceeded)):
        a.minimum_coverage(query,source)

def test_empty_coverage_does_not_become_a_match():
    assert a.minimum_coverage([], [unit(0)]) is None
    assert a.minimum_coverage([unit(0)], []) is None

def test_cancellation_after_final_query_chunk_is_observed():
    calls=0
    def stop():
        nonlocal calls
        calls+=1
        if calls==5:raise TimeoutError("stop after last chunk")
    with pytest.raises(TimeoutError,match="last chunk"):
        a.minimum_coverage([unit(0)]*25,[unit(0)],check=stop)
    assert calls==5

def test_text_processing_propagates_cancel_without_partial_success():
    def stop():raise TimeoutError("stop")
    with pytest.raises(TimeoutError):a.query_terms("unseen complete contents",check=stop)
    with pytest.raises(TimeoutError):a.source_supports("unseen complete contents",check=stop)

def test_descriptor_declares_unactivated_distinct_representation():
    d=a.descriptor()
    assert d["production_activation"] is False
    assert d["id"]=="exact-content-atoms-same-window-v1"
    assert d["query_terms_max"]==25 and d["source_supports_max"]==259
    assert len(d["function_words_sha256"])==64
