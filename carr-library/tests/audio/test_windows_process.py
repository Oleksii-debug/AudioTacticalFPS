"""Windows job ownership and failure boundaries; native cases run on Windows CI."""
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import FunctionType, SimpleNamespace

import pytest

from carr_library.audio import engines
from carr_library.audio import windows_process as module


def fixture_launcher(native):
    class Handle(int):
        closed = False
        def Close(self):
            if not self.closed:
                self.closed = True
                native.CloseHandle(int(self))

    def launch(owner, command, *, fail_after=False):
        process, thread, pid, _ = _winapi.CreateProcess(
            None, command, None, None, True, 0, None, None, None)
        owner._handle = Handle(process)
        owner.pid = pid
        owner._child_created = True
        _winapi.CloseHandle(thread)
        if fail_after:
            raise RuntimeError('after handle adoption')

    namespace = dict(launch.__globals__, _winapi=native)
    result = FunctionType(launch.__code__, namespace, launch.__name__,
                          launch.__defaults__, launch.__closure__)
    result.__kwdefaults__ = launch.__kwdefaults__
    return result


def fixture_api(monkeypatch, *, fail=None, assigned=None, release=None):
    events = []
    closed = set()

    class Native:
        counter = 10
        def CreateProcess(self, *arguments):
            events.append(('create', arguments[1], arguments[5]))
            if fail == 'create':
                raise OSError('create failed')
            self.counter += 10
            return self.counter, self.counter + 1, self.counter + 2, self.counter + 3

        def CloseHandle(self, handle):
            assert handle not in closed, 'A native handle was closed twice.'
            closed.add(handle)
            events.append(('close', handle))

        def TerminateProcess(self, process, status):
            events.append(('terminate', process))

        def WaitForSingleObject(self, process, timeout):
            events.append(('wait', process, timeout))
            return 0

    class Job:
        def __init__(self):
            self.closed = False
            events.append(('job',))

        def assign(self, process):
            events.append(('assign', process))
            if fail == 'assign':
                raise OSError('assign failed')
            if assigned is not None:
                assigned.set()
                assert release.wait(5)

        def resume(self, thread):
            events.append(('resume', thread))
            if fail == 'resume':
                raise OSError('resume failed')

        def close(self):
            if not self.closed:
                self.closed = True
                events.append(('job-close',))

    monkeypatch.setattr(module, '_Job', Job)
    native = Native()
    return native, events, closed


def test_owned_launch_assigns_before_resume_without_changing_native_globals(monkeypatch):
    native, events, closed = fixture_api(monkeypatch)
    source = fixture_launcher(native)
    owner = SimpleNamespace(_child_created=False)
    module._execute_owned(owner, source, ('owned',), {})
    assert source.__globals__['_winapi'] is native
    assert events[:5] == [('job',), ('create', 'owned', module.CREATE_SUSPENDED | module.CREATE_NO_WINDOW),
                          ('assign', 20), ('resume', 21), ('close', 21)]
    assert not owner._carr_job.closed
    owner._carr_job.close()
    owner._handle.Close()
    assert closed == {20, 21}


@pytest.mark.parametrize('failure', ['create', 'assign', 'resume', 'after-adoption'])
def test_launch_failure_closes_only_exact_owned_handles(monkeypatch, failure):
    native, events, closed = fixture_api(monkeypatch, fail=failure)
    owner = SimpleNamespace(_child_created=False)
    with pytest.raises((OSError, RuntimeError)):
        module._execute_owned(owner, fixture_launcher(native), ('owned',),
                              {'fail_after': failure == 'after-adoption'})
    assert events.count(('job-close',)) == 1
    assert owner._carr_job is None and owner._child_created is False
    if failure == 'create':
        assert closed == set()
    else:
        assert closed == {20, 21}
        assert ('terminate', 20) in events
        assert ('wait', 20, 5000) in events
    if failure == 'assign':
        assert not any(event[0] == 'resume' for event in events)


