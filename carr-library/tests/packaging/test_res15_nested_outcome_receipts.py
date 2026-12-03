"""Both receipt gates reject hidden XML outcomes and nested case/suite structure."""
from contextlib import contextmanager
from pathlib import Path
import runpy
import xml.etree.ElementTree as ET

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts'


@pytest.mark.parametrize('runner', ['direct', 'outer'])
@pytest.mark.parametrize('mode,expected', [
    ('normal', True), ('subtest_count', True), ('metadata', True),
    ('suite_error', False), ('nested_failure', False), ('nested_skip', False),
    ('nested_extra_case', False), ('nested_empty_suite', False),
])
def test_nested_outcome_receipt(tmp_path, monkeypatch, runner, mode, expected):
    root = ET.Element('testsuites')
    suite = ET.SubElement(root, 'testsuite', tests='1', errors='0', failures='0', skipped='0')
    case = ET.SubElement(suite, 'testcase', name='test_one', classname='test_probe')
    if mode == 'subtest_count':
        suite.set('tests', '4')
    elif mode == 'metadata':
        ET.SubElement(ET.SubElement(suite, 'properties'), 'property', name='run', value='test')
        ET.SubElement(case, 'system-out').text = '<failure> is just text'
    elif mode == 'suite_error':
        ET.SubElement(suite, 'error')
    elif mode in ('nested_failure', 'nested_skip'):
        ET.SubElement(ET.SubElement(case, 'unexpected'), 'failure' if mode == 'nested_failure' else 'skipped')
    elif mode == 'nested_extra_case':
        suite.set('tests', '2')
        ET.SubElement(ET.SubElement(suite, 'unexpected'), 'testcase', name='test_hidden')
    elif mode == 'nested_empty_suite':
        ET.SubElement(case, 'testsuite', tests='0', errors='0', failures='0', skipped='0')
    receipt = tmp_path / 'junit.xml'
    ET.ElementTree(root).write(receipt, encoding='utf-8')
    if runner == 'direct':
        require_pass = runpy.run_path(str(SCRIPTS / 'res15_check_junit.py'))['require_pass']
        if expected:
            assert require_pass(receipt) == 1
        else:
            with pytest.raises(ValueError):
                require_pass(receipt)
    else:
        run_suite = runpy.run_path(str(SCRIPTS / 'ci_check.py'))['run_suite']
        source = tmp_path / 'test_probe.py'
        source.write_text('def test_one(): pass\n', encoding='utf-8')

        @contextmanager
        def report_directory(_suite):
            yield tmp_path

        def run_child(args, *, env):
            assert Path(args[args.index('--junitxml') + 1]) == receipt
            return 0

        monkeypatch.setitem(run_suite.__globals__, 'ROOT', tmp_path)
        monkeypatch.setitem(run_suite.__globals__, '_report_directory', report_directory)
        monkeypatch.setitem(run_suite.__globals__, '_run_test_process', run_child)
        assert run_suite(source.name) is expected
