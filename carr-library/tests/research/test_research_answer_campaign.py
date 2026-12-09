"""Finite campaign orchestration contracts; no model, corpus scoring or network.

Synthetic wire artifacts exercise the real auditor. No new qualification facts
are needed to freeze these tests before the next independently authored cohort.
"""
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.research import local_answers
from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor
from carr_library.providers import ProviderProfile
from scripts import research_answer_campaign as campaign


ROOT = Path(__file__).resolve().parents[2]
SOURCE = 'a' * 40
DIGEST = 'b' * 64


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encoded(value))


def integrity(directory, *, tests=False):
    inventory = {'scripts/finite-synthetic.py': sha256(b'synthetic source').hexdigest()}
    put(directory / 'source-before.json', inventory)
    put(directory / 'source-after.json', inventory)
    record = dict(status='PASS', source_commit=SOURCE, campaign_sha256=DIGEST,
                  changed=[], errors=[], files=1, source_tests_sha256=None)
    if tests:
        raw = b'SYNTHETIC source receipt: no model executed\n'
        (directory / 'source-tests.txt').write_bytes(raw)
        record['source_tests_sha256'] = sha256(raw).hexdigest()
    put(directory / 'source-integrity.json', record)


def freeze_json(root, name, value):
    raw = encoded(value)
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return dict(path=name, sha256=sha256(raw).hexdigest())


@pytest.fixture
def frozen_inputs(tmp_path):
    """Only a synthetic provenance contract, never a new model-quality cohort."""
    root = tmp_path / 'synthetic-frozen-product'
    root.mkdir()
    policy_path = 'tests/research/fixtures/plan6_research_answer_acceptance_v1.json'
    policy_raw = (ROOT / policy_path).read_bytes()
    assert sha256(policy_raw).hexdigest() == campaign.POLICY_SHA256
    (root / 'policy.json').write_bytes(policy_raw)
    policy = dict(path='policy.json', sha256=sha256(policy_raw).hexdigest())
    components = {}
    for kind, names in dict(prompt=['src/carr_library/research/local_answers.py',
            'src/carr_library/providers.py', 'src/carr_library/provider_capabilities.py'],
            qualifier=['scripts/qualify_local_research_answers.py']).items():
        files = {}
        for name in names:
            record = freeze_json(root, name, dict(synthetic_source=name, target_inference=False))
            files[name] = dict(sha256=record['sha256'])
        components[kind] = dict(commit=SOURCE, tree='c' * 40, files=files)
    spec = dict(schema='carr-local-research-campaign/3', campaign_id='SYNTHETIC_EIGHT_COHORT_CONTRACT',
        policy=policy, source_components=components, research_wire=dict(campaign.RESEARCH_WIRE),
        prompt_sha256_by_language_and_mode={lang: {
            mode: sha256(local_answers.research_prompt(lang, mode).encode()).hexdigest()
            for mode in ('answer', 'summary')} for lang in ('en', 'uk')},
        cohorts=[], provenance={}, preserved_evidence=[],
        schedule=dict(kind='fixed_eight_cohort_matrix', fail_fast=False, automatic_retry=False,
            max_parallel=5, cases_per_cohort=10, maximum_first_dispatches=80, maximum_restore_receipts=8,
            qualifier_seconds_per_cohort=3600, process_wrapper_seconds_per_cohort=3630,
            kill_grace_seconds=30, inference_step_minutes=65, job_minutes=90,
            maximum_sum_of_qualifier_seconds=28800),
        preserved_product_bounds=dict(local_llm_total_seconds=600, io_seconds=30,
            parsed_output_bytes=24000, claims=8),
        model=dict(name='synthetic-model-no-inference', server_parameters=campaign.SERVER_PARAMETERS,
            server_n_predict=1536,
            server_executable_sha256='1' * 64, runtime_sha256='2' * 64,
            weight_sha256=['3' * 64, '4' * 64]))
    fixtures, raw_fixtures = {}, {}
    for cohort_id, role in zip(campaign.COHORTS, campaign.ROLES):
        cases = [dict(id=f'{cohort_id}-synthetic-{n}',
            language=('en' if n % 2 else 'uk'), mode=('summary' if n % 3 == 0 else 'answer'),
            question='What is recorded in this synthetic excerpt?', sources=[dict(
                id='synthetic-source', title='Finite contract', text='A synthetic excerpt.')])
            for n in range(1, 11)]
        data = dict(corpus_id='SYNTHETIC_CONTRACT_ONLY', cases=cases)
        binding = freeze_json(root, 'fixtures/' + cohort_id + '.json', data)
        spec['cohorts'].append(dict(binding, id=cohort_id, role=role, case_count=10))
        fixtures[cohort_id], raw_fixtures[cohort_id] = cases, encoded(data)
    freeze = dict(commit=SOURCE,
        service_sha256=components['prompt']['files']['src/carr_library/research/local_answers.py']['sha256'],
        remote_readback_completed_at='2026-01-01T00:00:00+00:00')
    author = dict(implementation_freeze=freeze, actual_begin_at='2026-01-01T00:01:00+00:00',
        source_freeze=dict(sha256=policy['sha256'], policy_mutated=False),
        fact_withholding=dict(concrete_facts_sent_to_parent_before_freeze=False),
        execution_accounting=dict.fromkeys(('additional_model_calls', 'target_runtime_invocations',
            'evaluation_runs', 'remote_writes', 'implementation_or_policy_mutations'), 0),
        artifact_records=[dict(sha256=spec['cohorts'][-1]['sha256'])])
    spec['provenance']['author'] = freeze_json(root, 'synthetic-author.json', author)
    spec['provenance']['author_label_review'] = freeze_json(root, 'synthetic-author-review.json',
        dict(review_completed_before_any_target_inference=True, target_inference_observed=False,
             unresolved_authoring_ambiguities=[]))
    spec['provenance']['frozen_obligations'] = freeze_json(root, 'synthetic-obligations.json',
        dict(note='SYNTHETIC PROVENANCE CONTRACT; NO TARGET QUALITY JUDGMENT'))
    review = dict(schema='carr-independent-pre-inference-data-review/1',
        verdict='READY_FOR_FIRST_V8_QUALIFICATION', labels_passed=10, labels_failed=0,
        unresolved_authoring_ambiguities=[], preserved_inputs=True, product_or_prompt_changed=False,
        target_model_calls=0, tests_run=0, remote_mutations=0, unchanged_policy=dict(sha256=policy['sha256']),
        provenance_review=dict(implementation_freeze=freeze, chronology_consistent_with_policy=True),
        input_artifacts=[dict(sha256=spec['cohorts'][-1]['sha256']),
                        spec['provenance']['author'], spec['provenance']['author_label_review']],
        obligations_artifact=spec['provenance']['frozen_obligations'])
    spec['provenance']['independent_label_review'] = freeze_json(root, 'synthetic-independent-review.json', review)
    manifest = root / 'synthetic-campaign.json'
    put(manifest, spec)
    return SimpleNamespace(spec=spec, fixtures=fixtures, raw=raw_fixtures, root=root, manifest=manifest)


