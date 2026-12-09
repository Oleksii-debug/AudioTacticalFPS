"""Real pytest exits and durable current-case evidence from the audio wrapper."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest


ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / 'scripts/ci_audio_check.py'


def run_wrapper(root, source):
    (root / 'test_probe.py').write_text(source, encoding='utf-8')
    (root / 'pytest.ini').write_text('[pytest]\n', encoding='utf-8')
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', PYTHONUTF8='1')
    env.pop('PYTEST_ADDOPTS', None)
    env.pop('PYTEST_PLUGINS', None)
    return subprocess.run([sys.executable, '-I', '-B', str(WRAPPER), '-vv', '--tb=short',
                           '--import-mode=importlib', '--junitxml=report.xml', 'test_probe.py'],
                          cwd=root, env=env, capture_output=True, text=True,
                          encoding='utf-8', timeout=30)


@pytest.mark.parametrize('outcome,exit_code,failures,skips', [
    ('pass', 0, 0, 0), ('fail', 1, 1, 0), ('skip', 0, 0, 1),
    ('xfail', 0, 0, 1), ('interrupt', 2, 0, 0),
])
def test_real_pytest_exit_and_last_case_survive(tmp_path, outcome, exit_code, failures, skips):
    actions = {'pass': 'pass', 'fail': 'assert False, "intentional failure"',
               'skip': 'pytest.skip("intentional skip")',
               'xfail': 'pytest.xfail("intentional expected failure")',
               'interrupt': 'raise KeyboardInterrupt("intentional interruption")'}
    # The long function label and parameter ID exercise the existing bounded
    # display while the unchanged collection preflight accepts the full case.
    function = 'test_' + 'case_' * 60
    source = f'''import pytest
from pathlib import Path
def test_first():
    pass
@pytest.mark.parametrize("value", [pytest.param(1, id="{'id_' * 1800}")])
def {function}(value):
    current = Path("audio-ci-results/audio-source-last-start.txt").read_text(encoding="utf-8")
    assert current.startswith("CASE_START 002 ")
    assert len(current.rstrip("\\n").encode("utf-16-le")) // 2 <= 512
    assert "id_id_" not in current
    assert Path("audio-ci-results/audio-source-last-end.txt").read_text(encoding="utf-8").startswith("CASE_END 001 ")
    {actions[outcome]}
def test_third():
    pass
'''
    result = run_wrapper(tmp_path, source)
    assert result.returncode == exit_code, result.stdout + result.stderr
    directory = tmp_path / 'audio-ci-results'
    collection = json.loads((directory / 'audio-collection.json').read_bytes())
    assert collection['collected'] == 3 and collection['oversized_count'] == 0
    start = (directory / 'audio-source-last-start.txt').read_text(encoding='utf-8').rstrip('\n')
    end = (directory / 'audio-source-last-end.txt').read_text(encoding='utf-8').rstrip('\n')
    assert start.startswith('CASE_START 002 ' if outcome == 'interrupt' else 'CASE_START 003 ')
    assert re.fullmatch(r'CASE_END 00[13] \d+\.\d{3}s', end)
    assert end.startswith('CASE_END 001 ' if outcome == 'interrupt' else 'CASE_END 003 ')
    assert start in result.stdout and end in result.stdout
    report = ET.parse(tmp_path / 'report.xml')
    cases = list(report.iter('testcase'))
    # Pytest leaves an unnamed in-flight placeholder after KeyboardInterrupt;
    # its actual count and our completed-case marker still name only test_first.
    named = [case for case in cases if case.get('name') is not None]
    assert len(named) == (1 if outcome == 'interrupt' else 3)
    assert len(cases) == (2 if outcome == 'interrupt' else 3)
    assert int(next(report.iter('testsuite')).get('tests')) == len(named)
    assert sum(case.find('failure') is not None for case in cases) == failures
    assert sum(case.find('skipped') is not None for case in cases) == skips


def test_oversized_collection_still_fails_before_any_case(tmp_path):
    source = ('import pytest\n@pytest.mark.parametrize("value", '
              f'[pytest.param(1, id="{"x" * 32768}")])\n'
              'def test_oversized(value):\n    pass\n')
    result = run_wrapper(tmp_path, source)
    assert result.returncode == 4, result.stdout + result.stderr
    directory = tmp_path / 'audio-ci-results'
    collection = json.loads((directory / 'audio-collection.json').read_bytes())
    assert collection['collected'] == 1 and collection['oversized_count'] == 1
    assert not (directory / 'audio-source-last-start.txt').exists()
    assert not (directory / 'audio-source-last-end.txt').exists()


def test_marker_write_failure_cannot_report_success(tmp_path):
    directory = tmp_path / 'audio-ci-results'
    (directory / 'audio-source-last-start.txt').mkdir(parents=True)
    result = run_wrapper(tmp_path, 'def test_probe():\n    pass\n')
    assert result.returncode != 0, result.stdout + result.stderr
    assert 'CASE_END ' not in result.stdout
    assert not (directory / 'audio-source-last-end.txt').exists()
