"""Required assistant qualification must not silently lose tests or scope."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def policy():
    path = Path(__file__).resolve().parents[2] / 'scripts' / 'ci_assistant_check.py'
    spec = importlib.util.spec_from_file_location('_tested_assistant_policy', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def inventory(policy, suite):
    return sorted(node for node in policy.WINDOWS_EXCLUDED if node.split('::', 1)[0] == suite)


def test_reviewed_windows_inventory_is_exact_and_has_no_broad_module_exclusion(policy):
    expected = {
        'tests/assistant/test_backup_receipt_open.py': 8,
        'tests/assistant/test_res06_artifact_receipts.py': 1,
        'tests/assistant/test_res06_renderer_identity.py': 1,
        'tests/assistant/test_res09_argos_archive_evidence.py': 1,
        'tests/assistant/test_res09_argos_installed_evidence.py': 44,
    }
    assert {suite: len(inventory(policy, suite)) for suite in policy.MIXED_MODULES} == expected
    assert len(policy.WINDOWS_EXCLUDED) == 55
    assert all('::test_' in node and reason for node, reason in policy.WINDOWS_EXCLUDED.items())
    installed = 'tests/assistant/test_res09_argos_installed_evidence.py::'
    assert installed + 'test_extra_file[model/LPT\\xb9-en-uk]' in policy.WINDOWS_EXCLUDED
    # Each previously unreachable tree phase still has its explicit POSIX cases.
    for stage in ('first_archive', 'second_archive', 'first_tree', 'second_tree'):
        assert sum(f'-{stage}-' in node for node in policy.WINDOWS_EXCLUDED
                   if 'test_archive_changes_before_combined_report[' in node) == 8


@pytest.mark.parametrize('platform', ['win32', 'linux'])
def test_every_applicable_case_is_retained_including_unreviewed_new_parameters(policy, platform):
    for suite in sorted(policy.MIXED_MODULES):
        reviewed = inventory(policy, suite)
        extra = [suite + '::test_extra_current_case',
                 suite + '::test_extra_file[new-safe-name-en-uk]']
        nodes = reviewed + extra
        result = policy.partition(nodes, platform, suite)
        assert result['collected'] == len(nodes)
        assert result['deselected'] == (reviewed if platform == 'win32' else [])
        assert not set(extra) & set(result['deselected'])
        assert result['selected'] == (2 if platform == 'win32' else len(nodes))


@pytest.mark.parametrize('platform', ['win32', 'linux'])
def test_missing_or_renamed_reviewed_case_refuses_entire_module(policy, platform):
    for suite in sorted(policy.MIXED_MODULES):
        nodes = inventory(policy, suite)
        nodes[0] += '-renamed'
        with pytest.raises(pytest.UsageError, match='inventory changed'):
            policy.partition(nodes, platform, suite)


def test_duplicate_test_identity_is_not_counted_as_coverage(policy):
    suite = 'tests/assistant/test_scheduling.py'
    node = suite + '::test_same_case'
    with pytest.raises(pytest.UsageError, match='duplicate'):
        policy.partition([node, node], 'win32', suite)


@pytest.mark.parametrize('nodes', [[], ['tests/audio/test_playback.py::test_foreign']])
def test_empty_or_foreign_selection_cannot_pass(policy, nodes):
    with pytest.raises(pytest.UsageError, match='exactly its required module'):
        policy.partition(nodes, 'win32', 'tests/assistant/test_scheduling.py')


@pytest.mark.parametrize('filter_name', ['keyword', 'markexpr', 'deselect', 'ignore', 'ignore_glob'])
def test_extra_filters_are_refused_before_collection(policy, tmp_path, filter_name):
    options = {'--assistant-platform-report': str(tmp_path / 'report.json'),
               '--assistant-required-suite': 'tests/assistant/test_scheduling.py'}
    config = SimpleNamespace(getoption=options.__getitem__,
                             option=SimpleNamespace(**{filter_name: 'unexpected'}))
    with pytest.raises(pytest.UsageError, match='additional test filters'):
        policy.pytest_configure(config)


@pytest.mark.parametrize('missing', ['--assistant-platform-report', '--assistant-required-suite'])
def test_required_report_and_module_cannot_be_omitted(policy, tmp_path, missing):
    options = {'--assistant-platform-report': str(tmp_path / 'report.json'),
               '--assistant-required-suite': 'tests/assistant/test_scheduling.py'}
    options[missing] = None
    config = SimpleNamespace(getoption=options.__getitem__, option=SimpleNamespace())
    with pytest.raises(pytest.UsageError, match='exact module and report'):
        policy.pytest_configure(config)


@pytest.mark.parametrize('kind', ['skip', 'xfail', 'xpass', 'collection-skip'])
def test_unexpected_skip_or_expected_failure_cannot_be_green(policy, tmp_path, kind):
    path = tmp_path / 'report.json'
    policy._state.update(path=path, suite='tests/assistant/test_scheduling.py',
                         selection={'selected': 1}, unexpected_skips=[])
    report = SimpleNamespace(nodeid='tests/assistant/test_scheduling.py::test_case',
                             skipped=kind in ('skip', 'xfail', 'collection-skip'))
    if kind in ('xfail', 'xpass'):
        report.wasxfail = 'An expected failure is not required acceptance.'
    if kind == 'collection-skip':
        policy.pytest_collectreport(report)
    else:
        policy.pytest_runtest_logreport(report)
    session = SimpleNamespace(exitstatus=pytest.ExitCode.OK,
                              config=SimpleNamespace(option=SimpleNamespace(collectonly=False)))
    policy.pytest_sessionfinish(session, 0)
    assert session.exitstatus == pytest.ExitCode.TESTS_FAILED
    receipt = json.loads(path.read_text(encoding='utf-8'))
    assert receipt['status'] == 'FAIL' and receipt['unexpected_skips'] == [report.nodeid]


def test_collection_only_never_becomes_executed_pass(policy, tmp_path):
    path = tmp_path / 'report.json'
    policy._state.update(path=path, selection={'selected': 1}, unexpected_skips=[])
    session = SimpleNamespace(exitstatus=pytest.ExitCode.OK,
                              config=SimpleNamespace(option=SimpleNamespace(collectonly=True)))
    policy.pytest_sessionfinish(session, 0)
    assert json.loads(path.read_text(encoding='utf-8'))['status'] == 'COLLECTED'


@pytest.mark.parametrize('fault', ['missing-report', 'wrong-count', 'skipped', 'child-exit'])
def test_incomplete_child_evidence_fails_even_with_a_nominal_zero_exit(policy, tmp_path, fault):
    suite = 'tests/assistant/test_scheduling.py'
    seen = []
    def process(command, *, cwd, env):
        seen.append(command)
        assert command[command.index('-c') + 2] == 'offline'
        assert env['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] == '1'
        assert 'PYTEST_ADDOPTS' not in env and 'PYTEST_PLUGINS' not in env
        report = Path(command[command.index('--assistant-platform-report') + 1])
        junit = Path(command[command.index('--junitxml') + 1])
        if fault != 'missing-report':
            report.write_text(json.dumps({
                'status': 'PASS', 'selected': 2 if fault == 'wrong-count' else 1,
                'unexpected_skips': []}), encoding='utf-8')
        junit.write_text('<testsuite><testcase>' +
                         ('<skipped/>' if fault == 'skipped' else '') +
                         '</testcase></testsuite>', encoding='utf-8')
        return 1 if fault == 'child-exit' else 0
    checked = {'LOOPBACK_SUITES': frozenset(), 'PYTEST_CHILD': '# fixture runner\n',
               '_run_test_process': process}
    record = policy.run_module(suite, checked=checked, destination=tmp_path)
    assert len(seen) == 1 and record['status'] == 'FAIL'


def test_only_exact_existing_allowlist_can_enable_numeric_loopback(policy, tmp_path):
    admitted = 'tests/assistant/test_res09_gateway_loopback.py'
    seen = []
    def process(command, *, cwd, env):
        seen.append(command[command.index('-c') + 2])
        raise RuntimeError('Deliberate bounded child failure')
    checked = {'LOOPBACK_SUITES': frozenset([admitted]), 'PYTEST_CHILD': '# fixture runner\n',
               '_run_test_process': process}
    for suite in (admitted, 'tests/assistant/test_unreviewed_loopback.py'):
        result = policy.run_module(suite, checked=checked, destination=tmp_path)
        assert result['status'] == 'FAIL' and 'RuntimeError' in result['error']
    assert seen == ['numeric-loopback', 'offline']


def test_zero_exit_child_cannot_reuse_stale_successful_evidence(policy, tmp_path):
    import hashlib
    suite = 'tests/assistant/test_scheduling.py'
    label = hashlib.sha256(suite.encode('utf-8')).hexdigest()[:16]
    report = tmp_path / (label + '.json')
    junit = tmp_path / (label + '.xml')
    report.write_text(json.dumps({
        'status': 'PASS', 'selected': 1, 'unexpected_skips': []}), encoding='utf-8')
    junit.write_text('<testsuite><testcase/></testsuite>', encoding='utf-8')
    calls = []
    def exits_without_reports(command, *, cwd, env):
        calls.append(command)
        assert not report.exists() and not junit.exists()
        return 0
    checked = {'LOOPBACK_SUITES': frozenset(), 'PYTEST_CHILD': '# fixture runner\n',
               '_run_test_process': exits_without_reports}
    record = policy.run_module(suite, checked=checked, destination=tmp_path)
    assert len(calls) == 1 and record['status'] == 'FAIL'
    assert 'FileNotFoundError' in record['error']
