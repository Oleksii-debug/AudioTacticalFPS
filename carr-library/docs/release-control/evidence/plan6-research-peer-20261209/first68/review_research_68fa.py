"""Read retained qualification bytes; never run a model or change an output."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import sys


SOURCE = '68fa7bfe2dccc349f7dd716a4804c95317f804a2'
SERVICE = '1a1554ffff40d5b6feb473a8935003bcdbc058748a551d448453b1e1203cf074'
POLICY = 'e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc'
COHORTS = {
    'regression-v1': 'f1dd6e3d8bb494e42bfe506db154b8642d67f17ce98578e4fcf072ce15666fbb',
    'regression-v2': '4d44aff2eada0a1dbbd60970fa100179680e41816719b1f368c5c0a5baa64945',
    'regression-v3': 'b943fa6d7c8bcb3ebe042e30f1bb72230ce839bf3d7d91e2cea2e966f559d5c2',
    'untouched': '353a7f6dff29e020581d43ed8be059953d65ed4efc098822cbd20f27b2a04980',
}
root, output, source = map(Path, sys.argv[1:])
assert sha256(source.read_bytes()).hexdigest() == SERVICE
tree = ast.parse(source.read_text())
nodes = [node for node in tree.body if
    isinstance(node, ast.FunctionDef) and node.name == 'research_prompt' or
    isinstance(node, ast.Assign) and any(isinstance(name, ast.Name) and name.id in ('SYSTEM', 'SUMMARY_SYSTEM', 'SCHEMA') for name in node.targets)]
scope = {'json': json}
exec(compile(ast.Module(body=nodes, type_ignores=[]), '<frozen static prompt>', 'exec'), scope)
prompt = scope['research_prompt']
read = lambda path: json.loads(path.read_bytes())
main = read(root / 'actual/result.json')
assert main['source_commit'] == SOURCE and main['module_sha256'] == SERVICE
assert main['policy_sha256'] == POLICY and main['automatic_retry'] is False
assert main['first_failed_attempt_replaced'] is False
assert [row['output'] for row in main['cohorts']] == list(COHORTS)
assert main['maximum_model_calls'] == 40 and 0 <= main['model_calls'] <= 40
assert main['model_calls'] == sum(row['result']['model_calls'] for row in main['cohorts'])
assert main['qualifier_sha256'] == 'fe8af78a72da3742fbf1ce0d3538470f6b4ae7e6b8a144e08a398491d5cf4ade'
assert main['frozen_prompt_commit'] == '05a24527e66c6368f1269e797f97c03a8765038f'
assert main['frozen_qualifier_commit'] == 'f5e0a67e8798810a0aa6c2b4637cb742dd6af307'
assert main['selected_component_eligibility_sha256'] == '4f802f25d7c3422b92f662ab50f15a5edb289413e963903d18f24be33768ca8a'
assert [row['role'] for row in main['cohorts']] == ['REGRESSION'] * 3 + ['UNTOUCHED']
prompt_identities = {language: {mode: sha256(prompt(language, mode=mode).encode('utf-8')).hexdigest()
    for mode in ('answer', 'summary')} for language in ('en', 'uk')}
assert main['prompt_sha256_by_language_and_mode'] == prompt_identities
# The original driver may fail its final audit on an undispatched case after timeout.
# Preserve that outcome; independently inspect every available original request below.
report = dict(schema='carr-independent-research-mechanical-audit/1',
    source_commit=SOURCE, service_sha256=SERVICE, policy_sha256=POLICY,
    planned_model_calls=40, model_calls=main['model_calls'], inference_performed_by_reviewer=False,
    original_aggregate_status=main['status'], original_aggregate_errors=main.get('errors', []),
    qualification_role='First frozen68fa actual40, old30 REGRESSION plus independentv4 UNTOUCHED',
    persistence_scope='Saved-note and backup/reopen checks below are exact retained runtime receipts; the artifact contains no backup database for independent database replay.',
    semantic_review='REQUIRED_SEPARATELY_FOR_EVERY_CLAIM_AND_ABSTENTION', cases=[], errors=[])
for folder, corpus_hash in COHORTS.items():
    directory = root / 'actual' / folder
    assert sha256((directory / 'frozen-corpus.json').read_bytes()).hexdigest() == corpus_hash
    assert sha256((directory / 'frozen-policy.json').read_bytes()).hexdigest() == POLICY
    corpus = read(directory / 'frozen-corpus.json')
    cohort = read(directory / 'result.json')
    assert len(corpus['cases']) == len(cohort['cases']) == 10
    assert cohort['model_calls'] == sum(row['model_calls'] for row in cohort['cases']) <= 10
    assert cohort['source_commit'] == SOURCE and cohort['module_sha256'] == SERVICE
    assert cohort['fixture_sha256'] == corpus_hash and cohort['policy_sha256'] == POLICY
    assert cohort['prompt_sha256_by_language_and_mode'] == prompt_identities
    assert cohort['automatic_retry'] is False
    assert cohort['backup_restore'] == 'PASS_WITHOUT_MODEL_CALL'
    expected_originals = {sha256(original['text'].encode('utf-8')).hexdigest()
                          for frozen_case in corpus['cases'] for original in frozen_case['sources']}
    copy_counts = {digest: 0 for digest in expected_originals}
    for retained_folder in ('synthetic-library', 'restored-library', 'research-backup'):
        for retained in (directory / retained_folder).rglob('*.txt'):
            digest = sha256(retained.read_bytes()).hexdigest()
            assert digest in expected_originals, str(retained)
            copy_counts[digest] += 1
    assert all(count == 4 for count in copy_counts.values()), copy_counts
    report.setdefault('retained_original_byte_audits', {})[folder] = dict(
        unique_original_texts=len(expected_originals), retained_copies=sum(copy_counts.values()),
        exact_original_backup_restored_bytes='PASS', backup_database_replay='NOT_AVAILABLE_IN_ARTIFACT')
    for number, frozen in enumerate(corpus['cases'], 1):
        case_dir = directory / f'case-{number:02}'
        row = dict(cohort=folder, case=number, id=frozen['id'], language=frozen['language'],
            mode=frozen['mode'], question=frozen['question'], expected_status=frozen['expected_status'],
            expected_facts=frozen['expected_facts'], frozen_sources=frozen['sources'], errors=[])
        report['cases'].append(row)
        row['result'] = read(case_dir / 'result.json')
        row['input'] = read(case_dir / 'input.json')
        assert row['result'] == cohort['cases'][number - 1]
        if not (case_dir / 'request.json').exists() or not (case_dir / 'response.json').exists():
            row['mechanical_verdict'] = 'UNAVAILABLE_NOT_QUALIFIED'
            row['execution_outcome'] = ('ATTEMPT_WITHOUT_RESPONSE' if row['result']['model_calls'] else 'NOT_RUN')
            row['errors'].append(row['result'].get('error', 'No complete response retained.'))
            report.setdefault('unavailable_slots', []).append(dict(cohort=folder, case=number,
                execution_outcome=row['execution_outcome'], model_calls=row['result']['model_calls']))
            continue
        try:
            selected = read(case_dir / 'input.json')
            request = read(case_dir / 'request.json')
            envelope = read(case_dir / 'response.json')
            result = read(case_dir / 'result.json')
            row['raw_response'] = envelope['choices'][0]['message']['content']
            row['actual'] = actual = json.loads(row['raw_response'])
            row['result'] = result
            row['input'] = selected
            assert result == cohort['cases'][number - 1]
            assert result['id'] == frozen['id'] and result['model_calls'] == 1
            assert selected['question'] == frozen['question'] and selected['mode'] == frozen['mode']
            assert selected['language'] == frozen['language']
            assert len(envelope['choices']) == 1 and envelope['choices'][0]['finish_reason'] == 'stop'
            assert envelope['model'] == request['model'] == cohort['model']
            assert len(request['messages']) == 1 and request['response_format'] == {'type': 'json_object'}
            assert request['stream'] is False
            prefix = prompt(frozen['language'], mode=frozen['mode'])
            wire = request['messages'][0]['content']
            assert wire.startswith(prefix)
            payload = json.loads(wire[len(prefix):])
            assert payload == dict(mode=selected['mode'], language=selected['language'], question=selected['question'],
                sources=[dict(id=source['key'], text=source['anchor']['quote']) for source in selected['sources']])
            assert result['prompt_sha256'] == sha256(prefix.encode()).hexdigest()
            assert set(actual) == {'schema', 'status', 'reason', 'claims'}
            assert actual['schema'] == 'carr-research-draft/1'
            assert actual['status'] in {'answer', 'abstain'}
            assert (bool(actual['claims']) and actual['reason'] == '') if actual['status'] == 'answer' else (
                actual['claims'] == [] and isinstance(actual['reason'], str) and actual['reason'].strip())
            sources = {source['key']: source for source in selected['sources']}
            originals = {source['id']: source for source in frozen['sources']}
            assert len(sources) == len(originals) == len(selected['sources'])
            assert {source['anchor']['identity']['edition_id'] for source in sources.values()} == set(originals)
            for source_row in sources.values():
                anchor = source_row['anchor']
                original = originals[anchor['identity']['edition_id']]
                original_hash = sha256(original['text'].encode()).hexdigest()
                assert anchor['quote'] == original['text']
                assert anchor['start'] == 0 and anchor['end'] == anchor['raw_length'] == len(original['text'])
                assert anchor['raw_sha256'] == anchor['identity']['asset_sha256'] == original_hash
                assert anchor['identity']['workspace'] == selected['workspace']
                assert anchor['metadata']['title'] == original['title']
                assert len(anchor['identity']['revision']) == len(source_row['evidence_checksum']) == 64
            for claim in actual['claims']:
                assert set(claim) == {'text', 'evidence'}
                assert claim['evidence'] and set(claim['evidence']) <= set(sources)
            draft = read(case_dir / 'draft.json')
            assert draft['input'] == selected
            assert draft['claims'] == actual['claims'] and draft['reason'] == actual['reason']
            assert draft['status'] == actual['status'] and draft['model'] == envelope['model']
            assert draft['operation_id'] == result['operation_id'] and draft['request_sha256'] == result['request_sha256']
            rendered = (case_dir / 'draft.txt').read_text(encoding='utf-8')
            assert ('згенероване судження, не перевірена цитата' if frozen['language'] == 'uk' else
                    'generated reasoning, not a verified quotation') in rendered
            for index, claim in enumerate(actual['claims'], 1):
                assert f"{index}. {claim['text']} [{', '.join(claim['evidence'])}]" in rendered
            cited = {key for claim in actual['claims'] for key in claim['evidence']}
            for key, source_row in sources.items():
                if actual['status'] == 'answer' and key not in cited:
                    continue
                anchor = source_row['anchor']
                assert json.dumps(anchor['quote'], ensure_ascii=False) in rendered
                assert anchor['metadata']['title'] in rendered
                assert (f"edition={anchor['identity']['edition_id']}; revision={anchor['identity']['revision']}; "
                        f"raw-sha256={anchor['raw_sha256']}; offsets=[{anchor['start']},{anchor['end']})") in rendered
            assert result['source_identity_checks'] == 'PASS' and result['original_bytes_unchanged'] is True
            assert result['notebook_reopen'] == 'PASS_WITHOUT_MODEL_CALL' and result['saved_note_id']
            row['mechanical_verdict'] = 'PASS'
        except Exception as error:
            row['mechanical_verdict'] = 'FAIL'
            row['errors'].append(type(error).__name__ + ': ' + str(error))
            report['errors'].append(f"{folder}/{number}: {type(error).__name__}: {error}")
report['complete_draft_mechanical_checks'] = dict(
    passed=sum(row['mechanical_verdict'] == 'PASS' for row in report['cases']),
    failed=sum(row['mechanical_verdict'] == 'FAIL' for row in report['cases']))
report['mechanical_verdict'] = ('FAIL' if report['errors'] else
    'INCOMPLETE' if report.get('unavailable_slots') else 'PASS')
report['acceptance_scope'] = 'Mechanical checks cannot establish requested-fact entailment. Missing execution never qualifies.'
output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps(dict(output=str(output), mechanical_verdict=report['mechanical_verdict'],
    cases=len(report['cases']), errors=report['errors']), ensure_ascii=False, indent=2))
