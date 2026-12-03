from pathlib import Path
import datetime
import hashlib
import json
import os
import re
import runpy
import subprocess
import sys
import xml.etree.ElementTree as ET

label, expected, mode = sys.argv[1:]
root = Path('/dev/shm/res11-live-recovery-replay-20261203')
product = root / 'carr-library'
evidence = Path('/workspace/scratch/4ef7c988a7b5/runtime-evidence/live-recovery-eb1-20261203')
interpreter = '/tmp/res11-generic-handoff-venv-20261203/bin/python'
def git(*args):
    return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()
assert git('rev-parse', 'HEAD') == expected
temp = Path('/dev/shm/res11-recovery-tests-20261203')
temp.mkdir(exist_ok=True)
env = dict(os.environ)
env.update(PYTHONDONTWRITEBYTECODE='1', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',
    PYTHONPATH=os.pathsep.join([str(product / 'src'), str(product)]), TMPDIR=str(temp),
    ORT_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_TELEMETRY='1',
    HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'CARR_CI_ALLOW_LOOPBACK'):
    env.pop(key, None)
if mode == 'nodes':
    code = 'REQUIRE_ALL_COLLECTED = True\n' + runpy.run_path(str(product / 'scripts/ci_check.py'))['PYTEST_CHILD']
    cmd = [interpreter, '-I', '-B', '-c', code, 'offline', 'source', str(product),
        '-o', 'addopts=', '-o', 'xfail_strict=true', '-vv', '--junitxml',
        str(evidence / (label + '.xml')), '--basetemp', str(temp / label),
        'tests/security/test_managed_academic_migration.py::test_committed_runnable_b_recovery_preserves_new_editions_notes_and_sources']
elif mode == 'modules':
    cmd = [interpreter, '-I', '-B', 'scripts/ci_check.py', '--jobs', '2',
        'tests/security/test_managed_academic_migration.py',
        'tests/security/test_managed_maintenance_entry.py',
        'tests/security/test_managed_installation.py']
else:
    raise ValueError(mode)
record = dict(commit=expected, tree=git('rev-parse', 'HEAD^{tree}'),
    source_tree=git('rev-parse', 'HEAD:carr-library/src'),
    cwd=str(product), command=cmd, environment={k: env[k] for k in
        ('PYTHONDONTWRITEBYTECODE', 'PYTEST_DISABLE_PLUGIN_AUTOLOAD', 'PYTHONPATH',
         'TMPDIR', 'ORT_DISABLE_TELEMETRY', 'HF_HUB_DISABLE_TELEMETRY',
         'HF_HUB_OFFLINE', 'TRANSFORMERS_OFFLINE', 'DO_NOT_TRACK')},
    started_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    source_status_before=git('status', '--porcelain=v1', '--untracked-files=all'),
    mode=mode)
assert record['source_status_before'] == ''
record['interpreter'] = json.loads(subprocess.check_output([interpreter, '-I', '-B', '-c',
    "import sys,sqlite3,importlib.metadata as m,json; print(json.dumps(dict(executable=sys.executable,prefix=sys.prefix,python=sys.version,sqlite=sqlite3.sqlite_version,pytest=m.version('pytest'),tuf=m.version('tuf'),securesystemslib=m.version('securesystemslib'),application_installed=bool(list(m.distributions(name='universal-research-library'))))))"], text=True))
assert record['interpreter']['application_installed'] is False
(evidence / (label + '-invocation.json')).write_text(json.dumps(record, indent=2) + '\n')
log = evidence / (label + '.log')
with log.open('wb') as output:
    result = subprocess.run(cmd, cwd=product, env=env, stdout=output, stderr=subprocess.STDOUT)
record.update(exit_code=result.returncode,
    finished_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    source_status_after=git('status', '--porcelain=v1', '--untracked-files=all'),
    log_sha256=hashlib.sha256(log.read_bytes()).hexdigest())
if mode == 'nodes':
    cases = list(ET.parse(evidence / (label + '.xml')).iter('testcase'))
    record['junit'] = dict(cases=len(cases),
        failures=sum(x.find('failure') is not None for x in cases),
        errors=sum(x.find('error') is not None for x in cases),
        skips=sum(x.find('skipped') is not None for x in cases))
else:
    rows = re.findall(r'^(PASS|FAIL): (tests/[^:]+): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(\d+)', log.read_text(), re.M)
    record['modules'] = [dict(verdict=r[0], path=r[1], passed=int(r[2]), failed=int(r[3]), skipped=int(r[4]), pytest_exit=int(r[5])) for r in rows]
    record['totals'] = {k: sum(row[k] for row in record['modules']) for k in ('passed', 'failed', 'skipped')}
    record['required_modules'] = 3
    record['collected_modules'] = len(rows)
(evidence / (label + '-result.json')).write_text(json.dumps(record, indent=2) + '\n')
print(json.dumps({k: v for k, v in record.items() if k not in ('command', 'environment')}, indent=2))
print(log.read_text()[-6500:])