@pytest.fixture
def synthetic(tmp_path, frozen_inputs):
    spec = frozen_inputs.spec
    source_proof = tmp_path / 'source-proof'
    put(source_proof / 'preflight.json', dict(status='FROZEN_BEFORE_INFERENCE',
        source_commit=SOURCE, campaign_sha256=DIGEST, source_components=spec['source_components']))
    integrity(source_proof, tests=True)
    artifacts = tmp_path / 'artifacts'
    artifacts.mkdir()
    return SimpleNamespace(spec=spec, fixtures=frozen_inputs.fixtures, raw=frozen_inputs.raw,
                           root=frozen_inputs.root,
                           source_proof=source_proof, artifacts=artifacts)


def write_cohort(frozen, cohort_id):
    spec, fixtures = frozen.spec, frozen.fixtures
    cohort = next(row for row in spec['cohorts'] if row['id'] == cohort_id)
    output = frozen.artifacts / campaign.artifact_name(SOURCE, cohort_id)
    actual = output / 'actual'
    actual.mkdir(parents=True)
    (actual / 'frozen-corpus.json').write_bytes(frozen.raw[cohort_id])
    (actual / 'frozen-policy.json').write_bytes((frozen.root / spec['policy']['path']).read_bytes())
    put(output / 'artifact-info.json', campaign.binding(spec, DIGEST, SOURCE, cohort))
    result = dict(status=campaign.PENDING, source_commit=SOURCE, fixture_sha256=cohort['sha256'],
        policy_sha256=spec['policy']['sha256'],
        module_sha256=spec['source_components']['prompt']['files']['src/carr_library/research/local_answers.py']['sha256'],
        prompt_sha256_by_language_and_mode=spec['prompt_sha256_by_language_and_mode'],
        model=spec['model']['name'], automatic_retry=False, external_inference=False,
        model_download=False, mode='LOCAL_ONLY', expected_remote_cost_micros=0,
        model_calls=10, automatic_passes=10, backup_restore='PASS_WITHOUT_MODEL_CALL', cases=[], errors=[])
    for number, case in enumerate(fixtures[cohort_id], 1):
        prefix = local_answers.research_prompt(case['language'], case['mode'])
        sources = []
        for index, original in enumerate(case['sources'], 1):
            anchor = make_anchor(Identity('synthetic-workspace', original['id'],
                sha256(original['text'].encode()).hexdigest(), 'synthetic-revision'),
                Locator('logical_segment', 1), original['text'], 0, len(original['text']),
                Metadata(None, original['title']), text_verified=True)
            sources.append(local_answers.ResearchSource('E' + str(index), 'synthetic-evidence',
                sha256(b'synthetic-evidence').hexdigest(), anchor))
        selected = local_answers.ResearchInput('synthetic-workspace', 'synthetic-topic',
            case['question'], case['mode'], case['language'], tuple(sources))
        prepared = local_answers.research_request(selected)
        profile = ProviderProfile('qualified-public-qwen', 'Existing approved local Qwen',
            'openai-compatible', 'http://127.0.0.1:18089/v1', spec['model']['name'], ('llm',), local=True)
        row = dict(id=case['id'], language=case['language'], mode=case['mode'],
            model_calls=1, request_sha256=prepared.fingerprint(profile),
            prompt_sha256=sha256(prefix.encode()).hexdigest(), status='AUTOMATIC_CHECKS_PASS',
            checks={key: True for key in campaign.CHECKS}, all_automatic_checks_pass=True,
            source_identity_checks='PASS', original_bytes_unchanged=True, notebook_reopen='PASS_WITHOUT_MODEL_CALL')
        result['cases'].append(row)
        directory = actual / f'case-{number:02}'
        put(directory / 'input.json', asdict(selected))
        put(directory / 'request.json', dict(model=spec['model']['name'], stream=False, messages=[
            dict(role='system', content=prepared.system_text), dict(role='user', content=prepared.text)],
            response_format=dict(type='json_object', schema=json.loads(prepared.response_schema)),
            max_tokens=prepared.max_output_tokens))
        put(directory / 'response.json', dict(choices=[dict(index=0, finish_reason='stop',
            message=dict(role='assistant', content='{"schema":"synthetic-only"}'))]))
        put(directory / 'result.json', row)
    put(actual / 'result.json', result)
    integrity(output)
    model = spec['model']
    (output / 'server-parameters.txt').write_text(model['server_parameters'] + '\n')
    (output / 'server-executable.sha256').write_text(model['server_executable_sha256'] + '  /owned/llama-server\n')
    names = ('runtime.zip', 'model-00001-of-00002.gguf', 'model-00002-of-00002.gguf')
    values = (model['runtime_sha256'], *model['weight_sha256'])
    (output / 'model-before.sha256').write_text(''.join(f'{value}  /owned/{name}\n' for value, name in zip(values, names)))
    (output / 'model-after.txt').write_text(''.join(f'/owned/{name}: OK\n' for name in names))
    (output / 'network-namespace.txt').write_text('namespace=net:[123], host=net:[456]\nlo UNKNOWN 127.0.0.1/8\n')
    return output


