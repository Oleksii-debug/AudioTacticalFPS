"""Synthetic mathematical/preflight P4 tests. No model result is fabricated as evidence."""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"scripts"))
import plan6_p4_development as p4
from carr_library import semantic
from carr_library.semantic_cache import model_identity

def rows():
    projected=p4.original.projection(p4.FIXTURE.read_bytes())["scopes"]
    prior=p4.read_json(p4.P3/"predictions.json")["cases"]
    docs,queries=p4.evaluation.load_gold(p4.FIXTURE.read_bytes())
    result=[]
    for scope,p in zip(projected,prior):
        result.append({**scope,"status":"COMPLETE","lexical":False,"thematic_returned_ids":[],
            "thematic_reasons":[],"strict_thematic_returned_ids":[],
            "source_verified_hits":0,"whole_cosine":.5 if p["admitted"] else .1,
            "context_coverage":.4,"atomic_coverage":.5 if scope["positive"] else .4,
            "query_phrases":len(p4.phrases(queries[scope["query_ordinal"]-1][1])),
            "source_phrases":len(p4.phrases(docs[scope["document_id"]],source=True)),
            "query_atoms":len(p4.atomic.query_terms(queries[scope["query_ordinal"]-1][1])),
            "source_supports":len(p4.atomic.source_supports(docs[scope["document_id"]]))})
    return result

def fake_report():
    binding={"source_commit":"a"*40,"protocol_sha256":"b"*64,"fixture_sha256":"c"*64,
             "source_sha256":{"inert":"d"*64},"projection_sha256":"e"*64,"atomic_protocol":p4.atomic.descriptor()}
    report={**binding,"schema":"plan6-p4-development-features/1","status":"COMPLETE",
            "elapsed_seconds":1.0,"source_after_sha256":binding["source_sha256"],
            "source_unchanged":True,"model_after_verified":True,"model_manifest":semantic.APPROVED_MANIFEST,
            "model_identity":model_identity(semantic.APPROVED_MANIFEST),"model_instances":1,
            "production_activation":False,"automatic_retry":False,"scopes":rows()}
    return binding,report

def test_exact_protocol_and_one_declared_131_row_grid():
    assert p4.read_json(p4.PROTOCOL)==p4.EXPECTED_PROTOCOL
    assert p4.GRID==tuple(range(0,651,5))
    assert len(p4.GRID)==131
    assert p4.EXPECTED_PROTOCOL["selection"]["single_shared_floor"] is True

def test_mathematical_selector_retains_all36_and_rejects53_synthetic_negatives():
    # Deliberate inert geometry: positives0.5, prior false positives0.4.
    # All thresholds405..500 reject negatives; frozen tie rule chooses500.
    result=p4.select_rows(rows())
    assert len(result["grid"])==131
    assert result["selected"]["atomic_floor_milli"]==500
    assert result["selected"]["counts"]["overall"]=={
        "positive":36,"retained_positive":36,"negative":348,"admitted_negative":0}
    assert result["development_improvement"] is True
    assert result["production_readiness"]=="NOT_READY_FOR_PRODUCTION"
    assert result["quality_acceptance"]=="NOT_ASSESSED"

def test_no_feasible_candidate_does_not_relax_positive_retention_or_search_again():
    r=rows()
    next(x for x in r if x["positive"])["atomic_coverage"]=-.1
    result=p4.select_rows(r)
    assert result["status"]=="NO_FEASIBLE_CANDIDATE"
    assert result["selected"] is None and len(result["grid"])==131

def test_lexical_false_positives_cannot_be_hidden_from_the_fixed53_cap():
    r=rows()
    for row in r:
        if not row["positive"]:row["lexical"]=True
    result=p4.select_rows(r)
    assert result["selected"] is None
    assert all(x["counts"]["overall"]["admitted_negative"]==348 for x in result["grid"])

def test_atomic_threshold_boundary_and_p3_obligations_are_conjunctive():
    row={"lexical":False,"whole_cosine":.25,"context_coverage":.21,"atomic_coverage":.405}
    assert p4.p4_prediction(row,405)
    assert not p4.p4_prediction(row,410)
    assert not p4.p4_prediction({**row,"whole_cosine":.249},0)
    assert not p4.p4_prediction({**row,"context_coverage":None},0)
    assert not p4.p4_prediction({**row,"atomic_coverage":None},0)
    assert p4.p4_prediction({**row,"lexical":True,"atomic_coverage":None},650)

def test_unchanged_candidate_is_explicitly_not_quality_or_production_ready():
    r=rows()
    for row in r:row["atomic_coverage"]=1.
    result=p4.select_rows(r)
    assert result["selected"]["counts"]["overall"]["admitted_negative"]==53
    assert result["development_improvement"] is False
    assert result["production_readiness"]=="NOT_READY_FOR_PRODUCTION"

