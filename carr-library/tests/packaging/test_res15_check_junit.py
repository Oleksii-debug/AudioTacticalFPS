"""Synthetic direct-pytest receipt admission, including pytest 9 subtests."""
from pathlib import Path
import runpy
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).with_name('res15_check_junit.py')
if not SCRIPT.is_file():
    SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/res15_check_junit.py'
require_pass = runpy.run_path(str(SCRIPT))['require_pass']


def report(tmp_path, text):
    path = tmp_path / 'receipt.xml'
    path.write_text(text, encoding='utf-8')
    return path


@pytest.mark.parametrize('wrapped', [False, True])
def test_all_pass_and_subtest_counter(tmp_path, wrapped):
    xml = '<testsuite tests="3" errors="0" failures="0" skipped="0"><testcase name="one"/></testsuite>'
    if wrapped:
        xml = '<testsuites>' + xml + '</testsuites>'
    assert require_pass(report(tmp_path, xml)) == 1


@pytest.mark.parametrize('xml', [
    '<invalid/>', '<testsuites/>', '<testsuites><other/></testsuites>',
    '<testsuite tests="0" errors="0" failures="0" skipped="0"/>',
    '<testsuite tests="0" errors="0" failures="0" skipped="0"><testcase/></testsuite>',
    '<testsuite tests="1" errors="0" failures="0"><testcase/></testsuite>',
    '<testsuite tests="1" errors="x" failures="0" skipped="0"><testcase/></testsuite>',
    '<testsuite tests="1" errors="1" failures="0" skipped="0"><testcase/></testsuite>',
    '<testsuite tests="1" errors="0" failures="1" skipped="0"><testcase/></testsuite>',
    '<testsuite tests="1" errors="0" failures="0" skipped="1"><testcase/></testsuite>',
    '<testsuite tests="1" errors="0" failures="0" skipped="0"><testcase><skipped/></testcase></testsuite>',
    '<testsuite tests="1" errors="0" failures="0" skipped="0"><testcase><failure/></testcase></testsuite>',
    '<testsuite tests="1" errors="0" failures="0" skipped="0"><testcase><error/></testcase></testsuite>',
])
def test_invalid_or_nonpass_receipt(tmp_path, xml):
    with pytest.raises((ValueError, KeyError)):
        require_pass(report(tmp_path, xml))


@pytest.mark.parametrize('text,pytest_code,gate_code', [
    ('def test_case(): pass', 0, 0),
    ('import pytest\n@pytest.mark.skip(reason="fixture")\ndef test_case(): pass', 0, 1),
    ('import pytest\n@pytest.mark.xfail(reason="fixture")\ndef test_case(): assert False', 0, 1),
    ('import pytest\n@pytest.mark.xfail(reason="fixture")\ndef test_case(): pass', 1, 1),
    ('def test_case(): assert False', 1, 1),
    ('def test_case(subtests):\n    with subtests.test(i=1): assert True', 0, 0),
])
def test_real_pytest_receipt(tmp_path, text, pytest_code, gate_code):
    source = tmp_path / 'test_synthetic.py'
    source.write_text(text, encoding='utf-8')
    receipt = tmp_path / 'test.xml'
    run = subprocess.run([sys.executable, '-m', 'pytest', '-q', '--noconftest',
                          '-o', 'xfail_strict=true', '--junitxml', str(receipt), str(source)],
                         cwd=tmp_path, capture_output=True, timeout=30)
    assert run.returncode == pytest_code, run.stdout.decode(errors='replace')
    gate = subprocess.run([sys.executable, str(SCRIPT), str(receipt)],
                          capture_output=True, timeout=30)
    assert gate.returncode == gate_code, gate.stdout.decode(errors='replace')


def test_missing_or_malformed_report_is_fatal(tmp_path):
    malformed = report(tmp_path, '<testsuite')
    gate = subprocess.run([sys.executable, str(SCRIPT), str(malformed),
                           str(tmp_path / 'missing.xml')], capture_output=True, timeout=30)
    assert gate.returncode == 1
    assert gate.stdout.count(b'FAIL:') == 2


