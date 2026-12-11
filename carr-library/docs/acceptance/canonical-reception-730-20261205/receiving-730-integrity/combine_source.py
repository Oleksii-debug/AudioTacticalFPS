"""Compose exact full-module outcomes without relabelling the original failed run."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).parent
REPO = Path('/resonance-work-65d05310cdc5/integration-work')
COMMIT = '730934e44f4761453443677a36336aaf78c03c84'
initial_path = HERE / 'source-strict.json'
retake_path = HERE / 'source-failed-retake/source-strict.json'
initial = json.loads(initial_path.read_text())
retake = json.loads(retake_path.read_text())
repair = json.loads((HERE / 'numpy-dependency-repair.json').read_text())
assert initial['status'] == 'FAIL' and initial['returncode'] == 1
assert retake['status'] == 'PASS' and retake['returncode'] == 0
assert initial['source_commit'] == retake['source_commit'] == COMMIT
assert initial['source_tree'] == retake['source_tree']
assert initial['source_inventory_unchanged_and_equal_to_committed_candidate']
assert retake['source_inventory_unchanged_and_equal_to_committed_candidate']
assert retake['selected_suites'] == repair['retake_scope']
assert [row['suite'] for row in initial['suites'] if row['status'] != 'PASS'] == retake['selected_suites']
assert len(initial['suites']) == 65 and len(retake['suites']) == 6
assert sum(row['failed'] for row in initial['suites']) == 0
for path, digest in retake['source_sha256_before_and_after'].items():
    assert initial['source_sha256_before_and_after'][path] == digest
for path, digest in initial['source_sha256_before_and_after'].items():
    assert sha256((REPO / path).read_bytes()).hexdigest() == digest
git = lambda *a: subprocess.check_output(['git', '-C', str(REPO), *a], text=True).strip()
assert git('rev-parse', 'HEAD') == COMMIT and not git('status', '--porcelain')
rechecked = {row['suite']: row for row in retake['suites']}
final = [rechecked.get(row['suite'], row) for row in initial['suites']]
assert len({row['suite'] for row in final}) == 65
assert all(row['status'] == 'PASS' and row['passed'] > 0 and
           row['failed'] == row['skipped'] == row['pytest_exit'] == 0 for row in final)
record = dict(schema='receiving-composed-source/1', status='PASS', mode='source-composed',
    created_utc=datetime.now(timezone.utc).isoformat(), source_commit=COMMIT,
    source_tree=initial['source_tree'], selected_suites=initial['selected_suites'], suites=final,
    unique_passed_cases=sum(row['passed'] for row in final),
    source_inventory_unchanged_and_equal_to_committed_candidate=True,
    source_sha256_before_and_after=initial['source_sha256_before_and_after'],
    elapsed_seconds=initial['elapsed_seconds'] + retake['elapsed_seconds'],
    elapsed_scope='Sum of the two actual source process durations; no new composite process was run.',
    returncode=None, actual_source_exit_codes=[initial['returncode'], retake['returncode']],
    initial=dict(path='source-strict.json', sha256=sha256(initial_path.read_bytes()).hexdigest(),
        status=initial['status'], passed=initial['unique_passed_cases'],
        failed=sum(row['failed'] for row in initial['suites']),
        skipped_reports=sum(row['skipped'] for row in initial['suites']),
        failed_suites=6, elapsed_seconds=initial['elapsed_seconds']),
    targeted_retake=dict(path='source-failed-retake/source-strict.json',
        sha256=sha256(retake_path.read_bytes()).hexdigest(), status=retake['status'],
        whole_modules=6, passed=retake['unique_passed_cases'], elapsed_seconds=retake['elapsed_seconds']),
    previously_passed_case_reports_in_rechecked_modules=sum(row['passed'] for row in initial['suites'] if row['suite'] in rechecked),
    actual_source_pass_reports_including_retake=initial['unique_passed_cases']+retake['unique_passed_cases'],
    original_failed_receipt_and_skip_reports_retained=True,
    skip_count_note='One original skip is a module collection skip; it is not assumed to represent one eventual test case.',
    resolution='59 complete original PASS modules plus only six complete modules retaken after restoring declared NumPy2.3.5 dependency.',
    source_and_harness_unchanged=True, product_budgets_and_guards_unchanged=True)
(HERE / 'source-combined.json').write_text(json.dumps(record, indent=2) + '\n')
print(json.dumps({key: record[key] for key in ('status', 'unique_passed_cases', 'actual_source_exit_codes',
    'actual_source_pass_reports_including_retake', 'previously_passed_case_reports_in_rechecked_modules',
    'elapsed_seconds')}, indent=2))
