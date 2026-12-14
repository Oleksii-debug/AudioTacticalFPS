"""Opt-in private job limits; existing default ownership remains unchanged."""
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from carr_library.audio import windows_job as jobs


class AffinityAPI:
    def __init__(self, available=0b101101, system=0b111111):
        self.available, self.system, self.calls = available, system, 0
    def GetCurrentProcess(self):
        return 1
    def GetProcessAffinityMask(self, process, available, system):
        self.calls += 1
        ctypes.cast(available, ctypes.POINTER(jobs.SIZE_T))[0] = self.available
        ctypes.cast(system, ctypes.POINTER(jobs.SIZE_T))[0] = self.system
        return 1


class QueryAPI:
    def __init__(self, actual):
        self.actual = actual
    def QueryInformationJobObject(self, job, kind, target, size, returned):
        if kind != 9 or size != ctypes.sizeof(jobs._ExtendedLimits):
            raise AssertionError("wrong native information class")
        ctypes.memmove(target, ctypes.byref(self.actual), size)
        return 1


class JobLimitControls(unittest.TestCase):
    def test_default_does_not_request_affinity_or_memory(self):
        api = AffinityAPI()
        limits = jobs._job_limits(api, None, None)
        self.assertEqual(limits.BasicLimitInformation.LimitFlags, 0x2000)
        self.assertEqual(limits.BasicLimitInformation.Affinity, 0)
        self.assertEqual(limits.JobMemoryLimit, 0)
        self.assertEqual(api.calls, 0)

    def test_fixed_limits_use_only_two_available_cpus(self):
        api = AffinityAPI(available=0b101101, system=0b001111)
        limits = jobs._job_limits(api, 8 * 1024**3, 2)
        self.assertEqual(limits.BasicLimitInformation.LimitFlags, 0x2210)
        self.assertEqual(limits.JobMemoryLimit, 8 * 1024**3)
        self.assertEqual(limits.BasicLimitInformation.Affinity, 0b000101)
        actual = jobs._ExtendedLimits()
        ctypes.memmove(ctypes.byref(actual), ctypes.byref(limits), ctypes.sizeof(actual))
        receipt = jobs._verify_job_limits(QueryAPI(actual), 1, limits)
        self.assertEqual(receipt['metric'], 'JOB_COMMITTED_MEMORY')
        self.assertEqual(receipt['applied_limits'], ['JOB_COMMITTED_MEMORY', 'CPU_AFFINITY'])
        self.assertEqual(receipt['job_memory_limit_bytes'], 8 * 1024**3)
        self.assertEqual(receipt['affinity_mask'], 0b000101)
        self.assertEqual(receipt['cpu_count'], 2)
        self.assertEqual(api.calls, 1)

    def test_memory_only_limit_does_not_restrict_existing_affinity(self):
        api = AffinityAPI()
        limits = jobs._job_limits(api, 512 * 1024**2, None)
        self.assertEqual(limits.BasicLimitInformation.LimitFlags, 0x2200)
        self.assertEqual(limits.BasicLimitInformation.Affinity, 0)
        actual = jobs._ExtendedLimits()
        ctypes.memmove(ctypes.byref(actual), ctypes.byref(limits), ctypes.sizeof(actual))
        receipt = jobs._verify_job_limits(QueryAPI(actual), 1, limits)
        self.assertEqual(receipt['metric'], 'JOB_COMMITTED_MEMORY')
        self.assertEqual(receipt['applied_limits'], ['JOB_COMMITTED_MEMORY'])
        self.assertEqual(receipt['job_memory_limit_bytes'], 512 * 1024**2)
        self.assertIsNone(receipt['affinity_mask'])
        self.assertIsNone(receipt['cpu_count'])
        self.assertEqual(api.calls, 0)

    def test_cpu_only_limit_reports_affinity_without_memory_metric(self):
        api = AffinityAPI()
        limits = jobs._job_limits(api, None, 2)
        actual = jobs._ExtendedLimits()
        ctypes.memmove(ctypes.byref(actual), ctypes.byref(limits), ctypes.sizeof(actual))
        receipt = jobs._verify_job_limits(QueryAPI(actual), 1, limits)
        self.assertEqual(receipt['metric'], 'CPU_AFFINITY')
        self.assertEqual(receipt['applied_limits'], ['CPU_AFFINITY'])
        self.assertIsNone(receipt['job_memory_limit_bytes'])
        self.assertEqual(receipt['affinity_mask'], 0b00101)
        self.assertEqual(receipt['cpu_count'], 2)
        self.assertEqual(receipt['limit_flags'], 0x2010)
        self.assertEqual(api.calls, 1)

    def test_insufficient_effective_cpu_affinity_fails_before_child_creation(self):
        with self.assertRaises(ValueError):
            jobs._job_limits(AffinityAPI(available=0b11, system=0b01), 8 * 1024**3, 2)

    def test_invalid_limits_are_rejected_without_any_os_process(self):
        for memory, cpus in ((True, None), (0, None), (-1, None),
                             (1 << (ctypes.sizeof(jobs.SIZE_T) * 8), None),
                             (1.0, None), (None, True), (None, 0), (None, 65), (None, 2.0)):
            with self.subTest(memory=memory, cpus=cpus), self.assertRaises(ValueError):
                jobs.JobProcess([str(Path(sys.executable).absolute())],
                                memory_limit_bytes=memory, cpu_count=cpus)

    def test_query_requires_exact_flags_memory_and_affinity(self):
        expected = jobs._job_limits(AffinityAPI(), 8 * 1024**3, 2)
        actual = jobs._ExtendedLimits()
        ctypes.memmove(ctypes.byref(actual), ctypes.byref(expected), ctypes.sizeof(actual))
        result = jobs._verify_job_limits(QueryAPI(actual), 1, expected)
        self.assertEqual(result["metric"], "JOB_COMMITTED_MEMORY")
        self.assertEqual(result["cpu_count"], 2)
        for field in ("flags", "memory", "affinity"):
            ctypes.memmove(ctypes.byref(actual), ctypes.byref(expected), ctypes.sizeof(actual))
            if field == "flags":
                actual.BasicLimitInformation.LimitFlags ^= 0x200
            elif field == "memory":
                actual.JobMemoryLimit -= 1
            else:
                actual.BasicLimitInformation.Affinity ^= 1
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                jobs._verify_job_limits(QueryAPI(actual), 1, expected)

    @unittest.skipUnless(os.name == "nt", "This control observes the native Windows job API.")
    def test_native_child_observes_limit_before_work_and_owned_cleanup(self):
        child = r'''
import ctypes, json
api = ctypes.WinDLL("kernel32", use_last_error=True)
api.GetCurrentProcess.restype = ctypes.c_void_p
api.GetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
api.GetProcessAffinityMask.restype = ctypes.c_int
available, system = ctypes.c_size_t(), ctypes.c_size_t()
if not api.GetProcessAffinityMask(api.GetCurrentProcess(), ctypes.byref(available), ctypes.byref(system)):
    raise ctypes.WinError(ctypes.get_last_error())
print(json.dumps({"affinity_mask": available.value, "cpu_count": available.value.bit_count()}), flush=True)
'''
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            with (folder / "stdout").open("w+b") as stdout, (folder / "stderr").open("w+b") as stderr:
                owner = jobs.JobProcess([str(Path(sys.executable).absolute()), "-I", "-S", "-c", child],
                    stdout=stdout, stderr=stderr, memory_limit_bytes=256 * 1024**2, cpu_count=2)
                try:
                    self.assertEqual(owner.resource_limits["job_memory_limit_bytes"], 256 * 1024**2)
                    self.assertTrue(owner.resource_limits["set_before_process_creation"])
                    self.assertEqual(owner.wait(timeout=20), 0)
                finally:
                    self.assertTrue(owner.close())
                stdout.seek(0)
                observed = json.loads(stdout.read())
                self.assertEqual(observed["cpu_count"], 2)
                self.assertEqual(observed["affinity_mask"], owner.resource_limits["affinity_mask"])
                stderr.seek(0)
                self.assertEqual(stderr.read(), b"")


if __name__ == "__main__":
    unittest.main()
