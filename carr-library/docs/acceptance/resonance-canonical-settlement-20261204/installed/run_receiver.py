"""Bind the unchanged installed wheel and ordinary CI gate to published source."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

ROOT = Path('/workspace/scratch/72bb2e44fd80/canonical-settlement-union')
PROJECT = ROOT / 'carr-library'
OUT = Path(__file__).resolve().parent
PRIOR = OUT
SOURCE = 'ddf07060ef122e957e7fb949350eaf4032b9caf3'
TREE = 'f04f195e01b7af046f83df2b5ed67d3ad155d9a4'
BUILD_SOURCE = SOURCE
PYTHON = PRIOR / 'installed-venv/bin/python'
WHEEL = PRIOR / 'wheel/universal_research_library-0.2.0.dev3-py3-none-any.whl'
OBSERVER = PRIOR / 'installed-venv/lib/python3.12/site-packages/_resonance_installed_origin_observer.py'
SUITES = {
    'tests/ingest/test_res12_catalog_acknowledgement.py': 40,
    'tests/ingest/test_res12_catalog_postcheck.py': 12,
    'tests/ingest/test_res12_catalog_publication_recovery.py': 51,
    'tests/ingest/test_res12_terminal_receipt.py': 24,
    'tests/storage/test_res12_storage_transaction_owners.py': 12,
    'tests/ingest/test_res12_ingest_journal_owners.py': 23,
    'tests/storage/test_res12_revision_savepoint_owners.py': 14,
    'tests/ingest/test_res12_sqlite_commit_death.py': 15,
    'tests/ingest/test_res12_catalog_publisher_receipt.py': 32,
    'tests/ingest/test_res12_catalog_commit_ack.py': 42,
}
PATHS = ['carr-library/src', 'carr-library/bootstrap', 'carr-library/packaging',
         'carr-library/scripts', 'carr-library/tests', 'carr-library/pyproject.toml',
         'carr-library/MANIFEST.in', 'carr-library/docs/RUNNING.md']


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(name, value):
    (OUT / name).write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def git(*args):
    return subprocess.check_output(['git', '--no-replace-objects', *args], cwd=ROOT, text=True).strip()


def snapshot():
    paths = subprocess.check_output(['git', 'ls-files', '-z', '--', *PATHS], cwd=ROOT).decode().split('\0')
    files = {path: dict(sha256=sha(ROOT / path), bytes=(ROOT / path).stat().st_size)
             for path in sorted(paths) if path}
    return dict(source_commit=git('rev-parse', 'HEAD'), source_tree=git('rev-parse', 'HEAD^{tree}'),
                files=files, inventory_sha256=hashlib.sha256(json.dumps(
                    files, sort_keys=True, separators=(',', ':')).encode()).hexdigest())


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    sys.modules[name] = result
    spec.loader.exec_module(result)
    return result


assert git('rev-parse', 'HEAD') == SOURCE and git('rev-parse', 'HEAD^{tree}') == TREE
assert git('status', '--porcelain', '--untracked-files=no') == ''
assert sha(PROJECT / 'scripts/ci_check.py') == '5997e2823616a43529e38cb4a7c170df8c333b25533900b0b0c5a576b169fced'
assert sha(OBSERVER) == 'f531f78c308ebb208c4faa1556409ce48d0765a506fae30dce3b4da076304174'
assert 'importlib.import_module' not in OBSERVER.read_text()
assert 'PREBIND' not in OBSERVER.read_text()
assert git('diff', '--name-only', BUILD_SOURCE, SOURCE, '--',
           'carr-library/src', 'carr-library/bootstrap', 'carr-library/pyproject.toml',
           'carr-library/MANIFEST.in') == ''
before = snapshot()
save('source-before.json', before)
save('disk-before.json', {str(path): dict(zip(('total', 'used', 'free'), shutil.disk_usage(path)))
                         for path in (ROOT, Path('/tmp'))})
controller = load('_published_installed_controller', PROJECT / 'scripts/ci_check.py')
verifier = load('_published_source_wheel', PROJECT / 'packaging/source_wheel.py')
wheel_proof = verifier.verify_application_wheel(WHEEL, ROOT, SOURCE)
assert wheel_proof['source_tree'] == TREE
assert wheel_proof['wheel_sha256'] == sha(WHEEL)
save('source-wheel-proof.json', wheel_proof)
environment = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', PYTHONDONTWRITEBYTECODE='1',
                   PIP_NO_INDEX='1', PIP_DISABLE_PIP_VERSION_CHECK='1',
                   HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1', TRANSFORMERS_OFFLINE='1')
for key in ('PYTHONPATH', 'PYTHONHOME', 'RESONANCE_WHEEL_PREBIND', 'RESONANCE_WHEEL_ORIGIN_RECEIPTS'):
    environment.pop(key, None)
check = [str(PYTHON), '-I', '-B', str(OUT / 'verify_origins.py')]
assert controller._run_test_process(check, env=environment, cwd=OUT, timeout=120) == 0
shutil.copyfile(OUT / 'installed-origins.json', OUT / 'installed-origins-before.json')
inventory = json.loads((OUT / 'installed-origins.json').read_text())
assert inventory['declared_python_files'] == 479
environment['RESONANCE_WHEEL_ORIGIN_RECEIPTS'] = str(OUT / 'origins')
command = [str(PYTHON), '-I', '-B', '-X', 'utf8', str(PROJECT / 'scripts/ci_check.py'),
           '--installed', '--jobs', '2', *SUITES]
print('DIRECT_RECEIVER_GATE ' + json.dumps(command), flush=True)
started = time.monotonic()
with (OUT / 'strict-installed-265.log').open('xb') as output:
    result = subprocess.run(command, cwd=PROJECT, env=environment, stdout=output, stderr=subprocess.STDOUT)
elapsed = time.monotonic() - started
environment.pop('RESONANCE_WHEEL_ORIGIN_RECEIPTS')
assert controller._run_test_process(check, env=environment, cwd=OUT, timeout=120) == 0
after = snapshot()
save('source-after.json', after)
save('disk-after.json', {str(path): dict(zip(('total', 'used', 'free'), shutil.disk_usage(path)))
                        for path in (ROOT, Path('/tmp'))})
raw = (OUT / 'strict-installed-265.log').read_text()
reports = [dict(path=p, passed=int(n), failed=int(f), skipped=int(s), pytest_exit=int(e))
           for p, n, f, s, e in re.findall(
               r'^PASS: (tests/[^:]+): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(\d+)', raw, re.M)]
nodes = re.findall(r'(tests/[^\s]+::[^\s]+) PASSED', raw)
rows = {path.name: json.loads(path.read_text()) for path in (OUT / 'origins').glob('*.json')}
children = {name: row for name, row in rows.items() if '--multiprocessing-fork' in row['original_argv']}
parents = {}
for name, row in rows.items():
    if name not in children:
        for suite in SUITES:
            if row['argv'][-1] == str(PROJECT / suite):
                assert suite not in parents
                parents[suite] = name
test_ok = (result.returncode == 0 and {row['path']: row['passed'] for row in reports} == SUITES
           and len(reports) == 10 and len(nodes) == len(set(nodes)) == 265
           and all(row['failed'] == row['skipped'] == row['pytest_exit'] == 0 for row in reports))
origin_ok = (len(children) == 9 and len(parents) == 10 and len(rows) == 19
             and all(row['status'] == 'PASS' and not row['errors'] for row in rows.values()))
summary = dict(status='PASS' if test_ok and origin_ok and before == after else 'FAIL',
               source_commit=SOURCE, source_tree=TREE, source_unchanged=before == after,
               source_files=len(before['files']), source_inventory_sha256=before['inventory_sha256'],
               source_before_sha256=sha(OUT / 'source-before.json'), source_after_sha256=sha(OUT / 'source-after.json'),
               wheel_original_build_source=BUILD_SOURCE, wheel_reverified_against_published_source=wheel_proof,
               reused_isolated_installation=False, installed_python=str(PYTHON),
               installed_python_files=479, installed_inventory_sha256=sha(OUT / 'installed-origins.json'),
               installed_inventory_unchanged=(OUT / 'installed-origins.json').read_bytes() == (OUT / 'installed-origins-before.json').read_bytes(),
               harness_sha256=sha(PROJECT / 'scripts/ci_check.py'), observer_sha256=sha(OBSERVER),
               environment_prebinding=False, observer_imports_application_packages=False,
               ordinary_ci_check=True, source_reference="local frozen commit; not GitHub publication", command=command, elapsed_seconds=elapsed,
               installed_gate_exit=result.returncode, whole_modules=10, passed=sum(row['passed'] for row in reports),
               distinct_passed_nodes=len(set(nodes)), suites=reports, observed_pytest_processes=len(parents),
               observed_spawned_death_children=len(children), origin_audit_status='PASS' if origin_ok else 'FAIL',
               log_sha256=sha(OUT / 'strict-installed-265.log'), log_bytes=(OUT / 'strict-installed-265.log').stat().st_size,
               native_windows='NOT_RUN')
save('summary.json', summary)
save('completed-test-nodes.json', dict(source_commit=SOURCE, status='PASS' if test_ok else 'FAIL', node_ids=sorted(nodes)))
modules = {}
processes = []
for name, row in sorted(rows.items()):
    for module, data in row['loaded_modules'].items():
        assert module not in modules or modules[module] == data
        modules[module] = data
    processes.append(dict(original_receipt=name, sha256=sha(OUT / 'origins' / name),
                          pid=row['pid'], parent_pid=row['parent_pid'], argv=row['argv'], reason=row['reason'],
                          status=row['status'], spawn_child=name in children,
                          loaded_count=row['loaded_count'], loaded_modules=sorted(row['loaded_modules'])))
save('loaded-production-audit.json', dict(source_commit=SOURCE, source_tree=TREE,
     status='PASS' if origin_ok else 'FAIL', environment_prebinding=False,
     observer_sha256=summary['observer_sha256'], observer_imports_application_packages=False,
     verified_pytest_processes=len(parents), verified_spawned_death_children=len(children),
     test_processes=parents, unique_loaded_production_modules=len(modules),
     loaded_module_inventory=modules, processes=processes,
     test_source_files={suite: before['files']['carr-library/' + suite] for suite in SUITES}))
print(json.dumps(summary, indent=2), flush=True)
assert summary['status'] == 'PASS' and summary['installed_inventory_unchanged']
assert git('status', '--porcelain', '--untracked-files=no') == ''
assert sha(WHEEL) == wheel_proof['wheel_sha256']
