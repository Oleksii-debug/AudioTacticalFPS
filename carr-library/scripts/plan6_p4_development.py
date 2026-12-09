"""One finite P4 development experiment on the original public384 calibration pairs.
Never loads held-out fixtures, activates defaults, downloads a model or certifies quality.
"""
from __future__ import annotations
import argparse
from contextlib import ExitStack
from hashlib import sha1, sha256
import importlib.metadata
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import monotonic
from unittest.mock import patch
import evaluate_retrieval as evaluation
import observe_selected_query_development as original
from carr_library.search import semantic_atomic_coverage as atomic
from carr_library.search.semantic_coverage import phrases
from carr_library.search.semantic_windows import source_windows, TOKEN_LIMIT

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/search/fixtures/res11_threshold_calibration_uk_en_sk.json"
PROTOCOL = ROOT / "docs/acceptance/res11-p4-development-20261209/PROTOCOL.json"
P3 = ROOT / "docs/acceptance/evidence/res11-selected-scope-calibration-20261209/selected-scope-coverage-calibration-v3"
DEADLINE = 1200.0
GRID = tuple(range(0,651,5))
EXPECTED_PROTOCOL = json.loads(r'''{"schema":"plan6-p4-atomic-development-protocol/1","status":"FROZEN_BEFORE_FIRST_P4_DEVELOPMENT_INFERENCE","production_activation":false,"architecture":"Mandatory complete content atoms AND existing context-bigram coverage in the SAME first-four eligible source window. Existing P3 numeric floors, whole-query scores, source authorization and returned order stay fixed.","fixture_sha256":"3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683","original_p3_prediction_sha256":"1bc92266df47ca5d301866ba9676f0570a4ee31401d7995908ee61a174260c5e","original_p3_protocol_sha256":"fe0cda91ed4770dca10691ac2839adabb6c2fcb32cd50a0470ba8ab068a0eda2","original_p3_selection_sha256":"ac72d67b4532d0af289e13c8d4df74f7ba04c1fef27f27bf381382bf979aae6b","counts":{"queries":24,"editions":16,"scopes":384,"positive":36,"negative":348,"positive_per_language":12,"original_negative_pairs":192,"wrong_edition_pairs":156},"atomic":{"query":"Every distinct exact content token under unchanged P3 _WORD/_STOP, including uppercase function-spelled labels. No new stop words, stemming, synonyms, qualifier/number/negation removal or known-failure vocabulary.","source":"Exact content unigrams and exact raw spans between adjacent content tokens within one hard clause. Hard boundaries .?!;: CR LF; period/colon between decimal digits exempt. All atoms retained across boundaries.","query_terms_max":25,"source_supports_max":259,"matrix_rows_max":24,"matrix_columns_max":384,"score":"minimum query-atom maximum source-support normalized cosine in same window; float64 np.einsum without BLAS","future_order":"atomic first then old context gate, same anchor","native_batch":8},"selection":{"candidate_count":131,"grid_milli":[0,650,5],"single_shared_floor":true,"fixed_selected":{"hit":0.25,"query":0.25,"context":0.21},"fixed_catalog":{"hit":0.25,"query":0.435,"context":0.3},"feasibility":"All36 positives and12 per uk/en/sk; negative pairs<=53.","objective":["minimum original-negative queries admitted in any edition","minimum admitted negative pairs","minimum original-positive queries admitted in a wrong edition","largest atomic floor among exact ties"],"empty":"NO_FEASIBLE_CANDIDATE; no new search/family/relaxed retention.","no_improvement":"Explicit NOT_READY_FOR_PRODUCTION; never infer quality acceptance from a selected grid row."},"observation":{"model":"Unchanged approved sealed MiniLM, Windows CPU2, exact untruncated128-token equality, native outbound isolation.","deadline_seconds":1200,"retries":false,"overwrite":false,"windows":"Require ordinary source_windows yields exactly one complete original window for each of the16 fixed sources; reject splits, never trim.","lexical":"Actual ordinary LibraryApp.thematic for all384 explicit-edition scopes, with original source/citation checks. Preserve all returned IDs and reasons. Only strict non-question-fallback hits enter the lexical OR, matching the ordinary semantic route's initial strict search. Partial question fallback requires semantic admission and is never an unconditional bypass.","features":"Only old public development inputs. Direct context and atomic features must reproduce every original P3 prediction bit before selection. Instrumented development is NOT product latency or P4 quality.","bindings":"Commit-bound complete runtime Python and used helper/protocol/fixture/P3 bytes; source before/after and exact model before/after."},"next":["Independent source/protocol review before first feature collection.","No production/default activation by this program.","Public final P4 source/protocol freeze and distinct profile identity.","Actual full384 ordinary P4 replay reports every difference from immutable P3; preserves36 positives and<=53 negative pairs.","All old legacy axes and exposedv1/v2/v3-format2/v4 must pass original gates.","Only after prerequisites pass, independently author freshv5 after final public freeze."],"acceptance_policy_sha256":"09aea2fd80e0b92ba57e8af4f9a698e22bbce0bc4683de2db7d3f31082282d62","forbidden":["No exposed/fresh cohort input in selection.","No source-specific whitelist or expected-answer oracle.","No rewrite/retry of failed first outputs or changed P3 history.","No relaxed numeric quality/latency/source gate."]}''')