def audit(frozen, cohort_id, *, outcome='success'):
    path = frozen.artifacts / campaign.artifact_name(SOURCE, cohort_id)
    result = campaign.audit_cohort(frozen.spec, frozen.fixtures, DIGEST, SOURCE,
                                  cohort_id, path, execution_outcome=outcome)
    put(path / 'cohort-report.json', result)
    return result


def all_cohorts(frozen):
    for cohort_id in campaign.COHORTS:
        write_cohort(frozen, cohort_id)
        audit(frozen, cohort_id)


def aggregate(frozen, *, source_job_result='success', matrix_job_result='success'):
    return campaign.aggregate(frozen.spec, frozen.fixtures, DIGEST, SOURCE,
                              frozen.artifacts, frozen.source_proof, source_job_result=source_job_result,
                              matrix_job_result=matrix_job_result)


def test_frozen_metadata_and_all_eight_inputs_validate_before_dispatch(monkeypatch, tmp_path, frozen_inputs):
    raw = frozen_inputs.manifest.read_bytes()
    seen, calls = [], []
    original = campaign.bound_file

    def observe(root, item):
        seen.append(item['path'])
        return original(root, item)

    def fake_execute(*args):
        calls.append(args[4])
        return dict(status='FAIL', reason='synthetic qualifier result retained')

    monkeypatch.setattr(campaign, 'bound_file', observe)
    monkeypatch.setattr(campaign, 'execute_one', fake_execute)
    monkeypatch.setattr(campaign, 'ROOT', frozen_inputs.root)
    code = campaign.main(['execute', '--campaign', str(frozen_inputs.manifest),
        '--campaign-sha256', sha256(raw).hexdigest(), '--source-commit', SOURCE,
        '--cohort', 'regression-v1', '--output', str(tmp_path / 'unused')])
    assert code == 1 and calls == ['regression-v1']
    assert all(row['path'] in seen for row in json.loads(raw)['cohorts'])


@pytest.mark.parametrize('bad_cohort', campaign.COHORTS)
def test_any_changed_frozen_input_stops_even_another_assigned_job(monkeypatch, tmp_path, frozen_inputs, bad_cohort):
    raw = frozen_inputs.manifest.read_bytes()
    spec = json.loads(raw)
    bad_path = next(row['path'] for row in spec['cohorts'] if row['id'] == bad_cohort)
    original = campaign.bound_file
    calls = []

    def changed(root, item):
        if item['path'] == bad_path:
            raise ValueError('Synthetic changed frozen input')
        return original(root, item)

    monkeypatch.setattr(campaign, 'bound_file', changed)
    monkeypatch.setattr(campaign, 'execute_one', lambda *args: calls.append(args))
    monkeypatch.setattr(campaign, 'ROOT', frozen_inputs.root)
    with pytest.raises(ValueError, match='changed frozen input'):
        campaign.main(['execute', '--campaign', str(frozen_inputs.manifest),
            '--campaign-sha256', sha256(raw).hexdigest(), '--source-commit', SOURCE,
            '--cohort', 'regression-v1', '--output', str(tmp_path / 'unused')])
    assert calls == []


@pytest.mark.parametrize('change', ['seven-cohorts', 'old-schema', 'old-review', 'duplicate-fixture',
    'missing-provider-freeze', 'dispatch-budget', 'cohort-deadline', 'total-deadline',
    'wrapper-deadline', 'token-budget', 'per-call-budget', 'retry', 'author-before-freeze',
    'server-token-budget', 'server-parameters', 'wire-version', 'assessment-reference',
    'grace-deadline', 'step-deadline', 'job-deadline', 'parallelism', 'restore-budget', 'policy-identity'])
