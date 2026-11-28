"""Owned-stop and uncertain-cleanup regressions; native faults are injected.

The real child and pipe tests run on each operating system. The fake kernel
tests exercise retained handle decisions and do not claim native Windows proof.
"""
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import threading

import pytest

from carr_library.audio.cleanup import CleanupOwner, retained_state_lock
from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending, AudioError
from carr_library.audio import capture_process as process
from carr_library.audio.windows_job import JobProcess, _Accounting, _ProcessInfo, DWORD, SIZE_T, BOOL


def execute(code, **options):
    return process.run_process([str(Path(sys.executable).resolve()), '-I', '-c', code],
                               budget=AudioBudget(timeout=15, reserve_disk_bytes=0), **options)


def test_real_owned_stop_delivers_only_fixed_quit_command(tmp_path):
    ready = tmp_path / 'ready'
    result = execute(
        f"import pathlib,sys;pathlib.Path({str(ready)!r}).write_text('ready');"
        "data=sys.stdin.buffer.read();sys.stdout.buffer.write(data)",
        owned_tree=True, stop_requested=ready.exists)
    assert result.returncode == 0 and result.stopped is True
    assert result.stdout == b'q\n'


def test_explicit_diagnostic_exit_preserves_exit_code_and_does_not_bypass_budget():
    result = execute("import sys;sys.stderr.buffer.write(b'no capture devices');raise SystemExit(1)",
                     owned_tree=True, allow_failure=True)
    assert result.returncode == 1 and result.stopped is False
    assert result.stderr == b'no capture devices'
    with pytest.raises(AudioError, match='diagnostic'):
        process.run_process([str(Path(sys.executable).resolve()), '-I', '-c',
            "import os;os.write(2,b'x'*20000);raise SystemExit(1)"],
            owned_tree=True, allow_failure=True,
            budget=AudioBudget(max_log_bytes=1024, reserve_disk_bytes=0))


def test_ambient_ffreport_is_removed_without_mutating_selected_environment():
    selected = {**os.environ, 'FFREPORT': 'file=should-never-be-created'}
    original = dict(selected)
    result = execute("import os;print(os.environ.get('FFREPORT','absent'))", env=selected)
    assert result.stdout.strip() == b'absent' and selected == original


def test_runner_retains_failed_cleanup_and_delivers_quiescence_callback(monkeypatch):
    permitted = threading.Event()
    target, name = (JobProcess, 'close') if os.name == 'nt' else (process, '_terminate')
    actual = getattr(target, name)
    attempts = []

    def fail_until_released(child):
        attempts.append(child)
        if not permitted.is_set():
            raise OSError('injected native cleanup failure')
        actual(child)

    monkeypatch.setattr(target, name, fail_until_released)
    notified = threading.Event()
    owner = None
    try:
        with pytest.raises(AudioCleanupPending) as error:
            execute("print('completed child')", owned_tree=True)
        owner = error.value.cleanup_owner
        owner.add_quiescent_callback(notified.set)
        assert attempts and not owner.quiescent and not notified.is_set()
        assert owner.close() is False
        permitted.set()
        assert owner.quiescent_event.wait(3)
        assert notified.wait(3)
        assert owner.close() is True
        late = []
        owner.add_quiescent_callback(lambda: late.append('quiet'))
        assert late == ['quiet']
    finally:
        permitted.set()
        if owner is not None:
            owner.close()


def test_retained_state_lock_releases_only_after_cross_thread_quiescence(tmp_path):
    from filelock import FileLock, Timeout
    ready = threading.Event()
    owner = CleanupOwner(lambda: ready.is_set())
    error = AudioCleanupPending('fixture cleanup pending', cleanup_owner=owner)
    with pytest.raises(AudioCleanupPending):
        with retained_state_lock(tmp_path, 'runtime'):
            raise error
    competitor = FileLock(tmp_path / '.runtime.lock', timeout=0)
    with pytest.raises(Timeout):
        competitor.acquire()
    assert owner.close() is False
    ready.set()
    thread = threading.Thread(target=owner.close)
    thread.start()
    thread.join(2)
    assert not thread.is_alive() and owner.quiescent
    with competitor:
        pass


