"""Windows process-family ownership for the existing capture subprocess runner.

This reuses the reviewed native-launcher acceptance helper's JOB_LIST creation
boundary. The job owns descendants from process creation and is never inherited.
Only explicitly listed standard-stream handles reach the child. No PID search,
shell command or machine-wide process termination is used.
"""
from __future__ import annotations

import ctypes
import os
import stat
import subprocess
import threading
import time

DWORD = ctypes.c_uint32
WORD = ctypes.c_uint16
HANDLE = ctypes.c_void_p
SIZE_T = ctypes.c_size_t
BOOL = ctypes.c_int32


class _BasicLimits(ctypes.Structure):
    _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64),
                ('PerJobUserTimeLimit', ctypes.c_int64), ('LimitFlags', DWORD),
                ('MinimumWorkingSetSize', SIZE_T), ('MaximumWorkingSetSize', SIZE_T),
                ('ActiveProcessLimit', DWORD), ('Affinity', SIZE_T),
                ('PriorityClass', DWORD), ('SchedulingClass', DWORD)]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [('BasicLimitInformation', _BasicLimits), ('IoInfo', ctypes.c_uint64 * 6),
                ('ProcessMemoryLimit', SIZE_T), ('JobMemoryLimit', SIZE_T),
                ('PeakProcessMemoryUsed', SIZE_T), ('PeakJobMemoryUsed', SIZE_T)]


class _Accounting(ctypes.Structure):
    _fields_ = [('TotalUserTime', ctypes.c_int64), ('TotalKernelTime', ctypes.c_int64),
                ('ThisPeriodTotalUserTime', ctypes.c_int64),
                ('ThisPeriodTotalKernelTime', ctypes.c_int64),
                ('TotalPageFaultCount', DWORD), ('TotalProcesses', DWORD),
                ('ActiveProcesses', DWORD), ('TotalTerminatedProcesses', DWORD)]


class _StartupInfo(ctypes.Structure):
    _fields_ = [('cb', DWORD), ('lpReserved', ctypes.c_wchar_p),
                ('lpDesktop', ctypes.c_wchar_p), ('lpTitle', ctypes.c_wchar_p),
                ('dwX', DWORD), ('dwY', DWORD), ('dwXSize', DWORD), ('dwYSize', DWORD),
                ('dwXCountChars', DWORD), ('dwYCountChars', DWORD),
                ('dwFillAttribute', DWORD), ('dwFlags', DWORD), ('wShowWindow', WORD),
                ('cbReserved2', WORD), ('lpReserved2', ctypes.c_void_p),
                ('hStdInput', HANDLE), ('hStdOutput', HANDLE), ('hStdError', HANDLE)]


class _StartupInfoEx(ctypes.Structure):
    _fields_ = [('StartupInfo', _StartupInfo), ('lpAttributeList', ctypes.c_void_p)]


class _ProcessInfo(ctypes.Structure):
    _fields_ = [('hProcess', HANDLE), ('hThread', HANDLE),
                ('dwProcessId', DWORD), ('dwThreadId', DWORD)]


def _kernel():
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    signatures = {
        'CreateJobObjectW': ([ctypes.c_void_p, ctypes.c_wchar_p], HANDLE),
        'GetCurrentProcess': ([], HANDLE),
        'GetProcessAffinityMask': ([HANDLE, ctypes.POINTER(SIZE_T), ctypes.POINTER(SIZE_T)], BOOL),
        'SetInformationJobObject': ([HANDLE, ctypes.c_int, ctypes.c_void_p, DWORD], BOOL),
        'QueryInformationJobObject': ([HANDLE, ctypes.c_int, ctypes.c_void_p, DWORD,
                                       ctypes.POINTER(DWORD)], BOOL),
        'InitializeProcThreadAttributeList': ([ctypes.c_void_p, DWORD, DWORD, ctypes.POINTER(SIZE_T)], BOOL),
        'UpdateProcThreadAttribute': ([ctypes.c_void_p, DWORD, SIZE_T, ctypes.c_void_p,
                                      SIZE_T, ctypes.c_void_p, ctypes.c_void_p], BOOL),
        'DeleteProcThreadAttributeList': ([ctypes.c_void_p], None),
        'CreateProcessW': ([ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p,
                           ctypes.c_void_p, BOOL, DWORD, ctypes.c_void_p,
                           ctypes.c_wchar_p, ctypes.c_void_p, ctypes.POINTER(_ProcessInfo)], BOOL),
        'WaitForSingleObject': ([HANDLE, DWORD], DWORD),
        'GetExitCodeProcess': ([HANDLE, ctypes.POINTER(DWORD)], BOOL),
        'OpenProcess': ([DWORD, BOOL, DWORD], HANDLE),
        'IsProcessInJob': ([HANDLE, HANDLE, ctypes.POINTER(BOOL)], BOOL),
        'TerminateProcess': ([HANDLE, DWORD], BOOL),
        'TerminateJobObject': ([HANDLE, DWORD], BOOL),
        'CloseHandle': ([HANDLE], BOOL),
    }
    for name, (arguments, result) in signatures.items():
        function = getattr(api, name)
        function.argtypes, function.restype = arguments, result
    return api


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


