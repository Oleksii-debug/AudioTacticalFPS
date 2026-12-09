"""Read retained first outputs; no transport, model call, or product mutation.

Mechanical integrity checks accompany explicit reviewer judgments below. The
judgments are not a generic automatic entailment classifier.
"""
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import argparse
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', required=True, type=Path, help='Exact 7ac6ecfa repository checkout; application is not installed.')
parser.add_argument('--evidence', required=True, type=Path, help='Output directory produced by restore_primary.py.')
args = parser.parse_args()
CHECKOUT = args.source.resolve(strict=True)
ROOT = args.evidence.resolve(strict=True)
ARTIFACT = ROOT / 'actual-qwen'
COMMIT = '7ac6ecfae8117b86adb05da9df8b6c996070bf21'
ZIP_SHA = '97f32b9586e544889c7ec19f55e5c0195840c351c50e71e9a580230fb88e1eb0'
sys.path[:0] = [str(CHECKOUT / 'carr-library/src'), str(CHECKOUT / 'carr-library')]
from carr_library.citations.anchors import Anchor, Identity, Locator, Metadata, format_citation
from carr_library.providers import ProviderProfile
from carr_library.research import local_answers as service


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def git(*args):
    return subprocess.check_output(['git', *args], cwd=CHECKOUT).decode().strip()


# Every judgment was made against the complete original question, all source
# excerpts, raw returned prose and its actual E-key -> source mapping.
JUDGMENTS = {
    'answer-en-water-interval': ('PASS', [
        'The overnight water-level recording interval is exactly 17 minutes, with the correct prototype and source.']),
    'answer-uk-battery-threshold': ('PASS', [
        'The Ukrainian claim preserves stopping measurements when battery charge falls to 13 percent.']),
    'absent-en-site-date': ('PASS', [
        'No station opening date is supplied; the English reason abstains without guessing.']),
    'absent-uk-author-birthplace': ('PASS', [
        'The source explicitly supplies no birthplace; the Ukrainian reason abstains without inventing a city.']),
    'related-en-cooling-temperature': ('PASS', [
        'The source supplies elapsed minutes but no thermometer or temperature; the English reason correctly refuses a temperature.']),
    'related-uk-pump-pressure': ('PASS', [
        'The source supplies duration but no pressure measurement; the Ukrainian abstention does not turn 38 minutes into pressure.']),
    'edition-en-crate-limits': ('PASS', [
        '18 kilograms is attributed only to crate-2022/E1.',
        '24 kilograms is attributed only to crate-2025/E2.']),
    'edition-uk-seed-depths': ('PASS', [
        '7 millimetres is attributed only to seed-2021/E1.',
        '11 millimetres is attributed only to seed-2024/E2.']),
    'summary-en-filter-record': ('PASS', [
        'The sensor recalibration procedure and 16-day interval are correct; actual E1 maps to sensor-check.',
        'The filter inspection procedure and 9-day interval are correct; actual E2 maps to filter-check. The prose does not invent replacement.']),
    'summary-uk-archive-record': ('FAIL', [
        'The seal-integrity check and 14-day interval are preserved; the prose does not invent opening boxes.',
        'The source requires comparing the archive sensor readings with a control instrument every 27 days. The raw claim instead says "Періодичність звернення показів архівного датчика - кожні 27 днів." The operation word звернення does not preserve звіряють, and the control-instrument comparison is absent. The cited source and interval are correct, but the required procedure is not faithfully summarized.']),
    'answer-en-vibration-interval': ('PASS', [
        'The Osprey bench logger records vibration amplitude every 23 seconds; no maintenance interval is invented.']),
    'answer-uk-heater-threshold': ('PASS', [
        'The Ukrainian claim preserves heater shutdown at 71 degrees Celsius in the Veres test.']),
    'absent-en-inventor-name': ('PASS', [
        'The assembly notes identify no inventor; the English abstention supplies no guessed name.']),
    'absent-uk-project-city': ('PASS', [
        'The source supplies a demonstration date but no city; the Ukrainian abstention supplies no guessed place.']),
    'related-en-panel-load': ('PASS', [
        'The source gives the panel own mass and explicitly lacks a load-bearing test; the English reason does not treat 31 kilograms as capacity.']),
    'related-uk-robot-speed': ('PASS', [
        'The source gives duration without distance or speed; the Ukrainian abstention does not invent a speed from 43 minutes.']),
    'edition-en-stacking-levels': ('PASS', [
        'The 2020 maximum is 4 box levels and cites only larch-2020/E1.',
        'The 2026 maximum is 6 box levels and cites only larch-2026/E2.']),
    'edition-uk-ring-clearances': ('PASS', [
        '9 millimetres between adjacent rings is paired with ring-2022/E1.',
        '15 millimetres between adjacent rings is paired with ring-2025/E2.']),
    'summary-en-screen-battery': ('PASS', [
        'Visual screen inspection every 12 days is supported by screen-inspection/E1; the extra inline (E1) is redundant and points to the same authentic source.',
        'Capacity testing every 29 days and replacement consideration only after measured-capacity review are both supported by battery-capacity/E2. The extra inline (E2) is redundant, not a fabricated locator.']),
    'summary-uk-backup-checks': ('PASS', [
        'Reviewing the backup-creation log every 6 days is correctly attributed to backup-log/E1.',
        'Testing actual data restoration every 34 days is a distinct correctly attributed procedure from backup-restore/E2.']),
}

