"""Failure-only diagnostics; these tests do not attest Windows/NVDA behavior."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import unittest


spec = importlib.util.spec_from_file_location(
    "native_research_failure_probe", Path(__file__).with_name("native_nvda_research_smoke.py"))
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class Control:
    def __init__(self):
        self.value = "synthetic status"
        self.enabled = False

    def GetValue(self):
        return self.value

    def GetName(self):
        return "synthetic input"

    def IsEnabled(self):
        return self.enabled

    def IsThisEnabled(self):
        return True

    def GetCount(self):
        return 0

    def GetSelection(self):
        return -1


class FailureDiagnosticsTests(unittest.TestCase):
    def fixture(self):
        control = Control()
        frame = SimpleNamespace(working=True, busy=True, _closing=False,
                                cancel_event=SimpleNamespace(is_set=lambda: False),
                                _job_control_state=object(), status=control)
        wx = SimpleNamespace(Window=SimpleNamespace(FindFocus=lambda: control))
        return control, frame, wx

    def test_records_actual_native_flags_without_mutating_or_settling(self):
        control, frame, wx = self.fixture()
        result = probe.failure_diagnostics(wx, frame, {"results": control}, thread_frames={})
        self.assertEqual(result["verdict"], "DIAGNOSTIC_ONLY")
        self.assertEqual(result["desktop"], dict(working=True, busy=True, _closing=False,
            cancel_requested=False, control_snapshot_present=True, status="synthetic status"))
        self.assertFalse(result["controls"]["results"]["enabled"])
        self.assertTrue(result["controls"]["results"]["intrinsic_enabled"])
        self.assertEqual(result["controls"]["results"]["count"], 0)
        self.assertEqual(result["controls"]["results"]["selection"], -1)
        self.assertTrue(frame.working and frame.busy)
        self.assertFalse(control.enabled)
        json.dumps(result)

    def test_destroyed_native_control_records_failure_instead_of_masking_checkpoint(self):
        control, frame, wx = self.fixture()
        def destroyed():
            raise RuntimeError("Private exception text must not be copied")
        control.GetValue = control.GetName = control.IsEnabled = destroyed
        result = probe.failure_diagnostics(wx, frame, {"status": control}, thread_frames={})
        self.assertEqual(result["controls"]["status"]["value"], {"observation_error": "RuntimeError"})
        self.assertEqual(result["focus"]["name"], {"observation_error": "RuntimeError"})
        self.assertNotIn("Private exception", json.dumps(result))

    def test_threads_stacks_strings_and_paths_are_bounded_and_locals_not_inspected(self):
        control, frame, wx = self.fixture()
        control.value = "q" * 1000
        class FakeFrame:
            f_code = SimpleNamespace(co_filename="C:\\private\\library\\worker.py", co_name="native_wait")
            f_lineno = 19
            @property
            def f_locals(self):
                raise AssertionError("Frame locals must never be inspected")
            @property
            def f_back(self):
                return self
        result = probe.failure_diagnostics(wx, frame, {}, thread_frames={i: FakeFrame() for i in range(24)})
        self.assertEqual(len(result["desktop"]["status"]), 240)
        self.assertEqual(len(result["threads"]), 16)
        self.assertTrue(result["threads_truncated"])
        for thread in result["threads"]:
            self.assertEqual(len(thread["stack"]), 24)
            self.assertTrue(thread["stack_truncated"])
            self.assertTrue(all(row["file"] == "worker.py" for row in thread["stack"]))
        self.assertNotIn("private", json.dumps(result))

    def test_failure_before_desktop_or_native_focus_exists_remains_observable(self):
        wx = SimpleNamespace(Window=SimpleNamespace(FindFocus=lambda: None))
        result = probe.failure_diagnostics(wx, None, {}, thread_frames={})
        self.assertNotIn('desktop', result)
        self.assertIsNone(result['focus'])
        self.assertEqual(result['controls'], {})
        self.assertEqual(result['threads'], [])


if __name__ == "__main__":
    unittest.main()
