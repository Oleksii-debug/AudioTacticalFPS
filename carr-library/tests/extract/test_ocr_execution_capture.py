"""Actual child-process checks for the shared native OCR execution boundary."""
from pathlib import Path
import subprocess
import sys
import time

import pytest

from carr_library.extract import ocr_process


LIMIT = 8192


@pytest.fixture
def processes(monkeypatch):
    """Record real children without replacing their execution or wait results."""
    launched = []
    popen = subprocess.Popen

    def track(*args, **kwargs):
        process = popen(*args, **kwargs)
        launched.append(process)
        return process

    monkeypatch.setattr(ocr_process.subprocess, 'Popen', track)
    yield launched
    assert all(process.poll() is not None for process in launched)


def run(code, root, remaining=lambda: 5):
    return ocr_process._execute([sys.executable, '-B', '-c', code], root, remaining)


@pytest.mark.parametrize('size', [0, 1, LIMIT - 1, LIMIT])
@pytest.mark.parametrize('status', [0, 7])
def test_exact_capture_and_nonzero_status(tmp_path, monkeypatch, processes, size, status):
    monkeypatch.setattr(ocr_process, '_MAX_OUTPUT', LIMIT)
    root = tmp_path / 'Бібліотека Žilina'
    root.mkdir()
    code = (f'import sys; sys.stdout.buffer.write(b"a" * {size}); '
            f'sys.stderr.buffer.write(b"b" * {size}); sys.exit({status})')
    if status:
        with pytest.raises(subprocess.CalledProcessError) as caught:
            run(code, root)
        assert caught.value.returncode == status
        assert caught.value.stdout == b'a' * size
        assert caught.value.stderr == b'b' * size
    else:
        result = run(code, root)
        assert result.returncode == 0
        assert result.stdout == b'a' * size
        assert result.stderr == b'b' * size
    assert len(processes) == 1
    assert not list(root.iterdir())


@pytest.mark.parametrize('stream', ['stdout', 'stderr', 'both'])
@pytest.mark.parametrize('size', [LIMIT + 1, LIMIT * 32])
@pytest.mark.parametrize('sleep', [0, 0.3])
def test_oversized_native_capture_is_never_returned(tmp_path, monkeypatch, processes,
                                                    stream, size, sleep):
    monkeypatch.setattr(ocr_process, '_MAX_OUTPUT', LIMIT)
    code = 'import sys,time; '
    for name in ('stdout', 'stderr') if stream == 'both' else (stream,):
        code += f'sys.{name}.buffer.write(b"x" * {size}); sys.{name}.flush(); '
    code += f'time.sleep({sleep})'
    with pytest.raises(ocr_process.OcrRuntimeError, match='output limit'):
        run(code, tmp_path)
    assert len(processes) == 1


@pytest.mark.parametrize('stream', ['stdout', 'stderr'])
def test_overflow_reaps_running_child_before_deadline(tmp_path, monkeypatch, processes, stream):
    monkeypatch.setattr(ocr_process, '_MAX_OUTPUT', LIMIT)
    code = (f'import sys,time; sys.{stream}.buffer.write(b"x" * {LIMIT + 1}); '
            f'sys.{stream}.flush(); time.sleep(4)')
    # The output failure must take precedence over a later process timeout.
    with pytest.raises(ocr_process.OcrRuntimeError, match='output limit'):
        run(code, tmp_path, remaining=lambda: 2)
    assert len(processes) == 1
    assert processes[0].poll() is not None


@pytest.mark.parametrize('signal', [InterruptedError, TimeoutError])
def test_running_child_preserves_control_signal_and_is_reaped(tmp_path, processes, signal):
    ready = tmp_path / 'ready'
    stop = signal('synthetic control signal')
    code = 'from pathlib import Path; import time; Path("ready").write_bytes(b"1"); time.sleep(0.7)'

    def remaining():
        if ready.exists():
            raise stop
        return 3

    with pytest.raises(signal) as caught:
        run(code, tmp_path, remaining)
    assert caught.value is stop
    assert ready.read_bytes() == b'1'
    assert len(processes) == 1
    assert processes[0].poll() is not None


def test_constant_budget_is_a_real_deadline(tmp_path, processes):
    with pytest.raises(subprocess.TimeoutExpired):
        run('import time; time.sleep(4)', tmp_path, remaining=lambda: 0.15)
    assert len(processes) == 1


def test_prelaunch_cancellation_does_not_start_child(tmp_path, processes):
    stop = InterruptedError('before launch')

    def remaining():
        raise stop

    with pytest.raises(InterruptedError) as caught:
        run('raise AssertionError("must not run")', tmp_path, remaining)
    assert caught.value is stop
    assert processes == []


@pytest.mark.parametrize('value', [True, 0, -1, float('nan'), float('inf'), None, 10**400])
def test_invalid_time_budget_does_not_start_child(tmp_path, processes, value):
    with pytest.raises(ocr_process.OcrRuntimeError, match='time budget'):
        run('raise AssertionError("must not run")', tmp_path, remaining=lambda: value)
    assert processes == []
