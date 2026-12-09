"""Bounded progress and diagnostic receipts for the shared native worker."""
import subprocess
import sys
import threading

import pytest

from carr_library.audio import capture_process as capture
from carr_library.audio.capture_types import AudioBudget, AudioCancelled, AudioError


def run(code, **kwargs):
    return capture.run_process([sys.executable, '-c', code], **kwargs)


def test_progress_burst_is_not_a_diagnostic_overflow():
    values = []
    result = run("import os; os.write(1, b'out_time_us=1000000\\n'*130 + b'out_time_us=2000000\\n')",
                 progress=values.append, budget=AudioBudget(max_log_bytes=1024))
    assert result.returncode == 0 and result.stdout == b''
    assert values[-1] == 2


@pytest.mark.parametrize('size,newline', [(1025, True), (1025, False), (4097, False)])
def test_reject_oversized_progress_record(size, newline):
    with pytest.raises(AudioError, match='diagnostic output budget'):
        run(f'import os; os.write(1, b"x"*{size} + {bytes([10]) if newline else b""!r})',
            progress=lambda _: None)


def test_progress_final_record_without_newline():
    values = []
    run("import os; os.write(1,b'out_time_us=1750000')", progress=values.append)
    assert values[-1] == 1.75


@pytest.mark.parametrize('stream', ['stdout', 'stderr'])
def test_ordinary_diagnostics_still_bounded(stream):
    fd = 1 if stream == 'stdout' else 2
    with pytest.raises(AudioError, match='diagnostic output budget'):
        run(f'import os; os.write({fd}, b"x"*1025)', budget=AudioBudget(max_log_bytes=1024))


@pytest.mark.parametrize('stream', ['stdout', 'stderr'])
@pytest.mark.parametrize('failure', ['read', 'close'])
@pytest.mark.parametrize('allow_failure', [False, True])
def test_diagnostic_io_failure_is_not_success(monkeypatch, stream, failure, allow_failure):
    original = subprocess.Popen

    class FaultyPipe:
        def __init__(self, pipe):
            self.pipe = pipe

        def read1(self, size):
            if failure == 'read':
                raise OSError('private diagnostic path')
            return self.pipe.read1(size)

        def close(self):
            self.pipe.close()
            if failure == 'close':
                raise OSError('private diagnostic path')

    def popen(*args, **kwargs):
        child = original(*args, **kwargs)
        setattr(child, stream, FaultyPipe(getattr(child, stream)))
        return child

    monkeypatch.setattr(capture.subprocess, 'Popen', popen)
    with pytest.raises(AudioError, match='diagnostic stream') as error:
        run('pass', allow_failure=allow_failure)
    assert 'private diagnostic path' not in str(error.value)


def test_progress_update_during_callback_is_not_lost(monkeypatch, tmp_path):
    original = subprocess.Popen
    closed = threading.Event()
    release = tmp_path / 'release'
    values = []

    class NotifyingPipe:
        def __init__(self, pipe):
            self.pipe = pipe

        def read1(self, size):
            return self.pipe.read1(size)

        def close(self):
            self.pipe.close()
            closed.set()

    def popen(*args, **kwargs):
        child = original(*args, **kwargs)
        child.stdout = NotifyingPipe(child.stdout)
        return child

    monkeypatch.setattr(capture.subprocess, 'Popen', popen)
    code = ('import os,time,pathlib; os.write(1,b"out_time_us=1000000\\n"); '
            f'p=pathlib.Path({str(release)!r});\n'
            'while not p.exists(): time.sleep(.005)\n'
            'os.write(1,b"out_time_us=2000000\\n")')

    def progress(value):
        values.append(value)
        if value == 1:
            release.touch()
            assert closed.wait(5)

    run(code, progress=progress, budget=AudioBudget(timeout=10))
    assert values == [1, 2]


def test_prestart_cancel_has_priority():
    with pytest.raises(AudioCancelled):
        run('raise AssertionError("must not execute")', cancelled=lambda: True)


def test_normal_diagnostics_and_nonzero_exit():
    result = run('import sys; print("a"); print("b",file=sys.stderr); sys.exit(7)', allow_failure=True)
    assert result.returncode == 7
    assert result.stdout.strip() == b'a'
    assert result.stderr.strip() == b'b'
