"""Qualify the committed canonical wheel in an isolated application environment."""
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from time import monotonic

repo = Path('/workspace/scratch/65d05310cdc5/resonance-canonical')
product = repo / 'carr-library'
evidence = Path(__file__).parent
commit = 'c1d6e1358fcb92e3674e54a58518f6cef8b7c452'
expected_environment = Path('/workspace/scratch/65d05310cdc5/installed-c1d6-qualification/environment')
assert Path(sys.prefix) == expected_environment
source_receipt = json.loads((evidence.parent / 'canonical-product-corrections/canonical-strict.json').read_text())
suites = source_receipt['selected_suites']
assert len(suites) == 16 and len(set(suites)) == 16
assert source_receipt['unique_passed_cases'] == 2574


def git(*arguments):
    return subprocess.check_output(['git', '-C', str(repo), *arguments]).decode().strip()


scopes = ['carr-library/src', 'carr-library/bootstrap', 'carr-library/tests',
          'carr-library/scripts/ci_check.py', 'carr-library/pyproject.toml',
          'carr-library/packaging/source_wheel.py']
assert not git('diff', '--name-only', commit, '--', *scopes)
paths = set(git('ls-tree', '-r', '--name-only', commit, '--',
                'carr-library/src', 'carr-library/bootstrap').splitlines())
paths.update('carr-library/' + suite for suite in suites)
paths.update(['carr-library/tests/conftest.py', 'carr-library/scripts/ci_check.py',
              'carr-library/pyproject.toml', 'carr-library/packaging/source_wheel.py'])


def source_identities():
    return {path: sha256((repo / path).read_bytes()).hexdigest() for path in sorted(paths)}


before = source_identities()
head_before = git('rev-parse', 'HEAD')
environment = dict(os.environ)
for name in ('PYTHONPATH', 'PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'CARR_CI_ALLOW_LOOPBACK'):
    environment.pop(name, None)
environment.update(PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1', PYTHONUNBUFFERED='1',
                   PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', HF_HUB_OFFLINE='1',
                   TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
                   ORT_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1',
                   OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', CARR_FFMPEG='/usr/bin/ffmpeg')
command = [sys.executable, '-B', 'scripts/ci_check.py', '--installed', '--jobs', '1', *suites]
started = monotonic()
started_utc = datetime.now(timezone.utc).isoformat()
free_before = shutil.disk_usage(repo).free
log_path = evidence / 'installed-strict.stdout.log'
with log_path.open('wb') as log:
    process = subprocess.Popen(command, cwd=product, env=environment,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    with process.stdout:
        for line in process.stdout:
            log.write(line)
            log.flush()
            decoded = line.decode('utf-8', errors='replace').rstrip()
            if decoded.startswith(('RUN:', 'PASS:', 'FAIL:', 'Required suites')):
                print(decoded, flush=True)
    returncode = process.wait()
after = source_identities()
head_after = git('rev-parse', 'HEAD')
source_unchanged = before == after and not git('diff', '--name-only', commit, '--', *scopes)
raw = log_path.read_bytes()
decoded = raw.decode('utf-8', errors='replace')
pattern = re.compile(r'^(PASS|FAIL): (tests/[^\r\n]+?): junit_passed=(\d+), failed=(\d+), '
                     r'skipped=(\d+), pytest_exit=(-?\d+), elapsed_seconds=([0-9.]+)$', re.M)
outcomes = [dict(status=status, suite=suite, passed=int(passed), failed=int(failed),
                 skipped=int(skipped), pytest_exit=int(exit_code), elapsed_seconds=float(seconds))
            for status, suite, passed, failed, skipped, exit_code, seconds in pattern.findall(decoded)]
origin_counts = [int(value) for value in re.findall(
    r'^PASS: isolated installed package bytes match this exact source checkout; (\d+) declared Python files$',
    decoded, re.M)]
complete = ([row['suite'] for row in outcomes] == suites and len(outcomes) == 16
            and len(origin_counts) == 16 and set(origin_counts) == {475})
accepted = returncode == 0 and complete and source_unchanged and all(
    row['status'] == 'PASS' and row['passed'] > 0
    and row['failed'] == row['skipped'] == row['pytest_exit'] == 0 for row in outcomes)
accepted = accepted and sum(row['passed'] for row in outcomes) == 2574
record = {
    'schema': 'canonical-installed-qualification/1', 'status': 'PASS' if accepted else 'FAIL',
    'source_commit': commit, 'source_tree': git('rev-parse', commit + '^{tree}'),
    'observed_head_before': head_before, 'observed_head_after': head_after,
    'source_inventory_unchanged_and_equal_to_committed_candidate': source_unchanged,
    'source_sha256_before_and_after': before if source_unchanged else None,
    'source_changes': {path: [before.get(path), after.get(path)] for path in paths
                       if before.get(path) != after.get(path)},
    'started_utc': started_utc, 'elapsed_seconds': monotonic() - started,
    'command': command, 'cwd': str(product), 'returncode': returncode,
    'selected_suites': suites, 'suites': outcomes,
    'unique_passed_cases': sum(row['passed'] for row in outcomes),
    'isolated_installed_origin_checks': len(origin_counts), 'declared_python_files_per_child': origin_counts,
    'python': sys.version, 'pytest': version('pytest'), 'reportlab': version('reportlab'),
    'ffmpeg_version': subprocess.check_output(['/usr/bin/ffmpeg', '-version'], text=True).splitlines()[0],
    'platform': sys.platform, 'log_bytes': len(raw), 'log_sha256': sha256(raw).hexdigest(),
    'free_bytes_before': free_before, 'free_bytes_after': shutil.disk_usage(repo).free,
    'dependency_reuse': 'Dedicated application venv; existing tested dependencies read through a dedicated path entry. Shared test-env was not installed into or modified.',
    'limits': 'Existing product/test budgets and harness unchanged; --installed --jobs 1; no retry.',
    'not_run': ['Windows execution', 'Windows installer build or execution', 'physical playback or NVDA', 'neural model inference'],
}
(evidence / 'installed-strict.json').write_text(json.dumps(record, indent=2) + '\n')
print(json.dumps({key: record[key] for key in ('status', 'returncode', 'unique_passed_cases',
    'isolated_installed_origin_checks', 'elapsed_seconds', 'source_inventory_unchanged_and_equal_to_committed_candidate')}, indent=2), flush=True)
raise SystemExit(0 if accepted else returncode or 1)
