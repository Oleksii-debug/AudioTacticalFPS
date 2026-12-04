"""Run every assistant module with its reviewed network and platform scope.

The unchanged required-test owner retains each 600-second child deadline.
Only the existing explicit numeric-loopback allowlist can use local TCP.
The exact Windows-inapplicable cases remain required in full on Linux.
"""
from concurrent.futures import ThreadPoolExecutor
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import xml.etree.ElementTree as ET

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN_NAME = '_carr_assistant_platform_policy'
WINDOWS_EXCLUDED = {}


def _exclude(module, case, reason):
    node = 'tests/assistant/' + module + '.py::' + case
    if node in WINDOWS_EXCLUDED:
        raise RuntimeError('Duplicate assistant platform rule.')
    WINDOWS_EXCLUDED[node] = reason


for phase in range(1, 5):
    _exclude('test_backup_receipt_open', f'test_fifo_substitution_does_not_block[{phase}]',
             'POSIX FIFO and alarm fault injection')
    _exclude('test_backup_receipt_open', f'test_failed_handle_admission_closes_descriptor[directory-{phase}]',
             'POSIX directory descriptor fault injection')
_exclude('test_res06_artifact_receipts',
         'test_bind_budget_and_digest_to_one_file_identity[overwrite-restored-mtime]',
         'POSIX change-time identity; native pre-open overwrite qualification remains separate')
_exclude('test_res06_renderer_identity',
         'test_bind_size_and_digest_to_same_identity[overwrite-restored-mtime]',
         'POSIX change-time identity; native pre-open overwrite qualification remains separate')
_exclude('test_res09_argos_archive_evidence', 'test_refuse_replaced_path_during_hash',
         'POSIX replacement of an open file')
for direction in ('en-uk', 'uk-en'):
    for name in ('README.MD', 'model/CON.txt', r'model/LPT\xb9'):
        _exclude('test_res09_argos_installed_evidence', f'test_extra_file[{name}-{direction}]',
                 'Case alias or reserved Windows device name cannot be created as this fixture')
    for function, reason in (
            ('test_fifo', 'POSIX FIFO'),
            ('test_directory_case_alias', 'Case-sensitive directory aliases'),
            ('test_invalid_unicode_directory', 'POSIX invalid UTF-8 byte name')):
        _exclude('test_res09_argos_installed_evidence', f'{function}[{direction}]', reason)
for pinned in ('False', 'True'):
    for mutation in ('fifo', 'chmod'):
        for stage in ('first_archive', 'second_archive', 'first_tree', 'second_tree'):
            for which in (0, 1):
                _exclude('test_res09_argos_installed_evidence',
                         f'test_archive_changes_before_combined_report[{pinned}-{mutation}-{stage}-{which}]',
                         'POSIX FIFO or executable-mode fault injection')

MIXED_MODULES = frozenset(node.split('::', 1)[0] for node in WINDOWS_EXCLUDED)
ISOLATED_MODULE = 'tests/assistant/test_res06_real_studio_production.py'
_state = {}


def partition(nodeids, platform, suite):
    """Refuse stale inventories and preserve every applicable collected case."""
    nodeids = list(nodeids)
    if len(nodeids) != len(set(nodeids)):
        raise pytest.UsageError('Assistant selection contains duplicate test identities.')
    if not nodeids or any(node.split('::', 1)[0] != suite for node in nodeids):
        raise pytest.UsageError('Assistant selection must contain exactly its required module.')
    reviewed = {node: reason for node, reason in WINDOWS_EXCLUDED.items()
                if node.split('::', 1)[0] == suite}
    missing = sorted(set(reviewed) - set(nodeids))
    if missing:
        raise pytest.UsageError('Assistant platform inventory changed: ' + json.dumps(missing))
    excluded = sorted(reviewed) if platform == 'win32' else []
    return dict(platform=platform, suite=suite, collected=len(nodeids),
                selected=len(nodeids) - len(excluded), deselected=excluded,
                platform_cases=reviewed)


def pytest_addoption(parser):
    parser.addoption('--assistant-platform-report')
    parser.addoption('--assistant-required-suite')


def pytest_configure(config):
    report, suite = (config.getoption(key) for key in
                     ('--assistant-platform-report', '--assistant-required-suite'))
    if not report or not suite:
        raise pytest.UsageError('Assistant selection requires its exact module and report.')
    if any(getattr(config.option, name, None)
           for name in ('keyword', 'markexpr', 'deselect', 'ignore', 'ignore_glob')):
        raise pytest.UsageError('Assistant selection does not permit additional test filters.')
    _state.clear()
    _state.update(path=Path(report), suite=suite, unexpected_skips=[])


def _write_report():
    _state['path'].parent.mkdir(parents=True, exist_ok=True)
    _state['path'].write_text(json.dumps(_state['selection'], indent=2, sort_keys=True) + '\n',
                             encoding='utf-8')


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    selection = partition((item.nodeid for item in items), sys.platform, _state['suite'])
    selection.update(status='SELECTED',
        policy_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        source_sha256=hashlib.sha256((ROOT / _state['suite']).read_bytes()).hexdigest())
    _state['selection'] = selection
    excluded = set(selection['deselected'])
    rejected = [item for item in items if item.nodeid in excluded]
    items[:] = [item for item in items if item.nodeid not in excluded]
    if rejected:
        config.hook.pytest_deselected(items=rejected)
    _write_report()


def pytest_runtest_logreport(report):
    if report.skipped or hasattr(report, 'wasxfail'):
        _state['unexpected_skips'].append(report.nodeid)


def pytest_collectreport(report):
    if report.skipped:
        _state['unexpected_skips'].append(report.nodeid)


