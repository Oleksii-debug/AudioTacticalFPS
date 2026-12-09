"""Read-only evidence verifier for the first 215ce247 actual-model artifact.

No product import, inference, transport, retry, or source mutation is performed.
Semantic acceptance is deliberately left to a separate claim-by-claim review.
"""
import ast
import hashlib
import json
from pathlib import Path
import re
from types import SimpleNamespace

BASE = Path(__file__).resolve().parent
FIXED = BASE / 'fixed-inputs'
COMMIT = '215ce2472ab832bf9443faa9c63ebde521c9c23d'
RUN = 48333768624
JOB = 148409054303
MODEL = 'qwen2.5-7b-instruct-q4_k_m'
SERVICE = '2d6fa91fc8d7f91fa6ada826ab4b76163676f2c4506cba555b75e20a10680c31'
POLICY = 'e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc'
COHORTS = [
    ('regression-v1', 'v1', 'REGRESSION', 'f1dd6e3d8bb494e42bfe506db154b8642d67f17ce98578e4fcf072ce15666fbb'),
    ('regression-v2', 'v2', 'REGRESSION', '4d44aff2eada0a1dbbd60970fa100179680e41816719b1f368c5c0a5baa64945'),
    ('untouched', 'v3', 'UNTOUCHED', 'b943fa6d7c8bcb3ebe042e30f1bb72230ce839bf3d7d91e2cea2e966f559d5c2'),
]
checks = []


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def check(scope, name, actual, expected=True):
    passed = type(actual) is type(expected) and actual == expected
    checks.append(dict(scope=scope, check=name, passed=passed, actual=actual, expected=expected))
    return passed


def no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON object key: ' + key)
        result[key] = value
    return result


def read_json(path):
    raw = path.read_bytes()
    if len(raw) > 16 * 1024 * 1024:
        raise ValueError('Oversized evidence JSON: ' + str(path))
    return json.loads(raw, object_pairs_hook=no_duplicates)


def objects(value):
    if isinstance(value, dict):
        return SimpleNamespace(**{key: objects(item) for key, item in value.items()})
    if isinstance(value, list):
        return [objects(item) for item in value]
    return value


def citation(anchor):
    m = anchor.metadata
    fields = [m.author or 'Unknown author', m.title or 'Unknown title']
    if m.volume:
        fields.append('vol. ' + m.volume)
    fields.append('edition ' + (m.edition or 'unknown'))
    loc = anchor.locator
    if loc.kind != 'logical_segment' or loc.printed is not None or loc.verified:
        raise ValueError('Unexpected locator in synthetic text evidence')
    fields.append(f'Segment {loc.index} (unpaginated)')
    return ', '.join(fields)


# Compile only two reviewed pure formatting functions, not the product module.
source = (FIXED / 'service.py').read_bytes()
check('fixed-inputs', 'service_sha256', sha(source), SERVICE)
tree = ast.parse(source.decode('utf-8'))
constants = {}
for node in tree.body:
    if isinstance(node, ast.Assign):
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id in ('SYSTEM', 'SCHEMA'):
                constants[target.id] = ast.literal_eval(node.value)
pure = [node for node in tree.body if isinstance(node, ast.FunctionDef)
        and node.name in ('research_prompt', 'render_research')]
context = dict(json=json, format_citation=citation, **constants)
exec(compile(ast.Module(body=pure, type_ignores=[]), '<frozen-pure-formatting>', 'exec'), context)
prompt = context['research_prompt']
render = context['render_research']

artifact_root = BASE / 'original-artifact'
roots = [path.parent.parent for path in artifact_root.rglob('result.json') if path.parent.name == 'actual']
if len(roots) != 1:
    raise SystemExit('Expected exactly one actual/result.json in original artifact')
