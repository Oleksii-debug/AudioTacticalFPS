"""Run explicitly required pytest suites; missing or skipped tests are not green.

Use only on a trusted synthetic test checkout, never on imported documents.
"""
import argparse
from contextlib import contextmanager
from functools import lru_cache, partial
from hashlib import sha256
import importlib.util
import math
from types import ModuleType, SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
from time import monotonic, sleep
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
WINDOWS_OWNER = ROOT / 'src' / 'carr_library' / 'audio' / 'windows_process.py'
SUITE_TIMEOUT_SECONDS = 600
PROCESS_LOG_LIMIT_BYTES = 16 * 1024 * 1024
PROCESS_LOG_POLL_SECONDS = .05

# Exact measured suites retain every case and the existing per-case
# watchdog. Word r5 reached 10 cases at 600 s; the 7959 duration run made
# continuous progress through 34/51 cases at 600 s, including all 10 codecs.
# The 656-case assistant selector passed in 539.06 s on f77; 014 reached
# 613 case starts at its 600 s limit, with 43 cases still unstarted.
# All other required suites keep the existing ten-minute process deadline.
SUITE_SECONDS = {'tests/assistant': 900,
                 'tests/citations/test_word_com.py': 1800,
                 'tests/audio/test_book_duration.py': 1200}


# JUnit alone cannot distinguish a non-strict XPASS from a genuine pass.
# Use pytest's own report classification in the isolated subprocess.
NETWORK_POLICY = """
import sys
import socket

# Existing installed replays consume PYTEST_CHILD directly, with pytest options
# first. Such callers stay offline; only an explicit recognized prefix changes
# this policy. run_suite admits numeric loopback only for its exact fixtures below.
network_mode = 'offline'
if len(sys.argv) > 1 and sys.argv[1] in ('offline', 'numeric-loopback'):
    network_mode = sys.argv.pop(1)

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

PYTEST_CHILD = NETWORK_POLICY + INSTALLED_IDENTITY + """
# Direct historical callers start with pytest options and stay source/offline.
# An installed replay must select its exact checkout explicitly.
execution_mode = 'source'
if len(sys.argv) > 2 and sys.argv[1] in ('source', 'installed'):
    execution_mode, source_checkout = sys.argv.pop(1), sys.argv.pop(1)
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

import importlib.util
import sys
import socket

# The child may run under -I from an installed-test staging directory.
# Load only this runner's exact helper; never add a checkout to import paths.
_watchdog_spec = importlib.util.spec_from_file_location(
    '_carr_ci_watchdog', __CARR_CI_WATCHDOG_PATH__)
_watchdog = importlib.util.module_from_spec(_watchdog_spec)
sys.modules[_watchdog_spec.name] = _watchdog
_watchdog_spec.loader.exec_module(_watchdog)
CaseWatchdog = _watchdog.CaseWatchdog
without_scheduled_faulthandler = _watchdog.without_scheduled_faulthandler

try:
    import onnxruntime
except ImportError:
    pass
else:
    onnxruntime.disable_telemetry_events()

import pytest

class RejectExpectedFailures:
    seen = False

    def __init__(self):
        self.watchdog = CaseWatchdog()
        self.case_token = None

    def pytest_sessionstart(self, session):
        self.reporter = session.config.pluginmanager.get_plugin('terminalreporter')

    def pytest_runtest_logstart(self, nodeid, location):
        # Windows can reject huge parameter IDs in environment variables;
        # diagnostics also need a bounded label when a native call stalls.
        self.reporter.write_line('CASE_START ' + nodeid.partition('[')[0][:240])
        self.case_token = self.watchdog.start(nodeid)

    def pytest_runtest_logfinish(self, nodeid, location):
        self.watchdog.finish(self.case_token)
        self.case_token = None

    def pytest_sessionfinish(self, session, exitstatus):
        self.watchdog.close()

    def pytest_runtest_logreport(self, report):
        if hasattr(report, 'wasxfail'):
            self.seen = True