def test_concurrent_launcher_keeps_unrelated_process_outside_owned_proxy(monkeypatch):
    assigned, release = threading.Event(), threading.Event()
    native, events, closed = fixture_api(monkeypatch, assigned=assigned, release=release)
    source = fixture_launcher(native)
    owned, unrelated = SimpleNamespace(_child_created=False), SimpleNamespace(_child_created=False)
    errors = []

    def run():
        try:
            module._execute_owned(owned, source, ('owned',), {})
        except BaseException as error:
            errors.append(error)

    worker = threading.Thread(target=run)
    worker.start()
    try:
        assert assigned.wait(5)
        assert source.__globals__['_winapi'] is native
        source(unrelated, 'unrelated')
        assert ('create', 'unrelated', 0) in events
        assert not hasattr(unrelated, '_carr_job')
    finally:
        release.set()
        worker.join(5)
        if hasattr(owned, '_carr_job') and owned._carr_job is not None:
            owned._carr_job.close()
        for owner in (owned, unrelated):
            if hasattr(owner, '_handle'):
                owner._handle.Close()
    assert not worker.is_alive() and not errors
    assert [event for event in events if event[0] == 'assign'] == [('assign', 20)]
    assert closed == {20, 21, 30, 31}


@pytest.mark.parametrize('configure', [True, False])
def test_job_uses_kill_on_close_without_breakaway_and_closes_on_configuration_failure(monkeypatch, configure):
    calls = []
    class Kernel:
        def CreateJobObjectW(self, security, name):
            assert security is None and name is None
            return 101
        def SetInformationJobObject(self, job, kind, pointer, size):
            limits = ctypes.cast(pointer, ctypes.POINTER(module._ExtendedLimits)).contents
            calls.append(('limits', job, kind, size, limits.basic.flags))
            return configure
        def TerminateJobObject(self, job, status):
            calls.append(('terminate-job', job))
            return True
        def CloseHandle(self, job):
            calls.append(('close-job', job))
            return True
    monkeypatch.setattr(module, '_kernel',
                        lambda: SimpleNamespace(kernel=Kernel(), error=lambda: OSError('native failure')))
    if configure:
        job = module._Job()
        job.close()
        job.close()
    else:
        with pytest.raises(OSError, match='native failure'):
            module._Job()
    assert calls == [('limits', 101, 9, ctypes.sizeof(module._ExtendedLimits), module.KILL_ON_JOB_CLOSE),
                     ('terminate-job', 101), ('close-job', 101)]



