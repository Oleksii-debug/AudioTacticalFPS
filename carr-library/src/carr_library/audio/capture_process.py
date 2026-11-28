"""Compatibility adapters to the existing capture/engine process owner.

New feature callers share recording_process.run_process, current retained
cleanup, and the suspended Windows/private POSIX launcher. No second process
supervisor, thread reader, policy or publication implementation is installed.
"""
from pathlib import Path
import subprocess

from .jobs import RenderCancelled as AudioCancelled
from .recording_process import ProcessResult, native_audio_environment, run_process
from .engines import _start_process
from .cleanup import wait_for_cleanup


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
    from .cleanup import AudioCleanupPending
    try:
        return _start_process(args, cwd=cwd, env=native_audio_environment(env),
            stdin=subprocess.PIPE if stdin_pipe else (
                subprocess.DEVNULL if stdin_file is None else stdin_file),
            stdout=stdout, stderr=stderr, shell=False)
    except AudioCleanupPending as error:
        # A retained admission failure must settle before borrowed caller
        # streams or staging scopes are allowed to unwind.
        wait_for_cleanup(error)
        if isinstance(error.__cause__, (KeyboardInterrupt, SystemExit)):
            raise error.__cause__
        raise


def stop_owned_process(process):
    """Reuse the existing full-family settlement and retained-cleanup boundary."""
    # The existing ingestion owner adds an exact POSIX group-quiescence check
    # to the shared Windows job/recording-process owner. Import only at use;
    # the installer's private windows_job/cleanup closure remains independent.
    from ..ingest.worker import _stop
    return _stop(process)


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