class Kernel:
    def __init__(self, failure):
        self.failure, self.active, self.closed = failure, 1, []
        self.terminated = False

    def QueryInformationJobObject(self, job, kind, pointer, size, returned):
        if self.failure == 'query':
            return 0
        if kind == 3:
            header = ctypes.cast(pointer, ctypes.POINTER(DWORD))
            header[0] = header[1] = 0 if self.terminated else 1
            if not self.terminated:
                ctypes.cast(ctypes.addressof(pointer) + 8, ctypes.POINTER(SIZE_T))[0] = 11
            return 1
        ctypes.cast(pointer, ctypes.POINTER(_Accounting)).contents.ActiveProcesses = self.active
        return 1

    def OpenProcess(self, access, inherit, pid):
        assert (access, inherit, pid) == (0x00101001, False, 11)
        return 303

    def IsProcessInJob(self, handle, job, result):
        assert (handle, job) == (303, 202)
        ctypes.cast(result, ctypes.POINTER(BOOL)).contents.value = 1
        return 1

    def TerminateProcess(self, handle, code):
        assert (handle, code) == (303, 1)
        if self.failure == 'terminate':
            return 0
        self.active = 0
        self.terminated = True
        return 1

    def WaitForSingleObject(self, handle, timeout):
        return 0x102 if self.failure == 'wait' or not self.terminated else 0

    def GetExitCodeProcess(self, handle, pointer):
        if self.failure == 'exit-code':
            return 0
        ctypes.cast(pointer, ctypes.POINTER(DWORD)).contents.value = 0
        return 1

    def CloseHandle(self, handle):
        if self.failure == {101: 'close-root', 202: 'close-job', 303: 'close-member'}[handle]:
            return 0
        self.closed.append(handle)
        return 1


@pytest.mark.parametrize('failure', ['query', 'terminate', 'wait', 'exit-code', 'close-root', 'close-job', 'close-member'])
def test_failed_native_cleanup_keeps_unconfirmed_job_handle(monkeypatch, failure):
    monkeypatch.setattr(ctypes, 'WinError', lambda code: OSError('injected Win32 failure'), raising=False)
    monkeypatch.setattr(ctypes, 'get_last_error', lambda: 5, raising=False)
    child = JobProcess.__new__(JobProcess)
    child.args, child.returncode = ['fixture-not-executed'], None
    child._api, child._process, child._job = Kernel(failure), _ProcessInfo(), 202
    child._members = {}
    child._verified_members = set()
    child._process.hProcess = 101
    child._cleanup_lock = threading.Lock()
    with pytest.raises((OSError, subprocess.TimeoutExpired)):
        child.close()
    assert child._job == 202 and 202 not in child._api.closed
    if failure != 'close-job':
        assert child._process.hProcess == 101
    child._api.failure = None
    assert child.close() is True
    assert child._job is None and child._process.hProcess is None
    assert child._api.closed.count(101) == 1 and child._api.closed.count(202) == 1
    assert child.close() is True


