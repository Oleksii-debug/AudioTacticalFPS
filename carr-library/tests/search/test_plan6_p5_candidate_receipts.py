"""P5 evaluator and pure two-resource receipt contracts; inert runtimes only."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

from carr_library import semantic, semantic_p5, semantic_p5_registry as registry, semantic_p5_runtime as runtime
from carr_library.semantic_cache import model_identity
from tests.search.test_plan6_p5_runtime import inert, unit
from tests.search.test_selected_policy_receipts import selected_receipt

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
import evaluate_retrieval as evaluation
from verify_retrieval_receipt import verify, verify_p5_resources

PASSIVE_MEASUREMENT={'mechanism':'existing-patch.object-wraps-rank',
    'purpose':'call-count-and-explicit-edition-intent-only','rank_calls_per_semantic_case':1,
    'score_observers':0,'behavior_replacement':False,'included_in_search_timing':True}


def resources():
    return {'model':semantic.APPROVED_MANIFEST,'model_identity':model_identity(semantic.APPROVED_MANIFEST),
        'model_after_verified':True,'pair_model':registry.manifest(),'pair_model_identity':registry.manifest_identity(),
        'pair_model_after_verified':True,'pair_graph_contract':runtime.pair_graph_contract(),
        'model_resource_paths':{'whole_query':'/inert/whole-query','joint_pair':'/inert/joint-pair'},
        'versions':{'fastembed':'0.9.1',**semantic_p5.RUNTIME_VERSIONS}}


def arithmetic_only_receipt():
    raw,selection,report=selected_receipt()
    catalog=runtime.admission_policy_catalog()
    profile=report['runtime_profile']
    for key in ('minimum_concept_coverage','diagnostic_concept_coverage_override','concept_coverage_protocol'):
        del profile[key]
    profile.update(admission_generation='p5',minimum_pair_score=runtime.PAIR_SCORE_CUTOFF,
        minimum_pair_score_hex=runtime.PAIR_SCORE_CUTOFF_HEX,joint_pair_protocol=runtime.joint_runtime_protocol(),
        admission_policy_catalog=catalog,diagnostic_threshold_override=False,
        diagnostic_query_similarity_override=False,diagnostic_numeric_evidence=False,
        minimum_prominence=None,diagnostic_numeric_cutoff=None)
    report.update(resources())
    report['candidate_class']='carr_library.semantic_p5_runtime.P5OfflineSemanticRanker'
    report['passive_rank_measurement']=deepcopy(PASSIVE_MEASUREMENT)
    report['module_sha256'].update({name:'0'*64 for name in (
        'carr_library.semantic_p5_runtime','carr_library.semantic_p5','carr_library.semantic_p5_registry',
        'carr_library.semantic_p4','carr_library.search.semantic_atomic_coverage')})
    for ordinal,row in enumerate(report['modes']['semantic']['cases'],1):
        row['admission_policy']={**catalog['selected_edition'],'selected_edition_ordinal':ordinal}
    return raw,selection,report


def test_pure_receipt_binds_two_resources_and_every_ordinary_case_without_inference(monkeypatch):
    monkeypatch.setattr(runtime.P5OfflineSemanticRanker,'__init__',lambda *a,**k:pytest.fail('Pure review constructed model'))
    monkeypatch.setattr(semantic_p5.P5PairScorer,'__init__',lambda *a,**k:pytest.fail('Pure review constructed pair model'))
    raw,selection,report=arithmetic_only_receipt()
    assert verify(raw,report,selection_raw=selection)=={'thematic':[(1,),()],'semantic':[(1,),()]}
    value=verify_p5_resources(report)
    assert len(value)==8 and value['pair_model_identity']==registry.manifest_identity()


@pytest.mark.parametrize('mutation',[
    'missing-generation','wrong-generation','old-policy','false-floor','false-hex','joint-module',
    'candidate-class','parent-identity','selection-hash','feature-hash','pair-protocol','extra-call',
    'score-observer','diagnostic','case-policy','case-edition','old-context','old-atoms',
    'whole-manifest','whole-identity','whole-after','pair-manifest','pair-identity','pair-after',
    'pair-graph','pair-graph-alternative','pair-path-relative','same-path','missing-path',
    'ambiguous-path','foreign-path-syntax','unc-path','runtime-version','extra-runtime'])
def test_changed_execution_profiles_resources_and_paths_are_refused(mutation):
    raw,selection,report=arithmetic_only_receipt()
    profile=report['runtime_profile'];selected=profile['admission_policy_catalog']['selected_edition']['profile']
    if mutation=='missing-generation':del profile['admission_generation']
    elif mutation=='wrong-generation':profile['admission_generation']='p3'
    elif mutation=='old-policy':profile['admission_policy_catalog']=semantic.admission_policy_catalog()
    elif mutation=='false-floor':profile['minimum_pair_score']=0.
    elif mutation=='false-hex':profile['minimum_pair_score_hex']='0x0.0p+0'
    elif mutation=='joint-module':del report['module_sha256']['carr_library.semantic_p5']
    elif mutation=='candidate-class':report['candidate_class']='carr_library.semantic.OfflineSemanticRanker'
    elif mutation=='parent-identity':selected['parent_profile_identity']='0'*64
    elif mutation=='selection-hash':selected['selection_sha256']='0'*64
    elif mutation=='feature-hash':selected['features_sha256']='0'*64
    elif mutation=='pair-protocol':profile['joint_pair_protocol']['maximum_pairs_per_admission']=5
    elif mutation=='extra-call':report['passive_rank_measurement']['rank_calls_per_semantic_case']=2
    elif mutation=='score-observer':report['passive_rank_measurement']['score_observers']=1
    elif mutation=='diagnostic':profile['diagnostic_query_similarity_override']=True
    elif mutation=='case-policy':report['modes']['semantic']['cases'][0]['admission_policy']={**semantic.admission_policy_catalog()['selected_edition'],'selected_edition_ordinal':1}
    elif mutation=='case-edition':report['modes']['semantic']['cases'][0]['admission_policy']['selected_edition_ordinal']=2
    elif mutation=='old-context':profile['minimum_concept_coverage']=None
    elif mutation=='old-atoms':profile['minimum_atomic_coverage']=.335
    elif mutation=='whole-manifest':report['model']={}
    elif mutation=='whole-identity':report['model_identity']='0'*64
    elif mutation=='whole-after':report['model_after_verified']=1
    elif mutation=='pair-manifest':report['pair_model']={}
    elif mutation=='pair-identity':report['pair_model_identity']='0'*64
    elif mutation=='pair-after':report['pair_model_after_verified']=False
    elif mutation=='pair-graph':report['pair_graph_contract']['providers']=['CUDAExecutionProvider']
    elif mutation=='pair-graph-alternative':report['pair_graph_contract']['inputs'][0]['shape'][1]='different-valid-symbol'
    elif mutation=='pair-path-relative':report['model_resource_paths']['joint_pair']='relative-pair'
    elif mutation=='same-path':report['model_resource_paths']['joint_pair']=report['model_resource_paths']['whole_query']
    elif mutation=='missing-path':del report['model_resource_paths']['joint_pair']
    elif mutation=='ambiguous-path':report['model_resource_paths']['joint_pair']='/model/../pair'
    elif mutation=='foreign-path-syntax':report['model_resource_paths']['joint_pair']='D:\\resources\\pair'
    elif mutation=='unc-path':report['model_resource_paths']['joint_pair']='\\\\server\\share\\pair'
    elif mutation=='runtime-version':report['versions']['onnxruntime']='changed'
    else:report['versions']['extra']='1'
    with pytest.raises(ValueError):verify(raw,report,selection_raw=selection)


@pytest.mark.parametrize('override',[
    {'minimum_similarity':.25},{'minimum_query_similarity':.435},{'minimum_concept_coverage':.30},
    {'minimum_prominence':.1},{'disable_concept_coverage':True},{'diagnostic_numeric_evidence':True},
    {'diagnostic_scores':True}])
def test_no_diagnostic_override_reaches_constructor(monkeypatch,override):
    monkeypatch.setattr(runtime.P5OfflineSemanticRanker,'__init__',lambda *a,**k:pytest.fail('Diagnostic reached model'))
    raw,_,_=arithmetic_only_receipt()
    with pytest.raises(ValueError,match='without diagnostic overrides'):
        evaluation.evaluate(raw,Path('unused'),5,admission_generation='p5',pair_model_dir=Path('pair'),**override)


@pytest.mark.parametrize('generation,pair',[('p5',None),('p3',Path('pair')),('p4',Path('pair'))])
def test_explicit_pair_path_only_valid_for_p5(generation,pair):
    raw,_,_=arithmetic_only_receipt()
    with pytest.raises(ValueError,match='second local model'):
        evaluation.evaluate(raw,Path('unused'),5,admission_generation=generation,pair_model_dir=pair)


@pytest.mark.parametrize('selected',[False,True])
def test_actual_evaluator_forwards_ordinary_search_and_binds_both_resources(tmp_path,monkeypatch,selected):
    query,negative,other='alpha beta gamma','different missing aspect','unrelated content here'
    instance,calls,pairs=inert({query:unit(0),negative:unit(81),other:unit(80)})
    constructors,whole_checks,pair_checks=[],[],[]
    def initialize(self,directory,*,pair_model_dir):
        constructors.append((directory,pair_model_dir));self.__dict__.update(instance.__dict__)
        self.directory=directory;self.pair_scorer.directory=pair_model_dir
    monkeypatch.setattr(runtime.P5OfflineSemanticRanker,'__init__',initialize)
    monkeypatch.setattr(semantic,'verify_model_bundle',lambda path:whole_checks.append(path))
    monkeypatch.setattr(semantic_p5,'verify_bundle',lambda path:pair_checks.append(path))
    monkeypatch.setattr(evaluation.importlib.metadata,'version',lambda package:resources()['versions'][package])
    raw=json.dumps({'schema':'carr-retrieval-gold/1','documents':[{'id':'a','text':query},{'id':'b','text':other}],
        'queries':[{'language':'en','text':query,'relevant':['a']},{'language':'en','text':negative,'relevant':[]}]}).encode()
    selection=(json.dumps({'schema':'carr-retrieval-selection/1','fixture_sha256':sha256(raw).hexdigest(),
        'selected_editions':['a','b']}).encode() if selected else None)
    whole,pair=tmp_path/'whole',tmp_path/'pair'
    report=evaluation.evaluate(raw,whole,5,admission_generation='p5',pair_model_dir=pair,selection_raw=selection)
    assert constructors==[(whole,pair)] and whole_checks==[whole] and pair_checks==[pair]
    assert report['candidate_class']=='carr_library.semantic_p5_runtime.P5OfflineSemanticRanker'
    assert report['passive_rank_measurement']==PASSIVE_MEASUREMENT
    assert report['runtime_profile']['admission_policy_catalog']==runtime.admission_policy_catalog()
    assert report['model_resource_paths']=={'whole_query':str(whole),'joint_pair':str(pair)}
    assert verify(raw,report,selection_raw=selection)['semantic']==[(1,),()]
    assert calls and pairs and report['modes']['semantic']['cases'][0]['source_verified_hits']==1
