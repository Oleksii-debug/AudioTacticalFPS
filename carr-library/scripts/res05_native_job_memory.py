"""Measure native Windows renderer job peak committed memory without new dependencies.

Run the existing strict native test in the same process, before any rendering.
A fresh, unnamed, unrestricted job observes this process and its descendants.
If Windows refuses nested job assignment, fail the diagnostic; do not escape
the runner's existing job. PeakJobMemoryUsed is committed bytes, not RSS.
No job limits, breakaway flags, termination, or kill-on-close are configured.
"""
import ctypes as C
from ctypes import wintypes as W
import json
from pathlib import Path
import sys
import time


class BasicLimits(C.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", C.c_int64),
        ("PerJobUserTimeLimit", C.c_int64),
        ("LimitFlags", W.DWORD),
        ("MinimumWorkingSetSize", C.c_size_t),
        ("MaximumWorkingSetSize", C.c_size_t),
        ("ActiveProcessLimit", W.DWORD),
        ("Affinity", C.c_size_t),
        ("PriorityClass", W.DWORD),
        ("SchedulingClass", W.DWORD),
    ]


class IoCounters(C.Structure):
    _fields_ = [(name, C.c_uint64) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class ExtendedLimits(C.Structure):
    _fields_ = [("BasicLimitInformation", BasicLimits), ("IoInfo", IoCounters)] + [
        (name, C.c_size_t) for name in ("ProcessMemoryLimit", "JobMemoryLimit",
                                       "PeakProcessMemoryUsed", "PeakJobMemoryUsed")]


class BasicAccounting(C.Structure):
    _fields_ = [(name, C.c_int64) for name in (
        "TotalUserTime", "TotalKernelTime", "ThisPeriodTotalUserTime",
        "ThisPeriodTotalKernelTime")] + [(name, W.DWORD) for name in (
        "TotalPageFaultCount", "TotalProcesses", "ActiveProcesses", "TotalTerminatedProcesses")]


def bind(kernel, name, result, *args):
    function = getattr(kernel, name)
    function.restype = result
    function.argtypes = args
    return function


def require(ok):
    if not ok:
        raise C.WinError(C.get_last_error())


def main():
    if sys.platform != "win32" or C.sizeof(C.c_void_p) != 8:
        raise RuntimeError("The reviewed native memory probe requires Windows x64.")
    if (C.sizeof(BasicLimits), C.sizeof(ExtendedLimits), C.sizeof(BasicAccounting)) != (64, 144, 48):
        raise RuntimeError("Unexpected Windows job ABI layout.")
    if len(sys.argv) < 3:
        raise ValueError("Usage: res05_native_job_memory.py receipt.json PYTEST_ARGS...")
    path = Path(sys.argv[1])
    if path.exists():
        raise FileExistsError(path)
    kernel = C.WinDLL("kernel32", use_last_error=True)
    create = bind(kernel, "CreateJobObjectW", W.HANDLE, W.LPVOID, W.LPCWSTR)
    process = bind(kernel, "GetCurrentProcess", W.HANDLE)
    assign = bind(kernel, "AssignProcessToJobObject", W.BOOL, W.HANDLE, W.HANDLE)
    query = bind(kernel, "QueryInformationJobObject", W.BOOL, W.HANDLE, C.c_int,
                 W.LPVOID, W.DWORD, C.POINTER(W.DWORD))
    close = bind(kernel, "CloseHandle", W.BOOL, W.HANDLE)
    job = create(None, None)
    require(job)
    try:
        require(assign(job, process()))

        def snapshot(info_class, structure):
            result = structure()
            require(query(job, info_class, C.byref(result), C.sizeof(result), None))
            return result

        baseline = snapshot(9, ExtendedLimits)
        before = snapshot(1, BasicAccounting)
        if before.TotalProcesses != 1 or before.ActiveProcesses != 1:
            raise RuntimeError("Unexpected process membership in new observation job.")
        import pytest
        start = time.perf_counter()
        status = int(pytest.main(sys.argv[2:]))
        elapsed = time.perf_counter() - start
        peak = snapshot(9, ExtendedLimits)
        accounting = snapshot(1, BasicAccounting)
        report = dict(
            metric="Windows JobObjectExtendedLimitInformation peak committed bytes; not RSS",
            baseline_job_peak_commit_bytes=baseline.PeakJobMemoryUsed,
            peak_job_commit_bytes=peak.PeakJobMemoryUsed,
            peak_single_process_commit_bytes=peak.PeakProcessMemoryUsed,
            total_processes=accounting.TotalProcesses,
            active_processes=accounting.ActiveProcesses,
            elapsed_seconds=elapsed, pytest_exit=status,
        )
        with path.open("x", encoding="utf-8") as out:
            json.dump(report, out, indent=2)
            out.write("\n")
        print(json.dumps(report), flush=True)
        if status:
            return status
        if not (peak.PeakJobMemoryUsed >= peak.PeakProcessMemoryUsed > 0
                and peak.PeakJobMemoryUsed >= baseline.PeakJobMemoryUsed
                and accounting.TotalProcesses > before.TotalProcesses
                and accounting.ActiveProcesses == 1):
            raise RuntimeError("Incomplete native descendant memory observation.")
        return 0
    finally:
        require(close(job))


if __name__ == "__main__":
    raise SystemExit(main())
