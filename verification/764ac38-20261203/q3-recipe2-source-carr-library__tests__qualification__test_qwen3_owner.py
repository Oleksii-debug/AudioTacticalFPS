"""Native qualifier admission/lifetime contracts; no model or network is invoked."""
from __future__ import annotations
from contextlib import contextmanager
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import threading
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HELPERS = ROOT / "scripts/qualification/res09"

def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HELPERS / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

controller = load("qwen3_owner_contracts", "qualify_qwen3_owner.py")

class InstalledProbeContracts(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="qwen3-installed-contract-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve(strict=True)
        self.product, self.prefix = self.root / "product", self.root / "prefix"
        self.site = self.prefix / "Lib/site-packages"
        self.source = self.product / "carr-library/scripts/res09_quality_cases.py"
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes(b"# exact public corpus fixture\n")
        self.quality = ModuleType("res09_quality_cases")
        self.quality.__file__ = str(self.source)
        utility = ModuleType("res09_local_runtime_probe")
        utility.NoCredentials = type("NoCredentials", (), {})
        utility.origin = lambda value: value
        utility.require = controller.require
        utility.verify_receipts = utility.verify_structured_document = lambda *args: None
        with patch.dict(sys.modules, {utility.__name__: utility, self.quality.__name__: self.quality}):
            self.probe = load("qwen3_probe_contracts", "qwen3_installed_probe.py")
        self.module = ModuleType("carr_library.assistant.fixture")
        target = self.site / "carr_library/assistant/fixture.py"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"# exact installed application fixture\n")
        self.module.__file__ = str(target)
        self.raws = {
            "carr-library/scripts/res09_quality_cases.py": self.source.read_bytes(),
            "carr-library/src/carr_library/assistant/fixture.py": target.read_bytes(),
        }

    def git(self, argv, **kwargs):
        self.assertEqual(argv[:2], ["git", "--no-replace-objects"])
        if argv[-1] == "HEAD":
            return (controller.APP + "\n").encode()
        relative = argv[-1].split(":", 1)[1]
        raw = self.raws[relative]
        return (hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() + "\n").encode()

    def admitted(self):
        with patch.object(self.probe.subprocess, "check_output", self.git):
            with patch.object(sys, "prefix", str(self.prefix)), patch.object(sys, "path", []):
                return self.probe.bind_source(self.product, controller.APP, (self.module, self.quality))

    def test_installed_module_and_separate_frozen_corpus_keep_exact_source_hashes(self):
        result = self.admitted()
        self.assertEqual(set(result), set(self.raws))
        self.assertEqual({key: hashlib.sha256(raw).hexdigest() for key, raw in self.raws.items()}, result)

    def test_source_tree_shadow_and_foreign_installed_location_are_refused(self):
        with patch.object(self.probe.subprocess, "check_output", self.git):
            with patch.object(sys, "prefix", str(self.prefix)):
                with patch.object(sys, "path", [str(self.product / "carr-library/src")]):
                    with self.assertRaisesRegex(AssertionError, "shadow"):
                        self.probe.bind_source(self.product, controller.APP, (self.module, self.quality))
        foreign = self.root / "foreign.py"
        foreign.write_bytes(Path(self.module.__file__).read_bytes())
        self.module.__file__ = str(foreign)
        with self.assertRaisesRegex(AssertionError, "exact installed location"):
            self.admitted()

    def test_changed_installed_byte_is_not_relabelled_current_source(self):
        Path(self.module.__file__).write_bytes(b"# changed installed fixture\n")
        with self.assertRaisesRegex(AssertionError, "differs from the selected commit"):
            self.admitted()

    def test_raw_post_is_persisted_before_the_one_unchanged_transport_call_even_on_error(self):
        folder = self.root / "responses"
        folder.mkdir()
        payload = json.dumps({"prompt": '<|im_start|>user\n' +
            json.dumps({"source_text": "Raw source with a lock."}) + '<|im_end|>\n'}).encode()
        profile = SimpleNamespace(local=True)
        events = []
        class Transport:
            def post(inner, selected, route, actual, headers, **options):
                events.append((selected, route, actual, headers, options))
                self.assertEqual(payload, (folder / "request-1.json").read_bytes())
                raise RuntimeError("synthetic original transport failure")
        observed = self.probe.ObservedTransport(Transport(), folder)
        with self.assertRaisesRegex(RuntimeError, "original transport failure"):
            observed.post(profile, "/completion", payload, {}, cancelled="unchanged sentinel")
        self.assertEqual([(profile, "/completion", payload, {}, {"cancelled": "unchanged sentinel"})], events)
        self.assertEqual(1, len(observed.calls))
        self.assertNotIn("response_sha256", observed.calls[0])
        self.assertEqual([], observed.raw)