def _settlement_fixture(monkeypatch, *, exited=False):
    """Model retained native identities, with asynchronous exit after accounting."""
    events = []
    state = SimpleNamespace(now=10.0, error=0, members={}, accounting=None,
                            closed=[], inventory_calls=0)
    def add(pid, handle, *, signaled=False, belongs=True):
        state.members[pid] = SimpleNamespace(handle=handle, signaled=signaled,
                                             belongs=belongs, listed=True, terminating=False)
    add(41, 201, signaled=exited)
    add(42, 202)

    def query(handle, kind, pointer, size, returned):
        assert handle == 101 and returned is None and job.handle == 101
        if kind == 3:
            state.inventory_calls += 1
            assert state.inventory_calls <= 32, 'The fixture inventory did not settle.'
            identities = tuple(pid for pid, member in state.members.items() if member.listed)
            capacity = (size - 8) // ctypes.sizeof(ctypes.c_size_t)
            count = min(capacity, len(identities))
            header = ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint32))
            header[0], header[1] = len(identities), count
            values = (ctypes.c_size_t * count).from_address(ctypes.addressof(pointer) + 8)
            for index, pid in enumerate(identities[:count]):
                values[index] = pid
            events.append(('inventory', identities))
            state.error = 234 if count < len(identities) else 0
            return int(count == len(identities))
        assert kind == 1 and size == ctypes.sizeof(module._Accounting)
        accounting = ctypes.cast(pointer, ctypes.POINTER(module._Accounting)).contents
        accounting.active_processes = (
            next(state.accounting) if state.accounting is not None
            else sum(member.listed for member in state.members.values()))
        events.append(('active-processes', accounting.active_processes))
        return 1

    def by_handle(handle):
        return next(member for member in state.members.values() if member.handle == handle)

    def open_process(access, inherit, pid):
        assert access == 0x00101001 and inherit is False
        events.append(('open-member', pid))
        member = state.members.get(pid)
        if member is None:
            state.error = 87
            return 0
        return member.handle

    def membership(handle, selected_job, pointer):
        assert selected_job == 101 and job.handle == selected_job
        member = by_handle(handle)
        ctypes.cast(pointer, ctypes.POINTER(ctypes.c_int)).contents.value = int(member.belongs)
        events.append(('membership', handle, member.belongs))
        return 1

    def wait_member(handle, milliseconds):
        assert type(milliseconds) is int and 0 <= milliseconds <= 5000
        member = by_handle(handle)
        events.append(('member-wait', handle, milliseconds))
        if milliseconds and member.terminating:
            member.signaled = True
        return 0 if member.signaled else 0x102

    def terminate_member(handle, code):
        assert code == 1 and by_handle(handle).belongs
        member = by_handle(handle)
        events.append(('terminate-member', handle))
        member.terminating = True
        member.listed = False  # Accounting can fall before the handle is signaled.
        if handle == 201:
            process.returncode = 1
        return 1

    def close(handle):
        assert handle not in state.closed, 'A retained native handle was closed twice.'
        if handle == 101:
            assert job.handle == handle and not job._members
            assert not any(member.listed for member in state.members.values())
            events.append(('close-job', handle))
        else:
            member = by_handle(handle)
            assert member.signaled or not member.belongs
            member.listed = False
            events.append(('close-member', handle))
        state.closed.append(handle)
        return 1

    kernel = SimpleNamespace(
        QueryInformationJobObject=query, OpenProcess=open_process,
        IsProcessInJob=membership, WaitForSingleObject=wait_member,
        TerminateProcess=terminate_member, CloseHandle=close,
        TerminateJobObject=lambda *args: pytest.fail('Normal settlement must not bulk-terminate uncaptured members.'))
    job = object.__new__(module._Job)
    job.handle, job._members, job._verified_members = 101, {}, set()
    job._cleanup_lock = threading.Lock()
    job.api = SimpleNamespace(kernel=kernel, error=lambda: OSError('Synthetic member API failure.'))

    class LeaderHandle:
        closed = False
        def Close(self):
            if not self.closed:
                self.closed = True
                events.append('leader-handle')

    def wait(*, timeout):
        assert 0 <= timeout <= 5 and state.members[41].signaled
        events.append(('wait', timeout))
        return process.returncode

    process = SimpleNamespace(
        _carr_job=job, _handle=LeaderHandle(), args=['synthetic-owned-worker'],
        returncode=0 if exited else None, wait=wait)
    process.poll = lambda: process.returncode
    process.kill = lambda: pytest.fail('Cleanup must not kill a bare leader PID.')
    state.add, state.kernel, state.job, state.process = add, kernel, job, process
    state.events, state.by_handle = events, by_handle
    monkeypatch.setattr(ctypes, 'get_last_error', lambda: state.error, raising=False)
    monkeypatch.setattr(ctypes, 'WinError', lambda code: OSError(code, 'Synthetic Windows API failure.'), raising=False)
    monkeypatch.setattr(time, 'monotonic', lambda: state.now)
    def sleep(seconds):
        assert 0 <= seconds <= .02
        events.append(('sleep', seconds))
        state.now += seconds
    monkeypatch.setattr(time, 'sleep', sleep)
    return state


