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

from carr_library.audio.cleanup import CleanupOwner, retained_state_lock, wait_for_cleanup
from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending, AudioError
from carr_library.audio import capture_process as process
from carr_library.audio.windows_job import JobProcess
from carr_library.audio import recording_process, windows_process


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
    actual = recording_process._stop_owned
    attempts = []

    def fail_until_released(child):
        attempts.append(child)
        if not permitted.is_set():
            raise OSError('injected native cleanup failure')
        actual(child)

    monkeypatch.setattr(recording_process, '_stop_owned', fail_until_released)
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
            wait_for_cleanup(error.value)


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
    launch_owned = recording_process._start_process
    thread = recording_process.threading.Thread

    def launch(*args, **kwargs):
        child = launch_owned(*args, **kwargs)
        children.append(child)
        return child

    def fail(*args, **kwargs):
        raise RuntimeError('injected reader thread admission failure')

    monkeypatch.setattr(recording_process, '_start_process', launch)
    if boundary == 'construct':
        monkeypatch.setattr(recording_process.threading, 'Thread', fail)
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


class _NativeCall:
    """ctypes-compatible callable without a second process implementation."""
    def __init__(self, callback):
        self.callback = callback

    def __call__(self, *args):
        return self.callback(*args)


class _RetainedJobKernel:
    """Model native observations while the real _Job owns all cleanup decisions."""
    def __init__(self, failure=None, counts=(0,)):
        self.failure = failure
        self.counts = list(counts)
        self.active = 0
        self.events = []
        self.forbidden_calls = []
        self.wait_timeouts = []
        self.leader_closed = False
        self.owner = None
        self.last_error = 123
        self.next_pid = 301
        self.live_pids = set()
        self.last_inventory = set()
        self.member_states = {}
        self._admit(1)
        self.QueryInformationJobObject = _NativeCall(self.query)
        self.OpenProcess = _NativeCall(self.open_member)
        self.IsProcessInJob = _NativeCall(self.in_job)
        self.WaitForSingleObject = _NativeCall(self.wait_member)
        self.TerminateProcess = _NativeCall(self.terminate_member)
        self.CloseHandle = _NativeCall(self.close_handle)

    def __getattr__(self, name):
        if name in ('TerminateJobObject', 'EnumProcesses', 'CreateToolhelp32Snapshot',
                    'Process32FirstW', 'Process32NextW'):
            self.forbidden_calls.append(name)
            pytest.fail('Settlement must use verified private-job members, never a global PID search or bulk kill.')
        raise AttributeError(name)

    def error(self, code=None):
        result = OSError('injected retained-owner native refusal')
        result.winerror = self.last_error if code is None else code
        return result

    def _admit(self, count):
        for _ in range(count):
            pid = self.next_pid
            self.next_pid += 1
            self.live_pids.add(pid)
            self.member_states[10000 + pid] = {
                'pid': pid, 'opened': False, 'verified': False,
                'terminated': False, 'signaled': False, 'closed': False,
            }

    def wait(self, *, timeout):
        assert 0 <= timeout <= 5
        self.wait_timeouts.append(timeout)
        self.events.append('wait')
        assert not self.owner._carr_job._members
        if self.failure == 'wait-timeout':
            raise subprocess.TimeoutExpired(self.owner.args, timeout)
        if self.failure == 'wait-error':
            raise OSError('injected retained-owner wait refusal')
        self.owner.returncode = 0
        return 0

    def close_leader(self):
        if self.leader_closed:
            return
        self.events.append('close-leader')
        if self.failure == 'close-leader':
            raise OSError('injected retained-owner close refusal')
        assert self.owner.returncode == 0
        self.leader_closed = True

    def query(self, handle, kind, pointer, size, returned):
        assert self.owner._carr_job.handle == handle == 202
        assert returned is None
        if kind == 3:
            identities = tuple(sorted(self.live_pids))
            capacity = (size - 8) // ctypes.sizeof(ctypes.c_size_t)
            assert 0 <= len(identities) <= capacity and size == ctypes.sizeof(pointer)
            header = ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint32))
            header[0] = header[1] = len(identities)
            values = (ctypes.c_size_t * len(identities)).from_buffer(pointer, 8)
            for index, pid in enumerate(identities):
                values[index] = pid
            self.last_inventory = set(identities)
            self.events.append(('inventory', identities))
            return 1
        assert kind == 1 and size == ctypes.sizeof(windows_process._Accounting)
        assert self.leader_closed and not self.live_pids
        if self.counts:
            self.active = self.counts.pop(0)
        # Model admission between the empty PID snapshot and accounting query.
        # The next capture must open, verify and wait on these exact new members.
        self._admit(self.active)
        self.events.append(('accounting', self.active))
        ctypes.cast(pointer, ctypes.POINTER(
            windows_process._Accounting)).contents.active_processes = self.active
        return 1

    def open_member(self, access, inherit, pid):
        assert access == 0x00101001 and inherit is False
        assert pid in self.last_inventory and pid in self.live_pids
        handle = 10000 + pid
        state = self.member_states[handle]
        assert not state['opened'] and not state['closed']
        state['opened'] = True
        self.events.append(('open-member', pid))
        return handle

    def in_job(self, handle, job_handle, result):
        state = self.member_states[handle]
        assert job_handle == self.owner._carr_job.handle == 202
        assert state['opened'] and not state['closed']
        assert self.owner._carr_job._members[state['pid']] == handle
        state['verified'] = True
        ctypes.cast(result, ctypes.POINTER(ctypes.c_int)).contents.value = 1
        self.events.append(('membership', state['pid']))
        return 1

    def wait_member(self, handle, milliseconds):
        state = self.member_states[handle]
        assert state['opened'] and state['verified'] and not state['closed']
        assert 0 <= milliseconds <= 5000
        if state['signaled']:
            return 0
        if milliseconds == 0:
            self.events.append(('member-poll', state['pid']))
            return 0x102
        assert state['terminated']
        state['signaled'] = True
        self.events.append(('member-signaled', state['pid']))
        return 0

    def terminate_member(self, handle, exit_code):
        state = self.member_states[handle]
        assert exit_code == 1 and state['verified'] and not state['closed']
        assert state['pid'] in self.owner._carr_job._verified_members
        self.events.append(('terminate-member', state['pid']))
        if self.failure == 'terminate':
            return 0
        state['terminated'] = True
        self.live_pids.remove(state['pid'])
        # Accounting removal alone does not signal this retained process handle.
        assert not state['signaled']
        return 1

    def close_handle(self, handle):
        if handle == 202:
            assert self.owner._carr_job.handle == handle
            assert self.leader_closed and self.active == 0 and not self.live_pids
            assert not self.owner._carr_job._members
            assert all(state['closed'] for state in self.member_states.values())
            self.events.append('close-job')
            return 1
        state = self.member_states[handle]
        assert state['opened'] and state['verified'] and state['signaled']
        assert not state['closed'] and state['pid'] not in self.live_pids
        state['closed'] = True
        self.events.append(('close-member', state['pid']))
        return 1


