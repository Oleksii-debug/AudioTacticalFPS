"""Run explicitly required pytest suites; missing or skipped tests are not green.

Use only on a trusted synthetic test checkout, never on imported documents.
"""
import argparse
from contextlib import contextmanager
from functools import partial
import hashlib
import importlib
import math
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from threading import Lock
import time
from time import sleep
import types
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SUITE_TIMEOUT_SECONDS = 600
# Explicitly reviewed synthetic TCP fixtures; do not authorize a directory or arbitrary host.
LOOPBACK_SUITES = frozenset((
    'tests/assistant/test_res06_durable_review_handoff.py',
    'tests/assistant/test_res06_local_budget_review_handoff.py',
    'tests/assistant/test_res06_local_wire_budget.py',
    'tests/assistant/test_res06_music_profile_admission.py',
    'tests/assistant/test_res06_proposal_authority.py',
    'tests/assistant/test_res06_real_loopback_review.py',
    'tests/assistant/test_res06_real_studio_production.py',
    'tests/assistant/test_res06_review_voice_loopback.py',
    'tests/assistant/test_res06_script_disk_budget.py',
    'tests/assistant/test_res09_gateway_loopback.py',
    'tests/assistant/test_res09_runtime_probe_wire.py',
    'tests/loopback/test_local_planning.py',
    'tests/loopback/test_translation_local_adapter.py',
    'tests/loopback/test_translation_qwen_adapter.py',
    'tests/loopback/test_translation_schema_convergence.py',
    'tests/packaging/test_local_model_setup.py',
    'tests/packaging/test_local_research_model_setup.py',
    'tests/packaging/test_local_translation_setup.py',
    'tests/security/test_update_https.py',
    'tests/e2e/test_res14_profile_restore.py',
    'tests/loopback/test_res09_context_gateway.py',
    'tests/loopback/test_provider_audio_upload.py',
    'tests/loopback/test_provider_ocr_wire.py',
    'tests/loopback/test_res14_provider_native_lifecycle.py',
    'tests/loopback/test_res09_qwen_saved_writer_history.py',
    'tests/loopback/test_res12_qwen_versioned_backup.py',
    'tests/ui/test_plan7_provider_route.py',
))
# Sampled live-file caps; each suite can retain at most this admitted prefix
# per stream. Overshoot between polls is refused, never accepted as a pass.
PROCESS_LOG_LIMIT_BYTES = 16 * 1024 * 1024
PROCESS_LOG_POLL_SECONDS = .05
_PROCESS_SOURCE = ROOT / 'src/carr_library/audio'
_PROCESS_IMPORT_LOCK = Lock()
_PROCESS_OWNER_MODULE = None


def _process_owner():
    """Reuse the application's exact stdlib-only native-family owner.

    Load it under a private tooling namespace: source helpers must not shadow
    the carr_library package whose installed bytes the child verifies.
    """
    global _PROCESS_OWNER_MODULE
    with _PROCESS_IMPORT_LOCK:
        if _PROCESS_OWNER_MODULE is None:
            directory = _PROCESS_SOURCE.resolve(strict=True)
            namespace = '_carr_required_process_' + hashlib.sha256(
                os.fsencode(directory)).hexdigest()[:20]
            if namespace not in sys.modules:
                package = types.ModuleType(namespace)
                package.__path__ = [str(directory)]
                sys.modules[namespace] = package
            _PROCESS_OWNER_MODULE = importlib.import_module(namespace + '.capture_process')
        return _PROCESS_OWNER_MODULE


@contextmanager
def _process_log_file(prefix):
    stream = tempfile.TemporaryFile(mode='w+b', prefix=prefix)
    primary = None
    try:
        yield stream
    except BaseException as exc:
        primary = exc
        raise
    finally:
        try:
            stream.close()
        except Exception as close_error:
            if primary is None:
                raise
            primary.add_note('Required test log close also failed: ' + type(close_error).__name__)


def _check_process_logs(streams):
    for label, stream in streams:
        if os.fstat(stream.fileno()).st_size > PROCESS_LOG_LIMIT_BYTES:
            raise RuntimeError(f'Required test {label} exceeded its bounded output allowance.')