root = roots[0]
overall = read_json(root / 'actual/result.json')
check('bundle', 'source_commit', overall.get('source_commit'), COMMIT)
check('bundle', 'service_sha256', overall.get('module_sha256'), SERVICE)
check('bundle', 'policy_sha256', overall.get('policy_sha256'), POLICY)
check('bundle', 'automatic_retry', overall.get('automatic_retry'), False)
check('bundle', 'first_failed_attempt_replaced', overall.get('first_failed_attempt_replaced'), False)
check('bundle', 'maximum_model_calls', overall.get('maximum_model_calls'), 30)
check('bundle', 'independent_review_was_pending', overall.get('independent_claim_review'), 'PENDING')
check('bundle', 'cohort_order', [r.get('output') for r in overall.get('cohorts', [])], [r[0] for r in COHORTS])
check('bundle', 'cohort_roles', [r.get('role') for r in overall.get('cohorts', [])], [r[2] for r in COHORTS])
check('bundle', 'source_commit_file', (root / 'source-commit.txt').read_text().strip(), COMMIT)

profile = dict(id='qualified-public-qwen', name='Existing approved local Qwen',
    provider='openai-compatible', endpoint='http://127.0.0.1:18089/v1', model=MODEL,
    capabilities=['llm'], credential_ref=None, local=True)
profile_hash = sha(canonical(profile).encode())
all_workspaces, all_topics, all_operations = [], [], []
case_inventory, packets = [], {}