policy = RejectExpectedFailures()
try:
    status = pytest.main(without_scheduled_faulthandler(sys.argv[1:]), plugins=[policy])
finally:
    policy.watchdog.close()
if policy.seen:
    print('FAIL: pytest reported XFAIL or XPASS', flush=True)
    if status == pytest.ExitCode.OK:
        status = pytest.ExitCode.TESTS_FAILED
raise SystemExit(status)
""".replace("__CARR_CI_WATCHDOG_PATH__", repr(str(Path(__file__).resolve().with_name("ci_watchdog.py"))))



class _SuiteCleanupPending(RuntimeError):
    """The actual process owner and its private reports must remain retained."""
    def __init__(self, process, error):
        super().__init__('Required-suite process cleanup is unconfirmed: '
                         + type(error).__name__ + ': ' + str(error)[:1000])
        self.process = process


_PENDING_SUITES = []
_PENDING_PROCESS_LOGS = []


@lru_cache(maxsize=1)
def _windows_launcher():
    # Bind the existing launcher and its cleanup helper to one selected
    # source directory, without importing the application package.
    # No PATH lookup, taskkill ancestry scan or second native process family.
    owner = WINDOWS_OWNER.resolve(strict=True)
    directory = owner.parent
    identity = sha256(str(directory).encode('utf-8')).hexdigest()[:24]
    name = '_carr_ci_windows_' + identity
    package = ModuleType(name)
    package.__package__ = name
    package.__path__ = [str(directory)]
    package.__spec__ = importlib.util.spec_from_loader(name, loader=None, is_package=True)
    package = sys.modules.setdefault(name, package)
    if getattr(package, '__path__', None) != [str(directory)]:
        raise OSError('The current owned Windows helper package has another source.')
    module = importlib.import_module(name + '.windows_process')
    if Path(module.__file__).resolve(strict=True) != owner:
        raise OSError('The current owned Windows process helper has another source.')
    cleanup = importlib.import_module(name + '.cleanup')
    if Path(cleanup.__file__).resolve(strict=True) != directory / 'cleanup.py':
        raise OSError('The current owned Windows cleanup helper has another source.')
    return module.WindowsJobProcess


def _start_test_process(command, *, env, cwd=None, stdout=None, stderr=None):
    options = dict(cwd=ROOT if cwd is None else cwd, env=env,
                   stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, shell=False)
    if os.name == 'nt':
        return _windows_launcher()(command, **options)
    return subprocess.Popen(command, start_new_session=True, **options)


def _posix_group_quiescent(group):
    """Confirm no live member remains; Linux zombies cannot retain writers.

    A container's PID 1 may leave an orphan zombie unreaped indefinitely. It
    owns no descriptors and cannot execute. Only an actual bounded /proc scan
    of this exact killed group can distinguish that from a live descendant.
    Other POSIX platforms keep the stronger group-disappearance check.
    """
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return True
    if not sys.platform.startswith('linux'):
        return False
    seen = False
    try:
        with os.scandir('/proc') as entries:
            for count, entry in enumerate(entries, 1):
                if count > 100000:
                    return False
                if not entry.name.isdecimal():
                    continue
                try:
                    if os.getpgid(int(entry.name)) != group:
                        continue
                    with open('/proc/' + entry.name + '/stat', 'rb') as stream:
                        raw = stream.read(4097)
                    if len(raw) > 4096:
                        return False
                    fields = raw.rsplit(b')', 1)[1].split()
                    if len(fields) < 3 or int(fields[2]) != group:
                        return False
                    seen = True
                    if fields[0] not in (b'Z', b'X'):
                        return False
                except ProcessLookupError:
                    continue
                except FileNotFoundError:
                    continue
    except (OSError, IndexError, ValueError):
        return False
    if seen:
        return True
    # No visible member is not proof under hidepid or a changing process table.
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return True
    return False


def _settle_test_process(process):
    """Keep the current Windows job until its entire owned family is empty."""
    if os.name != 'nt':
        # The existing process-family contract uses a private POSIX session.
        # Its descendants can outlive a successfully exited pytest leader.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=10)
        deadline = monotonic() + 2
        while not _posix_group_quiescent(process.pid):
            if monotonic() >= deadline:
                raise TimeoutError('The required-suite process group did not become quiescent.')
            sleep(.02)
        return
    job = getattr(process, '_carr_job', None)
    if job is None or job.handle is None:
        raise OSError('The required suite has no retained Windows job owner.')
    launcher = _windows_launcher()
    api = sys.modules.get(launcher.__module__)
    if api is None or getattr(api, 'WindowsJobProcess', None) is not launcher:
        raise OSError('The required suite lost its exact private Windows process owner.')
    # Reuse the already-loaded owner's retained member-handle barrier. Two
    # attempts share the original ten-second CI envelope; the owner admits at
    # most five seconds per attempt and retains every uncertain native handle.
    deadline = monotonic() + 10
    for attempt in range(2):
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError('The required-suite Windows job did not become quiescent.')
        try:
            if api.settle_job(process, timeout=min(5, remaining)) is not True:
                raise OSError('The required-suite Windows owner did not confirm cleanup.')
            return
        except subprocess.TimeoutExpired:
            if attempt or monotonic() >= deadline:
                raise


@lru_cache(maxsize=1)
def _process_owner():
    """Adapter to this runner's existing pinned owner; no package import."""
    def started(command, *, env, cwd=None, stdout=None, stderr=None):
        return _start_test_process(command, env=env, cwd=cwd, stdout=stdout, stderr=stderr)
    def stopped(process):
        if getattr(process, '_carr_family_quiescent', False):
            return True
        _settle_test_process(process)
        process._carr_family_quiescent = True
        return True
    return SimpleNamespace(start_owned_process=started, stop_owned_process=stopped,
                           _posix_group_quiescent=_posix_group_quiescent)


