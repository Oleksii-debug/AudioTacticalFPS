"""Fresh acceptance of the recovered public source; retains original process output."""
from datetime import datetime, timezone
from hashlib import sha256
import importlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import time

EVIDENCE = Path(__file__).resolve().parent
SOURCE = EVIDENCE / 'source'
PROJECT = SOURCE / 'carr-library'
PYTHON = Path('/workspace/scratch/9f892dd08f7e/ocr-test-env/bin/python')
MODELS = Path('/workspace/scratch/060ec3625a11/receiver-tessdata')
TEMP = Path('/tmp/ocr-owner-public-native-9f892')
EXPECTED_COMMIT = '80d66d8034a9acc95fd06056c8b3e67091757a6e'
EXPECTED_TREE = 'eabd07316dc9b54c4d22dab0885a6dd416120282'
SUITES = [
    'tests/extract/test_manual_ocr_rotation.py',
    'tests/extract/test_ocr_language_detection.py',
    'tests/extract/test_ocr_languages.py',
    'tests/ui/test_ocr_language_dialog.py',
    'tests/ui/test_res13_ocr_selector_locale.py',
    'tests/conversion/test_automatic_ocr.py',
    'tests/extract/test_manual_ocr_rotation_native.py',
    'tests/conversion/test_manual_rotation_conversion.py',
    'tests/storage/test_manual_ocr_rotation_replay.py',
]
EXPECTED_COUNTS = [38, 35, 109, 44, 293, 6, 16, 4, 2]
BULK = 'tests/packaging/test_installed_bulk_qualification.py'

def now():
    return datetime.now(timezone.utc).isoformat()

def git(*args):
    return subprocess.check_output(['git', *args], cwd=SOURCE, text=True).strip()

