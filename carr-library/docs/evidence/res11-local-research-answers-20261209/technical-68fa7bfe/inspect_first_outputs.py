"""Verify retained first-run bytes and prepare every actual claim for reading.

This program makes no model/network calls and does not decide entailment.
Run only against the downloaded, hash-checked artifact from the named run.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

COMMIT = '68fa7bfe2dccc349f7dd716a4804c95317f804a2'
SERVICE_SHA = '1a1554ffff40d5b6feb473a8935003bcdbc058748a551d448453b1e1203cf074'
POLICY_SHA = 'e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc'
COHORTS = (
    ('REGRESSION', 'regression-v1', 'f1dd6e3d8bb494e42bfe506db154b8642d67f17ce98578e4fcf072ce15666fbb'),
    ('REGRESSION', 'regression-v2', '4d44aff2eada0a1dbbd60970fa100179680e41816719b1f368c5c0a5baa64945'),
    ('REGRESSION', 'regression-v3', 'b943fa6d7c8bcb3ebe042e30f1bb72230ce839bf3d7d91e2cea2e966f559d5c2'),
    ('UNTOUCHED', 'untouched', '353a7f6dff29e020581d43ed8be059953d65ed4efc098822cbd20f27b2a04980'),
)
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', required=True, type=Path)
parser.add_argument('--artifact', required=True, type=Path)
parser.add_argument('--output', required=True, type=Path)
args = parser.parse_args()
source = args.source.resolve(strict=True)
artifact = args.artifact.resolve(strict=True)
sys.path[:0] = [str(source / 'carr-library/src'), str(source / 'carr-library')]
from carr_library.citations.anchors import Anchor, Identity, Locator, Metadata, format_citation
from carr_library.providers import ProviderProfile
from carr_library.research import local_answers as service


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def git(*parts):
    return subprocess.check_output(['git', *parts], cwd=source).decode().strip()


assert git('rev-parse', 'HEAD') == COMMIT
assert digest(Path(service.__file__)) == SERVICE_SHA
assert (artifact / 'source-commit.txt').read_text().strip() == COMMIT
assert (artifact / 'product-tree.txt').read_text().strip() == git('rev-parse', 'HEAD:carr-library')
aggregate = read(artifact / 'actual/result.json')
assert aggregate['source_commit'] == COMMIT
assert aggregate['module_sha256'] == SERVICE_SHA
assert aggregate['policy_sha256'] == POLICY_SHA
assert aggregate['maximum_model_calls'] == 40
assert aggregate['qualifier_sha256'] == 'fe8af78a72da3742fbf1ce0d3538470f6b4ae7e6b8a144e08a398491d5cf4ade'
assert aggregate['frozen_prompt_commit'] == '05a24527e66c6368f1269e797f97c03a8765038f'
assert aggregate['frozen_qualifier_commit'] == 'f5e0a67e8798810a0aa6c2b4637cb742dd6af307'
assert aggregate['selected_component_eligibility_sha256'] == '4f802f25d7c3422b92f662ab50f15a5edb289413e963903d18f24be33768ca8a'
expected_prompts = {language: {mode: sha256(service.research_prompt(language, mode).encode()).hexdigest()
    for mode in ('answer','summary')} for language in ('en','uk')}
assert aggregate['prompt_sha256_by_language_and_mode'] == expected_prompts
assert aggregate['automatic_retry'] is False
assert aggregate['first_failed_attempt_replaced'] is False
assert aggregate['independent_claim_review'] == 'PENDING'
assert [(c['role'], c['output']) for c in aggregate['cohorts']] == [(r, p) for r, p, _ in COHORTS]

profile = ProviderProfile('qualified-public-qwen', 'Existing approved local Qwen',
    'openai-compatible', 'http://127.0.0.1:18089/v1',
    'qwen2.5-7b-instruct-q4_k_m', ('llm',), local=True)
materials, operations = [], set()
wire_count = response_count = draft_count = 0
cohort_receipts = []
recovery_receipts = []
for role, name, frozen_hash in COHORTS:
    root = artifact / 'actual' / name
    fixture = read(root / 'frozen-corpus.json')
    primary = read(root / 'result.json')
    assert primary == next(c['result'] for c in aggregate['cohorts'] if c['output'] == name)
    assert digest(root / 'frozen-corpus.json') == frozen_hash == primary['fixture_sha256']
    assert digest(root / 'frozen-policy.json') == POLICY_SHA == primary['policy_sha256']
    assert primary['source_commit'] == COMMIT and primary['module_sha256'] == SERVICE_SHA
    assert primary['prompt_sha256_by_language_and_mode'] == expected_prompts
    assert primary['mode'] == 'LOCAL_ONLY' and primary['external_inference'] is False
    assert primary['automatic_retry'] is False and primary['independent_claim_review'] == 'PENDING'
    assert primary['expected_remote_cost_micros'] == 0
    assert len(fixture['cases']) == len(primary['cases']) == 10
    cohort_receipts.append(dict(role=role, output=name, fixture_sha256=frozen_hash,
        model_calls=primary['model_calls'], automatic_passes=primary['automatic_passes'],
        primary_status=primary['status'], backup_restore=primary.get('backup_restore'),
        primary_report_sha256=digest(root / 'result.json')))
    for ordinal, case in enumerate(fixture['cases'], 1):
        directory = root / ('case-' + str(ordinal).zfill(2))
        result = read(directory / 'result.json')
        assert result == primary['cases'][ordinal - 1]
        assert result['id'] == case['id']
        assert result['model_calls'] in (0, 1)
        material = dict(cohort=name, ordinal=ordinal, id=case['id'], mode=case['mode'],
            language=case['language'], question=case['question'], expected_status=case['expected_status'],
            expected_facts=case['expected_facts'], primary_status=result['status'],
            primary_error=result.get('error'), model_calls=result['model_calls'],
            notebook_reopen=result.get('notebook_reopen'), original_bytes_unchanged=result.get('original_bytes_unchanged'),
            saved_note_id=result.get('saved_note_id'), independent_semantic_review='PENDING',
            file_sha256={p.name:digest(p) for p in sorted(directory.iterdir()) if p.is_file()})
        input_path = directory / 'input.json'
        if not input_path.exists():
            material['integrity'] = 'NO_PREPARED_INPUT_RETAINED'
            materials.append(material)
            continue
        data = read(input_path)
        originals = {s['id']:s for s in case['sources']}
        sources = []
        for s in data['sources']:
            a = s['anchor']
            original = originals[a['identity']['edition_id']]
            assert a['identity']['workspace'] == data['workspace']
            assert a['quote'] == original['text'] and a['metadata']['title'] == original['title']
            assert sha256(original['text'].encode()).hexdigest() == a['raw_sha256'] == a['identity']['asset_sha256']
            assert a['start'] == 0 and a['end'] == a['raw_length'] == len(original['text'])
            anchor = Anchor(**{**a, 'identity':Identity(**a['identity']),
                'locator':Locator.from_persisted(**a['locator']), 'metadata':Metadata(**a['metadata'])})
            sources.append(service.ResearchSource(s['key'], s['evidence_id'], s['evidence_checksum'], anchor))
        selected = service.ResearchInput(**{**data, 'sources':tuple(sources)})
        assert selected.question == case['question'] and selected.mode == case['mode']
        assert selected.language == case['language']
        assert {s.anchor.identity.edition_id for s in sources} == set(originals)
        by_key = {s.key:s.anchor.identity.edition_id for s in sources}
        material['sources'] = [dict(key=s.key, id=s.anchor.identity.edition_id,
            title=s.anchor.metadata.title, quote=s.anchor.quote, raw_sha256=s.anchor.raw_sha256,
            evidence_id=s.evidence_id, evidence_checksum=s.evidence_checksum,
            revision=s.anchor.identity.revision, citation=format_citation(s.anchor)) for s in sources]
        if (directory / 'request.json').exists():
            wire_count += 1
            request = service.research_request(selected)
            wire = read(directory / 'request.json')
            assert wire == {'messages':[{'role':'user','content':request.text}],
                'model':profile.model, 'response_format':{'type':'json_object'}, 'stream':False}
            assert 'Synthetic fixture note excluded from the model request.' not in request.text
            material['private_fixture_note_excluded_from_exact_request'] = True
            assert request.fingerprint(profile) == result['request_sha256']
            assert sha256(service.research_prompt(selected.language, selected.mode).encode()).hexdigest() == result['prompt_sha256']
            operation = result['operation_id']
            assert operation not in operations
            operations.add(operation)
            material['request_binding'] = 'PASS_EXACT_SOURCE_ONLY_REQUEST_AND_FINGERPRINT'
        response_path = directory / 'response.json'
        parsed = None
        if response_path.exists():
            response_count += 1
            response = read(response_path)
            assert response['model'] == profile.model
            assert response['system_fingerprint'] == 'b6000-4762ad73'
            assert len(response['choices']) == 1
            choice = response['choices'][0]
            raw_text = choice['message']['content']
            material['finish_reason'] = choice['finish_reason']
            material['raw_model_text'] = raw_text
            try:
                envelope_text = service._proposal_text(response_path.read_bytes(), expected_model=profile.model)
                assert envelope_text == raw_text
                material['response_envelope'] = 'PASS_EXACT_GENERATION_ENVELOPE'
                parsed = service._parse(envelope_text, selected)
            except Exception as exc:
                material['strict_parse'] = dict(status='FAIL',error=type(exc).__name__+': '+str(exc))
            else:
                status, claims, reason = parsed
                material['strict_parse'] = dict(status='PASS',draft_status=status,reason=reason)
                material['claims'] = [dict(text=c.text,evidence=list(c.evidence),
                    source_ids=[by_key[k] for k in c.evidence]) for c in claims]
        if (directory / 'draft.json').exists():
            draft_count += 1
            draft_data = read(directory / 'draft.json')
            assert draft_data['input'] == data and parsed is not None
            status, claims, reason = parsed
            assert draft_data['status'] == status and draft_data['reason'] == reason
            assert draft_data['claims'] == [dict(text=c.text,evidence=list(c.evidence)) for c in claims]
            assert draft_data['request_sha256'] == result['request_sha256']
            assert draft_data['operation_id'] == result['operation_id']
            draft = service.ResearchDraft(**{**draft_data,'input':selected,'claims':claims})
            rendered = service.render_research(draft)
            assert rendered == (directory / 'draft.txt').read_text()
            cited = {key for c in claims for key in c.evidence} if status == 'answer' else set(by_key)
            for s in sources:
                if s.key in cited:
                    assert s.key + ': ' + format_citation(s.anchor) in rendered
                    assert json.dumps(s.anchor.quote,ensure_ascii=False) in rendered
            assert result['claims'] == material['claims']
            material['draft_and_original_citation_render_binding'] = 'PASS_BYTE_IDENTICAL'
        material['integrity'] = 'PASS_FOR_RETAINED_BYTES'
        materials.append(material)

    manifest_path = root / 'research-backup/manifest.json'
    if manifest_path.exists():
        manifest = read(manifest_path)
        original_assets = {sha256(s['text'].encode()).hexdigest():s['text'].encode()
            for case in fixture['cases'] for s in case['sources']}
        assert {a['sha256'] for a in manifest['assets']} == set(original_assets)
        compared = 0
        for asset in manifest['assets']:
            expected = original_assets[asset['sha256']]
            assert asset['filename'] == asset['sha256'] + '.txt'
            assert len(expected) == asset['size_bytes'] and asset['mime'] == 'text/plain'
            for folder in ('synthetic-library', 'research-backup', 'restored-library'):
                path = root / folder / 'originals' / asset['filename']
                assert path.read_bytes() == expected
                compared += 1
        recovery_receipts.append(dict(cohort=name, source_assets=len(original_assets),
            original_backup_restored_asset_comparisons=compared,
            all_asset_bytes='MATCH_FROZEN_CORPUS', backup_manifest_sha256=digest(manifest_path),
            runtime_saved_row_equality=primary.get('backup_restore'),
            runtime_saved_reopened_cases=sum(c.get('notebook_reopen') == 'PASS_WITHOUT_MODEL_CALL' for c in primary['cases']),
            database_sha256_recorded_in_manifest=manifest['database']['sha256'],
            retained_database_file=(root/'research-backup'/manifest['database']['filename']).exists()))

posts = [line for line in (artifact / 'server.log').read_text().splitlines()
         if 'request: POST /v1/chat/completions ' in line]
server_cancellations = [line for line in (artifact / 'server.log').read_text().splitlines()
                        if 'cancel_tasks: cancel task' in line]
assert sum(c['model_calls'] for c in cohort_receipts) == aggregate['model_calls']
assert wire_count == aggregate['model_calls']
assert response_count <= wire_count <= 40
assert len(materials) == 40
assert digest(Path(service.__file__)) == SERVICE_SHA
args.output.mkdir(parents=True,exist_ok=False)
summary = dict(schema='first-output-technical-integrity/1', status='PASS_RETAINED_BYTE_BINDINGS',
    commit=COMMIT, repository_tree=git('rev-parse','HEAD^{tree}'), product_tree=git('rev-parse','HEAD:carr-library'),
    workflow_run=48346277655, job=148454131335, source_module_sha256=SERVICE_SHA,
    primary_report_sha256=digest(artifact/'actual/result.json'),
    primary_status=aggregate['status'], model_calls=aggregate['model_calls'],
    retained_requests=wire_count, retained_responses=response_count, retained_drafts=draft_count,
    server_post_log_entries=len(posts), server_logged_http_statuses=[line.rsplit(' ',1)[-1] for line in posts],
    server_cancellation_lines=server_cancellations,
    server_log_scope='A logged HTTP status is not proof of completed generation; only retained response envelopes are counted as responses.',
    independent_semantic_review='PENDING', review_model_calls=0,
    reviewer_scope='Prompt implementer performs retained byte/runtime verification only; semantic acceptance is assigned to another agent.',
    cohorts=cohort_receipts, cases=materials, recovery=recovery_receipts,
    restore_scope='Primary exact-source harness reopens saved notes and compares all original/restored evidence rows through ordinary LibraryApp.evidence. This verifier checks retained source/request/render bytes; it does not recreate the external inference or restore execution.',
    artifact_files_sha256={str(p.relative_to(artifact)):digest(p) for p in sorted(artifact.rglob('*')) if p.is_file()})
(args.output/'integrity.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
(args.output/'review-material.jsonl').write_text(''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in materials))
print(json.dumps({k:summary[k] for k in ('status','commit','model_calls','retained_requests','retained_responses','retained_drafts','server_post_log_entries','independent_semantic_review')}))