def pytest_sessionfinish(session, exitstatus):
    if 'selection' not in _state:
        return
    if _state['unexpected_skips'] and session.exitstatus == pytest.ExitCode.OK:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
    _state['selection'].update(
        status=('COLLECTED' if session.config.option.collectonly else 'PASS')
        if session.exitstatus == pytest.ExitCode.OK else 'FAIL',
        unexpected_skips=sorted(set(_state['unexpected_skips'])))
    _write_report()


def child_runner(runner):
    # Load the tooling plugin when pytest starts, after existing network guards.
    return (
        'import importlib.util, sys\n'
        f'_assistant_spec = importlib.util.spec_from_file_location({PLUGIN_NAME!r}, {str(Path(__file__).resolve())!r})\n'
        '_assistant_spec.loader = importlib.util.LazyLoader(_assistant_spec.loader)\n'
        '_assistant_plugin = importlib.util.module_from_spec(_assistant_spec)\n'
        'sys.modules[_assistant_spec.name] = _assistant_plugin\n'
        '_assistant_spec.loader.exec_module(_assistant_plugin)\n'
    ) + runner


def run_module(suite, *, checked, destination):
    local = suite in checked['LOOPBACK_SUITES']
    environment = {key: value for key, value in os.environ.items()
                   if key.upper() not in ('PYTHONPATH', 'PYTEST_ADDOPTS', 'PYTEST_PLUGINS',
                                          'CARR_CI_ALLOW_LOOPBACK')}
    environment.update(
        PYTHONPATH=os.pathsep.join((str(ROOT / 'src'), str(ROOT))),
        PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', PYTHONDONTWRITEBYTECODE='1',
        ORT_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_TELEMETRY='1',
        HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
    label = hashlib.sha256(suite.encode('utf-8')).hexdigest()[:16]
    report = destination / (label + '.json')
    junit = destination / (label + '.xml')
    record = dict(suite=suite, network='numeric-loopback' if local else 'offline',
                  status='FAIL')
    try:
        # A zero-exit child without fresh reports must never borrow old PASS evidence.
        report.unlink(missing_ok=True)
        junit.unlink(missing_ok=True)
        with tempfile.TemporaryDirectory(prefix='carr-assistant-ci-') as temporary:
            command = [
                sys.executable, '-B', '-c', child_runner(checked['PYTEST_CHILD']),
                record['network'], 'source', str(ROOT), '-p', PLUGIN_NAME,
                '-o', 'addopts=', '-o', 'xfail_strict=true',
                '-o', 'faulthandler_timeout=120', '-vv', '--durations=5',
                '--assistant-platform-report', str(report),
                '--assistant-required-suite', suite, '--junitxml', str(junit),
                '--basetemp', str(Path(temporary) / 'pytest'), '--', suite,
            ]
            returncode = checked['_run_test_process'](command, cwd=ROOT, env=environment)
            selection = json.loads(report.read_text(encoding='utf-8'))
            cases = list(ET.parse(junit).iter('testcase'))
            failures = sum(any(case.find(tag) is not None for tag in ('failure', 'error'))
                           for case in cases)
            skips = sum(case.find('skipped') is not None for case in cases)
            ok = (returncode == 0 and selection.get('status') == 'PASS'
                  and not selection.get('unexpected_skips')
                  and len(cases) == selection['selected'] > 0 and failures == skips == 0)
            record.update(pytest_exit=returncode, passed=len(cases) - failures - skips,
                          failed=failures, skipped=skips, selection=selection)
        # A cleanup failure cannot become a successful module receipt.
        record['status'] = 'PASS' if ok else 'FAIL'
    except Exception as exc:
        record['error'] = type(exc).__name__ + ': ' + str(exc)[:1200]
    print(json.dumps(record, sort_keys=True), flush=True)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--mixed-only', action='store_true',
                        help='Require the five complete platform-mixed modules on Linux')
    arguments = parser.parse_args()
    if arguments.mixed_only and sys.platform != 'linux':
        parser.error('The complete platform-mixed gate is required on Linux.')
    destination = Path(arguments.output).absolute()
    destination.mkdir(parents=True, exist_ok=True)
    (destination / 'summary.json').unlink(missing_ok=True)
    modules = sorted(path.relative_to(ROOT).as_posix()
                     for path in (ROOT / 'tests' / 'assistant').rglob('*.py')
                     if path.name.startswith('test_') or path.name.endswith('_test.py'))
    if not modules or not (MIXED_MODULES | {ISOLATED_MODULE}) <= set(modules):
        raise SystemExit('Missing required assistant module inventory.')
    if arguments.mixed_only:
        modules = sorted(MIXED_MODULES)
    checked = runpy.run_path(str(ROOT / 'scripts' / 'ci_check.py'))
    # Finish the native studio suite before starting any concurrent modules.
    records = [
        run_module(suite, checked=checked, destination=destination)
        for suite in modules if suite == ISOLATED_MODULE
    ]
    parallel_modules = [suite for suite in modules if suite != ISOLATED_MODULE]
    with ThreadPoolExecutor(max_workers=3, thread_name_prefix='assistant-suite') as executor:
        records.extend(executor.map(
            lambda suite: run_module(suite, checked=checked, destination=destination),
            parallel_modules))
    records.sort(key=lambda row: row['suite'])
    summary = dict(status='PASS' if all(row['status'] == 'PASS' for row in records) else 'FAIL',
                   platform=sys.platform, modules=modules, results=records,
                   reviewed_windows_exclusions=len(WINDOWS_EXCLUDED))
    (destination / 'summary.json').write_text(
        json.dumps(summary, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print('Required assistant modules: ' + str(len(records)) + '; ' + summary['status'], flush=True)
    return 0 if summary['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
