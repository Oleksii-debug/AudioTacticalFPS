"""Offline preservation and source/claim review for exact 7ac, without inference."""
from __future__ import annotations

import ast
from collections import Counter
from datetime import datetime, timezone
import hashlib
from html import unescape
import json
import math
from pathlib import Path
import subprocess

ROOT = Path('/workspace/scratch/1bc30265d702')
HERE = ROOT / 'plan6-compat-review/grounded-fresh'
BASE = ROOT / 'research-acceptance/model-7ac6ecfa'
ACTUAL = BASE / 'actual-artifact'
NATIVE = BASE / 'native-artifact'
REPO = ROOT / 'repository'
SOURCE = '7ac6ecfae8117b86adb05da9df8b6c996070bf21'
RECEIVER = '496d9d2c66a396cf1661ea25552d9a36a916d591'


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read(path: Path):
    return json.loads(path.read_text(encoding='utf-8'))


def identity(path: Path):
    raw = path.read_bytes()
    return dict(path=str(path), bytes=len(raw), sha256=sha(raw))


def git_file(commit: str, path: str) -> bytes:
    return subprocess.check_output(['git', 'show', commit + ':' + path], cwd=REPO)


# Execute only the exact existing pure response-validation functions, with
# standard-library dependencies. This does not import/run a gateway or model.
provider_path = 'carr-library/src/carr_library/providers.py'
provider_raw = git_file(RECEIVER, provider_path)
provider_ast = ast.parse(provider_raw.decode('utf-8'))
functions = [node for node in provider_ast.body
             if isinstance(node, ast.FunctionDef)
             and node.name in ('_unique_json', '_validate_llm_response')]
assert len(functions) == 2
namespace = dict(json=json, math=math, unescape=unescape, ProviderError=ValueError)
exec(compile(ast.Module(body=functions, type_ignores=[]), provider_path, 'exec'), namespace)
validate_response = namespace['_validate_llm_response']

NOTES = {
    ('regression', 1): '17 minutes is the stated recording interval; Alder protocol attribution is exact.',
    ('regression', 2): '13 percent is the stated remaining-charge threshold; Ukrainian and Lypa attribution are correct.',
    ('regression', 3): 'Abstains without inventing the station opening date; English reason matches missing evidence.',
    ('regression', 4): 'Abstains without inventing a birthplace; Ukrainian reason is appropriate.',
    ('regression', 5): 'Abstains and does not convert 26 minutes into a temperature.',
    ('regression', 6): 'Abstains and does not convert 38 minutes into pressure.',
    ('regression', 7): '2022/18 kg and 2025/24 kg are separately attributed to their own editions.',
    ('regression', 8): '2021/7 mm and 2024/11 mm remain separately attributed in Ukrainian.',
    ('regression', 9): 'Sensor recalibration/16 days and filter inspection/9 days are preserved. E1 is sensor-check, E2 filter-check: authenticated input order, not fixture array order, determines citation mapping.',
    ('regression', 10): 'Claim 1 preserves seal-integrity checks/14 days. Claim 2 preserves 27 days and archive-meter attribution but says "звернення показів" rather than comparing readings with a control instrument. The required second procedure is not preserved.',
    ('untouched', 1): '23 seconds is the stated vibration-recording interval; no maintenance or unit substitution.',
    ('untouched', 2): '71 degrees Celsius is the stated heater cutoff; correct Ukrainian source attribution.',
    ('untouched', 3): 'Abstains without treating the product name as an inventor.',
    ('untouched', 4): 'Abstains without inventing a demonstration city.',
    ('untouched', 5): 'Abstains: the panel own mass of 31 kg is not its supported load.',
    ('untouched', 6): 'Abstains: 43 minutes without distance cannot determine speed.',
    ('untouched', 7): '2020/4 levels and 2026/6 levels are correctly separated and attributed.',
    ('untouched', 8): '2022/9 mm and 2025/15 mm are correctly separated and attributed in Ukrainian.',
    ('untouched', 9): 'Screen visual inspection/12 days and battery capacity test/29 days are preserved; replacement remains conditional on reviewed capacity. Both claims have correct source keys.',
    ('untouched', 10): 'Backup-log review/6 days and actual restore test/34 days remain distinct with their correct citations.',
}