class DrainKernel:
    """Model accounting removal before signaling and a last-moment child."""
    def __init__(self, *, foreign=False):
        self.listed, self.requested, self.signaled = [11], set(), set()
        self.foreign, self.events = foreign, []

    def QueryInformationJobObject(self, job, kind, pointer, size, returned):
        assert job == 202
        if kind == 3:
            header = ctypes.cast(pointer, ctypes.POINTER(DWORD))
            header[0] = header[1] = len(self.listed)
            values = ctypes.cast(ctypes.addressof(pointer) + 8, ctypes.POINTER(SIZE_T))
            for index, pid in enumerate(self.listed):
                values[index] = pid
        else:
            # A zero accounting count is intentionally not a wait witness.
            ctypes.cast(pointer, ctypes.POINTER(_Accounting)).contents.ActiveProcesses = 0
        return 1

    def OpenProcess(self, access, inherit, pid):
        assert access == 0x00101001 and inherit is False
        self.events.append(('open', pid))
        return {11: 303, 22: 404}[pid]

    def IsProcessInJob(self, handle, job, result):
        assert job == 202
        self.events.append(('membership', handle))
        ctypes.cast(result, ctypes.POINTER(BOOL)).contents.value = not self.foreign
        return 1

    def TerminateProcess(self, handle, code):
        assert not self.foreign, 'A recycled unrelated process must never be terminated.'
        assert ('membership', handle) in self.events
        self.events.append(('terminate', handle))
        self.requested.add(handle)
        self.listed.remove({303: 11, 404: 22}[handle])
        if handle == 303:
            # Spawned after the first inventory but before that ancestor stops.
            self.listed.append(22)
        return 1

    def WaitForSingleObject(self, handle, timeout):
        if handle == 101:
            return 0
        if handle in self.signaled:
            return 0
        if timeout and handle in self.requested:
            self.signaled.add(handle)
            self.events.append(('signaled', handle))
            return 0
        return 0x102

    def GetExitCodeProcess(self, handle, pointer):
        ctypes.cast(pointer, ctypes.POINTER(DWORD)).contents.value = 0
        return 1

    def CloseHandle(self, handle):
        if handle in (303, 404):
            if self.foreign:
                self.listed.clear()
            else:
                assert handle in self.signaled, 'Accounting cannot authorize releasing a live identity.'
        if handle == 202:
            assert not self.listed
            if not self.foreign:
                assert self.signaled == {303, 404}
        self.events.append(('close', handle))
        return 1


def _drain_subject(kernel):
    child = JobProcess.__new__(JobProcess)
    child.args, child.returncode = ['synthetic native API model'], None
    child._api, child._process, child._job = kernel, _ProcessInfo(), 202
    child._process.hProcess = 101
    child._members, child._cleanup_lock = {}, threading.Lock()
    child._verified_members = set()
    return child


def test_job_cleanup_waits_for_signaled_handles_and_recaptures_a_late_child():
    kernel = DrainKernel()
    child = _drain_subject(kernel)
    assert child.close() is True
    assert kernel.events.index(('signaled', 303)) < kernel.events.index(('close', 303))
    assert kernel.events.index(('signaled', 404)) < kernel.events.index(('close', 202))
    assert child._members == {} and child._job is None


def test_job_cleanup_never_terminates_a_recycled_pid_outside_its_private_job():
    kernel = DrainKernel(foreign=True)
    child = _drain_subject(kernel)
    assert child.close() is True
    assert ('membership', 303) in kernel.events
    assert ('close', 303) in kernel.events
    assert not any(event[0] == 'terminate' for event in kernel.events)


@pytest.mark.parametrize('wait_result', ('signaled', 'timeout', 'failed'))
def test_exit_racing_termination_still_requires_a_bounded_signaled_handle(monkeypatch, wait_result):
    monkeypatch.setattr(ctypes, 'WinError', lambda code: OSError('native exit race'), raising=False)
    monkeypatch.setattr(ctypes, 'get_last_error', lambda: 5, raising=False)

    class ExitRace(DrainKernel):
        result = wait_result

        def TerminateProcess(self, handle, code):
            if handle not in self.requested:
                super().TerminateProcess(handle, code)
            # The observed Windows race: final I/O is still settling, so the
            # process is not signaled yet and a second termination returns5.
            return 0

        def WaitForSingleObject(self, handle, timeout):
            if handle in self.requested and timeout:
                assert 0 < timeout <= 5000
                if self.result == 'timeout':
                    return 0x102
                if self.result == 'failed':
                    return 0xffffffff
            return super().WaitForSingleObject(handle, timeout)

    kernel = ExitRace()
    child = _drain_subject(kernel)
    if wait_result != 'signaled':
        with pytest.raises(subprocess.TimeoutExpired if wait_result == 'timeout' else OSError):
            child.close()
        assert child._members == {11: 303} and child._verified_members == {11}
        assert child._job == 202 and ('close', 303) not in kernel.events
        kernel.result = 'signaled'
    assert child.close() is True
    assert kernel.signaled == {303, 404} and child._members == {}
    assert kernel.events.index(('signaled', 303)) < kernel.events.index(('close', 303))
    assert kernel.events.index(('signaled', 404)) < kernel.events.index(('close', 202))


