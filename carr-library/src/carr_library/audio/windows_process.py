"""Private Windows process trees, assigned before the initial thread can run.

The stdlib launcher owns quoting, redirected pipes and handle inheritance.
Each instance receives a copied function-global namespace with a private Win32
proxy; no global subprocess function or Win32 module is modified.
"""
from __future__ import annotations

import ctypes
from functools import lru_cache
import subprocess
import threading
import time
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
        'QueryInformationJobObject': ((handle, ctypes.c_int, ctypes.c_void_p,
                                       dword, ctypes.c_void_p), boolean),
        'OpenProcess': ((dword, boolean, dword), handle),
        'IsProcessInJob': ((handle, handle, ctypes.POINTER(boolean)), boolean),
        'WaitForSingleObject': ((handle, dword), dword),
        'TerminateProcess': ((handle, dword), boolean),
        'CloseHandle': ((handle,), boolean),
    }
    for name, (arguments, result) in signatures.items():
        function = getattr(kernel, name)
        function.argtypes, function.restype = arguments, result
    return SimpleNamespace(kernel=kernel, error=lambda: ctypes.WinError(ctypes.get_last_error()))


class _Job:
    def __init__(self):
        self.api = _kernel()
        self._members = {}
        self._verified_members = set()
        self._cleanup_lock = threading.Lock()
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


    def _process_ids(self, deadline, args, timeout):
        """Read only this private job, including nested jobs, under one bound."""
        capacity = 16
        while capacity <= 65536:
            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(args, timeout)
            raw = ctypes.create_string_buffer(8 + capacity * ctypes.sizeof(ctypes.c_size_t))
            ok = self.api.kernel.QueryInformationJobObject(
                self.handle, 3, raw, ctypes.sizeof(raw), None)
            error = 0 if ok else ctypes.get_last_error()
            header = ctypes.cast(raw, ctypes.POINTER(ctypes.c_uint32))
            assigned, count = int(header[0]), int(header[1])
            if count > capacity or assigned < count:
                raise RuntimeError('Windows returned an invalid owned process inventory.')
            if not ok and error != 234:  # ERROR_MORE_DATA
                raise ctypes.WinError(error)
            if not ok or count < assigned:
                capacity = max(capacity * 2, assigned)
                continue
            values = (ctypes.c_size_t * count).from_buffer(raw, 8)
            result = tuple(int(value) for value in values)
            if any(not 0 < value <= 0xffffffff for value in result) or len(set(result)) != count:
                raise RuntimeError('Windows returned an invalid owned process identity.')
            return result
        raise RuntimeError('The owned process inventory exceeds its cleanup bound.')

    def _capture_members(self, deadline, args, timeout):
        """Retain a listed identity before acting; never terminate a foreign PID."""
        for pid in self._process_ids(deadline, args, timeout):
            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(args, timeout)
            if pid in self._members:
                continue
            if len(self._members) >= 65536:
                raise RuntimeError('The retained process identities exceed their cleanup bound.')
            # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_TERMINATE.
            handle = self.api.kernel.OpenProcess(0x00101001, False, pid)
            if not handle:
                error = ctypes.get_last_error()
                if error == 87 and pid not in self._process_ids(deadline, args, timeout):
                    # A fresh exact-job inventory confirms this process object
                    # disappeared. Access denied or a still-listed PID refuses.
                    continue
                raise ctypes.WinError(error)
            # Query/close failures must leave this handle on the existing owner.
            self._members[pid] = handle

    def _drain_members(self, deadline, args, timeout):
        for pid, handle in tuple(self._members.items()):
            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(args, timeout)
            if pid not in self._verified_members:
                belongs = ctypes.c_int()
                if not self.api.kernel.IsProcessInJob(
                        handle, self.handle, ctypes.byref(belongs)):
                    raise self.api.error()
                if not belongs.value:
                    if not self.api.kernel.CloseHandle(handle):
                        raise self.api.error()
                    del self._members[pid]
                    continue
                # A retained handle pins this process identity across retries,
                # even after job accounting removes a still-terminating member.
                self._verified_members.add(pid)
            outcome = self.api.kernel.WaitForSingleObject(handle, 0)
            if outcome == 0x102:
                if not self.api.kernel.TerminateProcess(handle, 1):
                    error = ctypes.get_last_error()
                    # An exit already underway may report access denied. Only
                    # the retained-handle wait below can establish completion.
                    if error != 5:
                        raise ctypes.WinError(error)
            elif outcome != 0:
                raise self.api.error()
        # A timeout retains every still-unconfirmed handle for the same owner's
        # retry; no new process is captured until those handles are drained.
        for pid, handle in tuple(self._members.items()):
            remaining = max(0, min(5000, int((deadline - time.monotonic()) * 1000)))
            outcome = self.api.kernel.WaitForSingleObject(handle, remaining)
            if outcome == 0x102:
                raise subprocess.TimeoutExpired(args, timeout)
            if outcome != 0:
                raise self.api.error()
            if not self.api.kernel.CloseHandle(handle):
                raise self.api.error()
            del self._members[pid]
            self._verified_members.discard(pid)


