"""Model-free proof of the original ACE thread and owned-process observer seams.

The original upstream dispatcher creates a real service-generate thread; its
service body and unused logger are explicitly inert fixtures. Process cases use
the unchanged frozen product engines._run, native owner and cleanup with a real
harmless redirected Python child. No model, Torch, audio or acceptance is loaded.
"""
from __future__ import annotations

from contextlib import ExitStack
from hashlib import sha256
import importlib
import importlib.util
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ace_execution_observer", HERE / "observe_acestep_diffusion.py")
C = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = C
spec.loader.exec_module(C)

PRODUCT = "0eb9fa05721885e83b79dd007ed70ddc49909e71"
THREAD_BLOB = "574a94c1e9882d9490409a3e7ac43c4228b48585"
THREAD_BYTES = 7628
PRODUCT_FILES = {
    "audio/music.py": "496b1c9e248684cccdb6005349bb46be7578bdb7",
    "audio/engines.py": "a38d198d7ff10a3e634f375eab0cac2473bcb174",
    "audio/capture_process.py": "f55ee680c0d1e0924f030c60e1532dcd14670da6",
    "audio/windows_job.py": "64953a31f6949c9f85ff5a2c6426f6126715e473",
}
PRODUCT_ROOT = THREAD_SOURCE = DISPATCH = None
ROWS = {"thread_dispatch": [], "owned_children": []}


def original_dispatch(path):
    raw = C.read_bytes(path, 8192)
    C.require(len(raw) == THREAD_BYTES and C.blob(raw) == THREAD_BLOB,
              "Use only the unchanged original upstream thread dispatcher.")
    def unused_logger(*args, **kwargs):
        raise AssertionError("This immediate inert service must not reach the timeout logger.")
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("loguru", loader=None))
    module.logger = type("InertLogger", (), {"error": staticmethod(unused_logger)})()
    namespace = {"__name__": "original_acestep_thread_fixture", "__file__": str(path)}
    # The exact module's only non-stdlib import is unused on these bounded paths.
    # Its Thread/start/join/exception/result implementation is executed unchanged.
    with patch.dict(sys.modules, {"loguru": module}):
        exec(compile(raw, str(path), "exec", dont_inherit=True, optimize=sys.flags.optimize), namespace)
    C.require(namespace["_DEFAULT_GENERATION_TIMEOUT"] == 600,
              "Do not override the original thread lifetime in the fixture.")
    return namespace["GenerateMusicExecuteMixin"]


