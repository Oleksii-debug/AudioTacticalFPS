"""Compatibility adapters to the existing capture/engine process owner.

New feature callers share recording_process.run_process, current retained
cleanup, and the suspended Windows/private POSIX launcher. No second process
supervisor, thread reader, policy or publication implementation is installed.
"""
from pathlib import Path
import subprocess

from .cleanup import wait_for_cleanup
from .jobs import RenderCancelled as AudioCancelled
from .recording_process import (ProcessResult, native_audio_environment, run_process,
                                _stop_owned)
from .engines import _start_process


def start_owned_process(args, *, cwd=None, env=None, stdin_pipe=False,
                        stdin_file=None, stdout=subprocess.PIPE, stderr=subprocess.PIPE):
    from .windows_job import _stream
    if (not isinstance(args, (tuple, list)) or not args
            or any(type(item) is not str or '\x00' in item for item in args)
            or not Path(args[0]).is_absolute()):
        raise ValueError('Use an argument vector with an absolute local executable.')
    if type(stdin_pipe) is not bool or (stdin_pipe and stdin_file is not None):
        raise ValueError('Owned processes require one explicit stdin mode.')
    if stdin_file is not None:
        _stream(stdin_file, input_stream=True)
    for selected in (stdout, stderr):
        if type(selected) is int and selected in (subprocess.PIPE, subprocess.DEVNULL):
            continue
        _stream(selected)
    return _start_process(args, cwd=cwd, env=native_audio_environment(env),
        stdin=subprocess.PIPE if stdin_pipe else (
            subprocess.DEVNULL if stdin_file is None else stdin_file),
        stdout=stdout, stderr=stderr, shell=False)


def stop_owned_process(process):
    """Retain the caller's stage, streams and lease until its whole family stops."""
    try:
        return _stop_owned(process)
    except (Exception, KeyboardInterrupt, SystemExit) as exc:
        from .cleanup import pending_cleanup
        error = pending_cleanup(lambda: _stop_owned(process),
            message='Owned process cleanup is pending; operation resources remain reserved.')
        wait_for_cleanup(error)
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        return True


def publish_file(staged, destination, *, cancelled=lambda: False):
    """Use the existing independent no-replace audio publication boundary."""
    from .jobs import publish_noreplace, regular_file
    staged, destination = Path(staged), Path(destination)
    before = regular_file(staged)
    if before.st_nlink != 1:
        raise ValueError('Captured originals cannot have hard-link aliases.')
    def check():
        if cancelled():
            raise AudioCancelled('Audio operation cancelled before publication.')
        return False
    check()
    # This moves the closed stage; there is no intermediate hard-link alias.
    publish_noreplace(staged, destination, cancelled=check)
