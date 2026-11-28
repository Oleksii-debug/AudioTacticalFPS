"""Compatibility surface for the current native Windows process owner.

The stdlib launcher in windows_process remains authoritative. This module is
also a closed three-file installer helper with windows_process and cleanup;
it imports no application configuration, models or alternate supervisor.
"""
from __future__ import annotations

import os
import stat
import subprocess
import threading

from .windows_process import WindowsJobProcess, settle_job


def _stream(value, *, input_stream=False):
    """Validate one explicit caller-owned regular binary stream, without closing it."""
    if ('b' not in str(getattr(value, 'mode', ''))
            or not all(callable(getattr(value, name, None)) for name in ('fileno', 'readable', 'writable', 'flush'))
            or getattr(value, 'closed', True)):
        raise ValueError('Select an open regular binary stream explicitly.')
    if input_stream:
        if not value.readable() or value.writable():
            raise ValueError('An owned child input stream must be read-only.')
    elif not value.writable():
        raise ValueError('An owned child output stream must be writable.')
    try:
        descriptor = value.fileno()
        if type(descriptor) is not int or descriptor < 0 or not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise ValueError('An owned child stream must refer to a regular file.')
    except (OSError, ValueError) as exc:
        raise ValueError('An owned child stream must refer to a regular file.') from exc
    value.flush()
    return descriptor


class JobProcess(WindowsJobProcess):
    """Keep the incoming explicit-stream API on the existing suspended launcher."""
    def __init__(self, args, *, cwd=None, env=None, stdin_pipe=False,
                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin_file=None):
        if (not isinstance(args, (tuple, list)) or not args
                or any(type(item) is not str or '\x00' in item for item in args)
                or not os.path.isabs(args[0])
                or len(subprocess.list2cmdline(args).encode('utf-16-le')) > 65534):
            raise ValueError('Use a bounded argument vector with an absolute local executable.')
        if type(stdin_pipe) is not bool or (stdin_pipe and stdin_file is not None):
            raise ValueError('Owned processes require one explicit stdin mode.')
        if stdin_file is not None:
            _stream(stdin_file, input_stream=True)
        for selected in (stdout, stderr):
            if type(selected) is int and selected in (subprocess.PIPE, subprocess.DEVNULL):
                continue
            _stream(selected)
        if os.name != 'nt':
            raise RuntimeError('Windows process jobs require native Windows.')
        self._cleanup_lock = threading.Lock()
        self._carr_family_quiescent = False
        super().__init__(args, cwd=cwd, env=env, shell=False,
            stdin=subprocess.PIPE if stdin_pipe else (
                subprocess.DEVNULL if stdin_file is None else stdin_file),
            stdout=stdout, stderr=stderr, close_fds=True)

    def close(self):
        with self._cleanup_lock:
            if self._carr_family_quiescent:
                return True
            settle_job(self)
            # Popen sets these attributes only for pipes it created. Explicit
            # caller-owned regular files remain borrowed and are never closed.
            for stream in (self.stdin, self.stdout, self.stderr):
                if stream is not None and not stream.closed:
                    stream.close()
            self._carr_family_quiescent = True
            return True