def _validate_limits(memory_limit_bytes, cpu_count):
    if memory_limit_bytes is not None and (type(memory_limit_bytes) is not int
            or not 0 < memory_limit_bytes < 1 << (ctypes.sizeof(SIZE_T) * 8)):
        raise ValueError('The owned job memory limit must be a positive native byte count.')
    if cpu_count is not None and (type(cpu_count) is not int or not 1 <= cpu_count <= 64):
        raise ValueError('The owned job CPU count must be between one and 64.')


def _job_limits(api, memory_limit_bytes, cpu_count):
    """Only opt-in callers add limits; default process ownership is unchanged."""
    _validate_limits(memory_limit_bytes, cpu_count)
    limits = _ExtendedLimits()
    limits.BasicLimitInformation.LimitFlags = 0x00002000  # KILL_ON_JOB_CLOSE
    if memory_limit_bytes is not None:
        # JOB_OBJECT_LIMIT_JOB_MEMORY bounds committed memory, not reserved VA.
        limits.BasicLimitInformation.LimitFlags |= 0x00000200
        limits.JobMemoryLimit = memory_limit_bytes
    if cpu_count is not None:
        available, system = SIZE_T(), SIZE_T()
        if not api.GetProcessAffinityMask(api.GetCurrentProcess(),
                ctypes.byref(available), ctypes.byref(system)):
            raise ctypes.WinError(ctypes.get_last_error())
        allowed = int(available.value) & int(system.value)
        bits = [1 << bit for bit in range(ctypes.sizeof(SIZE_T) * 8)
                if allowed & (1 << bit)]
        if len(bits) < cpu_count:
            raise ValueError('The owned job cannot select the requested CPUs from this process affinity.')
        limits.BasicLimitInformation.LimitFlags |= 0x00000010  # AFFINITY
        limits.BasicLimitInformation.Affinity = sum(bits[:cpu_count])
    return limits


def _verify_job_limits(api, job, expected):
    actual = _ExtendedLimits()
    if not api.QueryInformationJobObject(job, 9, ctypes.byref(actual),
                                        ctypes.sizeof(actual), None):
        raise ctypes.WinError(ctypes.get_last_error())
    if (actual.BasicLimitInformation.LimitFlags != expected.BasicLimitInformation.LimitFlags
            or actual.JobMemoryLimit != expected.JobMemoryLimit
            or actual.BasicLimitInformation.Affinity != expected.BasicLimitInformation.Affinity):
        raise RuntimeError('Windows did not retain the exact requested private job limits.')
    flags = int(actual.BasicLimitInformation.LimitFlags)
    memory_applied = bool(flags & 0x00000200)  # JOB_OBJECT_LIMIT_JOB_MEMORY
    affinity_applied = bool(flags & 0x00000010)  # JOB_OBJECT_LIMIT_AFFINITY
    applied_limits = []
    if memory_applied:
        applied_limits.append('JOB_COMMITTED_MEMORY')
    if affinity_applied:
        applied_limits.append('CPU_AFFINITY')
    affinity = int(actual.BasicLimitInformation.Affinity)
    metric = ('JOB_COMMITTED_MEMORY' if memory_applied else
              'CPU_AFFINITY' if affinity_applied else None)
    return {
        'metric': metric,
        'applied_limits': applied_limits,
        'job_memory_limit_bytes': int(actual.JobMemoryLimit) if memory_applied else None,
        'affinity_mask': affinity if affinity_applied else None,
        'cpu_count': affinity.bit_count() if affinity_applied else None,
        'limit_flags': flags,
        'set_before_process_creation': True,
    }


