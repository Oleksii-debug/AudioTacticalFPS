"""Inert whole-request regression orchestration tests; never model quality evidence."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from scripts import research_whole_request_regression as campaign
from carr_library.research import local_answers
from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor
from dataclasses import asdict

ROOT = Path(__file__).resolve().parents[2]
SOURCE = 'a' * 40
DIGEST = 'b' * 64

def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

@pytest.fixture
def frozen(tmp_path):
    """Use the seven immutable exposed original corpora; all execution is inert."""
    root = tmp_path / 'inert-product'
    root.mkdir()
    def copy_file(name, raw=None):
        raw = (ROOT/name).read_bytes() if raw is None else raw
        target = root/name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        return dict(path=name, sha256=sha256(raw).hexdigest())
    policy = copy_file('tests/research/fixtures/plan6_research_answer_acceptance_v1.json')
    cohorts = []
    for index, identity in enumerate(campaign.COHORTS, 1):
        suffix = '' if index == 1 else '_v' + str(index)
        binding = copy_file('tests/research/fixtures/plan6_independent_research_answers_20261209' + suffix + '.json')
        cohorts.append(dict(binding, id=identity, role='REGRESSION', case_count=10))
    components = {}
    for kind, names in dict(prompt=[
        'src/carr_library/research/local_answers.py',
        'src/carr_library/providers.py',
        'src/carr_library/provider_capabilities.py'],
        qualifier=['scripts/qualify_local_research_answers.py']).items():
        files = {}
        for name in names:
            binding = copy_file(name, ('INERT SOURCE BINDING ' + name).encode())
            files[name] = dict(sha256=binding['sha256'])
        components[kind] = dict(commit=SOURCE, tree='c'*40, files=files)
    spec = dict(schema='carr-whole-request-research-regressions/1',
        campaign_id='INERT_SEVEN_EXPOSED_REGRESSION_CONTRACT',
        qualification_scope=campaign.QUALIFICATION_SCOPE, fresh_cases=0,
        production_acceptance=False, resource_change=dict(campaign.RESOURCE_CHANGE),
        policy=policy, source_components=components, cohorts=cohorts,
        prompt_sha256_by_language_and_mode={
            lang:{mode:sha256(local_answers.research_prompt(lang, mode).encode()).hexdigest()
                  for mode in ('answer','summary')} for lang in ('en','uk')},
        preserved_evidence=[copy_file(item['path']) for item in
            (campaign.FIRST70_REVIEW, campaign.WIRE5_REVIEW, campaign.WIRE5_INTAKE,
             campaign.WIRE6_REVIEW, campaign.WIRE6_INTAKE,
             campaign.WIRE7_INTAKE, campaign.WIRE4_INTAKE, campaign.WIRE4_REVIEW,
             campaign.QWEN3_INTAKE, campaign.QWEN3_REVIEW)],
        prior_wire4_first70=dict(campaign.PRIOR_WIRE4),
        prior_wire5_first70=dict(campaign.PRIOR_WIRE5),
        prior_wire6_first70=dict(campaign.PRIOR_WIRE6),
        prior_wire7_first70=dict(campaign.PRIOR_WIRE7),
        prior_qwen3_first70=dict(campaign.PRIOR_QWEN3),
        protocol_change=deepcopy(campaign.PROTOCOL_CHANGE),
        research_wire=dict(campaign.RESEARCH_WIRE),
        preserved_product_bounds=dict(local_llm_total_seconds=600,io_seconds=30,
            parsed_output_bytes=24000,claims=33),
        schedule=dict(kind='fixed_seven_regression_matrix',fail_fast=False,automatic_retry=False,
            max_parallel=7,cases_per_cohort=10,maximum_first_dispatches=70,
            maximum_restore_receipts=7,qualifier_seconds_per_cohort=3600,
            process_wrapper_seconds_per_cohort=3630,kill_grace_seconds=30,
            inference_step_minutes=65,job_minutes=90,maximum_sum_of_qualifier_seconds=25200),
        model=deepcopy(campaign.MODEL_IDENTITY),
        prior_first70=dict(source_commit='0aabd47d669eb08b510648dc3fe7056c9815f007',
            run_id=48391975356,status='FAIL',independent_accepted=51,automatic_passes=58,
            requests=70,responses=70,
            archive_commit='0cb559abcc5c91665ead0df5a7a0b4af38d3f6ef',
            independent_review_sha256='1c7773127f502bc7a0d41ce7d3a88e516558034637f6c8fa36a1e60647aee51e',
            outputs_replaced=False))
    manifest = root/'inert-regressions.json'
    return SimpleNamespace(root=root,spec=spec,manifest=manifest)

def load(frozen):
    put(frozen.manifest,frozen.spec)
    return campaign.load_campaign(frozen.root,frozen.manifest,
        sha256(frozen.manifest.read_bytes()).hexdigest())

def test_all_seven_exact_original_labels_remain_exposed(frozen):
    spec,fixtures,raw=load(frozen)
    assert tuple(fixtures)==campaign.COHORTS
    assert all(c['role']=='REGRESSION' for c in spec['cohorts'])
    assert {c['id']:c['sha256'] for c in spec['cohorts']}==campaign.KNOWN_CORPORA
    assert sum(len(v) for v in fixtures.values())==70
    assert spec['schedule']['max_parallel']==7
    assert campaign.artifact_name(SOURCE, 'regression-v1') == 'res11-reasoned-cohort-' + SOURCE + '-regression-v1'
    assert spec['fresh_cases']==0 and spec['production_acceptance'] is False

@pytest.mark.parametrize('mutate',[
    lambda s:s['preserved_evidence'].clear(),
    lambda s:s['preserved_evidence'].append(dict(s['preserved_evidence'][0])),
    lambda s:s['preserved_evidence'][0].update(sha256='0'*64),
    lambda s:s.update(fresh_cases=10),
    lambda s:s.update(production_acceptance=True),
    lambda s:s.update(qualification_scope='UNTOUCHED_QUALIFICATION'),
    lambda s:s['cohorts'][-1].update(role='UNTOUCHED'),
    lambda s:s['cohorts'].reverse(),
    lambda s:s['cohorts'].pop(),
    lambda s:s['cohorts'][0].update(case_count=9),
    lambda s:s['schedule'].update(automatic_retry=True),
    lambda s:s['schedule'].update(max_parallel=5),
    lambda s:s['schedule'].update(maximum_first_dispatches=80),
    lambda s:s['schedule'].update(qualifier_seconds_per_cohort=7200),
    lambda s:s['preserved_product_bounds'].update(claims=8),
    lambda s:s['resource_change'].update(claims=34),
    lambda s:s['resource_change'].update(max_sources=8),
    lambda s:s['research_wire'].update(draft_schema='carr-research-draft/3'),
    lambda s:s['research_wire'].update(max_output_tokens=2048),
    lambda s:s['model'].update(server_n_predict=512),
    lambda s:s['prior_first70'].update(status='PASS'),
    lambda s:s['prior_first70'].update(outputs_replaced=True),
    lambda s:s['prior_first70'].update(independent_accepted=58),
    lambda s:s['prior_wire4_first70'].update(status='PASS'),
    lambda s:s['prior_wire4_first70'].update(outputs_replaced=True),
    lambda s:s['prior_wire4_first70'].update(saved_answer_or_summary_drafts=22),
    lambda s:s['prior_wire4_first70'].update(protocol_rejections=0),
    lambda s:s['prior_wire5_first70'].update(status='PASS'),
    lambda s:s['prior_wire5_first70'].update(outputs_replaced=True),
    lambda s:s['prior_wire5_first70'].update(independent_accepted=68),
    lambda s:s['prior_wire6_first70'].update(status='PASS'),
    lambda s:s['prior_wire6_first70'].update(outputs_replaced=True),
    lambda s:s['prior_wire6_first70'].update(independent_accepted=58),
    lambda s:s['prior_wire6_first70'].update(archive_commit='0'*40),
    lambda s:s['preserved_evidence'].__delitem__(3),
    lambda s:s['preserved_evidence'].__delitem__(4),
    lambda s:s['preserved_evidence'].__delitem__(1),
    lambda s:s['preserved_evidence'].pop(),
    lambda s:s['prior_wire7_first70'].update(status='PASS'),
    lambda s:s['prior_wire7_first70'].update(outputs_replaced=True),
    lambda s:s['prior_wire7_first70'].update(automatic_passes=70),
    lambda s:s['prior_wire7_first70'].update(independent_semantic_verdict='PASS'),
    lambda s:s['preserved_evidence'].__setitem__(slice(None),
        [item for item in s['preserved_evidence'] if item['path'] != campaign.WIRE7_INTAKE['path']]),
    lambda s:s['model'].update(name='qwen2.5-7b-instruct-q4_k_m'),
    lambda s:s['model'].update(runtime_sha256='0'*64),
    lambda s:s['model']['weight_sha256'].append('0'*64),
    lambda s:s['model']['weight_sha256'].__setitem__(0, '0'*64),
    lambda s:s['prior_qwen3_first70'].update(status='PASS'),
    lambda s:s['prior_qwen3_first70'].update(outputs_replaced=True),
    lambda s:s['prior_qwen3_first70'].update(independent_accepted=64),
    lambda s:s['prior_qwen3_first70'].update(meaning_failures=0),
    lambda s:s['prior_qwen3_first70'].update(protocol_rejections=0),
    lambda s:s['preserved_evidence'].__setitem__(slice(None),
        [item for item in s['preserved_evidence'] if item['path'] != campaign.QWEN3_INTAKE['path']]),
    lambda s:s['preserved_evidence'].__setitem__(slice(None),
        [item for item in s['preserved_evidence'] if item['path'] != campaign.QWEN3_REVIEW['path']]),
    lambda s:s['protocol_change'].update(reasoning_max_chars=801),
    lambda s:s['protocol_change'].update(whole_response_validation_before_verdict=False),
    lambda s:s['protocol_change'].update(strict_text_validation_unchanged=False),
    lambda s:s['protocol_change']['verdicts'].append('partial'),
    lambda s:s['policy'].update(sha256='0'*64),
])
def test_exposure_bounds_previous_failure_and_policy_cannot_be_relabelled(frozen,mutate):
    mutate(frozen.spec)
    with pytest.raises((ValueError,KeyError)):
        load(frozen)

def test_rehashed_edited_original_label_is_still_rejected(frozen):
    row=frozen.spec['cohorts'][0]
    path=frozen.root/row['path']
    obj=json.loads(path.read_text(encoding='utf-8'))
    obj['cases'][0]['question']+=' An edited original.'
    put(path,obj)
    row['sha256']=sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError,match='original corpus'):
        load(frozen)

def test_changed_bound_source_bytes_fail_before_inference(frozen):
    item=frozen.spec['source_components']['prompt']['files']
    name=next(iter(item))
    (frozen.root/name).write_bytes(b'changed')
    with pytest.raises(ValueError,match='frozen input changed'):
        load(frozen)

def test_first_directory_cannot_be_reused_and_errors_are_not_retried(frozen,tmp_path):
    spec,fixtures,_=load(frozen)
    identity=campaign.COHORTS[0]
    row=spec['cohorts'][0]
    out=tmp_path/'inert-output';out.mkdir()
    put(out/'artifact-info.json',campaign.binding(spec,DIGEST,SOURCE,row))
    called=[]
    def fake_run(args):
        called.append(args)
        args.output.mkdir()
        raise RuntimeError('synthetic first failure')
    evaluator=SimpleNamespace(local_answers=local_answers,run=fake_run)
    with patch.object(campaign,'current_source',return_value=SOURCE):
        with pytest.raises(RuntimeError,match='synthetic first failure'):
            campaign.execute_one(frozen.root,spec,DIGEST,SOURCE,identity,out,evaluator=evaluator)
        with pytest.raises(ValueError,match='may not be reused'):
            campaign.execute_one(frozen.root,spec,DIGEST,SOURCE,identity,out,evaluator=evaluator)
    assert len(called)==1 and called[0].timeout==3600
    assert called[0].fixture_sha256==campaign.KNOWN_CORPORA[identity]

def test_request_reconstruction_uses_current_wire6_without_a_model():
    text='An inert source records a reversible classroom routine.'
    original=dict(id='inert-edition',title='Inert contract',text=text)
    frozen=dict(id='inert-case',language='en',mode='summary',
        question='Summarise the recorded routine.',sources=[original])
    anchor=make_anchor(Identity('inert-workspace',original['id'],sha256(text.encode()).hexdigest(),'inert-revision'),
        Locator('logical_segment',1),text,0,len(text),Metadata(None,original['title']),text_verified=True)
    source=local_answers.ResearchSource('E1','inert-evidence','d'*64,anchor)
    selected=local_answers.ResearchInput('inert-workspace','inert-topic',frozen['question'],
        frozen['mode'],frozen['language'],(source,))
    raw=json.dumps(asdict(selected),ensure_ascii=False).encode()
    wire,fingerprint=campaign.retained_research_request(raw,frozen,'synthetic-no-inference')
    assert wire['max_tokens']==1536 and wire['stream'] is False
    assert wire['response_format']['schema']==local_answers.research_schema(selected)
    assert set(wire)=={'model','stream','messages','response_format','max_tokens'}
    assert len(fingerprint)==64 and campaign.RESEARCH_WIRE['draft_schema']==local_answers.SCHEMA
    damaged=json.loads(raw);damaged['sources'][0]['anchor']['quote']='changed original'
    with pytest.raises(ValueError):
        campaign.retained_research_request(json.dumps(damaged).encode(),frozen,'synthetic-no-inference')

def test_empty_aggregate_preserves_incomplete_failure_and_no_product_acceptance(frozen,tmp_path):
    spec,fixtures,_=load(frozen)
    report=campaign.aggregate(spec,fixtures,DIGEST,SOURCE,tmp_path/'missing-artifacts',
        tmp_path/'missing-source-proof',source_job_result='failure',matrix_job_result='skipped')
    assert report['status']=='FAIL' and report['model_calls']==0
    assert len(report['cohorts'])==7 and report['model_inference_by_aggregator'] is False
    assert report['production_acceptance'] is False and report['fresh_cases']==0
    assert report['errors'] and all(c['status']=='MISSING_ARTIFACT' for c in report['cohorts'])

def _inert_runtime_receipts(root):
    """Only small fabricated receipt files; no runtime or weights are loaded."""
    model = deepcopy(campaign.MODEL_IDENTITY)
    (root/'server-parameters.txt').write_text(model['server_parameters']+'\n', encoding='utf-8')
    (root/'server-executable.sha256').write_text(
        model['server_executable_sha256']+'  llama-server\n', encoding='utf-8')
    (root/'model-before.sha256').write_text(
        model['runtime_sha256']+'  runtime.zip\n'
        + model['weight_sha256'][0]+'  '+campaign.MODEL_FILENAME+'\n', encoding='utf-8')
    (root/'model-after.txt').write_text(
        'runtime.zip: OK\n'+campaign.MODEL_FILENAME+': OK\n', encoding='utf-8')
    (root/'network-namespace.txt').write_text('namespace=net:[1], host=net:[2]\n', encoding='utf-8')
    return {'model': model}

def test_fixed_one_file_resource_receipt_preserves_the_runtime_and_namespace_audits(tmp_path):
    spec = _inert_runtime_receipts(tmp_path)
    assert len(spec['model']['weight_sha256']) == 1
    assert spec['model']['name'] == 'qwen3-4b-instruct-2507-q8_0'
    campaign.audit_runtime(tmp_path, spec)

@pytest.mark.parametrize('mutation', ['retired-extra-shard', 'retired-filename', 'wrong-digest', 'missing-after'])
def test_one_file_runtime_audit_rejects_partial_or_relabelled_model_receipts(tmp_path, mutation):
    spec = _inert_runtime_receipts(tmp_path)
    before = tmp_path/'model-before.sha256'
    if mutation == 'retired-extra-shard':
        before.write_text(before.read_text(encoding='utf-8')
            + '0'*64+'  model-00002-of-00002.gguf\n', encoding='utf-8')
    elif mutation == 'retired-filename':
        before.write_text(before.read_text(encoding='utf-8').replace(
            campaign.MODEL_FILENAME, 'model-00001-of-00002.gguf'), encoding='utf-8')
    elif mutation == 'wrong-digest':
        before.write_text(before.read_text(encoding='utf-8').replace(
            spec['model']['weight_sha256'][0], '0'*64), encoding='utf-8')
    else:
        (tmp_path/'model-after.txt').write_text('runtime.zip: OK\n', encoding='utf-8')
    with pytest.raises(ValueError, match='model input|Model inputs'):
        campaign.audit_runtime(tmp_path, spec)