@pytest.mark.parametrize('text,expected', [
    ('def test_case(): pass', 0),
    ('import pytest\n@pytest.mark.xfail(strict=False, reason="fixture")\ndef test_case(): pass', 1),
    ('import pytest\n@pytest.mark.xfail(strict=False, reason="fixture")\ndef test_case(): assert False', 1),
    ('import pytest\n@pytest.mark.xfail(reason="fixture")\ndef test_case(): pass', 1),
    ('import pytest\n@pytest.mark.skip(reason="fixture")\ndef test_case(): pass', 1),
    ('def test_case(): assert False', 1),
    ('def test_case(subtests):\n    with subtests.test(i=1): assert True', 0),
    ('def test_case(subtests):\n    with subtests.test(i=1): assert False', 1),
    ('def not_a_test(): pass', 5),
])
def test_required_direct_pytest_report_policy(tmp_path, text, expected):
    source = tmp_path / 'test_synthetic.py'
    source.write_text(text, encoding='utf-8')
    receipt = tmp_path / 'report.xml'
    run = subprocess.run([sys.executable, str(SCRIPT), '--pytest', '-q', '--noconftest',
                          '--junitxml', str(receipt), str(source)],
                         cwd=tmp_path, capture_output=True, timeout=30)
    assert run.returncode == expected, run.stdout.decode(errors='replace')
    if expected == 0:
        assert require_pass(receipt) == 1
    if 'strict=False' in text or 'mark.skip' in text:
        assert b'FAIL: required pytest reported' in run.stdout


@pytest.mark.parametrize('kind', ['collection-skip', 'deselection'])
def test_required_direct_mixed_incomplete_run(tmp_path, kind):
    source = tmp_path / 'test_synthetic.py'
    source.write_text('def test_good(): pass\ndef test_other(): pass\n', encoding='utf-8')
    args = [str(source)]
    if kind == 'collection-skip':
        other = tmp_path / 'test_skipped.py'
        other.write_text('import pytest\npytest.skip("fixture", allow_module_level=True)\n', encoding='utf-8')
        args.append(str(other))
    else:
        args += ['-k', 'test_good']
    run = subprocess.run([sys.executable, str(SCRIPT), '--pytest', '-q', '--noconftest', *args],
                         cwd=tmp_path, capture_output=True, timeout=30)
    assert run.returncode == 1, run.stdout.decode(errors='replace')
    assert b'FAIL: required pytest reported' in run.stdout


def test_direct_selector_and_environment_are_isolated(tmp_path, monkeypatch):
    source = tmp_path / 'test_synthetic.py'
    source.write_text('class TestSelected:\n    def test_good(self): pass\ndef test_other(): assert False\n', encoding='utf-8')
    monkeypatch.setenv('PYTEST_ADDOPTS', '--definitely-invalid-flag')
    monkeypatch.setenv('PYTEST_PLUGINS', 'definitely_missing_pytest_plugin')
    run = subprocess.run([sys.executable, str(SCRIPT), '--pytest', '-q', '--noconftest',
                          str(source) + '::TestSelected'],
                         cwd=tmp_path, capture_output=True, timeout=30)
    assert run.returncode == 0, (run.stdout + run.stderr).decode(errors='replace')


@pytest.mark.parametrize('mode,expected', [
    ('normal', 0), ('subtests', 0), ('reordered', 0),
    ('missing_setup', 1), ('missing_teardown', 1),
    ('duplicate_setup', 1), ('duplicate_teardown', 1),
    ('failed_teardown_exit_masked', 1), ('failed_collection_exit_masked', 1),
])
def test_direct_requires_complete_lifecycle(tmp_path, mode, expected):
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
    run = subprocess.run([sys.executable, str(SCRIPT), '--pytest', '-q', '--junitxml', str(tmp_path / 'receipt.xml'), *args, *paths],
                         cwd=tmp_path, capture_output=True, timeout=30)
    assert run.returncode == expected, (run.stdout + run.stderr).decode(errors='replace')
    if expected:
        assert b'FAIL: required pytest reported' in run.stdout