class ThreadExecution(unittest.TestCase):
    def setUp(self):
        self.assertIsNone(sys.getprofile())
        self.assertIsNone(threading.getprofile())

    def run_dispatch(self, *, future_threads, fail=False):
        caller = threading.get_ident()
        returned = object()
        original_error = RuntimeError("original inert service failure")
        service_calls, observed, progress = [], [], []
        class Harness(DISPATCH):
            def _start_diffusion_progress_estimator(self, **kwargs):
                return threading.Event(), None
            def service_generate(self, **kwargs):
                service_calls.append({"thread": threading.get_ident(), "name": threading.current_thread().name,
                                      "kwargs": kwargs})
                if fail:
                    raise original_error
                return returned
        target = Harness.service_generate.__code__
        def profile(frame, event, argument):
            if frame.f_code is target and event in ("call", "return"):
                observed.append((event, threading.get_ident(), threading.current_thread().name,
                                 sys.getprofile() is profile, argument is returned))
        inputs = {
            "captions_batch": ["inert original caption"], "lyrics_batch": [""],
            "metas_batch": [{}], "vocal_languages_batch": ["en"],
            "target_wavs_tensor": object(), "repainting_start_batch": [0],
            "repainting_end_batch": [10], "instructions_batch": ["original test instruction"],
            "audio_code_hints_batch": [""], "should_return_intermediate": False,
        }
        def invoke():
            return Harness()._run_generate_music_service_with_progress(
                progress=lambda value, **kwargs: progress.append((value, kwargs)),
                actual_batch_size=1, audio_duration=10.0, inference_steps=8,
                timesteps=None, service_inputs=inputs, refer_audios=None,
                guidance_scale=1.0, actual_seed_list=[42], audio_cover_strength=1.0,
                cover_noise_strength=0.0, use_adg=False, cfg_interval_start=0.0,
                cfg_interval_end=1.0, shift=1.0, infer_method="ode",
                task_type="text2music")
        caught, result = None, None
        if future_threads:
            try:
                with C.profile_execution(profile):
                    result = invoke()
            except RuntimeError as error:
                caught = error
        else:
            old = sys.getprofile()
            try:
                # Reproduce the old observer, not the corrected implementation.
                sys.setprofile(profile)
                result = invoke()
            finally:
                sys.setprofile(old)
        self.assertIsNone(sys.getprofile())
        self.assertIsNone(threading.getprofile())
        self.assertEqual(len(service_calls), 1)
        call = service_calls[0]
        self.assertNotEqual(call["thread"], caller)
        self.assertEqual(call["name"], "service-generate")
        self.assertIs(call["kwargs"]["target_wavs"], inputs["target_wavs_tensor"])
        self.assertIs(call["kwargs"]["captions"], inputs["captions_batch"])
        self.assertEqual((call["kwargs"]["infer_steps"], call["kwargs"]["guidance_scale"],
                          call["kwargs"]["task_type"]), (8, 1.0, "text2music"))
        self.assertFalse(any(t.name == "service-generate" and t.is_alive() for t in threading.enumerate()))
        if fail:
            self.assertIs(caught, original_error)
        else:
            self.assertIsNone(caught)
            self.assertIs(result["outputs"], returned)
            self.assertEqual(result["infer_steps_for_progress"], 8)
        ROWS["thread_dispatch"].append({
            "original_thread_source": THREAD_BLOB, "main_thread": caller,
            "actual_service_thread": call["thread"], "actual_name": call["name"],
            "future_thread_profile": future_threads, "observed_events": [x[0] for x in observed],
            "original_exception_preserved": caught is original_error if fail else None,
            "original_result_preserved": result["outputs"] is returned if result else False,
            "thread_finished": True, "profile_hooks_restored": True,
        })
        return observed

    def test_original_main_thread_only_profile_misses_real_dispatch(self):
        self.assertEqual(self.run_dispatch(future_threads=False), [])

    def test_corrected_profile_observes_original_thread_call_and_return(self):
        rows = self.run_dispatch(future_threads=True)
        self.assertEqual([x[0] for x in rows], ["call", "return"])
        self.assertTrue(all(x[3] for x in rows))
        self.assertTrue(rows[-1][4])

    def test_original_thread_exception_and_hook_restoration_remain(self):
        rows = self.run_dispatch(future_threads=True, fail=True)
        self.assertEqual([x[0] for x in rows], ["call", "return"])
        self.assertTrue(all(x[3] for x in rows))
        self.assertFalse(rows[-1][4])

    def test_active_current_thread_profiler_is_not_replaced(self):
        original = lambda *args: None
        try:
            sys.setprofile(original)
            with self.assertRaisesRegex(ValueError, "Do not replace"):
                with C.profile_execution(lambda *args: None):
                    self.fail("An existing profiler cannot be replaced.")
            self.assertIs(sys.getprofile(), original)
            self.assertIsNone(threading.getprofile())
        finally:
            sys.setprofile(None)

    def test_active_future_thread_profiler_is_not_replaced(self):
        original = lambda *args: None
        try:
            threading.setprofile(original)
            with self.assertRaisesRegex(ValueError, "Do not replace"):
                with C.profile_execution(lambda *args: None):
                    self.fail("An existing future-thread profiler cannot be replaced.")
            self.assertIs(threading.getprofile(), original)
            self.assertIsNone(sys.getprofile())
        finally:
            threading.setprofile(None)

    def test_context_exception_restores_both_hooks_for_the_next_actual_thread(self):
        original = RuntimeError("caller failure")
        with self.assertRaises(RuntimeError) as caught:
            with C.profile_execution(lambda *args: None):
                raise original
        self.assertIs(caught.exception, original)
        self.assertIsNone(sys.getprofile())
        self.assertIsNone(threading.getprofile())
        observed = []
        thread = threading.Thread(target=lambda: observed.append(sys.getprofile()),
                                  name="after-observer-restoration")
        thread.start()
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(observed, [None])