for output, version, role, corpus_sha in COHORTS:
    directory = root / 'actual' / output
    fixture_raw = (FIXED / (version + '.json')).read_bytes()
    fixture = json.loads(fixture_raw)
    check(output, 'fixed_corpus_sha256', sha(fixture_raw), corpus_sha)
    packets[version] = []
    missing_cohort = [name for name in ('frozen-corpus.json', 'frozen-policy.json', 'result.json')
                      if not (directory / name).is_file()]
    check(output, 'required_cohort_files_present', missing_cohort, [])
    if missing_cohort:
        packets[version] = [dict(cohort=version, role=role, case_id=case['id'],
            requested_language=case['language'], mode=case['mode'], question=case['question'],
            sources=case['sources'], expected_status=case['expected_status'], expected_facts=case['expected_facts'],
            actual_evidence_missing=missing_cohort) for case in fixture['cases']]
        continue
    check(output, 'artifact_frozen_corpus_exact', (directory / 'frozen-corpus.json').read_bytes(), fixture_raw)
    check(output, 'artifact_frozen_policy_sha256', sha((directory / 'frozen-policy.json').read_bytes()), POLICY)
    result = read_json(directory / 'result.json')
    bundled = next((r.get('result') for r in overall.get('cohorts', []) if r.get('output') == output), None)
    check(output, 'bundle_result_matches_cohort_file', result == bundled)
    for key, expected in [('source_commit', COMMIT), ('module_sha256', SERVICE), ('fixture_sha256', corpus_sha),
                          ('policy_sha256', POLICY), ('mode', 'LOCAL_ONLY'), ('model', MODEL),
                          ('external_inference', False), ('model_download', False), ('automatic_retry', False),
                          ('expected_remote_cost_micros', 0), ('model_calls', 10),
                          ('backup_restore', 'PASS_WITHOUT_MODEL_CALL')]:
        check(output, key, result.get(key), expected)
    check(output, 'case_order', [c.get('id') for c in result.get('cases', [])], [c['id'] for c in fixture['cases']])
    check(output, 'case_count', len(result.get('cases', [])), 10)
    check(output, 'prompt_hashes', result.get('prompt_sha256_by_language'),
          {lang: sha(prompt(lang).encode()) for lang in ('en', 'uk')})
    for index, case in enumerate(fixture['cases'], 1):
        scope = output + '/' + case['id']
        case_dir = directory / f'case-{index:02}'
        files = {path.name: sha(path.read_bytes()) for path in case_dir.iterdir() if path.is_file()} if case_dir.is_dir() else {}
        missing_case = [name for name in ('result.json', 'input.json', 'request.json', 'response.json')
                        if name not in files]
        check(scope, 'required_case_files_present', missing_case, [])
        if missing_case:
            packets[version].append(dict(cohort=version, role=role, case_index=index, case_id=case['id'],
                requested_language=case['language'], mode=case['mode'], question=case['question'],
                sources=case['sources'], expected_status=case['expected_status'], expected_facts=case['expected_facts'],
                actual_evidence_missing=missing_case, artifact_hashes=files,
                recorded_result=read_json(case_dir / 'result.json') if 'result.json' in files else None))
            case_inventory.append(dict(cohort=version, case_id=case['id'], files=files))
            continue
        record = read_json(case_dir / 'result.json')
        check(scope, 'case_result_matches_cohort_file', index <= len(result['cases'])
              and record == result['cases'][index - 1])
        check(scope, 'exactly_one_call', record.get('model_calls'), 1)
        check(scope, 'case_identity', record.get('id'), case['id'])
        check(scope, 'requested_language_record', record.get('language'), case['language'])
        selected = read_json(case_dir / 'input.json')
        all_workspaces.append(selected['workspace'])
        all_topics.append(selected['topic'])
        for key in ('question', 'mode', 'language'):
            check(scope, 'input_' + key, selected.get(key), case[key])
        expected_sources = {item['id']: item for item in case['sources']}
        mapping = {}
        check(scope, 'selected_source_count', len(selected['sources']), len(expected_sources))
        for item in selected['sources']:
            key, anchor = item['key'], item['anchor']
            identity = anchor['identity']
            eid = identity['edition_id']
            check(scope, 'opaque_key_unique_' + key, key not in mapping)
            mapping[key] = eid
            check(scope, 'source_belongs_to_case_' + key, eid in expected_sources)
            if eid not in expected_sources:
                continue
            expected_source = expected_sources[eid]
            text = expected_source['text']
            text_sha = sha(text.encode())
            for name, actual, expected in [
                ('workspace', identity['workspace'], selected['workspace']),
                ('asset_sha256', identity['asset_sha256'], text_sha),
                ('raw_sha256', anchor['raw_sha256'], text_sha),
                ('raw_length', anchor['raw_length'], len(text)),
                ('start', anchor['start'], 0), ('end', anchor['end'], len(text)),
                ('quote', anchor['quote'], text),
                ('title', anchor['metadata']['title'], expected_source['title']),
                ('locator_kind', anchor['locator']['kind'], 'logical_segment'),
                ('locator_index', anchor['locator']['index'], 1),
                ('printed_page', anchor['locator']['printed'], None),
                ('printed_page_verified', anchor['locator']['verified'], False),
            ]:
                check(scope, key + '_' + name, actual, expected)
            check(scope, key + '_evidence_checksum_shape', bool(re.fullmatch('[a-f0-9]{64}', item['evidence_checksum'])))
        check(scope, 'selected_sources_exact', sorted(mapping.values()), sorted(expected_sources))
        request = read_json(case_dir / 'request.json')
        document = dict(mode=selected['mode'], language=selected['language'], question=selected['question'],
                        sources=[dict(id=s['key'], text=s['anchor']['quote']) for s in selected['sources']])
        expected_prompt = prompt(case['language']) + canonical(document)
        expected_request = dict(model=MODEL, messages=[dict(role='user', content=expected_prompt)],
                                stream=False, response_format=dict(type='json_object'))
        check(scope, 'wire_request_exact_no_extra_context', request == expected_request)
        request_data = dict(capability='llm', text=expected_prompt, voice=None, duration_seconds=None,
                            response_format='json_object')
        request_hash = sha(canonical(dict(profile=profile_hash, request=request_data)).encode())
        check(scope, 'request_fingerprint', record.get('request_sha256'), request_hash)
        check(scope, 'prompt_fingerprint', record.get('prompt_sha256'), sha(prompt(case['language']).encode()))
        response = read_json(case_dir / 'response.json')
        check(scope, 'response_model', response.get('model'), MODEL)
        check(scope, 'single_response_choice', len(response.get('choices', [])), 1)
        choice = response['choices'][0]
        generated = choice['message']['content']
        packet = dict(cohort=version, role=role, case_index=index, case_id=case['id'],
            requested_language=case['language'], mode=case['mode'], question=case['question'],
            sources=case['sources'], expected_status=case['expected_status'], expected_facts=case['expected_facts'],
            opaque_to_source=mapping, raw_generated_content=generated,
            automatic_case_status=record.get('status'), automatic_error=record.get('error'),
            finish_reason=choice.get('finish_reason'), artifact_hashes=files)
        try:
            answer = json.loads(generated, object_pairs_hook=no_duplicates)
            packet['actual_answer'] = answer
        except (ValueError, TypeError) as exc:
            packet['actual_parse_error'] = str(exc)
            answer = None
        if (case_dir / 'draft.json').exists():
            draft = read_json(case_dir / 'draft.json')
            check(scope, 'draft_input_exact', draft['input'] == selected)
            check(scope, 'draft_matches_raw_answer', answer == dict(schema=constants['SCHEMA'],
                status=draft['status'], reason=draft['reason'], claims=draft['claims']))
            check(scope, 'draft_model', draft['model'], MODEL)
            check(scope, 'draft_request_fingerprint', draft['request_sha256'], request_hash)
            check(scope, 'draft_operation_id', draft['operation_id'], record.get('operation_id'))
            all_operations.append(draft['operation_id'])
            for claim_number, claim in enumerate(draft['claims'], 1):
                check(scope, 'claim_refs_resolve_' + str(claim_number), bool(claim['evidence'])
                    and len(set(claim['evidence'])) == len(claim['evidence'])
                    and all(key in mapping for key in claim['evidence']))
            expected_claims = [dict(text=c['text'], evidence=c['evidence'],
                source_ids=[mapping[key] for key in c['evidence']]) for c in draft['claims']]
            check(scope, 'result_claims_match_draft', record.get('claims'), expected_claims)
            check(scope, 'rendered_draft_exact', (case_dir / 'draft.txt').read_text(encoding='utf-8'), render(objects(draft)))
            packet['claims_with_source_ids'] = expected_claims
            for field, expected in [('source_identity_checks', 'PASS'), ('original_bytes_unchanged', True),
                                    ('notebook_reopen', 'PASS_WITHOUT_MODEL_CALL')]:
                check(scope, 'runtime_record_' + field, record.get(field), expected)
        else:
            check(scope, 'draft_present', False)
        packets[version].append(packet)
        case_inventory.append(dict(cohort=version, case_id=case['id'], files=files))