@contextmanager
def _process_log_file(prefix):
    stream = tempfile.TemporaryFile(mode='w+b', prefix=prefix)
    primary, retained = None, False
    try:
        yield stream
    except BaseException as exc:
        primary = exc
        if isinstance(exc, _SuiteCleanupPending):
            # Keep the exact stream alive with its unconfirmed owner. Neither
            # destructors nor context unwinding may close child-owned handles.
            _PENDING_PROCESS_LOGS.append((exc.process, stream))
            retained = True
        raise
    finally:
        if not retained:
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
            deadline = monotonic() + wait_seconds
            while True:
                _check_process_logs(streams)
                remaining = deadline - monotonic()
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
                except BaseException as error:
                    if failure is not None:
                        print('FAIL: required-suite process cleanup after '
                              + type(failure).__name__ + ': ' + type(error).__name__
                              + ': ' + str(error)[:1000], flush=True)
                    raise _SuiteCleanupPending(process, error) from failure or error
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


def _cleanup_report_directory(directory):
    # Retry only transient Windows sharing/permission failures, for 0.2 s.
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
    original = None
    try:
        yield directory.name
    except BaseException as error:
        original = error
        raise
    finally:
        if isinstance(original, _SuiteCleanupPending):
            # Do not delete paths while their native owner may still use them.
            # Retain both objects and disable automatic destructive cleanup;
            # this failed run never emits PASS. OS job ownership also survives
            # until interpreter exit if explicit settlement could not finish.
            directory._finalizer.detach()
            _PENDING_SUITES.append((original.process, directory))
        else:
            try:
                _cleanup_report_directory(directory)
            except OSError as error:
                if original is None:
                    raise
                print(f'FAIL: {suite}: temporary report cleanup failed after '
                      f'{type(original).__name__}: {type(error).__name__}: {error}',
                      flush=True)


