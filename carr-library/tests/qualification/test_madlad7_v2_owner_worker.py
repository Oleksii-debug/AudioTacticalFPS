"""Consequential installed MADLAD7 v2 bridge controls; no model acquisition."""
from contextlib import contextmanager, redirect_stdout
import copy
from hashlib import sha1, sha256
import http.client
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

ROOT = Path(os.environ.get("TRANSLATION_DIAGNOSTIC_ROOT",
                           str(Path(__file__).resolve().parents[3])))


def load(name, relative):
    path = ROOT / relative
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


worker = load("_madlad7_v2_owner_tests",
              "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_owner_worker.py")
core = load("_madlad7_v2_owner_core",
            "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_core.py")
observed = load("_madlad7_v2_owner_observer",
               "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_backend.py")
fixture = load("_madlad7_v2_owner_fixtures",
               "carr-library/tests/qualification/test_madlad7_v2_core.py")


class StopOwner(BaseException):
    pass


class OwnerContracts(unittest.TestCase):
    def setUp(self):
        self.sp, self.native = fixture.Tokenizer(), fixture.Native()
        self.tape, self.stopping = worker.Tape(), threading.Event()
        self.fatals = []

    def fatal(self, reason, *, native_active):
        self.fatals.append((reason, native_active))
        raise StopOwner(reason)

    def service(self, native=None):
        return worker.BoundedInference(core, observed, self.sp, native or self.native,
                                       self.tape, self.stopping, self.fatal)

    def admitted(self):
        return {"schema": "resonance-madlad7-owner-admitted-runtime/2", "admission": "PASS",
            "manifest_sha256": "a" * 64, "model": dict(worker.MODEL),
            "runtime": dict(worker.RUNTIME), "engine": worker.ENGINE,
            "protocol": worker.PROTOCOL, "profile_id": worker.PROFILE_ID,
            "core_sha256": worker.CORE_SHA256, "recipe_sha256": worker.RECIPE_SHA256,
            "port": worker.PORT, "actual_installed_scope": "FINITE_SOURCE_FIXTURE"}

    def test_exact_installed_v2_identity_refuses_old_recipe_endpoint_and_model(self):
        value = self.admitted()
        retained = worker.admitted_identity(value, "a" * 64)
        self.assertEqual(retained, value)
        self.assertIsNot(retained, value)
        mutations = [("schema", "resonance-madlad7-admitted-runtime/1"),
            ("profile_id", "madlad7-local-v1"), ("port", 18091),
            ("engine", "madlad7-ct2-cpu"), ("protocol", "madlad7b-ct2-translation/1"),
            ("core_sha256", "0" * 64), ("recipe_sha256", "0" * 64),
            ("manifest_sha256", "b" * 64)]
        for key, bad in mutations:
            with self.subTest(key=key):
                candidate = copy.deepcopy(value)
                candidate[key] = bad
                with self.assertRaises(ValueError):
                    worker.admitted_identity(candidate, "a" * 64)
        for section, key, bad in (("model", "sha256", "0" * 64),
                ("runtime", "device", "cuda"), ("runtime", "intra_threads", 4)):
            candidate = copy.deepcopy(value)
            candidate[section][key] = bad
            with self.assertRaises(ValueError):
                worker.admitted_identity(candidate, "a" * 64)

    def test_actual_pid_and_complete_health_are_distinct_from_v1(self):
        identity = worker.health_identity("b" * 32, "a" * 64)
        self.assertEqual(identity["pid"], os.getpid())
        self.assertEqual(identity["port"], 18093)
        self.assertEqual(identity["schema"], "resonance-madlad7-owner/2")
        self.assertEqual(identity["profile_id"], "madlad7-local-v2")
        self.assertEqual(identity["revision"], core.MODEL_ALIAS)
        self.assertEqual(identity["protocol"], core.PROTOCOL)
        self.assertEqual(identity["engine"], core.ENGINE)
        self.assertEqual(identity["recipe_sha256"],
                         sha256(worker.encoded(core.RECIPE)).hexdigest())
        self.assertEqual(identity["core_sha256"], sha256(Path(core.__file__).read_bytes()).hexdigest())
        self.assertEqual(set(identity), {"schema", "nonce", "manifest_sha256", "revision",
            "engine", "protocol", "profile_id", "core_sha256", "recipe_sha256", "port", "pid"})

    def test_startup_lease_is_bounded_exact_and_has_no_command_protocol(self):
        good = {"nonce": "c" * 32, "threads": 2}
        self.assertEqual(worker.startup_line(io.BytesIO(worker.encoded(good) + b"\n")), good)
        for raw in (worker.encoded(good), b"x" * 1025 + b"\n",
                    b'{"nonce":"' + b"c" * 32 + b'","threads":true}\n',
                    b'{"nonce":"' + b"c" * 32 + b'","threads":2,"threads":2}\n',
                    worker.encoded({**good, "command": "anything"}) + b"\n"):
            with self.subTest(length=len(raw)):
                with self.assertRaises((ValueError, UnicodeError)):
                    worker.startup_line(io.BytesIO(raw))

    def test_trace_keeps_complete_unicode_and_reports_eviction_without_truncation(self):
        with mock.patch.object(worker, "TRACE_RECORDS", 2):
            for index in range(3):
                self.tape.add({"phase": "sample", "q": "Оригінал " + str(index)})
        value = self.tape.snapshot()
        self.assertEqual(value["total_records"], 3)
        self.assertEqual(value["retained_records"], 2)
        self.assertEqual(value["dropped_records"], 1)
        self.assertEqual([row["sequence"] for row in value["records"]], [2, 3])
        self.assertEqual(value["records"][-1]["event"]["q"], "Оригінал 2")
        self.assertEqual(value["retained_bytes"],
                         sum(len(worker.encoded(row)) for row in value["records"]))
        value["records"][0]["event"]["q"] = "external mutation"
        self.assertNotEqual(self.tape.snapshot()["records"][0]["event"]["q"], "external mutation")

    def test_trace_refuses_oversized_or_nonfinite_events_before_sequence_commit(self):
        with mock.patch.object(worker, "MAX_EVENT", 64):
            with self.assertRaises(ValueError):
                self.tape.add({"q": "x" * 100})
        for event in ({"score": float("nan")}, {"score": float("inf")}):
            with self.assertRaises(ValueError):
                self.tape.add(event)
        self.assertEqual(self.tape.snapshot()["total_records"], 0)
        self.assertEqual(self.tape.snapshot()["records"], [])

    def test_real_core_complete_candidate_and_score_journal_returns_untouched_text(self):
        service = self.service()
        q = " \tFirst sentence.\nSecond sentence. "
        self.assertEqual(service.infer(q, "en", "uk", disconnected=lambda: False), q)
        self.assertFalse(service.busy)
        self.assertEqual(len(self.native.calls), 2)
        self.assertEqual(len(self.native.score_calls), 16)
        events = [row["event"] for row in self.tape.snapshot()["records"]]
        returned = [row for row in events if row.get("phase") == "request_returned"]
        self.assertEqual(len(returned), 1)
        self.assertEqual(returned[0]["translatedText"], q)
        self.assertEqual(returned[0]["generation_calls"], 2)
        self.assertEqual(returned[0]["score_calls"], 16)
        selections = [row["backend_event"] for row in events
                      if row.get("backend_event", {}).get("phase") == "candidate_selection"]
        self.assertEqual(len(selections), 2)
        self.assertTrue(all(len(row["candidates"]) == 4 for row in selections))
        self.assertEqual(self.fatals, [])

    def test_native_error_is_original_once_and_no_result_is_accepted(self):
        error = RuntimeError("NATIVE_PRIVATE_EXCEPTION_DETAIL")
        def fail(result):
            raise error
        self.native.on_generate = fail
        service = self.service()
        with self.assertRaises(RuntimeError) as caught:
            service.infer("One sentence.", "en", "uk", disconnected=lambda: False)
        self.assertIs(caught.exception, error)
        self.assertEqual(len(self.native.calls), 1)
        self.assertEqual(self.native.score_calls, [])
        self.assertFalse(service.busy)
        raw = worker.encoded(self.tape.snapshot())
        self.assertNotIn(b"NATIVE_PRIVATE_EXCEPTION_DETAIL", raw)
        self.assertNotIn(b"request_returned", raw)

    def blocked(self, reason):
        entered, release = threading.Event(), threading.Event()
        created = []
        original_thread = threading.Thread
        def make_thread(*args, **kwargs):
            thread = original_thread(*args, **kwargs)
            created.append(thread)
            return thread
        def block(result):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("FINITE_FIXTURE_RELEASE_MISSING")
            return result
        self.native.on_generate = block
        clock = types.SimpleNamespace(monotonic=lambda:
            570.0 if reason == "request_deadline" and entered.is_set() else 0.0)
        api = types.SimpleNamespace(Event=threading.Event, Thread=make_thread)
        service = self.service()
        def disconnected():
            if entered.is_set() and reason == "active_parent_stop":
                self.stopping.set()
            return entered.is_set() and reason == "request_disconnected"
        try:
            with mock.patch.object(worker, "time", clock), mock.patch.object(worker, "threading", api):
                with self.assertRaises(StopOwner):
                    service.infer("One sentence.", "en", "uk", disconnected=disconnected)
            self.assertTrue(entered.is_set())
            self.assertEqual(self.fatals, [(reason, True)])
            self.assertEqual(len(self.native.calls), 1)
            self.assertNotIn(b"request_returned", worker.encoded(self.tape.snapshot()))
        finally:
            release.set()
            for thread in created:
                thread.join(2)
                self.assertFalse(thread.is_alive())

    def test_blocked_native_deadline_requires_process_exit_without_unload(self):
        self.blocked("request_deadline")

    def test_blocked_disconnect_or_parent_stop_requires_same_owned_process_exit(self):
        for reason in ("request_disconnected", "active_parent_stop"):
            with self.subTest(reason=reason):
                self.setUp()
                self.blocked(reason)

    def test_completed_result_after_deadline_is_rejected_after_join(self):
        clock = types.SimpleNamespace(now=0.0)
        def expire(result, index):
            if index == 8:
                clock.now = 570.0
            return result
        self.native.on_score = expire
        service = self.service()
        with mock.patch.object(worker, "time",
                               types.SimpleNamespace(monotonic=lambda: clock.now)):
            with self.assertRaises(StopOwner):
                service.infer("One sentence.", "en", "uk", disconnected=lambda: False)
        self.assertEqual(self.fatals, [("request_deadline", False)])
        self.assertFalse(service.busy)
        self.assertEqual(len(self.native.score_calls), 8)
        self.assertNotIn(b"request_returned", worker.encoded(self.tape.snapshot()))
        # A completed call that discovers disconnect can join and discard the
        # result without falsely claiming an active native call was killed.
        self.setUp()
        service = self.service()
        with self.assertRaises(InterruptedError):
            service.infer("One sentence.", "en", "uk",
                          disconnected=lambda: len(self.native.score_calls) == 8)
        self.assertFalse(service.busy)
        self.assertEqual(self.fatals, [])
        self.assertNotIn(b"request_returned", worker.encoded(self.tape.snapshot()))

    def test_thread_start_failure_does_not_claim_active_native_work(self):
        service = self.service()
        class RefusedThread:
            def __init__(self, **kwargs):
                pass
            def start(self):
                raise OSError("FIXED_THREAD_REFUSAL")
        with mock.patch.object(worker, "threading",
                               types.SimpleNamespace(Event=threading.Event, Thread=RefusedThread)):
            with self.assertRaises(OSError):
                service.infer("One sentence.", "en", "uk", disconnected=lambda: False)
        self.assertFalse(service.busy)
        self.assertEqual(self.native.calls, [])
        self.assertEqual(self.fatals, [])

    def test_real_stdin_pipe_eof_requests_idle_stop_and_reader_finishes(self):
        read_fd, write_fd = os.pipe()
        stopping = threading.Event()
        with os.fdopen(read_fd, "rb") as stream:
            thread = threading.Thread(target=worker.parent_lifetime,
                                      args=(stream, stopping), daemon=True)
            thread.start()
            self.assertFalse(stopping.wait(.02))
            os.close(write_fd)
            self.assertTrue(stopping.wait(2))
            thread.join(2)
            self.assertFalse(thread.is_alive())

    @contextmanager
    def server(self):
        service = self.service()
        identity = worker.health_identity("b" * 32, "a" * 64)
        with worker.LoopbackServer(("127.0.0.1", 0), worker.handler(
                core, service, identity, self.tape.snapshot)) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            def call(method, route, body=None, headers=None):
                connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                try:
                    connection.request(method, route, body=body, headers=headers or {})
                    response = connection.getresponse()
                    return response.status, worker.decode(response.read())
                finally:
                    connection.close()
            call.address = server.server_address
            try:
                yield call, service, identity
            finally:
                server.shutdown()
                thread.join(2)
                self.assertFalse(thread.is_alive())

    def test_real_http_catalog_nonce_health_diagnostics_and_exact_four_key_translation(self):
        with self.server() as (call, service, identity):
            with self.assertRaises(OSError):
                worker.LoopbackServer(call.address, worker.handler(core, service, identity, self.tape.snapshot))
            self.assertEqual(call("GET", "/languages"), (200, core.CATALOG))
            self.assertEqual(call("GET", "/health/" + identity["nonce"]), (200, identity))
            self.assertEqual(call("GET", "/diagnostics/" + identity["nonce"])[0], 200)
            self.assertEqual(call("GET", "/health/" + "c" * 32)[0], 404)
            self.assertEqual(call("GET", "/languages", headers={"Origin": "null"})[0], 403)
            q = "One sentence. Друге речення."
            body = worker.encoded({"q": q, "source": "en", "target": "uk", "format": "text"})
            self.assertEqual(call("POST", "/translate", body,
                                  {"Content-Type": "application/json"}),
                             (200, {"translatedText": q}))
        self.assertEqual(len(self.native.calls), 2)
        self.assertEqual(len(self.native.score_calls), 16)
        self.assertEqual(self.fatals, [])

    def test_real_http_refuses_old_oversized_wire_and_format_or_framing_changes(self):
        body = {"q": "A sentence.", "source": "en", "target": "uk", "format": "text"}
        cases = [{key: value for key, value in body.items() if key != "format"},
                 {**body, "format": "html"}, {**body, "reference": "not allowed"},
                 {**body, "source": "auto"}, {**body, "q": "x" * 1001}]
        with self.server() as (call, service, identity):
            for value in cases:
                with self.subTest(keys=sorted(value), length=len(value["q"])):
                    self.assertEqual(call("POST", "/translate", worker.encoded(value),
                                          {"Content-Type": "application/json"})[0], 400)
            self.assertEqual(call("POST", "/translate", worker.encoded(body),
                {"Content-Type": "application/json", "Transfer-Encoding": "chunked"})[0], 400)
            self.assertEqual(call("POST", "/translate", worker.encoded(body),
                {"Content-Type": "application/json", "Origin": "null"})[0], 403)
            self.assertEqual(call("POST", "/other", worker.encoded(body),
                {"Content-Type": "application/json"})[0], 403)
        self.assertEqual(self.native.calls, [])
        self.assertEqual(self.native.score_calls, [])

    def test_complete_private_sink_and_fixed_error_classes_do_not_claim_unload(self):
        value = {"schema": "fixture", "q": "Повний оригінал", "normal_unload": False}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sink.json"
            with path.open("xb+") as stream:
                worker.write_sink(stream, value)
                before = path.read_bytes()
                with mock.patch.object(worker, "SINK_BYTES", 1):
                    with self.assertRaises(RuntimeError):
                        worker.write_sink(stream, value)
                self.assertEqual(path.read_bytes(), before)
            self.assertEqual(worker.decode(path.read_bytes()), value)
        self.assertEqual(worker.safe_type(RuntimeError("PRIVATE")), "RuntimeError")
        class PrivateError(Exception):
            pass
        self.assertEqual(worker.safe_type(PrivateError("PRIVATE")), "Exception")
        with self.assertRaisesRegex(RuntimeError, "^An unhandled owner request failed\\.$"):
            worker.LoopbackServer.handle_error(None, None, None)

    def test_idle_main_imports_before_lease_and_exits_context_before_source_audit(self):
        events = []
        source = io.BytesIO(worker.encoded({"nonce": "b" * 32, "threads": 2}) + b"\n")
        class ImmediateThread:
            def __init__(self, *, target, args, **kwargs):
                self.target, self.args = target, args
            def start(self):
                events.append("lease_started")
                self.target(*self.args)
        class Server:
            def __init__(self, *args):
                pass
            def __enter__(self):
                events.append("listener")
                return self
            def __exit__(self, *args):
                events.append("listener_closed")
            def handle_request(self):
                raise AssertionError("EOF already requested idle stop")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payload, temporary = root / "payload", root / "temporary"
            payload.mkdir()
            temporary.mkdir()
            @contextmanager
            def admitted_runtime(actual_root, actual_hash, *, threads, evidence):
                self.assertEqual((actual_root, actual_hash, threads),
                                 (payload, "a" * 64, 2))
                self.assertEqual(evidence, temporary / "runtime-context")
                events.append("native_imports_and_model_loaded")
                try:
                    yield self.sp, self.native, self.admitted()
                finally:
                    events.append("runtime_after_audit")
            runtime = types.SimpleNamespace(admitted_runtime=admitted_runtime)
            fake_sys = types.SimpleNamespace(version_info=(3, 11, 18),
                flags=types.SimpleNamespace(isolated=1, no_site=1), dont_write_bytecode=True,
                argv=["worker.py", str(payload), "a" * 64],
                stdin=types.SimpleNamespace(buffer=source), stderr=io.StringIO())
            output = io.StringIO()
            with mock.patch.object(worker, "sys", fake_sys), \
                 mock.patch.dict(os.environ, {"TEMP": str(temporary)}), \
                 mock.patch.object(worker, "load_sources",
                    side_effect=lambda *args: (core, observed, runtime, {})), \
                 mock.patch.object(worker, "require_owned_job", side_effect=lambda: events.append("job")), \
                 mock.patch.object(worker, "network_guard"), \
                 mock.patch.object(worker, "LoopbackServer", Server), \
                 mock.patch.object(worker, "threading",
                    types.SimpleNamespace(Event=threading.Event, Lock=threading.Lock, Thread=ImmediateThread)), \
                 mock.patch.object(worker, "audit_sources",
                    side_effect=lambda sources: events.append("source_after_audit")), \
                 mock.patch.object(worker, "STARTED", time.monotonic()), redirect_stdout(output):
                worker.main()
            value = worker.decode((temporary / "madlad7-v2-native-diagnostics.json").read_bytes())
            self.assertTrue(value["normal_runtime_after_audit"])
            self.assertTrue(value["normal_source_after_audit"])
            self.assertFalse(value["forced_process_exit"])
            self.assertEqual(value["startup_admission"], "PASS")
            self.assertLess(events.index("native_imports_and_model_loaded"), events.index("lease_started"))
            self.assertLess(events.index("runtime_after_audit"), events.index("source_after_audit"))
            self.assertEqual(worker.decode(output.getvalue().encode("utf-8"))["pid"], os.getpid())

    def test_unbound_or_tampered_source_cannot_be_loaded(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("madlad7_v2_core.py", "madlad7_v2_backend.py"):
                (root / name).write_bytes((ROOT / "carr-library/scripts/qualification/madlad7_v2" / name).read_bytes())
            (root / "wheel_admission.py").write_bytes((ROOT /
                "carr-library/scripts/qualification/madlad7/wheel_admission.py").read_bytes())
            from contextlib import ExitStack
            pins = copy.deepcopy(worker.SOURCE_PINS)
            pins["madlad7_owner_runtime.py"] = {"bytes": 0, "sha256": "UNBOUND", "blob": "UNBOUND"}
            with mock.patch.object(worker, "SOURCE_PINS", pins), ExitStack() as held:
                with self.assertRaisesRegex(ValueError, "not yet bound"):
                    worker.load_sources(root, held)
            changed = root / "madlad7_v2_core.py"
            raw = changed.read_bytes()
            changed.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
            with ExitStack() as held:
                with self.assertRaises(ValueError):
                    worker.load_sources(root, held)
        self.assertEqual(self.native.calls, [])

    def test_real_child_process_exits_on_blocked_native_deadline_without_finalizing_work(self):
        # No weights or native library: a real blocked stdlib thread establishes
        # process-exit preemption, independently of finite mock clock controls.
        code = r'''
import importlib.util,json,os,pathlib,sys,threading,types
path,output=map(pathlib.Path,sys.argv[1:])
spec=importlib.util.spec_from_file_location("_owner_exit_fixture",path)
worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(worker)
entered=threading.Event()
class Core:
    def infer(self,*args,**kwargs):
        entered.set()
        threading.Event().wait(60)
        (output/"unexpected-native-return").write_text("BAD")
class Observed:
    ObservedTokenizer=staticmethod(lambda *args: object())
    ObservedTranslator=staticmethod(lambda *args: object())
def fatal(reason,*,native_active):
    (output/"forced.json").write_text(json.dumps({"reason":reason,"native_active":native_active}))
    os._exit(73)
worker.time=types.SimpleNamespace(monotonic=lambda:570.0 if entered.is_set() else 0.0)
service=worker.BoundedInference(Core(),Observed(),object(),object(),worker.Tape(),threading.Event(),fatal)
class RuntimeContext:
    def __enter__(self):
        return self
    def __exit__(self,*args):
        (output/"unexpected-unload").write_text("BAD")
with RuntimeContext():
    service.infer("A source.","en","uk",disconnected=lambda:False)
(output/"unexpected-infer-return").write_text("BAD")
'''
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            process = subprocess.Popen([sys.executable, "-I", "-S", "-B", "-X", "utf8",
                "-c", code, str(Path(worker.__file__)), str(root)],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                stdout, stderr = process.communicate(timeout=5)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
            self.assertEqual(process.returncode, 73, stderr.decode("utf-8", errors="replace"))
            self.assertEqual(stdout, b"")
            self.assertEqual(json.loads((root / "forced.json").read_text()),
                             {"reason": "request_deadline", "native_active": True})
            self.assertFalse((root / "unexpected-native-return").exists())
            self.assertFalse((root / "unexpected-infer-return").exists())
            self.assertFalse((root / "unexpected-unload").exists())


if __name__ == "__main__":
    unittest.main()
