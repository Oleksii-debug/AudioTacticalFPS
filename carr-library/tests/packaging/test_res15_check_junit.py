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
