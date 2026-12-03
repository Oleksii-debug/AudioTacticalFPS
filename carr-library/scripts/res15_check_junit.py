"""Reject incomplete direct-pytest receipts in RES-15 source qualification."""
import argparse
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


def main() -> int:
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
