"""Qualification plumbing with synthetic responses, not the held-out model cases."""
from argparse import Namespace
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import pytest

from scripts import qualify_local_research_answers as qualification


@pytest.mark.parametrize('positive_mode', ['answer', 'summary'])
def test_actual_library_harness_excludes_expected_labels_and_keeps_raw_failure(tmp_path, monkeypatch, positive_mode):
    cases = [dict(id='plumbing-a', language='en', mode=positive_mode,
        question='How long was the synthetic observation?',
        sources=[dict(id='source-a', title='Plumbing fixture', edition='Recorded edition',
            author='PRIVATE_AUTHOR_SENTINEL', volume='PRIVATE_VOLUME_SENTINEL',
            path='PRIVATE_PATH_SENTINEL', note='PRIVATE_SOURCE_NOTE_SENTINEL',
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
            # Every case must already have its real imported/authenticated
            # source input before even the first model dispatch of a cohort.
            output = Path(qualification._current_test_output)
            setup = json.loads((output / 'source-setup-preflight.json').read_text())
            assert setup['status'] == 'PASS' and setup['model_calls'] == 0
            assert len(setup['cases']) == 2
            assert all((output / row['directory'] / 'input.json').is_file() for row in setup['cases'])
            # The second deliberately unsupported claim must remain a failed
            # result with raw evidence, not be retried or rewritten as abstention.
            text = ('The synthetic observation lasted 37 minutes.' if len(calls) % 2 == 1
                    else 'Температура становила 99 градусів.')
            data = json.loads(wire['messages'][1]['content'])
            draft = dict(schema=qualification.local_answers.SCHEMA, status='answer',
                assessment=dict(parts=[dict(requirement='Requested measurement',
                    evidence=[dict(source_id='E1', span_ids=[data['sources'][0]['spans'][0]['id']])],
                    sufficient=True)], missing=None),
                claims=[dict(text=text, evidence=['E1'], covers=[1])], reason='')
            return json.dumps(dict(model=profile.model, choices=[dict(index=0,
                finish_reason='stop', message=dict(role='assistant', content=json.dumps(draft)))] )).encode()

    monkeypatch.setattr(qualification, 'DirectTransport', SyntheticTransport)
    original_prepare = qualification.prepare_cohort
    def observe_prepare(app, cases, output):
        monkeypatch.setattr(qualification, '_current_test_output', str(output), raising=False)
        return original_prepare(app, cases, output)
    monkeypatch.setattr(qualification, 'prepare_cohort', observe_prepare)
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
    assert all('PRIVATE_' not in str(wire) for wire in calls)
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
        data = json.loads(calls[number - 1]['messages'][1]['content'])
        assert set(data) == {'mode', 'language', 'question', 'sources'}
        source, = data['sources']
        original, = cases[number - 1]['sources']
        assert set(source) == {'id', 'labels', 'spans'}
        assert source['labels'] == dict(title=original['title'], edition=original.get('edition'))
        binding = json.loads((case_dir / 'source-metadata-binding.json').read_text())
        assert binding['schema'] == 'carr-research-fixture-metadata-binding/2'
        assert binding['model_request_metadata_fields'] == ['title', 'edition']
        assert binding['model_calls'] == 0
        assert 'metadata_sent_to_model' not in binding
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


def test_distinct_edition_titles_share_one_declared_work_and_remain_reversible(tmp_path):
    from carr_library.application import LibraryApp
    app = LibraryApp(tmp_path / 'library')
    case = dict(id='distinct-display-titles', language='en', mode='answer',
        question='Compare the two edition limits.', sources=[
            dict(id='edition-a', work='one-declared-work', title='Handbook «Cedar», earlier edition',
                 edition='Earlier', text='The earlier edition specifies a limit of five items.'),
            dict(id='edition-b', work='one-declared-work', title='Handbook "Flint", later edition',
                 edition='Later', text='The later edition specifies a limit of eight items.')])
    frozen = json.dumps(case, ensure_ascii=False, sort_keys=True)
    receipt = tmp_path / 'binding.json'
    selected = qualification.prepare_case(app, case, metadata_receipt=receipt)
    assert json.dumps(case, ensure_ascii=False, sort_keys=True) == frozen
    originals = {row['id']: row for row in case['sources']}
    assert {row.anchor.identity.edition_id for row in selected.sources} == set(originals)
    assert len(selected.sources) == 2
    for row in selected.sources:
        original = originals[row.anchor.identity.edition_id]
        assert row.anchor.quote == original['text']
        assert row.anchor.identity.asset_sha256 == sha256(original['text'].encode()).hexdigest()
        assert row.anchor.metadata.title == 'Synthetic qualification work: one-declared-work'
        assert json.loads(row.anchor.metadata.edition) == dict(
            edition=original['edition'], source_title=original['title'])
    with app.read(selected.workspace) as db:
        assert [tuple(row) for row in db.execute('SELECT id,title FROM catalog_work WHERE workspace=?',
                          (selected.workspace,)).fetchall()] == [
                              ('one-declared-work', 'Synthetic qualification work: one-declared-work')]
        editions = db.execute('SELECT id,work FROM catalog_edition WHERE workspace=? ORDER BY id',
                              (selected.workspace,)).fetchall()
        assert [tuple(row) for row in editions] == [('edition-a', 'one-declared-work'), ('edition-b', 'one-declared-work')]
    binding = json.loads(receipt.read_text())
    assert binding['source_bytes_changed'] is False
    assert binding['declared_work_groups_changed'] is False
    assert binding['schema'] == 'carr-research-fixture-metadata-binding/2'
    assert binding['model_request_metadata_fields'] == ['title', 'edition']
    assert binding['model_calls'] == 0
    assert 'metadata_sent_to_model' not in binding
    assert {row['original_title'] for row in binding['bindings']} == {row['title'] for row in case['sources']}
    for row in binding['bindings']:
        assert row['declared_work_id'] == 'one-declared-work'
        assert json.loads(row['catalog_edition']) == dict(
            edition=row['original_edition'], source_title=row['original_title'])
    wire = json.loads(qualification.local_answers.research_request(selected).text)
    for source, selected_source in zip(wire['sources'], selected.sources):
        assert set(source) == {'id', 'labels', 'spans'}
        assert source['id'] == selected_source.key
        assert source['labels'] == dict(title=selected_source.anchor.metadata.title,
                                       edition=selected_source.anchor.metadata.edition)
        assert ''.join(span['text'] for span in source['spans']) == selected_source.anchor.quote
        assert set(source['labels']) == {'title', 'edition'}
    assert all(field not in json.dumps(wire) for field in
               ('original_title', 'declared_work_id', 'source_sha256', 'workspace', 'topic'))


def test_shared_work_with_identical_titles_keeps_original_metadata(tmp_path):
    from carr_library.application import LibraryApp
    app = LibraryApp(tmp_path / 'library')
    case = dict(id='unchanged-title', language='en', mode='answer', question='Compare editions.', sources=[
        dict(id='same-a', work='same-work', title='Unchanged handbook', edition='A', text='Edition A gives a first limit.'),
        dict(id='same-b', work='same-work', title='Unchanged handbook', edition='B', text='Edition B gives a second limit.')])
    selected = qualification.prepare_case(app, case)
    originals = {row['id']: row for row in case['sources']}
    assert all(row.anchor.metadata.title == 'Unchanged handbook'
               and row.anchor.metadata.edition == originals[row.anchor.identity.edition_id]['edition']
               for row in selected.sources)
    assert all(row['mapping'] == 'UNCHANGED' for row in qualification.source_metadata_bindings(case))


def test_late_cohort_setup_failure_prevents_all_model_dispatches_and_keeps_frozen_bytes(tmp_path, monkeypatch):
    cases = [dict(id='first-ready', language='en', mode='answer', question='What is recorded?',
        sources=[dict(id='ready-source', title='Ready source', text='A short complete synthetic source.')],
        expected_status='answer'),
        dict(id='later-invalid', language='uk', mode='answer', question='Що записано?',
        sources=[dict(id='repeated-id', title='Перше джерело', text='Перший синтетичний запис.'),
                 dict(id='repeated-id', title='Друге джерело', text='Другий синтетичний запис.')],
        expected_status='answer')]
    fixture, policy = tmp_path / 'fixture.json', tmp_path / 'policy.json'
    fixture.write_text(json.dumps(dict(cases=cases), ensure_ascii=False), encoding='utf-8')
    policy.write_text(json.dumps(dict(required_case_count=2, required_languages=['en', 'uk'])), encoding='utf-8')
    calls = []
    class NoDispatchTransport:
        def post(self, *args, **kwargs):
            calls.append(1)
            raise AssertionError('No model request is allowed before complete source setup.')
    monkeypatch.setattr(qualification, 'DirectTransport', NoDispatchTransport)
    source = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    args = Namespace(authorize_local_research=True, fixture=fixture,
        fixture_sha256=sha256(fixture.read_bytes()).hexdigest(), policy=policy,
        policy_sha256=sha256(policy.read_bytes()).hexdigest(), source_commit=source,
        service_sha256=sha256(Path(qualification.local_answers.__file__).read_bytes()).hexdigest(),
        output=tmp_path / 'qualification', endpoint='http://127.0.0.1:18089/v1',
        model='synthetic-no-call', timeout=60)
    report = qualification.run(args)
    assert calls == [] and report['model_calls'] == 0 and report['status'] == 'FAIL'
    assert report['source_setup_preflight'] == 'FAIL'
    assert len(report['cases']) == 2 and all(row['status'] == 'NOT_RUN' and row['model_calls'] == 0 for row in report['cases'])
    assert 'source identity' in report['cases'][1]['error']
    setup = json.loads((args.output / 'source-setup-preflight.json').read_text())
    assert [row['status'] for row in setup['cases']] == ['PASS', 'FAIL']
    assert setup['model_calls'] == 0 and setup['automatic_retry'] is False
    assert not list(args.output.glob('case-*/request.json'))
    assert not list(args.output.glob('case-*/response.json'))
    assert (args.output / 'frozen-corpus.json').read_bytes() == fixture.read_bytes()
    assert (args.output / 'frozen-policy.json').read_bytes() == policy.read_bytes()