@pytest.mark.parametrize('exited', [False, True])
def test_windows_stop_closes_owned_job_even_after_helper_exit(monkeypatch, exited):
    from carr_library.audio import recording_process

    monkeypatch.setattr(engines, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(recording_process, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(engines.subprocess, 'run',
                        lambda *args, **kwargs: pytest.fail('Cleanup must not launch a PID-based tree killer.'))
    with monkeypatch.context() as clock:
        state = _settlement_fixture(clock, exited=exited)
        state.accounting = iter((1, 0))
        engines._stop(state.process)
    assert state.events == [
        ('inventory', (41, 42)), ('open-member', 41), ('open-member', 42),
        ('membership', 201, True), ('member-wait', 201, 0),
        *([] if exited else [('terminate-member', 201)]),
        ('membership', 202, True), ('member-wait', 202, 0), ('terminate-member', 202),
        ('member-wait', 201, 5000), ('close-member', 201),
        ('member-wait', 202, 5000), ('close-member', 202),
        ('wait', 5), 'leader-handle', ('inventory', ()), ('active-processes', 1),
        ('inventory', ()), ('sleep', .02), ('inventory', ()),
        ('active-processes', 0), ('close-job', 101)]
    assert state.job.handle is None and not state.job._members
    assert state.process.returncode == (0 if exited else 1)


@pytest.mark.parametrize('failure', ['reader', 'writer'])
def test_stream_thread_start_failure_stops_actual_worker(tmp_path, monkeypatch, failure):
    original_thread, original_start = engines.threading.Thread, engines._start_process
    processes = []

    def thread(*args, **kwargs):
        result = original_thread(*args, **kwargs)
        if failure in kwargs['name']:
            def fail():
                raise RuntimeError('thread startup failure')
            result.start = fail
        return result

    def launch(*args, **kwargs):
        result = original_start(*args, **kwargs)
        processes.append(result)
        return result

    monkeypatch.setattr(engines.threading, 'Thread', thread)
    monkeypatch.setattr(engines, '_start_process', launch)
    engine = object.__new__(engines.DordiaiVoicesEngine)
    engine.manifest = SimpleNamespace(root=tmp_path)
    engine.timeout = 5
    try:
        with pytest.raises(RuntimeError, match='thread startup failure'):
            engine._stream([str(Path(sys.executable).resolve()), '-I', '-c', 'import time;time.sleep(30)'],
                           {'text': 'Synthetic startup failure'}, tmp_path / 'discard.wav', lambda: False)
        assert len(processes) == 1
        assert processes[0].poll() is not None, 'Failed thread startup leaked the actual worker.'
        assert processes[0].stdin.closed and processes[0].stdout.closed
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            for stream in (process.stdin, process.stdout):
                if stream and not stream.closed:
                    stream.close()


@pytest.mark.skipif(os.name != 'nt', reason='Requires native Windows process handles.')
@pytest.mark.parametrize('boundary', ['run', 'dordiai_stream'])
def test_windows_cancellation_stops_descendant_after_its_helper_exits(tmp_path, monkeypatch, boundary):
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
    kernel.TerminateProcess.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    synchronize, process_terminate = 0x00100000, 0x0001
    wait_object, wait_timeout = 0, 0x00000102
    record = tmp_path / 'windows-child.json'
    code = '''
import json, subprocess, sys
from pathlib import Path
child = subprocess.Popen(
    [sys.executable, '-I', '-c', 'import time;time.sleep(30)'],
    stdout=sys.stdout, stderr=sys.stderr,
    creationflags=subprocess.CREATE_NO_WINDOW)
record = Path(sys.argv[1])
stage = record.with_suffix('.tmp')
stage.write_text(json.dumps({'pid': child.pid}), encoding='utf-8')
stage.replace(record)
'''
    started = []
    original_start = engines._start_process
    child_handle = None

    def launch(*args, **kwargs):
        process = original_start(*args, **kwargs)
        started.append(process)
        return process

    def cancelled():
        nonlocal child_handle
        if not started or not record.exists():
            return False
        if child_handle is None:
            pid = json.loads(record.read_text(encoding='utf-8'))['pid']
            child_handle = kernel.OpenProcess(synchronize | process_terminate, False, pid)
            if not child_handle:
                raise ctypes.WinError(ctypes.get_last_error())
        if started[0].poll() is None:
            return False
        assert kernel.WaitForSingleObject(child_handle, 0) == wait_timeout, \
            'The fixture descendant must still be alive when cancellation begins.'
        return True

    monkeypatch.setattr(engines, '_start_process', launch)
    try:
        command = [Path(sys.executable).resolve(), '-I', '-c', code, record]
        with pytest.raises(InterruptedError):
            if boundary == 'run':
                engines._run(command, cancelled=cancelled, timeout=10)
            else:
                engine = object.__new__(engines.DordiaiVoicesEngine)
                engine.manifest = SimpleNamespace(root=tmp_path)
                engine.timeout = 10
                engine._stream([str(item) for item in command], {'text': 'Synthetic cleanup test'},
                               tmp_path / 'discard.wav', cancelled)
        assert child_handle and started[0].poll() is not None
        assert kernel.WaitForSingleObject(child_handle, 0) == wait_object, \
            'Cancellation left the exited Windows helper\'s owned descendant alive.'
    finally:
        if child_handle:
            try:
                if kernel.WaitForSingleObject(child_handle, 0) == wait_timeout:
                    terminated = kernel.TerminateProcess(child_handle, 1)
                    if not terminated and kernel.WaitForSingleObject(child_handle, 0) != wait_object:
                        raise ctypes.WinError(ctypes.get_last_error())
                    assert kernel.WaitForSingleObject(child_handle, 5000) == wait_object
            finally:
                kernel.CloseHandle(child_handle)


@pytest.mark.skipif(os.name != 'nt', reason='Requires actual concurrent Windows processes.')
def test_native_concurrent_unrelated_process_survives_owned_cancellation(tmp_path, monkeypatch):
    assigned, release, cancelled = threading.Event(), threading.Event(), threading.Event()
    original_assign = module._Job.assign
    outcomes = []
    unrelated = None

    def pause_assignment(self, process):
        original_assign(self, process)
        assigned.set()
        if not release.wait(10):
            raise TimeoutError('Native test did not release suspended launch.')

    monkeypatch.setattr(module._Job, 'assign', pause_assignment)

    def run():
        try:
            engines._run([Path(sys.executable).resolve(), '-I', '-c', 'import time;time.sleep(30)'],
                         cancelled=cancelled.is_set, timeout=20)
        except BaseException as error:
            outcomes.append(error)

    worker = threading.Thread(target=run)
    worker.start()
    try:
        assert assigned.wait(10)
        marker = tmp_path / 'unrelated-ready.txt'
        code = 'from pathlib import Path;import sys,time;Path(sys.argv[1]).write_text("ready");time.sleep(30)'
        unrelated = subprocess.Popen([sys.executable, '-I', '-c', code, str(marker)],
                                     creationflags=subprocess.CREATE_NO_WINDOW)
        deadline = time.monotonic() + 5
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(.02)
        assert marker.exists(), 'An unrelated concurrent process was suspended or captured.'
        release.set()
        cancelled.set()
        worker.join(10)
        assert not worker.is_alive()
        assert len(outcomes) == 1 and isinstance(outcomes[0], InterruptedError)
        assert unrelated.poll() is None, 'Owned cancellation terminated an unrelated process.'
    finally:
        release.set()
        cancelled.set()
        worker.join(10)
        if unrelated is not None:
            if unrelated.poll() is None:
                unrelated.kill()
            unrelated.wait(timeout=5)
            unrelated._handle.Close()


def test_owned_member_settlement_waits_for_original_handles_after_accounting_zero(monkeypatch):
    with monkeypatch.context() as clock:
        state = _settlement_fixture(clock)
        native_wait = state.kernel.WaitForSingleObject
        witnesses = []
        def wait(handle, milliseconds):
            if milliseconds:
                assert not any(member.listed for member in state.members.values())
                assert not state.by_handle(handle).signaled
                witnesses.append(handle)
            return native_wait(handle, milliseconds)
        state.kernel.WaitForSingleObject = wait
        assert module.settle_job(state.process)
    assert witnesses == [201, 202]
    assert all(member.signaled for member in state.members.values())
    assert state.closed == [201, 202, 101] and state.job.handle is None


def test_owned_member_settlement_rechecks_children_admitted_during_parent_stop(monkeypatch):
    with monkeypatch.context() as clock:
        state = _settlement_fixture(clock)
        native_terminate = state.kernel.TerminateProcess
        def terminate(handle, code):
            if handle == 201:
                state.add(43, 203)
            return native_terminate(handle, code)
        state.kernel.TerminateProcess = terminate
        assert module.settle_job(state.process)
    assert state.events.index(('terminate-member', 201)) < state.events.index(('open-member', 43))
    assert ('membership', 203, True) in state.events
    assert ('terminate-member', 203) in state.events
    assert all(member.signaled for member in state.members.values())
    assert state.closed == [201, 202, 203, 101]


def test_owned_member_settlement_never_terminates_a_foreign_reused_pid(monkeypatch):
    with monkeypatch.context() as clock:
        state = _settlement_fixture(clock)
        state.add(43, 203)
        native_open = state.kernel.OpenProcess
        def open_process(access, inherit, pid):
            handle = native_open(access, inherit, pid)
            if pid == 43:
                # The original listed identity vanished before OpenProcess;
                # the returned handle belongs to a different, foreign process.
                state.members[pid].belongs = False
                state.members[pid].listed = False
            return handle
        state.kernel.OpenProcess = open_process
        assert module.settle_job(state.process)
    assert ('membership', 203, False) in state.events
    assert ('close-member', 203) in state.events
    assert not any(event in state.events for event in [
        ('terminate-member', 203), ('member-wait', 203, 0), ('member-wait', 203, 5000)])
    assert not state.members[43].signaled
    assert state.members[41].signaled and state.members[42].signaled


@pytest.mark.parametrize('boundary', [
    'growth', 'count-over-capacity', 'duplicate-pid', 'zero-pid', 'too-many-members', 'growth-deadline'])
def test_owned_member_inventory_enforces_complete_bounded_identity_reads(monkeypatch, boundary):
    with monkeypatch.context() as clock:
        state = _settlement_fixture(clock)
        if boundary == 'growth':
            for pid in range(43, 58):
                state.add(pid, 300 + pid)
            assert state.job._process_ids(15.0, state.process.args, 5) == tuple(range(41, 58))
            assert state.inventory_calls == 2
        else:
            queries = []
            def query(handle, kind, pointer, size, returned):
                assert handle == 101 and kind == 3 and returned is None
                queries.append(size)
                header = ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint32))
                if boundary == 'count-over-capacity':
                    header[0], header[1] = 17, 17
                    return 1
                if boundary in ('too-many-members', 'growth-deadline'):
                    header[0], header[1] = (65537 if boundary == 'too-many-members' else 17), 0
                    state.error = 234
                    if boundary == 'growth-deadline':
                        state.now = 15.0
                    return 0
                values = (ctypes.c_size_t * 2).from_address(ctypes.addressof(pointer) + 8)
                header[0], header[1] = 2, 2
                values[0], values[1] = (41, 41) if boundary == 'duplicate-pid' else (0, 42)
                return 1
            state.kernel.QueryInformationJobObject = query
            error = subprocess.TimeoutExpired if boundary == 'growth-deadline' else RuntimeError
            with pytest.raises(error):
                state.job._process_ids(15.0, state.process.args, 5)
            assert len(queries) == 1
        assert state.job.handle == 101 and state.closed == [] and not state.job._members
        assert not any(event[0] == 'open-member' for event in state.events)


