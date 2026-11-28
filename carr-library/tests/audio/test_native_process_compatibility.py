"""Compatibility uses the existing launcher and preserves private helper ownership."""
import ctypes
import importlib.util
import io
from pathlib import Path
import subprocess
import sys
import types

import pytest

from carr_library.audio import capture_process, capture_types, cleanup, jobs, recording_process
from carr_library.audio import windows_job, windows_process


def test_capture_compatibility_reuses_current_public_errors_and_runner():
    assert capture_types.AudioCancelled is jobs.RenderCancelled
    assert capture_types.AudioCleanupPending is cleanup.AudioCleanupPending
    assert capture_process.run_process is recording_process.run_process
    assert capture_process.ProcessResult is recording_process.ProcessResult


@pytest.mark.parametrize('stdin_pipe', [False, True])
def test_start_compatibility_uses_one_existing_launcher(monkeypatch, tmp_path, stdin_pipe):
    calls = []
    sentinel = object()
    def launch(args, **kwargs):
        calls.append((args, kwargs))
        return sentinel
    monkeypatch.setattr(capture_process, '_start_process', launch)
    executable = str(tmp_path / 'selected-python.exe')
    result = capture_process.start_owned_process([executable, '-I'], stdin_pipe=stdin_pipe,
        env={'FFREPORT': 'foreign', 'CARR_TEST': 'retained'}, cwd=tmp_path)
    assert result is sentinel and len(calls) == 1
    args, options = calls[0]
    assert args == [executable, '-I'] and options['cwd'] == tmp_path
    assert options['env'] == {'CARR_TEST': 'retained'}
    assert options['shell'] is False
    assert options['stdin'] == (subprocess.PIPE if stdin_pipe else subprocess.DEVNULL)


@pytest.mark.parametrize('arguments', [
    ([], {}), (['relative.exe'], {}), ([None], {}),
    (['/selected/python'], {'stdin_pipe': 1}),
    (['/selected/python'], {'stdin_pipe': True, 'stdin_file': object()}),
])
def test_start_compatibility_rejects_invalid_launch_before_owner(monkeypatch, arguments):
    monkeypatch.setattr(capture_process, '_start_process',
                        lambda *args, **kwargs: pytest.fail('invalid launch reached owner'))
    args, options = arguments
    with pytest.raises(ValueError):
        capture_process.start_owned_process(args, **options)


def test_explicit_regular_streams_stay_caller_owned(tmp_path):
    source = tmp_path / 'input.bin'
    source.write_bytes(b'input')
    output = tmp_path / 'output.bin'
    with source.open('rb') as reader, output.open('wb') as writer:
        assert windows_job._stream(reader, input_stream=True) == reader.fileno()
        assert windows_job._stream(writer) == writer.fileno()
        assert not reader.closed and not writer.closed
        with pytest.raises(ValueError):
            windows_job._stream(writer, input_stream=True)
        with pytest.raises(ValueError):
            windows_job._stream(reader)
    with pytest.raises(ValueError):
        windows_job._stream(io.BytesIO())


def test_installer_helper_closure_imports_without_application(tmp_path):
    import carr_library.audio
    root = Path(carr_library.audio.__file__).parent
    name = '_carr_selected_helper_closure'
    package = types.ModuleType(name)
    package.__path__ = [str(root)]
    sys.modules[name] = package
    try:
        loaded = {}
        for leaf in ('windows_process', 'windows_job', 'cleanup'):
            spec = importlib.util.spec_from_file_location(name + '.' + leaf, root / (leaf + '.py'))
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            loaded[leaf] = module
        assert issubclass(loaded['windows_job'].JobProcess,
                          loaded['windows_process'].WindowsJobProcess)
        assert loaded['cleanup'].AudioCleanupPending.__module__ == name + '.cleanup'
        assert set(key for key in sys.modules if key.startswith(name + '.')) == {
            name + '.windows_process', name + '.windows_job', name + '.cleanup'}
    finally:
        for key in tuple(sys.modules):
            if key == name or key.startswith(name + '.'):
                del sys.modules[key]


