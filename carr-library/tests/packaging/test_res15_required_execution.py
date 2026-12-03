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