def _relay_process_log(stream, descriptor):
    # Read only after the owned family is quiet. Child handles share the
    # regular-file offset, so reading a live spool would disturb its writes.
    stream.seek(0)
    remaining = PROCESS_LOG_LIMIT_BYTES
    while remaining:
        block = stream.read(min(64 * 1024, remaining))
        if not block:
            return
        remaining -= len(block)
        view = memoryview(block)
        while view:
            written = os.write(descriptor, view)
            if written <= 0:
                raise OSError('Required test output relay made no progress.')
            view = view[written:]


def _run_test_process(command, *, env, cwd=None, timeout=None) -> int:
    directory = ROOT if cwd is None else cwd
    wait_seconds = SUITE_TIMEOUT_SECONDS if timeout is None else timeout
    if (type(wait_seconds) not in (int, float) or
            not math.isfinite(wait_seconds) or wait_seconds <= 0):
        raise ValueError('Required test process timeout must be positive and finite.')
    owner = _process_owner()
    # GitHub/pwsh Tee standard handles can be pipes. The shared Windows owner
    # deliberately admits only explicit regular output files. Private spools
    # remain open through family cleanup; no ambient parent handle is inherited.
    with (_process_log_file('carr-ci-stdout-') as output,
          _process_log_file('carr-ci-stderr-') as errors):
        streams = (('stdout', output), ('stderr', errors))
        process, failure, returncode = None, None, None
        try:
            process = owner.start_owned_process(command, cwd=directory, env=env,
                                                stdout=output, stderr=errors)
            deadline = time.monotonic() + wait_seconds
            while True:
                _check_process_logs(streams)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(command, wait_seconds)
                try:
                    returncode = process.wait(timeout=min(PROCESS_LOG_POLL_SECONDS, remaining))
                except subprocess.TimeoutExpired:
                    continue
                _check_process_logs(streams)
                break
        except BaseException as exc:
            failure = exc
        finally:
            if process is not None:
                # Includes an exited pytest leader with surviving descendants.
                # The shared helper defers interruption and retains cleanup
                # until quiescence before either stream can close or be read.
                try:
                    owner.stop_owned_process(process)
                except BaseException as cleanup_error:
                    if failure is None:
                        raise
                    # A new control signal still interrupts ordinary failures.
                    # Otherwise preserve the first failure and never relay an
                    # output spool after unsuccessful family settlement.
                    if isinstance(failure, Exception) and not isinstance(cleanup_error, Exception):
                        cleanup_error.add_note('Required test process failed before cleanup: ' + type(failure).__name__)
                        raise
                    failure.add_note('Required test family cleanup also failed: ' + type(cleanup_error).__name__)
                    raise failure from None
        if failure is None:
            try:
                _check_process_logs(streams)
            except Exception as exc:
                failure = exc
        if failure is not None and not isinstance(failure, Exception):
            raise failure
        try:
            _relay_process_log(output, 1)
            _relay_process_log(errors, 2)
        except Exception as relay_error:
            if failure is None:
                raise
            failure.add_note('Required test output relay also failed: ' + type(relay_error).__name__)
        if failure is not None:
            raise failure
        return returncode


def _cleanup_report_directory(directory) -> None:
    for attempt in range(5):
        try:
            directory.cleanup()
            return
        except PermissionError:
            if attempt == 4:
                raise
            sleep(.05)


@contextmanager
def _report_directory(suite):
    directory = tempfile.TemporaryDirectory(prefix='carr-ci-')
    original_error = None
    try:
        yield directory.name
    except BaseException as exc:
        original_error = exc
        raise
    finally:
        try:
            _cleanup_report_directory(directory)
        except OSError as exc:
            if original_error is None:
                raise
            print(f'FAIL: {suite}: temporary report cleanup failed after '
                  f'{type(original_error).__name__}: {type(exc).__name__}: {exc}; '
                  f'directory={directory.name}', flush=True)

