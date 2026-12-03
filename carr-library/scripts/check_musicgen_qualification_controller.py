"""Portable qualification controller checks; no models or network acquisition."""
import builtins
from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from carr_library.audio import model_manifest


SCRIPT = Path(__file__).resolve().with_name("musicgen_qualification.py")


def load_controller(name):
    specification = importlib.util.spec_from_file_location(name, SCRIPT)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


qualification = load_controller("musicgen_controller_fixture")


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def capture(self, code, request=None, timeout=5):
        return qualification.capture_worker(Path(sys.executable).resolve(), code,
            {} if request is None else request, root=self.root,
            env=model_manifest.offline_environment(), timeout=timeout)

    def test_windows_import_and_memory_report_do_not_require_resource(self):
        original_import = builtins.__import__

        def without_resource(name, *args, **kwargs):
            if name == "resource":
                raise ImportError("Windows has no resource module")
            return original_import(name, *args, **kwargs)

        with patch.object(sys, "platform", "win32"), patch("builtins.__import__", side_effect=without_resource):
            controller = load_controller("musicgen_windows_import_fixture")
            report = controller.child_memory_measurement()
        self.assertIsNone(report["child_peak_rss_kib"])
        self.assertEqual(report["child_peak_rss_status"], "NOT_MEASURED_ON_WINDOWS")

    def test_windows_manifest_selects_its_actual_complete_prefix_interpreter(self):
        files = {"runtime/python.exe": "1" * 64}
        with patch.object(sys, "platform", "win32"):
            payload = qualification.manifest_payload(files)
            interpreter = qualification.runtime_python(self.root)
        self.assertEqual(interpreter, self.root / "runtime" / "python.exe")
        self.assertIn(payload["settings"]["python"], payload["files"])
        self.assertEqual(payload["revision"], qualification.MODEL_REVISION)
        self.assertEqual(payload["settings"]["source_revision"], qualification.AUDIOCRAFT_REVISION)

    def test_linux_manifest_retains_the_qualified_interpreter_path(self):
        files = {"runtime/bin/python3.11": "2" * 64}
        with patch.object(sys, "platform", "linux"):
            payload = qualification.manifest_payload(files)
            interpreter = qualification.runtime_python(self.root)
        self.assertEqual(interpreter, self.root / "runtime" / "bin" / "python3.11")
        self.assertIn(payload["settings"]["python"], payload["files"])

    def test_windows_distribution_inventory_reads_real_windows_layout(self):
        site = self.root / "runtime" / "Lib" / "site-packages"
        distribution = site / "sample-1.0.dist-info"
        distribution.mkdir(parents=True)
        (site / "sample.py").write_text("value = 1\n", encoding="ascii")
        (distribution / "RECORD").write_text(
            "sample.py,,\nsample-1.0.dist-info/RECORD,,\n", encoding="ascii")
        with patch.object(sys, "platform", "win32"):
            inventory = qualification.distribution_record_counts(self.root)
        self.assertEqual(inventory, {"sample-1.0": {"declared_record_rows": 2, "present_files": 2}})

    def test_distribution_inventory_resolves_relative_prefix_and_rows_consistently(self):
        site = self.root / "runtime" / "Lib" / "site-packages"
        distribution = site / "sample-1.0.dist-info"
        distribution.mkdir(parents=True)
        (site / "sample.py").write_text("value = 1\n", encoding="ascii")
        (distribution / "RECORD").write_text(
            "sample.py,,\nsample-1.0.dist-info/RECORD,,\n", encoding="ascii")
        previous = Path.cwd()
        try:
            os.chdir(self.root.parent)
            with patch.object(sys, "platform", "win32"):
                inventory = qualification.distribution_record_counts(Path(self.root.name))
        finally:
            os.chdir(previous)
        self.assertEqual(inventory, {"sample-1.0": {"declared_record_rows": 2, "present_files": 2}})

    def test_distribution_inventory_still_refuses_traversal_and_absolute_escape(self):
        site = self.root / "runtime" / "Lib" / "site-packages"
        distribution = site / "sample-1.0.dist-info"
        distribution.mkdir(parents=True)
        outside = self.root / "outside.py"
        original = b"unrelated bytes must survive"
        outside.write_bytes(original)
        for name in ("../../../outside.py", str(outside.resolve())):
            with self.subTest(name=name):
                (distribution / "RECORD").write_text(name + ",,\n", encoding="utf-8")
                with patch.object(sys, "platform", "win32"):
                    with self.assertRaisesRegex(ValueError, "escapes the reviewed runtime"):
                        qualification.distribution_record_counts(self.root)
                self.assertEqual(outside.read_bytes(), original)

    def test_actual_owned_worker_has_isolated_utf8_and_readable_unicode_request(self):
        request = {"text": "Українська мова — тест"}
        result = self.capture(
            "import json, sys; request=json.load(sys.stdin); "
            "print(json.dumps(dict(request=request, isolated=sys.flags.isolated, "
            "utf8=sys.flags.utf8_mode), ensure_ascii=False))", request)
        self.assertEqual(json.loads(result), {"request": request, "isolated": 1, "utf8": 1})

    def test_actual_nonzero_worker_remains_failed_with_bounded_diagnostic(self):
        recorded = io.StringIO()
        with redirect_stdout(recorded), self.assertRaisesRegex(RuntimeError, "failed qualification"):
            self.capture("import sys; print('fixture failure', file=sys.stderr); sys.exit(7)")
        report = json.loads(recorded.getvalue())
        self.assertEqual(report["worker_exit"], 7)
        self.assertEqual(report["diagnostics"].strip(), "fixture failure")

    def test_fast_worker_cannot_escape_final_diagnostic_limit(self):
        with self.assertRaisesRegex(ValueError, "byte budget"):
            self.capture("import sys; sys.stdout.write('x' * (128 * 1024 + 1))")

    def test_actual_owned_worker_timeout(self):
        with self.assertRaisesRegex(TimeoutError, "time budget"):
            self.capture("import time; time.sleep(30)", timeout=.05)


if __name__ == "__main__":
    unittest.main()
