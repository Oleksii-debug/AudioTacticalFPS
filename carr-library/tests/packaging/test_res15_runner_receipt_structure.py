"""Outer runner receipt admission, isolated from the native process owner."""
from contextlib import contextmanager
import os
from pathlib import Path
import runpy
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/ci_check.py'


@pytest.mark.parametrize('mode, expected', [
    ('normal', True), ('subtests', True), ('single_suite', True),
    ('wrong_root', False), ('foreign_suite', False), ('empty_suite', False),
    ('missing_counter', False), ('invalid_counter', False), ('negative_counter', False),
    ('undercount', False), ('hidden_error', False), ('hidden_failure', False),
    ('hidden_skip', False), ('nested_case', False), ('actual_failure', False),
])
def test_required_receipt_structure(tmp_path, monkeypatch, mode, expected):
    runner = runpy.run_path(str(SCRIPT))['run_suite']
    source = tmp_path / 'test_probe.py'
    source.write_text({
        'subtests': 'def test_one(subtests):\n    for i in range(3):\n        with subtests.test(i=i): assert True\n',
        'actual_failure': 'def test_one(): assert False\n',
    }.get(mode, 'def test_one(): pass\n'), encoding='utf-8')

    @contextmanager
    def report_directory(_suite):
        yield tmp_path

    def run_child(args, *, env):
        receipt = Path(args[args.index('--junitxml') + 1])
        # Generate genuine pytest XML, then vary only the receipt boundary.
        child = subprocess.run([sys.executable, '-m', 'pytest', '-q', '--noconftest',
                                '--junitxml', str(receipt), str(source)],
                               cwd=tmp_path, env=env, capture_output=True, timeout=30)
        assert child.returncode == (1 if mode == 'actual_failure' else 0), child.stdout
        root = ET.parse(receipt).getroot()
        suite = root.find('testsuite')
        assert suite is not None
        if mode == 'single_suite':
            root = suite
        elif mode == 'wrong_root':
            root.tag = 'unexpected'
        elif mode == 'foreign_suite':
            ET.SubElement(root, 'unexpected')
        elif mode == 'empty_suite':
            ET.SubElement(root, 'testsuite', suite.attrib)
        elif mode == 'missing_counter':
            del suite.attrib['errors']
        elif mode == 'invalid_counter':
            suite.set('errors', 'invalid')
        elif mode == 'negative_counter':
            suite.set('errors', '-1')
        elif mode == 'undercount':
            suite.set('tests', '0')
        elif mode.startswith('hidden_'):
            suite.set({'hidden_error': 'errors', 'hidden_failure': 'failures',
                       'hidden_skip': 'skipped'}[mode], '1')
        elif mode == 'nested_case':
            case = suite.find('testcase')
            suite.remove(case)
            ET.SubElement(suite, 'unexpected').append(case)
        ET.ElementTree(root).write(receipt, encoding='utf-8')
        return child.returncode

    namespace = runner.__globals__
    monkeypatch.setitem(namespace, 'ROOT', tmp_path)
    monkeypatch.setitem(namespace, '_report_directory', report_directory)
    monkeypatch.setitem(namespace, '_run_test_process', run_child)
    assert runner(source.name) is expected