def write_json(name, data):
    (EVIDENCE / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

def file_record(path):
    raw = path.read_bytes()
    return {'path': str(path), 'size': len(raw), 'sha256': sha256(raw).hexdigest()}

TEMP.mkdir(parents=True, exist_ok=True)
assert git('rev-parse', 'HEAD') == EXPECTED_COMMIT
assert git('rev-parse', 'HEAD^{tree}') == EXPECTED_TREE
assert not git('status', '--porcelain')
identity = {'captured_at': now(), 'source_commit': EXPECTED_COMMIT, 'source_tree': EXPECTED_TREE,
            'source_path': str(SOURCE), 'origin': git('remote', 'get-url', 'origin'), 'tracked_clean_before': True,
            'status': 'FRESH_PUBLIC_SOURCE_EXECUTION',
            'history': 'The earlier private /tmp checkout and original owner logs were lost during the host reset. This execution creates new logs; it does not reconstruct or relabel the lost originals.'}
write_json('code-identity.json', identity)

env = dict(os.environ)
env.update(TMPDIR=str(TEMP), TESSDATA_PREFIX=str(MODELS), PYTHONDONTWRITEBYTECODE='1',
           PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
packages = {}
for distribution in ['pytest', 'Pillow', 'numpy', 'py3langid', 'rapidfuzz', 'pypdfium2', 'PyYAML']:
    info = importlib.metadata.distribution(distribution)
    packages[distribution] = {'version': info.version, 'distribution_root': str(info.locate_file(''))}
modules = {name: str(importlib.import_module(name).__file__)
           for name in ['pytest', 'PIL', 'numpy', 'py3langid', 'rapidfuzz', 'pypdfium2']}
tesseract = shutil.which('tesseract')
assert tesseract
version = subprocess.run([tesseract, '--version'], env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, check=True)
(EVIDENCE / 'tesseract-version.txt').write_bytes(version.stdout)
spec = importlib.util.spec_from_file_location('selected_pinned_tessdata', PROJECT / 'src/carr_library/extract/pinned_tessdata.py')
pinned = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pinned)
model_receipts = {}
for name, (size, digest) in {**pinned.MODELS, 'osd': pinned.OSD_MODEL}.items():
    row = file_record(MODELS / (name + '.traineddata'))
    assert row['size'] == size and row['sha256'] == digest, name
    model_receipts[name] = row
write_json('environment-identity.json', {'captured_at': now(), 'python': sys.version,
    'python_executable': sys.executable, 'python_prefix': sys.prefix, 'platform': platform.platform(),
    'packages': packages, 'module_origins': modules, 'tesseract': tesseract,
    'tesseract_version_file': 'tesseract-version.txt', 'model_revision': pinned.REVISION,
    'model_policy': pinned.POLICY, 'models': model_receipts,
    'qualification_environment': {key: env[key] for key in ['TMPDIR', 'TESSDATA_PREFIX', 'PYTHONDONTWRITEBYTECODE', 'PYTEST_DISABLE_PLUGIN_AUTOLOAD']}})
commands = [
    ('source-strict.log', [str(PYTHON), '-B', 'scripts/ci_check.py', '--jobs', '1', *SUITES]),
    ('bulk-policy.log', [str(PYTHON), '-B', 'scripts/ci_check.py', '--jobs', '1', BULK]),
]
reproduction = ['#!/usr/bin/env bash', 'set -euo pipefail', 'cd ' + shlex.quote(str(PROJECT))]
for key in ['TMPDIR', 'TESSDATA_PREFIX', 'PYTHONDONTWRITEBYTECODE', 'PYTEST_DISABLE_PLUGIN_AUTOLOAD']:
    reproduction.append('export ' + key + '=' + shlex.quote(env[key]))
reproduction.append('mkdir -p "$TMPDIR"')
for name, command in commands:
    reproduction.append(shlex.join(command) + ' > ' + shlex.quote(str(EVIDENCE / (name + '.rerun'))) + ' 2>&1')
(EVIDENCE / 'reproduce.sh').write_text('\n'.join(reproduction) + '\n', encoding='utf-8')
metadata = {'source_commit': EXPECTED_COMMIT, 'source_tree': EXPECTED_TREE,
            'started_at': now(), 'actual_windows_status': 'NOT_RUN',
            'actual_installed_bundle_status': 'NOT_RUN', 'runs': []}
for name, command in commands:
    row = {'log': name, 'command': command, 'cwd': str(PROJECT), 'started_at': now(), 'status': 'RUNNING'}
    metadata['runs'].append(row)
    write_json('run-metadata.json', metadata)
    started = time.monotonic()
    with (EVIDENCE / name).open('xb') as output:
        result = subprocess.run(command, cwd=PROJECT, env=env, stdout=output, stderr=subprocess.STDOUT)
    row.update(status='COMPLETED', ended_at=now(), exit_code=result.returncode,
               wall_seconds=round(time.monotonic() - started, 6), **file_record(EVIDENCE / name))
    write_json('run-metadata.json', metadata)
metadata.update(ended_at=now(), tracked_clean_after=not git('status', '--porcelain'))
assert metadata['tracked_clean_after']
assert git('rev-parse', 'HEAD') == EXPECTED_COMMIT and git('rev-parse', 'HEAD^{tree}') == EXPECTED_TREE
write_json('run-metadata.json', metadata)
pattern = r'^PASS: (.+?): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(\d+), elapsed_seconds=([\d.]+)$'
receipts = []
for match in re.finditer(pattern, (EVIDENCE / 'source-strict.log').read_text(encoding='utf-8'), re.M):
    name, passed, failed, skipped, exit_code, seconds = match.groups()
    receipts.append({'module': name, 'passed': int(passed), 'failed': int(failed), 'skipped': int(skipped),
                     'pytest_exit': int(exit_code), 'elapsed_seconds': float(seconds)})
bulk_text = (EVIDENCE / 'bulk-policy.log').read_text(encoding='utf-8')
bulk_match = re.search(pattern, bulk_text, re.M)
valid = ([r['module'] for r in receipts] == SUITES
         and [r['passed'] for r in receipts] == EXPECTED_COUNTS
         and all(r['failed'] == r['skipped'] == r['pytest_exit'] == 0 for r in receipts)
         and all(r['exit_code'] == 0 for r in metadata['runs'])
         and bulk_match is not None and bulk_match[1] == BULK
         and tuple(map(int, bulk_match.group(2, 3, 4, 5))) == (28, 0, 0, 0)
         and re.search(r'28 passed, 45 subtests passed', bulk_text) is not None)
summary = {'source_commit': EXPECTED_COMMIT, 'source_tree': EXPECTED_TREE,
           'status': 'PASS' if valid else 'FAIL', 'source_modules': receipts,
           'source_passed': sum(r['passed'] for r in receipts), 'expected_source_passed': 547,
           'bulk_policy_passed': int(bulk_match[2]) if bulk_match else None,
           'bulk_policy_subtests_passed': 45 if '45 subtests passed' in bulk_text else None,
           'all_process_exits': [r['exit_code'] for r in metadata['runs']],
           'actual_windows_status': 'NOT_RUN', 'actual_installed_bundle_status': 'NOT_RUN',
           'fresh_execution': True, 'old_owner_raw_logs': 'LOST_DURING_HOST_RESET_NOT_RECONSTRUCTED'}
write_json('summary.json', summary)
files = ['run_acceptance.py', 'code-identity.json', 'environment-identity.json', 'tesseract-version.txt',
         'reproduce.sh', 'run-metadata.json', 'source-strict.log', 'bulk-policy.log', 'summary.json']
write_json('sha256-manifest.json', {name: file_record(EVIDENCE / name) for name in files})
print(json.dumps(summary, indent=2), flush=True)
raise SystemExit(0 if valid else 1)