class _Call:
    def __init__(self, function):
        self.function = function
    def __call__(self, *args):
        return self.function(*args)


def _owned(events, *, query_ok=True, close_ok=True, active=(1, 0)):
    counts = iter(active)
    def query(handle, info_class, pointer, size, _):
        events.append('query')
        if not query_ok:
            return 0
        ctypes.cast(pointer, ctypes.POINTER(windows_process._Accounting)).contents.active_processes = next(counts)
        return 1
    kernel = types.SimpleNamespace(
        TerminateJobObject=_Call(lambda *args: events.append('terminate') or 1),
        QueryInformationJobObject=_Call(query),
        CloseHandle=_Call(lambda *args: events.append('close-job') or int(close_ok)))
    job = types.SimpleNamespace(handle=123, api=types.SimpleNamespace(kernel=kernel,
        error=lambda: OSError('native refusal')))
    return types.SimpleNamespace(args=['selected.exe'], _carr_job=job,
        wait=lambda **kwargs: events.append('wait'),
        _handle=types.SimpleNamespace(Close=lambda: events.append('close-leader')))


def _settlement_owned(events, *, query_ok=True, close_ok=True, active=(1, 0)):
    """Use the real private Job methods; mock only their native observations."""
    import threading
    process = _owned(events, query_ok=query_ok, close_ok=close_ok, active=active)
    kernel = process._carr_job.api.kernel
    original_query, original_close = kernel.QueryInformationJobObject, kernel.CloseHandle
    state = {'live': True, 'verified': False, 'terminated': False,
             'signaled': False, 'closed': False}

    def query(handle, kind, pointer, size, returned):
        assert handle == 123 and returned is None
        if kind == 1:
            assert state['closed'] and not process._carr_job._members
            return original_query(handle, kind, pointer, size, returned)
        assert kind == 3 and size == ctypes.sizeof(pointer)
        events.append('inventory')
        if not query_ok:
            return 0
        header = ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint32))
        header[0] = header[1] = int(state['live'])
        if state['live']:
            ctypes.c_size_t.from_buffer(pointer, 8).value = 4567
        return 1

    def open_member(access, inherit, pid):
        assert access == 0x00101001 and inherit is False and pid == 4567
        assert state['live'] and not state['closed']
        events.append('open-member')
        return 456

    def in_job(handle, job_handle, pointer):
        assert handle == 456 and job_handle == 123
        assert process._carr_job._members == {4567: 456}
        state['verified'] = True
        ctypes.cast(pointer, ctypes.POINTER(ctypes.c_int)).contents.value = 1
        events.append('member-in-job')
        return 1

    def wait_member(handle, milliseconds):
        assert handle == 456 and state['verified'] and not state['closed']
        assert 0 <= milliseconds <= 5000
        if state['signaled']:
            return 0
        if milliseconds == 0:
            events.append('member-poll')
            return 0x102
        assert state['terminated'] and not state['live']
        state['signaled'] = True
        events.append('member-signaled')
        return 0

    def terminate_member(handle, code):
        assert handle == 456 and code == 1 and state['verified']
        assert process._carr_job._verified_members == {4567}
        assert not state['signaled'] and not state['closed']
        state['terminated'], state['live'] = True, False
        events.append('terminate-member')
        return 1

    def close_handle(handle):
        if handle == 123:
            assert state['closed'] and not process._carr_job._members
            return original_close(handle)
        assert handle == 456 and state['signaled'] and not state['closed']
        state['closed'] = True
        events.append('close-member')
        return 1

    def no_bulk_termination(*args):
        pytest.fail('Normal settlement must wait on verified private-job handles.')

    kernel.QueryInformationJobObject = _Call(query)
    kernel.OpenProcess = _Call(open_member)
    kernel.IsProcessInJob = _Call(in_job)
    kernel.WaitForSingleObject = _Call(wait_member)
    kernel.TerminateProcess = _Call(terminate_member)
    kernel.CloseHandle = _Call(close_handle)
    kernel.TerminateJobObject = _Call(no_bulk_termination)
    job = object.__new__(windows_process._Job)
    job.handle, job._members, job._verified_members = 123, {}, set()
    job._cleanup_lock = threading.Lock()
    job.api = process._carr_job.api
    process._carr_job = job
    return process


