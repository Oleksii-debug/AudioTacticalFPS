"""Require the reviewed Windows/POSIX partition of the complete sync suite.

PYTEST_DONT_REWRITE: this tooling plugin contains no test assertions.
"""
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys

import pytest


PLUGIN_NAME = '_carr_sync_platform_policy'
# These functions require native POSIX open-file replacement, descriptor-relative
# cleanup or FIFOs. Counts include every parameter variant; nothing else may be
# deselected. Keep the four complete modules required by the Linux portable gate.
POSIX_ONLY = {
    'tests/sync/test_crypto.py::test_private_stage_permissions_and_cancelled_parent_move_cleanup': 1,
    'tests/sync/test_res12_crypto_ownership.py::test_replaced_source_rejects_and_closes_before_stream': 3,
    'tests/sync/test_res12_crypto_ownership.py::test_observed_foreign_stage_is_preserved': 4,
    'tests/sync/test_res12_portable_archive.py::test_path_replacement_during_read_rejected': 2,
    'tests/sync/test_res12_portable_archive.py::test_replaced_output_is_not_accepted_or_removed': 1,
    'tests/sync/test_res12_portable_archive.py::test_replaced_output_not_removed_on_cancellation': 1,
    'tests/sync/test_res12_portable_archive.py::test_archive_replacement_during_unpack_rejected': 1,
    'tests/sync/test_res12_portable_archive.py::test_fifo_replacement_between_admission_and_open_does_not_hang': 1,
    'tests/sync/test_res12_vault_native_recovery.py::test_source_replaced_by_fifo_does_not_block_worker': 1,
}
_state = {}


def partition(nodeids, platform):
    """Resolve every reviewed function exactly before excluding any Windows case."""
    nodeids = list(nodeids)
    if len(nodeids) != len(set(nodeids)):
        raise pytest.UsageError('Sync platform selection contains duplicate test identities.')
    matches = {prefix: [node for node in nodeids if node.split('[', 1)[0] == prefix]
               for prefix in POSIX_ONLY}
    mismatches = {prefix: {'expected': count, 'collected': len(matches[prefix])}
                  for prefix, count in POSIX_ONLY.items() if len(matches[prefix]) != count}
    if mismatches:
        raise pytest.UsageError('Sync POSIX inventory changed: ' + json.dumps(mismatches, sort_keys=True))
    posix = sorted(node for matched in matches.values() for node in matched)
    deselected = posix if platform == 'win32' else []
    return {
        'platform': platform,
        'collected': len(nodeids),
        'selected': len(nodeids) - len(deselected),
        'posix_cases': posix,
        'deselected': deselected,
    }


def pytest_addoption(parser):
    parser.addoption('--sync-platform-report', help='Required explicit sync selection JSON path')


def pytest_configure(config):
    report = config.getoption('--sync-platform-report')
    if not report:
        raise pytest.UsageError('Sync selection requires --sync-platform-report.')
    if any(getattr(config.option, name, None)
           for name in ('keyword', 'markexpr', 'deselect', 'ignore', 'ignore_glob')):
        raise pytest.UsageError('Sync selection does not permit additional test filters.')
    _state.clear()
    _state.update(path=Path(report), unexpected_skips=[])


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    selection = partition((item.nodeid for item in items), sys.platform)
    selection.update(status='SELECTED', policy_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    _state['selection'] = selection
    excluded = set(selection['deselected'])
    deselected = [item for item in items if item.nodeid in excluded]
    items[:] = [item for item in items if item.nodeid not in excluded]
    if deselected:
        config.hook.pytest_deselected(items=deselected)
    _write_report()


def pytest_runtest_logreport(report):
    if report.skipped or hasattr(report, 'wasxfail'):
        _state['unexpected_skips'].append(report.nodeid)


def pytest_collectreport(report):
    if report.skipped:
        _state['unexpected_skips'].append(report.nodeid)


def _write_report():
    _state['path'].parent.mkdir(parents=True, exist_ok=True)
    _state['path'].write_text(json.dumps(_state['selection'], indent=2, sort_keys=True) + '\n', encoding='utf-8')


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
    """Load tooling only when pytest starts, after the shared origin/offline guards."""
    return (
        'import importlib.util, sys\n'
        f'_sync_spec = importlib.util.spec_from_file_location({PLUGIN_NAME!r}, {str(Path(__file__).resolve())!r})\n'
        '_sync_spec.loader = importlib.util.LazyLoader(_sync_spec.loader)\n'
        '_sync_plugin = importlib.util.module_from_spec(_sync_spec)\n'
        'sys.modules[_sync_spec.name] = _sync_plugin\n'
        '_sync_spec.loader.exec_module(_sync_plugin)\n'
    ) + runner


def main():
    """Run source sync acceptance through the existing owned/offline child."""
    root = Path(__file__).resolve().parents[1]
    checked = runpy.run_path(str(root / 'scripts' / 'ci_check.py'))
    environment = {key: value for key, value in os.environ.items()
                   if key.upper() not in ('PYTHONPATH', 'PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'CARR_CI_ALLOW_LOOPBACK')}
    environment['PYTHONPATH'] = os.pathsep.join((str(root / 'src'), str(root)))
    environment['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
    return checked['_run_test_process']([
        sys.executable, '-B', '-c', child_runner(checked['PYTEST_CHILD']),
        'offline', 'source', str(root), '-p', PLUGIN_NAME,
        '-o', 'addopts=', '-o', 'xfail_strict=true', *sys.argv[1:],
    ], cwd=root, env=environment, timeout=480)


if __name__ == '__main__':
    raise SystemExit(main())