@pytest.mark.parametrize('mode,expected', [
    ('distinct_classes', 2), ('distinct_params', 2), ('distinct_suites', 2),
    ('legacy_name_only', 1), ('subtest_count', 1),
    ('duplicate_same_suite', None), ('duplicate_across_suites', None),
    ('duplicate_name_only', None), ('missing_name', None),
    ('empty_name', None), ('blank_name', None),
])
def test_direct_receipt_case_identity(tmp_path, mode, expected):
    import xml.etree.ElementTree as ET

    root = ET.Element('testsuites')
    suite = ET.SubElement(root, 'testsuite', tests='1', errors='0', failures='0', skipped='0')
    first = ET.SubElement(suite, 'testcase', classname='test_probe', name='test_one')
    if mode in ('distinct_classes', 'distinct_params', 'duplicate_same_suite', 'duplicate_name_only'):
        suite.set('tests', '2')
        second = ET.SubElement(suite, 'testcase', first.attrib.copy())
        if mode == 'distinct_classes':
            second.set('classname', 'test_other')
        elif mode == 'distinct_params':
            first.set('name', 'test_one[a]')
            second.set('name', 'test_one[b]')
        elif mode == 'duplicate_name_only':
            del first.attrib['classname']
            del second.attrib['classname']
    elif mode in ('distinct_suites', 'duplicate_across_suites'):
        other = ET.SubElement(root, 'testsuite', suite.attrib.copy())
        second = ET.SubElement(other, 'testcase', first.attrib.copy())
        if mode == 'distinct_suites':
            second.set('name', 'test_two')
    elif mode == 'legacy_name_only':
        del first.attrib['classname']
    elif mode == 'subtest_count':
        suite.set('tests', '4')
    elif mode == 'missing_name':
        del first.attrib['name']
    elif mode in ('empty_name', 'blank_name'):
        first.set('name', '' if mode == 'empty_name' else '  ')
    path = tmp_path / 'identity.xml'
    ET.ElementTree(root).write(path, encoding='utf-8')
    if expected is None:
        with pytest.raises(ValueError):
            require_pass(path)
    else:
        assert require_pass(path) == expected


def test_direct_receipt_rejects_replaced_real_case(tmp_path):
    import xml.etree.ElementTree as ET

    source = tmp_path / 'test_probe.py'
    source.write_text('def test_one(): pass\ndef test_two(): pass\n', encoding='utf-8')
    path = tmp_path / 'real.xml'
    run = subprocess.run([sys.executable, '-m', 'pytest', '-q', '--noconftest',
                          '--junitxml', str(path), str(source)], cwd=tmp_path,
                         capture_output=True, timeout=30)
    assert run.returncode == 0, run.stdout
    assert require_pass(path) == 2
    root = ET.parse(path).getroot()
    suite = root.find('testsuite')
    first, second = suite.findall('testcase')
    second.set('name', first.attrib['name'])
    second.set('classname', first.attrib['classname'])
    ET.ElementTree(root).write(path, encoding='utf-8')
    # The number of cases and every summary counter are unchanged.
    with pytest.raises(ValueError, match='Duplicate JUnit case identity'):
        require_pass(path)


# Required pytest must not silently disable expected-failure semantics.
@pytest.mark.parametrize('runner', ['direct', 'outer'])
@pytest.mark.parametrize('mode,expected', [
    ('ordinary', 0), ('inactive_marker', 0), ('ordinary_xpass', 1),
    ('explicit_override', 1), ('override_without_marker', 1),
    ('collection_override', 1),
])
def test_required_runxfail_policy(tmp_path, runner, mode, expected):
    import os

    scripts = SCRIPT.parent
    source = tmp_path / 'test_probe.py'
    marker = {
        'inactive_marker': '@pytest.mark.xfail(False, reason="inactive")\n',
        'ordinary_xpass': '@pytest.mark.xfail(reason="fixture")\n',
        'explicit_override': '@pytest.mark.xfail(reason="fixture")\n',
        'collection_override': '@pytest.mark.xfail(reason="fixture")\n',
    }.get(mode, '')
    source.write_text('import pytest\n' + marker + 'def test_one(): pass\n',
                      encoding='utf-8')
    if mode == 'collection_override':
        (tmp_path / 'conftest.py').write_text(
            'def pytest_collection_modifyitems(config, items):\n'
            '    config.option.runxfail = True\n', encoding='utf-8')
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
    for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH'):
        env.pop(key, None)
    if runner == 'direct':
        cmd = [sys.executable, str(SCRIPT), '--pytest']
    else:
        child = runpy.run_path(str(scripts / 'ci_check.py'))['PYTEST_CHILD']
        cmd = [sys.executable, '-c', 'REQUIRE_ALL_COLLECTED = True\n' + child,
               'offline', 'source', str(scripts.parent)]
    cmd += ['-o', 'addopts=', '-o', 'xfail_strict=true', '-q',
            '--junitxml', str(tmp_path / 'receipt.xml')]
    if mode in ('explicit_override', 'override_without_marker'):
        cmd += ['--runxfail']
    cmd += [str(source)]
    run = subprocess.run(cmd, cwd=tmp_path, env=env, capture_output=True, timeout=30)
    output = (run.stdout + run.stderr).decode(errors='replace')
    assert run.returncode == expected, output
    if mode in ('explicit_override', 'override_without_marker', 'collection_override'):
        assert '--runxfail disables required XFAIL/XPASS detection' in output
