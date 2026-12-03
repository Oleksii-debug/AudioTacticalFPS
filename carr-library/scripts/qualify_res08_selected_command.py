"""Qualify the exact Studio choice baseline/fix without installing the application."""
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
    'baseline': ('36e79f4dcb85f42d1cb47403865206146844b31b',
                 '37e127ba8684579fb230a89a6648addf70a827f5'),
    'fixed': ('151c05e14ad5a0a75da7a3286c5ba9804e9cb3e1',
              '8c323afbca5249e9065c9db45b605db93c450c3b'),
}
MODULES = (
    'tests/ui/test_res08_selected_command.py',
    'tests/ui/test_res08_studio_deferred_resume.py',
    'tests/ui/test_res08_queue_activation.py',
    'tests/ui/test_audio_playback_controls.py',
    'tests/ui/test_playback_controls.py',
    'tests/ui/test_managed_playback_queue.py',
    'tests/ui/test_operation_progress.py',
    'tests/ui/test_res13_studio_action_locale.py',
    'tests/ui/test_audio_studio.py',
)
BASELINE_NAMES = {
    'test_original_explicit_choice_survives_later_highlight[True-play_selected]',
    'test_original_explicit_choice_survives_later_highlight[True-selected_segment]',
}
VERDICT = re.compile(
    r'(PASS|FAIL): (tests/[^:]+): junit_passed=(\d+), failed=(\d+), '
    r'skipped=(\d+), pytest_exit=(\d+), elapsed_seconds=([0-9.]+)')


def git(project, *arguments):
    return subprocess.check_output(
        ['git', '-C', str(project), *arguments], text=True, encoding='utf-8').strip()


def source_identity(project, phase):
    commit, tree = SOURCES[phase]
    if git(project, 'rev-parse', 'HEAD') != commit:
        raise ValueError('Checkout is not the exact selected immutable source.')
    if git(project, 'rev-parse', 'HEAD^{tree}') != tree:
        raise ValueError('Checkout tree does not match the immutable source.')
    dirty = git(project, 'status', '--porcelain=v1', '--untracked-files=all', '--ignored',
                '--', 'src', 'bootstrap', 'packaging', 'scripts', 'tests', 'pyproject.toml')
    if dirty:
        raise ValueError('Executable source inventory changed: ' + dirty)
    if list(metadata.distributions(name='universal-research-library')):
        raise ValueError('The application must remain uninstalled.')
    return dict(commit=commit, tree=tree, source_tree=git(project, 'rev-parse', 'HEAD:carr-library/src'),
                runner_sha256=sha256((project / 'scripts/ci_check.py').read_bytes()).hexdigest(),
                regression_sha256=sha256((project / MODULES[0]).read_bytes()).hexdigest(),
                clean=True, application_installed=False)


def baseline(ci, project, evidence):
    report = evidence / 'baseline.xml'
    nodes = [str(project / MODULES[0]) + '::' + name for name in sorted(BASELINE_NAMES)]
    environment = dict(os.environ)
    for name in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH', 'CARR_CI_ALLOW_LOOPBACK'):
        environment.pop(name, None)
    environment.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', PYTHONDONTWRITEBYTECODE='1',
                       HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                       HF_HUB_DISABLE_TELEMETRY='1', ORT_DISABLE_TELEMETRY='1',
                       DO_NOT_TRACK='1')
    prelude = ('import sys\nsys.path[:0] = ' + repr([str(project / 'src'), str(project)]) +
               '\nREQUIRE_ALL_COLLECTED = True\n')
    command = [sys.executable, '-I', '-B', '-X', 'utf8', '-c', prelude + ci['PYTEST_CHILD'],
               'offline', 'source', str(project), '-o', 'addopts=', '-o', 'xfail_strict=true',
               '-o', 'faulthandler_timeout=120', '-vv', '--junitxml', str(report),
               '--basetemp', str(evidence / 'baseline-temp'), '--', *nodes]
    (evidence / 'baseline-invocation.json').write_text(
        json.dumps(dict(command=command, cwd=str(project), network='offline',
                        expected_cases=sorted(BASELINE_NAMES)), indent=2) + '\n', encoding='utf-8')
    code = ci['_run_test_process'](command, env=environment, cwd=project, timeout=180)
    cases = list(ET.parse(report).iter('testcase'))
    if code != 1 or len(cases) != 2 or {case.get('name') for case in cases} != BASELINE_NAMES:
        raise ValueError('The baseline did not report exactly the two intended failures.')
    for case in cases:
        failures = case.findall('failure')
        if len(failures) != 1 or case.find('error') is not None or case.find('skipped') is not None:
            raise ValueError('A baseline setup error, skip or unexpected outcome is not reproduction.')
        details = failures[0].get('message', '') + '\n' + (failures[0].text or '')
        if case.get('name').endswith('[True-play_selected]'):
            if 'requested-A.wav' not in details or 'highlighted-B.wav' not in details:
                raise ValueError('The recording failure did not show the original/redirected filenames.')
        elif not re.search(r'assert\s+5600\s*==\s*1600', details):
            raise ValueError('The segment failure did not show the redirected exact PCM frame.')
    return dict(status='REPRODUCED', pytest_exit=code, passed=0, failed=2, skipped=0,
                report_sha256=sha256(report.read_bytes()).hexdigest())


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


def fixed(ci):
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
                   or row['pytest_exit'] or row['passed'] < 1 for row in rows)):
        raise ValueError('Every required complete module must pass with zero failures or skips.')
    print(f'Required suites complete: {len(complete)}; passed={sum(complete)}; failed=0', flush=True)
    return dict(status='PASS', modules=len(rows), passed=sum(row['passed'] for row in rows),
                failed=0, skipped=0, suites=sorted(rows, key=lambda row: row['path']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=tuple(SOURCES), required=True)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    project, evidence = args.project.resolve(strict=True), args.evidence.resolve()
    if evidence == project or evidence.is_relative_to(project):
        raise ValueError('Evidence must be outside the immutable source checkout.')
    evidence.mkdir(parents=True, exist_ok=True)
    result = dict(phase=args.phase, status='FAIL', python=sys.version, executable=sys.executable,
                  started_utc=datetime.now(timezone.utc).isoformat(),
                  scope='source-only; real PCM worker with synthetic output, no hardware acceptance')
    failure = None
    try:
        result['before'] = source_identity(project, args.phase)
        sys.path[:0] = [str(project / 'src'), str(project)]
        for name, expected in (('carr_library', project / 'src/carr_library'),
                               ('bootstrap', project / 'bootstrap')):
            imported = importlib.import_module(name)
            if Path(imported.__file__).resolve(strict=True).parent != expected:
                raise ValueError('A declared package resolved outside the selected source: ' + name)
        ci = runpy.run_path(str(project / 'scripts/ci_check.py'), run_name='res08_strict_source')
        result['qualification'] = baseline(ci, project, evidence) if args.phase == 'baseline' else fixed(ci)
    except BaseException as exc:
        failure = exc
    try:
        result['after'] = source_identity(project, args.phase)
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