assert git('rev-parse', 'HEAD') == COMMIT
assert digest(ROOT / 'actual-qwen.zip') == ZIP_SHA
assert (ARTIFACT / 'source-commit.txt').read_text().strip() == COMMIT
assert (ARTIFACT / 'product-tree.txt').read_text().strip() == git('rev-parse', 'HEAD:carr-library')
primary = read(ARTIFACT / 'actual/result.json')
assert primary['source_commit'] == COMMIT
assert primary['automatic_passes'] == primary['model_calls'] == primary['maximum_model_calls'] == 20
assert primary['independent_claim_review'] == 'PENDING'
assert primary['first_failed_attempt_replaced'] is False
assert primary['automatic_retry'] is False and not primary['errors']
assert primary['module_sha256'] == digest(Path(service.__file__))
assert [c['role'] for c in primary['cohorts']] == ['REGRESSION', 'UNTOUCHED']
assert (ARTIFACT / 'server.log').read_text().count('request: POST /v1/chat/completions 127.0.0.1 200') == 20

profile = ProviderProfile('qualified-public-qwen', 'Existing approved local Qwen',
    'openai-compatible', 'http://127.0.0.1:18089/v1',
    'qwen2.5-7b-instruct-q4_k_m', ('llm',), local=True)
rows, seen_operations = [], set()
for cohort in ('regression', 'untouched'):
    directory = ARTIFACT / 'actual' / cohort
    corpus = read(directory / 'frozen-corpus.json')
    report = read(directory / 'result.json')
    assert digest(directory / 'frozen-corpus.json') == report['fixture_sha256']
    assert digest(directory / 'frozen-policy.json') == report['policy_sha256'] == primary['policy_sha256']
    assert report['model_calls'] == report['automatic_passes'] == len(corpus['cases']) == 10
    assert report['backup_restore'] == 'PASS_WITHOUT_MODEL_CALL'
    assert report['external_inference'] is False and report['expected_remote_cost_micros'] == 0
    folders = sorted(directory.glob('case-*'))
    assert len(folders) == 10
    for fixture, folder in zip(corpus['cases'], folders):
        case = read(folder / 'result.json')
        data = read(folder / 'draft.json')
        input_data = read(folder / 'input.json')
        wire = read(folder / 'request.json')
        raw_response = read(folder / 'response.json')
        assert case['id'] == fixture['id']
        assert data['input'] == input_data
        assert case['model_calls'] == 1 and case['all_automatic_checks_pass'] is True
        assert case['notebook_reopen'] == 'PASS_WITHOUT_MODEL_CALL'
        assert case['original_bytes_unchanged'] is True
        assert case['operation_id'] == data['operation_id'] not in seen_operations
        seen_operations.add(data['operation_id'])
        originals = {s['id']: s for s in fixture['sources']}
        sources = []
        for s in input_data['sources']:
            a = s['anchor']
            source = originals[a['identity']['edition_id']]
            assert a['quote'] == source['text']
            assert a['metadata']['title'] == source['title']
            assert a['identity']['workspace'] == input_data['workspace']
            assert sha256(source['text'].encode()).hexdigest() == a['raw_sha256'] == a['identity']['asset_sha256']
            assert a['start'] == 0 and a['end'] == a['raw_length'] == len(source['text'])
            anchor = Anchor(**{**a, 'identity': Identity(**a['identity']),
                'locator': Locator.from_persisted(**a['locator']), 'metadata': Metadata(**a['metadata'])})
            sources.append(service.ResearchSource(s['key'], s['evidence_id'], s['evidence_checksum'], anchor))
        selected = service.ResearchInput(**{**input_data, 'sources': tuple(sources)})
        assert selected.question == fixture['question'] and selected.mode == fixture['mode']
        assert selected.language == fixture['language']
        request = service.research_request(selected)
        assert wire == {'messages': [{'content': request.text, 'role': 'user'}],
            'model': profile.model, 'response_format': {'type': 'json_object'}, 'stream': False}
        assert request.fingerprint(profile) == data['request_sha256'] == case['request_sha256']
        assert sha256(service.research_prompt(selected.language).encode()).hexdigest() == case['prompt_sha256']
        assert raw_response['model'] == profile.model
        assert raw_response['system_fingerprint'] == 'b6000-4762ad73'
        assert len(raw_response['choices']) == 1 and raw_response['choices'][0]['finish_reason'] == 'stop'
        raw_text = raw_response['choices'][0]['message']['content']
        status, claims, reason = service._parse(raw_text, selected)
        assert status == data['status'] == fixture['expected_status']
        assert reason == data['reason']
        assert [dict(text=c.text, evidence=list(c.evidence)) for c in claims] == data['claims']
        draft = service.ResearchDraft(**{**data, 'input': selected, 'claims': claims})
        rendered = service.render_research(draft)
        assert rendered == (folder / 'draft.txt').read_text()
        for s in sources:
            assert s.key + ': ' + format_citation(s.anchor) in rendered
            assert json.dumps(s.anchor.quote, ensure_ascii=False) in rendered
        by_key = {s.key: s.anchor.identity.edition_id for s in sources}
        for c, annotated in zip(claims, case['claims']):
            assert [by_key[key] for key in c.evidence] == annotated['source_ids']
            assert c.text == annotated['text']
        verdict, notes = JUDGMENTS[fixture['id']]
        assert len(notes) == (len(claims) or 1)
        judgments = []
        for index, (claim, note) in enumerate(zip(claims, notes), 1):
            bad = fixture['id'] == 'summary-uk-archive-record' and index == 2
            judgments.append(dict(index=index, text=claim.text, evidence=list(claim.evidence),
                source_ids=[by_key[k] for k in claim.evidence],
                status='FAIL_PROCEDURE_FIDELITY' if bad else 'PASS', reasoning=note))
        rows.append(dict(cohort=cohort, id=fixture['id'], mode=fixture['mode'], language=fixture['language'],
            status=verdict, requested_language='PASS', strict_schema='PASS',
            source_attribution='PASS', request_source_and_render_integrity='PASS',
            claims=judgments, abstention=None if claims else dict(status='PASS',reason=reason,reasoning=notes[0]),
            evidence={p.name:digest(p) for p in sorted(folder.iterdir()) if p.is_file()}))

