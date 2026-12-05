"""Qualify Argos evidence with explicit source or installed package selection.

The common strict runner still rejects all skips. Only this suite has
a documented Windows filesystem matrix; retain every collected case in XML.
"""
import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import sys
import xml.etree.ElementTree as ET

# An isolated parent does not add this script's directory to sys.path.
# Load only the exact sibling tooling module, without exposing application source.
_ci_spec = importlib.util.spec_from_file_location(
    '_carr_res09_ci_check', Path(__file__).resolve().with_name('ci_check.py'))
if _ci_spec is None or _ci_spec.loader is None:
    raise ImportError('The exact sibling ci_check helper is unavailable.')
ci_check = importlib.util.module_from_spec(_ci_spec)
sys.modules[_ci_spec.name] = ci_check
_ci_spec.loader.exec_module(ci_check)

SUITE = 'tests/assistant/test_res09_argos_installed_evidence.py'
MODULE = 'test_res09_argos_installed_evidence'
EXPECTED_CASES = 468


def windows_exclusions():
    allowed = {}
    for direction in ('en-uk', 'uk-en'):
        for name, reason in (
                ('README.MD', 'Filesystem aliases this name.'),
                ('model/CON.txt', 'Filesystem aliases this name.'),
                (r'model/LPT\xb9', 'Filesystem rejects this name.')):
            allowed[f'test_extra_file[{name}-{direction}]'] = reason
        allowed[f'test_fifo[{direction}]'] = 'FIFO not available on this platform.'
        allowed[f'test_directory_case_alias[{direction}]'] = 'Case-insensitive filesystem.'
        allowed[f'test_invalid_unicode_directory[{direction}]'] = 'POSIX byte-name test.'
    for pinned in ('False', 'True'):
        for stage in ('first_archive', 'second_archive', 'first_tree', 'second_tree'):
            for which in (0, 1):
                for mutation, reason in (
                        ('fifo', 'FIFO not available on this platform.'),
                        ('chmod', 'Filesystem does not expose the requested mode change.')):
                    name = f'test_archive_changes_before_combined_report[{pinned}-{mutation}-{stage}-{which}]'
                    allowed[name] = reason
    return allowed


def verify_cases(cases, *, windows):
    allowed = windows_exclusions() if windows else {}
    names, exclusions = set(), {}
    passed = 0
    for case in cases:
        name = case.get('name', '').replace('LPT¹', r'LPT\xb9')
        owner = case.get('classname', '').rsplit('.', 1)[-1]
        if owner != MODULE or not name or name in names:
            raise ValueError('Unexpected or duplicate installed-evidence case: ' + name)
        names.add(name)
        if case.find('failure') is not None or case.find('error') is not None:
            raise ValueError('Failed installed-evidence case: ' + name)
        skip = case.find('skipped')
        if skip is None:
            passed += 1
        else:
            reason = skip.get('message')
            if skip.get('type') != 'pytest.skip' or name not in allowed or reason != allowed[name]:
                raise ValueError('Unexpected installed-evidence exclusion: ' + name + ': ' + str(reason))
            exclusions[name] = reason
    if len(names) != EXPECTED_CASES or not allowed.keys() <= names or not passed:
        raise ValueError('Incomplete installed-evidence inventory.')
    return passed, exclusions


def scoped_pytest_child(*, windows):
    """Keep the shared strict policy, with call-only native exclusions.

    The parent still checks the exact suite, case inventory and skip reasons.
    Setup/teardown skips, XFAIL/XPASS, failures and deselection remain fatal.
    """
    marker = 'policy = RejectExpectedFailures()'
    if ci_check.PYTEST_CHILD.count(marker) != 1:
        raise ValueError('Shared strict pytest child changed; review scoped adaptation.')
    replacement = '''class ScopedNativeExclusions(RejectExpectedFailures):
    def pytest_runtest_logreport(self, report):
        if (ALLOW_NATIVE_CALL_EXCLUSIONS and type(report) is pytest.TestReport
                and report.when == 'call' and report.skipped
                and not hasattr(report, 'wasxfail')):
            self.completed[(report.nodeid, report.when)] += 1
            return
        super().pytest_runtest_logreport(report)

policy = ScopedNativeExclusions()'''
    return ('REQUIRE_ALL_COLLECTED = True\n'
            + f'ALLOW_NATIVE_CALL_EXCLUSIONS = {bool(windows)!r}\n'
            + ci_check.PYTEST_CHILD.replace(marker, replacement, 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--installed', action='store_true',
                        help='Use isolated installed packages and verify their Python bytes against this checkout.')
    args = parser.parse_args()
    mode = 'installed' if args.installed else 'source'
    env = dict(os.environ)
    for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH', 'CARR_CI_ALLOW_LOOPBACK'):
        env.pop(key, None)
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',
               ORT_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_TELEMETRY='1',
               HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
    if not args.installed:
        env['PYTHONPATH'] = os.pathsep.join((str(ci_check.ROOT / 'src'), str(ci_check.ROOT)))
    report = args.report.resolve()
    try:
        # Never leave a stale prior success report at the selected CI destination.
        report.unlink(missing_ok=True)
        with ci_check._report_directory(SUITE) as directory:
            tmp = Path(directory)
            xml = tmp / 'junit.xml'
            child_code = scoped_pytest_child(windows=os.name == 'nt')
            if args.installed:
                # Keep the shared installed-spawn guard alive through family cleanup.
                child_code = ('INSTALLED_SPAWN_MAIN = ' + repr(str(tmp / 'installed-spawn.py'))
                              + '\n' + child_code)
            status = ci_check._run_test_process([
                sys.executable, *(['-I', '-B'] if args.installed else []), '-c', child_code,
                'offline', mode, str(ci_check.ROOT),
                *(['-o', 'pythonpath=.', '--import-mode=importlib'] if args.installed else []),
                '-o', 'addopts=', '-o', 'xfail_strict=true',
                '-vv', '-rs', '--junitxml', str(xml), '--basetemp', str(tmp / 'pytest'),
                '--', str(ci_check.ROOT / SUITE),
            ], env=env)
            if xml.is_file():
                shutil.copyfile(xml, report)
            if status != 0:
                raise ValueError(f'pytest exit {status}')
            passed, exclusions = verify_cases(
                list(ET.parse(xml).iter('testcase')), windows=os.name == 'nt')
        for name, reason in sorted(exclusions.items()):
            print(f'PLATFORM_EXCLUDED: {name}: {reason}')
        print(f'PASS scoped {mode} Argos evidence: {passed} passed; '
              f'{len(exclusions)} platform exclusions; {EXPECTED_CASES} collected.')
        return 0
    except (OSError, ValueError, RuntimeError, ET.ParseError) as exc:
        print(f'FAIL {mode} Argos evidence: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
