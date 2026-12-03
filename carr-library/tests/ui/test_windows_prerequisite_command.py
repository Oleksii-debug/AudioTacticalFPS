"""Actual bounded child-process contracts; no driver/tool or NVDA is executed."""
import ctypes
import importlib.util
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("owned_prerequisite_contract", ROOT / "scripts/windows_prerequisite_command.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


def stopped(pid):
    if os.name == "nt":
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        api.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        api.OpenProcess.restype = ctypes.c_void_p
        api.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        api.WaitForSingleObject.restype = ctypes.c_uint32
        api.CloseHandle.argtypes = [ctypes.c_void_p]
        api.CloseHandle.restype = ctypes.c_int
        handle = api.OpenProcess(0x00101000, False, pid)
        if not handle:
            return ctypes.get_last_error() == 87  # Process no longer exists, not access denied.
        try:
            return api.WaitForSingleObject(handle, 0) == 0
        finally:
            if not api.CloseHandle(handle):
                raise ctypes.WinError(ctypes.get_last_error())
    path = Path("/proc") / str(pid) / "stat"
    try:
        state = path.read_bytes().rsplit(b")", 1)[1].split()[0]
    except FileNotFoundError:
        return True
    return state in (b"Z", b"X")


class RealOwnedCommandTests(unittest.TestCase):
    def run_python(self, source, directory, seconds=2):
        return bridge.execute_command([sys.executable, "-I", "-B", "-X", "utf8", "-c", source], directory, seconds)

    def test_real_nonzero_exit_and_raw_output_are_retained_after_family_settlement(self):
        with TemporaryDirectory() as temporary:
            value, files = self.run_python(
                "import os;os.write(1,'Ї & literal'.encode('utf-8'));os.write(2,b'\\x80diagnostic');raise SystemExit(7)",
                Path(temporary))
        self.assertEqual(value.returncode, 7)
        self.assertEqual(value.stdout, "Ї & literal".encode("utf-8"))
        self.assertEqual(value.stderr, b"\x80diagnostic")
        self.assertEqual({row["path"] for row in files}, set(bridge.SOURCE_MODULES.values()))

    def test_real_stdout_and_stderr_overflow_cannot_be_truncated_into_success(self):
        with TemporaryDirectory() as temporary:
            for descriptor in (1, 2):
                with self.subTest(descriptor=descriptor):
                    started = monotonic()
                    with self.assertRaisesRegex(RuntimeError, "diagnostic output budget"):
                        self.run_python(f"import os;os.write({descriptor},b'x'*({bridge.MAX_LOG}+1))", Path(temporary))
                    self.assertLess(monotonic() - started, 12)

    def test_real_output_at_exact_limit_is_preserved_completely(self):
        with TemporaryDirectory() as temporary:
            value, _ = self.run_python(f"import os;os.write(1,b'x'*{bridge.MAX_LOG})", Path(temporary))
        self.assertEqual(value.returncode, 0)
        self.assertEqual(value.stdout, b"x" * bridge.MAX_LOG)

    def test_real_exited_leader_with_descendant_pipe_holder_fails_and_settles_family(self):
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            pid_path = directory / "descendant.pid"
            source = (
                "import pathlib,subprocess,sys;"
                "child=subprocess.Popen([sys.executable,'-I','-B','-c','import time;time.sleep(30)'],"
                "stdin=subprocess.DEVNULL,stdout=sys.stdout,stderr=sys.stderr);"
                f"pathlib.Path({str(pid_path)!r}).write_text(str(child.pid));"
            )
            started = monotonic()
            with self.assertRaisesRegex(RuntimeError, "diagnostic streams|time allowance"):
                self.run_python(source, directory, seconds=1)
            self.assertLess(monotonic() - started, 12)
            self.assertTrue(pid_path.is_file(), "The real descendant must start before this contract can pass.")
            self.assertTrue(stopped(int(pid_path.read_text())), "The actual descendant remains live after failure.")

    def test_real_live_leader_timeout_stops_only_its_owned_family(self):
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            pid_path = directory / "leader.pid"
            source = f"import os,pathlib,time;pathlib.Path({str(pid_path)!r}).write_text(str(os.getpid()));time.sleep(30)"
            started = monotonic()
            with self.assertRaisesRegex(RuntimeError, "time allowance"):
                self.run_python(source, directory, seconds=1)
            self.assertLess(monotonic() - started, 12)
            self.assertTrue(pid_path.is_file())
            self.assertTrue(stopped(int(pid_path.read_text())))


class OwnedSourceBoundaryTests(unittest.TestCase):
    def test_no_installed_distribution_can_replace_the_exact_source_owner(self):
        with patch.object(bridge.importlib.metadata, "distribution", return_value=object()):
            with self.assertRaisesRegex(AssertionError, "uninstalled"):
                bridge.source_support()

    def test_a_foreign_cached_module_is_rejected_before_launch(self):
        bridge.source_support()
        with patch.dict(sys.modules, {"carr_library.audio.windows_job": SimpleNamespace(__file__=str(ROOT / "unowned.py"))}):
            with self.assertRaises((AssertionError, FileNotFoundError)):
                bridge.source_support()

    def test_generic_runner_error_cannot_synthesize_a_settlement_witness(self):
        process, values, files = bridge.source_support()
        first = RuntimeError("unwitnessed interruption after native creation")
        with patch.object(process, "run_process", side_effect=first), \
             patch.object(process, "wait_for_cleanup") as settle:
            with self.assertRaises(RuntimeError) as observed:
                bridge.execute_command([sys.executable, "-c", "pass"], ROOT, 1)
        self.assertIs(observed.exception, first)
        self.assertEqual(first._prerequisite_family_cleanup, "NOT_CONFIRMED")
        settle.assert_not_called()

    def test_pending_cleanup_is_settled_before_the_first_failure_is_returned(self):
        process, values, files = bridge.source_support()
        owner = SimpleNamespace(quiescent_event=Event())
        first = values.AudioCleanupPending("primary native cleanup failure", cleanup_owner=owner)
        calls = []
        def complete_only_second_wait(error):
            calls.append(error)
            if len(calls) == 1:
                self.assertFalse(owner.quiescent_event.is_set())
                self.assertFalse(hasattr(first, "_prerequisite_family_cleanup"))
            else:
                owner.quiescent_event.set()
        with patch.object(process, "run_process", side_effect=first), \
             patch.object(process, "wait_for_cleanup", side_effect=complete_only_second_wait) as settle:
            with self.assertRaises(values.AudioCleanupPending) as observed:
                bridge.execute_command([sys.executable, "-c", "pass"], ROOT, 1)
        self.assertIs(observed.exception, first)
        self.assertEqual(settle.call_count, 2)
        self.assertEqual(calls, [first, first])
        self.assertEqual(first._prerequisite_family_cleanup, "SETTLED")

    def test_secondary_cleanup_exception_does_not_replace_the_first_failure(self):
        process, values, files = bridge.source_support()
        owner = SimpleNamespace(quiescent_event=Event())
        first = values.AudioCleanupPending("primary owned error", cleanup_owner=owner)
        def settle_then_report_interrupt(error):
            owner.quiescent_event.set()
            raise RuntimeError("secondary settlement error")
        with patch.object(process, "run_process", side_effect=first), \
             patch.object(process, "wait_for_cleanup", side_effect=settle_then_report_interrupt):
            with self.assertRaises(values.AudioCleanupPending) as observed:
                bridge.execute_command([sys.executable, "-c", "pass"], ROOT, 1)
        self.assertIs(observed.exception, first)
        self.assertTrue(any("secondary settlement error" in note for note in first.__notes__))


if __name__ == "__main__":
    unittest.main()
