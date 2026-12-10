"""P8 evaluator and pure two-resource receipt contracts; inert runtimes only."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

from carr_library import semantic, semantic_p8, semantic_p8_registry as registry, semantic_p8_runtime as runtime
from carr_library.semantic_cache import model_identity
from tests.search.test_plan6_p8_runtime import inert, unit
from tests.search.test_selected_policy_receipts import selected_receipt

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
import evaluate_retrieval as evaluation
from verify_retrieval_receipt import verify, verify_p8_resources

PASSIVE_MEASUREMENT={'mechanism':'existing-patch.object-wraps-rank',
    'purpose':'call-count-and-explicit-edition-intent-only','rank_calls_per_semantic_case':1,
    'score_observers':0,'behavior_replacement':False,'included_in_search_timing':True}


def resources():
    return {'model':semantic.APPROVED_MANIFEST,'model_identity':model_identity(semantic.APPROVED_MANIFEST),
        'model_after_verified':True,'pair_model':registry.manifest(),'pair_model_identity':registry.manifest_identity(),
        'pair_model_after_verified':True,'pair_graph_contract':runtime.pair_graph_contract(),
        'model_resource_paths':{'whole_query':'/inert/whole-query','joint_pair':'/inert/joint-pair'},
        'versions':{'fastembed':'0.9.1',**semantic_p8.RUNTIME_VERSIONS}}


def arithmetic_only_receipt():
    raw,selection,report=selected_receipt()
    catalog=runtime.admission_policy_catalog()
    profile=report['runtime_profile']
    for key in ('minimum_concept_coverage','diagnostic_concept_coverage_override','concept_coverage_protocol'):
        del profile[key]
    profile.update(admission_generation='p8',requested_provider='CPUExecutionProvider',
        threads=2,gpu_qualification='NOT_RUN',minimum_pair_score=runtime.PAIR_SCORE_CUTOFF,
        minimum_pair_score_hex=runtime.PAIR_SCORE_CUTOFF_HEX,joint_pair_protocol=runtime.joint_runtime_protocol(),
        admission_policy_catalog=catalog,diagnostic_threshold_override=False,
        diagnostic_query_similarity_override=False,diagnostic_numeric_evidence=False,
        minimum_prominence=None,diagnostic_numeric_cutoff=None)
    report.update(resources())
    report['candidate_class']='carr_library.semantic_p8_runtime.P8OfflineSemanticRanker'
    report['passive_rank_measurement']=deepcopy(PASSIVE_MEASUREMENT)
    report['module_sha256'].update({name:'0'*64 for name in (
        'carr_library.semantic_p8_runtime','carr_library.semantic_p8','carr_library.semantic_p8_registry',
        'carr_library.semantic_p5_runtime','carr_library.semantic_p5','carr_library.semantic_p5_registry',
        'carr_library.semantic_p4','carr_library.search.semantic_atomic_coverage')})
    for ordinal,row in enumerate(report['modes']['semantic']['cases'],1):
        row['admission_policy']={**catalog['selected_edition'],'selected_edition_ordinal':ordinal}
    return raw,selection,report


def test_pure_receipt_binds_two_resources_and_every_ordinary_case_without_inference(monkeypatch):
    monkeypatch.setattr(runtime.P8OfflineSemanticRanker,'__init__',lambda *a,**k:pytest.fail('Pure review constructed model'))
    monkeypatch.setattr(semantic_p8.P8PairScorer,'__init__',lambda *a,**k:pytest.fail('Pure review constructed pair model'))
    raw,selection,report=arithmetic_only_receipt()
    assert verify(raw,report,selection_raw=selection)=={'thematic':[(1,),()],'semantic':[(1,),()]}
    value=verify_p8_resources(report)
    assert len(value)==8 and value['pair_model_identity']==registry.manifest_identity()


@pytest.mark.parametrize('mutation',[
    'missing-generation','wrong-generation','old-policy','false-floor','false-hex','joint-module',
    'provider','threads','boolean-threads','gpu-claim',
    'candidate-class','parent-identity','parent-module','old-catalog-context','old-catalog-atoms',
    'selection-hash','feature-hash','pair-protocol','extra-call',
    'score-observer','diagnostic','case-policy','case-edition','old-context','old-atoms',
    'whole-manifest','whole-identity','whole-after','pair-manifest','pair-identity','pair-after',
    'pair-graph','pair-graph-alternative','pair-cache-inventory','pair-output-width','no-yes-order','pair-path-relative','same-path','missing-path',
    'ambiguous-path','foreign-path-syntax','unc-path','runtime-version','extra-runtime'])
def test_changed_execution_profiles_resources_and_paths_are_refused(mutation):
    raw,selection,report=arithmetic_only_receipt()
    profile=report['runtime_profile'];selected=profile['admission_policy_catalog']['selected_edition']['profile']
    if mutation=='missing-generation':del profile['admission_generation']
    elif mutation=='wrong-generation':profile['admission_generation']='p3'
    elif mutation=='old-policy':profile['admission_policy_catalog']=semantic.admission_policy_catalog()
    elif mutation=='provider':profile['requested_provider']='CUDAExecutionProvider'
    elif mutation=='threads':profile['threads']=3
    elif mutation=='boolean-threads':profile['threads']=True
    elif mutation=='gpu-claim':profile['gpu_qualification']='PASS'
    elif mutation=='false-floor':profile['minimum_pair_score']=runtime.PAIR_SCORE_CUTOFF + 1.
    elif mutation=='false-hex':profile['minimum_pair_score_hex']=(runtime.PAIR_SCORE_CUTOFF + 1.).hex()
    elif mutation=='joint-module':del report['module_sha256']['carr_library.semantic_p8']
    elif mutation=='candidate-class':report['candidate_class']='carr_library.semantic.OfflineSemanticRanker'
    elif mutation=='parent-identity':selected['parent_profile_identity']='0'*64
    elif mutation=='parent-module':del report['module_sha256']['carr_library.semantic_p5_runtime']
    elif mutation=='old-catalog-context':selected['minimum_concept_coverage']=None
    elif mutation=='old-catalog-atoms':selected['minimum_atomic_coverage']=.335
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
    elif mutation=='pair-cache-inventory':report['pair_graph_contract']['inputs'].pop()
    elif mutation=='pair-output-width':report['pair_graph_contract']['outputs'][0]['shape'][-1]=1
    elif mutation=='no-yes-order':profile['joint_pair_protocol']['logit_output_order']=['yes','no']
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
    monkeypatch.setattr(runtime.P8OfflineSemanticRanker,'__init__',lambda *a,**k:pytest.fail('Diagnostic reached model'))
    raw,_,_=arithmetic_only_receipt()
    with pytest.raises(ValueError,match='without diagnostic overrides'):
        evaluation.evaluate(raw,Path('unused'),5,admission_generation='p8',pair_model_dir=Path('pair'),**override)


@pytest.mark.parametrize('generation,pair',[('p8',None),('p7',None),('p6',None),('p5',None),('p3',Path('pair')),('p4',Path('pair'))])
def test_explicit_pair_path_is_required_for_joint_candidates(generation,pair):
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
    monkeypatch.setattr(runtime.P8OfflineSemanticRanker,'__init__',initialize)
    monkeypatch.setattr(semantic,'verify_model_bundle',lambda path:whole_checks.append(path))
    monkeypatch.setattr(semantic_p8,'verify_bundle',lambda path:pair_checks.append(path))
    monkeypatch.setattr(evaluation.importlib.metadata,'version',lambda package:resources()['versions'][package])
    raw=json.dumps({'schema':'carr-retrieval-gold/1','documents':[{'id':'a','text':query},{'id':'b','text':other}],
        'queries':[{'language':'en','text':query,'relevant':['a']},{'language':'en','text':negative,'relevant':[]}]}).encode()
    selection=(json.dumps({'schema':'carr-retrieval-selection/1','fixture_sha256':sha256(raw).hexdigest(),
        'selected_editions':['a','b']}).encode() if selected else None)
    whole,pair=tmp_path/'whole',tmp_path/'pair'
    report=evaluation.evaluate(raw,whole,5,admission_generation='p8',pair_model_dir=pair,selection_raw=selection)
    assert constructors==[(whole,pair)] and whole_checks==[whole] and pair_checks==[pair]
    assert report['candidate_class']=='carr_library.semantic_p8_runtime.P8OfflineSemanticRanker'
    assert report['passive_rank_measurement']==PASSIVE_MEASUREMENT
    assert report['runtime_profile']['admission_policy_catalog']==runtime.admission_policy_catalog()
    assert report['model_resource_paths']=={'whole_query':str(whole),'joint_pair':str(pair)}
    assert verify(raw,report,selection_raw=selection)['semantic']==[(1,),()]
    assert calls and pairs and report['modes']['semantic']['cases'][0]['source_verified_hits']==1


@pytest.mark.parametrize('generation', ['p3', 'p4', 'p5', 'p6', 'p7'])
def test_p8_catalog_cannot_be_relabelled_as_an_older_generation(generation):
    raw, selection, report = arithmetic_only_receipt()
    report['runtime_profile']['admission_generation'] = generation
    with pytest.raises(ValueError):
        verify(raw, report, selection_raw=selection)


def test_p5_pair_model_identity_cannot_authorize_a_p8_receipt():
    from carr_library import semantic_p5_registry
    raw, selection, report = arithmetic_only_receipt()
    report['pair_model'] = semantic_p5_registry.manifest()
    report['pair_model_identity'] = semantic_p5_registry.manifest_identity()
    with pytest.raises(ValueError):
        verify(raw, report, selection_raw=selection)


def test_axes_bind_p8_resources_beyond_the_identical_runtime_profile():
    from verify_retrieval_receipt import compare_axes
    raw, selection, first = arithmetic_only_receipt()
    second = deepcopy(first)
    assert compare_axes(raw, first, raw, second,
        first_selection_raw=selection, second_selection_raw=selection) == {
            'thematic': [], 'semantic': []}
    second['model_resource_paths']['joint_pair'] = '/inert/another-joint-pair'
    with pytest.raises(ValueError, match='P8 two-resource execution identity'):
        compare_axes(raw, first, raw, second,
            first_selection_raw=selection, second_selection_raw=selection)


@pytest.mark.parametrize('mutation', [
    None, 'wrong-generation', 'missing-parent-module', 'source-bytes',
    'other-pair-resource', 'historical-pair-manifest'])
def test_independent_source_binder_dispatches_p8_and_authenticates_all_resources(tmp_path, monkeypatch, mutation):
    """Synthetic source and reports exercise binding only; no execution claim."""
    import qualify_independent_retrieval as qualification

    raw, selection, first = arithmetic_only_receipt()
    first['k'] = 5
    documents, queries = evaluation.load_gold(raw)
    identities = tuple(documents)
    for data in first['modes'].values():
        for row, (_, _, relevant) in zip(data['cases'], queries):
            row.update(evaluation.score(
                [identities[index - 1] for index in row['returned_document_ordinals']], relevant, 5))
        data['overall'] = evaluation.aggregate(data['cases'])
        data['by_language'] = {
            lang: evaluation.aggregate([row for row in data['cases'] if row['language'] == lang])
            for lang in sorted({row['language'] for row in data['cases']})}
    first['module_sha256'].update({name: '0' * 64 for name in (
        'carr_library.application', 'carr_library.semantic', 'carr_library.semantic_cache',
        'carr_library.search.thematic', 'carr_library.search.ranking',
        'carr_library.search.semantic_windows')})
    assert verify(raw, first, selection_raw=selection)['semantic'] == [(1,), ()]
    harness = tmp_path / 'scripts/evaluate_retrieval.py'
    harness.parent.mkdir()
    harness.write_bytes(b'synthetic source binder fixture\n')
    first['harness_sha256'] = sha256(harness.read_bytes()).hexdigest()
    for module in first['module_sha256']:
        path = tmp_path.joinpath('src', *module.split('.')).with_suffix('.py')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(('synthetic ' + module + '\n').encode())
        first['module_sha256'][module] = sha256(path.read_bytes()).hexdigest()
    second = deepcopy(first)
    if mutation == 'wrong-generation':
        second['runtime_profile']['admission_generation'] = 'p5'
    elif mutation == 'missing-parent-module':
        del second['module_sha256']['carr_library.semantic_p5_runtime']
    elif mutation == 'source-bytes':
        second['module_sha256']['carr_library.semantic_p8'] = '0' * 64
    elif mutation == 'other-pair-resource':
        second['model_resource_paths']['joint_pair'] = '/inert/another-joint-pair'
    elif mutation == 'historical-pair-manifest':
        from carr_library import semantic_p5_registry
        second['pair_model'] = semantic_p5_registry.manifest()
        second['pair_model_identity'] = semantic_p5_registry.manifest_identity()
    monkeypatch.setattr(qualification.subprocess, 'check_output',
        lambda command, **options: 'a' * 40 + '\n')
    monkeypatch.setattr(qualification.subprocess, 'check_call', lambda *args, **options: 0)
    reports = {'first': first, 'second': second}
    if mutation is None:
        result = qualification.bind_execution(reports, tmp_path, 'a' * 40, admission_generation='p8')
        assert result['identity'] == 'MATCH' and result['receipt_count'] == 2
    else:
        with pytest.raises(ValueError):
            qualification.bind_execution(reports, tmp_path, 'a' * 40, admission_generation='p8')


def test_p6_pair_model_identity_cannot_authorize_a_p8_receipt():
    from carr_library import semantic_p6_registry
    raw, selection, report = arithmetic_only_receipt()
    report['pair_model'] = semantic_p6_registry.manifest()
    report['pair_model_identity'] = semantic_p6_registry.manifest_identity()
    with pytest.raises(ValueError):
        verify(raw, report, selection_raw=selection)


def test_p7_pair_model_identity_cannot_authorize_a_p8_receipt():
    from carr_library import semantic_p7_registry
    raw, selection, report = arithmetic_only_receipt()
    report['pair_model'] = semantic_p7_registry.manifest()
    report['pair_model_identity'] = semantic_p7_registry.manifest_identity()
    with pytest.raises(ValueError):
        verify(raw, report, selection_raw=selection)
