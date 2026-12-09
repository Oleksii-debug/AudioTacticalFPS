"""Independent arithmetic and primary-evidence verification, without inference.

This program does not import any product, harness, model or test module. The
frozen raw fixtures and first-run rows are the only inputs to its metric math.
It preserves the failed qualification; successful verification is not a quality
PASS. All source reads use the exact fbd Git object, never a later checkout.
"""
import ast
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parent
RAW = ROOT / 'first-fbd-model-48336969841'
SNAPSHOT = ROOT / 'frozen-source'
FIXTURES = SNAPSHOT / 'carr-library/tests/search/fixtures'
REPO = ROOT.parents[1] / 'library-routes-reconcile'
SOURCE = 'fbdc1acd77f3a06b0eebe250e11ef81342609e3a'
REVIEWED_AT_UTC = '2026-12-09T16:00:27Z'
RUN = 48336969841
NATIVE_JOB = 148424536320
K = 5


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        assert key not in result, ('duplicate JSON key', key)
        result[key] = value
    return result


def invalid_constant(value):
    raise AssertionError(('non-finite JSON value', value))


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'),
                      object_pairs_hook=unique, parse_constant=invalid_constant)


def identity(path):
    data = path.read_bytes()
    return {'path': str(path.relative_to(ROOT)), 'bytes': len(data), 'sha256': sha(data)}


def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO)


def blob(path):
    return git('show', SOURCE + ':' + path)


def same(actual, expected, path='root'):
    if isinstance(expected, dict):
        assert isinstance(actual, dict) and actual.keys() == expected.keys(), ('keys', path)
        for key in expected:
            same(actual[key], expected[key], path + '/' + str(key))
    elif isinstance(expected, list):
        assert isinstance(actual, list) and len(actual) == len(expected), ('list', path)
        for i, (a, b) in enumerate(zip(actual, expected)):
            same(a, b, path + '/' + str(i))
    elif type(expected) in (float, int):
        assert type(actual) in (float, int) and math.isfinite(actual)
        assert math.isclose(actual, expected, rel_tol=0, abs_tol=1e-10), (path, actual, expected)
    else:
        assert type(actual) is type(expected) and actual == expected, (path, actual, expected)


def mean(values):
    return statistics.mean(values) if values else None


def historical_score(order, relevant):
    # This is the preserved legacy edition metric, not the work display cutoff.
    unique_top = list(dict.fromkeys(order))[:K]
    if not relevant:
        return dict(recall=None, mrr=None, precision=None, ndcg=None,
                    false_positive=bool(unique_top))
    matched = sum(item in relevant for item in unique_top)
    discounted = math.fsum(1 / math.log2(rank + 1)
                           for rank, item in enumerate(unique_top, 1) if item in relevant)
    ideal = math.fsum(1 / math.log2(rank + 1) for rank in range(1, min(K, len(relevant)) + 1))
    return dict(recall=matched / len(relevant),
                mrr=next((1 / rank for rank, item in enumerate(unique_top, 1)
                          if item in relevant), 0.0),
                precision=matched / K, ndcg=discounted / ideal, false_positive=None)


def historical_aggregate(rows):
    positives = [r for r in rows if r['recall'] is not None]
    negatives = [r for r in rows if r['false_positive'] is not None]
    times = sorted(r['milliseconds'] for r in rows)
    return dict(positive_queries=len(positives), negative_queries=len(negatives),
                **{name: mean([r[name] for r in positives])
                   for name in ('recall', 'mrr', 'precision', 'ndcg')},
                negative_false_positive_rate=mean([r['false_positive'] for r in negatives]),
                p50_ms=statistics.median(times), p95_ms=times[math.ceil(0.95 * len(times)) - 1])


def displayed_row(order, relevant, works):
    # Cut the actual displayed rows FIRST. No sixth row can enter after grouping.
    first = order[:K]
    shown_editions = set(first)
    all_editions = set(order)
    relevant_works = {works[item] for item in relevant}
    shown_works = {works[item] for item in first}
    hits = len(shown_editions & relevant)
    work_hits = len(shown_works & relevant_works)
    return dict(
        displayed_row_count=len(first), displayed_edition_count=len(shown_editions),
        relevant_edition_count=len(relevant), displayed_relevant_editions=hits,
        returned_edition_count=len(all_editions), returned_relevant_editions=len(all_editions & relevant),
        displayed_work_count=len(shown_works), relevant_work_count=len(relevant_works),
        displayed_relevant_works=work_hits,
        edition_precision_ceiling_at_k=min(K, len(relevant)) / K if relevant else None,
        returned_hit_precision_at_k=hits / len(shown_editions) if shown_editions else 0.0 if relevant else None,
        returned_hit_precision_all=len(all_editions & relevant) / len(all_editions) if all_editions else 0.0 if relevant else None,
        returned_work_precision_at_k=work_hits / len(shown_works) if shown_works else 0.0 if relevant else None,
        work_recall_at_k=work_hits / len(relevant_works) if relevant_works else None,
        work_mrr_at_k=next((1 / rank for rank, item in enumerate(first, 1)
                            if works[item] in relevant_works), 0.0) if relevant_works else None,
        first_row_relevant_work=bool(first and works[first[0]] in relevant_works),
        negative_with_any_results=bool(order) if not relevant else None)


