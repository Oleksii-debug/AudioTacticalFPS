"""Finite campaign orchestration contracts; no model, corpus scoring or network.

Synthetic wire artifacts exercise the real auditor. The only frozen-data read
checks byte identities and pre-inference provenance, never expected answers.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.research import local_answers
from scripts import research_answer_campaign as campaign


ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / 'docs/evidence/res11-local-research-answers-20261209/campaign-v5.json'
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


@pytest.fixture
def synthetic(tmp_path):
    spec = json.loads(MANIFEST.read_bytes())
    fixtures, raw_fixtures = {}, {}
    for cohort in spec['cohorts']:
        cases = [dict(id=f'{cohort["id"]}-synthetic-{n}',
            language=('en' if n % 2 else 'uk'), mode=('summary' if n % 3 == 0 else 'answer'),
            question='What is recorded in this synthetic excerpt?', sources=[dict(
                id='synthetic-source', title='Finite contract', text='A synthetic excerpt.')])
            for n in range(1, 11)]
        raw = encoded(dict(corpus_id='SYNTHETIC_CONTRACT_ONLY', cases=cases))
        cohort['sha256'] = sha256(raw).hexdigest()
        fixtures[cohort['id']], raw_fixtures[cohort['id']] = cases, raw
    source_proof = tmp_path / 'source-proof'
    put(source_proof / 'preflight.json', dict(status='FROZEN_BEFORE_INFERENCE',
        source_commit=SOURCE, campaign_sha256=DIGEST, source_components=spec['source_components']))
    integrity(source_proof, tests=True)
    artifacts = tmp_path / 'artifacts'
    artifacts.mkdir()
    return SimpleNamespace(spec=spec, fixtures=fixtures, raw=raw_fixtures,
                           source_proof=source_proof, artifacts=artifacts)


def write_cohort(frozen, cohort_id):
    spec, fixtures = frozen.spec, frozen.fixtures
    cohort = next(row for row in spec['cohorts'] if row['id'] == cohort_id)
    output = frozen.artifacts / campaign.artifact_name(SOURCE, cohort_id)
    actual = output / 'actual'
    actual.mkdir(parents=True)
    (actual / 'frozen-corpus.json').write_bytes(frozen.raw[cohort_id])
    (actual / 'frozen-policy.json').write_bytes((ROOT / spec['policy']['path']).read_bytes())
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
        row = dict(id=case['id'], language=case['language'], mode=case['mode'],
            model_calls=1, request_sha256=sha256(('prepared-' + case['id']).encode()).hexdigest(),
            prompt_sha256=sha256(prefix.encode()).hexdigest(), status='AUTOMATIC_CHECKS_PASS',
            checks={key: True for key in campaign.CHECKS}, all_automatic_checks_pass=True,
            source_identity_checks='PASS', original_bytes_unchanged=True, notebook_reopen='PASS_WITHOUT_MODEL_CALL')
        result['cases'].append(row)
        directory = actual / f'case-{number:02}'
        payload = {key: case[key] for key in ('question', 'language', 'mode')}
        put(directory / 'request.json', dict(model=spec['model']['name'], messages=[
            dict(role='user', content=prefix + json.dumps(payload, ensure_ascii=False))]))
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


def test_frozen_metadata_and_all_five_inputs_validate_before_dispatch(monkeypatch, tmp_path):
    raw = MANIFEST.read_bytes()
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
    code = campaign.main(['execute', '--campaign', str(MANIFEST),
        '--campaign-sha256', sha256(raw).hexdigest(), '--source-commit', SOURCE,
        '--cohort', 'regression-v1', '--output', str(tmp_path / 'unused')])
    assert code == 1 and calls == ['regression-v1']
    assert all(row['path'] in seen for row in json.loads(raw)['cohorts'])


@pytest.mark.parametrize('bad_cohort', campaign.COHORTS)
def test_any_changed_frozen_input_stops_even_another_assigned_job(monkeypatch, tmp_path, bad_cohort):
    raw = MANIFEST.read_bytes()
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
    with pytest.raises(ValueError, match='changed frozen input'):
        campaign.main(['execute', '--campaign', str(MANIFEST),
            '--campaign-sha256', sha256(raw).hexdigest(), '--source-commit', SOURCE,
            '--cohort', 'regression-v1', '--output', str(tmp_path / 'unused')])
    assert calls == []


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
    assert len(calls) == 5
    assert [call.fixture_sha256 for call in calls] == [c['sha256'] for c in synthetic.spec['cohorts']]
    assert all(call.timeout == 1620 and call.endpoint == 'http://127.0.0.1:18089/v1' for call in calls)
    assert len({call.output for call in calls}) == 5


def test_five_complete_originals_require_fifty_first_envelopes_and_five_restores(synthetic):
    all_cohorts(synthetic)
    report = aggregate(synthetic)
    assert report['errors'] == []
    assert report['status'] == campaign.PENDING
    assert [row['role'] for row in report['cohorts']] == ['REGRESSION'] * 4 + ['UNTOUCHED']
    assert report['model_calls'] == report['observed_request_artifacts'] == report['retained_response_envelopes'] == 50
    assert report['case_records'] == report['automatic_passes'] == 50
    assert report['actual_restore_receipts'] == 5
    assert report['model_inference_by_aggregator'] is False
    assert report['first_failed_attempt_replaced'] is report['automatic_retry'] is False
    assert report['independent_claim_review'] == 'PENDING'
    first = report['cohorts'][0]['wire_audit'][0]
    assert first['prepared_request_fingerprint'] != first['request_artifact_sha256']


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
    assert report['status'] == 'FAIL' and report['model_calls'] == 45
    assert report['retained_response_envelopes'] == 44
    assert len(report['cohorts']) == 5 and report['cohorts'][-1] == partial


@pytest.mark.parametrize(('source_result', 'matrix_result'), [
    ('failure', 'success'), ('success', 'failure'), ('success', 'cancelled'), ('success', 'skipped')])
def test_job_failure_after_complete_artifact_save_cannot_be_masked(synthetic, source_result, matrix_result):
    all_cohorts(synthetic)
    report = aggregate(synthetic, source_job_result=source_result, matrix_job_result=matrix_result)
    assert report['status'] == 'FAIL'
    assert report['job_results'] == {'source-contracts': source_result, 'actual-qwen': matrix_result}
    assert all(row['status'] == campaign.PENDING for row in report['cohorts'])
    assert report['model_calls'] == report['observed_request_artifacts'] == report['retained_response_envelopes'] == 50
    assert report['actual_restore_receipts'] == 5
    assert any('Original job ' in error and 'did not succeed' in error for error in report['errors'])


def test_aggregate_cli_requires_original_job_results_before_reading_artifacts(monkeypatch, tmp_path):
    def forbidden(*args):
        pytest.fail('A missing CI job outcome must be rejected before artifact loading.')

    monkeypatch.setattr(campaign, 'load_campaign', forbidden)
    with pytest.raises(SystemExit) as exc:
        campaign.main(['aggregate', '--campaign', str(MANIFEST), '--campaign-sha256', DIGEST,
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
    assert report['observed_request_artifacts'] == 49 and report['retained_response_envelopes'] == 48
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
    'service_sha256', 'qualifier_sha256', 'prompt-en-answer', 'prompt-en-summary', 'prompt-uk-answer', 'prompt-uk-summary'])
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
    if change in ('one-without-request', 'unknown-attempt'):
        assert report['wire_audit'][0]['status'] == 'ATTEMPT_RECORD_INCOMPLETE'
    if change == 'altered-prefix':
        assert report['wire_audit'][0]['request_artifact_sha256'] == sha256((directory / 'request.json').read_bytes()).hexdigest()
        assert report['wire_audit'][0]['prompt_identity_audit'] == 'NOT_CHECKED'


def test_source_inventory_preserves_legitimate_empty_tracked_files(tmp_path, monkeypatch):
    (tmp_path / 'scripts').mkdir()
    (tmp_path / 'scripts/research_answer_campaign.py').write_bytes(b'synthetic')
    (tmp_path / 'scripts/__init__.py').write_bytes(b'')
    monkeypatch.setattr(campaign.subprocess, 'check_output', lambda *a, **k:
        b'scripts/research_answer_campaign.py\0scripts/__init__.py\0')
    result = campaign.inventory(tmp_path)
    assert result['scripts/__init__.py'] == sha256(b'').hexdigest()
