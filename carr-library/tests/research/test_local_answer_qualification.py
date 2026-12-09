"""Qualification plumbing with synthetic responses, not the held-out model cases."""
from argparse import Namespace
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import pytest

from scripts import qualify_local_research_answers as qualification


@pytest.mark.parametrize('positive_mode', ['answer', 'summary'])
def test_actual_library_harness_excludes_labels_and_keeps_raw_failure(tmp_path, monkeypatch, positive_mode):
    cases = [dict(id='plumbing-a', language='en', mode=positive_mode,
        question='How long was the synthetic observation?',
        sources=[dict(id='source-a', title='Plumbing fixture',
            text='The synthetic observation lasted 37 minutes. Every result was retained beside the original review log.')],
        expected_status='answer', expected_claim_substrings=['37'],
        forbidden_claim_substrings=['EXPECTED_LABEL_SENTINEL'],
        expected_facts=[dict(meaning='EXPECTED_LABEL_SENTINEL', evidence_ids=['source-a'])]),
        dict(id='plumbing-b', language='uk', mode='answer',
        question='Яку температуру виміряли?',
        sources=[dict(id='source-b', title='Тестова нотатка',
            text='Вимірювання температури не проводили.')],
        expected_status='abstain', expected_claim_substrings=[], forbidden_claim_substrings=[])]
    fixture = tmp_path / 'fixture.json'
    policy = tmp_path / 'policy.json'
    fixture.write_text(json.dumps(dict(cases=cases)), encoding='utf-8')
    policy.write_text(json.dumps(dict(provenance='SYNTHETIC_PLUMBING_ONLY',
        required_case_count=2, required_languages=['en', 'uk'])), encoding='utf-8')
    calls = []

    class SyntheticTransport:
        def post(self, profile, route, body, headers, **options):
            wire = json.loads(body)
            calls.append(wire)
            # The second deliberately unsupported claim must remain a failed
            # result with raw evidence, not be retried or rewritten as abstention.
            text = ('The synthetic observation lasted 37 minutes.' if len(calls) % 2 == 1
                    else 'Температура становила 99 градусів.')
            data = json.loads(wire['messages'][1]['content'])
            draft = dict(schema=qualification.local_answers.SCHEMA, status='answer',
                assessment=[dict(requirement='Requested measurement', source_id='E1',
                    source_text=data['sources'][0]['text'][:160], sufficient=True)],
                claims=[dict(text=text, evidence=['E1'], covers=[1])], reason='')
            return json.dumps(dict(model=profile.model, choices=[dict(index=0,
                finish_reason='stop', message=dict(role='assistant', content=json.dumps(draft)))] )).encode()

    monkeypatch.setattr(qualification, 'DirectTransport', SyntheticTransport)
    source = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    args = Namespace(authorize_local_research=True, fixture=fixture,
        fixture_sha256=sha256(fixture.read_bytes()).hexdigest(), policy=policy,
        policy_sha256=sha256(policy.read_bytes()).hexdigest(), source_commit=source,
        service_sha256=sha256(Path(qualification.local_answers.__file__).read_bytes()).hexdigest(),
        output=tmp_path / 'qualification', endpoint='http://127.0.0.1:18089/v1',
        model='synthetic-plumbing', timeout=60)
    report = qualification.run(args)
    assert len(calls) == report['model_calls'] == 2
    assert all('EXPECTED_LABEL_SENTINEL' not in str(wire) and 'expected_status' not in str(wire)
               and 'Synthetic fixture note' not in str(wire) for wire in calls)
    assert report['status'] == 'FAIL' and report['automatic_passes'] == 1
    assert report['cases'][0]['status'] == 'AUTOMATIC_CHECKS_PASS'
    assert report['cases'][1]['status'] == 'FAIL'
    assert report['cases'][1]['claims'][0]['text'] == 'Температура становила 99 градусів.'
    assert report['cases'][1]['expected_status'] == 'abstain'
    assert report['backup_restore'] == 'PASS_WITHOUT_MODEL_CALL'
    assert report['independent_claim_review'] == 'PENDING'
    assert all(row['entailment'] == 'REQUIRES_INDEPENDENT_CLAIM_REVIEW' for row in report['cases'])
    prompts = report['prompt_sha256_by_language_and_mode']
    assert set(prompts) == {'en', 'uk'}
    assert all(set(modes) == {'answer', 'summary'} and modes['answer'] != modes['summary']
               for modes in prompts.values())
    assert 'prompt_sha256_by_language' not in report
    for number in (1, 2):
        case_dir = args.output / f'case-{number:02}'
        assert json.loads((case_dir / 'request.json').read_text()) == calls[number - 1]
        assert (case_dir / 'response.json').is_file() and (case_dir / 'draft.txt').is_file()
        assert json.loads((case_dir / 'result.json').read_text()) == report['cases'][number - 1]
        assert [x['role'] for x in calls[number - 1]['messages']] == ['system', 'user']
        prefix = calls[number - 1]['messages'][0]['content']
        assert calls[number - 1]['response_format']['schema']
        assert set(json.loads(calls[number - 1]['messages'][1]['content'])) == {'mode', 'language', 'question', 'sources'}
        row = report['cases'][number - 1]
        assert row['prompt_sha256'] == sha256(prefix.encode('utf-8')).hexdigest()
        assert row['prompt_sha256'] == prompts[row['language']][row['mode']]
    assert (args.output / 'frozen-corpus.json').read_bytes() == fixture.read_bytes()
    assert (args.output / 'frozen-policy.json').read_bytes() == policy.read_bytes()

    # A failed regression result does not suppress the independently frozen
    # cohort, replay a case or combine their reports into a relabelled pass.
    untouched = tmp_path / 'untouched.json'
    untouched.write_text(json.dumps(dict(corpus_id='DIFFERENT_SYNTHETIC_PLUMBING_COHORT',
        cases=[dict(case, id=case['id'] + '-other') for case in cases])), encoding='utf-8')
    paired = Namespace(**vars(args))
    paired.regression_fixture, paired.regression_fixture_sha256 = fixture, args.fixture_sha256
    paired.fixture, paired.fixture_sha256 = untouched, sha256(untouched.read_bytes()).hexdigest()
    paired.output = tmp_path / 'paired'
    summary = qualification.run_cohorts(paired)
    assert summary['status'] == 'FAIL' and summary['model_calls'] == summary['maximum_model_calls'] == 4
    assert [row['role'] for row in summary['cohorts']] == ['REGRESSION', 'UNTOUCHED']
    assert all(row['result']['automatic_passes'] == 1 and row['result']['model_calls'] == 2
               for row in summary['cohorts'])
    assert summary['first_failed_attempt_replaced'] is False
    assert len(calls) == 6
    for role in ('regression', 'untouched'):
        assert json.loads((paired.output / role / 'result.json').read_text())['status'] == 'FAIL'
        assert (paired.output / role / 'case-02' / 'input.json').is_file()

    # Once that second cohort has been exposed, it must stay a regression in
    # a subsequent qualification. All three first outputs remain distinct.
    third = tmp_path / 'third.json'
    third.write_text(json.dumps(dict(corpus_id='THIRD_SYNTHETIC_PLUMBING_COHORT',
        cases=[dict(case, id=case['id'] + '-third') for case in cases])), encoding='utf-8')
    expanded = Namespace(**vars(paired))
    expanded.second_regression_fixture = untouched
    expanded.second_regression_fixture_sha256 = paired.fixture_sha256
    expanded.fixture, expanded.fixture_sha256 = third, sha256(third.read_bytes()).hexdigest()
    expanded.output = tmp_path / 'expanded'
    three = qualification.run_cohorts(expanded)
    assert three['status'] == 'FAIL' and three['model_calls'] == three['maximum_model_calls'] == 6
    assert [row['role'] for row in three['cohorts']] == ['REGRESSION', 'REGRESSION', 'UNTOUCHED']
    assert [row['output'] for row in three['cohorts']] == ['regression-v1', 'regression-v2', 'untouched']
    assert all(row['result']['automatic_passes'] == 1 and row['result']['model_calls'] == 2
               for row in three['cohorts'])
    assert three['first_failed_attempt_replaced'] is False and len(calls) == 12
    for folder in ('regression-v1', 'regression-v2', 'untouched'):
        assert json.loads((expanded.output / folder / 'result.json').read_text())['status'] == 'FAIL'
        assert (expanded.output / folder / 'case-02' / 'response.json').is_file()

    # A duplicate frozen cohort is rejected before creating output or dispatch.
    duplicate = Namespace(**vars(expanded))
    duplicate.output = tmp_path / 'duplicate'
    duplicate.second_regression_fixture = third
    duplicate.second_regression_fixture_sha256 = expanded.fixture_sha256
    with pytest.raises(AssertionError, match='distinct frozen identity'):
        qualification.run_cohorts(duplicate)
    assert len(calls) == 12 and not duplicate.output.exists()
