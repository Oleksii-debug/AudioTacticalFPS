"""Reject incomplete direct-pytest receipts in RES-15 source qualification."""
import argparse
import os
import sys
from pathlib import Path
import xml.etree.ElementTree as ET


def require_pass(path: Path) -> int:
    root = ET.parse(path).getroot()
    if root.tag == 'testsuite':
        suites = [root]
    elif root.tag == 'testsuites':
        suites = list(root)
    else:
        raise ValueError('Unexpected JUnit root')
    if not suites or any(suite.tag != 'testsuite' for suite in suites):
        raise ValueError('Missing or unexpected JUnit suites')
    passed = 0
    for suite in suites:
        cases = suite.findall('testcase')
        if not cases or int(suite.attrib['tests']) < len(cases):
            raise ValueError('Missing or inconsistent JUnit cases')
        if any(int(suite.attrib[key]) != 0 for key in ('errors', 'failures', 'skipped')):
            raise ValueError('Required JUnit suite contains errors, failures or skips')
        if any(case.find(tag) is not None for case in cases
               for tag in ('error', 'failure', 'skipped')):
            raise ValueError('Required JUnit case did not pass')
        passed += len(cases)
    return passed


def run_required_pytest(args: list[str]) -> int:
    """Apply the same report-level XFAIL/XPASS policy as ci_check.py.

    This direct mode keeps explicit selectors and --noconftest available for
    the source-only vault/inventory receipts. The XML is still checked separately.
    """
    for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS'):
        os.environ.pop(key, None)
    os.environ['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
    import pytest

    class RejectIncompleteReports:
        def __init__(self):
            self.reasons = set()

        def pytest_runtest_logreport(self, report):
            if hasattr(report, 'wasxfail'):
                self.reasons.add('XFAIL or XPASS')
            elif report.skipped:
                self.reasons.add('skipped test')

        def pytest_collectreport(self, report):
            if report.skipped:
                self.reasons.add('skipped collection')

        def pytest_deselected(self, items):
            if items:
                self.reasons.add('deselected test')

    policy = RejectIncompleteReports()
    status = pytest.main(['-o', 'addopts=', '-o', 'xfail_strict=true', *args],
                         plugins=[policy])
    if policy.reasons:
        print('FAIL: required pytest reported ' + ', '.join(sorted(policy.reasons)),
              flush=True)
        if status == pytest.ExitCode.OK:
            status = pytest.ExitCode.TESTS_FAILED
    return int(status)


def main() -> int:
    if sys.argv[1:2] == ['--pytest']:
        return run_required_pytest(sys.argv[2:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reports', type=Path, nargs='+')
    failed = False
    for report in parser.parse_args().reports:
        try:
            passed = require_pass(report)
        except (OSError, ET.ParseError, KeyError, ValueError) as exc:
            print(f'FAIL: {report}: {exc}', flush=True)
            failed = True
        else:
            print(f'PASS: {report}: {passed} required JUnit cases', flush=True)
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
