"""Capture the requested serial canonical qualification without modifying it."""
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
from threading import Event, Thread
from time import monotonic

root = Path('/workspace/scratch/65d05310cdc5/resonance-canonical')
evidence = Path(__file__).parent
suites = [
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
source = json.loads((evidence / 'source-identity.json').read_text(encoding='utf-8'))
tracked = subprocess.check_output([
    'git', 'ls-files', '-z', '--', 'carr-library/src', 'carr-library/bootstrap',
], cwd=root).decode('utf-8').split('\0')
paths = set(path for path in tracked if path)
paths.update(row['path'] for row in source['paths'])
paths.update('carr-library/' + suite for suite in suites)
paths.update({
    'carr-library/scripts/ci_check.py',
    'carr-library/pyproject.toml',
    'carr-library/packaging/windows-cp311.lock',
    'carr-library/packaging/source_wheel.py',
    'carr-library/MANIFEST.in',
})


def identities():
    return {path: sha256((root / path).read_bytes()).hexdigest()
            for path in sorted(paths)}


before = identities()
base = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
assert base == source['canonical_commit']
for row in source['paths']:
    assert before[row['path']] == row['sha256'], row['path']
environment = dict(os.environ)
environment.update({
    'PYTHONPATH': str(root / 'carr-library/src') + os.pathsep + str(root / 'carr-library'),
    'PYTHONUTF8': '1', 'PYTHONUNBUFFERED': '1', 'PYTHONDONTWRITEBYTECODE': '1',
    'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1', 'HF_HUB_OFFLINE': '1',
    'TRANSFORMERS_OFFLINE': '1', 'HF_HUB_DISABLE_TELEMETRY': '1',
    'DO_NOT_TRACK': '1', 'OPENBLAS_NUM_THREADS': '1', 'OMP_NUM_THREADS': '1',
    'CARR_FFMPEG': '/usr/bin/ffmpeg',
})
command = [sys.executable, '-B', 'scripts/ci_check.py', '--jobs', '1', *suites]
started = monotonic()
started_utc = datetime.now(timezone.utc).isoformat()
resources = []
stopping = Event()


def sample_resources():
    while True:
        resources.append({
            'elapsed_seconds': round(monotonic() - started, 3),
            'workspace_free_bytes': shutil.disk_usage(root).free,
            'tmp_free_bytes': shutil.disk_usage('/tmp').free,
        })
        if stopping.wait(5):
            return


sampler = Thread(target=sample_resources, daemon=True)
sampler.start()
try:
    with (evidence / 'canonical-strict.log').open('wb') as log:
        process = subprocess.Popen(command, cwd=root / 'carr-library', env=environment,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        assert process.stdout is not None
        with process.stdout:
            for line in process.stdout:
                log.write(line)
                log.flush()
                decoded = line.decode('utf-8', errors='replace').rstrip()
                if decoded.startswith(('RUN:', 'PASS:', 'FAIL:', 'Required suites')):
                    print(decoded, flush=True)
        returncode = process.wait()
finally:
    stopping.set()
    sampler.join()
after = identities()
head_after = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
raw = (evidence / 'canonical-strict.log').read_bytes()
outcomes = []
pattern = re.compile(r'^(PASS|FAIL): (tests/[^\r\n]+?): junit_passed=(\d+), failed=(\d+), '
                     r'skipped=(\d+), pytest_exit=(-?\d+), elapsed_seconds=([0-9.]+)$', re.M)
for match in pattern.finditer(raw.decode('utf-8', errors='replace')):
    status, suite, passed, failed, skipped, exit_code, elapsed = match.groups()
    outcomes.append(dict(status=status, suite=suite, passed=int(passed), failed=int(failed),
                         skipped=int(skipped), pytest_exit=int(exit_code), elapsed_seconds=float(elapsed)))
unchanged = before == after and base == head_after
complete = len(outcomes) == len(suites) and [row['suite'] for row in outcomes] == suites
accepted = returncode == 0 and unchanged and complete and all(
    row['status'] == 'PASS' and row['passed'] > 0 and row['failed'] == row['skipped'] == row['pytest_exit'] == 0
    for row in outcomes)
record = dict(
    schema='resonance-canonical-corrections-qualification/1',
    status='PASS' if accepted else 'FAIL',
    base_commit=base, base_tree=source['canonical_tree'],
    qualified_working_source='Uncommitted exact donor bytes on the canonical base; no claim that base commit contains the corrections.',
    source_identity_sha256=sha256((evidence / 'source-identity.json').read_bytes()).hexdigest(),
    started_utc=started_utc, elapsed_seconds=monotonic() - started, command=command,
    returncode=returncode, selected_suites=suites, suites=outcomes,
    unique_passed_cases=sum(row['passed'] for row in outcomes),
    source_unchanged=unchanged, source_sha256_before_and_after=before if unchanged else None,
    source_changes={} if unchanged else {p: [before.get(p), after.get(p)] for p in paths if before.get(p) != after.get(p)},
    python=sys.version, pytest_version=version('pytest'), reportlab_version=version('reportlab'),
    ffmpeg_version=subprocess.check_output(['/usr/bin/ffmpeg', '-version'],text=True).splitlines()[0],
    platform=sys.platform, log_bytes=len(raw), log_sha256=sha256(raw).hexdigest(),
    resource_samples=resources,
    resource_minimum_free_bytes={
        'workspace': min(row['workspace_free_bytes'] for row in resources),
        'tmp': min(row['tmp_free_bytes'] for row in resources),
    },
    limits='Existing product/test budgets and canonical harness unchanged; jobs=1; no retry.',
    not_run=['Windows execution', 'installed package execution', 'full product build'],
)
(evidence / 'canonical-strict.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps({key: record[key] for key in ['status','returncode','unique_passed_cases','elapsed_seconds','source_unchanged','resource_minimum_free_bytes']},indent=2),flush=True)
raise SystemExit(0 if accepted else returncode or 1)
