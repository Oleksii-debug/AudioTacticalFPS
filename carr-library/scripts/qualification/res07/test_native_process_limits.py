"""Exercise the local media subprocess boundary with real child processes."""
import sys
import time

import pytest
import score_video_observation as video


def child(code, cancelled=lambda: False):
    return video._run([sys.executable, '-c', code], cancelled, 'Control process')


@pytest.mark.parametrize('size', [0, 1, 65536, 1048576])
def test_stdout_within_limit(size):
    assert child(f'import sys; sys.stdout.buffer.write(b"x" * {size})') == b'x' * size


@pytest.mark.parametrize('code', [
    'import sys,time; sys.stdout.buffer.write(b"x" * 1048577); sys.stdout.flush(); time.sleep(20)',
    'import sys,time; sys.stderr.write("decode failure"); sys.stderr.flush(); time.sleep(20)',
])
def test_output_violation_rejected_before_delayed_cancellation(code):
    start = time.monotonic()
    with pytest.raises(ValueError, match='unexpected output'):
        child(code, lambda: time.monotonic() - start > 2)


def test_both_pipes_large_fail_without_deadlock():
    code = ('import sys; sys.stderr.buffer.write(b"x" * 2097152); '
            'sys.stdout.buffer.write(b"y" * 2097152)')
    with pytest.raises(ValueError, match='unexpected output'):
        child(code)


def test_failed_exit_not_accepted():
    with pytest.raises(ValueError, match='failed'):
        child('raise SystemExit(4)')


def test_child_cancelled_and_reaped(monkeypatch):
    processes = []
    popen = video.subprocess.Popen
    def record(*args, **kwargs):
        proc = popen(*args, **kwargs)
        processes.append(proc)
        return proc
    monkeypatch.setattr(video.subprocess, 'Popen', record)
    start = time.monotonic()
    with pytest.raises(InterruptedError):
        child('import time; time.sleep(20)', lambda: time.monotonic() - start > .25)
    assert len(processes) == 1 and processes[0].poll() is not None


def test_deadline_kills_and_reaps(monkeypatch):
    processes = []
    popen = video.subprocess.Popen
    def record(*args, **kwargs):
        proc = popen(*args, **kwargs)
        processes.append(proc)
        return proc
    monkeypatch.setattr(video.subprocess, 'Popen', record)
    monkeypatch.setattr(video, 'PROCESS_TIMEOUT_SECONDS', .25, raising=False)
    # The fallback cancellation prevents a long-running regression if the
    # explicit deadline is not implemented.
    start = time.monotonic()
    with pytest.raises(TimeoutError):
        child('import time; time.sleep(20)', lambda: time.monotonic() - start > 2)
    assert len(processes) == 1 and processes[0].poll() is not None


def test_stdin_closed_for_unattended_process():
    assert child('import sys; sys.stdout.buffer.write(str(sys.stdin.read() == "").encode())') == b'True'
