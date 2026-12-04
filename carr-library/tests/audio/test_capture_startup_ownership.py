"""Real child ownership when the first post-launch operation fails.

The child is synthetic Python. Windows owned mode uses the actual JobProcess;
the test guard independently reaps every captured child even on the unfixed
baseline. No audio driver, model or application installation is involved.
"""
import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace

import pytest
from filelock import FileLock, Timeout

from carr_library.audio import capture_process as process
from carr_library.audio import windows_job
from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
from carr_library.audio.cleanup import retained_state_lock


PYTHON = str(Path(sys.executable).resolve())
COMMAND = [PYTHON, '-I', '-B', '-X', 'utf8', '-c', 'import time;time.sleep(30)']


def _track_launch(monkeypatch, *, owned, decorate=None):
    target, name = ((windows_job, 'JobProcess') if owned and os.name == 'nt'
                    else (process.subprocess, 'Popen'))
    constructor = getattr(target, name)
    tracked = SimpleNamespace(children=[], pipes=[], close=process._close_owned_family)

    def launch(*args, **options):
        child = constructor(*args, **options)
        tracked.children.append(child)
        tracked.pipes.extend(pipe for pipe in (child.stdin, child.stdout, child.stderr)
                             if pipe is not None)
        if decorate is not None:
            decorate(child)
        return child

    monkeypatch.setattr(target, name, launch)
    return tracked


def _fail_first_post_launch_clock(monkeypatch, tracked, first):
    observed = []
    clock = time.monotonic

    def monotonic():
        if tracked.children and not observed:
            child = tracked.children[-1]
            assert child.poll() is None, 'The injected failure must follow a real live child.'
            observed.append(child.pid)
            raise first
        return clock()

    # Do not replace the shared time module used by pytest, Popen or JobProcess.
    monkeypatch.setattr(process, 'time', SimpleNamespace(monotonic=monotonic, sleep=time.sleep))
    return observed


def _last_cleanup(tracked, *, owned):
    """Independent test ownership, including an unfixed runner's leaked child."""
    try:
        for child in tracked.children:
            if owned:
                tracked.close(child)
            else:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=5)
    finally:
        # These are the original real streams, never a fault-injection wrapper.
        for pipe in tracked.pipes:
            pipe.close()


def _run(*, owned):
    return process.run_process(
        COMMAND, owned_tree=owned, stop_requested=lambda: False,
        budget=AudioBudget(timeout=15, reserve_disk_bytes=0))


@pytest.mark.parametrize('owned', [False, True], ids=['ordinary-child', 'owned-family'])
@pytest.mark.parametrize('error_type', [RuntimeError, KeyboardInterrupt], ids=['error', 'interrupt'])
def test_first_post_launch_failure_reaps_child_and_closes_pipes(monkeypatch, owned, error_type):
    tracked = _track_launch(monkeypatch, owned=owned)
    first = error_type('injected initial clock failure')
    observed = _fail_first_post_launch_clock(monkeypatch, tracked, first)
    try:
        with pytest.raises(error_type) as caught:
            _run(owned=owned)
        assert caught.value is first
        assert observed == [tracked.children[0].pid]
        assert len(tracked.children) == 1
        assert tracked.children[0].poll() is not None, 'The runner released an actual live child.'
        assert len(tracked.pipes) == 3 and all(pipe.closed for pipe in tracked.pipes)
        if owned:
            assert tracked.children[0]._carr_family_quiescent is True
    finally:
        _last_cleanup(tracked, owned=owned)


def test_post_launch_pending_cleanup_retains_first_error_streams_and_native_lock(tmp_path, monkeypatch):
    tracked = _track_launch(monkeypatch, owned=True)
    first = RuntimeError('injected initial clock failure')
    observed = _fail_first_post_launch_clock(monkeypatch, tracked, first)
    allowed, attempted, released = threading.Event(), threading.Event(), threading.Event()
    pending = None

    def defer(child):
        attempted.set()
        if not allowed.is_set():
            raise OSError('injected unconfirmed family cleanup')
        return tracked.close(child)

    monkeypatch.setattr(process, '_close_owned_family', defer)
    try:
        with pytest.raises(AudioCleanupPending) as caught:
            with retained_state_lock(tmp_path, 'startup'):
                _run(owned=True)
        pending = caught.value
        assert pending.__cause__ is first
        assert any('unconfirmed family cleanup' in note for note in first.__notes__)
        assert attempted.is_set() and observed == [tracked.children[0].pid]
        assert not pending.cleanup_owner.quiescent_event.is_set()
        assert tracked.children[0].poll() is None
        assert all(not pipe.closed for pipe in tracked.pipes)
        with pytest.raises(Timeout):
            FileLock(tmp_path / '.startup.lock', timeout=0).acquire()
        # The native completion event precedes callbacks. Wait for our last
        # callback too, so pipe and lock assertions do not race that boundary.
        pending.cleanup_owner.add_quiescent_callback(released.set)
        allowed.set()
        assert pending.cleanup_owner.quiescent_event.wait(10)
        assert released.wait(10)
        assert tracked.children[0].poll() is not None
        assert all(pipe.closed for pipe in tracked.pipes)
        with FileLock(tmp_path / '.startup.lock', timeout=0):
            pass
    finally:
        allowed.set()
        try:
            if pending is not None:
                process.wait_for_cleanup(pending)
        finally:
            _last_cleanup(tracked, owned=True)