for field, values in [('workspaces', all_workspaces), ('topics', all_topics), ('operations', all_operations)]:
    check('isolation', field + '_count', len(values), 30)
    check('isolation', field + '_unique', len(set(values)), len(values))
check('bundle', 'request_file_count', len(list((root / 'actual').glob('*/case-*/request.json'))), 30)
check('bundle', 'response_file_count', len(list((root / 'actual').glob('*/case-*/response.json'))), 30)

# Keep compact identity diagnostics; never replace the untouched source artifact.
for row in checks:
    for key in ('actual', 'expected'):
        value = row[key]
        if isinstance(value, bytes):
            row[key] = dict(bytes=len(value), sha256=sha(value))
        elif isinstance(value, str) and len(value) > 300:
            row[key] = dict(characters=len(value), sha256=sha(value.encode()))
report = dict(schema='plan6-first-actual-structural-review/1', source_commit=COMMIT, run_id=RUN, job_id=JOB,
    semantic_acceptance='PENDING_INDEPENDENT_CLAIM_REVIEW', artifact_root=str(root),
    automatic_status_as_recorded=overall.get('status'), model_calls_as_recorded=overall.get('model_calls'),
    check_count=len(checks), passed_checks=sum(row['passed'] for row in checks),
    failures=[row for row in checks if not row['passed']], checks=checks, case_inventory=case_inventory)
(BASE / 'structural-review.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
for version, data in packets.items():
    (BASE / ('claim-review-packet-' + version + '.json')).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps({key:report[key] for key in ('source_commit','run_id','job_id','automatic_status_as_recorded',
    'model_calls_as_recorded','check_count','passed_checks','failures','semantic_acceptance')}, ensure_ascii=False, indent=2))