@pytest.mark.parametrize('failure', ['membership', 'wait-error', 'wait-timeout', 'member-close'])
def test_owned_member_failure_retains_original_identity_for_same_owner_retry(monkeypatch, failure):
    with monkeypatch.context() as clock:
        state = _settlement_fixture(clock)
        membership = state.kernel.IsProcessInJob
        wait = state.kernel.WaitForSingleObject
        close = state.kernel.CloseHandle
        refusing = True
        def selected_membership(handle, job, pointer):
            if refusing and failure == 'membership':
                return 0
            return membership(handle, job, pointer)
        def selected_wait(handle, milliseconds):
            if refusing and failure == 'wait-error':
                return 0xffffffff
            if refusing and failure == 'wait-timeout' and milliseconds:
                return 0x102
            return wait(handle, milliseconds)
        def selected_close(handle):
            if refusing and failure == 'member-close' and handle != 101:
                return 0
            return close(handle)
        state.kernel.IsProcessInJob = selected_membership
        state.kernel.WaitForSingleObject = selected_wait
        state.kernel.CloseHandle = selected_close
        error = subprocess.TimeoutExpired if failure == 'wait-timeout' else OSError
        with pytest.raises(error):
            module.settle_job(state.process)
        assert state.job.handle == 101 and state.job._members == {41: 201, 42: 202}
        assert 101 not in state.closed and not state.process._handle.closed
        assert state.job._cleanup_lock.acquire(blocking=False)
        state.job._cleanup_lock.release()
        refusing = False
        assert module.settle_job(state.process)
    assert state.events.count(('open-member', 41)) == state.events.count(('open-member', 42)) == 1
    assert state.closed == [201, 202, 101]
    assert all(member.signaled for member in state.members.values())
    assert not state.job._members and not state.job._verified_members and state.job.handle is None


