"""Compose actual unchanged-source receipts without hiding the initial failure."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

EVIDENCE = Path(__file__).resolve().parent
REPO = Path('/tmp/resonance-integrity-298fb737-20261204')
COMMIT = '298fb737a7db456c369206512faabd2d91eb13a8'
initial_path = EVIDENCE / 'source-strict.json'
retake_path = EVIDENCE / 'source-failed-retake/source-strict.json'
initial = json.loads(initial_path.read_text())
retake = json.loads(retake_path.read_text())
failed = [row['suite'] for row in initial['suites'] if row['status'] != 'PASS']
assert initial['status'] == 'FAIL' and initial['returncode'] == 1
assert failed == ['tests/reader/test_res02_capture_original.py',
                  'tests/reader/test_reading_desk.py']
assert retake['status'] == 'PASS' and retake['returncode'] == 0
assert retake['selected_suites'] == failed
assert initial['source_commit'] == retake['source_commit'] == COMMIT
assert initial['source_tree'] == retake['source_tree']
assert initial['source_inventory_unchanged_and_equal_to_committed_candidate']
assert retake['source_inventory_unchanged_and_equal_to_committed_candidate']
for path, digest in initial['source_sha256_before_and_after'].items():
    assert hashlib.sha256((REPO / path).read_bytes()).hexdigest() == digest, path
for path, digest in retake['source_sha256_before_and_after'].items():
    assert initial['source_sha256_before_and_after'][path] == digest, path
assert subprocess.check_output(['git', '-C', str(REPO), 'rev-parse', 'HEAD'],
                               text=True).strip() == COMMIT
assert not subprocess.check_output(['git', '-C', str(REPO), 'status', '--porcelain'], text=True)
replacement = {row['suite']: row for row in retake['suites']}
qualified = []
for original in initial['suites']:
    row = replacement.get(original['suite'], original)
    assert row['status'] == 'PASS' and row['passed'] > 0
    assert row['failed'] == row['skipped'] == row['pytest_exit'] == 0
    assert row['passed'] == sum(original[key] for key in ('passed', 'failed', 'skipped'))
    qualified.append(dict(row, evidence=('source-failed-retake/source-strict.json'
                         if original['suite'] in replacement else 'source-strict.json')))
assert sum(row['passed'] for row in qualified) == 2574

record = dict(
    schema='canonical-integrity-composed-source/1', status='PASS', mode='source-composed',
    resolution='Original fourteen passing suites plus two complete failed suites rechecked after actual disk remediation',
    created_utc=datetime.now(timezone.utc).isoformat(), source_commit=COMMIT,
    source_tree=initial['source_tree'], selected_suites=initial['selected_suites'],
    suites=qualified, unique_passed_cases=2574,
    source_inventory_unchanged_and_equal_to_committed_candidate=True,
    source_sha256_before_and_after=initial['source_sha256_before_and_after'],
    source_changes={}, original_suites_retained_without_rerun=14,
    complete_failed_suites_rechecked=2, recheck_cases=59,
    actual_source_case_executions=2633, actual_source_pass_reports=2630,
    original_failure_count_retained=3, original_returncode=initial['returncode'],
    original_elapsed_seconds=initial['elapsed_seconds'],
    retake_elapsed_seconds=retake['elapsed_seconds'],
    total_actual_process_seconds=initial['elapsed_seconds'] + retake['elapsed_seconds'],
    source_records=[dict(path=str(path.relative_to(EVIDENCE)),
                         sha256=hashlib.sha256(path.read_bytes()).hexdigest())
                    for path in (initial_path, retake_path)],
    remediation='Only obsolete own/published temporary data were removed; resource reservation and deadlines were unchanged.',
    source_or_test_code_changed=False, budgets_changed=False,
    not_run=initial['not_run'],
)
output = EVIDENCE / 'source-combined.json'
output.write_text(json.dumps(record, indent=2) + '\n')
print(json.dumps({key: record[key] for key in (
    'status', 'mode', 'source_commit', 'source_tree', 'unique_passed_cases',
    'original_suites_retained_without_rerun', 'complete_failed_suites_rechecked',
    'actual_source_case_executions', 'original_failure_count_retained',
    'total_actual_process_seconds')}, indent=2))