def _current_owner(failure=None, *, counts=(0,)):
    import io
    import types
    child = object.__new__(JobProcess)
    child._child_created = False  # Synthetic API model, never a Popen launch.
    child.args, child.returncode = ['synthetic retained job; not executed'], None
    child._cleanup_lock = threading.Lock()
    child._carr_family_quiescent = False
    child.stdin, child.stdout, child.stderr = io.BytesIO(), io.BytesIO(), io.BytesIO()
    kernel = _RetainedJobKernel(failure, counts)
    kernel.owner = child
    job = object.__new__(windows_process._Job)
    job.handle, job._members, job._verified_members = 202, {}, set()
    job._cleanup_lock = threading.Lock()
    job.api = types.SimpleNamespace(kernel=kernel, error=kernel.error)
    child._carr_job = job
    child._handle = types.SimpleNamespace(Close=kernel.close_leader)
    child.wait = kernel.wait
    return child, kernel


@pytest.mark.parametrize('failure', [
    'terminate', 'wait-timeout', 'wait-error', 'close-leader',
])
def test_current_owner_failure_retains_job_and_pipes_until_explicit_retry(failure, monkeypatch):
    child, kernel = _current_owner(failure)
    with monkeypatch.context() as native_errors:
        native_errors.setattr(ctypes, 'get_last_error', lambda: kernel.last_error, raising=False)
        native_errors.setattr(ctypes, 'WinError', kernel.error, raising=False)
        with pytest.raises(subprocess.TimeoutExpired if failure == 'wait-timeout' else OSError):
            child.close()
    assert child._carr_job.handle == 202 and not child._carr_family_quiescent
    assert not any(stream.closed for stream in (child.stdin, child.stdout, child.stderr))
    assert 'close-job' not in kernel.events
    assert not any(isinstance(event, tuple) and event[0] == 'accounting' for event in kernel.events)
    if failure == 'terminate':
        assert child._carr_job._members == {301: 10301}
        assert not kernel.member_states[10301]['signaled']
    kernel.failure = None
    assert child.close() is True and child._carr_job.handle is None
    assert child._carr_family_quiescent and kernel.leader_closed
    assert all(stream.closed for stream in (child.stdin, child.stdout, child.stderr))
    settled_events = list(kernel.events)
    assert child.close() is True and kernel.events == settled_events
    assert kernel.events.count('close-job') == 1 and kernel.forbidden_calls == []


