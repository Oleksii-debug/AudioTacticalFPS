"""Owned-lifetime contracts for the real installed Gemma 4 controller; no model."""
from __future__ import annotations
from contextlib import contextmanager
import importlib.util
import io
import json
from pathlib import Path
import os
import sys
import tempfile
import threading
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / "scripts/qualification/gemma4/qualify_gemma4_owner.py"
SPEC = importlib.util.spec_from_file_location("gemma4_owner_lifetime_contracts", HELPER)
assert SPEC is not None and SPEC.loader is not None
controller = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(controller)


class OwnerLifetimeContracts(unittest.TestCase):
    def fixture(self, root, *, apply_failure=False, no_ready=False,
                wrong_health=False, repeat_health=False, existing_input=False):
        setup = ModuleType("synthetic_gemma4_setup")
        temporary = root / "owned-temporary"
        native = temporary / "native"
        native.mkdir(parents=True)
        worker = native / "worker.py"
        worker.write_bytes(b"# synthetic ordinary worker; never executed\n")
        worker_manifest = native / "manifest.json"
        worker_manifest.write_bytes(b'{"synthetic":true}\n')
        manifest_sha = controller.digest(worker_manifest)
        manifest = root / "runtime/gemma4-translation-runtime.json"
        manifest.parent.mkdir()
        manifest.write_bytes(b"{}")
        evidence = root / "evidence"
        (evidence / "run").mkdir(parents=True)
        application = root / "application"
        application.mkdir()
        args = SimpleNamespace(application=application, evidence=evidence,
                               qualification=root, qualification_commit="a" * 40)
        executable = root / "interpreter/python.exe"
        executable.parent.mkdir()
        executable.write_bytes(b"ordinary synthetic executable; never launched")
        base_executable = root / "base/python.exe"
        base_executable.parent.mkdir()
        base_executable.write_bytes(b"ordinary synthetic base; never launched")
        events, boundary_calls, observations = [], [], []
        setup.MODEL, setup.ENDPOINT, setup.LOCK_SHA256 = controller.ALIAS, controller.ENDPOINT, "b" * 64
        setup.MODEL_INPUT = {"file": "public-synthetic-model.gguf"}
        lock = {"runtime": {"files": {"worker.py": {"bytes": worker.stat().st_size,
                                                   "sha256": controller.digest(worker)}}}}
        setup.inputs = lambda: (lock, b"lock")
        setup._command = lambda directory, identity, model: [
            str(base_executable.resolve(strict=True)), "-I", "-S", "-B",
            str(directory / "worker.py"), str(directory), identity, str(model)]
        setup._optional_failure_diagnostics = lambda temporary: {
            "schema": "resonance-gemma4-optional-diagnostics/1",
            "status": "NOT_AVAILABLE", "complete": False}
        expected_health = {"nonce": "c" * 32, "pid": 123, "manifest_sha256": manifest_sha}
        class JobProcess:
            def __init__(inner):
                inner.pid, inner._job, inner.returncode = 123, object(), None
                inner.stdin, inner.stdout, inner.stderr = io.BytesIO(), io.BytesIO(), io.BytesIO()
                inner._members, inner._verified_members = {}, set()
                inner._process = SimpleNamespace(hProcess=object(), hThread=None)
                inner._carr_family_quiescent = False
            def poll(inner):
                return inner.returncode
        def start(*arguments, **options):
            observations.append("original-owned-launch")
            return JobProcess()
        def stop(process):
            process.returncode, process._job = 1, None
            process._process.hProcess = None
            process._carr_family_quiescent = True
            observations.append("original-owned-settlement")
        setup.start_owned_process, setup.stop_owned_process = start, stop
        def health(expected):
            self.assertEqual(expected_health, expected)
            events.append("original-health")
        def owner(command, native, temporary, identity, cancelled, on_ready, diagnostics):
            self.assertEqual(identity, manifest_sha)
            events.append("owner-start")
            process = setup.start_owned_process(command, cwd=native, stdin_pipe=True)
            try:
                if not no_ready:
                    setup._health(expected_health)
                    if repeat_health:
                        setup._health(expected_health)
                    on_ready({"endpoint": controller.ENDPOINT, "model_label": controller.ALIAS,
                              "source_lock_sha256": setup.LOCK_SHA256,
                              "protocol": "gemma4-12b-translation/1", "nonce": "c" * 32,
                              "manifest_sha256": manifest_sha,
                              "pid": 124 if wrong_health else 123})
            finally:
                setup.stop_owned_process(process)
                for stream in (process.stdin, process.stdout, process.stderr):
                    stream.close()
                events.append("owner-settled")
                diagnostics(b"synthetic native diagnostic")
        def announce(info):
            events.append("original-announcement")
        def run(path, *, cancelled=lambda: False, on_ready=lambda info: None, diagnostics=None):
            model = path.parent / "models" / setup.MODEL_INPUT["file"]
            return setup._own_session(setup._command(native, manifest_sha, model),
                                      native, temporary, manifest_sha, cancelled, on_ready, diagnostics)
        def main(argv):
            self.assertEqual(["--start-interactive", "--manifest", str(manifest)], argv)
            self.assertEqual("YES", setup.input("Запустити? / Start? Enter YES: "))
            try:
                setup.run(manifest, on_ready=setup._announce)
                return 0
            except RuntimeError:
                return 1
        setup._own_session, setup._announce, setup._health = owner, announce, health
        setup.run, setup.main = run, main
        if existing_input:
            setup.input = lambda prompt: "existing original function"
        class Boundary:
            def __init__(inner, *unused):
                inner.calls = boundary_calls
            def call(inner, action):
                events.append("boundary-" + action)
                boundary_calls.append(action)
                if apply_failure and action == "Apply":
                    raise RuntimeError("synthetic partial Apply")
                return {"status": "PASS"}
        class Probe:
            def run(inner, origin, label, output, *, product, source_commit):
                events.append("matrix")
                self.assertEqual(controller.ENDPOINT, origin)
                self.assertEqual(controller.ALIAS, label)
                self.assertEqual(evidence / "run/matrix", output)
                self.assertEqual(application, product)
                self.assertEqual(controller.APP, source_commit)
                raise RuntimeError("synthetic matrix failure")
        class Witness:
            def __init__(inner, owner, pid, observed_native, files):
                self.assertIsInstance(owner, JobProcess)
                self.assertEqual(pid, 456)
                self.assertEqual(observed_native, native)
                self.assertEqual(files, lock["runtime"]["files"])
                inner.owner = owner
                observations.append("witness-created")
            def modules(inner):
                self.assertIsNone(inner.owner.poll())
                observations.append("live-module-observation")
                return {"scope": "finite test-only live module fixture"}
            def settlement(inner):
                self.assertTrue(inner.owner._carr_family_quiescent)
                observations.append("witness-after-original-settlement")
                return {"exact_native_handle_signaled": True}
            def close(inner):
                observations.append("witness-handle-closed")
        def read_live(info):
            self.assertEqual(info["pid"], 123)
            observations.append("live-diagnostics")
            return b'{"synthetic":true}', {"native_pid": 456}
        def check_live(*unused, completed):
            self.assertFalse(completed)
            observations.append("live-diagnostics-admission")
        session = SimpleNamespace(fixture_identity=lambda *args: {"scope": "synthetic original inputs"},
                                  read_live=read_live, check_live=check_live, NativeWitness=Witness)
        core = SimpleNamespace(PROTOCOL="gemma4-12b-translation/1")
        return (args, setup, Probe(), manifest, Boundary, events, boundary_calls, executable,
                base_executable, session, core, JobProcess, observations)

    def check_refusal(self, **options):
        with tempfile.TemporaryDirectory(prefix="gemma4-owner-contract-") as temporary:
            root = Path(temporary).resolve(strict=True)
            (args, setup, probe, manifest, boundary, events, calls, executable,
             base, session, core, job_type, observations) = self.fixture(root, **options)
            names = ("_own_session", "_announce", "_health", "run", "main", "start_owned_process")
            originals = {name: getattr(setup, name) for name in names}
            original_input = vars(setup).get("input")
            report = {}
            message = ("native owner identity" if options.get("wrong_health") else
                       "health repeated" if options.get("repeat_health") else "did not complete")
            job_module = ModuleType("carr_library.audio.windows_job")
            job_module.JobProcess = job_type
            modules = {"carr_library": ModuleType("carr_library"),
                       "carr_library.audio": ModuleType("carr_library.audio"),
                       job_module.__name__: job_module}
            with patch.dict(sys.modules, modules), patch.object(controller, "Boundary", boundary), patch.object(controller, "negative_control", return_value=[]):
                with patch.object(controller.sys, "executable", str(executable)), patch.object(controller.sys, "_base_executable", str(base)):
                    with patch.object(controller, "local", lambda value, **kwargs: Path(value)):
                        with self.assertRaisesRegex(AssertionError, message):
                            controller.run_delivered_start(args, setup, probe, None, report, threading.Event(),
                                                           manifest, session, core, {})
            report["test_observation_order"] = observations
            self.assertEqual(["Apply", "Check", "Cleanup"], calls)
            self.assertEqual("PASS", report["start_cli_observation"]["restoration"])
            self.assertEqual(report["start_cli_observation"]["original_callable_sources"],
                             report["start_cli_observation"]["restored_callable_sources"])
            self.assertEqual(["input", "_announce", "_own_session", "_health", "start_owned_process"],
                             report["start_cli_observation"]["temporary_symbols"])
            if options.get("existing_input"):
                self.assertIs(original_input, setup.input)
            else:
                self.assertNotIn("input", vars(setup))
            for name, original in originals.items():
                self.assertIs(original, getattr(setup, name))
            return events, report

    def test_partial_firewall_apply_checks_cleans_and_restores_without_start(self):
        events, report = self.check_refusal(apply_failure=True)
        self.assertEqual(["boundary-Apply", "boundary-Check", "boundary-Cleanup"], events)
        self.assertFalse(report["session_observations"][0]["stock_owner_returned"])

    def test_matrix_failure_settles_original_owner_before_boundary_cleanup(self):
        events, report = self.check_refusal()
        self.assertEqual(["boundary-Apply", "owner-start", "original-health", "original-announcement",
                          "matrix", "owner-settled", "boundary-Check", "boundary-Cleanup"], events)
        self.assertFalse(report["session_observations"][0]["stock_owner_returned"])
        self.assertEqual(["original-owned-launch", "live-diagnostics", "live-diagnostics-admission",
                          "witness-created", "live-module-observation", "live-diagnostics",
                          "original-owned-settlement", "witness-after-original-settlement",
                          "witness-handle-closed"], report["test_observation_order"])
        self.assertTrue(report["session_observations"][0]["parent_job_settlement"]["exact_native_handle_signaled"])
        self.assertEqual("NOT_AVAILABLE", report["session_observations"][0]["optional_native_failure_evidence"]["status"])

    def test_return_without_readiness_never_becomes_native_pass(self):
        events, report = self.check_refusal(no_ready=True)
        self.assertEqual(["boundary-Apply", "owner-start", "owner-settled",
                          "boundary-Check", "boundary-Cleanup"], events)
        self.assertTrue(report["session_observations"][0]["stock_owner_returned"])

    def test_wrong_native_health_pid_refuses_before_matrix_and_still_settles(self):
        events, report = self.check_refusal(wrong_health=True)
        self.assertNotIn("matrix", events)
        self.assertIn("owner-settled", events)
        self.assertFalse(report["session_observations"][0]["stock_owner_returned"])

    def test_repeated_health_refuses_and_restores_exact_original_functions(self):
        events, report = self.check_refusal(repeat_health=True)
        self.assertEqual(1, events.count("original-health"))
        self.assertNotIn("matrix", events)
        self.assertEqual(1, len(report["start_cli_observation"]["stock_health_observations"]))

    def test_existing_input_binding_is_restored_after_actual_callback_failure(self):
        events, report = self.check_refusal(existing_input=True)
        self.assertIn("matrix", events)
        self.assertEqual("PASS", report["start_cli_observation"]["restoration"])

    def test_setup_closes_verification_readers_before_whole_runtime_move(self):
        with tempfile.TemporaryDirectory(prefix="gemma4-move-contract-") as temporary:
            root = Path(temporary).resolve(strict=True)
            evidence = root / "evidence"
            evidence.mkdir()
            args = SimpleNamespace(runtime=root / "first", moved_runtime=root / "moved", evidence=evidence)
            helper = root / "setup.py"
            helper.write_bytes(b"# synthetic CLI fixture\n")
            lock = {"gguf_header": {"scope": "synthetic finite header"}}
            model = {"bytes": 5, "sha256": "a" * 64}
            setup = SimpleNamespace(__file__=str(helper), MANIFEST="gemma4-translation-runtime.json",
                                    MODEL_INPUT=model, inputs=lambda: (lock, b"lock"))
            opened, commands = [], []
            def child(command, **kwargs):
                commands.append(command)
                self.assertTrue(kwargs["owned_tree"])
                self.assertEqual(3720, kwargs["budget"].timeout)
                (args.runtime / "runtime").mkdir(parents=True)
                archive = args.runtime / "runtime/gemma4-runtime.zip"
                archive.write_bytes(b"synthetic moved archive bytes")
                (args.runtime / setup.MANIFEST).write_bytes(json.dumps({"files": {
                    "runtime/gemma4-runtime.zip": {"bytes": archive.stat().st_size,
                                                       "sha256": controller.digest(archive)}}}).encode())
                prepared = {"status": "PREPARED", "model_label": controller.ALIAS,
                            "endpoint": controller.ENDPOINT, "registered": False,
                            "model_header": lock["gguf_header"],
                            "model_download": {**model, "scope": "complete_pinned_asset",
                                               "complete_model_verified": True}}
                stdout = (json.dumps(prepared) + "\nДалі відкрийте StartGemma4Translation.cmd / Next open StartGemma4Translation.cmd.\n").encode("utf-8")
                return SimpleNamespace(returncode=0, stdout=stdout, stderr=b"")
            @contextmanager
            def verified(path, **kwargs):
                with (path.parent / "runtime/gemma4-runtime.zip").open("rb") as stream:
                    opened.append(stream)
                    try:
                        yield lock, {"runtime/gemma4-runtime.zip": stream}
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
            modules = {"carr_library": ModuleType("carr_library"),
                       "carr_library.audio": ModuleType("carr_library.audio"),
                       process.__name__: process, types.__name__: types}
            report = {}
            with patch.dict(sys.modules, modules), patch.object(controller.os, "rename", rename):
                moved = controller.install_and_move(args, setup, report, threading.Event())
            self.assertEqual([(args.runtime, args.moved_runtime)], renamed)
            self.assertEqual(["-I", "-B", "-X", "utf8"], commands[0][1:5])
            self.assertEqual(["--install", "--accept-licenses", "--output", str(args.runtime)], commands[0][6:])
            self.assertNotIn("--model-source", commands[0])
            self.assertFalse(args.runtime.exists())
            self.assertEqual(args.moved_runtime / setup.MANIFEST, moved)
            self.assertTrue(report["relocation"]["all_files_verified_before_after"])
            self.assertTrue(report["relocation"]["manifest_bytes_unchanged"])
            self.assertEqual((evidence / "setup-stderr.log").read_bytes(), b"")
            self.assertEqual([], opened)

    def test_zero_byte_evidence_is_retained_but_real_hardlink_refuses(self):
        with tempfile.TemporaryDirectory(prefix="gemma4-evidence-contract-") as temporary:
            root = Path(temporary).resolve(strict=True)
            empty = root / "stderr.log"
            empty.write_bytes(b"")
            with patch.object(controller, "local", lambda value, **kwargs: Path(value)):
                record = controller.evidence_inventory(root)
                self.assertEqual({"bytes": 0, "sha256": controller.digest(empty)}, record["stderr.log"])
                os.link(empty, root / "second-name")
                with self.assertRaisesRegex(AssertionError, "nonordinary"):
                    controller.evidence_inventory(root)


if __name__ == "__main__":
    unittest.main()