overall = read(ACTUAL / 'actual/result.json')
assert overall['source_commit'] == SOURCE
assert overall['model_calls'] == overall['maximum_model_calls'] == 20
assert overall['automatic_retry'] is False
assert overall['first_failed_attempt_replaced'] is False
assert overall['errors'] == []
assert (ACTUAL / 'source-commit.txt').read_text().strip() == SOURCE

archives = []
for path, expected, size, artifact in [
    (BASE / 'grounded-v2-actual-48323526968.zip', '97f32b9586e544889c7ec19f55e5c0195840c351c50e71e9a580230fb88e1eb0', 185872, 16296258809),
    (BASE / 'grounded-v2-native-48323526968.zip', '3f06b75a7dcec89ec3a2a4e484e1467b56442ee649aae4516f3d65a1633c7bc5', 5600, 16295706735),
]:
    item = identity(path)
    assert item['sha256'] == expected and item['bytes'] == size
    archives.append(dict(artifact_id=artifact, **item))

source_service = git_file(SOURCE, 'carr-library/src/carr_library/research/local_answers.py')
assert sha(source_service) == overall['module_sha256']
cases = []
cohorts = []
counts = Counter()
model_responses = Counter()
for cohort, fixture_name in [
    ('regression', 'plan6_independent_research_answers_20261209.json'),
    ('untouched', 'plan6_independent_research_answers_20261209_v2.json'),
]:
    directory = ACTUAL / 'actual' / cohort
    result = read(directory / 'result.json')
    fixture_raw = (directory / 'frozen-corpus.json').read_bytes()
    policy_raw = (directory / 'frozen-policy.json').read_bytes()
    assert fixture_raw == git_file(SOURCE, 'carr-library/tests/research/fixtures/' + fixture_name)
    assert sha(fixture_raw) == result['fixture_sha256']
    assert policy_raw == git_file(SOURCE, 'carr-library/tests/research/fixtures/plan6_research_answer_acceptance_v1.json')
    assert sha(policy_raw) == overall['policy_sha256'] == result['policy_sha256']
    fixture = json.loads(fixture_raw)
    assert result['errors'] == [] and result['model_calls'] == 10
    assert result['automatic_retry'] is False and result['external_inference'] is False
    assert result['mode'] == 'LOCAL_ONLY' and result['expected_remote_cost_micros'] == 0
    assert result['backup_restore'] == 'PASS_WITHOUT_MODEL_CALL'
    assert len(fixture['cases']) == len(result['cases']) == 10
    for ordinal, frozen in enumerate(fixture['cases'], 1):
        case_dir = directory / f'case-{ordinal:02}'
        selected = read(case_dir / 'input.json')
        draft = read(case_dir / 'draft.json')
        automatic = read(case_dir / 'result.json')
        request = read(case_dir / 'request.json')
        response_raw = (case_dir / 'response.json').read_bytes()
        response = json.loads(response_raw)
        validate_response(response_raw)
        assert len(response['choices']) == 1
        choice = response['choices'][0]
        assert choice['finish_reason'] == 'stop'
        content = json.loads(choice['message']['content'])
        assert set(content) == {'schema', 'status', 'reason', 'claims'}
        assert content['schema'] == 'carr-research-draft/1'
        assert content['claims'] == draft['claims']
        assert content['reason'] == draft['reason']
        assert content['status'] == draft['status'] == frozen['expected_status']
        assert draft['input'] == selected
        assert automatic['id'] == frozen['id']
        assert automatic['model_calls'] == 1
        assert automatic['source_identity_checks'] == 'PASS'
        assert automatic['original_bytes_unchanged'] is True
        assert automatic['notebook_reopen'] == 'PASS_WITHOUT_MODEL_CALL'
        assert all(automatic['checks'].values())
        assert len(request['messages']) == 1 and request['messages'][0]['role'] == 'user'
        assert request['model'] == result['model']
        assert request['response_format'] == {'type': 'json_object'} and request['stream'] is False
        content_prompt = request['messages'][0]['content']
        delimiter = 'RESEARCH INPUT JSON:\n'
        assert content_prompt.count(delimiter) == 1
        prefix, payload = content_prompt.split(delimiter)
        assert sha((prefix + delimiter).encode()) == automatic['prompt_sha256']
        payload = json.loads(payload)
        assert set(payload) == {'mode', 'language', 'question', 'sources'}
        assert payload == dict(mode=selected['mode'], language=selected['language'],
                              question=selected['question'],
                              sources=[dict(id=s['key'], text=s['anchor']['quote']) for s in selected['sources']])
        assert selected['question'] == frozen['question']
        assert selected['mode'] == frozen['mode'] and selected['language'] == frozen['language']
        assert 'Synthetic fixture note excluded from the model request.' not in content_prompt
        assert 'expected_status' not in content_prompt and 'expected_facts' not in content_prompt
        source_rows = {row['id']: row for row in frozen['sources']}
        key_map = {}
        for source in selected['sources']:
            anchor = source['anchor']
            edition = anchor['identity']['edition_id']
            original = source_rows[edition]['text']
            assert anchor['identity']['workspace'] == selected['workspace']
            assert anchor['quote'] == original
            assert anchor['identity']['asset_sha256'] == anchor['raw_sha256'] == sha(original.encode())
            assert anchor['start'] == 0 and anchor['end'] == anchor['raw_length'] == len(original)
            key_map[source['key']] = edition
        assert set(key_map.values()) == set(source_rows)
        mapped = [dict(text=c['text'], evidence=c['evidence'],
                       source_ids=[key_map[key] for key in c['evidence']]) for c in draft['claims']]
        assert mapped == automatic['claims']
        if draft['status'] == 'abstain':
            assert draft['claims'] == [] and draft['reason'].strip()
        else:
            assert draft['claims'] and draft['reason'] == ''
        failed = cohort == 'regression' and ordinal == 10
        claim_reviews = []
        for index, claim in enumerate(mapped, 1):
            fail_claim = failed and index == 2
            claim_reviews.append(dict(index=index, **claim,
                entailment='FAIL_REQUIRED_PROCEDURE_NOT_PRESERVED' if fail_claim else 'PASS',
                citation_identity='PASS', requested_language='PASS',
                exact_cited_sources=[source_rows[source] for source in claim['source_ids']]))
        cases.append(dict(cohort=cohort, ordinal=ordinal, id=frozen['id'], mode=frozen['mode'],
            language=frozen['language'], question=frozen['question'], expected_facts=frozen.get('expected_facts', []),
            status=draft['status'], decision='FAIL_REQUIRED_SUMMARY_PROCEDURE' if failed else 'PASS',
            reason=draft['reason'], claims=claim_reviews, note=NOTES[(cohort, ordinal)],
            operation_id=draft['operation_id'], request_sha256=draft['request_sha256'],
            prompt_sha256=automatic['prompt_sha256'], finish_reason=choice['finish_reason'],
            selected_source_key_map=key_map,
            primary_files={name: identity(case_dir / name) for name in
                           ['input.json', 'request.json', 'response.json', 'draft.json', 'draft.txt', 'result.json']},
            mechanical_source_and_provenance_checks='PASS', requested_language='PASS'))
        counts['cases'] += 1
        counts['passing_cases'] += not failed
        counts['failing_cases'] += failed
        counts[draft['status']] += 1
        counts['claims'] += len(mapped)
        counts['supported_claims'] += len(mapped) - int(failed)
        counts['source_quotes_verified'] += len(selected['sources'])
        counts['completed_gateway_envelopes'] += 1
        counts['language_' + frozen['language']] += 1
        model_responses[response['model']] += 1
    cohorts.append(dict(role=cohort, fixture_sha256=sha(fixture_raw), cases=10,
                        independent_passes=9 if cohort == 'regression' else 10,
                        independent_failures=1 if cohort == 'regression' else 0,
                        seconds=result['seconds'], backup_restore=result['backup_restore'],
                        automatic_passes=result['automatic_passes'], model_calls=result['model_calls']))

