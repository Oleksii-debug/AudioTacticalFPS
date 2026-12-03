"""Actual Windows and refusal contracts for the explicit dev4 DLL companion."""
import ctypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[2] / "packaging/dev4_dll_directory_companion.py"
spec = importlib.util.spec_from_file_location("dev4_dll_companion_contract", PATH)
q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)


class Call:
    def __init__(self, function):
        self.function = function
    def __call__(self, *args):
        return self.function(*args)


class Kernel:
    def __init__(self, *, retained=False, query_error=False, read_error=False,
                 set_error=False, oversized=False, changed=False, empty_capacity=1):
        self.value = "C:/synthetic inherited path"
        self.retained = retained
        self.query_error, self.read_error, self.set_error = query_error, read_error, set_error
        self.oversized, self.changed, self.empty_capacity = oversized, changed, empty_capacity
        self.GetDllDirectoryW = Call(self.get)
        self.SetDllDirectoryW = Call(self.set)
        self.resets = 0
    def get(self, capacity, buffer):
        if buffer is None:
            if self.query_error:
                ctypes.set_last_error(5)
                return 0
            return 32769 if self.oversized else len(self.value) + 1 if self.value else self.empty_capacity
        if self.read_error:
            ctypes.set_last_error(5)
            return 0
        if self.changed:
            return capacity
        buffer.value = self.value
        return len(self.value)
    def set(self, directory):
        if directory is not None:
            raise AssertionError("Only the documented default reset is allowed")
        self.resets += 1
        if self.set_error:
            ctypes.set_last_error(5)
            return 0
        if not self.retained:
            self.value = ""
        return 1