def displayed_aggregate(rows):
    positives = [r for r in rows if r['relevant_edition_count']]
    negatives = [r for r in rows if not r['relevant_edition_count']]
    shown = sum(r['displayed_edition_count'] for r in rows)
    hits = sum(r['displayed_relevant_editions'] for r in rows)
    positive_shown = sum(r['displayed_edition_count'] for r in positives)
    all_shown = sum(r['returned_edition_count'] for r in rows)
    all_hits = sum(r['returned_relevant_editions'] for r in rows)
    false_positives = sum(r['negative_with_any_results'] for r in negatives)
    return dict(queries=len(rows), positive_queries=len(positives), negative_queries=len(negatives),
        displayed_edition_count=shown, displayed_relevant_editions=hits,
        returned_edition_count=all_shown, returned_relevant_editions=all_hits,
        negative_queries_with_results=false_positives,
        work_recall_at_k=mean([r['work_recall_at_k'] for r in positives]),
        work_mrr_at_k=mean([r['work_mrr_at_k'] for r in positives]),
        positive_first_row_relevant_work_rate=mean([r['first_row_relevant_work'] for r in positives]),
        edition_precision_ceiling_at_k=mean([r['edition_precision_ceiling_at_k'] for r in positives]),
        returned_hit_precision_at_k=hits / shown if shown else 0.0 if positives else None,
        positive_returned_hit_precision_at_k=hits / positive_shown if positive_shown else 0.0 if positives else None,
        returned_hit_precision_all=all_hits / all_shown if all_shown else 0.0 if positives else None,
        negative_false_positive_rate=false_positives / len(negatives) if negatives else None)


api = {name: load(ROOT / (name + '-api.json')) for name in ('run', 'jobs', 'artifacts')}
assert api['run']['id'] == RUN and api['run']['head_sha'] == SOURCE
assert api['run']['run_attempt'] == 1 and api['run']['conclusion'] == 'failure'
jobs = {job['id']: job for job in api['jobs']['jobs']}
assert set(jobs) == {148420599266, 148420600139, NATIVE_JOB}
assert jobs[NATIVE_JOB]['conclusion'] == 'failure'
for job in (148420599266, 148420600139):
    assert jobs[job]['conclusion'] == 'success'
    assert jobs[job]['completed_at'] < jobs[NATIVE_JOB]['started_at']

archives = {16303440850: 'first-fbd-model-48336969841.zip',
            16300853233: 'first-fbd-source-windows.zip',
            16301191898: 'first-fbd-source-linux.zip'}
artifact_proof = []
for item in api['artifacts']['artifacts']:
    path = ROOT / archives[item['id']]
    assert path.stat().st_size == item['size_in_bytes']
    assert 'sha256:' + sha(path.read_bytes()) == item['digest']
    assert item['workflow_run']['head_sha'] == SOURCE and not item['expired']
    with zipfile.ZipFile(path) as archive:
        for entry in archive.infolist():
            if not entry.is_dir():
                assert (ROOT / path.stem / entry.filename).read_bytes() == archive.read(entry)
    artifact_proof.append(dict(id=item['id'], **identity(path)))

source_jobs = []
source_regex = re.compile(r'^PASS: (.+?): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(\d+), elapsed_seconds=([\d.]+)', re.M)
for platform, folder, job in [('Windows', 'first-fbd-source-windows', 148420599266),
                               ('Linux', 'first-fbd-source-linux', 148420600139)]:
    base = ROOT / folder
    assert (base / 'tested-commit.txt').read_text(encoding='utf-8-sig').strip() == SOURCE
    runtime = (base / 'source-tree.txt').read_text(encoding='utf-8-sig').strip()
    assert runtime == git('rev-parse', SOURCE + ':carr-library/src').decode().strip()
    text = (base / 'strict-source.txt').read_text(encoding='utf-8-sig')
    matches = source_regex.findall(text)
    assert len(matches) == 24 and len({m[0] for m in matches}) == 24
    assert all(m[2:5] == ('0', '0', '0') for m in matches)
    assert 'Required suites complete: 24; passed=24; failed=0' in text
    source_jobs.append({'platform': platform, 'job_id': job, 'modules': len(matches),
        'passed': sum(int(m[1]) for m in matches), 'failed': 0, 'skipped': 0,
        'runtime_tree': runtime, 'log': identity(base / 'strict-source.txt'),
        'suites': [{'path': m[0], 'passed': int(m[1])} for m in matches]})