# JUnit alone cannot distinguish a non-strict XPASS from a genuine pass.
# Use pytest's own report classification in the isolated subprocess.
NETWORK_POLICY = """
import sys
import socket

network_mode = sys.argv.pop(1)
if network_mode not in ('offline', 'numeric-loopback'):
    raise SystemExit('Invalid required-test network policy')

def offline_network(*args, **kwargs):
    raise OSError('Network access is disabled during offline verification')

def local_address(address):
    return (isinstance(address, tuple) and len(address) in (2, 4)
            and address[0] in ('127.0.0.1', '::1')
            and type(address[1]) is int and 0 <= address[1] <= 65535)

def checked_network(event, args):
    if event == 'socket.getaddrinfo':
        if network_mode != 'numeric-loopback' or args[0] not in ('127.0.0.1', '::1'):
            offline_network()
    elif event in ('socket.connect', 'socket.bind', 'socket.sendto', 'socket.sendmsg'):
        if (network_mode != 'numeric-loopback' or not local_address(args[1])
                or args[0].family not in (socket.AF_INET, socket.AF_INET6)
                or args[0].type != socket.SOCK_STREAM):
            offline_network()
    elif event in ('socket.gethostbyname', 'socket.gethostbyaddr', 'socket.getnameinfo'):
        offline_network()

sys.addaudithook(checked_network)
if network_mode == 'offline':
    socket.socket.connect = offline_network
    socket.socket.connect_ex = offline_network
    socket.create_connection = offline_network
    socket.getaddrinfo = offline_network

"""

INSTALLED_IDENTITY = r'''
def verify_packaged_python(source_checkout, selected_packages):
    """Compare every declared/shipped Python file, excluding unshipped probes."""
    import hashlib
    import tomllib
    from pathlib import Path
    source_checkout = Path(source_checkout).resolve(strict=True)
    configuration = tomllib.loads((source_checkout / 'pyproject.toml').read_text(encoding='utf-8'))
    declared = configuration['tool']['setuptools']['packages']
    if (type(declared) is not list or not declared
            or any(type(name) is not str or not all(part.isidentifier() for part in name.split('.'))
                   for name in declared)):
        raise SystemExit('Installed acceptance requires the explicit package inventory')
    if set(selected_packages) != {'carr_library', 'bootstrap'}:
        raise SystemExit('Installed acceptance requires both application package roots')
    total = 0
    for name, relative in (('carr_library', 'src/carr_library'), ('bootstrap', 'bootstrap')):
        source = source_checkout / relative
        selected = Path(selected_packages[name]).resolve(strict=True)
        if not source.is_dir() or selected == source.resolve():
            raise SystemExit('Installed acceptance refused a missing source or source-shadowed package: ' + name)
        expected = {}
        for package in declared:
            if package != name and not package.startswith(name + '.'):
                continue
            directory = source.joinpath(*package.split('.')[1:])
            if not directory.is_dir():
                raise SystemExit('Declared source package is missing: ' + package)
            for original in directory.glob('*.py'):
                expected[original.relative_to(source).as_posix()] = original
        actual = {path.relative_to(selected).as_posix(): path for path in selected.rglob('*.py')}
        if not expected or set(expected) != set(actual):
            missing = sorted(set(expected) - set(actual))
            extra = sorted(set(actual) - set(expected))
            raise SystemExit('Installed Python inventory differs for ' + name +
                             ': missing=' + repr(missing) + '; unexpected=' + repr(extra))
        for relative_path, original in expected.items():
            if (hashlib.sha256(original.read_bytes()).digest() !=
                    hashlib.sha256(actual[relative_path].read_bytes()).digest()):
                raise SystemExit('Installed package differs from the tested source: ' + relative_path)
        total += len(expected)
    return total
'''