class OriginalOwnedChild(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name).resolve(strict=True)
        self.addCleanup(self.temporary.cleanup)
        self.music = importlib.import_module("carr_library.audio.music")
        self.engines = importlib.import_module("carr_library.audio.engines")
        self.assertIs(self.music._run, self.engines._run)
        self.assertEqual(Path(self.music.__file__).resolve(),
                         PRODUCT_ROOT / "src/carr_library/audio/music.py")
        self.assertEqual(Path(self.engines.__file__).resolve(),
                         PRODUCT_ROOT / "src/carr_library/audio/engines.py")

    def actual_child(self, *, as_path=True, exit_code=0, cancel=False, unrelated=False):
        stage = self.root / ".ace-step-model-free"
        stage.mkdir()
        marker = stage / "child-started.json"
        payload = json.dumps({"stage": str(stage), "package_dir": str(self.root),
                              "ready": str(marker), "unicode": "\u0423\u043a\u0440\u0430\u0457\u043d\u0430 \U0001f3b5"},
                             ensure_ascii=True).encode("ascii")
        stderr = b"actual original owned child \xce\xa9\n"
        worker = (
            "import hashlib,json,pathlib,sys,time\n"
            "raw=sys.stdin.buffer.read(); request=json.loads(raw)\n"
            "sys.stderr.buffer.write(" + repr(stderr) + "); sys.stderr.buffer.flush()\n"
            "sys.stdout.buffer.write(hashlib.sha256(raw).hexdigest().encode('ascii')); sys.stdout.buffer.flush()\n"
            + ("pathlib.Path(request['ready']).write_bytes(b'live'); time.sleep(60)\n" if cancel else "")
            + "raise SystemExit(" + str(exit_code) + ")\n")
        qualifier = type("Qualifier", (), {"observe_public_worker": object(), "MAX_TAIL": 65536})()
        processes, streams, launch_arguments, rows, observations = [], [], [], [], []
        original_start = self.engines.start_owned_process
        original_stop = self.engines.stop_owned_process
        original_run = self.music._run
        original_observer = qualifier.observe_public_worker
        def remember_start(command, **options):
            process = original_start(command, **options)
            processes.append(process)
            streams.append((options["stdin_file"], options["stdout"], options["stderr"]))
            launch_arguments.append(tuple(command))
            return process
        seen_live = []
        def cancelled():
            if cancel and marker.exists():
                seen_live.append(bool(processes) and processes[-1].poll() is None)
                return True
            return False
        binary = self.engines._binary(Path(sys.executable))
        self.assertIsInstance(binary, Path)
        command = [binary if as_path else str(binary), "-I", "-S", "-B", "-u", "-c", worker]
        caught, output = None, None
        with ExitStack() as stack:
            stack.enter_context(patch.object(self.music, "_ACESTEP_WORKER", worker))
            stack.enter_context(patch.object(C, "WORKER_SHA", sha256(worker.encode()).hexdigest()))
            # Only the model-specific child body/activation retention is inert.
            # The real product _binary/_run/start/stop and native streams are not replaced.
            stack.enter_context(patch.object(C, "bootstrap", return_value=worker))
            stack.enter_context(patch.object(C, "copy_observations", lambda *args: None))
            stack.enter_context(patch.object(self.engines, "start_owned_process", remember_start))
            try:
                with C.instrument(self.music, qualifier, self.root, rows):
                    with qualifier.observe_public_worker(self.music, observations):
                        runner = self.engines._run if unrelated else self.music._run
                        output = runner(command, data=payload, cwd=stage, timeout=10, cancelled=cancelled)
            except BaseException as error:
                caught = error
            finally:
                self.assertIs(self.music._run, original_run)
                self.assertIs(qualifier.observe_public_worker, original_observer)
                self.assertIs(self.engines.start_owned_process, remember_start)
                self.assertIs(self.engines.stop_owned_process, original_stop)
        self.assertIs(self.engines.start_owned_process, original_start)
        self.assertEqual(len(processes), 1)
        process = processes[0]
        self.assertIsNotNone(process.returncode)
        self.assertTrue(getattr(process, "_carr_family_quiescent", False))
        self.assertTrue(all(stream.closed for group in streams for stream in group))
        self.assertTrue(all(type(item) is str for item in launch_arguments[0]))
        self.assertEqual(launch_arguments[0], tuple(str(item) for item in command))
        if os.name == "nt":
            self.assertEqual(type(process).__name__, "JobProcess")
            self.assertEqual(type(process).__module__, "carr_library.audio.windows_job")
        if unrelated:
            self.assertEqual(rows, [])
            self.assertEqual(observations, [])
        else:
            self.assertEqual(len(rows), 1)
            self.assertEqual(len(observations), 1)
            self.assertTrue(observations[0]["owned_cleanup_completed"])
            self.assertEqual(observations[0]["returncode"], process.returncode)
            self.assertEqual(observations[0]["stderr_tail"], stderr.decode("utf-8"))
            self.assertEqual(observations[0]["tail_sha256"], sha256(stderr).hexdigest())
            self.assertEqual(rows[0]["stdin_sha256"], sha256(payload).hexdigest())
        ROWS["owned_children"].append({
            "input_executable_type": type(command[0]).__name__,
            "actual_pid": process.pid, "actual_owner": type(process).__module__ + "." + type(process).__name__,
            "actual_returncode": process.returncode, "original_exception": type(caught).__name__ if caught else None,
            "stdin_sha256": sha256(payload).hexdigest(), "actual_stderr_sha256": sha256(stderr).hexdigest(),
            "selected_observations": len(observations), "original_family_quiescent": True,
            "original_streams_closed": True, "cancelled_while_live": any(seen_live),
        })
        return output, caught, rows, observations, payload, seen_live

    def test_actual_original_path_executable_is_observed_after_owned_cleanup(self):
        output, error, rows, observations, payload, live = self.actual_child()
        self.assertIsNone(error)
        self.assertEqual(output, sha256(payload).hexdigest().encode("ascii"))
        self.assertEqual(observations[0]["returncode"], 0)

    def test_original_string_executable_still_has_one_observation(self):
        output, error, rows, observations, payload, live = self.actual_child(as_path=False)
        self.assertIsNone(error)
        self.assertEqual(output, sha256(payload).hexdigest().encode("ascii"))
        self.assertEqual(len(observations), 1)

    def test_unrelated_original_child_does_not_borrow_worker_authority(self):
        output, error, rows, observations, payload, live = self.actual_child(unrelated=True)
        self.assertIsNone(error)
        self.assertEqual(output, sha256(payload).hexdigest().encode("ascii"))
        self.assertEqual(observations, [])

    def test_actual_nonzero_status_remains_original_engine_failure(self):
        output, error, rows, observations, payload, live = self.actual_child(exit_code=7)
        self.assertIsInstance(error, self.engines.EngineUnavailable)
        self.assertEqual(str(error), "Local engine failed with exit code 7.")
        self.assertIsNone(output)
        self.assertEqual(observations[0]["returncode"], 7)

    def test_actual_live_cancellation_preserves_original_failure_and_cleanup(self):
        output, error, rows, observations, payload, live = self.actual_child(cancel=True)
        self.assertIsInstance(error, InterruptedError)
        self.assertEqual(str(error), "Speech operation cancelled.")
        self.assertIsNone(output)
        self.assertTrue(live and all(live))
        self.assertNotEqual(observations[0]["returncode"], 0)

    def test_actual_unicode_stdin_bytes_and_original_stream_lifetime_are_preserved(self):
        output, error, rows, observations, payload, live = self.actual_child()
        self.assertIsNone(error)
        self.assertEqual(json.loads(payload)["unicode"], "\u0423\u043a\u0440\u0430\u0457\u043d\u0430 \U0001f3b5")
        self.assertEqual(output, rows[0]["stdin_sha256"].encode("ascii"))
        self.assertTrue(observations[0]["owned_cleanup_completed"])