def run_suite(suite: str, *, allow_loopback=False, installed=False) -> bool:
    path = (ROOT / suite).resolve()
    if not path.is_relative_to(ROOT) or not path.exists():
        print(f'FAIL: missing or out-of-tree required suite: {suite}', flush=True)
        return False
    fixtures = ('tests/loopback/test_local_planning.py', 'tests/loopback/test_translation_local_adapter.py')
    if allow_loopback and (suite not in fixtures or path != ROOT / suite):
        print('FAIL: numeric loopback is limited to the explicit local planning/translation HTTP fixtures.', flush=True)
        return False
    env = dict(os.environ)
    for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH', 'CARR_CI_ALLOW_LOOPBACK'):
        env.pop(key, None)
    env['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
    if not installed:
        env['PYTHONPATH'] = str(ROOT / 'src')
    # Native ONNX initialization can precede Python socket mocks or API opt-outs.
    # Apply the documented opt-out before starting any test interpreter.
    env.update(ORT_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_TELEMETRY='1',
               HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')
    env['HF_HUB_OFFLINE'] = '1'
    env['HF_HUB_DISABLE_TELEMETRY'] = '1'
    env['DO_NOT_TRACK'] = '1'
    try:
        with _report_directory(suite) as tmp:
            report = Path(tmp) / 'junit.xml'
            returncode = _run_test_process([
                sys.executable, *(['-I', '-B'] if installed else []), '-c', PYTEST_CHILD,
                'numeric-loopback' if allow_loopback else 'offline',
                'installed' if installed else 'source', str(ROOT),
                *(['-o', 'pythonpath=.', '--import-mode=importlib'] if installed else []),
                '-o', 'addopts=',
                '-o', 'xfail_strict=true',
                '--durations=15', '--junitxml', str(report),
                '--basetemp', str(Path(tmp) / 'pytest'),
                '--', str(path),
            ], env=env, timeout=SUITE_SECONDS.get(suite, SUITE_TIMEOUT_SECONDS))
            cases = list(ET.parse(report).iter('testcase'))
            failed = sum(any(c.find(tag) is not None for tag in ('failure', 'error')) for c in cases)
            skipped = sum(c.find('skipped') is not None for c in cases)
            passed = len(cases) - failed - skipped
            ok = returncode == 0 and passed > 0 and failed == skipped == 0
        # Both the owned process family and private report files are settled.
        print(f'{"PASS" if ok else "FAIL"}: {suite}: junit_passed={passed}, failed={failed}, '
              f'skipped={skipped}, pytest_exit={returncode}', flush=True)
        return ok
    except (OSError, RuntimeError, ImportError, subprocess.TimeoutExpired, ET.ParseError) as error:
        print(f'FAIL: {suite}: required suite did not complete cleanly: '
              f'{type(error).__name__}: {str(error)[:2000]}', flush=True)
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs', type=int, choices=range(1, 5), default=1,
                        help='Run up to four isolated required suites concurrently; default: one')
    parser.add_argument('--allow-loopback', action='store_true',
                        help='Only explicit synthetic local planning/translation fixtures may use numeric loopback TCP')
    parser.add_argument('--installed', action='store_true',
                        help='Require isolated installed package bytes to match this exact checkout')
    parser.add_argument('suites', nargs='+', help='Explicit required test paths relative to carr-library')
    args = parser.parse_args()
    options = {'allow_loopback': args.allow_loopback}
    if args.installed:
        options['installed'] = True
    runner = partial(run_suite, **options)
    if args.jobs == 1:
        results = [runner(suite) for suite in args.suites]
    else:
        # Every suite retains its own interpreter, offline policy, deadline and
        # JUnit verdict. Consume every future: one failing suite cannot hide
        # another missing, skipped or unfinished required suite.
        with ThreadPoolExecutor(max_workers=args.jobs, thread_name_prefix='required-suite') as executor:
            results = list(executor.map(runner, args.suites))
    print(f'Required suites complete: {len(results)}; passed={sum(results)}; '
          f'failed={len(results) - sum(results)}', flush=True)
    return 0 if all(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
