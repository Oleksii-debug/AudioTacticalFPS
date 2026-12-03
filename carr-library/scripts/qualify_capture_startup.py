"""Qualify capture startup ownership on an exact baseline/fix source pair."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import importlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
from threading import Lock
import xml.etree.ElementTree as ET

SOURCES = {
    'baseline': ('ca6cc9382aaafe630a05f4c709e84d1d72983cc9',
                 '1b02b4e04bb62cba201c9b78445bc968e8004481'),
    'fixed': ('4fb660975d74a13e4d20b484bfb60d2715fb83b4',
              'b2bfcb0af1de76898336dca9b1e9c1aa2c60d42c'),
}
MODULES = (
    'tests/audio/test_capture_startup_ownership.py',
    'tests/audio/test_capture_ownership.py',
    'tests/audio/test_owned_audio_processes.py',
    'tests/audio/test_subprocess_environment.py',
)
BASELINE_FUNCTION = 'test_first_post_launch_failure_reaps_child_and_closes_pipes'
BASELINE_NAMES = {
    BASELINE_FUNCTION + '[error-ordinary-child]',
    BASELINE_FUNCTION + '[error-owned-family]',
}
SOURCE_PATHS = ('src', 'bootstrap', 'packaging', 'scripts', 'tests', 'pyproject.toml')
CONTROL_WORKFLOW = '.github/workflows/res03-capture-startup-source.yml'
VERDICT = re.compile(
    r'(PASS|FAIL): (tests/[^:]+): junit_passed=(\d+), failed=(\d+), '
    r'skipped=(\d+), pytest_exit=(\d+), elapsed_seconds=([0-9.]+)')


def git(project, *arguments):
    return subprocess.check_output(
        ['git', '-C', str(project), *arguments], text=True, encoding='utf-8').strip()


def clean_source(project):
    dirty = git(project, 'status', '--porcelain=v1', '--untracked-files=all',
                '--ignored=matching', '--', *SOURCE_PATHS)
    if dirty:
        raise ValueError('Executable source inventory changed: ' + dirty)


def source_identity(project, phase):
    commit, tree = SOURCES[phase]
    if git(project, 'rev-parse', 'HEAD') != commit:
        raise ValueError('Checkout is not the exact selected immutable source.')
    if git(project, 'rev-parse', 'HEAD^{tree}') != tree:
        raise ValueError('Checkout tree does not match the immutable source.')
    clean_source(project)
    if list(metadata.distributions(name='universal-research-library')):
        raise ValueError('The application must remain uninstalled.')
    return dict(commit=commit, tree=tree,
                source_tree=git(project, 'rev-parse', 'HEAD:carr-library/src'),
                runner_sha256=sha256((project / 'scripts/ci_check.py').read_bytes()).hexdigest(),
                regression_sha256=sha256((project / MODULES[0]).read_bytes()).hexdigest(),
                clean=True, application_installed=False)


def control_identity(expected):
    root = Path(__file__).resolve(strict=True).parents[1]
    if not re.fullmatch('[0-9a-f]{40}', expected):
        raise ValueError('Use the exact source-only control commit.')
    if git(root, 'rev-parse', 'HEAD') != expected:
        raise ValueError('The qualification control is not the requested immutable commit.')
    clean_source(root)
    if git(root.parent, 'status', '--porcelain=v1', '--untracked-files=all',
           '--ignored=matching', '--', '.github/workflows'):
        raise ValueError('The control workflow inventory changed.')
    return dict(commit=expected, tree=git(root, 'rev-parse', 'HEAD^{tree}'),
                script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                workflow_sha256=sha256((root.parent / CONTROL_WORKFLOW).read_bytes()).hexdigest(),
                clean=True)


class CleanupObserver:
    """Read actual fixture cleanup results without changing a helper or outcome.

    Only the return event of the exact source fixture's cleanup function is
    observed. Errors in this observer are recorded and rejected by the parent;
    they never substitute for a pytest failure or terminate a child themselves.
    """
    def __init__(self, source):
        self.source = Path(source).resolve(strict=True)
        self.source_sha256 = sha256(self.source.read_bytes()).hexdigest()
        self.rows, self.errors = [], []
        self.previous, self.failed = None, False

    def _error(self, error):
        self.failed = True
        try:
            if len(self.errors) < 16:
                self.errors.append(dict(type=type(error).__name__, message=str(error)[:512]))
        except BaseException:
            # Diagnostic formatting/allocation cannot change the test outcome.
            # The independent failure flag still rejects the observation.
            pass

    def __call__(self, frame, event, argument):
        if event != 'return' or frame.f_code.co_name != '_last_cleanup':
            return
        try:
            if Path(frame.f_code.co_filename).resolve(strict=True) != self.source:
                return
            if len(self.rows) >= 16:
                raise ValueError('The baseline emitted too many cleanup observations.')
            tracked, owned = frame.f_locals['tracked'], frame.f_locals['owned']
            self.rows.append(dict(
                test_name=frame.f_back.f_code.co_name,
                owned_tree=owned,
                children=[dict(pid=child.pid, returncode=child.poll(),
                               family_quiescent=(getattr(child, '_carr_family_quiescent', False)
                                                 if owned else None))
                          for child in tracked.children],
                pipes_closed=[pipe.closed for pipe in tracked.pipes]))
        except BaseException as error:
            self._error(error)

    def start(self):
        self.previous = sys.getprofile()
        if self.previous is not None:
            raise ValueError('The baseline requires an unused observational profile slot.')
        sys.setprofile(self)

    def finish(self, destination, *, pytest_policy_seen):
        intact = sys.getprofile() is self
        sys.setprofile(self.previous)
        if not intact:
            self._error(ValueError('The baseline replaced its cleanup observer.'))
        record = dict(
            schema=1, kind='capture-startup-test-owned-cleanup',
            scope='actual test-owned child settlement; no audio or installed-app acceptance',
            source_test=str(self.source), source_test_sha256=self.source_sha256,
            profile_intact=intact, observer_failed=self.failed,
            pytest_policy_seen=pytest_policy_seen,
            rows=self.rows, errors=self.errors)
        Path(destination).write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')


def validate_baseline(code, report, cleanup_report, source):
    cases = list(ET.parse(report).iter('testcase'))
    if code != 1 or len(cases) != 2 or {case.get('name') for case in cases} != BASELINE_NAMES:
        raise ValueError('The baseline did not report exactly the two intended failures.')
    for case in cases:
        failures = case.findall('failure')
        if len(failures) != 1 or case.find('error') is not None or case.find('skipped') is not None:
            raise ValueError('A setup error, skip or unexpected outcome is not reproduction.')
        details = failures[0].get('message', '') + '\n' + (failures[0].text or '')
        if ('AssertionError: The runner released an actual live child.' not in details
                or not re.search(r'assert\s+None\s+is\s+not\s+None', details)):
            raise ValueError('A baseline failure did not witness the exact live-child leak.')
    if cleanup_report.stat().st_size > 65536:
        raise ValueError('Cleanup observations exceeded their bound.')
    proof = json.loads(cleanup_report.read_text(encoding='utf-8'))
    source = Path(source).resolve(strict=True)
    if (proof.get('schema') != 1 or proof.get('kind') != 'capture-startup-test-owned-cleanup'
            or proof.get('source_test') != str(source)
            or proof.get('source_test_sha256') != sha256(source.read_bytes()).hexdigest()
            or proof.get('profile_intact') is not True
            or proof.get('observer_failed') is not False
            or proof.get('pytest_policy_seen') is not False
            or proof.get('errors') != []):
        raise ValueError('The exact observational cleanup receipt is incomplete or failed.')
    rows = proof.get('rows')
    if (type(rows) is not list or len(rows) != 2
            or any(type(row.get('owned_tree')) is not bool for row in rows)
            or {row['owned_tree'] for row in rows} != {False, True}):
        raise ValueError('Both baseline ownership modes require their own cleanup witness.')
    for row in rows:
        children, pipes = row.get('children'), row.get('pipes_closed')
        if (row.get('test_name') != BASELINE_FUNCTION
                or type(children) is not list or len(children) != 1
                or type(pipes) is not list or len(pipes) != 3
                or any(closed is not True for closed in pipes)):
            raise ValueError('The baseline did not close all exact captured child streams.')
        child = children[0]
        if (type(child.get('pid')) is not int or child['pid'] <= 0
                or type(child.get('returncode')) is not int
                or (row['owned_tree'] and child.get('family_quiescent') is not True)
                or (not row['owned_tree'] and child.get('family_quiescent') is not None)):
            raise ValueError('The actual child or owned native family did not settle.')
    return dict(
        status='REPRODUCED', pytest_exit=code, passed=0, failed=2, skipped=0,
        report_sha256=sha256(report.read_bytes()).hexdigest(),
        cleanup_sha256=sha256(cleanup_report.read_bytes()).hexdigest(),
        actual_cleanup_observations=2)


def baseline(ci, project, evidence):
    report, cleanup = evidence / 'baseline.xml', evidence / 'baseline-cleanup.json'
    nodes = [str(project / MODULES[0]) + '::' + name for name in sorted(BASELINE_NAMES)]
    environment = dict(os.environ)
    for name in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH', 'CARR_CI_ALLOW_LOOPBACK'):
        environment.pop(name, None)
    environment.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', PYTHONDONTWRITEBYTECODE='1',
                       PYTHONUTF8='1', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                       HF_HUB_DISABLE_TELEMETRY='1', ORT_DISABLE_TELEMETRY='1',
                       DO_NOT_TRACK='1')
    prelude = (
        'import sys, runpy\n'
        'sys.path[:0] = ' + repr([str(project / 'src'), str(project)]) + '\n'
        'REQUIRE_ALL_COLLECTED = True\n'
        '_control = runpy.run_path(' + repr(str(Path(__file__).resolve())) +
        ', run_name="capture_cleanup_observer")\n'
        '_observer = _control["CleanupObserver"](' + repr(str(project / MODULES[0])) + ')\n'
        '_observer.start()\n'
        '_failure = None\n'
        'try:\n'
        '    exec(' + repr(ci['PYTEST_CHILD']) + ')\n'
        'except BaseException as _error:\n'
        '    _failure = _error\n'
        '    raise\n'
        'finally:\n'
        '    try:\n'
        '        _policy = globals().get("policy")\n'
        '        _observer.finish(' + repr(str(cleanup)) +
        ', pytest_policy_seen=True if _policy is None else _policy.seen)\n'
        '    except BaseException as _observation_error:\n'
        '        if _failure is None:\n'
        '            raise\n'
        '        _failure.add_note("Cleanup receipt failed: " + repr(_observation_error))\n')
    command = [sys.executable, '-I', '-B', '-X', 'utf8', '-c', prelude,
               'offline', 'source', str(project), '-o', 'addopts=', '-o', 'xfail_strict=true',
               '-o', 'faulthandler_timeout=120', '-vv', '--junitxml', str(report),
               '--basetemp', str(evidence / 'baseline-temp'), '--', *nodes]
    (evidence / 'baseline-invocation.json').write_text(
        json.dumps(dict(command=command, cwd=str(project), network='offline',
                        expected_cases=sorted(BASELINE_NAMES)), indent=2) + '\n', encoding='utf-8')
    code = ci['_run_test_process'](command, env=environment, cwd=project, timeout=180)
    return validate_baseline(code, report, cleanup, project / MODULES[0])


class VerdictObserver:
    """Observe the unchanged strict runner's summaries without changing its verdict."""
    def __init__(self, output):
        self.output, self.lock, self.rows = output, Lock(), []

    def write(self, text):
        with self.lock:
            written = self.output.write(text)
            match = VERDICT.fullmatch(text.strip())
            if match:
                verdict, path, passed, failed, skipped, code, elapsed = match.groups()
                self.rows.append(dict(verdict=verdict, path=path, passed=int(passed),
                                      failed=int(failed), skipped=int(skipped),
                                      pytest_exit=int(code), elapsed_seconds=float(elapsed)))
            return written

    def flush(self):
        self.output.flush()