PYTEST_CHILD = NETWORK_POLICY + INSTALLED_IDENTITY + r"""
execution_mode, source_checkout = sys.argv.pop(1), sys.argv.pop(1)
if execution_mode not in ('source', 'installed'):
    raise SystemExit('Invalid required-test package origin')
if execution_mode == 'installed':
    import importlib
    from pathlib import Path
    selected = {}
    for name in ('carr_library', 'bootstrap'):
        package = importlib.import_module(name)
        selected[name] = Path(package.__file__).resolve(strict=True).parent
    checked = verify_packaged_python(source_checkout, selected)
    print('PASS: isolated installed package bytes match this exact source checkout; '
          + str(checked) + ' declared Python files', flush=True)
    if globals().get('INSTALLED_SPAWN_MAIN'):
        # A -c main has no file for multiprocessing.spawn to import. Give it
        # a private guard that binds only the verified production roots before
        # unpickling test targets, then restores the source test path order.
        # Moving whole site directories ahead of tests would shadow helpers
        # when a dependency also ships a regular package named tests.
        guard = (
            'import importlib\nfrom pathlib import Path\nimport sys\n'
            + 'packages = ' + repr({name: str(path) for name, path in selected.items()}) + '\n'
            + 'saved_path = sys.path[:]\n'
            + 'try:\n'
            + '    sys.path[:0] = list(dict.fromkeys(str(Path(path).parent) for path in packages.values()))\n'
            + '    for name, directory in packages.items():\n'
            + '        package = importlib.import_module(name)\n'
            + '        if (Path(package.__file__).resolve(strict=True).parent != Path(directory)\n'
            + '                or [Path(path).resolve(strict=True) for path in package.__path__] != [Path(directory)]):\n'
            + '            raise SystemExit("Spawned installed package origin differs: " + name)\n'
            + 'finally:\n'
            + '    sys.path[:] = saved_path\n'
        )
        Path(INSTALLED_SPAWN_MAIN).write_text(guard, encoding='utf-8')
        sys.modules['__main__'].__file__ = INSTALLED_SPAWN_MAIN

try:
    import onnxruntime
except ImportError:
    pass
else:
    onnxruntime.disable_telemetry_events()

import pytest
from collections import Counter

class RejectExpectedFailures:
    seen = False

    def __init__(self):
        self.selected = Counter()
        self.completed = Counter()

    def pytest_configure(self, config):
        if config.getoption('runxfail'):
            self.seen = True
            print('FAIL: --runxfail disables required XFAIL/XPASS detection', flush=True)

    @pytest.hookimpl(trylast=True)
    def pytest_collection_finish(self, session):
        self.pytest_configure(session.config)
        self.selected = Counter(item.nodeid for item in session.items)
        if any(count != 1 for count in self.selected.values()):
            self.seen = True
            print('FAIL: duplicate selected pytest node ID', flush=True)

    def pytest_runtest_logreport(self, report):
        # Subtest reports are not independent lifecycle phases.
        if report.passed and type(report) is pytest.TestReport:
            self.completed[(report.nodeid, report.when)] += 1
        if hasattr(report, 'wasxfail') or report.failed or report.skipped:
            self.seen = True

    def pytest_collectreport(self, report):
        if report.failed or report.skipped:
            self.seen = True

    def pytest_keyboard_interrupt(self, excinfo):
        self.seen = True
        print('FAIL: interrupted pytest session', flush=True)

    def pytest_internalerror(self, excrepr, excinfo):
        self.seen = True
        print('FAIL: internal pytest error', flush=True)

    def pytest_deselected(self, items):
        if items and globals().get('REQUIRE_ALL_COLLECTED', False):
            self.seen = True

policy = RejectExpectedFailures()
status = pytest.main(sys.argv[1:], plugins=[policy])
expected = Counter((nodeid, phase) for nodeid in policy.selected.elements()
                   for phase in ('setup', 'call', 'teardown'))
if status == pytest.ExitCode.OK and (not expected or expected != policy.completed):
    print('FAIL: missing required test execution', flush=True)
    status = pytest.ExitCode.TESTS_FAILED
if policy.seen:
    print('FAIL: pytest reported XFAIL or XPASS, or unexpected deselection, or failed/skipped phase or collection', flush=True)
    if status == pytest.ExitCode.OK:
        status = pytest.ExitCode.TESTS_FAILED
raise SystemExit(status)
"""