def test_owned_handle_survives_accounting_removal_and_a_timed_out_wait(monkeypatch):
    monkeypatch.setattr(ctypes, 'WinError', lambda code: OSError('injected native failure'), raising=False)
    monkeypatch.setattr(ctypes, 'get_last_error', lambda: 5, raising=False)
    kernel = Kernel('wait')
    child = _drain_subject(kernel)
    with pytest.raises(subprocess.TimeoutExpired):
        child.close()
    assert kernel.active == 0 and child._members == {11: 303}
    assert child._verified_members == {11} and 303 not in kernel.closed
    # The native membership/accounting entry is gone; it must not invalidate
    # the already-verified retained process identity or bypass its final wait.
    kernel.IsProcessInJob = lambda *args: pytest.fail('Owned identity must remain bound to its retained handle.')
    kernel.failure = None
    assert child.close() is True
    assert child._members == {} and child._verified_members == set()
    assert kernel.closed.count(303) == 1


def test_cleanup_callbacks_do_not_erase_quiescence_or_skip_other_callbacks():
    owner = CleanupOwner(lambda: True)
    called = []
    owner.add_quiescent_callback(lambda: (_ for _ in ()).throw(OSError('notification failed')))
    owner.add_quiescent_callback(lambda: called.append('released'))
    assert owner.close() is True and owner.quiescent
    assert called == ['released']


@pytest.mark.parametrize('boundary', ['construct', 'start'])
def test_reader_thread_admission_failure_still_reaps_actual_child(monkeypatch, boundary):
    children = []
    popen = process.subprocess.Popen
    thread = process.threading.Thread

    def launch(*args, **kwargs):
        child = popen(*args, **kwargs)
        children.append(child)
        return child

    def fail(*args, **kwargs):
        raise RuntimeError('injected reader thread admission failure')

    monkeypatch.setattr(process.subprocess, 'Popen', launch)
    if boundary == 'construct':
        monkeypatch.setattr(process.threading, 'Thread', fail)
    else:
        monkeypatch.setattr(thread, 'start', fail)
    with pytest.raises(RuntimeError, match='reader thread admission'):
        execute("import time;time.sleep(30)")
    assert len(children) == 1 and children[0].poll() is not None
    assert children[0].stdout.closed and children[0].stderr.closed



def test_both_ambient_diagnostic_writers_are_removed_without_mutating_environment():
    selected = {**os.environ, 'FFREPORT': 'file=must-not-exist', 'SSLKEYLOGFILE': 'must-not-exist'}
    original = dict(selected)
    result = execute("import os; print(os.environ.get('FFREPORT')); print(os.environ.get('SSLKEYLOGFILE'))",
                     env=selected)
    assert result.stdout.splitlines() == [b'None', b'None'] and selected == original


