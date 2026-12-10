"""One ordinary installed qualification of the frozen canonical RES07 port."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import time
from zipfile import ZipFile

OUT = Path(__file__).resolve().parent
BASE = OUT.parent
ROOT = BASE / 'res07-canonical91-port'
PROJECT = ROOT / 'carr-library'
BUILD_PYTHON = '/workspace/scratch/2b7d77fa8f82/resonance/.venv/bin/python'
HEAD = '49d8aa1a0fc980f6ffe1ed8268ac8470818bfca8'
TREE = 'd93d1273a6946a9290ee76fcd2ec224374e46aed'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(name, value):
    (OUT / name).write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def git(*args):
    return subprocess.check_output(['git', '--no-replace-objects', '-C', str(ROOT), *args])


def source_inventory():
    scopes = ['carr-library/src', 'carr-library/bootstrap', 'carr-library/packaging',
              'carr-library/scripts', 'carr-library/tests', 'carr-library/pyproject.toml',
              'carr-library/MANIFEST.in', 'carr-library/docs/RUNNING.md']
    rows = {}
    for row in git('ls-tree', '-rz', '--full-tree', 'HEAD', '--', *scopes).split(b'\0'):
        if not row:
            continue
        header, name = row.split(b'\t', 1)
        mode, kind, expected = header.decode().split()
        name = name.decode()
        assert kind == 'blob' and mode in ('100644', '100755')
        data = (ROOT / name).read_bytes()
        assert hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest() == expected, name
        rows[name] = {'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}
    return {'files': len(rows), 'sha256': hashlib.sha256(
        json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()).hexdigest()}


def package_inventory(site):
    return {str(p.relative_to(site)): sha(p)
            for package in ('carr_library', 'bootstrap')
            for p in sorted((site / package).rglob('*.py'))}


assert git('rev-parse', 'HEAD').decode().strip() == HEAD
assert git('rev-parse', 'HEAD^{tree}').decode().strip() == TREE
assert not git('status', '--porcelain').strip()
before = source_inventory()
source_log = (OUT / 'source.log').read_text()
pattern = r'^PASS: (.+?): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(\d+), elapsed_seconds=([\d.]+)'


def reports(raw):
    return [dict(module=p, passed=int(n), failed=int(f), skipped=int(s), pytest_exit=int(e), seconds=float(t))
            for p, n, f, s, e, t in re.findall(pattern, raw, re.M)]


source_rows = reports(source_log)
assert json.loads((OUT / 'source-exit.json').read_text())['exit_code'] == 0
assert len(source_rows) == 11 and sum(r['passed'] for r in source_rows) == 369
assert all(r['failed'] == r['skipped'] == r['pytest_exit'] == 0 for r in source_rows)
product_modules = json.loads((BASE / 'pr2170-corrected-files.json').read_text())['qualification_modules']
suites = [*product_modules, 'tests/packaging/test_installed_bulk_qualification.py']
assert len(suites) == len(set(suites)) == 9
environment = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',
                   PIP_NO_INDEX='1', PIP_DISABLE_PIP_VERSION_CHECK='1', HF_HUB_OFFLINE='1',
                   HF_HUB_DISABLE_TELEMETRY='1', TRANSFORMERS_OFFLINE='1', CARR_FFMPEG='/usr/bin/ffmpeg')
for key in ('PYTHONPATH', 'PYTHONHOME', 'RESONANCE_WHEEL_PREBIND', 'RESONANCE_WHEEL_ORIGIN_RECEIPTS'):
    environment.pop(key, None)
venv = OUT / 'installed-venv'
python = venv / 'bin/python'
wheel_dir = OUT / 'wheel'
wheel_dir.mkdir()
wheel = wheel_dir / 'universal_research_library-0.2.0.dev3-py3-none-any.whl'
commands = [
    [BUILD_PYTHON, '-B', '-m', 'pip', 'wheel', '--no-index', '--no-deps', '--no-build-isolation',
     '--wheel-dir', str(wheel_dir), str(PROJECT)],
    [BUILD_PYTHON, '-B', '-m', 'venv', '--without-pip', str(venv)],
    [BUILD_PYTHON, '-B', '-m', 'pip', '--python', str(python), 'install', '--no-index', '--no-deps',
     '--no-compile', str(wheel)],
]
save('build-command.json', {'cwd': str(PROJECT), 'commands': commands})
with (OUT / 'build-install.log').open('xb') as log:
    for command in commands:
        result = subprocess.run(command, cwd=PROJECT, env=environment, stdout=log, stderr=subprocess.STDOUT)
        assert result.returncode == 0, (command, result.returncode)
site = venv / 'lib/python3.12/site-packages'
dependencies = ['/workspace/scratch/2b7d77fa8f82/resonance/.venv/lib/python3.12/site-packages',
                '/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/site-packages']
(site / 'qualification_dependencies.pth').write_text('\n'.join(dependencies) + '\n')
spec = importlib.util.spec_from_file_location('_res07_source_wheel', PROJECT / 'packaging/source_wheel.py')
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)
wheel_proof = verifier.verify_application_wheel(wheel, ROOT, HEAD)
assert wheel_proof['source_tree'] == TREE and wheel_proof['required_runtime_files'] == 482
save('wheel-proof.json', wheel_proof)
installed_before = package_inventory(site)
assert len(installed_before) == 482
with ZipFile(wheel) as archive:
    for name, digest in installed_before.items():
        assert hashlib.sha256(archive.read(name)).hexdigest() == digest
save('installed-inventory.json', installed_before)
command = [str(python), '-I', '-B', '-X', 'utf8', str(PROJECT / 'scripts/ci_check.py'),
           '--installed', '--jobs', '2', *suites]
save('installed-command.json', {'cwd': str(PROJECT), 'argv': command,
     'environment': {k: environment[k] for k in ('PYTHONDONTWRITEBYTECODE', 'PYTEST_DISABLE_PLUGIN_AUTOLOAD',
        'PIP_NO_INDEX', 'HF_HUB_OFFLINE', 'HF_HUB_DISABLE_TELEMETRY', 'TRANSFORMERS_OFFLINE', 'CARR_FFMPEG')},
     'dependency_paths': dependencies, 'environment_prebinding': False})
print('EXACT_TREE', TREE, 'WHEEL', wheel_proof['wheel_sha256'], 'RUNTIME', len(installed_before), flush=True)
print('RUNNING_ORDINARY_INSTALLED', len(suites), 'whole modules', flush=True)
started = time.monotonic()
with (OUT / 'installed.log').open('xb') as log:
    result = subprocess.run(command, cwd=PROJECT, env=environment, stdout=log, stderr=subprocess.STDOUT)
elapsed = time.monotonic() - started
raw = (OUT / 'installed.log').read_text()
rows = reports(raw)
nodes = re.findall(r'((?:tests|scripts/qualification)/[^\s]+::[^\s]+) PASSED', raw)
source_nodes = re.findall(r'((?:tests|scripts/qualification)/[^\s]+::[^\s]+) PASSED', source_log)
identities = re.findall(r'^PASS: isolated installed package bytes match this exact source checkout; (\d+) declared Python files$', raw, re.M)
after = source_inventory()
installed_after = package_inventory(site)
source_product_nodes = {n for n in source_nodes if any(n.startswith(s + '::') for s in suites)}
ok = (result.returncode == 0 and len(rows) == 9 and {r['module'] for r in rows} == set(suites)
      and sum(r['passed'] for r in rows) == 271 and len(nodes) == len(set(nodes)) == 271
      and all(r['failed'] == r['skipped'] == r['pytest_exit'] == 0 for r in rows)
      and source_product_nodes == set(nodes) and identities == ['482'] * 9
      and before == after and installed_before == installed_after)
summary = {'status': 'PASS' if ok else 'FAIL', 'source_commit': HEAD, 'source_tree': TREE,
           'source': {'whole_modules': len(source_rows), 'passing_parent_cases': sum(r['passed'] for r in source_rows),
                      'distinct_parent_nodes': len(set(source_nodes)), 'subreports': sum(map(int, re.findall(r'(\d+) subtests passed', source_log))),
                      'reports': source_rows, 'log_sha256': sha(OUT / 'source.log')},
           'installed': {'whole_modules': len(rows), 'passing_parent_cases': sum(r['passed'] for r in rows),
                         'distinct_parent_nodes': len(set(nodes)), 'subreports': sum(map(int, re.findall(r'(\d+) subtests passed', raw))),
                         'reports': rows, 'exit_code': result.returncode, 'seconds': elapsed,
                         'identity_checks': len(identities), 'python_files_per_check': 482,
                         'node_set_equals_matching_source_modules': source_product_nodes == set(nodes),
                         'log_sha256': sha(OUT / 'installed.log')},
           'source_before': before, 'source_after': after, 'source_unchanged': before == after,
           'installed_inventory_sha256': sha(OUT / 'installed-inventory.json'),
           'installed_inventory_unchanged': installed_before == installed_after,
           'environment_prebinding': False, 'observer_installed': False,
           'wheel': wheel_proof, 'windows_native': 'NOT_RUN', 'full_bulk_6786': 'NOT_RUN',
           'model_inference': 'NOT_RUN', 'owner_workflow_changed': False}
save('summary.json', summary)
print(json.dumps(summary, indent=2), flush=True)
assert not git('status', '--porcelain', '--untracked-files=no').strip()
assert sha(wheel) == wheel_proof['wheel_sha256']
assert ok
