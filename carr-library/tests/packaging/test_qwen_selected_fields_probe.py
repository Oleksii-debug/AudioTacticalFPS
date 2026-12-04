"""Source-only boundary contracts; no model or synthetic result is native evidence."""
from contextlib import ExitStack
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from carr_library.audio.jobs import checked_directory, verified_reader
from carr_library.installation_lease import plain
from carr_library.providers import ProviderProfile, LocalPlanRequest

PROJECT = Path(__file__).resolve().parents[2]


def load_probe():
    path = PROJECT / "scripts/qualify_qwen_selected_fields_installed.py"
    spec = importlib.util.spec_from_file_location("qwen_selected_source_contract", path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def load_bytes(name, path, raw):
    result = types.ModuleType(name)
    result.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), result.__dict__)
    return result


class ProbeContracts(unittest.TestCase):
    def setUp(self):
        self.module = load_probe()
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve(strict=True)
        self.evidence = self.root / "evidence"
        self.evidence.mkdir()
        self.profile = ProviderProfile("source-contract", "Explicit inert source-only profile",
            "openai-compatible", self.module.ENDPOINT, self.module.MODEL, ("llm",), local=True)
        self.request = LocalPlanRequest("llm", "Explicit inert source-only request")
        self.response = b'{"model":"explicit-inert","choices":[]}'
        self.calls = []

        class Delegate:
            def post(inner, profile, route, payload, headers, **options):
                self.calls.append((profile, route, payload, headers, options))
                return self.response

        self.transport = self.module.OneRequest(self.profile, self.request,
            self.evidence, "en", delegate=Delegate())
        self.body = json.dumps({"model": self.module.MODEL,
            "messages": [{"role": "user", "content": self.request.text}],
            "stream": False, "response_format": {"type": "json_object"}}).encode()

    def post(self, **changes):
        selected = dict(profile=self.profile, route="/chat/completions",
                        payload=self.body, headers={})
        selected.update(changes)
        return self.transport.post(**selected)

    def identity(self):
        def read(path, maximum=32 * 1024**2):
            raw = Path(path).read_bytes()
            self.assertLessEqual(len(raw), maximum)
            return raw
        return types.SimpleNamespace(read=read, plain=plain,
            checked_directory=checked_directory, verified_reader=verified_reader, load_bytes=load_bytes)

    def setup_copy(self):
        bundle = self.root / "bundle"
        (bundle / "tools/qwen-setup").mkdir(parents=True)
        sources = {
            "SetupLocalModel.cmd": "packaging/SetupLocalModel.cmd",
            "StartLocalModel.cmd": "packaging/StartLocalModel.cmd",
            "tools/qwen-setup/setup_local_model.py": "packaging/setup_local_model.py",
            **{"tools/qwen-setup/" + name: "packaging/qwen-setup/" + name for name in
               ("source-lock.json", "LLAMA_LICENSE.txt", "LLVM_LICENSE.txt",
                "QWEN_LICENSE.txt", "QWEN_MODEL_CARD.md")}}
        files = {}
        for target, source in sources.items():
            raw = (PROJECT / source).read_bytes()
            (bundle / target).write_bytes(raw)
            files[target] = hashlib.sha256(raw).hexdigest()
        return types.SimpleNamespace(bundle=bundle, product=PROJECT.parent), {"files": files}

    def native_fixture(self):
        work = self.root / "work"
        temp_root = work / "native-temp"
        native = temp_root / "resonance-qwen-owned-abcdefgh/native"
        native.mkdir(parents=True)
        program = native / "llama-server.exe"
        original = b"explicit inert native-shaped source fixture"
        program.write_bytes(original)
        sha = hashlib.sha256(original).hexdigest()
        script = work / "inert-policy.ps1"
        script.write_bytes(b"# no PowerShell execution in this source fixture\n")
        phase = work / "outer-phase.json"
        phase.write_bytes(b"{}\n")
        args = types.SimpleNamespace(work=work, bundle=self.root / "bundle",
            product=PROJECT.parent, runtime_manifest=work / "qwen-runtime/qwen-runtime.json",
            policy_prefix="source-only-fixed-prefix", policy_phase_record=phase,
            policy_phase_sha256=hashlib.sha256(phase.read_bytes()).hexdigest())
        trace = []
        outer = self

        class JobProcess:
            pid = 424242
            _carr_family_quiescent = False
            live = True
            def poll(inner):
                return None if inner.live else 0

        child = JobProcess()
        helper = types.SimpleNamespace()
        helper._command = lambda exe, root: [str(exe), "--model", str(root / "model.gguf")]
        helper._environment = lambda path, temporary: {"PATH": str(path), "TEMP": str(temporary)}

        def start(command, **options):
            outer.assertFalse(guard.native_stream.closed)
            trace.append("original-start")
            return child

        def stop(selected):
            outer.assertIs(selected, child)
            outer.assertFalse(guard.native_stream.closed)
            trace.append("original-stop")
            selected.live = False
            selected._carr_family_quiescent = True
            return True

        helper.start_owned_process, helper.stop_owned_process = start, stop
        identity = self.identity()

        class Observation:
            def __init__(inner, pid, image):
                outer.assertEqual((pid, image), (child.pid, program))
                trace.append("observe")
            def settled(inner):
                outer.assertFalse(child.live)
                trace.append("observed-settled")
                return {"pid": child.pid, "stopped": True}
            def close(inner):
                trace.append("observation-close")

        identity.NativeObservation = Observation
        guard = self.module.ObservedServer(identity, helper, args, self.evidence,
                                          script, hashlib.sha256(script.read_bytes()).hexdigest())

        def policy(command):
            outer.assertEqual(Path(command[0]), outer.root / "inert-windows/System32/WindowsPowerShell/v1.0/powershell.exe")
            trace.append("policy")
            request_path = Path(command[command.index("-Request") + 1])
            response_path = Path(command[command.index("-Response") + 1])
            raw = request_path.read_bytes()
            request = json.loads(raw)
            request_sha = command[command.index("-RequestSha256") + 1]
            outer.assertEqual(hashlib.sha256(raw).hexdigest(), request_sha)
            outer.assertEqual(request["program"], str(program))
            outer.assertEqual(request["sha256"], sha)
            response_path.write_bytes(self.module.document({
                "schema": "resonance.qwen-selected.native-rule/1", "status": "PASS",
                "program": str(program), "program_sha256": sha,
                "request_sha256": request_sha, "policy_prefix": args.policy_prefix}))
            return types.SimpleNamespace(returncode=0, stdout=b"source-only\n", stderr=b"")

        context = ExitStack()
        context.enter_context(patch.dict(self.module.os.environ, {"SystemRoot": str(self.root / "inert-windows")}))
        context.enter_context(patch.object(self.module, "SERVER_BYTES", len(original)))
        context.enter_context(patch.object(self.module, "SERVER_SHA256", sha))
        context.enter_context(patch.object(self.module.tempfile, "gettempdir", return_value=str(temp_root)))
        context.enter_context(patch.object(self.module, "owned_policy", side_effect=policy))
        self.addCleanup(context.close)
        command = helper._command(program, args.runtime_manifest.parent)
        options = {"cwd": native, "env": helper._environment(native, native.parent)}
        return types.SimpleNamespace(guard=guard, helper=helper, identity=identity,
            command=command, options=options, trace=trace, child=child,
            program=program, original=original, start=start, stop=stop, policy=policy)

    def test_two_fresh_public_fields_are_independent_and_outside_system_prompt(self):
        from carr_library.assistant.llm import SYSTEM
        first = self.module.cases()
        self.assertEqual([item["locale"] for item in first], ["en", "uk"])
        self.assertEqual(first[0]["arguments"]["text"], "A  fresh note.\nKeep its punctuation — 29!")
        self.assertEqual(first[1]["arguments"]["title"], "Новий нарис — 43 Ж")
        for item in first:
            self.assertNotIn(item["arguments"]["text"], SYSTEM)
            self.assertNotIn(item["arguments"]["title"], SYSTEM)
            text = self.module.instruction_for(item["arguments"])
            prefix = "Prepare an editable draft from these current user fields: "
            self.assertEqual(json.loads(text.removeprefix(prefix)), item["arguments"])
        first[0]["arguments"]["title"] = "mutated independent source fixture"
        self.assertEqual(self.module.cases()[0]["arguments"]["title"], "Archive draft — 29 Ω")

    def test_reviewed_plan_requires_every_exact_field_and_only_separate_draft_action(self):
        arguments = self.module.cases()[0]["arguments"]
        scope = object()
        plan = lambda data, tool="audio.plan", selected=scope: types.SimpleNamespace(
            scope=selected, steps=(types.SimpleNamespace(tool=tool, arguments=data),))
        self.module.check_reviewed(plan(arguments), scope, arguments)
        changes = [
            {**arguments, "title": "another title"},
            {**arguments, "language": "uk"},
            {**arguments, "text": arguments["text"].replace("  ", " ")},
            {**arguments, "format": "wav"},
            {**arguments, "stems": True},
            {**arguments, "stems": 0},
            {**arguments, "shell": "forbidden extra authority"},
        ]
        for value in changes:
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.module.check_reviewed(plan(value), scope, arguments)
        with self.assertRaises(ValueError):
            self.module.check_reviewed(plan(arguments, "audio.produce"), scope, arguments)
        with self.assertRaises(ValueError):
            self.module.check_reviewed(plan(arguments, selected=object()), scope, arguments)

    def test_one_observed_delegate_preserves_exact_request_and_response_bytes(self):
        result = self.post()
        self.assertIs(result, self.response)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual((self.evidence / "en-request.json").read_bytes(), self.body)
        self.assertEqual((self.evidence / "en-response.bin").read_bytes(), self.response)
        self.assertEqual(self.transport.calls[0]["response_sha256"], hashlib.sha256(self.response).hexdigest())
        self.assertEqual(self.transport.calls[0]["status"], "RECEIVED")

    def test_wrong_route_headers_and_payload_never_reach_delegate(self):
        for changes in ({"route": "/completion"}, {"headers": {"Authorization": "not-permitted"}},
                        {"payload": b"{}"}, {"payload": self.body + b"x"},
                        {"payload": b"x" * (self.module.MAX_REQUEST + 1)}):
            with self.subTest(changes=list(changes)), self.assertRaises((ValueError, json.JSONDecodeError)):
                self.post(**changes)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.transport.calls, [])

    def test_a_completed_model_call_cannot_be_repeated(self):
        self.post()
        with self.assertRaises(ValueError):
            self.post()
        self.assertEqual(len(self.calls), 1)

    def test_uncertain_delegate_failure_also_consumes_the_single_attempt(self):
        error = RuntimeError("explicit uncertain source-only transport failure")
        self.transport.delegate = types.SimpleNamespace(post=lambda *a, **k: (_ for _ in ()).throw(error))
        with self.assertRaises(RuntimeError) as caught:
            self.post()
        self.assertIs(caught.exception, error)
        with self.assertRaises(ValueError):
            self.post()
        self.assertEqual(len(self.transport.calls), 1)
        self.assertEqual(self.transport.calls[0]["status"], "DISPATCH_STARTED")

    def test_request_record_collision_refuses_before_model_dispatch(self):
        path = self.evidence / "en-request.json"
        path.write_bytes(b"original preserved evidence")
        with self.assertRaises(FileExistsError):
            self.post()
        self.assertEqual(self.calls, [])
        self.assertEqual(path.read_bytes(), b"original preserved evidence")
        with self.assertRaises(ValueError):
            self.post()

    def test_oversized_response_is_never_forwarded_or_retried(self):
        self.response = b"x" * (self.module.MAX_RESPONSE + 1)
        with self.assertRaises(ValueError):
            self.post()
        with self.assertRaises(ValueError):
            self.post()
        self.assertEqual(len(self.calls), 1)
        self.assertFalse((self.evidence / "en-response.bin").exists())

    def test_held_content_reads_real_original_bytes_and_restores_position(self):
        path = self.root / "held.bin"
        raw = b"original-file-bytes"
        path.write_bytes(raw)
        with path.open("rb") as stream:
            self.assertEqual(stream.read(4), raw[:4])
            self.assertEqual(self.module.held_bytes(stream, len(raw), hashlib.sha256(raw).hexdigest()), raw)
            self.assertEqual(stream.tell(), 0)

    def test_same_size_overwrite_cannot_hide_in_a_primed_read_buffer(self):
        path = self.root / "held.bin"
        path.write_bytes(b"original")
        with path.open("rb") as stream:
            self.assertEqual(stream.read(1), b"o")
            path.write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "exact bytes"):
                self.module.held_bytes(stream, 8, hashlib.sha256(b"original").hexdigest())
        self.assertEqual(path.read_bytes(), b"modified")

    def test_reader_reset_failure_does_not_replace_the_original_mismatch(self):
        path = self.root / "held.bin"
        path.write_bytes(b"modified")
        with path.open("rb") as stream:
            class Reader:
                count = 0
                def fileno(inner):
                    return stream.fileno()
                def seek(inner, *args):
                    inner.count += 1
                    if inner.count > 1:
                        raise OSError("explicit reset failure")
                    return stream.seek(*args)
            with self.assertRaisesRegex(ValueError, "exact bytes") as caught:
                self.module.held_bytes(Reader(), 8, hashlib.sha256(b"original").hexdigest())
            self.assertTrue(any("reset failure" in note for note in caught.exception.__notes__))

    def test_the_original_eight_setup_files_load_without_any_model_execution(self):
        args, manifest = self.setup_copy()
        with ExitStack() as held:
            helper, records, readers = self.module.hold_setup(held, self.identity(), args, manifest)
            self.assertEqual(len(records), 8)
            self.assertEqual(len(readers), 8)
            self.assertEqual(helper.MODEL, self.module.MODEL)
            self.assertEqual(helper.START_SECONDS, 300)
            self.assertEqual(len(helper.inputs()[0]["runtime"]["files"]), 36)
            self.assertEqual(helper.plan()["model_alias"], self.module.MODEL)

    def test_a_resealed_shipped_helper_cannot_replace_original_source_authority(self):
        args, manifest = self.setup_copy()
        path = args.bundle / self.module.HELPER_NAME
        changed = path.read_bytes() + b"\n# explicit source-contract mutation\n"
        path.write_bytes(changed)
        manifest["files"][self.module.HELPER_NAME] = hashlib.sha256(changed).hexdigest()
        with ExitStack() as held, self.assertRaises(ValueError):
            self.module.hold_setup(held, self.identity(), args, manifest)

    def test_unlisted_or_missing_setup_members_refuse_the_complete_closure(self):
        args, manifest = self.setup_copy()
        original = dict(manifest["files"])
        for changed in ({**original, "tools/qwen-setup/extra.txt": "1" * 64},
                        {k: v for k, v in original.items() if k != "StartLocalModel.cmd"}):
            with self.subTest(count=len(changed)), ExitStack() as held, self.assertRaises(ValueError):
                self.module.hold_setup(held, self.identity(), args, {"files": changed})

    def test_dynamic_policy_precedes_the_only_original_start_and_hold_survives_stop(self):
        value = self.native_fixture()
        with value.guard:
            child = value.helper.start_owned_process(value.command, **value.options)
            self.assertIs(child, value.child)
            self.assertFalse(value.guard.native_stream.closed)
            self.assertTrue(value.helper.stop_owned_process(child))
            self.assertIsNone(value.guard.native_stream)
            # The original helper's temporary-directory cleanup must be able
            # to remove this extra reader after confirmed family settlement.
            value.program.unlink()
        self.assertEqual(value.trace, ["policy", "original-start", "observe",
                                     "original-stop", "observed-settled", "observation-close"])
        self.assertIs(value.helper.start_owned_process, value.start)
        self.assertIs(value.helper.stop_owned_process, value.stop)
        self.assertTrue(value.guard.row["owned_family_stopped"])

    def test_changed_original_argv_or_environment_starts_no_native_child(self):
        value = self.native_fixture()
        with value.guard, self.assertRaises(ValueError):
            value.helper.start_owned_process(value.command + ["--changed"], **value.options)
        self.assertEqual(value.trace, [])
        self.assertIsNone(value.guard.child)

    def test_wrong_policy_receipt_never_delegates_the_original_start(self):
        value = self.native_fixture()
        def wrong(command):
            result = value.policy(command)
            path = Path(command[command.index("-Response") + 1])
            data = json.loads(path.read_bytes())
            data["program_sha256"] = "0" * 64
            path.write_bytes(self.module.document(data))
            return result
        with patch.object(self.module, "owned_policy", side_effect=wrong):
            with value.guard, self.assertRaises(ValueError):
                value.helper.start_owned_process(value.command, **value.options)
        self.assertEqual(value.trace, ["policy"])
        self.assertIsNone(value.guard.child)
        self.assertIsNone(value.guard.native_stream)
        value.program.unlink()

    def test_post_spawn_observation_failure_settles_before_reader_release(self):
        value = self.native_fixture()
        original_error = RuntimeError("explicit post-spawn observation failure")
        value.identity.NativeObservation = lambda *args: (_ for _ in ()).throw(original_error)
        with value.guard, self.assertRaises(RuntimeError) as caught:
            value.helper.start_owned_process(value.command, **value.options)
        self.assertIs(caught.exception, original_error)
        self.assertEqual(value.trace, ["policy", "original-start", "original-stop"])
        self.assertFalse(value.child.live)
        self.assertIsNone(value.guard.native_stream)
        self.assertEqual(value.guard.row["original_stop_delegations"], 1)
        value.program.unlink()

    def test_original_stop_error_after_settlement_is_preserved_without_second_stop(self):
        value = self.native_fixture()
        original_error = RuntimeError("explicit original stop observation failure")
        def stopped_error(child):
            value.stop(child)
            raise original_error
        value.guard.original_stop = stopped_error
        with value.guard:
            child = value.helper.start_owned_process(value.command, **value.options)
            with self.assertRaises(RuntimeError) as caught:
                value.helper.stop_owned_process(child)
            self.assertIs(caught.exception, original_error)
        self.assertEqual(value.trace.count("original-stop"), 1)
        self.assertFalse(value.child.live)
        self.assertIsNone(value.guard.native_stream)
        value.program.unlink()

    def test_an_existing_diagnostic_record_is_never_replaced(self):
        path = self.root / "record.json"
        path.write_bytes(b"original")
        with self.assertRaises(FileExistsError):
            self.module.write_json(path, {"replacement": True})
        self.assertEqual(path.read_bytes(), b"original")

    def test_real_entrypoint_dispatch_retains_and_releases_original_managed_lease(self):
        from carr_library import installation_lease
        managed = self.root / "managed"
        environment = managed / "app/.venv"
        environment.mkdir(parents=True)
        (managed / installation_lease.MARKER).write_text("[installation]\nstate=complete\n", encoding="utf-8")
        (managed / installation_lease.LEASE).write_bytes(b"")
        (environment / ".installation-complete").write_bytes(b"")
        argv = ["prepare", "--bundle", str(managed / "app"),
            "--product", str(PROJECT.parent), "--work", str(self.root / "work"),
            "--source-commit", self.module.PRODUCT, "--source-tree", self.module.PRODUCT_TREE,
            "--bundle-manifest-sha256", "1" * 64, "--probe-sha256", "2" * 64,
            "--output", str(self.root / "work/qwen-runtime"), "--accept-licenses"]
        admitted = []
        def execute(arguments):
            self.assertTrue(installation_lease._application_holds)
            self.assertTrue(arguments.accept_licenses)
            self.assertEqual(arguments.mode, "prepare")
            admitted.append(arguments)
            return 0
        with patch.object(sys, "prefix", str(environment)), patch.object(self.module, "execute", side_effect=execute):
            self.assertEqual(self.module.main(argv), 0)
        self.assertEqual(len(admitted), 1)
        self.assertFalse(installation_lease._application_holds)

    def test_external_socket_requires_actual_integer_windows_access_denied(self):
        class Socket:
            def __init__(inner, error):
                inner.error, inner.closed = error, False
            def settimeout(inner, seconds):
                self.assertEqual(seconds, 3)
            def connect(inner, address):
                self.assertEqual(address, ("1.1.1.1", 443))
                if inner.error is not None:
                    raise inner.error
            def close(inner):
                inner.closed = True
        for code, accepted in ((10013, True), (10060, False), (True, False), (None, False)):
            failure = OSError("explicit source-only socket fixture")
            failure.winerror = code
            value = Socket(failure)
            with patch.object(self.module.socket, "socket", return_value=value):
                if accepted:
                    self.assertEqual(self.module.socket_denial()["winerror"], 10013)
                else:
                    with self.assertRaises(ValueError):
                        self.module.socket_denial()
            self.assertTrue(value.closed)


if __name__ == "__main__":
    unittest.main()
