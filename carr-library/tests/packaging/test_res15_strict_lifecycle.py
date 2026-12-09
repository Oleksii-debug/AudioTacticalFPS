"""The embedded strict pytest child requires all three successful phases."""
import os
from pathlib import Path
import subprocess
import sys

import pytest

import runpy

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/ci_check.py'


@pytest.mark.parametrize('mode,expected', [
    ('normal', 0), ('subtests', 0), ('reordered', 0),
    ('missing_setup', 1), ('missing_teardown', 1),
    ('duplicate_setup', 1), ('duplicate_teardown', 1),
    ('missing_call', 1), ('duplicate_call', 1),
    ('failed_teardown_exit_masked', 1), ('failed_collection_exit_masked', 1),
])
def test_strict_requires_complete_lifecycle(tmp_path, mode, expected):
    source = tmp_path / 'test_example.py'
    source.write_text(
        'def test_one(): pass\ndef test_two(): pass\n' if mode != 'subtests' else
        'def test_one(subtests):\n    for i in range(3):\n        with subtests.test(i=i): assert True\ndef test_two(): pass\n',
        encoding='utf-8')
    hooks = ''
    if mode.startswith(('missing_', 'duplicate_')):
        # Execute real pytest setup/call/teardown, but simulate a plugin that
        # does not forward a phase report, or forwards it twice.
        action, phase = mode.split('_')
        hooks = (
            'from _pytest.runner import runtestprotocol\n'
            'def pytest_runtest_protocol(item, nextitem):\n'
            '    for report in runtestprotocol(item, nextitem=nextitem, log=False):\n'
            f'        if report.when == {phase!r}:\n'
            + ('            continue\n' if action == 'missing' else
               '            item.ihook.pytest_runtest_logreport(report=report)\n') +
            '        item.ihook.pytest_runtest_logreport(report=report)\n'
            '    return True\n'
        )
    elif mode == 'reordered':
        hooks = 'def pytest_collection_modifyitems(items):\n    items.reverse()\n'
    elif mode == 'failed_teardown_exit_masked':
        hooks = ('import pytest\n@pytest.fixture(autouse=True)\ndef broken():\n'
                 '    yield\n    raise RuntimeError("teardown fault")\n'
                 'def pytest_sessionfinish(session, exitstatus):\n    session.exitstatus = 0\n')
    elif mode == 'failed_collection_exit_masked':
        (tmp_path / 'test_broken.py').write_text('raise RuntimeError("collection fault")\n', encoding='utf-8')
        hooks = 'def pytest_sessionfinish(session, exitstatus):\n    session.exitstatus = 0\n'
    (tmp_path / 'conftest.py').write_text(hooks, encoding='utf-8')
    paths = [str(tmp_path)] if mode == 'failed_collection_exit_masked' else [str(source)]
    args = ['--continue-on-collection-errors'] if mode == 'failed_collection_exit_masked' else []
    child = runpy.run_path(str(SCRIPT))['PYTEST_CHILD']
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
    for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH'):
        env.pop(key, None)
    run = subprocess.run([sys.executable, '-c', 'REQUIRE_ALL_COLLECTED = True\n' + child,
                          'offline', 'source', str(SCRIPT.parents[1]), '-o', 'addopts=',
                          '-o', 'xfail_strict=true', '-q', '--junitxml', str(tmp_path / 'receipt.xml'), *args, *paths],
                         cwd=tmp_path, env=env, capture_output=True, timeout=30)
    assert run.returncode == expected, (run.stdout + run.stderr).decode(errors='replace')
    if expected:
        assert b'FAIL:' in run.stdout



@pytest.mark.parametrize('runner', ['direct', 'embedded'])
@pytest.mark.parametrize('mode,expected,reason', [
    ('normal', 0, ''),
    ('subtests', 0, ''),
    ('interrupt', 2, 'interrupted pytest session'),
    ('masked_interrupt', 1, 'interrupted pytest session'),
    ('zero_exit', 1, 'interrupted pytest session'),
    ('internal', 3, 'internal pytest error'),
    ('masked_internal', 1, 'internal pytest error'),
])
def test_required_session_settlement(tmp_path, runner, mode, expected, reason):
    # All selected test phases succeed before the session-level failure.
    source = tmp_path / 'test_synthetic.py'
    source.write_text('def test_one(): pass\n' if mode != 'subtests' else
                      'def test_one(subtests):\n    with subtests.test(i=1): assert True\n',
                      encoding='utf-8')
    hooks = ''
    if mode not in ('normal', 'subtests'):
        event = ('raise RuntimeError("synthetic internal failure")' if 'internal' in mode else
                 'pytest.exit("synthetic early exit", returncode=0)' if mode == 'zero_exit' else
                 'raise KeyboardInterrupt("synthetic interruption")')
        hooks = ('import pytest\n@pytest.hookimpl(wrapper=True)\n'
                 'def pytest_runtestloop(session):\n    yield\n    ' + event + '\n')
        if mode.startswith('masked_'):
            hooks += 'def pytest_sessionfinish(session, exitstatus):\n    session.exitstatus = 0\n'
    (tmp_path / 'conftest.py').write_text(hooks, encoding='utf-8')
    receipt = tmp_path / 'receipt.xml'
    if runner == 'direct':
        cmd = [sys.executable, str(SCRIPT.with_name('res15_check_junit.py')), '--pytest']
    else:
        child = runpy.run_path(str(SCRIPT))['PYTEST_CHILD']
        cmd = [sys.executable, '-c', 'REQUIRE_ALL_COLLECTED = True\n' + child,
               'offline', 'source', str(SCRIPT.parents[1])]
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
    for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH'):
        env.pop(key, None)
    run = subprocess.run([*cmd, '-o', 'addopts=', '-o', 'xfail_strict=true', '-q',
                          '--junitxml', str(receipt), str(source)],
                         cwd=tmp_path, env=env, capture_output=True, timeout=30)
    output = (run.stdout + run.stderr).decode(errors='replace')
    assert run.returncode == expected, output
    if reason:
        assert reason in output, output