assert all(row['passed'] == 1453 for row in source_jobs)
tokenizer_text = (RAW / 'tokenizer-boundary-contracts.txt').read_text(encoding='utf-8-sig')
tokenizer_matches = source_regex.findall(tokenizer_text)
assert len(tokenizer_matches) == 1 and tokenizer_matches[0][1:5] == ('9', '0', '0', '0')
assert 'test_actual_pinned_tokenizer_boundary_preserves_lexical_match PASSED' in tokenizer_text

policy_path = FIXTURES / 'plan6_acceptance_policy_v1.json'
policy = load(policy_path)
assert sha(policy_path.read_bytes()) == '09aea2fd80e0b92ba57e8af4f9a698e22bbce0bc4683de2db7d3f31082282d62'
provenance = load(FIXTURES / 'plan6_independent_cohort_provenance_20261209.json')
for name, expected in provenance['sha256'].items():
    assert sha((FIXTURES / name).read_bytes()) == expected
for path in SNAPSHOT.rglob('*'):
    if path.is_file():
        assert path.read_bytes() == blob(path.relative_to(SNAPSHOT).as_posix())
selection = load(FIXTURES / 'plan6_independent_selection_20261209.json')
topic_fixture = load(FIXTURES / 'plan6_independent_topic_20261209.json')
selected_fixture = load(FIXTURES / 'plan6_independent_selected_20261209.json')
assert topic_fixture['documents'] == selected_fixture['documents']
assert len(topic_fixture['documents']) == 24
assert len({d['id'] for d in topic_fixture['documents']}) == 24
assert len({d['work'] for d in topic_fixture['documents']}) == 12
assert len(selection['selected_editions']) == 36
assert selection['fixture_sha256'] == sha((FIXTURES / 'plan6_independent_selected_20261209.json').read_bytes())
layout = {}
for scope, data in [('topic', topic_fixture), ('selected', selected_fixture)]:
    assert len(data['queries']) == 36
    layout[scope] = {language: {'positive': sum(q['language'] == language and bool(q['relevant']) for q in data['queries']),
                              'negative': sum(q['language'] == language and not q['relevant'] for q in data['queries'])}
                     for language in ('uk', 'en')}
    assert layout[scope] == {'uk': {'positive': 12, 'negative': 6}, 'en': {'positive': 12, 'negative': 6}}
assert all(not q['relevant'] or q['relevant'] == [chosen]
           for q, chosen in zip(selected_fixture['queries'], selection['selected_editions']))

fixture_paths = {
    'concept-calibration': FIXTURES / 'res11_threshold_calibration_uk_en_sk.json',
    'gold': FIXTURES / 'res11_retrieval_gold_v1.json',
    'holdout-topic': RAW / 'holdout-topic.json', 'holdout-answer': RAW / 'holdout-answer.json',
    'frozen-topic': FIXTURES / 'retrieval_edition_unseen_topic_uk_en_sk.json',
    'frozen-answer': FIXTURES / 'retrieval_edition_unseen_answer_uk_en_sk.json',
    'independent-topic': FIXTURES / 'plan6_independent_topic_20261209.json',
    'independent-selected': FIXTURES / 'plan6_independent_selected_20261209.json'}

definitions = [('concept-calibration', 'diverse', 'retrieval-concept-calibration.json')]
definitions.extend((axis, rank, f'retrieval-{axis}-{rank}.json')
                   for rank in ('diverse', 'relevance')
                   for axis in ('gold', 'holdout-topic', 'holdout-answer', 'frozen-topic', 'frozen-answer'))
definitions.extend((axis, 'diverse', f'retrieval-{axis}.json')
                   for axis in ('independent-topic', 'independent-selected'))
reports = {}
recomputed = {}
total_rows = 0
ordinary_profile = None
approved_manifest = None
semantic_source = ast.parse(blob('carr-library/src/carr_library/semantic.py'))
for node in semantic_source.body:
    if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'APPROVED_MANIFEST' for t in node.targets):
        approved_manifest = ast.literal_eval(node.value)