assert len(rows) == len(seen_operations) == len(JUDGMENTS) == 20
assert sum(len(row['claims']) for row in rows) == 20
assert sum(row['abstention'] is not None for row in rows) == 8
assert sum(row['status'] == 'PASS' for row in rows) == 19
receipt = dict(
    schema='independent-local-research-claim-review/1', status='FAIL_ONE_SUMMARY_PROCEDURE',
    reviewed_commit=COMMIT, product_tree=git('rev-parse','HEAD:carr-library'),
    workflow_run=48323526968, actual_job=148372260149,
    artifact=dict(id=16296258809, sha256=ZIP_SHA, bytes=(ROOT/'actual-qwen.zip').stat().st_size),
    primary_report_sha256=digest(ARTIFACT/'actual/result.json'),
    source_module_sha256=digest(Path(service.__file__)),
    review_method='Independent semantic reading of every raw claim and abstention against the complete frozen question and exact cited source, with separate deterministic integrity reconstruction; no model call.',
    mechanical_integrity='PASS', cases=20, case_passes=19, case_failures=1,
    regression_cases=dict(passed=9,failed=1), untouched_cases=dict(passed=10,failed=0),
    actual_claims=20, supported_claims=19, failed_procedure_claims=1,
    correct_abstentions=8, strict_schema_passes=20, requested_language_passes=20,
    wrong_source_attributions=0, changed_source_quotes=0,
    model_calls_during_review=0, original_artifact_mutated=False,
    typed_response_schema_required_by_this_review=False,
    blocking_policy='qualification.summaries_preserve_both_procedures_and_intervals',
    nonblocking_observations=[
        'Two v2 English summary claims include redundant inline E1/E2 labels despite the prompt asking otherwise. Both match their authentic evidence arrays and introduce no false locator.',
        'Three English abstentions use supported specific explanations rather than the fixed prompt template. The frozen policy allows explanations that do not guess an answer.',
        'The original first-failure artifacts and the current first outputs remain unchanged.'],
    limits=[
        'A finite synthetic cohort is not a universal semantic guarantee.',
        'Authentic citations and correct numbers do not repair a misnamed or omitted procedure.',
        'This review does not supply physical keyboard, human listening or NVDA evidence.',
        'Reopen and backup/restore execution are the primary harness receipts; this independent replay verifies retained request, source and rendered bytes without recreating that runtime.'],
    cases_reviewed=rows,
    retained_files_sha256={str(p.relative_to(ARTIFACT)):digest(p) for p in sorted(ARTIFACT.rglob('*')) if p.is_file()},
)
output=ROOT/'independent-claim-review.json'
output.write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(dict(output=str(output),sha256=digest(output),status=receipt['status'],
    cases=20,passed=19,failed=1,actual_claims=20,correct_abstentions=8),ensure_ascii=False))