class JobProcess:
    """The small Popen interface used by run_process, with a private job owner."""
    def __init__(self, args, *, cwd=None, env=None, stdin_pipe=False,
                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin_file=None,
                 memory_limit_bytes=None, cpu_count=None):
        _validate_limits(memory_limit_bytes, cpu_count)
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
            try:
                _stream(selected)
            except (AttributeError, OSError, ValueError) as exc:
                raise ValueError('Owned processes require explicit pipes, discarded output or regular binary streams.') from exc
        if os.name != 'nt':
            raise RuntimeError('Windows process jobs require native Windows.')
        import msvcrt
        self.args, self.returncode = args, None
        self._api, self._process, self._job = _kernel(), _ProcessInfo(), None
        self.resource_limits = None
        self._members = {}
        self._verified_members = set()
        self.stdin = self.stdout = self.stderr = None
        self._cleanup_lock = threading.Lock()
        attributes, initialized, descriptors = None, False, []
        cleanup_deferred = False
        try:
            self._job = self._api.CreateJobObjectW(None, None)
            if not self._job:
                raise ctypes.WinError(ctypes.get_last_error())
            limits = _job_limits(self._api, memory_limit_bytes, cpu_count)
            if not self._api.SetInformationJobObject(self._job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise ctypes.WinError(ctypes.get_last_error())
            if memory_limit_bytes is not None or cpu_count is not None:
                self.resource_limits = _verify_job_limits(self._api, self._job, limits)
            size = SIZE_T()
            self._api.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(size))
            if not 0 < size.value <= 1024 * 1024:
                raise RuntimeError('Windows did not provide a bounded process attribute list.')
            attributes = ctypes.create_string_buffer(size.value)
            if not self._api.InitializeProcThreadAttributeList(attributes, 2, 0, ctypes.byref(size)):
                raise ctypes.WinError(ctypes.get_last_error())
            initialized = True
            jobs = (HANDLE * 1)(self._job)
            if not self._api.UpdateProcThreadAttribute(attributes, 0, 0x0002000D,
                    jobs, ctypes.sizeof(jobs), None, None):
                raise ctypes.WinError(ctypes.get_last_error())
            if stdin_pipe:
                input_fd, input_write = os.pipe()
                descriptors.extend((input_fd, input_write))
            else:
                input_fd = (os.open(os.devnull, os.O_RDONLY) if stdin_file is None
                            else os.dup(_stream(stdin_file, input_stream=True)))
                input_write = None
                descriptors.append(input_fd)
            if type(stdout) is int and stdout == subprocess.PIPE:
                stdout_read, stdout_write = os.pipe()
                descriptors.extend((stdout_read, stdout_write))
            else:
                stdout_read = None
                stdout_write = (os.open(os.devnull, os.O_WRONLY)
                                if type(stdout) is int and stdout == subprocess.DEVNULL
                                else os.dup(_stream(stdout)))
                descriptors.append(stdout_write)
            if type(stderr) is int and stderr == subprocess.PIPE:
                stderr_read, stderr_write = os.pipe()
                descriptors.extend((stderr_read, stderr_write))
            else:
                stderr_read = None
                stderr_write = (os.open(os.devnull, os.O_WRONLY)
                                if type(stderr) is int and stderr == subprocess.DEVNULL
                                else os.dup(_stream(stderr)))
                descriptors.append(stderr_write)
            child_fds = (input_fd, stdout_write, stderr_write)
            for descriptor in child_fds:
                os.set_inheritable(descriptor, True)
            handles = (HANDLE * 3)(*(msvcrt.get_osfhandle(fd) for fd in child_fds))
            if not self._api.UpdateProcThreadAttribute(attributes, 0, 0x00020002,
                    handles, ctypes.sizeof(handles), None, None):
                raise ctypes.WinError(ctypes.get_last_error())
            startup = _StartupInfoEx()
            startup.StartupInfo.cb = ctypes.sizeof(startup)
            startup.StartupInfo.dwFlags = 0x00000100  # STARTF_USESTDHANDLES
            startup.StartupInfo.hStdInput = handles[0]
            startup.StartupInfo.hStdOutput = handles[1]
            startup.StartupInfo.hStdError = handles[2]
            startup.lpAttributeList = ctypes.cast(attributes, ctypes.c_void_p)
            command = ctypes.create_unicode_buffer(subprocess.list2cmdline(args))
            environment = None
            if env is not None:
                if any(not isinstance(k, str) or not k or '=' in k or '\x00' in k
                       or not isinstance(v, str) or '\x00' in v for k, v in env.items()):
                    raise ValueError('Invalid Windows subprocess environment.')
                environment = ctypes.create_unicode_buffer(
                    '\x00'.join(k + '=' + v for k, v in sorted(env.items(), key=lambda pair: pair[0].upper()))
                    + '\x00\x00')
            # NO_WINDOW | EXTENDED_STARTUPINFO_PRESENT | UNICODE_ENVIRONMENT.
            if not self._api.CreateProcessW(args[0], command, None, None, True,
                    0x08080400, environment, None if cwd is None else str(cwd),
                    ctypes.byref(startup), ctypes.byref(self._process)):
                raise ctypes.WinError(ctypes.get_last_error())
            self.pid = self._process.dwProcessId
            if input_write is not None:
                self.stdin = os.fdopen(input_write, 'wb')
                descriptors.remove(input_write)
            if stdout_read is not None:
                self.stdout = os.fdopen(stdout_read, 'rb')
                descriptors.remove(stdout_read)
            if stderr_read is not None:
                self.stderr = os.fdopen(stderr_read, 'rb')
                descriptors.remove(stderr_read)
        except BaseException as original:
            def close_streams():
                for pipe in (self.stdin, self.stdout, self.stderr):
                    if pipe is not None:
                        try:
                            pipe.close()
                        except OSError:
                            pass
            try:
                self.close()
            except (Exception, KeyboardInterrupt, SystemExit):
                cleanup_deferred = True
                from .cleanup import pending_cleanup
                raise pending_cleanup(self.close,
                    message='Audio startup failed; owned process cleanup is still pending.',
                    callbacks=(close_streams,)) from original
            close_streams()
            raise
        finally:
            if initialized:
                self._api.DeleteProcThreadAttributeList(attributes)
            for descriptor in descriptors:
                os.close(descriptor)
            if (not cleanup_deferred and self._process.hThread
                    and self._api.CloseHandle(self._process.hThread)):
                self._process.hThread = None

    def poll(self):
        if self.returncode is not None:
            return self.returncode
        outcome = self._api.WaitForSingleObject(self._process.hProcess, 0)
        if outcome == 0x102:
            return None
        if outcome != 0:
            raise ctypes.WinError(ctypes.get_last_error())
        code = DWORD()
        if not self._api.GetExitCodeProcess(self._process.hProcess, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.returncode = code.value
        return self.returncode

    def wait(self, timeout=None):
        if self.poll() is not None:
            return self.returncode
        milliseconds = 0xFFFFFFFF if timeout is None else max(0, min(0xFFFFFFFE, int(timeout * 1000)))
        outcome = self._api.WaitForSingleObject(self._process.hProcess, milliseconds)
        if outcome == 0x102:
            raise subprocess.TimeoutExpired(self.args, timeout)
        if outcome != 0:
            raise ctypes.WinError(ctypes.get_last_error())
        return self.poll()

    def terminate(self):
        # TerminateJobObject can remove members from accounting before their
        # process objects become signaled. Retain and wait on exact handles.
        return self.close()

    kill = terminate

    def _active_processes(self):
        accounting = _Accounting()
        if not self._api.QueryInformationJobObject(self._job, 1,
                ctypes.byref(accounting), ctypes.sizeof(accounting), None):
            raise ctypes.WinError(ctypes.get_last_error())
        return accounting.ActiveProcesses

    def _process_ids(self):
        """Read only this private job, including its nested jobs, with a cap."""
        capacity = 16
        while capacity <= 65536:
            raw = ctypes.create_string_buffer(8 + capacity * ctypes.sizeof(SIZE_T))
            ok = self._api.QueryInformationJobObject(self._job, 3, raw,
                                                     ctypes.sizeof(raw), None)
            error = 0 if ok else ctypes.get_last_error()
            header = ctypes.cast(raw, ctypes.POINTER(DWORD))
            assigned, count = int(header[0]), int(header[1])
            if count > capacity or assigned < count:
                raise RuntimeError('Windows returned an invalid owned process inventory.')
            if not ok and error != 234:  # ERROR_MORE_DATA
                raise ctypes.WinError(error)
            if not ok or count < assigned:
                capacity = max(capacity * 2, assigned)
                continue
            values = (SIZE_T * count).from_buffer(raw, 8)
            result = tuple(int(value) for value in values)
            if any(not 0 < value <= 0xffffffff for value in result) or len(set(result)) != count:
                raise RuntimeError('Windows returned an invalid owned process identity.')
            return result
        raise RuntimeError('The owned process inventory exceeds its cleanup bound.')

    def _capture_members(self, deadline):
        """Bind a listed PID before acting; a recycled foreign PID is untouched."""
        for pid in self._process_ids():
            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(self.args, 5)
            if pid in self._members:
                continue
            # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_TERMINATE.
            handle = self._api.OpenProcess(0x00101001, False, pid)
            if not handle:
                error = ctypes.get_last_error()
                if error == 87 and pid not in self._process_ids():
                    # The process object no longer exists. Access denied or a
                    # still-listed identity is not evidence of termination.
                    continue
                raise ctypes.WinError(error)
            # Keep the handle even if the membership query or close fails.
            self._members[pid] = handle

    def _drain_members(self, deadline):
        for pid, handle in tuple(self._members.items()):
            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(self.args, 5)
            if pid not in self._verified_members:
                belongs = BOOL()
                if not self._api.IsProcessInJob(handle, self._job, ctypes.byref(belongs)):
                    raise ctypes.WinError(ctypes.get_last_error())
                if not belongs.value:
                    if not self._api.CloseHandle(handle):
                        raise ctypes.WinError(ctypes.get_last_error())
                    del self._members[pid]
                    continue
                # The retained handle prevents PID reuse. Keep that established
                # identity across retries even after Windows accounting removes
                # the member while its final I/O is still being cancelled.
                self._verified_members.add(pid)
            outcome = self._api.WaitForSingleObject(handle, 0)
            if outcome == 0x102:
                if not self._api.TerminateProcess(handle, 1):
                    error = ctypes.get_last_error()
                    # Windows also reports ERROR_ACCESS_DENIED when an exit
                    # is already underway. It is not completion evidence:
                    # the bounded, identity-bound wait below is still required.
                    # Other failures retain ownership immediately.
                    if error != 5:
                        raise ctypes.WinError(error)
            elif outcome != 0:
                raise ctypes.WinError(ctypes.get_last_error())
        # Wait before releasing any still-live process identity. A timeout keeps
        # all remaining handles on this owner for the synchronous retry policy.
        for pid, handle in tuple(self._members.items()):
            timeout = max(0, min(5000, int((deadline - time.monotonic()) * 1000)))
            outcome = self._api.WaitForSingleObject(handle, timeout)
            if outcome == 0x102:
                raise subprocess.TimeoutExpired(self.args, 5)
            if outcome != 0:
                raise ctypes.WinError(ctypes.get_last_error())
            if not self._api.CloseHandle(handle):
                raise ctypes.WinError(ctypes.get_last_error())
            del self._members[pid]
            self._verified_members.discard(pid)

    def close(self):
        """Confirm the whole owned job is empty before dropping its last handle.

        Termination requests are not completion witnesses. Enumerate the private
        job, validate each opened handle's membership, terminate those identities
        individually and wait for them to become signaled. Repeat for children
        admitted while their ancestors were stopping. Never bulk-terminate an
        uncaptured descendant then infer termination from ActiveProcesses == 0.
        Each attempt is bounded; a failed native call or timeout retains the job
        and unconfirmed process handles for the existing synchronous retry policy.
        """
        if not self._cleanup_lock.acquire(blocking=False):
            raise RuntimeError('Audio process cleanup is already in progress.')
        deadline = time.monotonic() + 5
        try:
            if self._job:
                self._capture_members(deadline)
                self._drain_members(deadline)
            if self._process.hProcess:
                timeout = max(0, min(5000, int((deadline - time.monotonic()) * 1000)))
                outcome = self._api.WaitForSingleObject(self._process.hProcess, timeout)
                if outcome == 0x102:
                    raise subprocess.TimeoutExpired(self.args, 5)
                if outcome != 0:
                    raise ctypes.WinError(ctypes.get_last_error())
                code = DWORD()
                if not self._api.GetExitCodeProcess(self._process.hProcess, ctypes.byref(code)):
                    raise ctypes.WinError(ctypes.get_last_error())
                self.returncode = code.value
                if not self._api.CloseHandle(self._process.hProcess):
                    raise ctypes.WinError(ctypes.get_last_error())
                self._process.hProcess = None
            if self._process.hThread:
                if not self._api.CloseHandle(self._process.hThread):
                    raise ctypes.WinError(ctypes.get_last_error())
                self._process.hThread = None
            if self._job:
                while self._process_ids() or self._active_processes():
                    if time.monotonic() >= deadline:
                        raise subprocess.TimeoutExpired(self.args, 5)
                    self._capture_members(deadline)
                    self._drain_members(deadline)
                    time.sleep(min(.02, max(0, deadline - time.monotonic())))
                if not self._api.CloseHandle(self._job):
                    raise ctypes.WinError(ctypes.get_last_error())
                self._job = None
            return True
        finally:
            self._cleanup_lock.release()
