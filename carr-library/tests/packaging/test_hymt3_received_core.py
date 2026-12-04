"""Actual tiny-file received-core launch guards; no model or product inference."""
from __future__ import annotations
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = ROOT.parent
PATH = ROOT / "scripts/qualify_hymt3_received_core.py"
SPEC = importlib.util.spec_from_file_location("_received_hymt_contract", PATH)
probe = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = probe
SPEC.loader.exec_module(probe)


class SyntheticContext:
    """Synthetic sealed hashes exercise the real original file-reader boundary."""
    def __init__(self, root):
        self.bundle = root / "received core"
        self.bundle.mkdir()
        self.files = {}
        self.paths = []
        for name in ("python.exe", "pythonw.exe"):
            base = "runtime/" + name
            redirector = "runtime/Lib/venv/scripts/nt/" + name
            for relative, raw in (
                    (base, ("ORIGINAL BASE " + name).encode()),
                    (redirector, ("ORIGINAL REDIRECTOR " + name).encode()),
                    (".venv/Scripts/" + name, ("ORIGINAL REDIRECTOR " + name).encode())):
                path = self.bundle / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(raw)
                self.paths.append(path)
                if not relative.startswith(".venv/"):
                    self.files[relative] = hashlib.sha256(raw).hexdigest()
        self.cfg = self.bundle / ".venv/pyvenv.cfg"
        runtime, environment = self.bundle / "runtime", self.bundle / ".venv"
        base = (runtime / "python.exe").resolve()
        self.fields = {
            "home": str(runtime), "include-system-site-packages": "false",
            "version": "3.11.18", "executable": str(base),
            "command": str(base) + " -m venv --without-pip " + str(environment),
        }
        self.write_cfg()
        self.paths.append(self.cfg)
        manifest = json.dumps({"files": self.files}).encode()
        # Archive/source qualification is deliberately outside this tiny fixture.
        publisher = SimpleNamespace(_manifest=lambda raw, _commit: json.loads(raw))
        self.context = (None, publisher, {"bundle": str(self.bundle)}, None,
                        manifest, None, None, None, None)

    def write_cfg(self, *, fields=None, extra=""):
        selected = self.fields if fields is None else fields
        raw = ("".join(key + " = " + value + "\n" for key, value in selected.items()) + extra).encode()
        self.cfg.write_bytes(raw)
        return raw


class ActualReceivedFileContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.fixture = SyntheticContext(self.root)

    def commands(self, body=None):
        observed = []
        def run(label, argv, *, timeout):
            observed.append((label, argv, timeout))
            if body is not None:
                body()
            return "ORIGINAL CHILD RESULT"
        return SimpleNamespace(run=run, report={}), observed

    def invoke(self, commands):
        return probe.run_received(commands, "actual-guard-boundary", ["not-executed"],
            PRODUCT, self.fixture.context, timeout=30)

    def refuse_before_launch(self):
        commands, observed = self.commands()
        with self.assertRaises((ValueError, RuntimeError, OSError)):
            self.invoke(commands)
        self.assertEqual(observed, [])
        self.assertEqual(commands.report, {})

    def test_original_guard_holds_all_six_images_and_configuration(self):
        original = {p: p.read_bytes() for p in self.fixture.paths}
        def while_held():
            for path in self.fixture.paths:
                with path.open("rb") as shared:
                    self.assertEqual(shared.read(), original[path])
                if os.name == "nt":
                    with self.assertRaises(PermissionError):
                        with path.open("r+b"):
                            self.fail("An admitted shared reader allowed a writer.")
        commands, observed = self.commands(while_held)
        self.assertEqual(self.invoke(commands), "ORIGINAL CHILD RESULT")
        self.assertEqual(len(observed), 1)
        row = commands.report["received_interpreter_launches"][0]
        self.assertTrue(row["original_owned_family_settled"])
        self.assertEqual(len(row["images"]), 7)
        for path in self.fixture.paths:
            self.assertEqual(path.read_bytes(), original[path])
            with path.open("r+b") as writable_after_close:
                writable_after_close.write(original[path])

    def test_wrong_home_is_refused_before_any_command(self):
        self.fixture.write_cfg(fields={**self.fixture.fields, "home": str(self.root)})
        self.refuse_before_launch()

    def test_changed_sealed_base_is_refused_before_any_command(self):
        path = self.fixture.bundle / "runtime/python.exe"
        raw = path.read_bytes()
        path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        self.refuse_before_launch()

    def test_changed_stock_redirector_is_refused_before_any_command(self):
        path = self.fixture.bundle / "runtime/Lib/venv/scripts/nt/python.exe"
        raw = path.read_bytes()
        path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        self.refuse_before_launch()

    def test_changed_installed_console_is_refused_before_any_command(self):
        path = self.fixture.bundle / ".venv/Scripts/python.exe"
        raw = path.read_bytes()
        path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        self.refuse_before_launch()

    def test_changed_installed_gui_is_refused_before_any_command(self):
        path = self.fixture.bundle / ".venv/Scripts/pythonw.exe"
        raw = path.read_bytes()
        path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        self.refuse_before_launch()

    def test_duplicate_or_unknown_configuration_fields_are_refused(self):
        for tail in ("home = " + self.fixture.fields["home"] + "\n", "unknown = enabled\n"):
            with self.subTest(tail=tail):
                self.fixture.write_cfg(extra=tail)
                self.refuse_before_launch()

    def test_original_producer_values_cannot_be_relabelled(self):
        for key, value in (
                ("include-system-site-packages", "true"), ("version", "3.11.9"),
                ("executable", str(self.root / "foreign.exe")),
                ("command", self.fixture.fields["command"] + " --copies")):
            with self.subTest(key=key):
                self.fixture.write_cfg(fields={**self.fixture.fields, key: value})
                self.refuse_before_launch()

    def test_configuration_replacement_between_parse_and_hold_is_refused(self):
        original = probe.expected_venv_configuration
        def after_read(raw, bundle):
            result = original(raw, bundle)
            self.fixture.cfg.write_bytes(raw.replace(b"false", b"False"))
            return result
        with patch.object(probe, "expected_venv_configuration", after_read):
            self.refuse_before_launch()

    def test_same_size_late_write_is_prevented_or_detected(self):
        target = self.fixture.bundle / ".venv/Scripts/python.exe"
        raw, info = target.read_bytes(), target.stat()
        changed = bytes([raw[0] ^ 1]) + raw[1:]
        def alter():
            with target.open("r+b") as stream:
                stream.write(changed)
            os.utime(target, ns=(info.st_atime_ns, info.st_mtime_ns))
        if os.name == "nt":
            commands, observed = self.commands(lambda: self.assertRaises(PermissionError, alter))
            self.assertEqual(self.invoke(commands), "ORIGINAL CHILD RESULT")
            self.assertEqual(len(observed), 1)
            self.assertEqual(target.read_bytes(), raw)
        else:
            commands, observed = self.commands(alter)
            with self.assertRaises((ValueError, RuntimeError)):
                self.invoke(commands)
            self.assertEqual(len(observed), 1)
            self.assertEqual(target.read_bytes(), changed)

    def test_original_child_error_survives_late_guard_error(self):
        target = self.fixture.bundle / ".venv/Scripts/python.exe"
        primary = RuntimeError("original owned child failed")
        def fail():
            raw = target.read_bytes()
            try:
                with target.open("r+b") as stream:
                    stream.write(bytes([raw[0] ^ 1]) + raw[1:])
            except PermissionError:
                self.assertEqual(os.name, "nt")
            raise primary
        commands, observed = self.commands(fail)
        with self.assertRaises(RuntimeError) as caught:
            self.invoke(commands)
        self.assertIs(caught.exception, primary)
        self.assertEqual(len(observed), 1)
        self.assertNotIn("received_interpreter_launches", commands.report)
        if os.name != "nt":
            self.assertTrue(any("readback" in note for note in primary.__notes__))

    def test_failed_receipt_does_not_replace_primary(self):
        primary = RuntimeError("actual original child failed")
        path = self.root / "receipt.json"
        with patch.object(probe, "write_json", side_effect=OSError("receipt refused")):
            self.assertIs(probe.publish_final(path, {"status": "FAIL"}, primary), primary)
        self.assertTrue(any("retention" in note for note in primary.__notes__))
        self.assertFalse(path.exists())

    def test_receiver_executes_admitted_bytes_and_refuses_changed_path(self):
        control = self.root / "control"
        path = control / "carr-library/scripts" / probe.RECEIVER_NAME
        path.parent.mkdir(parents=True)
        marker = self.root / "unadmitted-code-executed"
        raw = ('SOURCE_COMMIT = ' + repr(probe.CONFIG["source_commit"]) + '\n'
               'SOURCE_TREE = ' + repr(probe.CONFIG["source_tree"]) + '\n').encode()
        path.write_bytes(raw)
        changed = ("from pathlib import Path\nPath(" + repr(str(marker))
                   + ").write_text('UNADMITTED')\n").encode()
        original, count = probe.ordinary_bytes, 0
        def replace_after_first_read(selected, maximum=probe.MAX_SOURCE_FILE):
            nonlocal count
            result = original(selected, maximum)
            count += 1
            if count == 1:
                path.write_bytes(changed)
            return result
        with patch.object(probe, "CONTROL", control), \
                patch.object(probe, "RECEIVER_BLOB", probe.blob_id(raw)), \
                patch.object(probe, "ordinary_bytes", replace_after_first_read):
            with self.assertRaisesRegex(ValueError, "changed while being loaded"):
                probe.receiver()
        self.assertEqual(count, 2)
        self.assertFalse(marker.exists())

    def test_same_descriptor_hash_ignores_a_primed_buffer(self):
        path = self.root / "primed.bin"
        original, changed = b"a" * 200, b"b" * 200
        path.write_bytes(original)
        with path.open("rb") as held:
            self.assertEqual(held.read(1), b"a")
            with path.open("r+b", buffering=0) as writer:
                writer.write(changed)
            self.assertEqual(probe.held_hash(held, len(changed)), hashlib.sha256(changed).hexdigest())
        self.assertEqual(path.read_bytes(), changed)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ActualReceivedFileContracts)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    record = {"schema": "resonance.received-hymt3-source-contracts/1",
              "tests": result.testsRun, "failures": len(result.failures),
              "errors": len(result.errors), "skipped": len(result.skipped),
              "expected_failures": len(result.expectedFailures),
              "unexpected_successes": len(result.unexpectedSuccesses),
              "model_inputs": "NOT_ACQUIRED", "native_workstation": "NOT_RUN"}
    print(json.dumps(record, ensure_ascii=True, sort_keys=True), flush=True)
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun == 14
                     and not result.skipped and not result.expectedFailures
                     and not result.unexpectedSuccesses else 1)
