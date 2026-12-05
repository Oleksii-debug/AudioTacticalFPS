"""One ordinary installed qualification of the exact final composed Git tree."""
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from zipfile import ZipFile

BASE = Path('/workspace/scratch/72bb2e44fd80')
ROOT = BASE / 'catalog-voice-final-installed-source'
PROJECT = ROOT / 'carr-library'
OUT = BASE / 'catalog-voice-final-validation'
BUILD_PYTHON = '/workspace/scratch/2b7d77fa8f82/resonance/.venv/bin/python'
TREE = '2e14aa828c76c71a3a0a2fcf5fb462c7284df8a3'
PUBLISHED_SOURCE = '09ecdb683c2d6b3b831d3a8de4d298dcd13f10c1'
OUT.mkdir(exist_ok=True)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(name, value):
    (OUT / name).write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def git(*args):
    return subprocess.check_output(['git', '--no-replace-objects', '-C', str(ROOT), *args])


def inventory():
    paths = ['carr-library/src', 'carr-library/bootstrap', 'carr-library/packaging',
             'carr-library/scripts', 'carr-library/tests', 'carr-library/pyproject.toml',
             'carr-library/MANIFEST.in', 'carr-library/docs/RUNNING.md']
    entries = {}
    for row in git('ls-tree', '-rz', '--full-tree', 'HEAD', '--', *paths).split(b'\0'):
        if not row:
            continue
        header, name = row.split(b'\t', 1)
        mode, kind, expected = header.decode().split()
        assert kind == 'blob' and mode in ('100644', '100755')
        name = name.decode()
        data = (ROOT / name).read_bytes()
        actual = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
        assert actual == expected, name
        entries[name] = {'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}
    digest = hashlib.sha256(json.dumps(entries, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return {'files': len(entries), 'sha256': digest}


def installed_inventory(site):
    return {str(p.relative_to(site)): sha(p)
            for package in ('carr_library', 'bootstrap')
            for p in sorted((site / package).rglob('*.py'))}


source = git('rev-parse', 'HEAD').decode().strip()
assert git('rev-parse', 'HEAD^{tree}').decode().strip() == TREE
running = PROJECT / 'docs/RUNNING.md'
running.parent.mkdir(parents=True, exist_ok=True)
running.write_bytes(git('show', 'HEAD:carr-library/docs/RUNNING.md'))
before = inventory()
assert not git('status', '--porcelain', '--untracked-files=no').strip()
voice = json.loads((BASE / 'openvoice77-installed-command.json').read_text())['argv'][7:]
assert len(voice) == 20 and voice[0].startswith('tests/')
old_driver = ast.parse((BASE / 'canonical-settlement-installed-validation/run_receiver.py').read_text())
catalog = next(ast.literal_eval(n.value) for n in old_driver.body
               if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'SUITES' for t in n.targets))
suites = [*voice, *catalog, 'tests/audio/test_clip_consolidation.py',
          'tests/audio/test_res04_consolidation_receipt_bounds.py']
assert len(suites) == len(set(suites)) == 32
environment = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',
                   PIP_NO_INDEX='1', PIP_DISABLE_PIP_VERSION_CHECK='1', HF_HUB_OFFLINE='1',
                   HF_HUB_DISABLE_TELEMETRY='1', TRANSFORMERS_OFFLINE='1', CARR_FFMPEG='/usr/bin/ffmpeg')
for key in ('PYTHONPATH', 'PYTHONHOME', 'RESONANCE_WHEEL_PREBIND', 'RESONANCE_WHEEL_ORIGIN_RECEIPTS'):
    environment.pop(key, None)
venv = OUT / 'installed-venv'
python = venv / 'bin/python'
wheel_dir = OUT / 'wheel'
wheel_dir.mkdir(exist_ok=True)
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
spec = importlib.util.spec_from_file_location('_final_source_wheel', PROJECT / 'packaging/source_wheel.py')
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)
wheel_proof = verifier.verify_application_wheel(wheel, ROOT, source)
assert wheel_proof['source_tree'] == TREE and wheel_proof['required_runtime_files'] == 479
save('wheel-proof.json', wheel_proof)
installed_before = installed_inventory(site)
assert len(installed_before) == 479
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
log_path = OUT / 'installed-32.log'
with log_path.open('xb') as log:
    result = subprocess.run(command, cwd=PROJECT, env=environment, stdout=log, stderr=subprocess.STDOUT)
elapsed = time.monotonic() - started
raw = log_path.read_text()
reports = [dict(path=p, junit_passed=int(n), failed=int(f), skipped=int(s), pytest_exit=int(e))
           for p, n, f, s, e in re.findall(
               r'^PASS: (tests/[^:]+): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(\d+)', raw, re.M)]
nodes = re.findall(r'(tests/[^\s]+::[^\s]+) PASSED', raw)
identity_checks = re.findall(r'Installed production identity verified: (\d+) Python files', raw)
after = inventory()
installed_after = installed_inventory(site)
ok = (result.returncode == 0 and len(reports) == 32 and {r['path'] for r in reports} == set(suites)
      and all(r['failed'] == r['skipped'] == r['pytest_exit'] == 0 for r in reports)
      and len(nodes) == len(set(nodes)) == 1362
      and before == after and installed_before == installed_after)
summary = {'status': 'PASS' if ok else 'FAIL', 'source_local_commit': source,
           'published_source_commit': PUBLISHED_SOURCE, 'source_tree': TREE,
           'ordinary_installed_command': command, 'whole_modules': len(reports),
           'distinct_passing_parent_cases': len(set(nodes)), 'passed_node_occurrences': len(nodes),
           'junit_passed_including_subreports': sum(r['junit_passed'] for r in reports),
           'subreports_not_added_to_parent_total': sum(r['junit_passed'] for r in reports) - len(set(nodes)),
           'adverse_reports': re.findall(r'^(?:FAIL|SKIP):.*$', raw, re.M),
           'ci_check_exit': result.returncode, 'elapsed_seconds': elapsed,
           'suites': reports, 'installed_python_files': 479,
           'inventory_message_matches': identity_checks,
           'installed_inventory_sha256': sha(OUT / 'installed-inventory.json'),
           'installed_inventory_unchanged': installed_before == installed_after,
           'source_before': before, 'source_after': after, 'source_unchanged': before == after,
           'wheel': wheel_proof, 'log_sha256': sha(log_path), 'log_bytes': log_path.stat().st_size,
           'environment_prebinding': False, 'observer_installed': False,
           'native_windows': 'NOT_RUN', 'full_bulk_6649': 'NOT_RUN', 'source_rerun': False}
save('summary.json', summary)
print(json.dumps(summary, indent=2), flush=True)
assert not git('status', '--porcelain', '--untracked-files=no').strip()
assert ok