def main():
    import argparse
    global PRODUCT_ROOT, THREAD_SOURCE, DISPATCH
    parser = argparse.ArgumentParser()
    parser.add_argument("--product-root", type=Path, required=True)
    parser.add_argument("--thread-source", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    C.require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9)
              and struct.calcsize("P") == 8 and sys.flags.isolated and sys.dont_write_bytecode,
              "Use the actual isolated Windows x64 control interpreter, without model acquisition.")
    PRODUCT_ROOT = C.directory(args.product_root)
    THREAD_SOURCE = args.thread_source.resolve(strict=True)
    original_files = {}
    for name, expected in PRODUCT_FILES.items():
        path = PRODUCT_ROOT / "src/carr_library" / name
        raw = C.read_bytes(path)
        C.require(C.blob(raw) == expected, "The exact original product process source changed: " + name)
        original_files[name] = raw
    DISPATCH = original_dispatch(THREAD_SOURCE)
    sys.path.insert(0, str(PRODUCT_ROOT / "src"))
    suite = unittest.TestSuite([
        unittest.defaultTestLoader.loadTestsFromTestCase(ThreadExecution),
        unittest.defaultTestLoader.loadTestsFromTestCase(OriginalOwnedChild),
    ])
    C.require(suite.countTestCases() == 12, "Require every declared model-free execution contract.")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    unchanged = all(C.read_bytes(PRODUCT_ROOT / "src/carr_library" / name) == raw
                    for name, raw in original_files.items())
    unchanged = unchanged and C.blob(C.read_bytes(THREAD_SOURCE, 8192)) == THREAD_BLOB
    passed = (result.wasSuccessful() and result.testsRun == 12 and not result.skipped
              and not result.expectedFailures and not result.unexpectedSuccesses and unchanged)
    report = {
        "schema": "resonance-acestep-model-free-observer-execution/1",
        "status": "PASS" if passed else "FAIL", "product_sha": PRODUCT,
        "python": sys.version, "tests_run": result.testsRun,
        "failures": len(result.failures), "errors": len(result.errors), "skipped": len(result.skipped),
        "source_files": PRODUCT_FILES, "original_thread_source": THREAD_BLOB,
        "source_unchanged": unchanged, **ROWS,
        "model_acquisition": "NOT_RUN", "model_inference": "NOT_RUN", "music_quality": "NOT_ATTESTED",
        "prior_full_observation": {"run": 47205531805, "job": 144608518947, "status": "FAIL"},
    }
    raw = C.write_json(args.report, report)
    print(raw.decode("ascii"), end="", flush=True)
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