def test_eight_cohort_successor_refuses_old_or_changed_frozen_contract(frozen_inputs, change):
    spec = deepcopy(frozen_inputs.spec)
    if change == 'seven-cohorts':
        spec['cohorts'].pop()
    elif change == 'old-schema':
        spec['schema'] = 'carr-local-research-campaign/2'
    elif change == 'duplicate-fixture':
        spec['cohorts'][-1].update({k: spec['cohorts'][0][k] for k in ('path', 'sha256')})
    elif change == 'missing-provider-freeze':
        spec['source_components']['prompt']['files'].pop('src/carr_library/providers.py')
    elif change in ('old-review', 'author-before-freeze'):
        label = 'independent_label_review' if change == 'old-review' else 'author'
        item = spec['provenance'][label]
        data = campaign.read_json(frozen_inputs.root / item['path'])
        if change == 'old-review':
            data['verdict'] = 'READY_FOR_FIRST_V7_QUALIFICATION'
        else:
            data['actual_begin_at'] = '2025-12-31T23:59:59+00:00'
        spec['provenance'][label] = freeze_json(frozen_inputs.root, item['path'], data)
    elif change == 'per-call-budget':
        spec['preserved_product_bounds']['local_llm_total_seconds'] += 1
    elif change in ('token-budget', 'wire-version', 'assessment-reference'):
        key = {'token-budget': 'max_output_tokens', 'wire-version': 'draft_schema',
               'assessment-reference': 'assessment_reference'}[change]
        spec['research_wire'][key] = 512 if change == 'token-budget' else 'changed'
    elif change == 'server-token-budget':
        spec['model']['server_n_predict'] = 512
    elif change == 'server-parameters':
        spec['model']['server_parameters'] = campaign.SERVER_PARAMETERS.replace('--n-predict 1536', '--n-predict 512')
    elif change == 'policy-identity':
        spec['policy']['sha256'] = '0' * 64
    else:
        key = {'dispatch-budget': 'maximum_first_dispatches',
            'cohort-deadline': 'qualifier_seconds_per_cohort',
            'total-deadline': 'maximum_sum_of_qualifier_seconds',
            'wrapper-deadline': 'process_wrapper_seconds_per_cohort', 'retry': 'automatic_retry',
            'grace-deadline': 'kill_grace_seconds', 'step-deadline': 'inference_step_minutes',
            'job-deadline': 'job_minutes', 'parallelism': 'max_parallel',
            'restore-budget': 'maximum_restore_receipts'}[change]
        spec['schedule'][key] = True if change == 'retry' else spec['schedule'][key] + 1
    put(frozen_inputs.manifest, spec)
    with pytest.raises(ValueError):
        campaign.load_campaign(frozen_inputs.root, frozen_inputs.manifest,
            sha256(frozen_inputs.manifest.read_bytes()).hexdigest())


def test_one_unchanged_evaluator_call_has_its_own_deadline_and_failure_cannot_retry(synthetic, monkeypatch):
    monkeypatch.setattr(campaign, 'current_source', lambda *_: SOURCE)
    calls = []
    failure = dict(status='FAIL', errors=['synthetic retained failure'])

    def run(args):
        calls.append(args)
        args.output.mkdir()
        return failure

    evaluator = SimpleNamespace(local_answers=local_answers, run=run)
    for cohort in synthetic.spec['cohorts']:
        output = synthetic.artifacts / cohort['id']
        put(output / 'artifact-info.json', campaign.binding(synthetic.spec, DIGEST, SOURCE, cohort))
        assert campaign.execute_one(ROOT, synthetic.spec, DIGEST, SOURCE, cohort['id'], output,
                                    evaluator=evaluator) is failure
        with pytest.raises(ValueError, match='may not be reused'):
            campaign.execute_one(ROOT, synthetic.spec, DIGEST, SOURCE, cohort['id'], output, evaluator=evaluator)
    assert len(calls) == 8
    assert [call.fixture_sha256 for call in calls] == [c['sha256'] for c in synthetic.spec['cohorts']]
    assert all(call.timeout == 3600 and call.endpoint == 'http://127.0.0.1:18089/v1' for call in calls)
    assert len({call.output for call in calls}) == 8


def test_eight_complete_originals_require_eighty_first_envelopes_and_eight_restores(synthetic):
    all_cohorts(synthetic)
    report = aggregate(synthetic)
    assert report['errors'] == []
    assert report['status'] == campaign.PENDING
    assert [row['role'] for row in report['cohorts']] == ['REGRESSION'] * 7 + ['UNTOUCHED']
    assert report['model_calls'] == report['observed_request_artifacts'] == report['retained_response_envelopes'] == 80
    assert report['case_records'] == report['automatic_passes'] == 80
    assert report['actual_restore_receipts'] == 8
    assert report['model_inference_by_aggregator'] is False
    assert report['first_failed_attempt_replaced'] is report['automatic_retry'] is False
    assert report['independent_claim_review'] == 'PENDING'
    first = report['cohorts'][0]['wire_audit'][0]
    assert first['prepared_request_fingerprint'] != first['request_artifact_sha256']
    assert len(first['selected_input_sha256']) == len(first['response_schema_sha256']) == 64


def test_partial_timeout_preserves_no_response_and_five_zero_call_records(synthetic):
    all_cohorts(synthetic)
    cohort_id = campaign.COHORTS[-1]
    output = synthetic.artifacts / campaign.artifact_name(SOURCE, cohort_id)
    result = campaign.read_json(output / 'actual/result.json')
    result.update(status='FAIL', model_calls=5, automatic_passes=4, errors=['TimeoutError: original shared deadline expired'])
    (output / 'actual/case-05/response.json').unlink()
    for number, row in enumerate(result['cases'], 1):
        if number >= 5:
            row.update(status='FAIL', all_automatic_checks_pass=False,
                       error='TimeoutError: original shared deadline expired')
        if number >= 6:
            row['model_calls'] = 0
            (output / f'actual/case-{number:02}/request.json').unlink()
            (output / f'actual/case-{number:02}/response.json').unlink()
        put(output / f'actual/case-{number:02}/result.json', row)
    put(output / 'actual/result.json', result)
    partial = audit(synthetic, cohort_id, outcome='failure')
    assert partial['status'] == 'FAIL' and partial['observed_request_artifacts'] == 5
    assert partial['retained_response_envelopes'] == 4
    assert partial['wire_audit'][4]['status'] == 'REQUEST_RECORDED_NO_RESPONSE'
    assert partial['wire_audit'][4]['prompt_identity_audit'] == 'MATCH_ORIGINAL_REQUEST'
    assert all(row['status'] == 'NOT_SENT' and row['request_artifact_sha256'] is None
               for row in partial['wire_audit'][5:])
    assert any('original shared deadline expired' in error for error in partial['errors'])
    assert not any('request.json' in error for row in partial['wire_audit'][5:] for error in row['errors'])
    report = aggregate(synthetic)
    assert report['status'] == 'FAIL' and report['model_calls'] == 75
    assert report['retained_response_envelopes'] == 74
    assert len(report['cohorts']) == 8 and report['cohorts'][-1] == partial


