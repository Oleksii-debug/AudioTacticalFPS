"""Private Windows process trees, assigned before the initial thread can run.

The stdlib launcher owns quoting, redirected pipes and handle inheritance.
Each instance receives a copied function-global namespace with a private Win32
proxy; no global subprocess function or Win32 module is modified.
"""
from __future__ import annotations

import ctypes
from functools import lru_cache
import subprocess
from types import FunctionType, SimpleNamespace


CREATE_SUSPENDED = 0x00000004
CREATE_NO_WINDOW = 0x08000000
KILL_ON_JOB_CLOSE = 0x00002000
_BASE_POPEN = subprocess.Popen


class _BasicLimits(ctypes.Structure):
    _fields_ = [('process_time', ctypes.c_int64), ('job_time', ctypes.c_int64),
                ('flags', ctypes.c_uint32), ('minimum_working_set', ctypes.c_size_t),
                ('maximum_working_set', ctypes.c_size_t), ('active_processes', ctypes.c_uint32),
                ('affinity', ctypes.c_size_t), ('priority', ctypes.c_uint32),
                ('scheduling', ctypes.c_uint32)]


class _IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in
                ('read_operations', 'write_operations', 'other_operations',
                 'read_bytes', 'write_bytes', 'other_bytes')]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [('basic', _BasicLimits), ('io', _IoCounters),
                ('process_memory', ctypes.c_size_t), ('job_memory', ctypes.c_size_t),
                ('peak_process_memory', ctypes.c_size_t), ('peak_job_memory', ctypes.c_size_t)]


@lru_cache(maxsize=1)
def _kernel():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    handle, dword, boolean = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int
    signatures = {
        'CreateJobObjectW': ((ctypes.c_void_p, ctypes.c_wchar_p), handle),
        'SetInformationJobObject': ((handle, ctypes.c_int, ctypes.c_void_p, dword), boolean),
        'AssignProcessToJobObject': ((handle, handle), boolean),
        'ResumeThread': ((handle,), dword),
        'TerminateJobObject': ((handle, dword), boolean),
        'CloseHandle': ((handle,), boolean),
    }
    for name, (arguments, result) in signatures.items():
        function = getattr(kernel, name)
        function.argtypes, function.restype = arguments, result
    return SimpleNamespace(kernel=kernel, error=lambda: ctypes.WinError(ctypes.get_last_error()))


