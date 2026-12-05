"""Owned-lifetime contracts for the real installed MADLAD7 v2 controller; no model."""
from __future__ import annotations
from contextlib import ExitStack, contextmanager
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
HELPER = ROOT / "scripts/qualification/madlad7_v2/qualify_madlad7_v2_owner.py"
SPEC = importlib.util.spec_from_file_location("madlad7_v2_owner_lifetime_contracts", HELPER)
assert SPEC is not None and SPEC.loader is not None
controller = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(controller)


class OwnerLifetimeContracts(unittest.TestCase):
    def fixture(self, root, *, apply_failure=False, no_ready=False,
                wrong_health=False, repeat_health=False, existing_input=False,
                partial_diagnostics=False):
        setup = ModuleType("synthetic_madlad7_v2_setup")
        temporary = root / "owned-temporary"
        temporary.mkdir()
        manifest = root / "runtime/madlad7-v2-runtime.json"
        native = manifest.parent / "runtime"
        native.mkdir(parents=True)
        worker = native / "worker.py"
        worker.write_bytes(b"# synthetic ordinary worker; never executed\n")
        payload = manifest.parent / "payload"
        payload.mkdir()
        worker_manifest = payload / "manifest.json"
        worker_manifest.write_bytes(b'{"synthetic":true}\n')
        manifest_sha = controller.digest(worker_manifest)
        manifest.write_bytes(b"{}")
        bundle = root / "bundle"
        bundle.mkdir()
        evidence = root / "evidence"
        (evidence / "run").mkdir(parents=True)
        application = root / "application"
        application.mkdir()
        args = SimpleNamespace(application=application, evidence=evidence,
                               qualification=root, qualification_commit="a" * 40, bundle=bundle)
        executable = root / "interpreter/python.exe"
        executable.parent.mkdir()
        executable.write_bytes(b"ordinary synthetic executable; never launched")
        base_executable = root / "base/python.exe"
        base_executable.parent.mkdir()
        base_executable.write_bytes(b"ordinary synthetic base; never launched")
        events, boundary_calls, observations = [], [], []
        setup.MODEL, setup.ENDPOINT, setup.LOCK_SHA256 = controller.ALIAS, controller.ENDPOINT, "b" * 64
        lock = {"runtime": {"files": {"worker.py": {"bytes": worker.stat().st_size,
                                                   "sha256": controller.digest(worker)}}}}
        setup.inputs = lambda: (lock, b"lock")
        setup._command = lambda directory, identity, selected_payload: [
            str(base_executable.resolve(strict=True)), "-I", "-S", "-B",
            str(directory / "worker.py"), str(selected_payload), identity]
        def optional(directory):
            if partial_diagnostics:
                return json.loads((directory / "runtime-context/runtime-after.json").read_bytes())
            return {"schema": "resonance-madlad7-v2-optional-diagnostics/2",
                    "status": "NOT_AVAILABLE", "complete": False}
        setup._optional_failure_diagnostics = optional
        if partial_diagnostics:
            (temporary / "runtime-context").mkdir()
            (temporary / "runtime-context/runtime-after.json").write_bytes(b'{"partial":')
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
                              "protocol": controller.PROTOCOL, "engine": controller.ENGINE,
                              "profile_id": controller.PROFILE_ID, "profile_name": controller.PROFILE_NAME,
                              "core_sha256": "d" * 64, "recipe_sha256": "e" * 64, "nonce": "c" * 32,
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
            selected_payload = path.parent / "payload"
            return setup._own_session(setup._command(native, manifest_sha, selected_payload),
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
            def __init__(inner, owner, pid, observed_payload, admission, observed_bundle):
                self.assertIsInstance(owner, JobProcess)
                self.assertEqual(pid, owner.pid)
                self.assertEqual(observed_payload, payload)
                self.assertEqual(admission, {"scope": "finite installed runtime identity"})
                self.assertEqual(observed_bundle, bundle)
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
            return b'{"synthetic":true}', {"runtime_admission": {"scope": "finite installed runtime identity"}}
        def check_live(*unused, completed):
            self.assertFalse(completed)
            observations.append("live-diagnostics-admission")
        session = SimpleNamespace(fixture_identity=lambda *args: {"scope": "synthetic original inputs"},
            read_live=read_live, check_live=check_live, NativeWitness=Witness,
            CORE_SHA256="d" * 64, RECIPE_SHA256="e" * 64)
        core = SimpleNamespace(PROTOCOL=controller.PROTOCOL)
        return (args, setup, Probe(), manifest, Boundary, events, boundary_calls, executable,
                base_executable, session, core, JobProcess, observations)

    def check_refusal(self, **options):
        with tempfile.TemporaryDirectory(prefix="madlad7_v2-owner-contract-") as temporary:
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
            if options.get("partial_diagnostics"):
                report["test_retained_partial"] = (args.evidence / "run/worker-evidence/runtime-context/runtime-after.json").read_bytes()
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
        self.assertEqual("NOT_AVAILABLE", report["session_observations"][0]["optional_native_diagnostics"]["status"])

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
        with tempfile.TemporaryDirectory(prefix="madlad7-v2-move-contract-") as temporary:
            root = Path(temporary).resolve(strict=True)
            evidence = root / "evidence"
            evidence.mkdir()
            args = SimpleNamespace(runtime=root / "first", moved_runtime=root / "moved", evidence=evidence)
            helper = root / "setup.py"
            helper.write_bytes(b"# synthetic CLI fixture\n")
            lock = {"scope": "finite supplied source lock"}
            setup = SimpleNamespace(__file__=str(helper), MANIFEST="madlad7-v2-runtime.json",
                inputs=lambda: (lock, b"lock"), _decode=json.loads)
            def read(path, maximum=16 * 1024**2):
                raw = path.read_bytes()
                self.assertLessEqual(len(raw), maximum)
                return raw
            setup._read = read
            setup.MODEL_FILES = {name: {"bytes": len(name.encode()), "sha256": controller.hashlib.sha256(name.encode()).hexdigest()}
                for name in ("model.bin", "config.json", "shared_vocabulary.json", "sentencepiece.model", "README.md")}
            setup.WHEELS = [{"filename": f"finite-{index}.whl", "bytes": 1,
                "sha256": controller.hashlib.sha256(bytes([index])).hexdigest()} for index in range(4)]
            setup.RUNTIME = {"scope": "finite CPU runtime identity"}
            setup.PREPARATION_FILES = frozenset(("capacity-before.json", "wheel-audit.json",
                                                 "capacity-before-model.json", "preparation.json"))
            opened, commands = [], []
            def row(path):
                return {"bytes": path.stat().st_size, "sha256": controller.digest(path)}
            def child(command, **kwargs):
                commands.append(command)
                self.assertTrue(kwargs["owned_tree"])
                self.assertEqual(3720, kwargs["budget"].timeout)
                for folder in ("runtime", "preparation", "payload/model", "payload/wheels", "payload/site"):
                    (args.runtime / folder).mkdir(parents=True)
                source = args.runtime / "runtime/worker.py"
                source.write_bytes(b"finite ordinary source; never executed")
                for name in setup.MODEL_FILES:
                    (args.runtime / "payload/model" / name).write_bytes(name.encode())
                for index, wheel in enumerate(setup.WHEELS):
                    (args.runtime / "payload/wheels" / wheel["filename"]).write_bytes(bytes([index]))
                (args.runtime / "payload/site/finite.py").write_bytes(b"# no import\n")
                payload_root = args.runtime / "payload"
                files = {path.relative_to(payload_root).as_posix(): row(path)
                         for path in payload_root.rglob("*") if path.is_file()}
                owner = {"scope": "finite owner identity"}
                payload = {"schema": "resonance-madlad7-owner-runtime/2", "status": "PREPARED",
                    "files": files, "model": setup.MODEL_FILES, "wheels": setup.WHEELS,
                    "runtime": setup.RUNTIME, "owner": owner,
                    "python": {"application_commit": controller.APP, "application_tree": controller.TREE}}
                payload_path = payload_root / "manifest.json"
                payload_path.write_bytes(controller.encoded(payload))
                acquired = {"model/" + name: {**item, "status": "PASS", "final_host": "finite.invalid"}
                            for name, item in setup.MODEL_FILES.items()}
                acquired.update({"wheels/" + item["filename"]: {
                    "bytes": item["bytes"], "sha256": item["sha256"], "status": "PASS",
                    "source": "PINNED_OWNER_KIT_ORIGINAL_WHEEL"} for item in setup.WHEELS})
                receipt = {"schema": "resonance-madlad7-owner-runtime-preparation/2", "status": "PASS",
                    "manifest": row(payload_path), "files": files, "owner": owner, "acquired": acquired,
                    "model_import": "NOT_RUN", "inference": "NOT_RUN",
                    "actual_preparation_process": {"mode": "INSTALLED_CORE_VENV_CONTROLLER",
                        "executable": sys.executable, "base_executable": sys._base_executable,
                        "isolated": True, "dont_write_bytecode": True}}
                values = {"preparation.json": receipt,
                    "wheel-audit.json": {"status": "PASS", "dependency_closure": {"status": "PASS"}},
                    "capacity-before.json": {"scope": "finite capacity before"},
                    "capacity-before-model.json": {"scope": "finite capacity before model"}}
                for name, value in values.items():
                    (args.runtime / "preparation" / name).write_bytes(controller.encoded(value))
                preparation = {name: row(args.runtime / "preparation" / name) for name in values}
                static = {"runtime/worker.py": row(source), "payload/manifest.json": row(payload_path)}
                static.update({"preparation/" + name: item for name, item in preparation.items()})
                (args.runtime / setup.MANIFEST).write_bytes(controller.encoded({
                    "files": static, "payload_manifest": row(payload_path), "preparation": preparation}))
                prepared = {"status": "PREPARED", "manifest": str(args.runtime / setup.MANIFEST),
                    "model_label": controller.ALIAS, "endpoint": controller.ENDPOINT,
                    "profile_id": controller.PROFILE_ID, "profile_name": controller.PROFILE_NAME}
                stdout = (json.dumps(prepared) + "\nДалі відкрийте StartMadlad7V2.cmd / Next open StartMadlad7V2.cmd.\n").encode("utf-8")
                return SimpleNamespace(returncode=0, stdout=stdout, stderr=b"")
            @contextmanager
            def verified(path, **kwargs):
                values = json.loads(path.read_bytes())
                with ExitStack() as stack:
                    streams = {name: stack.enter_context((path.parent / name).open("rb"))
                               for name in values["files"]}
                    opened.extend(streams.values())
                    try:
                        yield lock, streams
                    finally:
                        opened.clear()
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
            self.assertTrue(report["relocation"]["static_sources_verified_before_after"])
            self.assertTrue(report["relocation"]["owner_manifest_bytes_unchanged"])
            self.assertTrue(report["relocation"]["payload_manifest_bytes_unchanged"])
            self.assertTrue(report["relocation"]["same_volume_file_identities_unchanged"])
            self.assertEqual(len(report["setup_cli"]["actual_acquired_inputs"]), 9)
            self.assertEqual(set(report["setup_cli"]["preparation_files"]), setup.PREPARATION_FILES)
            for name, item in setup.MODEL_FILES.items():
                self.assertEqual(row(args.moved_runtime / "payload/model" / name), item)
            self.assertEqual((evidence / "setup-stderr.log").read_bytes(), b"")
            self.assertEqual([], opened)

    def test_zero_byte_evidence_is_retained_but_real_hardlink_refuses(self):
        with tempfile.TemporaryDirectory(prefix="madlad7_v2-evidence-contract-") as temporary:
            root = Path(temporary).resolve(strict=True)
            empty = root / "stderr.log"
            empty.write_bytes(b"")
            with patch.object(controller, "local", lambda value, **kwargs: Path(value)):
                record = controller.evidence_inventory(root)
                self.assertEqual({"bytes": 0, "sha256": controller.digest(empty)}, record["stderr.log"])
                os.link(empty, root / "second-name")
                with self.assertRaisesRegex(AssertionError, "nonordinary"):
                    controller.evidence_inventory(root)

    def test_partial_original_context_survives_json_failure_without_masking_original_owner_error(self):
        events, report = self.check_refusal(partial_diagnostics=True)
        entry = report["session_observations"][0]
        self.assertEqual(entry["error"], "RuntimeError: synthetic matrix failure")
        self.assertEqual(entry["optional_native_diagnostics_error"], "JSONDecodeError")
        self.assertEqual(report["test_retained_partial"], b'{"partial":')
        self.assertEqual(entry["original_worker_evidence"]["files"]["runtime-context/runtime-after.json"],
                         {"bytes": 11, "sha256": controller.hashlib.sha256(b'{"partial":').hexdigest()})
        self.assertTrue(entry["parent_job_settlement"]["exact_native_handle_signaled"])
        self.assertEqual(events[-3:], ["owner-settled", "boundary-Check", "boundary-Cleanup"])
        self.assertEqual(report["start_cli_observation"]["restoration"], "PASS")


        # Exercise the actual top-level run() finally after an earlier failure
        # and after an otherwise complete finite route.  There is no native work.
        for has_primary in (True, False):
            for secondary_type in (OSError, TypeError):
                with self.subTest(primary=has_primary, secondary=secondary_type.__name__):
                    with tempfile.TemporaryDirectory(prefix="res09-madlad7-v2-report-") as temporary:
                        root = Path(temporary).resolve()
                        for name in ("application", "qualification", "bundle", "kit", "evidence"):
                            (root / name).mkdir()
                        for name in ("source-proof.json", "kit-receipt.json"):
                            (root / name).write_bytes(b"{}")
                        args = SimpleNamespace(
                            application=root / "application", qualification=root / "qualification",
                            bundle=root / "bundle", kit=root / "kit", evidence=root / "evidence",
                            runtime=root / "runtime", moved_runtime=root / "moved-runtime",
                            source_proof=root / "source-proof.json", kit_receipt=root / "kit-receipt.json",
                            qualification_commit="a" * 40, source_proof_sha256="b" * 64,
                            kit_receipt_sha256="c" * 64)
                        primary = RuntimeError("finite original owner failure")
                        secondary = secondary_type("finite report preservation failure")
                        reports = []
                        source_identity = {"finite_source": "UNCHANGED"}
                        installed_identity = {"finite_installed": "UNCHANGED"}
                        kit_identity = {"source_lock_sha256": "d" * 64}
                        core = SimpleNamespace(RECIPE={"finite_recipe": True})
                        session = SimpleNamespace(CORE_SHA256="e" * 64, RECIPE_SHA256="f" * 64)
                        setup = SimpleNamespace(
                            inputs=lambda: ({}, b"fixed finite source lock"), MODEL=controller.ALIAS,
                            ENDPOINT=controller.ENDPOINT, LOCK_SHA256=kit_identity["source_lock_sha256"],
                            PROTOCOL=controller.PROTOCOL, ENGINE=controller.ENGINE,
                            PROFILE_ID=controller.PROFILE_ID, PROFILE_NAME=controller.PROFILE_NAME,
                            CORE_SHA256=session.CORE_SHA256, RECIPE_SHA256=session.RECIPE_SHA256,
                            RECIPE=core.RECIPE)
                        admission = SimpleNamespace(installed_identity=lambda arguments: installed_identity)
                        helpers = (admission, object(), object(), object(), installed_identity,
                                   session, core, object())
                        fake_sys = SimpleNamespace(
                            platform="win32", version_info=(3, 11, 18), version="finite CORE source fixture",
                            executable=str(root / "bundle/python.exe"), dont_write_bytecode=True,
                            flags=SimpleNamespace(isolated=1, utf8_mode=1))
                        @contextmanager
                        def finite_deadline(seconds):
                            yield threading.Event(), threading.Event()
                        def completed_route(arguments, owner_setup, probe, numeric, report, *unused):
                            report.update(owned_family_stopped=True, quality_rows=64, translation_posts=93,
                                          native_wire_binding={"native_generation_calls": 328,
                                                               "native_score_calls": 2624},
                                          complete_model_after_audit=True)
                        def failed_save(path, value):
                            self.assertEqual(path, args.evidence / "qualification.json")
                            reports.append(dict(value))
                            raise secondary
                        with ExitStack() as stack:
                            stack.enter_context(patch.object(controller, "sys", fake_sys))
                            stack.enter_context(patch.dict(controller.os.environ, {
                                "GITHUB_TOKEN": "", "GH_TOKEN": "", "HF_TOKEN": "",
                                "HUGGING_FACE_HUB_TOKEN": ""}))
                            stack.enter_context(patch.object(controller, "source_identity",
                                                             return_value=source_identity))
                            stack.enter_context(patch.object(controller, "load_helpers",
                                                             side_effect=primary if has_primary else None,
                                                             return_value=helpers))
                            stack.enter_context(patch.object(controller, "kit_identity",
                                                             return_value=kit_identity))
                            stack.enter_context(patch.object(controller, "input_identity", return_value={}))
                            stack.enter_context(patch.object(controller, "load_file", return_value=setup))
                            stack.enter_context(patch.object(controller, "installed_module_origins",
                                                             return_value={}))
                            stack.enter_context(patch.object(controller, "deadline", finite_deadline))
                            stack.enter_context(patch.object(controller, "install_and_move",
                                                             return_value=root / "moved-runtime/config.json"))
                            stack.enter_context(patch.object(controller, "run_delivered_start", completed_route))
                            stack.enter_context(patch.object(controller, "evidence_inventory", return_value={}))
                            stack.enter_context(patch.object(controller, "save", failed_save))
                            with self.assertRaises(BaseException) as raised:
                                controller.run(args)
                        self.assertIs(raised.exception, primary if has_primary else secondary)
                        self.assertEqual(len(reports), 1)
                        self.assertEqual(reports[0]["status"], "FAIL" if has_primary else "PASS")
                        self.assertEqual(reports[0]["source_before"], reports[0]["source_after"])
                        self.assertIsInstance(reports[0]["seconds"], (int, float))
                        if has_primary:
                            self.assertEqual(primary.__notes__, [
                                "Qualification report preservation also failed: " + secondary_type.__name__])
                        else:
                            self.assertEqual(reports[0]["installed_before"], reports[0]["installed_after"])
                            self.assertFalse(hasattr(secondary, "__notes__"))

    def test_retention_is_exclusive_bounded_and_preserves_empty_sink_and_partial_bytes(self):
        with tempfile.TemporaryDirectory(prefix="madlad-v2-original-evidence-") as temporary:
            root = Path(temporary).resolve(strict=True)
            source, output = root / "owned", root / "retained"
            (source / "runtime-context").mkdir(parents=True)
            (source / "madlad7-v2-native-diagnostics.json").write_bytes(b"")
            partial = source / "runtime-context/runtime-after.json"
            partial.write_bytes(b'{"unfinished":')
            with patch.object(controller, "local", lambda value, **kwargs: Path(value)):
                proof = controller.retain_worker_originals(source, output)
                self.assertFalse(proof["parsing_required_for_retention"])
                self.assertEqual(proof["temporary_model_copy_bytes"], 0)
                self.assertEqual((output / "madlad7-v2-native-diagnostics.json").read_bytes(), b"")
                self.assertEqual((output / "runtime-context/runtime-after.json").read_bytes(), b'{"unfinished":')
                with self.assertRaisesRegex(AssertionError, "must be new"):
                    controller.retain_worker_originals(source, output)
                with self.assertRaisesRegex(AssertionError, "ordinary-file bound"):
                    controller.retain_original(partial, root / "too-large", 2)
                self.assertFalse((root / "too-large").exists())
                (source / "unexpected.bin").write_bytes(b"unlisted")
                with self.assertRaisesRegex(AssertionError, "unlisted worker"):
                    controller.retain_worker_originals(source, root / "failed-retention")
                self.assertEqual((root / "failed-retention/runtime-context/runtime-after.json").read_bytes(),
                                 b'{"unfinished":')
                os.link(partial, root / "hardlink")
                with self.assertRaisesRegex(AssertionError, "ordinary-file bound"):
                    controller.retain_original(partial, root / "linked-refused", 64)


if __name__ == "__main__":
    unittest.main()
