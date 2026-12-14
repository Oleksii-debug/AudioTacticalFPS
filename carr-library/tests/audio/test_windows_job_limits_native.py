"""Native Windows Job Object limit and ownership acceptance."""
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from carr_library.audio import windows_job as jobs


class JobLimitControls(unittest.TestCase):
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

    @unittest.skipUnless(os.name == "nt", "This control observes the native Windows job API.")
    def test_native_cpu_only_limit_reports_affinity_without_memory_claim(self):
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
                    stdout=stdout, stderr=stderr, cpu_count=2)
                try:
                    self.assertEqual(owner.resource_limits["metric"], "CPU_AFFINITY")
                    self.assertEqual(owner.resource_limits["applied_limits"], ["CPU_AFFINITY"])
                    self.assertIsNone(owner.resource_limits["job_memory_limit_bytes"])
                    self.assertIsNotNone(owner.resource_limits["affinity_mask"])
                    self.assertEqual(owner.resource_limits["limit_flags"] & 0x00000200, 0)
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