@pytest.mark.parametrize(('source_result', 'matrix_result'), [
    ('failure', 'success'), ('success', 'failure'), ('success', 'cancelled'), ('success', 'skipped')])
def test_job_failure_after_complete_artifact_save_cannot_be_masked(synthetic, source_result, matrix_result):
    all_cohorts(synthetic)
    report = aggregate(synthetic, source_job_result=source_result, matrix_job_result=matrix_result)
    assert report['status'] == 'FAIL'
    assert report['job_results'] == {'source-contracts': source_result, 'actual-qwen': matrix_result}
    assert all(row['status'] == campaign.PENDING for row in report['cohorts'])
    assert report['model_calls'] == report['observed_request_artifacts'] == report['retained_response_envelopes'] == 80
    assert report['actual_restore_receipts'] == 8
    assert any('Original job ' in error and 'did not succeed' in error for error in report['errors'])


def test_aggregate_cli_requires_original_job_results_before_reading_artifacts(monkeypatch, tmp_path):
    def forbidden(*args):
        pytest.fail('A missing CI job outcome must be rejected before artifact loading.')

    monkeypatch.setattr(campaign, 'load_campaign', forbidden)
    with pytest.raises(SystemExit) as exc:
        campaign.main(['aggregate', '--campaign', str(tmp_path / 'unused.json'), '--campaign-sha256', DIGEST,
                       '--source-commit', SOURCE, '--output', str(tmp_path / 'unused.json')])
    assert exc.value.code == 2


def test_zero_requests_do_not_claim_successful_prompt_identity_verification(synthetic):
    cohort_id = campaign.COHORTS[0]
    output = write_cohort(synthetic, cohort_id)
    result = campaign.read_json(output / 'actual/result.json')
    result.update(status='FAIL', model_calls=0, automatic_passes=0,
                  errors=['Runtime unavailable before any dispatch'])
    for number, row in enumerate(result['cases'], 1):
        row.update(model_calls=0, status='FAIL', all_automatic_checks_pass=False)
        directory = output / f'actual/case-{number:02}'
        (directory / 'request.json').unlink()
        (directory / 'response.json').unlink()
        put(directory / 'result.json', row)
    put(output / 'actual/result.json', result)
    report = audit(synthetic, cohort_id, outcome='failure')
    assert report['status'] == 'FAIL' and report['observed_request_artifacts'] == 0
    assert report['prompt_identity_audit'] == 'NOT_APPLICABLE_NO_REQUEST'
    assert all(row['status'] == 'NOT_SENT' and row['prompt_identity_audit'] == 'NOT_APPLICABLE_NO_REQUEST'
               for row in report['wire_audit'])
    assert any('Runtime unavailable before any dispatch' in error for error in report['errors'])


def test_relocated_partial_artifact_keeps_equal_audit_and_observed_wire_counts(synthetic):
    all_cohorts(synthetic)
    cohort_id = campaign.COHORTS[2]
    output = synthetic.artifacts / campaign.artifact_name(SOURCE, cohort_id)
    (output / 'actual/case-05/response.json').unlink()
    (output / 'actual/case-06/result.json').unlink()
    (output / 'actual/case-07/request.json').unlink()
    original = audit(synthetic, cohort_id, outcome='failure')
    assert original['status'] == 'FAIL'
    assert original['observed_request_artifacts'] == 9 and original['retained_response_envelopes'] == 8
    assert any('<cohort>/actual/case-06/result.json' in error for error in original['errors'])
    assert all(str(output) not in error for error in original['errors'])
    relocated = synthetic.artifacts.parent / 'downloaded-artifacts'
    synthetic.artifacts.rename(relocated)
    synthetic.artifacts = relocated
    report = aggregate(synthetic, matrix_job_result='failure')
    assert report['status'] == 'FAIL' and report['cohorts'][2] == original
    assert report['observed_request_artifacts'] == 79 and report['retained_response_envelopes'] == 78
    assert not any('differs from the retained original artifacts' in error for error in report['errors'])


@pytest.mark.parametrize('change', ['missing-artifact', 'extra-artifact', 'missing-report', 'wrong-raw-envelope',
    'missing-restore', 'cancelled', 'source-inventory', 'model-input'])
def test_incomplete_or_changed_first_receipts_cannot_be_substituted(synthetic, change):
    all_cohorts(synthetic)
    cohort_id = campaign.COHORTS[1]
    output = synthetic.artifacts / campaign.artifact_name(SOURCE, cohort_id)
    if change == 'missing-artifact':
        output.rename(synthetic.artifacts.parent / 'withheld-original')
    elif change == 'extra-artifact':
        (synthetic.artifacts / 'replacement-attempt').mkdir()
    elif change == 'missing-report':
        (output / 'cohort-report.json').unlink()
    elif change == 'wrong-raw-envelope':
        (output / 'actual/case-01/response.json').write_bytes(b'{"choices":[]}')
    elif change == 'missing-restore':
        result = campaign.read_json(output / 'actual/result.json')
        result.pop('backup_restore')
        put(output / 'actual/result.json', result)
        audit(synthetic, cohort_id)
    elif change == 'cancelled':
        audit(synthetic, cohort_id, outcome='cancelled')
    elif change == 'source-inventory':
        put(output / 'source-after.json', {'changed.py': '0' * 64})
        audit(synthetic, cohort_id)
    else:
        (output / 'model-after.txt').write_text('/owned/runtime.zip: FAILED\n')
        audit(synthetic, cohort_id)
    report = aggregate(synthetic)
    assert report['status'] == 'FAIL' and report['errors']