def encoded(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()

def read_json(path):
    return json.loads(path.read_bytes().decode("utf-8-sig"),object_pairs_hook=evaluation.unique_object)

def source_inventory():
    files=set((ROOT/"src/carr_library").rglob("*.py"))
    files.update(ROOT/"scripts"/name for name in (
        "plan6_p4_development.py","observe_selected_query_development.py","evaluate_retrieval.py"))
    files.update((FIXTURE,PROTOCOL))
    files.update(P3/name for name in ("predictions.json","selection.json","protocol-before-selection.json"))
    return {p.relative_to(ROOT).as_posix():sha256(p.read_bytes()).hexdigest() for p in sorted(files)}

def preflight(expected_source):
    if type(expected_source) is not str or len(expected_source)!=40 or any(x not in "0123456789abcdef" for x in expected_source):
        raise ValueError("Require exact expected source.")
    actual=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    if actual!=expected_source:
        raise ValueError("Wrong execution source.")
    if read_json(PROTOCOL)!=EXPECTED_PROTOCOL:
        raise ValueError("Frozen P4 protocol changed.")
    projection=original.projection(FIXTURE.read_bytes())
    for name,key in (("predictions.json","original_p3_prediction_sha256"),
                     ("selection.json","original_p3_selection_sha256"),
                     ("protocol-before-selection.json","original_p3_protocol_sha256")):
        if sha256((P3/name).read_bytes()).hexdigest()!=EXPECTED_PROTOCOL[key]:
            raise ValueError("P3 historical bytes changed.")
    inventory=source_inventory()
    entries=subprocess.check_output(["git","ls-tree","-r","-z","HEAD","--","."],cwd=ROOT)
    blobs={}
    for entry in entries.split(b"\0"):
        if entry:
            meta,name=entry.split(b"\t",1)
            blobs[name.decode()]=meta.split()[2].decode()
    for name,digest in inventory.items():
        raw=(ROOT/name).read_bytes()
        if sha256(raw).hexdigest()!=digest or blobs.get(name)!=sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest():
            raise ValueError("Uncommitted P4 input: "+name)
    from carr_library import semantic
    if (semantic.DEFAULT_QUERY_SIMILARITY!=.435 or semantic.SELECTED_EDITION_ADMISSION_PROFILE.minimum_concept_coverage!=.21
            or TOKEN_LIMIT!=128 or atomic.descriptor()["production_activation"] is not False):
        raise ValueError("Original runtime changed before development selection.")
    return {"schema":"plan6-p4-preflight/1","status":"PASS_PRE_MODEL","source_commit":actual,
            "protocol_sha256":sha256(PROTOCOL.read_bytes()).hexdigest(),
            "fixture_sha256":sha256(FIXTURE.read_bytes()).hexdigest(),
            "source_sha256":inventory,"projection_sha256":sha256(encoded(projection)).hexdigest(),
            "atomic_protocol":atomic.descriptor(),"model_instances":0,"production_activation":False}

def finite(value):
    if type(value) not in (int,float) or not math.isfinite(value) or not -1.000001<=value<=1.000001:
        raise ValueError("Invalid development cosine.")
    return float(value)

def lexical_evidence(ids,reasons):
    from carr_library.search.question_terms import QUESTION_FALLBACK_REASON
    if (type(ids) is not list or type(reasons) is not list or len(ids)!=len(reasons)
            or any(type(x) is not str or not x for x in ids+reasons)):
        raise ValueError("Incomplete actual thematic evidence.")
    strict=[identity for identity,reason in zip(ids,reasons) if reason!=QUESTION_FALLBACK_REASON]
    return {"thematic_returned_ids":ids,"thematic_reasons":reasons,
            "strict_thematic_returned_ids":strict,"lexical":bool(strict)}

def p3_prediction(row):
    return bool(row["lexical"] or row["whole_cosine"]>=.25 and row["context_coverage"] is not None and row["context_coverage"]>=.21)

def p4_prediction(row,milli):
    return bool(row["lexical"] or row["whole_cosine"]>=.25 and row["context_coverage"] is not None
        and row["context_coverage"]>=.21 and row["atomic_coverage"] is not None and row["atomic_coverage"]>=milli/1000)

def select_rows(rows):
    if len(rows)!=384:
        raise ValueError("Selection requires all384 pairs.")
    counts={"positive":sum(r["positive"] for r in rows),"negative":sum(not r["positive"] for r in rows)}
    if counts!={"positive":36,"negative":348}:
        raise ValueError("Selection denominator changed.")
    if any(sum(r["positive"] and r["language"]==lang for r in rows)!=12 for lang in ("uk","en","sk")):
        raise ValueError("Selection language balance changed.")
    grid=[]
    for milli in GRID:
        per={lang:{"positive":0,"retained_positive":0,"negative":0,"admitted_negative":0} for lang in ("overall","uk","en","sk")}
        true_neg=set();wrong=set();pred=[]
        for r in rows:
            hit=p4_prediction(r,milli);pred.append(hit)
            for lang in ("overall",r["language"]):
                c=per[lang]
                if r["positive"]:
                    c["positive"]+=1;c["retained_positive"]+=hit
                else:
                    c["negative"]+=1;c["admitted_negative"]+=hit
            if hit and not r["positive"]:
                (true_neg if r["subgroup"]=="original-negative" else wrong).add(r["query_ordinal"])
        feasible=all(c["positive"]==c["retained_positive"] for c in per.values()) and per["overall"]["admitted_negative"]<=53
        grid.append({"atomic_floor_milli":milli,"atomic_floor":milli/1000,"feasible":feasible,
                     "counts":per,"original_negative_queries":len(true_neg),"wrong_edition_queries":len(wrong),
                     "predictions":pred})
    eligible=[r for r in grid if r["feasible"]]
    chosen=min(eligible,key=lambda r:(r["original_negative_queries"],r["counts"]["overall"]["admitted_negative"],
                                     r["wrong_edition_queries"],-r["atomic_floor_milli"])) if eligible else None
    improved=bool(chosen and (chosen["original_negative_queries"]<9 or chosen["counts"]["overall"]["admitted_negative"]<53 or chosen["wrong_edition_queries"]<11))
    return {"schema":"plan6-p4-development-selection/1",
            "status":"NO_FEASIBLE_CANDIDATE" if chosen is None else "CANDIDATE_REQUIRES_ACTUAL_REPLAY",
            "selected":chosen,"grid":grid,"development_improvement":improved,
            "production_readiness":"NOT_READY_FOR_PRODUCTION","model_inference_performed_by_selector":False,
            "production_activation":False,"quality_acceptance":"NOT_ASSESSED"}

def validate_features(report,expected_source):
    check=preflight(expected_source)
    for key in ("source_commit","protocol_sha256","fixture_sha256","source_sha256","projection_sha256","atomic_protocol"):
        if report.get(key)!=check[key]:
            raise ValueError("Foreign or changed feature binding: "+key)
    from carr_library import semantic
    from carr_library.semantic_cache import model_identity
    if (report.get("schema")!="plan6-p4-development-features/1" or report.get("status")!="COMPLETE"
            or type(report.get("elapsed_seconds")) not in (int,float)
            or not math.isfinite(report["elapsed_seconds"]) or not 0<=report["elapsed_seconds"]<DEADLINE
            or report.get("source_after_sha256")!=check["source_sha256"]
            or report.get("source_unchanged") is not True or report.get("model_after_verified") is not True
            or report.get("model_manifest")!=semantic.APPROVED_MANIFEST
            or report.get("model_identity")!=model_identity(semantic.APPROVED_MANIFEST)
            or type(report.get("model_instances")) is not int or report["model_instances"]!=1 or report.get("production_activation") is not False
            or report.get("automatic_retry") is not False):
        raise ValueError("Incomplete original feature execution.")
    projected=original.projection(FIXTURE.read_bytes())["scopes"]
    rows=report.get("scopes")
    if type(rows) is not list or len(rows)!=384:
        raise ValueError("Incomplete pair features.")
    old=read_json(P3/"predictions.json")["cases"]
    docs,queries=evaluation.load_gold(FIXTURE.read_bytes())
    for row,expected,prior in zip(rows,projected,old):
        if any(type(row.get(k)) is not type(v) or row.get(k)!=v for k,v in expected.items()):
            raise ValueError("Projection/labels changed.")
        if row.get("status")!="COMPLETE" or type(row.get("lexical")) is not bool:
            raise ValueError("Incomplete pair observation.")
        finite(row.get("whole_cosine"))
        query=queries[expected["query_ordinal"]-1][1]
        source=docs[expected["document_id"]]
        expected_counts={"query_phrases":len(phrases(query)),
            "source_phrases":len(phrases(source,source=True)),
            "query_atoms":len(atomic.query_terms(query)),
            "source_supports":len(atomic.source_supports(source))}
        for key,maximum in (("query_phrases",24),("source_phrases",384),("query_atoms",25),("source_supports",259)):
            if type(row.get(key)) is not int or row[key]!=expected_counts[key] or not 1<=row[key]<=maximum:
                raise ValueError("Missing or changed complete feature count: "+key)
        for key in ("context_coverage","atomic_coverage"):
            finite(row.get(key))
        ids=row.get("thematic_returned_ids")
        if (type(ids) is not list or any(x!=row["document_id"] for x in ids)
                or type(row.get("source_verified_hits")) is not int or row["source_verified_hits"]!=len(ids)):
            raise ValueError("Thematic source binding changed.")
        lexical=lexical_evidence(ids,row.get("thematic_reasons"))
        if any(row.get(key)!=value for key,value in lexical.items()):
            raise ValueError("Partial question fallback became an unconditional lexical bypass.")
        if p3_prediction(row)!=prior["admitted"]:
            raise ValueError("New features do not reproduce immutable P3 bit.")
    if sum(p3_prediction(r) for r in rows)!=89:
        raise ValueError("P3 counts changed.")
    return rows

def _validate_text(ranker,text,check):
    check()
    full=ranker.tokenizer
    if full.truncation is not None or full.padding is not None:
        raise ValueError("Untruncated tokenizer required.")
    a=full.encode(text,add_special_tokens=True)
    b=ranker.engine.model.tokenizer.encode(text,add_special_tokens=True)
    ids,mask=b.ids,b.attention_mask
    if (a.overflowing or b.overflowing or not a.ids or len(a.ids)>TOKEN_LIMIT
            or full.truncation is not None or full.padding is not None
            or len(ids)!=len(mask) or len(ids)>TOKEN_LIMIT
            or any(type(v) is not int or v<0 for v in ids)
            or any(type(v) is not int or v not in (0,1) for v in mask)
            or [v for v,m in zip(ids,mask) if m]!=a.ids):
        raise ValueError("Tokenizer altered or truncated observation input.")
    first=mask.index(1)
    if mask[first:first+len(a.ids)]!=[1]*len(a.ids):
        raise ValueError("Noncontiguous runtime token mask.")
    check()

def collect(model_dir,expected_source,checkpoint):
    result=preflight(expected_source)
    result.update(schema="plan6-p4-development-features/1",status="INCOMPLETE",automatic_retry=False,
                  scopes=[],timing_scope="DEVELOPMENT_FEATURES_NOT_PRODUCT_LATENCY",native_egress="NOT_MEASURED")
    began=monotonic();ranker=None
    def check():
        if monotonic()-began>=DEADLINE:
            raise TimeoutError("Finite P4 development deadline exceeded.")
    def no_network(*args,**kwargs):
        raise AssertionError("Network prohibited during P4 development.")
    checkpoint(result)
    try:
        from carr_library import semantic
        from carr_library.application import LibraryApp
        from carr_library.semantic_cache import model_identity
        docs,queries=evaluation.load_gold(FIXTURE.read_bytes())
        projected=original.projection(FIXTURE.read_bytes())["scopes"]
        with ExitStack() as stack:
            for name in ("socket.connect","socket.connect_ex","create_connection","getaddrinfo"):
                stack.enter_context(patch("socket."+name,no_network))
            tmp=Path(stack.enter_context(TemporaryDirectory(prefix="plan6-p4-dev-")))
            app=LibraryApp(tmp/"library")
            workspace=app.create_workspace("Original public P4 development")
            editions={};by_edition={}
            for identity,text in docs.items():
                check()
                eid=sha256(("res11-gold-edition\0"+identity).encode()).hexdigest()[:32]
                wid=sha256(("res11-gold-work\0"+identity).encode()).hexdigest()[:32]
                imported=app.add_text(workspace,identity,text,work_id=wid,edition_id=eid)
                if imported["edition"]!=eid or imported["asset"]!=sha256(text.encode()).hexdigest():
                    raise ValueError("Original source import changed.")
                editions[identity]=eid;by_edition[eid]=identity
            for scope in projected:
                check()
                text=queries[scope["query_ordinal"]-1][1]
                hits=app.search(workspace,text,mode="thematic",edition_id=editions[scope["document_id"]],limit=100,timeout=60)
                ids=evaluation.verify_hit_sources(app,workspace,docs,by_edition,hits)
                if any(x!=scope["document_id"] for x in ids):
                    raise ValueError("Ordinary thematic result escaped selected edition.")
                result["scopes"].append({**scope,"status":"PENDING_FEATURES",
                    **lexical_evidence(ids,[h.reason for h in hits]),"source_verified_hits":len(ids)})
                if scope["ordinal"]%16==0:checkpoint(result)
            check()
            ranker=semantic.OfflineSemanticRanker(model_dir)
            result.update(model_instances=1,model_manifest=semantic.APPROVED_MANIFEST,
                          model_identity=model_identity(semantic.APPROVED_MANIFEST))
            for text in docs.values():
                if source_windows(ranker.tokenizer,text,check=check)!=((0,len(text)),):
                    raise ValueError("Old fixture has a split window; no whole-text substitution permitted.")
            cache={}
            def vectors(parts):
                missing=list(dict.fromkeys(p for p in parts if p not in cache))
                for text in parts:_validate_text(ranker,text,check)
                if len(cache)+len(missing)>12000:
                    raise ValueError("Fixed old-corpus embedding cache budget exceeded.")
                for start in range(0,len(missing),8):
                    check();batch=missing[start:start+8];values=[]
                    for vector in ranker.engine.embed(batch,batch_size=8):
                        check();values.append(semantic._unit(vector))
                        if len(values)>len(batch):raise ValueError("Embedding count mismatch.")
                    if len(values)!=len(batch):raise ValueError("Embedding count mismatch.")
                    cache.update(zip(batch,values));check()
                return [cache[p] for p in parts]
            def context_score(q,s):
                if not q or not s:return None
                import numpy as np
                check()
                scores=np.einsum("ij,kj->ik",np.asarray(vectors(q),dtype=np.float64),
                                 np.asarray(vectors(s),dtype=np.float64),optimize=False)
                check();return finite(float(np.min(np.max(scores,axis=1))))
            for row in result["scopes"]:
                check()
                query=queries[row["query_ordinal"]-1][1];source=docs[row["document_id"]]
                qv,sv=vectors((query,source))
                row["whole_cosine"]=finite(math.fsum(a*b for a,b in zip(qv,sv)))
                qparts=phrases(query,check=check);sparts=phrases(source,source=True,check=check)
                atoms=atomic.query_terms(query,check=check);supports=atomic.source_supports(source,check=check)
                row.update(context_coverage=context_score(qparts,sparts),
                    atomic_coverage=atomic.minimum_coverage(vectors(atoms),vectors(supports),check=check),
                    query_phrases=len(qparts),source_phrases=len(sparts),
                    query_atoms=len(atoms),source_supports=len(supports),status="COMPLETE")
                checkpoint(result)
            result["unique_embedded_texts"]=len(cache)
            result["versions"]={p:importlib.metadata.version(p) for p in ("fastembed","onnxruntime","tokenizers","numpy")}
            result["status"]="COMPLETE"
    except (Exception,KeyboardInterrupt) as exc:
        result.update(status="FAIL",error={"type":type(exc).__name__,"message":str(exc)})
    finally:
        if ranker is not None:
            try:
                semantic.verify_model_bundle(model_dir)
                result["model_after_verified"]=True
            except Exception as exc:
                result.update(status="FAIL",model_after_verified=False,model_after_error=str(exc))
        try:
            result["source_after_sha256"]=source_inventory()
            result["source_unchanged"]=result["source_after_sha256"]==result["source_sha256"]
            if not result["source_unchanged"]:result["status"]="FAIL"
        except Exception as exc:
            result.update(status="FAIL",source_unchanged=False,source_after_error={"type":type(exc).__name__,"message":str(exc)})
        result["elapsed_seconds"]=monotonic()-began
        if result["elapsed_seconds"]>=DEADLINE:
            result.update(status="FAIL",deadline_exceeded=True)
        if result["status"]=="COMPLETE":
            try:
                validate_features(result,expected_source)
                result["p3_prediction_parity"]={"status":"MATCH","complete":384,"admitted":89,"rejected":295}
            except Exception as exc:
                result.update(status="FAIL",parity_error={"type":type(exc).__name__,"message":str(exc)})
        result["elapsed_seconds"]=monotonic()-began
        if result["elapsed_seconds"]>=DEADLINE:
            result.update(status="FAIL",deadline_exceeded=True)
        checkpoint(result)
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("preflight","collect","select"))
    parser.add_argument("--expected-source",required=True)
    parser.add_argument("--model-dir",type=Path)
    parser.add_argument("--features",type=Path)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists():parser.error("Preserve first output; choose a new path.")
    if (args.action=="collect")!=(args.model_dir is not None) or (args.action=="select")!=(args.features is not None):
        parser.error("Collect requires only model-dir; select requires only features; preflight neither.")
    args.output.parent.mkdir(parents=True,exist_ok=True)
    if args.action=="collect":
        with args.output.open("xb") as stream:stream.write(b'{"status":"INCOMPLETE"}\n')
        def checkpoint(value):
            with NamedTemporaryFile(dir=args.output.parent,prefix=args.output.name+".",delete=False) as stream:
                temporary=Path(stream.name);stream.write(encoded(value)+b"\n")
            try:os.replace(temporary,args.output)
            finally:
                if temporary.exists():temporary.unlink()
        result=collect(args.model_dir,args.expected_source,checkpoint)
    else:
        if args.action=="preflight":result=preflight(args.expected_source)
        else:
            if args.features.stat().st_size>32*1024*1024:raise ValueError("Feature receipt too large.")
            report=read_json(args.features)
            rows=validate_features(report,args.expected_source)
            result=select_rows(rows)
            result.update(source_commit=args.expected_source,features_sha256=sha256(args.features.read_bytes()).hexdigest(),
                          protocol_sha256=sha256(PROTOCOL.read_bytes()).hexdigest(),atomic_protocol=atomic.descriptor())
        with args.output.open("xb") as stream:stream.write(encoded(result)+b"\n")
    print(json.dumps({"status":result["status"],"output":str(args.output),"production_activation":False}))
    return 1 if result["status"] in ("FAIL","NO_FEASIBLE_CANDIDATE") else 0

if __name__=="__main__":
    raise SystemExit(main())