class _Job:
    def __init__(self):
        self.api = _kernel()
        self.handle = self.api.kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise self.api.error()
        limits = _ExtendedLimits()
        limits.basic.flags = KILL_ON_JOB_CLOSE
        try:
            if not self.api.kernel.SetInformationJobObject(
                    self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise self.api.error()
        except BaseException:
            self.close()
            raise

    def assign(self, process):
        if not self.api.kernel.AssignProcessToJobObject(self.handle, process):
            raise self.api.error()

    def resume(self, thread):
        previous = self.api.kernel.ResumeThread(thread)
        if previous == 0xFFFFFFFF:
            raise self.api.error()
        if previous != 1:
            raise OSError('The local worker initial thread did not resume from its owned suspended state.')

    def close(self):
        handle, self.handle = self.handle, None
        if handle is None:
            return
        try:
            if not self.api.kernel.TerminateJobObject(handle, 1):
                raise self.api.error()
        finally:
            # KILL_ON_JOB_CLOSE is also the crash/failure cleanup boundary.
            if not self.api.kernel.CloseHandle(handle):
                raise self.api.error()


class _OwnedWinAPI:
    def __init__(self, native, job):
        self.native, self.job = native, job
        self.process = None
        self.thread_closed = False

    def __getattr__(self, name):
        return getattr(self.native, name)

    def CreateProcess(self, *arguments):
        if self.process is not None:
            raise RuntimeError('A local worker launcher may create only its own process.')
        arguments = list(arguments)
        arguments[5] |= CREATE_SUSPENDED | CREATE_NO_WINDOW
        self.process = self.native.CreateProcess(*arguments)
        process, thread, _, _ = self.process
        self.job.assign(process)
        self.job.resume(thread)
        return self.process

    def CloseHandle(self, handle):
        result = self.native.CloseHandle(handle)
        if self.process is not None and handle == self.process[1]:
            self.thread_closed = True
        return result

    def abort(self, owner):
        try:
            if self.process is not None:
                process, _, _, _ = self.process
                try:
                    self.native.TerminateProcess(process, 1)
                except OSError:
                    if self.native.WaitForSingleObject(process, 0) != 0:
                        raise
                if self.native.WaitForSingleObject(process, 5000) != 0:
                    raise TimeoutError('The suspended local worker could not be stopped.')
        finally:
            owner._child_created = False
            try:
                self.job.close()
            finally:
                if self.process is not None:
                    process, thread, _, _ = self.process
                    try:
                        if not self.thread_closed:
                            self.native.CloseHandle(thread)
                    finally:
                        retained = getattr(owner, '_handle', None)
                        if retained is not None and int(retained) == process:
                            retained.Close()
                        else:
                            self.native.CloseHandle(process)


def _execute_owned(owner, source, arguments, keywords):
    if not isinstance(source, FunctionType) or source.__globals__.get('_winapi') is None:
        raise OSError('The native Windows Python process launcher is unavailable.')
    native = source.__globals__['_winapi']
    job = _Job()
    proxy = _OwnedWinAPI(native, job)
    owner._carr_job = job
    try:
        namespace = dict(source.__globals__, _winapi=proxy)
        launch = FunctionType(source.__code__, namespace, source.__name__,
                              source.__defaults__, source.__closure__)
        launch.__kwdefaults__ = source.__kwdefaults__
        return launch(owner, *arguments, **keywords)
    except BaseException:
        try:
            proxy.abort(owner)
        finally:
            owner._carr_job = None
        raise


class WindowsJobProcess(_BASE_POPEN):
    def _execute_child(self, *arguments, **keywords):
        return _execute_owned(self, _BASE_POPEN._execute_child, arguments, keywords)


class _Accounting(ctypes.Structure):
    """JOBOBJECT_BASIC_ACCOUNTING_INFORMATION used by the existing capture owner."""
    _fields_ = [(name, ctypes.c_int64) for name in
                ('user_time', 'kernel_time', 'period_user_time', 'period_kernel_time')] + [
                (name, ctypes.c_uint32) for name in
                ('page_faults', 'total_processes', 'active_processes', 'terminated_processes')]


def active_job_processes(process):
    """Read the exact retained job's live count without terminating its family."""
    job = getattr(process, '_carr_job', None)
    handle = None if job is None else job.handle
    if handle is None:
        raise RuntimeError('Process accounting requires an open owned Windows job.')
    query = job.api.kernel.QueryInformationJobObject
    query.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                      ctypes.c_uint32, ctypes.c_void_p]
    query.restype = ctypes.c_int
    accounting = _Accounting()
    if not query(handle, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), None):
        raise job.api.error()
    if getattr(process, '_carr_job', None) is not job or job.handle != handle:
        raise RuntimeError('The retained Windows job changed during process accounting.')
    return int(accounting.active_processes)


def settle_job(process, *, timeout=5):
    """Confirm the entire existing native job is quiescent before releasing it.

    A failed wait/query/close keeps the job handle on the process for its current
    CleanupOwner to retry. The stdlib launcher remains the sole process owner.
    """
    import time
    if type(timeout) not in (int, float) or not 0 < timeout <= 5:
        raise ValueError('Choose a bounded native-family cleanup deadline.')
    job = getattr(process, '_carr_job', None)
    if job is None:
        raise RuntimeError('Cleanup requires the existing owned Windows process job.')
    deadline = time.monotonic() + timeout
    handle = job.handle
    if handle is not None and not job.api.kernel.TerminateJobObject(handle, 1):
        raise job.api.error()
    process.wait(timeout=max(0, deadline - time.monotonic()))
    retained = getattr(process, '_handle', None)
    if retained is not None:
        retained.Close()
    if handle is not None:
        query = job.api.kernel.QueryInformationJobObject
        query.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                          ctypes.c_uint32, ctypes.c_void_p]
        query.restype = ctypes.c_int
        while True:
            accounting = _Accounting()
            if not query(handle, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), None):
                raise job.api.error()
            if accounting.active_processes == 0:
                break
            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(process.args, timeout)
            time.sleep(min(.02, max(0, deadline - time.monotonic())))
        if not job.api.kernel.CloseHandle(handle):
            raise job.api.error()
        job.handle = None
    return True
