"""Qualification plumbing with synthetic responses, not the held-out model cases."""
from argparse import Namespace
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from scripts import qualify_local_research_answers as qualification


def test_actual_library_harness_excludes_labels_and_keeps_raw_failure(tmp_path, monkeypatch):
    cases = [dict(id='plumbing-a', language='en', mode='answer',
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
            text = ('The synthetic observation lasted 37 minutes.' if len(calls) == 1
                    else 'Температура становила 99 градусів.')
            draft = dict(schema='carr-research-draft/1', status='answer',
                claims=[dict(text=text, evidence=['E1'])], reason='')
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
    for number in (1, 2):
        case_dir = args.output / f'case-{number:02}'
        assert json.loads((case_dir / 'request.json').read_text()) == calls[number - 1]
        assert (case_dir / 'response.json').is_file() and (case_dir / 'draft.txt').is_file()
        assert json.loads((case_dir / 'result.json').read_text()) == report['cases'][number - 1]
    assert (args.output / 'frozen-corpus.json').read_bytes() == fixture.read_bytes()
    assert (args.output / 'frozen-policy.json').read_bytes() == policy.read_bytes()