def test_incomplete_or_language_unbalanced_matrix_is_rejected():
    with pytest.raises(ValueError):p4.select_rows(rows()[:-1])
    r=rows()
    next(x for x in r if x["positive"] and x["language"]=="uk")["language"]="en"
    with pytest.raises(ValueError):p4.select_rows(r)

def test_feature_validation_and_selection_never_construct_model():
    binding,report=fake_report()
    with patch.object(p4,"preflight",return_value=binding),patch.object(semantic,"OfflineSemanticRanker",side_effect=AssertionError("unexpected inference")):
        valid=p4.validate_features(report,"a"*40)
        result=p4.select_rows(valid)
    assert result["model_inference_performed_by_selector"] is False
    assert result["production_activation"] is False

@pytest.mark.parametrize("damage",[
    lambda r:r.update(status="INCOMPLETE"),
    lambda r:r.update(schema="foreign"),
    lambda r:r.update(elapsed_seconds=float("nan")),
    lambda r:r.update(elapsed_seconds=True),
    lambda r:r.update(elapsed_seconds=-1),
    lambda r:r.update(elapsed_seconds=1200),
    lambda r:r.update(model_instances=True),
    lambda r:next(x for x in r["scopes"] if not x["positive"]).update(atomic_coverage=None),
    lambda r:r["scopes"][0].update(source_supports=260),
    lambda r:r["scopes"][0].update(query_atoms=True),
    lambda r:r["scopes"][0].pop("context_coverage"),
    lambda r:r.update(source_after_sha256={"changed":"f"*64}),
    lambda r:r.update(protocol_sha256="f"*64),
    lambda r:r.update(model_after_verified=False),
    lambda r:r.update(model_instances=2),
    lambda r:r.update(automatic_retry=True),
    lambda r:r["scopes"].pop(),
    lambda r:r["scopes"].reverse(),
    lambda r:r["scopes"][0].update(positive=False),
    lambda r:r["scopes"][0].update(thematic_returned_ids=["foreign"]),
    lambda r:r["scopes"][0].update(whole_cosine=float("nan")),
    lambda r:r["scopes"][0].update(whole_cosine=.0,lexical=False),
])
def test_partial_foreign_mutated_or_non_p3_features_cannot_select(damage):
    binding,report=fake_report();damage(report)
    with patch.object(p4,"preflight",return_value=binding):
        with pytest.raises(ValueError):p4.validate_features(report,"a"*40)

def test_count_only_p3_parity_is_insufficient():
    binding,report=fake_report()
    yes=next(r for r in report["scopes"] if p4.p3_prediction(r))
    no=next(r for r in report["scopes"] if not p4.p3_prediction(r))
    yes["whole_cosine"]=.1;no["whole_cosine"]=.5
    assert sum(p4.p3_prediction(r) for r in report["scopes"])==89
    with patch.object(p4,"preflight",return_value=binding):
        with pytest.raises(ValueError,match="P3 bit"):p4.validate_features(report,"a"*40)

def test_real_committed_preflight_performs_zero_model_work():
    expected=subprocess.check_output(["git","rev-parse","HEAD"],cwd=p4.ROOT,text=True).strip()
    with patch.object(semantic,"OfflineSemanticRanker",side_effect=AssertionError("no model before acquisition")):
        result=p4.preflight(expected)
    assert result["model_instances"]==0 and result["production_activation"] is False
    assert "src/carr_library/semantic.py" in result["source_sha256"]
    assert "src/carr_library/search/semantic_atomic_coverage.py" in result["source_sha256"]

def test_partial_question_fallback_is_not_unconditional_hybrid_lexical_admission():
    from carr_library.search.question_terms import QUESTION_FALLBACK_REASON
    partial=p4.lexical_evidence(["original"],[QUESTION_FALLBACK_REASON])
    assert partial["thematic_returned_ids"]==["original"]
    assert partial["strict_thematic_returned_ids"]==[] and partial["lexical"] is False
    strict=p4.lexical_evidence(["original"],["thematic BM25"])
    assert strict["strict_thematic_returned_ids"]==["original"] and strict["lexical"] is True
    assert not p4.p4_prediction({**partial,"whole_cosine":.1,"context_coverage":.4,"atomic_coverage":1.},0)

def test_partial_only_actual_evidence_cannot_be_relabelled_as_strict():
    from carr_library.search.question_terms import QUESTION_FALLBACK_REASON
    binding,report=fake_report()
    row=next(r for r in report["scopes"] if not p4.p3_prediction(r))
    row.update(thematic_returned_ids=[row["document_id"]],thematic_reasons=[QUESTION_FALLBACK_REASON],
               strict_thematic_returned_ids=[row["document_id"]],lexical=True,source_verified_hits=1)
    with patch.object(p4,"preflight",return_value=binding):
        with pytest.raises(ValueError,match="bypass"):p4.validate_features(report,"a"*40)
