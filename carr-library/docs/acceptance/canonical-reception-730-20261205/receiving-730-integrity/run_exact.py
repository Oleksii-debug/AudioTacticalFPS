"""Record one actual strict source or installed run against a committed tree."""
import argparse
from datetime import datetime, timezone
import gzip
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

SUITES = [
    'tests/audio/test_res08_declared_extent.py',
    'tests/audio/test_res08_matroska_extent.py',
    'tests/audio/test_res08_avi_extent.py',
    'tests/audio/test_media_conversion.py',
    'tests/audio/test_res08_mov_extent.py',
    'tests/audio/test_res08_asf_extent.py',
    'tests/reader/test_res02_capture_original.py',
    'tests/citations/test_text_attestation.py',
    'tests/citations/test_res10_attestation_cancellation.py',
    'tests/reader/test_book_source.py',
    'tests/reader/test_reading_desk.py',
    'tests/reader/test_res02_desk_admission.py',
    'tests/reader/test_res02_ordered_selection_snapshot.py',
    'tests/conversion/test_publication_text_identity.py',
    'tests/conversion/test_conversion.py',
    'tests/conversion/test_reading_handoff.py',
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, required=True)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--mode', choices=('source', 'installed'), required=True)
    parser.add_argument('--expected-python-files', type=int)
    parser.add_argument('--source-result', type=Path)
    args = parser.parse_args()
    if re.fullmatch('[0-9a-f]{40}', args.commit) is None:
        parser.error('A full committed Git SHA is required.')
    repo = args.repo.resolve(strict=True)
    product = repo / 'carr-library'
    evidence = args.evidence.resolve()
    evidence.mkdir(parents=True, exist_ok=True)

    def git(*arguments):
        return subprocess.check_output(['git', '-C', str(repo), *arguments]).decode().strip()

    assert git('rev-parse', args.commit + '^{commit}') == args.commit
    scopes = ['carr-library/src', 'carr-library/bootstrap', 'carr-library/tests',
              'carr-library/scripts/ci_check.py', 'carr-library/pyproject.toml',
              'carr-library/packaging/source_wheel.py', 'carr-library/MANIFEST.in',
              'carr-library/docs/RUNNING.md']
    assert not git('diff', '--name-only', args.commit, '--', *scopes)
    assert not git('ls-files', '--others', '--exclude-standard', '--', *scopes)
    paths = set(git('ls-tree', '-r', '--name-only', args.commit, '--',
                    'carr-library/src', 'carr-library/bootstrap').splitlines())
    paths.update('carr-library/' + suite for suite in SUITES)
    paths.update(path for path in git('ls-tree', '-r', '--name-only', args.commit,
                 '--', 'carr-library/tests').splitlines() if path.endswith('/conftest.py'))
    paths.update(scopes[3:])

    def identities():
        return {path: sha256((repo / path).read_bytes()).hexdigest() for path in sorted(paths)}

    prior = None
    if args.mode == 'installed':
        if args.expected_python_files is None or args.source_result is None:
            parser.error('Installed mode requires actual wheel inventory and source result.')
        prior = json.loads(args.source_result.read_text())
        assert prior['status'] == 'PASS' and prior['source_commit'] == args.commit
        assert prior['selected_suites'] == SUITES
    before = identities()
    head_before = git('rev-parse', 'HEAD')
    env = dict(os.environ)
    for name in ('PYTHONPATH', 'PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'CARR_CI_ALLOW_LOOPBACK'):
        env.pop(name, None)
    env.update(PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1', PYTHONUNBUFFERED='1',
               PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', HF_HUB_OFFLINE='1',
               TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
               ORT_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1',
               OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', CARR_FFMPEG='/usr/bin/ffmpeg')
    command = [sys.executable, '-B', 'scripts/ci_check.py']
    if args.mode == 'installed':
        command.append('--installed')
    command += ['--jobs', '1', *SUITES]
    stem = args.mode + '-strict'
    log_path = evidence / (stem + '.stdout.log')
    started_utc = datetime.now(timezone.utc).isoformat()
    started = monotonic()
    free_before = {path: shutil.disk_usage(path).free for path in (str(repo), '/tmp')}
    with log_path.open('xb') as log:
        process = subprocess.Popen(command, cwd=product, env=env,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        with process.stdout:
            for line in process.stdout:
                log.write(line)
                log.flush()
                decoded = line.decode('utf-8', errors='replace').rstrip()
                if decoded.startswith(('RUN:', 'PASS:', 'FAIL:', 'Required suites')):
                    print(decoded, flush=True)
        returncode = process.wait()
    elapsed = monotonic() - started
    after = identities()
    unchanged = before == after and not git('diff', '--name-only', args.commit, '--', *scopes)
    unchanged = unchanged and not git('ls-files', '--others', '--exclude-standard', '--', *scopes)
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
    complete = [row['suite'] for row in outcomes] == SUITES and len(outcomes) == len(SUITES)
    if args.mode == 'installed':
        complete = complete and origin_counts == [args.expected_python_files] * len(SUITES)
        complete = complete and [(r['suite'], r['passed']) for r in outcomes] == [
            (r['suite'], r['passed']) for r in prior['suites']]
    else:
        complete = complete and not origin_counts
    accepted = returncode == 0 and complete and unchanged and all(
        row['status'] == 'PASS' and row['passed'] > 0
        and row['failed'] == row['skipped'] == row['pytest_exit'] == 0 for row in outcomes)
    zipped = gzip.compress(raw, compresslevel=9, mtime=0)
    (evidence / (stem + '.stdout.log.gz')).write_bytes(zipped)
    assert gzip.decompress(zipped) == raw
    receipts = b''.join(line for line in raw.splitlines(keepends=True)
                        if line.startswith((b'RUN:', b'PASS:', b'FAIL:', b'Required suites')))
    (evidence / (stem + '.receipts.log')).write_bytes(receipts)
    record = dict(schema='canonical-integration-retake/1', status='PASS' if accepted else 'FAIL',
        mode=args.mode, source_commit=args.commit, source_tree=git('rev-parse', args.commit + '^{tree}'),
        observed_head_before=head_before, observed_head_after=git('rev-parse', 'HEAD'),
        source_inventory_unchanged_and_equal_to_committed_candidate=unchanged,
        source_sha256_before_and_after=before if unchanged else None,
        source_changes={path: [before.get(path), after.get(path)] for path in paths
                        if before.get(path) != after.get(path)},
        started_utc=started_utc, elapsed_seconds=elapsed, command=command, cwd=str(product),
        returncode=returncode, selected_suites=SUITES, suites=outcomes,
        unique_passed_cases=sum(row['passed'] for row in outcomes),
        isolated_installed_origin_checks=len(origin_counts), declared_python_files_per_child=origin_counts,
        python=sys.version, python_executable=sys.executable, python_prefix=sys.prefix,
        pytest=version('pytest'), reportlab=version('reportlab'), platform=sys.platform,
        ffmpeg_version=subprocess.check_output(['/usr/bin/ffmpeg', '-version'], text=True).splitlines()[0],
        log_bytes=len(raw), log_sha256=sha256(raw).hexdigest(),
        compressed_log=stem + '.stdout.log.gz', compressed_bytes=len(zipped),
        compressed_sha256=sha256(zipped).hexdigest(), lossless_round_trip_verified=True,
        free_bytes_before=free_before,
        free_bytes_after={path: shutil.disk_usage(path).free for path in free_before},
        dependency_reuse='Own application venv; existing dependencies read through a dedicated path entry. Shared test-env not modified.',
        limits='Existing product/test budgets and harness unchanged; jobs1; no retry.',
        not_run=['Windows execution', 'Windows installer build or execution', 'physical playback or NVDA', 'neural model inference'])
    (evidence / (stem + '.json')).write_text(json.dumps(record, indent=2) + '\n')
    print(json.dumps({key: record[key] for key in ('status', 'mode', 'returncode', 'unique_passed_cases',
        'isolated_installed_origin_checks', 'elapsed_seconds',
        'source_inventory_unchanged_and_equal_to_committed_candidate')}, indent=2), flush=True)
    return 0 if accepted else returncode or 1


if __name__ == '__main__':
    raise SystemExit(main())
