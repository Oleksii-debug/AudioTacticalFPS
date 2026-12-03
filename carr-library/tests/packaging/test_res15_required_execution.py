"""Required pytest must execute each selected test, not just collect it."""
from pathlib import Path
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/res15_check_junit.py'


@pytest.mark.parametrize('args,expected', [
    (['--collect-only'], 1),
    (['--setup-only'], 1),
    (['--help'], 1),
    (['--version'], 1),
    ([], 0),
    (['--setup-show'], 0),
    (['--fixtures'], 1),
    (['--fixtures-per-test'], 1),
])
def test_required_execution_modes(tmp_path, args, expected):
    source = tmp_path / 'test_example.py'
    source.write_text('def test_one(): pass\ndef test_two(): pass\n', encoding='utf-8')
    run = subprocess.run([sys.executable, str(SCRIPT), '--pytest', '-q', '--noconftest', str(source), *args], cwd=tmp_path, capture_output=True, timeout=30)
    assert run.returncode == expected, (run.stdout + run.stderr).decode(errors='replace')
    if expected:
        assert b'missing required test execution' in run.stdout


@pytest.mark.parametrize('mode,expected', [('none', 1), ('partial', 1), ('all', 0)])
def test_required_execution_loop(tmp_path, mode, expected):
    source = tmp_path / 'test_example.py'
    source.write_text('def test_one(): pass\ndef test_two(): pass\n', encoding='utf-8')
    if mode != 'all':
        code = 'def pytest_runtestloop(session):\n'
        if mode == 'partial':
            code += '    session.config.hook.pytest_runtest_protocol(item=session.items[0], nextitem=None)\n'
        code += '    return True\n'
        (tmp_path / 'conftest.py').write_text(code, encoding='utf-8')
    run = subprocess.run([sys.executable, str(SCRIPT), '--pytest', '-q', str(source)], cwd=tmp_path, capture_output=True, timeout=30)
    assert run.returncode == expected, (run.stdout + run.stderr).decode(errors='replace')
    if expected:
        assert b'missing required test execution' in run.stdout


def test_required_subtests_and_explicit_selector(tmp_path):
    source = tmp_path / 'test_example.py'
    source.write_text('def test_good(subtests):\n    for i in range(3):\n        with subtests.test(i=i): assert True\ndef test_other(): assert False\n', encoding='utf-8')
    run = subprocess.run([sys.executable, str(SCRIPT), '--pytest', '-q', '--noconftest', str(source) + '::test_good'], cwd=tmp_path, capture_output=True, timeout=30)
    assert run.returncode == 0, (run.stdout + run.stderr).decode(errors='replace')


# Exercise the other strict entrypoint's real embedded pytest child. Its outer
# JUnit count alone could previously accept a partial or setup-only execution.
@pytest.mark.parametrize('mode,expected', [
    ('all', 0), ('partial', 1), ('duplicate', 1), ('none', 1),
    ('setup_only', 1), ('reordered', 0), ('subtests', 0),
])
def test_strict_child_requires_each_selected_call(tmp_path, mode, expected):
    import os
    import runpy
    import xml.etree.ElementTree as ET

    child = runpy.run_path(str(SCRIPT.with_name('ci_check.py')))['PYTEST_CHILD']
    source = tmp_path / 'test_example.py'
    report = tmp_path / 'junit.xml'
    source.write_text(
        'def test_one(): pass\ndef test_two(): pass\n' if mode != 'subtests' else
        'def test_one(subtests):\n'
        '    for i in range(3):\n'
        '        with subtests.test(i=i): assert True\n'
        'def test_two(): pass\n', encoding='utf-8')
    hooks = {
        'partial': 'def pytest_runtestloop(session):\n'
                   '    session.config.hook.pytest_runtest_protocol(item=session.items[0], nextitem=None)\n'
                   '    return True\n',
        'duplicate': 'def pytest_runtestloop(session):\n'
                     '    for item in (session.items[0], session.items[0]):\n'
                     '        session.config.hook.pytest_runtest_protocol(item=item, nextitem=None)\n'
                     '    return True\n',
        'none': 'def pytest_runtestloop(session):\n    return True\n',
        'setup_only': 'def pytest_collection_finish(session):\n'
                      '    session.config.option.setuponly = True\n',
        'reordered': 'def pytest_collection_modifyitems(items):\n    items.reverse()\n',
    }
    (tmp_path / 'conftest.py').write_text(hooks.get(mode, ''), encoding='utf-8')
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
    for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH'):
        env.pop(key, None)
    run = subprocess.run([
        sys.executable, '-c', 'REQUIRE_ALL_COLLECTED = True\n' + child,
        'offline', 'source', str(SCRIPT.parents[1]),
        '-o', 'addopts=', '-o', 'xfail_strict=true', '-q', '--junitxml',
        str(report), '--', str(source),
    ], cwd=tmp_path, env=env, capture_output=True, timeout=30)
    assert run.returncode == expected, (run.stdout + run.stderr).decode(errors='replace')
    if expected:
        assert b'missing required test execution' in run.stdout
    cases = list(ET.parse(report).iter('testcase'))
    assert len(cases) == {'partial': 1, 'none': 0}.get(mode, 2)
    assert not any(case.find(tag) is not None for case in cases
                   for tag in ('error', 'failure', 'skipped'))