class OwnerLifetimeContracts(unittest.TestCase):
    def fixture(self, root, *, apply_failure=False, no_ready=False):
        setup = ModuleType("synthetic_qwen3_setup")
        native = root / "native"
        native.mkdir()
        (native / "llama-server.exe").write_bytes(b"synthetic ordinary file, never executed")
        manifest = root / "runtime/qwen3-translation-runtime.json"
        manifest.parent.mkdir()
        manifest.write_bytes(b"{}")
        evidence = root / "evidence"
        (evidence / "run").mkdir(parents=True)
        application = root / "application"
        application.mkdir()
        args = SimpleNamespace(application=application, evidence=evidence, qualification=root, qualification_commit="a"*40)
        events, boundary_calls = [], []
        setup.MODEL, setup.ENDPOINT, setup.LOCK_SHA256 = controller.ALIAS, controller.ENDPOINT, "b"*64
        setup.inputs = lambda: ({"runtime": {"files": {"llama-server.exe": {}}}}, b"lock")
        setup._command = lambda executable, directory: [str(executable), "--model", str(directory / "synthetic.gguf")]
        def owner(command, native, temporary, cancelled, on_ready, diagnostics):
            events.append("owner-start")
            try:
                if not no_ready:
                    on_ready({"endpoint": controller.ENDPOINT, "model_alias": controller.ALIAS,
                              "source_lock_sha256": setup.LOCK_SHA256, "pid": 1})
            finally:
                events.append("owner-settled")
                diagnostics(b"synthetic native diagnostic")
        def announce(info):
            events.append("original-announcement")
        def run(path, *, cancelled=lambda: False, on_ready=lambda info: None, diagnostics=None):
            return setup._own_session(setup._command(native / "llama-server.exe", path.parent),
                                      native, root, cancelled, on_ready, diagnostics)
        def main(argv):
            self.assertEqual(["--start-interactive", "--manifest", str(manifest)], argv)
            self.assertEqual("YES", setup.input("Запустити? / Start? Enter YES: "))
            try:
                setup.run(manifest, on_ready=setup._announce)
                return 0
            except RuntimeError:
                return 1
        setup._own_session, setup._announce, setup.run, setup.main = owner, announce, run, main
        class Boundary:
            def __init__(inner, *unused):
                inner.calls = boundary_calls
            def call(inner, action):
                boundary_calls.append(action)
                if apply_failure and action == "Apply":
                    raise RuntimeError("synthetic partial Apply")
                return {"status": "PASS"}
        class Probe:
            def run(inner, selected):
                events.append("matrix")
                self.assertEqual("both", selected.direction)
                self.assertIsNone(selected.case)
                self.assertEqual(controller.ENDPOINT, selected.origin)
                raise RuntimeError("synthetic matrix failure")
        return args, setup, Probe(), manifest, Boundary, events, boundary_calls

    def check_refusal(self, *, apply_failure=False, no_ready=False):
        with tempfile.TemporaryDirectory(prefix="qwen3-owner-contract-") as temporary:
            root = Path(temporary)
            args, setup, probe, manifest, boundary, events, calls = self.fixture(
                root, apply_failure=apply_failure, no_ready=no_ready)
            originals = {name: getattr(setup, name) for name in ("_own_session", "_announce", "run", "main")}
            report = {}
            with patch.object(controller, "Boundary", boundary), patch.object(controller, "negative_control", return_value=[]):
                with patch.object(controller, "local", lambda value, **kwargs: Path(value)):
                    with self.assertRaisesRegex(AssertionError, "did not complete"):
                        controller.run_delivered_start(args, setup, probe, None, report, threading.Event(), manifest)
            self.assertEqual(["Apply", "Check", "Cleanup"], calls)
            self.assertEqual("PASS", report["start_cli_observation"]["restoration"])
            self.assertEqual(report["start_cli_observation"]["original_callable_sources"],
                             report["start_cli_observation"]["restored_callable_sources"])
            self.assertNotIn("input", vars(setup))
            for name, original in originals.items():
                self.assertIs(original, getattr(setup, name))
            return events, report

    def test_partial_firewall_apply_still_checks_cleans_and_restores_before_refusal(self):
        events, report = self.check_refusal(apply_failure=True)
        self.assertEqual([], events)
        self.assertFalse(report["session_observations"][0]["stock_owner_returned"])

    def test_matrix_failure_settles_original_owner_before_boundary_cleanup_and_restoration(self):
        events, report = self.check_refusal()
        self.assertEqual(["owner-start", "original-announcement", "matrix", "owner-settled"], events)
        self.assertFalse(report["session_observations"][0]["stock_owner_returned"])

    def test_owner_return_without_readiness_never_becomes_a_native_pass(self):
        events, report = self.check_refusal(no_ready=True)
        self.assertEqual(["owner-start", "owner-settled"], events)
        self.assertTrue(report["session_observations"][0]["stock_owner_returned"])

    def test_setup_cli_closes_all_verification_readers_before_complete_runtime_move(self):
        with tempfile.TemporaryDirectory(prefix="qwen3-move-contract-") as temporary:
            root = Path(temporary)
            evidence = root / "evidence"
            evidence.mkdir()
            args = SimpleNamespace(runtime=root / "first", moved_runtime=root / "moved",
                                   converted_inputs=root / "inputs", evidence=evidence)
            args.converted_inputs.mkdir()
            helper = root / "setup.py"
            helper.write_bytes(b"# synthetic CLI fixture\n")
            setup = SimpleNamespace(__file__=str(helper), MANIFEST="qwen3-translation-runtime.json", inputs=lambda: ({}, b"lock"))
            opened, commands = [], []
            def child(command, **kwargs):
                commands.append(command)
                self.assertTrue(kwargs["owned_tree"])
                self.assertEqual(900, kwargs["budget"].timeout)
                (args.runtime / "models").mkdir(parents=True)
                model = args.runtime / "models/first.gguf"
                model.write_bytes(b"synthetic moved bytes")
                (args.runtime / setup.MANIFEST).write_bytes(json.dumps({"files": {"models/first.gguf": {
                    "bytes": model.stat().st_size, "sha256": controller.digest(model)}}}).encode())
                return SimpleNamespace(returncode=0, stdout=b"prepared\n", stderr=b"")
            @contextmanager
            def verified(path, **kwargs):
                with (path.parent / "models/first.gguf").open("rb") as stream:
                    opened.append(stream)
                    try:
                        yield {}, {"models/first.gguf": stream}
                    finally:
                        opened.remove(stream)
            setup.verified_runtime = verified
            process = ModuleType("carr_library.audio.capture_process")
            process.run_process = child
            types = ModuleType("carr_library.audio.capture_types")
            types.AudioBudget = lambda **kwargs: SimpleNamespace(**kwargs)
            renamed = []
            original_rename = controller.os.rename
            def rename(before, after):
                self.assertEqual([], opened)
                renamed.append((before, after))
                return original_rename(before, after)
            modules = {"carr_library": ModuleType("carr_library"), "carr_library.audio": ModuleType("carr_library.audio"),
                       process.__name__: process, types.__name__: types}
            report = {}
            with patch.dict(sys.modules, modules), patch.object(controller.os, "rename", rename):
                moved = controller.install_and_move(args, setup, report, threading.Event())
            self.assertEqual([(args.runtime, args.moved_runtime)], renamed)
            self.assertEqual(["-I", "-B", "-X", "utf8"], commands[0][1:5])
            self.assertIn("--accept-licenses", commands[0])
            self.assertFalse(args.runtime.exists())
            self.assertEqual(args.moved_runtime / setup.MANIFEST, moved)
            self.assertTrue(report["relocation"]["all_files_verified_before_after"])
            self.assertTrue(report["relocation"]["manifest_bytes_unchanged"])
            self.assertEqual([], opened)

if __name__ == "__main__":
    unittest.main()
