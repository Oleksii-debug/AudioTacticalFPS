"""Verify 322 exact-product cases and the complete 28-case native controller without native execution."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata as metadata
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import traceback
from time import monotonic
import xml.etree.ElementTree as ET

CONTROL = Path(__file__).resolve().parents[1]
MANIFEST = CONTROL / 'tests/omnivoice_product_source_cases.json'
CHECKED = ('src', 'bootstrap', 'scripts', 'tests', 'packaging', 'pyproject.toml',
           'docs/reference/kx47/studio-fixture')
VERDICT = re.compile(
    r'^(PASS|FAIL): ((?:tests|scripts/qualification|docs/reference)/[^\s:]+\.py): '
    r'junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(-?\d+), '
    r'elapsed_seconds=([0-9.]+)\r?$', re.MULTILINE)


def git(project, *arguments):
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith('GIT_')}
    environment.update(GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0')
    return subprocess.check_output(['git', '--no-replace-objects', '--literal-pathspecs',
        '-c', 'core.fsmonitor=false', '--work-tree=' + str(project.parent), *arguments],
        cwd=project, timeout=30, text=True, encoding='utf-8', env=environment).strip()


def blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def identity(project, manifest, control_commit):
    observed = dict(commit=git(project, 'rev-parse', 'HEAD'),
        tree=git(project, 'rev-parse', 'HEAD^{tree}'),
        source_tree=git(project, 'rev-parse', 'HEAD:carr-library/src'),
        bootstrap_tree=git(project, 'rev-parse', 'HEAD:carr-library/bootstrap'),
        ci_check_blob=blob((project / 'scripts/ci_check.py').read_bytes()))
    if observed != manifest['product'] or git(CONTROL, 'rev-parse', 'HEAD') != control_commit:
        raise ValueError('Source/controller identity differs from the explicit qualification input.')
    for root in (project, CONTROL):
        if git(root, 'status', '--porcelain=v1', '--untracked-files=all',
               '--ignored=matching', '--', *CHECKED):
            raise ValueError('The executable source inventory contains changed or extra files.')
    for row in manifest['modules'] + manifest['compile_files']:
        path = project / row['path']
        raw = path.read_bytes()
        if blob(raw) != row['git_blob_sha1']:
            raise ValueError('A complete source file differs from its pinned bytes: ' + row['path'])
        compile(raw, str(path), 'exec')
    for row in manifest['controller_files']:
        path = CONTROL / row['path']
        raw = path.read_bytes()
        if blob(raw) != row['git_blob_sha1']:
            raise ValueError('A pinned complete controller file changed: ' + row['path'])
        compile(raw, str(path), 'exec')
    return dict(product=observed, control_commit=control_commit,
        control_tree=git(CONTROL, 'rev-parse', 'HEAD^{tree}'),
        manifest_sha256=hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        driver_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())


# The qualifier tests are controller files, so they deliberately do not pass
# through ci_check.run_suite's product-relative path guard. Reuse its exact
# required-test policy and owned process helper with one pinned whole file.
CONTROLLER_CHILD = r"""
import hashlib
import importlib.metadata as _metadata
import importlib.util
import json
from pathlib import Path
import sys
_current_project = Path(sys.argv.pop(1)).resolve(strict=True)
_current_control = Path(sys.argv.pop(1)).resolve(strict=True)
_origin_receipt = Path(sys.argv.pop(1))
for _package in ('carr_library', 'bootstrap'):
    if _package in sys.modules or importlib.util.find_spec(_package) is not None:
        raise RuntimeError('An ambient application package preceded exact source admission.')
for _distribution in ('universal-research-library', 'carr-library'):
    if list(_metadata.distributions(name=_distribution)):
        raise RuntimeError('Application distribution must remain uninstalled.')