@pytest.mark.parametrize('field', ['source_commit', 'role', 'fixture_sha256', 'policy_sha256',
    'service_sha256', 'qualifier_sha256', 'wire_protocol', 'max_output_tokens',
    'prompt-en-answer', 'prompt-en-summary', 'prompt-uk-answer', 'prompt-uk-summary'])
def test_wrong_campaign_identity_is_rejected(synthetic, field):
    output = write_cohort(synthetic, campaign.COHORTS[0])
    item = campaign.read_json(output / 'artifact-info.json')
    if field.startswith('prompt-'):
        _, language, mode = field.split('-')
        item['prompt_sha256_by_language_and_mode'][language][mode] = '0' * 64
    else:
        item[field] = 'changed'
    put(output / 'artifact-info.json', item)
    report = audit(synthetic, campaign.COHORTS[0])
    assert report['status'] == 'FAIL'
    assert any('Prepared identity changed' in error for error in report['errors'])


@pytest.mark.parametrize('change', ['zero-with-request', 'zero-with-response', 'one-without-request',
                                   'altered-prefix', 'unknown-attempt'])
def test_wire_ambiguities_are_not_reported_as_a_successful_first_attempt(synthetic, change):
    cohort_id = campaign.COHORTS[0]
    output = write_cohort(synthetic, cohort_id)
    result = campaign.read_json(output / 'actual/result.json')
    row, directory = result['cases'][0], output / 'actual/case-01'
    if change.startswith('zero'):
        row['model_calls'] = 0
        (directory / ('response.json' if change == 'zero-with-request' else 'request.json')).unlink()
    elif change == 'one-without-request':
        (directory / 'request.json').unlink()
        (directory / 'response.json').unlink()
    elif change == 'altered-prefix':
        request = campaign.read_json(directory / 'request.json')
        request['messages'][0]['content'] = 'changed prefix\n' + request['messages'][0]['content']
        put(directory / 'request.json', request)
    else:
        row.pop('model_calls')
        (directory / 'request.json').unlink()
        (directory / 'response.json').unlink()
    put(output / 'actual/result.json', result)
    put(directory / 'result.json', row)
    report = audit(synthetic, cohort_id)
    assert report['status'] == 'FAIL' and report['wire_audit'][0]['errors']
    assert report['automatic_passes'] == 10
    assert len(report['wire_audit']) == 10
    assert all(row['prompt_identity_audit'] == 'MATCH_ORIGINAL_REQUEST'
               for row in report['wire_audit'][1:])
    if change in ('one-without-request', 'unknown-attempt'):
        assert report['wire_audit'][0]['status'] == 'ATTEMPT_RECORD_INCOMPLETE'
    if change == 'altered-prefix':
        assert report['wire_audit'][0]['request_artifact_sha256'] == sha256((directory / 'request.json').read_bytes()).hexdigest()
        assert report['wire_audit'][0]['prompt_identity_audit'] == 'NOT_CHECKED'


@pytest.mark.parametrize('calls', [False, True, -1, 2, '1', None])
@pytest.mark.parametrize('retained_wire', [False, True])
def test_invalid_attempt_count_never_becomes_an_uncalled_case_or_validated_response(
        synthetic, calls, retained_wire):
    cohort_id = campaign.COHORTS[0]
    output = write_cohort(synthetic, cohort_id)
    result = campaign.read_json(output / 'actual/result.json')
    result['cases'][0]['model_calls'] = calls
    directory = output / 'actual/case-01'
    put(output / 'actual/result.json', result)
    put(directory / 'result.json', result['cases'][0])
    if not retained_wire:
        (directory / 'request.json').unlink()
        (directory / 'response.json').unlink()
    report = audit(synthetic, cohort_id)
    assert report['status'] == 'FAIL'
    assert any('Missing or invalid attempt count' in error for error in report['wire_audit'][0]['errors'])
    assert report['wire_audit'][0]['status'] != 'NOT_SENT'
    assert report['observed_request_artifacts'] == (10 if retained_wire else 9)
    assert report['retained_response_envelopes'] == 9
    assert report['automatic_passes'] == 10
    assert all(not row['errors'] for row in report['wire_audit'][1:])


def test_interrupted_audit_propagates_interrupt_and_preserves_every_original(synthetic, monkeypatch):
    cohort_id = campaign.COHORTS[0]
    output = write_cohort(synthetic, cohort_id)
    originals = {path: path.read_bytes() for path in output.rglob('*') if path.is_file()}
    read = campaign.read_json
    def interrupted(path):
        if path == output / 'actual/case-03/result.json':
            raise KeyboardInterrupt('Synthetic reporter interruption')
        return read(path)
    monkeypatch.setattr(campaign, 'read_json', interrupted)
    with pytest.raises(KeyboardInterrupt, match='Synthetic reporter interruption'):
        audit(synthetic, cohort_id)
    assert {path: path.read_bytes() for path in output.rglob('*') if path.is_file()} == originals


@pytest.mark.parametrize('change', ['single-user', 'reversed-roles', 'schema-removed',
    'schema-weakened', 'foreign-source-enum', 'foreign-span-enum', 'answer-enum',
    'old-draft-schema', 'private-note', 'altered-source-text',
    'wrong-source-edition', 'missing-input', 'unbound-fingerprint', 'token-override',
    'token-omitted', 'token-numeric', 'stream-numeric'])