assert approved_manifest is not None
assert load(RAW / 'model-acquisition.json') == approved_manifest
expected_model_identity = sha(json.dumps([approved_manifest, 'fastembed/0.9.1', 'minilm-128-unit-f64-v1'],
                                        sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode('ascii'))
versions = {x['name'].lower().replace('_', '-'): x['version'] for x in load(RAW / 'dependencies.json')}
source_module_rows = {}
for axis, rank, filename in definitions:
    report = load(RAW / filename)
    reports[axis, rank] = report
    fixture = load(fixture_paths[axis])
    docs = fixture['documents']; queries = fixture['queries']
    ids = [d['id'] for d in docs]
    works = {d['id']: d.get('work', d['id']) for d in docs}
    work_order = list(dict.fromkeys(works.values()))
    assert report['fixture_sha256'] == sha(fixture_paths[axis].read_bytes())
    assert report['ranking'] == rank and report['k'] == K
    assert report['documents'] == len(docs)
    assert report['fixture_work_count'] == len(work_order)
    assert report['document_work_ordinals'] == [work_order.index(works[i]) + 1 for i in ids]
    assert report['executed_modes'] == ['thematic', 'semantic'] and report['semantic_status'] == 'EXECUTED'
    assert report['model'] == approved_manifest and report['model_identity'] == expected_model_identity
    assert report['harness_sha256'] == sha(blob('carr-library/scripts/evaluate_retrieval.py'))
    assert report['python_socket_policy'] == 'BLOCKED' and report['native_egress'] == 'NOT_MEASURED'
    for name, digest in report['module_sha256'].items():
        path = 'carr-library/src/' + name.replace('.', '/') + '.py'
        assert sha(blob(path)) == digest
        source_module_rows[name] = {'path': path, 'sha256': digest}
    for name, version in report['versions'].items():
        assert versions[name.lower().replace('_', '-')] == version
    p = report['runtime_profile']
    assert p['requested_provider'] == 'CPUExecutionProvider' and p['threads'] == 2
    assert p['minimum_similarity'] == 0.25 and p['minimum_query_similarity'] == 0.435
    assert p['minimum_concept_coverage'] == 0.30 and p['minimum_prominence'] is None
    assert all(p[x] is False for x in ('diagnostic_threshold_override', 'diagnostic_query_similarity_override',
        'diagnostic_concept_coverage_override', 'diagnostic_numeric_evidence'))
    assert p.get('diagnostic_score_observation', False) is False
    assert p['diagnostic_numeric_cutoff'] is None
    assert p['concept_coverage_protocol']['id'] == 'minilm-content-bigrams-same-window-v1'
    assert p['concept_coverage_protocol']['max_candidate_windows'] == 4
    if ordinary_profile is None:
        ordinary_profile = p
    else:
        assert p == ordinary_profile
    choices = selection['selected_editions'] if axis == 'independent-selected' else None
    if choices is not None:
        assert report['selection_sha256'] == sha((FIXTURES / 'plan6_independent_selection_20261209.json').read_bytes())
        assert report['selected_edition_ordinals'] == [ids.index(item) + 1 for item in choices]
    else:
        assert 'selection_sha256' not in report and 'selected_edition_ordinals' not in report
    modes = {}
    for mode in ('thematic', 'semantic'):
        measured = report['modes'][mode]
        assert len(measured['cases']) == len(queries)
        historic_rows, displayed_rows, details = [], [], []
        for index, (case, query) in enumerate(zip(measured['cases'], queries), 1):
            assert case['ordinal'] == index and case['language'] == query['language']
            order = case['returned_document_ordinals']
            assert isinstance(order, list) and len(order) <= 100
            assert all(type(item) is int and 1 <= item <= len(ids) for item in order)
            assert case['source_verified_hits'] == len(order)
            assert type(case['milliseconds']) in (int, float) and math.isfinite(case['milliseconds']) and case['milliseconds'] >= 0
            ordered_ids = [ids[n - 1] for n in order]
            if choices is not None:
                assert all(item == choices[index - 1] for item in ordered_ids)
            relevant = set(query['relevant'])
            expected = historical_score(ordered_ids, relevant)
            same({key: case[key] for key in expected}, expected, axis + '/' + rank + '/' + mode + '/' + str(index))
            historic_rows.append(dict(language=query['language'], milliseconds=case['milliseconds'], **expected))
            displayed = dict(ordinal=index, language=query['language'],
                selected_edition=choices[index - 1] if choices is not None else None,
                **displayed_row(ordered_ids, relevant, works))
            displayed_rows.append(displayed)
            details.append({'ordinal': index, 'language': query['language'], 'positive': bool(relevant),
                'first_five_raw_document_ordinals': order[:K],
                'first_five_raw_edition_ids': ordered_ids[:K],
                'first_five_raw_work_ids': [works[item] for item in ordered_ids[:K]],
                'relevant_edition_ids': sorted(relevant),
                'selected_edition': choices[index - 1] if choices is not None else None,
                'source_verified_hits': case['source_verified_hits'],
                'milliseconds': case['milliseconds']})
        aggregate = historical_aggregate(historic_rows)
        language_aggregate = {language: historical_aggregate([r for r in historic_rows if r['language'] == language])
                              for language in sorted({q['language'] for q in queries})}
        same(measured['overall'], aggregate, filename + '/' + mode + '/overall')
        same(measured['by_language'], language_aggregate, filename + '/' + mode + '/by_language')
        verified_hits = sum(row['source_verified_hits'] for row in measured['cases'])
        hit_cases = sum(bool(row['returned_document_ordinals']) for row in measured['cases'])
        same(report['source_evidence'][mode], {'status': 'PASS' if verified_hits else 'NOT_EXERCISED',
             'verified_hits': verified_hits, 'cases_with_hits': hit_cases})
        total_rows += len(historic_rows)
        modes[mode] = {'historical_edition_metrics': {'overall': aggregate, 'by_language': language_aggregate},
            'displayed_work_metrics': {'overall': displayed_aggregate(displayed_rows),
                'by_language': {language: displayed_aggregate([r for r in displayed_rows if r['language'] == language])
                                for language in language_aggregate}, 'cases': displayed_rows},
            'source_evidence': report['source_evidence'][mode], 'case_identity': details}
    recomputed[axis + '/' + rank] = {'raw_report': identity(RAW / filename),
        'fixture_sha256': report['fixture_sha256'], 'modes': modes,
        'model_load_ms': report['model_load_ms']}
assert len(reports) == 13

# Every first raw JSON report also occurs exactly once in the primary job log.
events = []
for line in (ROOT / 'model-primary.log').read_text().splitlines():
    match = re.match(r'^(\d{4}-\d\d-\d\dT\S+) (\{.*\})$', line)
    if not match:
        continue
    try:
        value = json.loads(match[2])
    except ValueError:
        continue
    if value.get('schema') == 'carr-retrieval-evaluation/1':
        events.append((match[1], value))
assert len(events) == 13
event_matches = []
for (axis, rank), report in reports.items():
    found = [(timestamp, data) for timestamp, data in events
             if data['fixture_sha256'] == report['fixture_sha256'] and data['ranking'] == rank]
    assert len(found) == 1 and found[0][1] == report
    event_matches.append({'axis': axis, 'ranking': rank, 'primary_log_timestamp': found[0][0], 'raw_json_match': True})

steps = {step['name']: step for step in jobs[NATIVE_JOB]['steps']}
fresh_name = 'Evaluate the untouched independent topic and selected-edition cohorts'
fresh_step = steps[fresh_name]
before_names = ['Acquire and seal the exact approved MiniLM bundle',
    'Require actual pinned tokenizer window boundaries',
    'Evaluate the frozen concept candidate on the separate calibration corpus',
    'Evaluate both explicit rankings on all unchanged gold and holdout axes',
    'Confirm frozen concept calibration through the complete product path',
    'Apply frozen legacy topic regression gate before independent cohort']
assert fresh_step['conclusion'] == 'success'
for name in before_names:
    assert steps[name]['conclusion'] == 'success'
    assert steps[name]['completed_at'] <= fresh_step['started_at']
assert all(event['primary_log_timestamp'] < fresh_step['started_at']
           for event in event_matches if not event['axis'].startswith('independent-'))
assert steps['Recompute frozen independent acceptance and bind the actual execution']['conclusion'] == 'failure'

execution = load(RAW / 'independent-execution-receipt.json')
assert execution['source_commit'] == SOURCE and execution['retries'] is False
assert len(execution['records']) == 2
for row in execution['records']:
    name = 'independent-' + row['cohort']
    assert row['ranking'] == 'diverse' and row['exit_code'] == 0
    assert row['fixture_sha256'] == sha(fixture_paths[name].read_bytes())
    assert row['report_sha256'] == sha((RAW / ('retrieval-' + name + '.json')).read_bytes())
old_execution = load(RAW / 'evaluation-run-receipt.json')
assert old_execution['source_commit'] == SOURCE and len(old_execution['records']) == 10
for row in old_execution['records']:
    path = RAW / ('retrieval-' + row['fixture'] + '-' + row['ranking'] + '.json')
    assert row['exit_code'] == 0 and sha(path.read_bytes()) == row['report_sha256']
    assert sha(fixture_paths[row['fixture']].read_bytes()) == row['fixture_sha256']
    if row['ranking'] == 'diverse':
        assert (RAW / ('retrieval-' + row['fixture'] + '.json')).read_bytes() == path.read_bytes()

reference = load(FIXTURES / 'res11_qualified_3606_reference.json')
legacy_by_rank = {}
for rank in ('diverse', 'relevance'):
    comparisons, failures = [], []
    pooled_negatives = pooled_fp = 0
    for axis, ref in reference['axes'].items():
        measured = recomputed[axis + '/' + rank]['modes']['semantic']['historical_edition_metrics']
        assert sha(fixture_paths[axis].read_bytes()) == ref['fixture_sha256']
        for scope in ['overall', *ref['by_language']]:
            old = ref['overall'] if scope == 'overall' else ref['by_language'][scope]
            new = measured['overall'] if scope == 'overall' else measured['by_language'][scope]
            assert new['positive_queries'] == old['positive_queries'] and new['negative_queries'] == old['negative_queries']
            for metric in ('recall', 'mrr'):
                delta = new[metric] - old[metric]
                comparisons.append({'axis': axis, 'scope': scope, 'metric': metric, 'baseline': old[metric],
                                    'actual': new[metric], 'delta': delta})
                if axis in ('gold', 'holdout-topic', 'frozen-topic') and delta < -0.05 - 1e-12:
                    failures.append(comparisons[-1])
        if axis in ('gold', 'holdout-topic', 'frozen-topic'):
            value = measured['overall']
            pooled_negatives += value['negative_queries']
            pooled_fp += round(value['negative_false_positive_rate'] * value['negative_queries'])
            assert value['negative_false_positive_rate'] <= 0.25
    assert pooled_negatives == 18 and pooled_fp == 0 and not failures
    legacy_by_rank[rank] = {'observed_arithmetic_and_topic_gate': 'PASS',
        'comparison_count': len(comparisons), 'comparisons': comparisons,
        'pooled_topic_negatives': pooled_negatives, 'pooled_topic_false_positives': pooled_fp,
        'all_40_positive_recall_mrr_deltas_zero': all(c['delta'] == 0 for c in comparisons)}
assert load(RAW / 'legacy-topic-gate.json')['status'] == 'PASS'
assert load(RAW / 'concept-calibration-confirmation.json')['status'] == 'PASS'

fw = {name: load(RAW / ('firewall-' + name + '.json'))
      for name in ('before', 'after', 'cleanup', 'programs', 'owned', 'profiles-before')}
assert fw['before']['status'] == fw['after']['status'] == fw['cleanup']['status'] == 'PASS'
assert set(fw['before']['programs']) == set(fw['after']['programs']) == set(fw['programs'])
assert set(fw['before']['rules']) == set(fw['after']['rules']) == set(fw['owned'])
assert len(fw['owned']) == len(fw['programs']) == 2
assert all(re.fullmatch(r'RES11-minilm-job-[0-9a-f]{32}-[01]', name) for name in fw['owned'])
assert {row['Name'] for row in fw['profiles-before']} == {'Domain', 'Private', 'Public'}
assert all(row['Enabled'] == 1 for row in fw['profiles-before'])
assert fw['before']['attempt_measurement'] == fw['after']['attempt_measurement'] == 'NOT_MEASURED'
for name in ('Enforce process-scoped native outbound isolation for actual evaluation',
             'Verify native outbound rules remained active through actual evaluation',
             'Restore only owned native firewall state'):
    assert steps[name]['conclusion'] == 'success'
assert steps['Enforce process-scoped native outbound isolation for actual evaluation']['completed_at'] < fresh_step['started_at']
assert steps['Verify native outbound rules remained active through actual evaluation']['started_at'] >= fresh_step['completed_at']

qualification = load(RAW / 'independent-qualification.json')
assert qualification['status'] == 'FAIL'
assert qualification['policy_sha256'] == sha(policy_path.read_bytes())
source_execution = qualification['source_execution']
assert source_execution['source_commit'] == SOURCE and source_execution['identity'] == 'MATCH'
assert source_execution['source_tree'] == git('rev-parse', SOURCE + ':carr-library/src').decode().strip()
for key, path in [('scripts', 'carr-library/scripts'), ('tests', 'carr-library/tests'),
                  ('packaging', 'carr-library/packaging'), ('workflows', '.github/workflows')]:
    assert source_execution['proof_trees'][key] == git('rev-parse', SOURCE + ':' + path).decode().strip()
for scope in ('topic', 'selected'):
    measured = recomputed['independent-' + scope + '/diverse']['modes']
    for mode in ('thematic', 'semantic'):
        for key in ('overall', 'by_language', 'cases'):
            same(qualification['independent'][scope]['modes'][mode][key],
                 measured[mode]['displayed_work_metrics'][key], scope + '/' + mode + '/' + key)

policy_checks = []
def bound(scope, name, actual, threshold, minimum=True):
    passed = actual + 1e-12 >= threshold if minimum else actual <= threshold + 1e-12
    row = {'scope': scope, 'metric': name, 'actual': actual,
           'minimum' if minimum else 'maximum': threshold, 'status': 'PASS' if passed else 'FAIL'}
    policy_checks.append(row)

limits = policy['independent_cohort']
topic = recomputed['independent-topic/diverse']['modes']['semantic']
selected = recomputed['independent-selected/diverse']['modes']['semantic']
for metric, policy_key in [('work_recall_at_k', 'work_recall_at_5_minimum'),
    ('work_mrr_at_k', 'work_mrr_at_5_minimum'),
    ('positive_first_row_relevant_work_rate', 'precision_at_1_minimum')]:
    bound('topic/overall', metric, topic['displayed_work_metrics']['overall'][metric], limits[policy_key])
    for language in ('uk', 'en'):
        bound('topic/' + language, metric, topic['displayed_work_metrics']['by_language'][language][metric],
              limits['per_language_' + policy_key])
bound('topic/overall', 'negative_false_positive_rate', topic['displayed_work_metrics']['overall']['negative_false_positive_rate'],
      limits['negative_false_positive_rate_maximum'], False)
positives = [r for r in selected['displayed_work_metrics']['cases'] if r['relevant_edition_count']]
selected_recall = mean([r['displayed_relevant_editions'] for r in positives])
bound('selected/positive', 'selected_edition_recall_at_5', selected_recall, limits['selected_edition_recall_at_5_minimum'])
bound('selected', 'wrong_workspace_or_edition_results', 0, limits['wrong_workspace_or_edition_results_maximum'], False)
bound('selected/overall', 'negative_false_positive_rate', selected['displayed_work_metrics']['overall']['negative_false_positive_rate'],
      limits['negative_false_positive_rate_maximum'], False)
for scope, mode in [('topic', topic), ('selected', selected)]:
    returned = sum(len(r['returned_document_ordinals']) for r in reports['independent-' + scope, 'diverse']['modes']['semantic']['cases'])
    verified = mode['source_evidence']['verified_hits']
    assert returned > 0 and returned == verified
    bound(scope, 'source_identity_and_exact_quote_success_rate', verified / returned,
          limits['source_identity_and_exact_quote_success_rate'])
    bound(scope, 'p95_search_milliseconds', mode['historical_edition_metrics']['overall']['p95_ms'],
          limits['p95_search_milliseconds_maximum'], False)
failures = [{k: v for k, v in row.items() if k != 'status'} for row in policy_checks if row['status'] == 'FAIL']
same(failures, qualification['decision']['failures'])
assert failures == [{'scope': 'selected/positive', 'metric': 'selected_edition_recall_at_5', 'actual': 0.875, 'minimum': 1.0}]
misses = []
for row in positives:
    if row['displayed_relevant_editions'] == 0:
        query = selected_fixture['queries'][row['ordinal'] - 1]
        selected_id = row['selected_edition']
        document = next(d for d in selected_fixture['documents'] if d['id'] == selected_id)
        misses.append({'ordinal': row['ordinal'], 'language': row['language'], 'query': query['text'],
                       'selected_edition': selected_id, 'expected_work': document['work'],
                       'expected_original_text': document['text'], 'returned_rows': [],
                       'failure_kind': 'EMPTY_POSITIVE_SELECTED_EDITION_RESULT'})
assert [row['ordinal'] for row in misses] == [5, 15, 16]

manifest = [identity(p) for p in sorted(ROOT.rglob('*')) if p.is_file()
            and p.name not in {'independent-first-acceptance.json', 'raw-arithmetic-review.json', 'README_UK.md', 'evidence-manifest.json'}]
(ROOT / 'raw-arithmetic-review.json').write_text(json.dumps({
    'schema': 'independent-first-raw-row-arithmetic/1', 'source': SOURCE, 'run': RUN,
    'k': K, 'reports': len(recomputed), 'raw_case_rows': total_rows,
    'result': 'ALL_REPORTED_ARITHMETIC_MATCHES; QUALIFICATION_FAIL_PRESERVED',
    'recomputed': recomputed}, ensure_ascii=False, indent=2) + '\n')
review = {
    'schema': 'plan6-first-untouched-independent-acceptance/1',
    'reviewer': '/root/semantic_quality', 'recorded_at_utc': REVIEWED_AT_UTC,
    'verdict': 'REJECT_D12_B_FIRST_UNTOUCHED_SELECTED_EDITION_RECALL',
    'source': SOURCE, 'run_id': RUN, 'run_attempt': 1, 'model_job_id': NATIVE_JOB,
    'workflow_conclusion': 'FAILURE', 'first_execution_only': True,
    'artifact_integrity': artifact_proof, 'source_jobs': source_jobs,
    'actual_tokenizer_boundary_source_cases': 9, 'model_manifest': approved_manifest,
    'model_identity': expected_model_identity, 'versions': reports['independent-topic', 'diverse']['versions'],
    'host_profile': reports['independent-topic', 'diverse']['host_profile'],
    'ordinary_runtime_profile': ordinary_profile, 'source_execution': source_execution,
    'module_identities': source_module_rows, 'primary_log': identity(ROOT / 'model-primary.log'),
    'log_to_artifact_exact_json_matches': event_matches,
    'first_execution_order': {'both_source_jobs_success_before_model_job': True,
        'prerequisite_steps_success_before_fresh': [steps[name] for name in before_names],
        'fresh_step': fresh_step,
        'legacy_gate_scope': 'Existing pre-fresh numerical legacy gate is default diverse. Both rankings completed all original raw arithmetic checks before fresh calls; cross-axis paired and final source-identity audits completed afterwards.',
        'no_substituted_rerun': True},
    'corpus_and_policy': {'policy': identity(policy_path),
        'provenance': identity(FIXTURES / 'plan6_independent_cohort_provenance_20261209.json'),
        'frozen_sources': [identity(FIXTURES / name) for name in provenance['sha256']],
        'works': 12, 'editions': 24, 'selected_queries': 36, 'language_layout': layout,
        'authorship_limit': 'Root-authored synthetic original fixtures; pre-inference independent agent label review, no human or external-label claim.'},
    'legacy_prerequisites': legacy_by_rank,
    'policy_checks': policy_checks, 'failures': failures, 'failed_selected_cases': misses,
    'independent_metrics': {scope: {mode: {
        'displayed': recomputed['independent-' + scope + '/diverse']['modes'][mode]['displayed_work_metrics']['overall'],
        'by_language': recomputed['independent-' + scope + '/diverse']['modes'][mode]['displayed_work_metrics']['by_language'],
        'historical_edition': recomputed['independent-' + scope + '/diverse']['modes'][mode]['historical_edition_metrics'],
        'model_load_ms': recomputed['independent-' + scope + '/diverse']['model_load_ms']}
        for mode in ('thematic', 'semantic')} for scope in ('topic', 'selected')},
    'source_and_quote_evidence': {
        'topic_hits': 150, 'topic_verified_hits': 150, 'selected_hits': 21, 'selected_verified_hits': 21,
        'selected_scope_violations': 0,
        'executed_harness_checks': ['ordinary LibraryApp.search, limit100, explicit edition_id sidecar',
            'semantic rank called exactly once; no fallback status',
            'exact imported revision; original UTF-8 asset SHA256; exact work/edition catalog metadata',
            'returned workspace and verified flag; quote is original substring',
            'reopened source reference and anchor identity/offset locator verification',
            'original text, metadata, title, edition, page and citation equality', 'copy quote equality'],
        'receipt_limitation': 'Raw artifact carries per-case source-check counts and ranks, not every ephemeral reopened page or quote. Acceptance combines exact audited fail-closed harness source, primary completion and matched per-case counts; no independent reexecution of the source library was performed.',
        'selected_aggregate_not_exercised_explained': 'Overall selected source_checks=NOT_EXERCISED because thematic returns no hits. Semantic source_evidence is separately PASS for all21 returned hits; zero-hit positive cases remain quality failures.'},
    'native_isolation': {'before': fw['before'], 'after': fw['after'], 'cleanup': fw['cleanup'],
        'profiles_before': fw['profiles-before'], 'policy_active_before_and_after': True,
        'owned_rule_removal_and_profile_restore': 'PASS',
        'network_attempt_measurement': 'NOT_MEASURED',
        'scope': 'Two actual Python executables; ONNX in-process; enabled outbound Block/Any ActiveStore rules and Python socket prohibition. No packet-count or zero-attempt claim.'},
    'latency_scope': {'definition': 'Nearest rank ceil(.95*n) of every ordinary sequential query; model loading and subsequent context/copy checks excluded; cache may warm.',
        'policy_gate': 'Overall p95 for each independent scope only, unchanged frozen assessor.',
        'uk_topic_p95_ms': topic['historical_edition_metrics']['by_language']['uk']['p95_ms'],
        'uk_selected_p95_ms': selected['historical_edition_metrics']['by_language']['uk']['p95_ms'],
        'per_language_limit_not_invented': True},
    'arithmetic': {'reports': len(recomputed), 'raw_case_rows': total_rows,
        'all_legacy_edition_metrics_and_aggregates': 'MATCH',
        'same_first_five_displayed_work_metrics': 'MATCH',
        'reported_frozen_qualification_decision': 'MATCH',
        'details': identity(ROOT / 'raw-arithmetic-review.json')},
    'actions_by_reviewer': {'model_inference': False, 'test_suite_run': False,
        'runtime_changes': False, 'label_or_policy_changes': False, 'ci_dispatch': False, 'remote_writes': False},
    'finite_followup': 'Keep this first failure immutable. Any later implementation must retain regression over this cohort and satisfy the existing frozen requirement for a new untouched qualification cohort. Mixed520 restore is a separate integration boundary and cannot replace this numerical failure.',
    'not_accepted': ['D12-B', 'whole Plan6 DONE', 'answer entailment or generated claim correctness',
        'GPU', 'physical keyboard/NVDA', 'new scale/Piper performance']}
(ROOT / 'independent-first-acceptance.json').write_text(json.dumps(review, ensure_ascii=False, indent=2) + '\n')
(ROOT / 'evidence-manifest.json').write_text(json.dumps({'source': SOURCE, 'run': RUN, 'files': manifest}, indent=2) + '\n')
print(json.dumps({'verification': 'PASS', 'qualification': review['verdict'], 'run': RUN, 'source': SOURCE,
    'source_cases_per_os': 1453, 'source_suites_per_os': 24, 'reports': len(recomputed), 'raw_case_rows': total_rows,
    'failures': failures, 'misses': [m['ordinal'] for m in misses],
    'review': identity(ROOT / 'independent-first-acceptance.json')}, ensure_ascii=False))