class DllDirectoryContracts(unittest.TestCase):
    def reset(self, kernel):
        with patch.object(ctypes, "WinDLL", return_value=kernel):
            return q.reset_inherited_dll_directory()

    def test_empty_nul_capacity_is_accepted_only_after_actual_buffer_read(self):
        for capacity in (0, 1):
            with self.subTest(capacity=capacity):
                kernel = Kernel(empty_capacity=capacity)
                result = self.reset(kernel)
                self.assertEqual(kernel.resets, 1)
                self.assertTrue(result["inherited_directory_present"])
                self.assertFalse(result["directory_present_after_reset"])
                self.assertEqual(result["verification"], "GetDllDirectoryW_buffer_value")

    def test_genuine_directory_remaining_after_reset_is_refused(self):
        with self.assertRaisesRegex(OSError, "was not reset"):
            self.reset(Kernel(retained=True))

    def test_query_api_error_is_refused(self):
        with self.assertRaises(OSError):
            self.reset(Kernel(query_error=True))

    def test_buffer_read_api_error_is_refused(self):
        with self.assertRaises(OSError):
            self.reset(Kernel(read_error=True))

    def test_set_api_error_is_refused(self):
        with self.assertRaises(OSError):
            self.reset(Kernel(set_error=True))

    def test_oversized_required_buffer_is_refused(self):
        with self.assertRaisesRegex(OSError, "path bound"):
            self.reset(Kernel(oversized=True))

    def test_directory_growth_during_read_is_refused(self):
        with self.assertRaisesRegex(OSError, "changed during verification"):
            self.reset(Kernel(changed=True))

    def test_real_fresh_windows_child_resets_inherited_directory_and_reads_empty_text(self):
        self.assertEqual(os.name, "nt", "This native contract requires the actual Windows gate")
        child = r'''
import ctypes, importlib.util, json, os, pathlib, sys, tempfile
from ctypes import wintypes
assert os.name == "nt" and sys.flags.isolated and sys.dont_write_bytecode
spec = importlib.util.spec_from_file_location("actual_dev4_dll_companion", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
get_directory = kernel.GetDllDirectoryW
get_directory.argtypes = [wintypes.DWORD, wintypes.LPWSTR]
get_directory.restype = wintypes.DWORD
set_directory = kernel.SetDllDirectoryW
set_directory.argtypes = [wintypes.LPCWSTR]
set_directory.restype = wintypes.BOOL
with tempfile.TemporaryDirectory(prefix="dev4 real dll inherited ") as folder:
    try:
        assert set_directory(folder)
        before = ctypes.create_unicode_buffer(32768)
        assert get_directory(len(before), before) > 0 and before.value == folder
        result = module.reset_inherited_dll_directory()
        after = ctypes.create_unicode_buffer(32768)
        ctypes.set_last_error(0)
        written = get_directory(len(after), after)
        assert written == 0 and ctypes.get_last_error() == 0 and after.value == ""
        assert result["reset_to_default"] is True and result["inherited_directory_present"] is True
        print(json.dumps({"status":"PASS","empty_text":True,"capacity_query":get_directory(0,None)}))
    finally:
        assert set_directory(None)
'''
        result = subprocess.run([sys.executable, "-I", "-B", "-c", child, str(PATH)],
            check=False, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        value = json.loads(result.stdout)
        self.assertEqual(value["status"], "PASS")
        self.assertTrue(value["empty_text"])
        self.assertIn(value["capacity_query"], (0,1))


class PreservedSourceExecutionContracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bootstrap = b"def reset_inherited_dll_directory():\n    raise AssertionError('unreplaced reset')\n"
        self.worker = b"import sys\nfrom windows_runtime import reset_inherited_dll_directory\nresult = reset_inherited_dll_directory()\nobserved_argv = list(sys.argv)\n"
        self.pins = {}
        for name, raw in (("windows_runtime.py", self.bootstrap), ("nvda_worker.py", self.worker)):
            (self.root / name).write_bytes(raw)
            self.pins[name] = {"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}

    def tearDown(self):
        self.tmp.cleanup()

    def test_exact_source_is_read_and_same_length_tamper_is_refused(self):
        path = self.root / "nvda_worker.py"
        self.assertEqual(q.checked_original(path, self.pins[path.name]), self.worker)
        path.write_bytes(bytes([self.worker[0] ^ 1]) + self.worker[1:])
        with self.assertRaisesRegex(ValueError, "source identity"):
            q.checked_original(path, self.pins[path.name])

    def test_hardlinked_original_source_is_refused(self):
        original = self.root / "nvda_worker.py"
        linked = self.root / "linked.py"
        os.link(original, linked)
        with self.assertRaisesRegex(ValueError, "source identity"):
            q.checked_original(original, self.pins[original.name])

    def test_only_reset_is_replaced_and_original_argv_and_bytes_are_preserved(self):
        previous = sys.argv
        argv = ["companion.py", "models", "--references", "voices"]
        with patch.object(q, "ORIGINAL_SOURCES", self.pins), patch.object(sys, "argv", argv), \
             patch.object(q, "reset_inherited_dll_directory", return_value={"corrected":True}):
            value = q.run_original(self.root)
            self.assertIs(sys.argv, argv)
        self.assertIs(sys.argv, previous)
        self.assertEqual(value["observed_argv"], [str((self.root / "nvda_worker.py").resolve(strict=True)), *argv[1:]])
        self.assertEqual(value["result"], {"corrected":True})
        self.assertNotIn("windows_runtime", sys.modules)
        self.assertEqual((self.root / "nvda_worker.py").read_bytes(), self.worker)
        self.assertEqual((self.root / "windows_runtime.py").read_bytes(), self.bootstrap)

    def test_callback_and_argv_restore_after_original_worker_raises(self):
        previous = sys.argv
        with patch.object(q, "ORIGINAL_SOURCES", self.pins), \
             patch.object(q, "reset_inherited_dll_directory", side_effect=OSError("retained directory")):
            with self.assertRaisesRegex(OSError, "retained directory"):
                q.run_original(self.root)
        self.assertIs(sys.argv, previous)
        self.assertNotIn("windows_runtime", sys.modules)

    def test_preexisting_bootstrap_module_is_refused_without_mutation(self):
        marker = object()
        with patch.object(q, "ORIGINAL_SOURCES", self.pins), \
             patch.dict(sys.modules, {"windows_runtime":marker}):
            with self.assertRaisesRegex(ValueError, "already loaded"):
                q.run_original(self.root)
            self.assertIs(sys.modules["windows_runtime"], marker)

    def test_worker_changed_after_initial_admission_is_refused_before_execution(self):
        previous = sys.argv
        original = q.checked_original
        calls = 0
        def checked(path, pin):
            nonlocal calls
            raw = original(path, pin)
            calls += 1
            if calls == 2:
                target = self.root / "nvda_worker.py"
                target.write_bytes(bytes([self.worker[0] ^ 1]) + self.worker[1:])
            return raw
        with patch.object(q, "ORIGINAL_SOURCES", self.pins), patch.object(q, "checked_original", checked):
            with self.assertRaisesRegex(ValueError, "source identity"):
                q.run_original(self.root)
        self.assertIs(sys.argv, previous)
        self.assertNotIn("windows_runtime", sys.modules)


if __name__ == "__main__":
    unittest.main()