@pytest.mark.parametrize('boundary', ['vanished', 'still-listed', 'access-denied'])
def test_owned_member_open_refusal_requires_fresh_exact_job_disappearance(monkeypatch, boundary):
    with monkeypatch.context() as clock:
        state = _settlement_fixture(clock)
        state.members[41].listed = False
        state.members[41].signaled = True
        state.process.returncode = 0
        def open_process(access, inherit, pid):
            assert access == 0x00101001 and inherit is False and pid == 42
            state.error = 5 if boundary == 'access-denied' else 87
            if boundary == 'vanished':
                state.members[42].listed = False
                state.members[42].signaled = True
            return 0
        state.kernel.OpenProcess = open_process
        if boundary == 'vanished':
            assert module.settle_job(state.process)
            assert state.inventory_calls == 3
            assert state.closed == [101]
        else:
            with pytest.raises(OSError):
                module.settle_job(state.process)
            assert state.job.handle == 101 and state.closed == []
            assert state.inventory_calls == (2 if boundary == 'still-listed' else 1)
        assert not state.job._members
        assert not any(event[0] == 'terminate-member' for event in state.events)


def test_owned_member_access_denied_termination_does_not_replace_handle_wait(monkeypatch):
    with monkeypatch.context() as clock:
        state = _settlement_fixture(clock)
        original_wait = state.kernel.WaitForSingleObject
        def terminate(handle, code):
            assert code == 1
            state.error = 5
            state.by_handle(handle).listed = False
            return 0
        state.kernel.TerminateProcess = terminate
        with pytest.raises(subprocess.TimeoutExpired):
            module.settle_job(state.process)
        assert state.job.handle == 101 and state.job._members == {41: 201, 42: 202}
        assert state.closed == []
        # The same observed identities later complete; no PID reopen is allowed.
        for member in state.members.values():
            member.signaled = True
        state.process.returncode = 1
        assert state.kernel.WaitForSingleObject is original_wait
        assert module.settle_job(state.process)
    assert state.events.count(('open-member', 41)) == state.events.count(('open-member', 42)) == 1
    assert state.closed == [201, 202, 101] and state.job.handle is None


def test_owned_member_retained_handle_cap_refuses_without_dropping_owners(monkeypatch):
    with monkeypatch.context() as clock:
        state = _settlement_fixture(clock)
        retained = {pid: 100000 + pid for pid in range(1000, 66536)}
        state.job._members.update(retained)
        with pytest.raises(RuntimeError, match='retained process identities'):
            state.job._capture_members(15.0, state.process.args, 5)
        assert state.job._members == retained and len(state.job._members) == 65536
        assert state.job.handle == 101 and state.closed == []
        assert not any(event[0] == 'open-member' for event in state.events)


def test_owned_member_concurrent_cleanup_refuses_without_touching_retained_state(monkeypatch):
    with monkeypatch.context() as clock:
        state = _settlement_fixture(clock)
        assert state.job._cleanup_lock.acquire(blocking=False)
        try:
            with pytest.raises(RuntimeError, match='already in progress'):
                module.settle_job(state.process)
            assert state.events == [] and state.job.handle == 101
        finally:
            state.job._cleanup_lock.release()
        assert module.settle_job(state.process)
    assert state.closed == [201, 202, 101]