class _OwnedWinAPI:
    def __init__(self, native, job):
        self.native, self.job = native, job
        self.process = None
        self.thread_closed = False
        self.process_closed = False
        self.cleanup_complete = False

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
        """One bounded retained cleanup attempt before a failed launch unwinds."""
        if self.cleanup_complete:
            return True
        if not self.job._cleanup_lock.acquire(blocking=False):
            raise RuntimeError('Windows launch cleanup is already in progress.')
        deadline, timeout = time.monotonic() + 5, 5
        args = getattr(owner, 'args', None)
        try:
            if self.process is not None:
                process, thread, _, _ = self.process
                retained = getattr(owner, '_handle', None)
                if (not self.process_closed and retained is not None
                        and int(retained) == process and getattr(retained, 'closed', False)):
                    # An unexpected preclosed marker is not our successful
                    # close witness and may refer to a reused raw handle.
                    raise RuntimeError('The adopted launch handle was closed without an owned witness.')
                if self.job.handle is not None:
                    self.job._drain_members(deadline, args, timeout)
                    self.job._capture_members(deadline, args, timeout)
                    self.job._drain_members(deadline, args, timeout)
                if not self.process_closed:
                    outcome = self.native.WaitForSingleObject(process, 0)
                    if outcome == 0x102:
                        try:
                            # Creation returned this exact retained handle even
                            # if assignment failed while its thread was suspended.
                            self.native.TerminateProcess(process, 1)
                        except OSError as error:
                            if getattr(error, 'winerror', None) != 5:
                                raise
                    elif outcome != 0:
                        raise OSError('The owned launch process state could not be confirmed.')
                    remaining = max(0, min(5000, int((deadline - time.monotonic()) * 1000)))
                    outcome = self.native.WaitForSingleObject(process, remaining)
                    if outcome == 0x102:
                        raise subprocess.TimeoutExpired(args, timeout)
                    if outcome != 0:
                        raise OSError('The owned launch process did not confirm termination.')
                if self.job.handle is not None:
                    while (self.job._process_ids(deadline, args, timeout)
                           or active_job_processes(owner)):
                        if time.monotonic() >= deadline:
                            raise subprocess.TimeoutExpired(args, timeout)
                        self.job._capture_members(deadline, args, timeout)
                        self.job._drain_members(deadline, args, timeout)
                        time.sleep(min(.02, max(0, deadline - time.monotonic())))
                if not self.thread_closed:
                    self.native.CloseHandle(thread)
                    self.thread_closed = True
                if not self.process_closed:
                    retained = getattr(owner, '_handle', None)
                    if retained is not None and int(retained) == process:
                        if getattr(retained, 'closed', False):
                            raise RuntimeError('The adopted launch handle was closed without an owned witness.')
                        try:
                            retained.Close()
                        except BaseException:
                            # CPython Handle.Close sets this flag before
                            # CloseHandle, even when the native close fails.
                            retained.closed = False
                            raise
                    else:
                        self.native.CloseHandle(process)
                    self.process_closed = True
            if self.job.handle is not None:
                if not self.job.api.kernel.CloseHandle(self.job.handle):
                    raise self.job.api.error()
                self.job.handle = None
            self.cleanup_complete = True
            return True
        finally:
            self.job._cleanup_lock.release()


def _execute_owned(owner, source, arguments, keywords):
    if not isinstance(source, FunctionType) or source.__globals__.get('_winapi') is None:
        raise OSError('The native Windows Python process launcher is unavailable.')
    # Resolve the existing retained-owner protocol before creating any native
    # owner: a missing sibling must refuse before a process can be resumed.
    from .cleanup import pending_cleanup, wait_for_cleanup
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
            try:
                proxy.abort(owner)
            except BaseException as cleanup_error:
                # Keep this constructor frame, caller streams and staging
                # scopes until the same native owner confirms all cleanup.
                pending = pending_cleanup(lambda: proxy.abort(owner),
                    message='Windows launch cleanup is pending; its native owners remain held.')
                wait_for_cleanup(pending)
                if not isinstance(cleanup_error, Exception):
                    raise
        finally:
            if proxy.cleanup_complete:
                owner._child_created = False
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
    """Wait for retained Job-member identities before releasing the native owner.

    Normal settlement never bulk-terminates uncaptured descendants. Each bounded
    attempt drains earlier retained handles, captures only this Job's members,
    terminates and waits on those identities, then repeats for late children.
    Failed membership/query/wait/close calls retain the Job and unconfirmed
    handles for the current CleanupOwner. The stdlib launcher remains unchanged.
    """
    if type(timeout) not in (int, float) or not 0 < timeout <= 5:
        raise ValueError('Choose a bounded native-family cleanup deadline.')
    job = getattr(process, '_carr_job', None)
    if job is None:
        raise RuntimeError('Cleanup requires the existing owned Windows process job.')
    if not job._cleanup_lock.acquire(blocking=False):
        raise RuntimeError('Windows process cleanup is already in progress.')
    deadline = time.monotonic() + timeout
    try:
        handle = job.handle
        if handle is not None:
            job._drain_members(deadline, process.args, timeout)
            job._capture_members(deadline, process.args, timeout)
            job._drain_members(deadline, process.args, timeout)
        process.wait(timeout=max(0, deadline - time.monotonic()))
        retained = getattr(process, '_handle', None)
        if retained is not None:
            retained.Close()
        if handle is not None:
            while (job._process_ids(deadline, process.args, timeout)
                   or active_job_processes(process)):
                if time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(process.args, timeout)
                job._capture_members(deadline, process.args, timeout)
                job._drain_members(deadline, process.args, timeout)
                time.sleep(min(.02, max(0, deadline - time.monotonic())))
            if not job.api.kernel.CloseHandle(handle):
                raise job.api.error()
            job.handle = None
        return True
    finally:
        job._cleanup_lock.release()