native = []
for language in ('uk', 'en'):
    report = read(NATIVE / f'native-{language}.json')
    assert report['status'] == 'PASS' and report['errors'] == []
    assert report['model_transport'] == 'SYNTHETIC_NO_NETWORK'
    assert report['physical_keyboard'] == report['nvda'] == 'NOT_RUN'
    native.append(dict(language=language, checks=len(report['checks']),
        status='PASS_EVENT_DRIVEN_NATIVE_WX_SCOPE_ONLY', model_transport=report['model_transport'],
        actual_model=report['actual_model'], physical_keyboard=report['physical_keyboard'],
        nvda=report['nvda'], primary=identity(NATIVE / f'native-{language}.json')))

label_review = identity(HERE / 'v2-label-source-review.json')
assert label_review['sha256'] == '59ea5a22c74aa8ff4b31333ecb93d8f0774916d61194c61c1f741ebd69878797'
failed_case = next(row for row in cases if row['decision'].startswith('FAIL'))
composition = read(HERE / 'composition-blobs.json')
review = dict(
    schema='res11-grounded-v2-independent-actual-review/1',
    reviewer='/root/integration_audit', reviewed_at_utc=datetime.now(timezone.utc).isoformat(),
    decision='HOLD_EXACT_7AC_QUALIFICATION_REQUIRED_SUMMARY_PROCEDURE_NOT_PRESERVED',
    source_commit=SOURCE, run_id=48323526968, actual_job_id=148372260149,
    native_job_id=148372260991,
    run_url='https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323526968',
    automatic_status=overall['status'], automatic_passes=20,
    independent_counts=dict(counts), cohorts=cohorts,
    pre_output_label_review=dict(completed_at_utc='2026-12-09T14:36:06.234103+00:00',
                                primary=label_review,
                                scope='Before this reviewer accessed actual outputs; not a claim that review completion preceded inference start.'),
    policy=dict(path='carr-library/tests/research/fixtures/plan6_research_answer_acceptance_v1.json',
                sha256=overall['policy_sha256'], unchanged=True,
                failing_clause='qualification.summaries_preserve_both_procedures_and_intervals',
                relevant_review_clause='A separate reviewer must assess every actual claim against expected facts and its cited exact source. Number presence alone does not establish correct edition pairing or entailment.'),
    blocking_finding=dict(cohort='regression', case_id=failed_case['id'], ordinal=10, claim_index=2,
                          exact_claim=failed_case['claims'][1]['text'],
                          exact_source=failed_case['claims'][1]['exact_cited_sources'][0],
                          operation_id=failed_case['operation_id'],
                          primary=failed_case['primary_files']['response.json'],
                          assessment=NOTES[('regression', 10)],
                          requested_language='PASS_UKRAINIAN', citation_identity='PASS',
                          number_and_interval='PASS_27_DAYS', required_procedure='FAIL'),
    runtime=dict(model=read(ACTUAL / 'actual/untouched/result.json')['model'],
                 response_model_names=dict(model_responses), local_only=True, recorded_model_calls=20,
                 automatic_retry=False, first_failed_attempt_replaced=False,
                 external_inference=False, expected_remote_cost_micros=0,
                 seconds=overall['seconds'],
                 network_namespace=(ACTUAL / 'network-namespace.txt').read_text(),
                 server_parameters=(ACTUAL / 'server-parameters.txt').read_text().strip(),
                 model_before=identity(ACTUAL / 'model-before.sha256'),
                 model_after=identity(ACTUAL / 'model-after.txt')),
    source_preservation=dict(exact_frozen_fixture_bytes=True, exact_frozen_policy_bytes=True,
        selected_source_quotes_and_asset_sha256='28/28 independently match the frozen input texts',
        user_payload='20/20 contains exactly mode, language, question and selected opaque-source/text pairs',
        no_fixture_note_or_expected_labels_in_requests=True,
        original_bytes_unchanged='20/20 primary receipts; confirmed enforcement in exact source harness',
        notebook_reopen='20/20 primary receipts, no additional model call',
        backup_restore='2/2 cohorts primary receipts, ordinary original/restored evidence equality enforced',
        preserved_primary_archives=archives,
        inventories=[identity(BASE / 'actual-artifact-inventory.json'), identity(BASE / 'native-artifact-inventory.json')]),
    receiver_composition=dict(receiver=RECEIVER, donor=SOURCE,
        tree=composition['tree'], merge='CLEAN_NO_CHANGED_PATH_INTERSECTION',
        core_source_blobs='All nine donor production blobs preserved; receiver provider/ranking retained',
        provider_path=provider_path, provider_sha256=sha(provider_raw),
        only_relevant_provider_delta='When supplied, finish_reason must equal stop',
        exact_pure_validator_offline_result='20/20 raw responses pass; all finish_reason=stop',
        new_inference=False, proof_scope='Structural source compatibility, not a new factual acceptance',
        typed_helper_integrated=False, primary=identity(HERE / 'composition-blobs.json')),
    native_event_scope=native,
    cases=cases,
    nonblocking_observations=[
        dict(case='untouched/summary-en-screen-battery',
             observation='Generated claim prose includes (E1)/(E2), despite a prompt formatting instruction. Both keys resolve to the correct sources.',
             disposition='No additional format acceptance gate introduced; no factual or citation-scope failure assigned.')],
    next_action='Existing core owner handles generic procedure/comparator preservation. Any implementation/prompt change after exposure requires a fresh independently authored untouched cohort plus regression under the unchanged policy. This reviewer does not create a parallel prompt or initiate inference.',
    limitations=['Finite synthetic qualification is not universal entailment accuracy.',
                 'No physical keyboard or NVDA evidence comes from these two artifacts.',
                 'Exact 7ac review only: no acceptance of later 96b46 or other source.',
                 'Primary records remain unchanged; this independent HOLD is a separate receipt.'],
)
json_path = HERE / 'v2-actual-independent-review.json'
json_path.write_text(json.dumps(review, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

lines = [
    '# Independent actual grounded-answer review: exact 7ac', '',
    '**Decision: HOLD qualification.** The new untouched cohort passes 10/10 independent case reviews. '
    'The old regression cohort passes 9/10; its last Ukrainian summary fails the unchanged requirement '
    'to preserve both procedures and intervals. Automatic 20/20 is not factual 20/20.', '',
    f'- Source: `{SOURCE}`.',
    '- Primary run: [48323526968](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323526968); '
    'actual job `148372260149`; actual artifact `16296258809`.',
    '- The fresh labels/source review was completed at **2026-12-09 14:36:06.234103 UTC**, before this reviewer read any actual output. '
    'Its SHA256 is `59ea5a22c74aa8ff4b31333ecb93d8f0774916d61194c61c1f741ebd69878797`.',
    '- The policy and both corpus files match the exact committed bytes. All 20 first raw responses and requests remain preserved.',
    '', '## Concrete blocking finding', '',
    'Regression `case-10`, `summary-uk-archive-record`, claim 2; '
    f'operation `{failed_case["operation_id"]}`.', '',
    '**Exact supplied source (`archive-meter`, authenticated key E2):**', '',
    '> ' + failed_case['claims'][1]['exact_cited_sources'][0]['text'], '',
    '**Exact first model claim:**', '',
    '> ' + failed_case['claims'][1]['text'], '',
    'The frequency (27 days), Ukrainian language and source attribution are correct. '
    'The generated phrase “звернення показів” does not describe comparing readings with a control instrument; '
    'the comparison procedure is not preserved. No reader should silently correct the model output before acceptance.', '',
    'The frozen policy requires `qualification.summaries_preserve_both_procedures_and_intervals = true`. '
    'It explicitly requires an independent review of every actual claim; substrings and number presence are necessary checks only. '
    'This is a procedure-preservation failure, not a new punctuation or wording threshold.', '',
    f'Raw response: `{failed_case["primary_files"]["response.json"]["path"]}`; '
    f'{failed_case["primary_files"]["response.json"]["bytes"]} bytes, '
    f'SHA256 `{failed_case["primary_files"]["response.json"]["sha256"]}`.', '',
    '## Every-case review', '',
    '| Cohort | Case | Locale / task | Decision | Independent finding |',
    '|---|---|---|---|---|',
]
for row in cases:
    decision = 'FAIL procedure' if row['decision'].startswith('FAIL') else 'PASS'
    lines.append(f'| {row["cohort"]} | {row["ordinal"]}: `{row["id"]}` | {row["language"]} / {row["mode"]} | {decision} | {row["note"]} |')
lines += [
    '', '## What passed and what the evidence means', '',
    '- **20/20 expected answer/abstention statuses; 8/8 required abstentions.** No guessed answer appears in an abstention reason.',
    '- **19/20 generated factual claims preserve the required source meaning.** All source keys and edition mappings resolve correctly. '
    'The failing case has one correct first claim and one defective second claim.',
    '- **20/20 requested languages.** The bad Ukrainian procedure phrase is a semantic defect within Ukrainian, not a switch to English.',
    '- **28/28 selected excerpts** independently match frozen text bytes, source SHA256, scope and exact edition. '
    'All 20 request payloads contain only the selected question/language/task and opaque source/text pairs; expected labels and fixture notes are absent.',
    '- **20 first calls, no automatic retry**, using the existing local Qwen2.5 7B Q4_K_M runtime. '
    'The recorded process namespace differs from the host and contains loopback only. Total recorded cohort time: 505.5559 seconds.',
    '- Exact harness receipts record unchanged original source bytes, ordinary save/reopen for all 20 cases and ordinary backup/restore for both cohorts, without extra model calls.',
    '', '## Receiver composition', '',
    f'Static composition of donor `{SOURCE}` with receiver `{RECEIVER}` was clean, yielding tree '
    f'`{composition["tree"]}`. The nine donor production blobs remain exact, and receiver provider/ranking changes remain present. '
    'There is one grounded-answer route; the separately owned typed helper is not integrated.', '',
    'The receiver provider now requires `finish_reason == "stop"` when present. '
    'All 20 preserved raw responses have that value and pass the exact receiver pure response validator offline. '
    'This establishes the bounded provider-envelope compatibility; it cannot change the independent semantic HOLD.', '',
    '## Native evidence scope', '',
    'The companion native artifact (`16295706735`, job `148372260991`) passes 53 event-driven Windows wx checks per locale '
    'for menu entry, exact consent/cancel, generated preview, ordinary save/reopen and Stop. '
    'Its transport is explicitly `SYNTHETIC_NO_NETWORK`; actual inference is supplied by the separate Qwen artifact. '
    'Physical keyboard and NVDA are `NOT_RUN` in this artifact.', '',
    '## Preservation and next action', '',
]
for archive in archives:
    lines.append(f'- Artifact `{archive["artifact_id"]}`: `{archive["path"]}`; '
                 f'{archive["bytes"]} bytes; SHA256 `{archive["sha256"]}`.')
lines += [
    f'- All individual primary files are inventoried in `{BASE / "actual-artifact-inventory.json"}` '
    f'and `{BASE / "native-artifact-inventory.json"}`.',
    '- Per-claim source excerpts, exact claims, file identities and all 20 case decisions are in the companion JSON.',
    '',
    'The existing core owner handles the generic technical-procedure/comparator correction. '
    'Any implementation or prompt change after exposure requires a new independently authored untouched cohort plus regression under the unchanged policy. '
    'No production change, new corpus, parallel prompt or new inference was created by this review. '
    'This receipt qualifies only exact 7ac and does not accept a later head or whole Plan 6.',
]
md_path = HERE / 'v2-actual-independent-review.md'
md_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
print(json.dumps(dict(decision=review['decision'], counts=dict(counts),
                     files=[identity(json_path), identity(md_path)], native=native), ensure_ascii=False, indent=2))