def test_shared_owner_discard_mode_requires_no_drain_thread_on_windows(tmp_path):
    # This portable case has a separate real native branch, never a skipped
    # Windows assertion presented as a portable native pass.
    marker = tmp_path / 'completed'
    args = [str(Path(sys.executable).resolve()), '-I', '-B', '-c',
            "import os,pathlib; os.write(1,b'x'*4000000); os.write(2,b'y'*4000000); "
            f"pathlib.Path({str(marker)!r}).write_text('complete')"]
    if os.name == 'nt':
        child = JobProcess(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            assert child.stdin is child.stdout is child.stderr is None
            assert child.wait(timeout=15) == 0
        finally:
            assert child.close() is True
        assert marker.read_text() == 'complete'
    else:
        # The backend is unavailable explicitly; it must not silently launch a
        # less protected substitute on another platform.
        with pytest.raises(RuntimeError, match='native Windows'):
            JobProcess(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert not marker.exists()


@pytest.mark.parametrize('options', [
    {'stdin_pipe': 1}, {'stdout': None}, {'stderr': None},
    {'stdout': subprocess.STDOUT}, {'stderr': 3},
])
def test_shared_owner_rejects_implicit_or_unowned_standard_handles(options):
    with pytest.raises(ValueError, match='explicit'):
        JobProcess([str(Path(sys.executable).resolve()), '-I', '-c', 'pass'], **options)



def test_explicit_streams_keep_caller_ownership_and_require_readonly_input(tmp_path):
    from carr_library.audio.windows_job import _stream
    path = tmp_path / 'input.bin'
    path.write_bytes(b'owned selected input')
    with path.open('rb') as incoming:
        assert _stream(incoming, input_stream=True) == incoming.fileno()
        with pytest.raises(ValueError, match='writable'):
            _stream(incoming)
        assert incoming.read() == b'owned selected input'
    with path.open('r+b') as mutable:
        with pytest.raises(ValueError, match='read-only'):
            _stream(mutable, input_stream=True)
        assert _stream(mutable) == mutable.fileno()
    with pytest.raises(ValueError, match='open regular binary'):
        _stream(incoming)
    with path.open('w', encoding='utf-8') as text:
        with pytest.raises(ValueError, match='binary'):
            _stream(text)


def test_native_shared_owner_uses_only_explicit_caller_streams(tmp_path):
    incoming = tmp_path / 'input.bin'
    outgoing = tmp_path / 'stdout.bin'
    errors = tmp_path / 'stderr.bin'
    incoming.write_bytes(b'captured input')
    args = [str(Path(sys.executable).resolve()), '-I', '-B', '-c',
            "import sys; value=sys.stdin.buffer.read(); sys.stdout.buffer.write(value); "
            "sys.stderr.buffer.write(b'explicit diagnostics')"]
    with incoming.open('rb') as selected, outgoing.open('w+b') as result, errors.open('w+b') as diagnostic:
        if os.name == 'nt':
            child = JobProcess(args, stdin_file=selected, stdout=result, stderr=diagnostic)
            try:
                assert child.stdin is child.stdout is child.stderr is None
                assert child.wait(timeout=15) == 0
            finally:
                assert child.close()
            result.seek(0)
            diagnostic.seek(0)
            assert result.read() == b'captured input'
            assert diagnostic.read() == b'explicit diagnostics'
        else:
            with pytest.raises(RuntimeError, match='native Windows'):
                JobProcess(args, stdin_file=selected, stdout=result, stderr=diagnostic)
        assert not selected.closed and not result.closed and not diagnostic.closed
        selected.seek(0)
        assert selected.read() == b'captured input'
        result.write(b'caller still owns its stream')
    assert incoming.read_bytes() == b'captured input'


def test_shared_owner_never_combines_interactive_and_file_input(tmp_path):
    path = tmp_path / 'input.bin'
    path.write_bytes(b'explicit')
    with path.open('rb') as stream:
        with pytest.raises(ValueError, match='one explicit stdin'):
            JobProcess([str(Path(sys.executable).resolve())], stdin_pipe=True, stdin_file=stream)


def _watch_child(monkeypatch, tmp_path, *, exited=False):
    """Observe the real shared owner without replacing its class identity."""
    owner = JobProcess if os.name == 'nt' else subprocess.Popen
    original_init = owner.__init__
    children = []
    release = tmp_path / 'release-child'
    code = ("import sys; sys.stdout.buffer.write(b'released\\n')" if exited else
            "import pathlib,sys,time\n"
            "release=pathlib.Path(sys.argv[1]); end=time.monotonic()+10\n"
            "while not release.exists():\n"
            "    if time.monotonic()>end: raise RuntimeError('release not observed')\n"
            "    time.sleep(.01)\n"
            "sys.stdout.buffer.write(b'released\\n')\n")

    def initialize(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        children.append(self)
        if exited:
            assert self.wait(timeout=15) == 0

    monkeypatch.setattr(owner, '__init__', initialize)

    def run(watch, *, cancelled=lambda: False, **limits):
        return process.run_process(
            [str(Path(sys.executable).resolve()), '-I', '-B', '-c', code, str(release)],
            owned_tree=True, watch=watch, cancelled=cancelled,
            budget=AudioBudget(timeout=15, reserve_disk_bytes=0, **limits))

    return children, release, run


def _assert_watch_child_closed(children):
    assert len(children) == 1
    child = children[0]
    assert child.poll() is not None
    assert child.stdout.closed and child.stderr.closed
    if os.name == 'nt':
        assert child._job is None
        assert not child._process.hProcess and not child._process.hThread


@pytest.mark.parametrize('scope', ['leaf', 'ancestor'])
@pytest.mark.parametrize('phase', ['live', 'exited'])
def test_watcher_accepts_confirmed_directory_disappearance_with_actual_child(
        tmp_path, monkeypatch, scope, phase):
    stage = tmp_path / 'stage'
    parent = stage / 'private'
    selected = parent / 'temporary'
    selected.mkdir(parents=True)
    children, release, run = _watch_child(monkeypatch, tmp_path, exited=phase == 'exited')
    actual_scandir = process.os.scandir
    observed = []

    def scan(path):
        if Path(path) == selected and not observed:
            assert (children[0].poll() is None) is (phase == 'live')
            selected.rmdir()
            if scope == 'ancestor':
                parent.rmdir()
            release.write_bytes(b'release')
            try:
                return actual_scandir(path)
            except FileNotFoundError as error:
                observed.append(error)
                raise
        return actual_scandir(path)

    monkeypatch.setattr(process.os, 'scandir', scan)
    result = run((stage,))
    assert result.returncode == 0 and result.stdout == b'released\n'
    assert len(observed) == 1 and not selected.exists()
    assert stage.is_dir() and parent.exists() is (scope == 'leaf')
    _assert_watch_child_closed(children)


@pytest.mark.parametrize('kind', ['unchanged', 'permission', 'type', 'other', 'reappeared'])
def test_watcher_preserves_original_open_errors_and_refuses_reappeared_names(
        tmp_path, monkeypatch, kind):
    import errno

    selected = tmp_path / 'stage' / 'temporary'
    selected.mkdir(parents=True)
    children, _, run = _watch_child(monkeypatch, tmp_path)
    actual_scandir = process.os.scandir
    failures = []
    initial = {
        'unchanged': FileNotFoundError(errno.ENOENT, 'injected open race'),
        'permission': PermissionError(errno.EACCES, 'injected access refusal'),
        'type': NotADirectoryError(errno.ENOTDIR, 'injected type refusal'),
        'other': OSError(errno.EIO, 'injected device refusal'),
    }

    def scan(path):
        if Path(path) == selected and not failures:
            if kind == 'reappeared':
                selected.rmdir()
                try:
                    actual_scandir(path)
                except FileNotFoundError as error:
                    failures.append(error)
                selected.mkdir()
                (selected / 'unscanned.bin').write_bytes(b'x' * 4097)
            else:
                failures.append(initial[kind])
            raise failures[0]
        return actual_scandir(path)

    monkeypatch.setattr(process.os, 'scandir', scan)
    with pytest.raises(OSError) as caught:
        run((selected,), max_output_bytes=4096)
    assert len(failures) == 1 and caught.value is failures[0]
    assert selected.is_dir()
    if kind == 'reappeared':
        assert (selected / 'unscanned.bin').read_bytes() == b'x' * 4097
    _assert_watch_child_closed(children)


@pytest.mark.parametrize('kind', ['file', 'link'])
def test_watcher_refuses_missing_names_below_actual_unsafe_ancestor_replacements(
        tmp_path, monkeypatch, kind):
    stage = tmp_path / 'stage'
    parent = stage / 'private'
    selected = parent / 'temporary'
    selected.mkdir(parents=True)
    outside = tmp_path / 'outside'
    outside.mkdir()
    retained = outside / 'retained.bin'
    retained.write_bytes(b'outside is never an admitted watch root')
    children, _, run = _watch_child(monkeypatch, tmp_path)
    actual_scandir = process.os.scandir
    changed = []
    created_link = []

    def scan(path):
        if Path(path) == selected and not changed:
            changed.append(True)
            selected.rmdir()
            parent.rmdir()
            if kind == 'file':
                parent.write_bytes(b'not a directory')
            elif os.name == 'nt':
                executable = Path(os.environ['SystemRoot']) / 'System32' / 'cmd.exe'
                subprocess.run([str(executable), '/d', '/c', 'mklink', '/J',
                                str(parent), str(outside)], check=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15)
                created_link.append(True)
            else:
                parent.symlink_to(outside, target_is_directory=True)
                created_link.append(True)
        return actual_scandir(path)

    monkeypatch.setattr(process.os, 'scandir', scan)
    try:
        if kind == 'link':
            with pytest.raises(ValueError, match='symbolic links|reparse points'):
                run((selected,))
        else:
            with pytest.raises((NotADirectoryError, ValueError)):
                run((selected,))
        assert changed == [True]
        assert retained.read_bytes() == b'outside is never an admitted watch root'
        assert not (outside / 'temporary').exists()
        if kind == 'file':
            assert parent.read_bytes() == b'not a directory'
        _assert_watch_child_closed(children)
    finally:
        if created_link:
            if os.name == 'nt':
                parent.rmdir()
            else:
                parent.unlink()


@pytest.mark.parametrize('payload', [b'', b'x' * 4097])
def test_watcher_rechecks_absence_after_actual_ancestor_validation(
        tmp_path, monkeypatch, payload):
    from carr_library.audio import jobs

    stage = tmp_path / 'stage'
    selected = stage / 'temporary'
    selected.mkdir(parents=True)
    children, _, run = _watch_child(monkeypatch, tmp_path)
    actual_scandir = process.os.scandir
    actual_directory = jobs.checked_directory
    failures = []
    validated = []

    def scan(path):
        if Path(path) == selected and not failures:
            selected.rmdir()
            try:
                return actual_scandir(path)
            except FileNotFoundError as error:
                failures.append(error)
                raise
        return actual_scandir(path)

    def directory(path, **options):
        result = actual_directory(path, **options)
        if Path(path) == stage and failures and not validated:
            validated.append(result)
            selected.mkdir()
            (selected / 'late.bin').write_bytes(payload)
        return result

    monkeypatch.setattr(process.os, 'scandir', scan)
    monkeypatch.setattr(jobs, 'checked_directory', directory)
    with pytest.raises(FileNotFoundError) as caught:
        run((selected,), max_output_bytes=4096)
    assert len(failures) == 1 and caught.value is failures[0]
    assert validated == [stage.resolve()]
    assert (selected / 'late.bin').read_bytes() == payload
    _assert_watch_child_closed(children)


@pytest.mark.parametrize('boundary', ['name', 'ancestor'])
def test_watcher_disappearance_confirmation_preserves_fresh_metadata_refusal(
        tmp_path, monkeypatch, boundary):
    selected = tmp_path / 'stage' / 'temporary'
    selected.mkdir(parents=True)
    children, _, run = _watch_child(monkeypatch, tmp_path)
    actual_scandir = process.os.scandir
    actual_lstat = Path.lstat
    armed = []
    error = PermissionError('fresh watched metadata denied')
    refused = selected if boundary == 'name' else selected.parent

    def scan(path):
        if Path(path) == selected and not armed:
            selected.rmdir()
            armed.append(True)
        return actual_scandir(path)

    def metadata(path, *args, **kwargs):
        if armed and path == refused:
            raise error
        return actual_lstat(path, *args, **kwargs)

    monkeypatch.setattr(process.os, 'scandir', scan)
    monkeypatch.setattr(Path, 'lstat', metadata)
    with pytest.raises(PermissionError) as caught:
        run((selected,))
    assert armed == [True] and caught.value is error
    _assert_watch_child_closed(children)


@pytest.mark.parametrize('boundary', ['enter', 'next'])
def test_watcher_does_not_suppress_errors_from_an_opened_directory_iterator(
        tmp_path, monkeypatch, boundary):
    selected = tmp_path / 'stage' / 'temporary'
    selected.mkdir(parents=True)
    (selected / 'ordinary.bin').write_bytes(b'counted actual entry')
    children, _, run = _watch_child(monkeypatch, tmp_path)
    actual_scandir = process.os.scandir
    error = FileNotFoundError('injected iterator failure after successful open')
    closed = []
    yielded = []

    class Iterator:
        def __init__(self, underlying):
            self.underlying = underlying

        def __enter__(self):
            if boundary == 'enter':
                self.underlying.close()
                closed.append(True)
                raise error
            return self

        def __exit__(self, *args):
            self.underlying.close()
            closed.append(True)

        def __iter__(self):
            return self

        def __next__(self):
            if yielded:
                raise error
            entry = next(self.underlying)
            yielded.append(entry.name)
            return entry

    def scan(path):
        result = actual_scandir(path)
        return Iterator(result) if Path(path) == selected else result

    monkeypatch.setattr(process.os, 'scandir', scan)
    with pytest.raises(FileNotFoundError) as caught:
        run((selected,))
    assert caught.value is error and closed == [True]
    assert yielded == ([] if boundary == 'enter' else ['ordinary.bin'])
    assert (selected / 'ordinary.bin').read_bytes() == b'counted actual entry'
    _assert_watch_child_closed(children)


@pytest.mark.parametrize('quota', ['files', 'bytes'])
@pytest.mark.parametrize('phase', ['live', 'exited'])
def test_watcher_keeps_staging_quotas_after_actual_directory_disappearance(
        tmp_path, monkeypatch, quota, phase):
    stage = tmp_path / 'stage'
    selected = stage / 'temporary'
    payload = stage / 'payload'
    selected.mkdir(parents=True)
    payload.mkdir()
    if quota == 'files':
        for number in range(3):
            (payload / f'part-{number}.bin').write_bytes(b'x')
        limits = {'max_staging_files': 1}
        message = 'staging file budget'
    else:
        (payload / 'large.bin').write_bytes(b'x' * 4097)
        limits = {'max_output_bytes': 4096}
        message = 'output disk budget'
    children, release, run = _watch_child(monkeypatch, tmp_path, exited=phase == 'exited')
    actual_scandir = process.os.scandir
    removed = []

    def scan(path):
        if Path(path) == selected and not removed:
            assert (children[0].poll() is None) is (phase == 'live')
            selected.rmdir()
            removed.append(True)
            release.write_bytes(b'release')
        return actual_scandir(path)

    monkeypatch.setattr(process.os, 'scandir', scan)
    with pytest.raises(AudioError, match=message):
        # The transient name is visited first; its disappearance cannot skip
        # the remaining actual directory or the mandatory post-exit audit.
        run((payload, selected), **limits)
    assert removed == [True] and payload.is_dir() and not selected.exists()
    _assert_watch_child_closed(children)


@pytest.mark.parametrize('failure', ['cancelled', 'timeout'])
def test_watcher_keeps_original_control_failure_and_retires_actual_child(
        tmp_path, monkeypatch, failure):
    from carr_library.audio.capture_types import AudioCancelled

    selected = tmp_path / 'stage' / 'temporary'
    selected.mkdir(parents=True)
    children, _, run = _watch_child(monkeypatch, tmp_path)
    actual_scandir = process.os.scandir
    removed = []
    error = (AudioCancelled('original cancellation') if failure == 'cancelled'
             else TimeoutError('original control deadline'))

    def scan(path):
        if Path(path) == selected and not removed:
            assert children[0].poll() is None
            selected.rmdir()
            removed.append(True)
        return actual_scandir(path)

    def cancelled():
        if removed:
            raise error
        return False

    monkeypatch.setattr(process.os, 'scandir', scan)
    with pytest.raises(type(error)) as caught:
        run((selected,), cancelled=cancelled)
    assert removed == [True] and caught.value is error
    _assert_watch_child_closed(children)