def test_typed_wire_requires_exact_selected_input_roles_schema_and_approval(synthetic, change):
    cohort_id = campaign.COHORTS[0]
    output = write_cohort(synthetic, cohort_id)
    directory = output / 'actual/case-01'
    request = campaign.read_json(directory / 'request.json')
    if change == 'single-user':
        request['messages'] = [dict(role='user', content=request['messages'][0]['content']
                                  + request['messages'][1]['content'])]
    elif change == 'reversed-roles':
        request['messages'].reverse()
    elif change == 'schema-removed':
        request['response_format'].pop('schema')
    elif change == 'schema-weakened':
        request['response_format']['schema']['anyOf'][0]['required'].remove('assessment')
    elif change == 'foreign-source-enum':
        request['response_format']['schema']['anyOf'][0]['properties']['assessment']['properties'][
            'parts']['items']['properties']['evidence']['items']['anyOf'][0][
            'properties']['source_id']['const'] = 'E99'
    elif change == 'foreign-span-enum':
        request['response_format']['schema']['anyOf'][0]['properties']['assessment']['properties'][
            'parts']['items']['properties']['evidence']['items']['anyOf'][0][
            'properties']['span_ids']['items']['enum'].append('E99-S99')
    elif change == 'answer-enum':
        request['response_format']['schema']['anyOf'][0]['properties']['claims']['items'][
            'properties']['text']['enum'] = ['An injected expected answer.']
    elif change == 'old-draft-schema':
        request['response_format']['schema']['anyOf'][0]['properties']['schema']['const'] = 'carr-research-draft/2'
    elif change in ('private-note', 'altered-source-text'):
        data = json.loads(request['messages'][1]['content'])
        if change == 'private-note':
            data['private_note'] = 'This private note must never reach the model.'
        else:
            data['sources'][0]['spans'][0]['text'] += ' This sentence is not in the selected original.'
        request['messages'][1]['content'] = local_answers.canonical(data)
    elif change == 'wrong-source-edition':
        selected = campaign.read_json(directory / 'input.json')
        selected['sources'][0]['anchor']['identity']['edition_id'] = 'another-edition'
        put(directory / 'input.json', selected)
    elif change == 'missing-input':
        (directory / 'input.json').unlink()
    elif change == 'unbound-fingerprint':
        result = campaign.read_json(output / 'actual/result.json')
        result['cases'][0]['request_sha256'] = '0' * 64
        put(directory / 'result.json', result['cases'][0])
        put(output / 'actual/result.json', result)
    elif change == 'token-override':
        request['max_tokens'] = 1024
    elif change == 'token-omitted':
        request.pop('max_tokens')
    elif change == 'token-numeric':
        request['max_tokens'] = 1536.0
    else:
        request['stream'] = 0
    put(directory / 'request.json', request)
    report = audit(synthetic, cohort_id)
    assert report['status'] == 'FAIL'
    assert report['wire_audit'][0]['prompt_identity_audit'] == 'NOT_CHECKED'
    assert any('request identity:' in error for error in report['wire_audit'][0]['errors'])
    assert report['observed_request_artifacts'] == report['retained_response_envelopes'] == 10
    assert all(row['prompt_identity_audit'] == 'MATCH_ORIGINAL_REQUEST' for row in report['wire_audit'][1:])


def test_source_inventory_preserves_legitimate_empty_tracked_files(tmp_path, monkeypatch):
    (tmp_path / 'scripts').mkdir()
    (tmp_path / 'scripts/research_answer_campaign.py').write_bytes(b'synthetic')
    (tmp_path / 'scripts/__init__.py').write_bytes(b'')
    monkeypatch.setattr(campaign.subprocess, 'check_output', lambda *a, **k:
        b'scripts/research_answer_campaign.py\0scripts/__init__.py\0')
    result = campaign.inventory(tmp_path)
    assert result['scripts/__init__.py'] == sha256(b'').hexdigest()


@pytest.mark.parametrize('placeholder', ['fresh-corpus', 'source-commit', 'source-blob', 'prompt-digest'])
def test_unfilled_public_freeze_or_fresh_identity_stops_before_execution(frozen_inputs, placeholder):
    spec = deepcopy(frozen_inputs.spec)
    if placeholder == 'fresh-corpus':
        spec['cohorts'][-1]['sha256'] = 'PENDING_FRESH_V8_AFTER_SOURCE_FREEZE'
    elif placeholder == 'source-commit':
        spec['source_components']['prompt']['commit'] = 'PENDING_PUBLIC_SOURCE_FREEZE'
    elif placeholder == 'source-blob':
        spec['source_components']['prompt']['files']['src/carr_library/research/local_answers.py'][
            'sha256'] = 'PENDING_PUBLIC_SOURCE_FREEZE'
    else:
        spec['prompt_sha256_by_language_and_mode']['en']['answer'] = 'PENDING_PUBLIC_SOURCE_FREEZE'
    put(frozen_inputs.manifest, spec)
    with pytest.raises(ValueError):
        campaign.load_campaign(frozen_inputs.root, frozen_inputs.manifest,
            sha256(frozen_inputs.manifest.read_bytes()).hexdigest())