def run_suite(suite: str, *, allow_loopback=False, installed=False) -> bool:
    relative, separator, function = suite.partition('::')
    if separator and re.fullmatch(r'test_[A-Za-z_][A-Za-z0-9_]*', function) is None:
        print(f'FAIL: invalid required test-function selector: {suite}', flush=True)
        return False
    path = (ROOT / relative).resolve()
    if not path.is_relative_to(ROOT) or not path.exists():
        print(f'FAIL: missing or out-of-tree required suite: {suite}', flush=True)
        return False
    if separator and (path.suffix != '.py' or not path.is_file()):
        print(f'FAIL: a test-function selector requires an ordinary Python file: {suite}', flush=True)
        return False
    # Pytest expands all parameters of this explicitly selected function.
    # Full modules, the strict child policy and the exact loopback allowlist
    # retain their existing behavior and network admission.
    target = str(path) + (separator + function if separator else '')
    if allow_loopback and suite not in LOOPBACK_SUITES:
        print('FAIL: numeric loopback is limited to explicit synthetic local HTTP fixtures.', flush=True)
        return False
    env = dict(os.environ)
    for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH', 'CARR_CI_ALLOW_LOOPBACK'):
        env.pop(key, None)
    env['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
    if not installed:
        # Both declared source package roots must also be visible to child
        # scripts launched outside the checkout (for example recovery probes).
        # Installed acceptance remains isolated and never uses these paths.
        env['PYTHONPATH'] = os.pathsep.join((str(ROOT / 'src'), str(ROOT)))
    # Native ONNX initialization can precede Python socket mocks or API opt-outs.
    # Apply the documented opt-out before starting any test interpreter.
    env.update(ORT_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_TELEMETRY='1',
               HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
    env['HF_HUB_OFFLINE'] = '1'
    env['HF_HUB_DISABLE_TELEMETRY'] = '1'
    env['DO_NOT_TRACK'] = '1'
    print(f'RUN: required suite: {suite}', flush=True)
    started = time.monotonic()
    returncode = None
    try:
        with _report_directory(suite) as tmp:
            report = Path(tmp) / 'junit.xml'
            diagnostic_seconds = 120
            if (sys.platform == 'win32'
                    and sys.implementation.name == 'cpython'
                    and sys.version_info[:3] == (3, 11, 9)
                    and path == ROOT / 'tests/storage/test_streamed_source_backup.py'):
                # The 8178 run crashed while this optional watchdog dumped a
                # changing frame. Keep fatal handlers and the separate owned
                # 600-second process deadline; change no case or verdict gate.
                diagnostic_seconds = 0
            child_code = 'REQUIRE_ALL_COLLECTED = True\n' + PYTEST_CHILD
            if installed:
                # The owned report directory outlives every test descendant.
                child_code = ('INSTALLED_SPAWN_MAIN = ' + repr(str(Path(tmp) / 'installed-spawn.py'))
                              + '\n' + child_code)
            returncode = _run_test_process([
                sys.executable, *(['-I', '-B'] if installed else []), '-c', child_code,
                'numeric-loopback' if allow_loopback else 'offline',
                'installed' if installed else 'source', str(ROOT),
                *(['-o', 'pythonpath=.', '--import-mode=importlib'] if installed else []),
                '-o', 'addopts=',
                '-o', f'cache_dir={Path(tmp) / "pytest-cache"}',
                '-o', 'xfail_strict=true', '-o', f'faulthandler_timeout={diagnostic_seconds}', '-vv', '--durations=5', '--junitxml', str(report),
                '--basetemp', str(Path(tmp) / 'pytest'),
                '--', target,
            ], env=env)
            receipt = ET.parse(report).getroot()
            suites = [receipt] if receipt.tag == 'testsuite' else list(receipt) if receipt.tag == 'testsuites' else []
            if not suites or any(s.tag != 'testsuite' for s in suites):
                raise ValueError('Missing or unexpected JUnit suites')
            cases = []
            identities = set()
            summary_clean = True
            for receipt_suite in suites:
                suite_cases = receipt_suite.findall('testcase')
                # Pytest 9 counts successful subtests in tests, but does not
                # emit a separate testcase for each successful subtest.
                if not suite_cases or int(receipt_suite.attrib['tests']) < len(suite_cases):
                    raise ValueError('Missing or inconsistent JUnit cases')
                if (len(list(receipt_suite.iter('testcase'))) != len(suite_cases)
                        or len(list(receipt_suite.iter('testsuite'))) != 1):
                    raise ValueError('Unexpected nested JUnit case or suite')
                counters = [int(receipt_suite.attrib[k]) for k in ('errors', 'failures', 'skipped')]
                if any(count < 0 for count in counters):
                    raise ValueError('Negative JUnit outcome counter')
                summary_clean = summary_clean and not any(counters) and not any(
                    node.tag in ('error', 'failure', 'skipped') for node in receipt_suite.iter())
                for case in suite_cases:
                    name = case.get('name')
                    if not name or not name.strip():
                        raise ValueError('Missing JUnit case name')
                    identity = (case.get('classname', ''), name)
                    if identity in identities:
                        raise ValueError('Duplicate JUnit case identity')
                    identities.add(identity)
                cases.extend(suite_cases)
            failed = sum(any(c.find(tag) is not None for tag in ('failure', 'error')) for c in cases)
            skipped = sum(c.find('skipped') is not None for c in cases)
            passed = len(cases) - failed - skipped
            ok = returncode == 0 and summary_clean and passed > 0 and failed == skipped == 0
        # Report PASS only after native-family and temporary-data cleanup.
        print(f'{"PASS" if ok else "FAIL"}: {suite}: junit_passed={passed}, failed={failed}, '
              f'skipped={skipped}, pytest_exit={returncode}, elapsed_seconds={time.monotonic() - started:.2f}', flush=True)
        return ok
    except (OSError, RuntimeError, ImportError, subprocess.TimeoutExpired, ET.ParseError, KeyError, ValueError) as exc:
        print(f'FAIL: {suite}: required suite did not complete cleanly: '
              f'{type(exc).__name__}: {exc}; pytest_exit={returncode}, '
              f'elapsed_seconds={time.monotonic() - started:.2f}', flush=True)
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs', type=int, choices=range(1, 5), default=1,
                        help='Run up to four isolated required suites concurrently; default: one')
    parser.add_argument('--exclusive-suite', action='append', default=[], metavar='SUITE',
                        help='Run an already required suite alone before the parallel group')
    parser.add_argument('--allow-loopback', action='store_true',
                        help='Only explicitly allowlisted synthetic fixtures may use numeric loopback TCP')
    parser.add_argument('--installed', action='store_true',
                        help='Use isolated installed packages and verify their Python bytes against this checkout')
    parser.add_argument('suites', nargs='+', help='Explicit required paths, optionally file.py::test_function, relative to carr-library')
    args = parser.parse_args()
    # Reject repeated suite identities before launching any child. Otherwise
    # aliases or accidental repeated workflow selectors inflate the receipt count.
    selected_paths = {}
    for suite in args.suites:
        relative, separator, function = suite.partition('::')
        try:
            path = (ROOT / relative).resolve()
        except (OSError, RuntimeError) as exc:
            parser.error(f'Cannot resolve required suite {suite!r}: {exc}')
        identity = (path, function if separator else None)
        if identity in selected_paths:
            parser.error(f'Duplicate required suite: {suite!r} aliases {selected_paths[identity]!r}')
        for (selected, selected_function), label in selected_paths.items():
            # Different explicitly selected functions in one file are disjoint;
            # selecting the whole file as well would repeat their test cases.
            if ((path == selected and (not separator or selected_function is None))
                    or path in selected.parents or selected in path.parents):
                parser.error(f'Overlapping required suites: {suite!r} and {label!r}')
        selected_paths[identity] = suite
    exclusive = set(args.exclusive_suite)
    if len(exclusive) != len(args.exclusive_suite) or not exclusive.issubset(args.suites):
        parser.error('Each exclusive suite must identify a distinct exact required selector')
    runner = partial(run_suite, allow_loopback=args.allow_loopback, installed=args.installed)
    # Keep the existing per-suite deadline and strict receipt; only remove
    # contention with sibling suites during the explicitly selected heavy work.
    results = [runner(suite) for suite in args.suites if suite in exclusive]
    remaining = [suite for suite in args.suites if suite not in exclusive]
    if args.jobs == 1:
        results.extend(runner(suite) for suite in remaining)
    elif remaining:
        # Every suite retains its own interpreter, offline policy, deadline and
        # JUnit verdict. Consume every future: one failing suite cannot hide
        # another missing, skipped or unfinished required suite.
        with ThreadPoolExecutor(max_workers=args.jobs, thread_name_prefix='required-suite') as executor:
            results.extend(executor.map(runner, remaining))
    print(f'Required suites complete: {len(results)}; passed={sum(results)}; '
          f'failed={len(results) - sum(results)}', flush=True)
    return 0 if all(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