def test_current_owner_observes_late_descendants_without_pid_discovery():
    child, kernel = _current_owner(counts=(1, 2, 0))
    assert child.close() is True
    assert kernel.events == [
        ('inventory', (301,)), ('open-member', 301), ('membership', 301),
        ('member-poll', 301), ('terminate-member', 301),
        ('member-signaled', 301), ('close-member', 301), 'wait', 'close-leader',
        ('inventory', ()), ('accounting', 1),
        ('inventory', (302,)), ('open-member', 302), ('membership', 302),
        ('member-poll', 302), ('terminate-member', 302),
        ('member-signaled', 302), ('close-member', 302),
        ('inventory', ()), ('accounting', 2),
        ('inventory', (303, 304)), ('open-member', 303), ('open-member', 304),
        ('membership', 303), ('member-poll', 303), ('terminate-member', 303),
        ('membership', 304), ('member-poll', 304), ('terminate-member', 304),
        ('member-signaled', 303), ('close-member', 303),
        ('member-signaled', 304), ('close-member', 304),
        ('inventory', ()), ('accounting', 0), 'close-job',
    ]
    assert kernel.forbidden_calls == [] and child._carr_job.handle is None
    assert all(stream.closed for stream in (child.stdin, child.stdout, child.stderr))


def test_current_owner_accounting_timeout_retains_exact_job_for_retry(monkeypatch):
    import time
    clock = [0.0]

    def advance(seconds):
        assert 0 <= seconds <= .02
        clock[0] += seconds

    child, kernel = _current_owner(counts=(1,))
    with monkeypatch.context() as selected_clock:
        selected_clock.setattr(time, 'monotonic', lambda: clock[0])
        selected_clock.setattr(time, 'sleep', advance)
        with pytest.raises(subprocess.TimeoutExpired):
            windows_process.settle_job(child, timeout=.05)
    assert kernel.leader_closed and child._carr_job.handle == 202
    assert not child._carr_family_quiescent and 'close-job' not in kernel.events
    assert not any(stream.closed for stream in (child.stdin, child.stdout, child.stderr))
    assert 1 <= sum(isinstance(event, tuple) and event[0] == 'accounting'
                    for event in kernel.events) <= 5
    kernel.counts = [0]
    assert child.close() is True and child._carr_job.handle is None
    assert kernel.events.count('close-job') == 1 and kernel.forbidden_calls == []
    assert all(stream.closed for stream in (child.stdin, child.stdout, child.stderr))