sys.path[:0] = [str(_current_project / 'src'), str(_current_project)]
def _load_current(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
_current_ci = _load_current('exact_product_ci_for_controller',
    _current_project / 'scripts/ci_check.py')
_origin_guard = _load_current('exact_product_qualifier_origin_guard',
    _current_control / 'scripts/qualify_omnivoice_avx2_product.py')
_first_controller_error = None
try:
    exec('REQUIRE_ALL_COLLECTED = True\n' + _current_ci.PYTEST_CHILD, globals())
except BaseException as _error:
    _first_controller_error = _error
try:
    _origins = _origin_guard.loaded_origins(_current_project.parent)
    if not _origins or 'carr_library.audio.omnivoice_avx2' not in _origins:
        raise RuntimeError('The complete controller tests did not load the real selected adapter.')
    _origin_guard.save(_origin_receipt, dict(status='PASS',
        product_commit=_origin_guard.PRODUCT_COMMIT, source_origins=_origins,
        ci_check_sha256=hashlib.sha256((_current_project / 'scripts/ci_check.py').read_bytes()).hexdigest(),
        required_policy_sha256=hashlib.sha256(_current_ci.PYTEST_CHILD.encode('utf-8')).hexdigest(),
        application_distribution='ABSENT', model_execution='NOT_RUN'))
    print('OMNIVOICE_CONTROLLER_SOURCE_ORIGINS ' + json.dumps(_origins, sort_keys=True), flush=True)
except BaseException as _error:
    if (_first_controller_error is None or
        isinstance(_first_controller_error, SystemExit) and _first_controller_error.code in (None, 0)):
        _first_controller_error = _error
    else:
        _first_controller_error.add_note('Controller source-origin verification also failed: ' + repr(_error))
if _first_controller_error is not None:
    raise _first_controller_error
"""


def load_ci(project):
    spec = importlib.util.spec_from_file_location('exact_product_ci_for_omnivoice_source',
        project / 'scripts/ci_check.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def controller_suite(project, evidence, manifest):
    ci = load_ci(project)
    row = manifest['controller_module']
    path = (CONTROL / row['path']).resolve(strict=True)
    if not path.is_relative_to(CONTROL) or blob(path.read_bytes()) != row['git_blob_sha1']:
        raise ValueError('The exact complete controller test module changed.')
    environment = dict(os.environ)
    for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH', 'CARR_CI_ALLOW_LOOPBACK'):
        environment.pop(key, None)
    environment.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', PYTHONDONTWRITEBYTECODE='1',
        PYTHONSAFEPATH='1', ORT_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_TELEMETRY='1',
        HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
    report = evidence / 'controller-junit.xml'
    with ci._report_directory(row['path']) as temporary:
        command = [sys.executable, '-I', '-B', '-X', 'utf8', '-c', CONTROLLER_CHILD,
            str(project), str(CONTROL), str(evidence / 'controller-source-origins.json'),
            'offline', 'source', str(project),
            '-c', str(project / 'pyproject.toml'), '--rootdir', str(project),
            '--import-mode=importlib', '-o', 'pythonpath=', '-o', 'addopts=',
            '-o', 'xfail_strict=true', '-o', 'faulthandler_timeout=120',
            '-vv', '--durations=5', '--junitxml', str(report),
            '--basetemp', str(Path(temporary) / 'pytest'), '--', str(path)]
        started = monotonic()
        code = ci._run_test_process(command, env=environment, cwd=project)
    if report.stat().st_size > 1024**2:
        raise ValueError('Controller JUnit exceeds its fixed evidence bound.')
    with report.open('rb') as stream:
        raw = stream.read(1024**2 + 1)
    if len(raw) > 1024**2:
        raise ValueError('Controller JUnit grew beyond its fixed evidence bound.')
    receipt = ET.fromstring(raw)
    suites = [receipt] if receipt.tag == 'testsuite' else list(receipt) if receipt.tag == 'testsuites' else []
    if not suites or any(item.tag != 'testsuite' for item in suites):
        raise ValueError('Missing controller JUnit suites.')
    cases, summary_clean = [], True
    for suite in suites:
        selected = suite.findall('testcase')
        if (not selected or int(suite.attrib['tests']) < len(selected)
                or len(list(suite.iter('testcase'))) != len(selected)
                or len(list(suite.iter('testsuite'))) != 1):
            raise ValueError('Incomplete or nested controller JUnit cases.')
        counters = [int(suite.attrib[key]) for key in ('errors', 'failures', 'skipped')]
        if any(number < 0 for number in counters):
            raise ValueError('Negative controller JUnit counters.')
        summary_clean = summary_clean and not any(counters) and not any(
            node.tag in ('error', 'failure', 'skipped') for node in suite.iter())
        cases.extend(selected)
    failed = sum(any(case.find(tag) is not None for tag in ('failure', 'error')) for case in cases)
    skipped = sum(case.find('skipped') is not None for case in cases)
    passed = len(cases) - failed - skipped
    ok = code == 0 and summary_clean and passed == row['cases'] and failed == skipped == 0
    print(f'{"PASS" if ok else "FAIL"}: {row["path"]}: junit_passed={passed}, failed={failed}, '
          f'skipped={skipped}, pytest_exit={code}, elapsed_seconds={monotonic() - started:.2f}', flush=True)
    if not ok:
        raise ValueError('The complete controller module must pass every case with the exact required-test policy.')


def retained_run(command, project, evidence, name, expected):
    log = evidence / name
    with log.open('xb') as output:
        result = subprocess.run(command, cwd=project, env=dict(os.environ),
            stdout=output, stderr=subprocess.STDOUT, check=False)
    if log.stat().st_size > 64 * 1024**2:
        raise ValueError('The original source log exceeds its evidence read bound.')
    raw = log.read_bytes()
    print(raw.decode('utf-8', errors='replace'), end='', flush=True)
    rows = [dict(status=x[0], path=x[1], passed=int(x[2]), failed=int(x[3]),
        skipped=int(x[4]), pytest_exit=int(x[5])) for x in VERDICT.findall(raw.decode('utf-8'))]
    record = dict(command=command, exit_code=result.returncode,
        original_log=dict(path=log.name, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest()),
        module_results=rows)
    record['status'] = 'PASS' if (result.returncode == 0 and len(rows) == len(expected)
        and {row['path'] for row in rows} == set(expected)
        and all(row['status'] == 'PASS' and row['passed'] == expected[row['path']]
            and row['failed'] == row['skipped'] == row['pytest_exit'] == 0 for row in rows)) else 'FAIL'
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--control-commit', required=True)
    parser.add_argument('--controller-only', action='store_true')
    args = parser.parse_args()
    project = args.project.resolve(strict=True)
    evidence = args.evidence.resolve(strict=True)
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    expected = {row['path']: row['cases'] for row in manifest['modules']}
    if (manifest['schema'] != 1 or manifest['kind'] != 'resonance-omnivoice-product-controller-source-qualification'
            or len(manifest['modules']) != len(expected) or len(expected) != 6
            or sorted(expected.values()) != [18, 22, 42, 51, 70, 119]
            or manifest['cases'] != sum(expected.values()) or manifest['cases'] != 322
            or len(manifest['compile_files']) != 17
            or manifest['controller_module']['cases'] != 28
            or manifest['controller_cases'] != 28 or manifest['combined_cases'] != 350
            or manifest['controller_module']['path'] != 'tests/packaging/test_omnivoice_product_qualifier.py'
            or len(manifest['controller_files']) != 3):
        raise ValueError('The complete product/controller source inventories changed.')
    if args.controller_only:
        if (platform.python_implementation() != 'CPython' or sys.version_info[:3] != (3, 11, 18)
                or not sys.flags.isolated or not sys.dont_write_bytecode or not sys.flags.utf8_mode
                or sys.prefix == sys.base_prefix):
            raise ValueError('Use the exact isolated CPython3.11.18 source-test environment.')
        identity(project, manifest, args.control_commit)
        primary = None
        try:
            controller_suite(project, evidence, manifest)
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                identity(project, manifest, args.control_commit)
            except BaseException as error:
                if primary is None:
                    raise
                primary.add_note('Final controller-test identity also failed: ' + repr(error))
        return
    record = dict(schema=1, kind=manifest['kind'], status='FAIL',
        started_at=datetime.now(timezone.utc).isoformat(), scope=manifest['scope'],
        required_suites=expected, required_controller_suite=manifest['controller_module'],
        combined_cases=manifest['combined_cases'], application_build='NOT_RUN', application_install='NOT_RUN',
        model_execution='NOT_RUN', native_gui_acceptance='NOT_RUN', full_product_qualification='NOT_RUN')
    first = None
    try:
        record['identity_before'] = identity(project, manifest, args.control_commit)
        if (platform.python_implementation() != 'CPython' or sys.version_info[:3] != (3, 11, 18)
                or not sys.flags.isolated or not sys.dont_write_bytecode or not sys.flags.utf8_mode
                or sys.prefix == sys.base_prefix):
            raise ValueError('Use the exact isolated CPython3.11.18 source-test environment.')
        for name in ('universal-research-library', 'carr-library'):
            try:
                metadata.distribution(name)
            except metadata.PackageNotFoundError:
                continue
            raise ValueError('The application distribution is installed: ' + name)
        sys.path[:0] = [str(project / 'src'), str(project)]
        from carr_library.audio import omnivoice_avx2_setup, omnivoice_avx2_languages, model_manifest
        from carr_library.ui import omnivoice_toolkit_dialog, kx47_omnivoice_dialog
        origins = {}
        for module in (omnivoice_avx2_setup, omnivoice_avx2_languages, model_manifest,
                       omnivoice_toolkit_dialog, kx47_omnivoice_dialog):
            path = Path(module.__file__).resolve(strict=True)
            relative = 'src/' + module.__name__.replace('.', '/') + '.py'
            if path != (project / relative).resolve(strict=True):
                raise ValueError('An enrollment service/dialog resolved outside the selected source.')
            origins[module.__name__] = dict(path=relative,
                sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        record['runtime'] = dict(python=sys.version, application_distribution='ABSENT',
            source_origins=origins)
        command = [sys.executable, '-I', '-B', '-X', 'utf8',
            str(project / 'scripts/ci_check.py'), '--jobs', '2', *expected]
        record['product_tests'] = retained_run(command, project, evidence, 'product-original.log', expected)
        controller_command = [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
            '--project', str(project), '--evidence', str(evidence),
            '--control-commit', args.control_commit, '--controller-only']
        row = manifest['controller_module']
        record['controller_tests'] = retained_run(controller_command, project, evidence,
            'controller-original.log', {row['path']: row['cases']})
        if record['product_tests']['status'] != 'PASS' or record['controller_tests']['status'] != 'PASS':
            raise ValueError('Every complete product and controller case must pass without skips.')
        record['status'] = 'PASS'
    except BaseException as error:
        first = error
        record['error'] = dict(type=type(error).__name__, message=str(error))
        record['traceback'] = traceback.format_exc()
    finally:
        try:
            record['identity_after'] = identity(project, manifest, args.control_commit)
        except BaseException as error:
            record['status'] = 'FAIL'
            record['identity_error'] = dict(type=type(error).__name__, message=str(error))
            if first is None:
                first = error
            else:
                first.add_note('Final source identity also failed: ' + str(error))
        record['finished_at'] = datetime.now(timezone.utc).isoformat()
        with (evidence / 'product-controller-source.json').open('x', encoding='utf-8', newline='\n') as output:
            json.dump(record, output, ensure_ascii=True, indent=2)
            output.write('\n')
        print('OMNIVOICE_PRODUCT_CONTROLLER_SOURCE ' + json.dumps(record, ensure_ascii=True), flush=True)
    if first is not None:
        raise first.with_traceback(first.__traceback__)


if __name__ == '__main__':
    main()