def test_shared_job_settlement_waits_for_descendants_before_handle_close(monkeypatch):
    events = []
    process = _settlement_owned(events)
    monkeypatch.setattr('time.sleep', lambda seconds: None)
    assert windows_process.settle_job(process) is True
    assert events == [
        'inventory', 'open-member', 'member-in-job', 'member-poll',
        'terminate-member', 'member-signaled', 'close-member', 'wait',
        'close-leader', 'inventory', 'query', 'inventory', 'inventory',
        'query', 'close-job',
    ]
    assert process._carr_job.handle is None
    assert process._carr_job._members == {} and not process._carr_job._verified_members


@pytest.mark.parametrize('failure', ['query', 'close'])
def test_shared_job_failure_retains_native_handle_for_same_owner(failure, monkeypatch):
    events = []
    process = _settlement_owned(events, query_ok=failure != 'query', close_ok=failure != 'close', active=(0,))
    with monkeypatch.context() as native_errors:
        native_errors.setattr(ctypes, 'get_last_error', lambda: 123, raising=False)
        native_errors.setattr(ctypes, 'WinError', lambda code: OSError('native refusal'), raising=False)
        with pytest.raises(OSError, match='native refusal'):
            windows_process.settle_job(process)
    assert process._carr_job.handle == 123
    assert ('close-job' in events) == (failure == 'close')
    assert process._carr_job._members == {}


def test_capture_windows_settlement_delegates_to_shared_owner(monkeypatch):
    sentinel, calls = object(), []
    monkeypatch.setattr(recording_process, 'os', types.SimpleNamespace(name='nt'))
    monkeypatch.setattr(windows_process, 'settle_job', lambda process: calls.append(process) or True)
    assert recording_process._stop_owned(sentinel) is True
    assert calls == [sentinel]


def test_compatibility_close_releases_only_owned_pipes_after_settlement(monkeypatch):
    process = object.__new__(windows_job.JobProcess)
    import threading
    process._cleanup_lock = threading.Lock()
    process._carr_family_quiescent = False
    process.stdin, process.stdout, process.stderr = io.BytesIO(), io.BytesIO(), None
    events = []
    def settled(owner):
        assert owner is process and not owner.stdin.closed and not owner.stdout.closed
        events.append('settled')
        return True
    monkeypatch.setattr(windows_job, 'settle_job', settled)
    assert process.close() is True and process.close() is True
    assert events == ['settled'] and process.stdin.closed and process.stdout.closed
    process._child_created = False


def test_active_job_count_borrows_exact_native_owner_without_termination():
    events = []
    process = _owned(events, active=(3, 0))
    assert windows_process.active_job_processes(process) == 3
    assert windows_process.active_job_processes(process) == 0
    assert events == ['query', 'query'] and process._carr_job.handle == 123


@pytest.mark.parametrize('case', ['absent', 'closed'])
def test_active_job_count_refuses_missing_native_ownership(case):
    process = types.SimpleNamespace()
    if case == 'closed':
        process._carr_job = types.SimpleNamespace(handle=None)
    with pytest.raises(RuntimeError, match='open owned Windows job'):
        windows_process.active_job_processes(process)


def test_active_job_query_failure_preserves_handle_and_never_implies_quiescence():
    events = []
    process = _owned(events, query_ok=False)
    with pytest.raises(OSError, match='native refusal'):
        windows_process.active_job_processes(process)
    assert events == ['query'] and process._carr_job.handle == 123


def test_active_job_query_refuses_an_owner_replaced_during_observation():
    events = []
    process = _owned(events)
    def replaced(*args):
        process._carr_job.handle = 456
        return 1
    process._carr_job.api.kernel.QueryInformationJobObject = _Call(replaced)
    with pytest.raises(RuntimeError, match='changed during'):
        windows_process.active_job_processes(process)
    assert process._carr_job.handle == 456 and events == []
