"""Inert receiver-boundary contracts; no firewall, preparation or inference runs."""
from __future__ import annotations

from contextlib import ExitStack
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


driver = _load("_nemo_pack_firewall_receiver",
               ROOT / "scripts/qualify_nemo_production_pack.py")
with mock.patch.object(sys, "path", [
        str(ROOT / "scripts/qualification/res07"), str(ROOT / "src"), *sys.path]):
    native = _load("_nemo_pack_firewall_native",
                   ROOT / "scripts/qualification/res07/native_diarization_probe.py")


class ProductionPackFirewallBoundary(unittest.TestCase):
    def test_old_receiver_name_is_rejected_before_process_creation(self):
        with mock.patch.object(native, "run_process") as run:
            with self.assertRaisesRegex(ValueError, "Invalid task-owned firewall rule name"):
                native.observe_firewall("RES07-Native-Pack-" + "a" * 32,
                                        Path("inert-nemo-speech.exe"))
        run.assert_not_called()

    def _worker_boundary(self, cleanup_error):
        with tempfile.TemporaryDirectory() as temporary, ExitStack() as stack:
            root = Path(temporary).resolve()
            work, output = root / "work", root / "evidence"
            pack = work / driver.UNICODE_COMPONENT / "prepared"
            executable = pack / "nemo-speech.exe"
            reviewed = SimpleNamespace(executable=executable, model=pack / "model.gguf")
            metadata = {"files": {"fixture.wav": {}, "reference.rttm": {}}}
            events = []
            original = RuntimeError("inert diagnostic boundary reached")

            def create(context, rule, path, evidence, state):
                events.append(("create", rule, path))
                state["cleanup_required"] = True
                return {"status": "INERT"}

            def observe(rule, path):
                events.append(("observe", rule, path))
                # Exercise the unchanged real name guard and observation parser.
                return native.observe_firewall(rule, path)

            def remove(context, rule, path, evidence):
                events.append(("remove", rule, path))
                if cleanup_error is not None:
                    raise cleanup_error
                return {"status": "INERT"}

            context = SimpleNamespace(initial={"inert": True}, native=SimpleNamespace(
                prepare=mock.Mock(return_value={"manifest_sha256": "0" * 64}),
                review_pack=mock.Mock(return_value=metadata),
                cpu_preflight=mock.Mock(return_value={"status": "INERT"}),
                PCM_FILE="fixture.wav", REFERENCE_FILE="reference.rttm",
                inventory=mock.Mock(return_value={}), observe_firewall=observe))
            row = dict(program=str(executable), rule_active=True,
                       profiles_enabled=[True, True, True], service_running=True)
            process = SimpleNamespace(returncode=0, stdout=json.dumps(row).encode("utf-8"))
            run = stack.enter_context(mock.patch.object(native, "run_process",
                                                         return_value=process))
            stack.enter_context(mock.patch.dict(native.os.environ, {"SystemRoot": str(root)}))
            # Replace this module's platform reference, never global os.name.
            stack.enter_context(mock.patch.object(driver, "os",
                SimpleNamespace(name="nt", fsync=driver.os.fsync)))
            stack.enter_context(mock.patch.object(driver.shutil, "disk_usage",
                                                   return_value=SimpleNamespace(free=4 * 1024**3)))
            stack.enter_context(mock.patch.object(driver, "admit_source_report", return_value={}))
            stack.enter_context(mock.patch.object(driver, "prepare_product_pack", return_value=(
                reviewed, pack, root / "inert-stage", {}, {}, {"status": "INERT"})))
            stack.enter_context(mock.patch.object(driver, "copy_public_file"))
            stack.enter_context(mock.patch.object(driver, "firewall_create", side_effect=create))
            stack.enter_context(mock.patch.object(driver, "firewall_remove", side_effect=remove))
            diagnostic = stack.enter_context(mock.patch.object(
                driver, "diagnostic_native", side_effect=original))
            stack.enter_context(mock.patch.object(driver, "recheck", return_value={"inert": True}))
            stack.enter_context(mock.patch("builtins.print"))

            with self.assertRaises(RuntimeError) as raised:
                driver.worker(context, work, output, root / "inert-source-report.json")

            self.assertIs(raised.exception, original)
            diagnostic.assert_called_once()
            self.assertEqual([row[0] for row in events], ["create", "observe", "remove"])
            self.assertEqual(len({row[1] for row in events}), 1)
            self.assertTrue(all(row[2] == executable for row in events))
            run.assert_called_once()
            arguments = run.call_args
            self.assertEqual(arguments.kwargs["env"]["RES07_RULE_NAME"], events[0][1])
            self.assertIs(arguments.kwargs["owned_tree"], True)
            self.assertIs(arguments.kwargs["allow_failure"], True)
            report = json.loads((output / "worker-report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "FAIL")
            self.assertEqual(report["error"]["message"], str(original))
            self.assertTrue(report["firewall_before"]["enforced"])
            self.assertNotIn("cases", report)
            if cleanup_error is None:
                self.assertEqual(report["firewall_cleanup"], {"status": "INERT"})
                self.assertEqual(report["error"]["notes"], [])
            else:
                self.assertTrue(any("Exact firewall cleanup also failed" in note
                                    and str(cleanup_error) in note
                                    for note in report["error"]["notes"]))

    def test_worker_name_reaches_real_guard_and_exact_owned_cleanup(self):
        self._worker_boundary(None)

    def test_worker_preserves_original_failure_when_exact_cleanup_also_fails(self):
        self._worker_boundary(OSError("inert cleanup failure"))


if __name__ == "__main__":
    unittest.main()