def test_post_launch_stream_cleanup_failure_keeps_first_error_and_closes_other_pipe(monkeypatch):
    close_error = OSError('injected stdout close failure')

    class CloseFailure:
        def __init__(self, stream):
            self.stream = stream

        def close(self):
            self.stream.close()
            raise close_error

        def __getattr__(self, name):
            return getattr(self.stream, name)

    def decorate(child):
        child.stdout = CloseFailure(child.stdout)

    tracked = _track_launch(monkeypatch, owned=False, decorate=decorate)
    first = RuntimeError('injected initial clock failure')
    observed = _fail_first_post_launch_clock(monkeypatch, tracked, first)
    try:
        with pytest.raises(RuntimeError) as caught:
            _run(owned=False)
        assert caught.value is first
        assert observed == [tracked.children[0].pid]
        assert tracked.children[0].poll() is not None
        assert len(tracked.pipes) == 3 and all(pipe.closed for pipe in tracked.pipes)
        assert any('injected stdout close failure' in note for note in first.__notes__)
    finally:
        _last_cleanup(tracked, owned=False)


@pytest.mark.parametrize('boundary', ['construct', 'start'])
@pytest.mark.parametrize('first_type', [OSError, KeyboardInterrupt])
def test_real_windows_constructor_retains_created_job_through_retry_admission_interrupt(
        tmp_path, monkeypatch, boundary, first_type):
    """Windows runs the real constructor; other systems prove its native refusal."""
    from carr_library.audio import cleanup

    first = first_type('first post-CreateProcess stream-open failure')
    admission = (SystemExit if first_type is KeyboardInterrupt else KeyboardInterrupt)(
        'retry admission interrupted before constructor returned')
    close_failure = OSError('first native cleanup attempt deliberately refused')
    actual_close = windows_job.JobProcess.close
    children, owners, fdopens, close_calls = [], [], [], []
    input_path = tmp_path / 'source.bin'
    input_path.write_bytes(b'exact retained constructor input')
    lock_path = tmp_path / 'constructor.lock'

    def worker(*, target, name, daemon):
        assert name == 'audio-cleanup' and daemon is True
        owner = target.__self__
        owners.append(owner)
        with cleanup._RETAINED_LOCK:
            assert owner in cleanup._RETAINED
        assert len(children) == 1 and owner._attempt.__self__ is children[0]
        if boundary == 'construct':
            raise admission

        def start():
            raise admission

        return SimpleNamespace(start=start)

    class LocalOs:
        # This replaces only the module-local fdopen seam after real native
        # creation; all actual native handles, pipes and process APIs remain.
        def __getattr__(self, name):
            return getattr(os, name)

        def fdopen(self, descriptor, mode):
            fdopens.append((descriptor, mode))
            assert mode == 'rb' and not children
            raise first

    monkeypatch.setattr(cleanup, 'threading', SimpleNamespace(
        Lock=threading.Lock, Event=threading.Event, Thread=worker))
    monkeypatch.setattr(windows_job, 'os', LocalOs())
    with input_path.open('rb') as incoming, (tmp_path / 'stderr.bin').open('w+b') as diagnostic, \
            FileLock(lock_path, timeout=0, thread_local=False):
        if os.name != 'nt':
            # No substituted backend and no skipped Windows assertion. The
            # native-only constructor rejects before any process or worker.
            with pytest.raises(RuntimeError, match='native Windows'):
                windows_job.JobProcess(
                    COMMAND, stdin_file=incoming, stderr=diagnostic)
            assert children == owners == fdopens == close_calls == []
            assert not incoming.closed and not diagnostic.closed
            return

        def close(child):
            if not children:
                children.append(child)
            assert children == [child]
            assert not incoming.closed and not diagnostic.closed
            with pytest.raises(Timeout):
                FileLock(lock_path, timeout=0).acquire()
            close_calls.append(child.pid)
            if len(close_calls) == 1:
                assert child.poll() is None and child._process.hProcess and child._job
                raise close_failure
            return actual_close(child)

        monkeypatch.setattr(windows_job.JobProcess, 'close', close)
        try:
            caught = None
            try:
                process.start_owned_process(
                    COMMAND, stdin_file=incoming, stderr=diagnostic)
            except BaseException as error:
                caught = error
            assert caught is first, 'Constructor return escaped with the later admission error.'
            assert len(children) == len(owners) == len(fdopens) == 1
            child, owner = children[0], owners[0]
            assert close_calls == [child.pid, child.pid]
            assert owner.quiescent and owner.admission_error is admission
            assert owner._attempt.__self__ is child
            assert child.returncode is not None and child._job is None
            assert not child._process.hProcess and not child._process.hThread and not child._members
            assert not incoming.closed and not diagnostic.closed
            assert any(type(admission).__name__ in note for note in first.__notes__)
        finally:
            # Independent access to this exact constructed object remains even
            # if an unfixed constructor never returns it to the public caller.
            for child in children:
                assert actual_close(child) is True
            for owner in owners:
                assert owner.close() is True
    assert incoming.closed and diagnostic.closed
    with FileLock(lock_path, timeout=0):
        pass
