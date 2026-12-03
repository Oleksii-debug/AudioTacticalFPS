"""Both strict runners reject duplicate selected identities, not subtests."""
import os
from pathlib import Path
import runpy
import subprocess
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts'


@pytest.mark.parametrize('runner', ['direct', 'embedded'])
@pytest.mark.parametrize('mode,expected', [
    ('normal', 0), ('parametrized', 0), ('subtests', 0),
    ('duplicate_item', 1), ('duplicate_path', 1),
])
def test_unique_selected_nodeid(tmp_path, runner, mode, expected):
    source = tmp_path / 'test_example.py'
    source.write_text({
        'parametrized': 'import pytest\n@pytest.mark.parametrize("n", [1, 2])\ndef test_one(n): assert n\n',
        'subtests': 'def test_one(subtests):\n    for i in range(3):\n        with subtests.test(i=i): assert True\n',
    }.get(mode, 'def test_one(): pass\ndef test_two(): pass\n'), encoding='utf-8')
    if mode == 'duplicate_item':
        (tmp_path / 'conftest.py').write_text(
            'def pytest_collection_modifyitems(items):\n    items.append(items[0])\n',
            encoding='utf-8')
    args = [str(source), str(source), '--keep-duplicates'] if mode == 'duplicate_path' else [str(source)]
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
    for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH'):
        env.pop(key, None)
    if runner == 'direct':
        command = [sys.executable, str(SCRIPTS / 'res15_check_junit.py'), '--pytest']
    else:
        child = runpy.run_path(str(SCRIPTS / 'ci_check.py'))['PYTEST_CHILD']
        command = [sys.executable, '-c', 'REQUIRE_ALL_COLLECTED = True\n' + child,
                   'offline', 'source', str(SCRIPTS.parent)]
    run = subprocess.run([*command, '-q', *args], cwd=tmp_path, env=env,
                         capture_output=True, timeout=30)
    assert run.returncode == expected, (run.stdout + run.stderr).decode(errors='replace')
    if expected:
        assert b'duplicate selected pytest node ID' in run.stdout