def fixed(ci, project, evidence):
    (evidence / 'fixed-invocation.json').write_text(json.dumps(dict(
        runner=str(project / 'scripts/ci_check.py'), entry='run_suite', jobs=2,
        modules=list(MODULES), network='offline', require_every_collected_case=True,
        source_runner_unchanged=True), indent=2) + '\n', encoding='utf-8')
    observer = VerdictObserver(sys.stdout)
    original = sys.stdout
    try:
        sys.stdout = observer
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix='required-suite') as workers:
            complete = list(workers.map(ci['run_suite'], MODULES))
    finally:
        sys.stdout = original
    rows = observer.rows
    if (len(complete) != len(MODULES) or not all(complete) or len(rows) != len(MODULES)
            or {row['path'] for row in rows} != set(MODULES)
            or any(row['verdict'] != 'PASS' or row['failed'] or row['skipped']
                   or row['pytest_exit'] or row['passed'] < 1 for row in rows)
            or next(row for row in rows if row['path'] == MODULES[0])['passed'] != 6):
        raise ValueError('All four complete modules and all six new cases must pass without skips.')
    print(f'Required suites complete: {len(complete)}; passed={sum(complete)}; failed=0', flush=True)
    return dict(status='PASS', modules=len(rows), passed=sum(row['passed'] for row in rows),
                failed=0, skipped=0, suites=sorted(rows, key=lambda row: row['path']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=tuple(SOURCES), required=True)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--control-commit', required=True)
    args = parser.parse_args()
    if not (sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1):
        raise ValueError('Run this source-only qualification with -I -B -X utf8.')
    project, evidence = args.project.resolve(strict=True), args.evidence.resolve()
    control = Path(__file__).resolve(strict=True).parents[1]
    if (project.parent == control.parent or evidence.is_relative_to(project.parent)
            or evidence.is_relative_to(control.parent)):
        raise ValueError('Control, product and evidence must use separate checkout roots.')
    evidence.mkdir(parents=True, exist_ok=False)
    os.environ.update(PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1',
                      PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
    result = dict(
        phase=args.phase, status='FAIL', python=sys.version, executable=sys.executable,
        started_utc=datetime.now(timezone.utc).isoformat(),
        scope='source-only; actual synthetic child ownership, no application build/install or audio acceptance')
    failure = None
    try:
        result['control_before'] = control_identity(args.control_commit)
        result['before'] = source_identity(project, args.phase)
        sys.path[:0] = [str(project / 'src'), str(project)]
        for name, expected in (('carr_library', project / 'src/carr_library'),
                               ('bootstrap', project / 'bootstrap')):
            imported = importlib.import_module(name)
            if Path(imported.__file__).resolve(strict=True).parent != expected:
                raise ValueError('A declared package resolved outside the selected source: ' + name)
        ci = runpy.run_path(str(project / 'scripts/ci_check.py'), run_name='capture_strict_source')
        result['qualification'] = (baseline(ci, project, evidence) if args.phase == 'baseline'
                                   else fixed(ci, project, evidence))
    except BaseException as exc:
        failure = exc
    for label, check in (
            ('after', lambda: source_identity(project, args.phase)),
            ('control_after', lambda: control_identity(args.control_commit))):
        try:
            result[label] = check()
        except BaseException as exc:
            if failure is None:
                failure = exc
            else:
                failure.add_note('Post-run source identity also failed: ' + str(exc))
    if failure is None:
        result['status'] = result['qualification']['status']
    else:
        result['error'] = dict(type=type(failure).__name__, message=str(failure),
                              notes=getattr(failure, '__notes__', []))
    result['finished_utc'] = datetime.now(timezone.utc).isoformat()
    (evidence / 'result.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, sort_keys=True), flush=True)
    if failure is not None:
        raise failure
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
