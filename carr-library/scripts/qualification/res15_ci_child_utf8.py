"""Qualify the finite 70-case fixture correction in actual isolated Windows.

This diagnostic delegates to the unchanged strict source/installed runner.
Only environment observations and copies of its original reports are added.
"""
from __future__ import annotations

import ast
from contextlib import contextmanager
import hashlib
import json
import locale
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET


SOURCE = '2a332d63bf3f27e46475d3b4543d00b212271e3c'
FIXTURE_BLOB = '6fdf160a77e4daea27d907c9ab7dd06019308eae'
RUNNER_BLOB = 'daae210d5b34f516da18a874d323db65fcafeb25'
ROOT = Path(__file__).resolve().parents[2]
SUITE = 'tests/packaging/test_ci_check.py'
RUNNER = ROOT / 'scripts/ci_check.py'
RESULTS = ROOT / 'ci-encoding-results'


def git(*arguments: str) -> str:
    return subprocess.check_output(
        ['git', '-C', str(ROOT.parent), *arguments], encoding='ascii').strip()


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    RESULTS.mkdir(exist_ok=True)
    assert sys.platform == 'win32', 'Actual Windows execution is required.'
    assert sys.version_info[:2] == (3, 11)
    assert sys.flags.isolated == 1 and sys.flags.utf8_mode == 0
    assert locale.getpreferredencoding(False).lower() == 'cp1252'
    assert git('rev-parse', 'HEAD^') == SOURCE
    assert set(git('diff', '--name-only', SOURCE, 'HEAD').splitlines()) == {
        '.github/workflows/res15-ci-child-utf8-qualification.yml',
        'carr-library/scripts/qualification/res15_ci_child_utf8.py',
    }
    assert git('hash-object', str(ROOT / SUITE)) == FIXTURE_BLOB
    assert git('hash-object', str(RUNNER)) == RUNNER_BLOB
    fixture = ast.parse((ROOT / SUITE).read_text(encoding='utf-8'))
    expected = [
        (group.name, method.name)
        for group in fixture.body if isinstance(group, ast.ClassDef)
        for method in group.body
        if isinstance(method, ast.FunctionDef) and method.name.startswith('test_')
    ]
    assert len(expected) == len(set(expected)) == 70
    before = {SUITE: digest(ROOT / SUITE), 'scripts/ci_check.py': digest(RUNNER)}
    runner = runpy.run_path(str(RUNNER))
    execute = runner['run_suite']
    scope = execute.__globals__
    original_child = scope['PYTEST_CHILD']
    original_reports = scope['_report_directory']
    summaries = {}
    for mode in ('source', 'installed'):
        report_directory = RESULTS / mode
        report_directory.mkdir(exist_ok=True)
        observation_path = report_directory / 'actual-test-interpreter.json'
        # These checks execute inside the real pytest child, before the
        # unchanged network/origin/complete-case policies start.
        observation = (
            'import json, locale, sys\nfrom pathlib import Path\n'
            + 'observed = dict(platform=sys.platform, version=sys.version, '
              'isolated=sys.flags.isolated, utf8_mode=sys.flags.utf8_mode, '
              'encoding=locale.getpreferredencoding(False))\n'
            + 'assert sys.platform == "win32" and sys.version_info[:2] == (3, 11)\n'
            + ('assert sys.flags.isolated == 1 and sys.flags.utf8_mode == 0\n'
               'assert locale.getpreferredencoding(False).lower() == "cp1252"\n'
               if mode == 'installed' else '')
            + 'Path(' + repr(str(observation_path)) + ').write_text('
              'json.dumps(observed, indent=2), encoding="utf-8")\n'
            + 'print("ACTUAL_TEST_INTERPRETER=" + json.dumps(observed), flush=True)\n'
        )
        scope['PYTEST_CHILD'] = observation + original_child

        @contextmanager
        def retain_report(suite):
            with original_reports(suite) as temporary:
                try:
                    yield temporary
                finally:
                    report = Path(temporary) / 'junit.xml'
                    if report.is_file():
                        shutil.copyfile(report, report_directory / 'junit.xml')

        scope['_report_directory'] = retain_report
        accepted = execute(SUITE, installed=(mode == 'installed'))
        report = report_directory / 'junit.xml'
        if not accepted or not report.is_file():
            raise RuntimeError(f'{mode} complete-module qualification failed.')
        cases = list(ET.parse(report).getroot().iter('testcase'))
        identities = [
            (case.attrib['classname'].split('.')[-1], case.attrib['name'])
            for case in cases
        ]
        assert len(identities) == 70 and set(identities) == set(expected), (
            'All original 70 case identities must match.')
        if mode == 'installed':
            assert identities == summaries['source']['cases'], (
                'Source and installed execution order must match.')
        assert not any(
            case.find(tag) is not None
            for case in cases for tag in ('failure', 'error', 'skipped')
        ), 'No adverse or skipped testcase is admitted.'
        summaries[mode] = {
            'status': 'PASS', 'cases': identities,
            'junit_sha256': digest(report),
            'interpreter': json.loads(observation_path.read_text(encoding='utf-8')),
        }
    assert before == {path: digest(ROOT / path) for path in before}
    summary = {
        'status': 'PASS', 'source': SOURCE, 'control': git('rev-parse', 'HEAD'),
        'fixture_blob': FIXTURE_BLOB, 'runner_blob': RUNNER_BLOB,
        'input_sha256': before, 'outcomes': summaries,
        'final_owner': 'NOT_RUN', 'installed_nvda': 'NOT_RUN', 'final_zip': 'NOT_CREATED',
    }
    (RESULTS / 'qualification.json').write_text(
        json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print('PASS: 70 original source cases and the same 70 actual isolated CP1252 installed cases.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