def test_recorded_wire_has_only_compact_selected_span_references_and_bound_output_budget(synthetic):
    output = write_cohort(synthetic, campaign.COHORTS[0])
    wire = campaign.read_json(output / 'actual/case-01/request.json')
    assert type(wire['max_tokens']) is int and wire['max_tokens'] == 1536
    data = json.loads(wire['messages'][1]['content'])
    assert set(data) == {'mode', 'language', 'question', 'sources'}
    assert set(data['sources'][0]) == {'id', 'spans'}
    source_span = data['sources'][0]['spans'][0]
    assert source_span['text'] == 'A synthetic excerpt.'
    branches = wire['response_format']['schema']['anyOf']
    for branch in branches:
        assert branch['properties']['schema']['const'] == 'carr-research-draft/4'
        groups = branch['properties']['assessment']['properties']
        assert set(groups) == {'parts', 'missing'}
        part = groups['parts']['items']['properties']
        assert set(part) == {'requirement', 'evidence', 'sufficient'}
        source = part['evidence']['items']['anyOf'][0]['properties']
        assert source['source_id']['const'] == data['sources'][0]['id']
        assert source_span['id'] in source['span_ids']['items']['enum']
    claim = branches[0]['properties']['claims']['items']['properties']['text']
    assert 'enum' not in claim and 'const' not in claim
    report = audit(synthetic, campaign.COHORTS[0])
    assert report['errors'] == [] and report['wire_protocol'] == 'carr-research-draft/4'
    assert report['max_output_tokens'] == 1536 and report['independent_claim_review'] == 'PENDING'


def test_workflow_binds_eight_finite_jobs_and_retains_source_and_native_gates():
    workflow = (ROOT.parent / '.github/workflows/res11-local-research-answers.yml').read_text()
    source = workflow.split('  source-contracts:', 1)[1].split('  actual-qwen:', 1)[0]
    actual = workflow.split('  actual-qwen:', 1)[1].split('  aggregate-first-outputs:', 1)[0]
    native = workflow.split('  native-entrypoint:', 1)[1]
    assert 'timeout-minutes: 90' in actual and 'timeout-minutes: 65' in actual
    assert 'fail-fast: false' in actual and 'max-parallel: 5' in actual
    assert 'cohort: [' + ', '.join(campaign.COHORTS) + ']' in actual
    assert '--kill-after=30s 3630s' in actual
    assert actual.count('--n-predict 1536') == 2 and '--n-predict 512' not in actual
    assert campaign.SERVER_PARAMETERS in actual
    assert 'campaign-v8.json' in workflow and 'campaign-v7.json' not in workflow

    for module in ('tests/e2e/test_provider_research_schema.py',
            'tests/e2e/test_provider_capabilities.py', 'tests/research/test_local_answers.py',
            'tests/research/test_local_answer_qualification.py',
            'tests/research/test_research_answer_campaign.py',
            'tests/reader/test_referenced_span_snapshot.py', 'tests/reader/test_span_snapshot.py',
            'tests/reader/test_saved_span_compatibility.py', 'tests/reader/test_saved_evidence.py',
            'tests/research/test_saved_evidence_read_bounds.py', 'tests/citations/test_res11_span_preflight.py',
            'tests/storage/test_library_backup.py', 'tests/storage/test_library_backup_reading_state.py',
            'tests/catalog/test_quality.py', 'tests/catalog/test_insights_budget.py',
            'tests/catalog/test_res11_catalog_report_boundaries.py', 'tests/research/test_outline_export.py',
            'tests/research/test_review_matrix.py', 'tests/ui/test_academic_tools.py',
            'tests/ui/test_res13_academic_locale.py', 'tests/ui/test_res13_main_menu_caption_coverage.py',
            'tests/ui/test_desktop_handlers.py'):
        assert module in source
    assert "foreach ($language in @('en','uk'))" in native
    assert 'native_local_research_smoke.py --require-windows' in native
    assert 'tests/ui/test_res13_dynamic_menu_registration.py' in native


def test_successor_preserves_exposed_corpora_policy_and_prior_first_failures():
    directory = ROOT / 'docs/evidence/res11-local-research-answers-20261209'
    prior = campaign.read_json(directory / 'campaign-v7.json')
    path = directory / 'campaign-v8.json'
    successor = campaign.read_json(path)
    assert successor['policy'] == prior['policy']
    assert successor['model'] == prior['model']
    assert successor['preserved_product_bounds'] == prior['preserved_product_bounds']
    assert successor['prior_first_outputs'][:-1] == prior['prior_first_outputs']
    latest = successor['prior_first_outputs'][-1]
    assert latest['source_commit'] == '0aabd47d669eb08b510648dc3fe7056c9815f007'
    assert latest['status'] == 'FAIL' and latest['semantic_passes'] == 51
    assert latest['expected_cases'] == 70 and latest['raw_outputs_replaced'] is False
    assert tuple(row['id'] for row in successor['cohorts']) == campaign.COHORTS
    assert tuple(row['role'] for row in successor['cohorts']) == campaign.ROLES
    for exposed, historical in zip(successor['cohorts'][:-1], prior['cohorts']):
        assert {k: exposed[k] for k in ('path', 'sha256', 'case_count')} == {
            k: historical[k] for k in ('path', 'sha256', 'case_count')}
        assert exposed['role'] == 'REGRESSION'
        assert sha256((ROOT / exposed['path']).read_bytes()).hexdigest() == exposed['sha256']
    assert successor['cohorts'][-2]['id'] == 'regression-v7'
    assert successor['cohorts'][-1]['sha256'] not in {
        row['sha256'] for row in successor['cohorts'][:-1]}
    digest = sha256(path.read_bytes()).hexdigest()
    workflow = (ROOT.parent / '.github/workflows/res11-local-research-answers.yml').read_text()
    assert workflow.count("CAMPAIGN_SHA256: '" + digest + "'") == 3
