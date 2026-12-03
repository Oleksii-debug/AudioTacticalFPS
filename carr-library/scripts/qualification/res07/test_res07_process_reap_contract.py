"""A reviewed direct child must be reaped without an unbounded wait call."""
import subprocess
import sys

import pytest
import score_video_observation as video


@pytest.mark.parametrize('code,exception', [('raise SystemExit(3)', ValueError),
    ('import sys; sys.stderr.write("error")', ValueError),
    ('import time; time.sleep(2)', TimeoutError),
    ('import sys; sys.stdout.buffer.write(b"ok")', None)])
def test_direct_child_cleanup_uses_bounded_wait(monkeypatch, code, exception):
    waits = []
    original = subprocess.Popen

    class Recorder(original):
        def wait(self, timeout=None):
            waits.append(timeout)
            # Still perform real process waiting; record the timeout contract.
            return super().wait(timeout=timeout)

    monkeypatch.setattr(video.subprocess, 'Popen', Recorder)
    if exception is TimeoutError:
        monkeypatch.setattr(video, 'PROCESS_TIMEOUT', .15)
    command = [sys.executable, '-c', code]
    if exception:
        with pytest.raises(exception):
            video._run(command, lambda: False, 'test child')
    else:
        assert video._run(command, lambda: False, 'test child') == b'ok'
    assert waits and all(t is not None and 0 <= t <= 5 for t in waits)
