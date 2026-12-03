"""Portable exact-JobProcess ownership contracts; no native NVDA/audio result."""
from __future__ import annotations

import ctypes as C
from contextlib import contextmanager
import hashlib
import importlib.util
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value


old = module("_nvda_job_original_fixtures", ROOT / "tests/ui/test_windows_process_loopback.py")
m = old.m
caller = module("_nvda_job_caller_contracts", ROOT / "scripts/windows_nvda_process_loopback_smoke.py")
support_module = m._sibling("nvda_owned_process.py", "_process_loopback_jobs")
family = m.owned_job_support()


def number(value):
    return value.value if hasattr(value, "value") else value


@contextmanager
def native_field(value, name, replacement):
    """ctypes fields must be restored, never deleted by mock teardown."""
    original = getattr(value, name)
    try:
        setattr(value, name, replacement)
        yield
    finally:
        setattr(value, name, original)


class NativeFamily:
    """Explicit Win32 boundary for the actual unchanged JobProcess cleanup code."""
    def __init__(self, image):
        self.leader_live = True
        self.child_done = threading.Event()
        self.child_waiting = threading.Event()
        self.membership, self.member_query = True, True
        self.calls, self.closed = [], []
        self.before_close = None
        self.owner = family.jobs.JobProcess.__new__(family.jobs.JobProcess)
        owner = self.owner
        owner.args, owner.pid, owner.returncode = [str(image)], 201, None
        owner._process = family.jobs._ProcessInfo()
        owner._process.hProcess, owner._process.hThread, owner._process.dwProcessId = 11, None, 201
        owner._job, owner._members, owner._verified_members = 9, {}, set()
        owner._cleanup_lock = threading.Lock()
        owner.stdin = owner.stdout = owner.stderr = None
        owner._api = SimpleNamespace(
            WaitForSingleObject=self.wait, GetExitCodeProcess=self.exit_code,
            CloseHandle=self.close, OpenProcess=self.open_process,
            IsProcessInJob=self.belongs, TerminateProcess=self.terminate)
        owner._process_ids = lambda: tuple(
            ([201] if self.leader_live else []) + ([] if self.child_done.is_set() else [202]))
        owner._active_processes = lambda: len(owner._process_ids())

    def open_process(self, access, inherit, pid):
        self.calls.append(("open", access, inherit, pid))
        return 1000 + pid

    def belongs(self, handle, job, output):
        self.calls.append(("membership", number(handle), number(job)))
        C.cast(output, C.POINTER(m.I32))[0] = int(self.membership and number(job) == 9)
        return int(self.member_query)

    def wait(self, handle, milliseconds):
        handle = number(handle)
        if handle in (11, 1201):
            return 258 if self.leader_live else 0
        if handle == 1202:
            if not self.child_done.is_set() and milliseconds:
                self.child_waiting.set()
                self.child_done.wait(min(float(milliseconds) / 1000, .02))
            return 0 if self.child_done.is_set() else 258
        raise AssertionError("unowned wait handle")

    def exit_code(self, handle, output):
        if number(handle) != 11:
            raise AssertionError("unowned exit-code handle")
        C.cast(output, C.POINTER(family.jobs.DWORD))[0] = 0
        return 1

    def terminate(self, handle, code):
        handle = number(handle)
        self.calls.append(("terminate", handle, code))
        if handle == 1201:
            self.leader_live = False
        elif handle != 1202:
            raise AssertionError("unowned terminate handle")
        # The descendant deliberately does not settle until the test-owned event.
        return 1

    def close(self, handle):
        handle = number(handle)
        if self.before_close is not None:
            self.before_close(handle)
        if handle not in (9, 11, 1201, 1202):
            raise AssertionError("unowned close handle")
        self.closed.append(handle)
        return 1

    def native(self, *, wrong_window=False):
        def post(*args):
            self.leader_live = False
            return True
        return SimpleNamespace(FindWindowW=lambda *args: 33, PostMessageW=post), SimpleNamespace(
            window_pid=lambda *args: 999 if wrong_window else 201)


class OwnedJobCaptureContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.image = self.root / "nvda.exe"
        self.image.write_bytes(b"inert reviewed-name fixture")
        self.native_family = NativeFamily(self.image)
        self.owner = self.native_family.owner
        self.winfun = patch.object(C, "WINFUNCTYPE", m.CALL, create=True)
        self.winfun.start()
        self.storage = list(m._CALLBACK_STORAGE)
        m._CALLBACK_STORAGE.clear()

    def tearDown(self):
        self.native_family.child_done.set()
        m._CALLBACK_STORAGE[:] = self.storage
        self.winfun.stop()
        self.temp.cleanup()

    def test_support_is_exact_four_blob_private_graph_without_application_import(self):
        actual = m.owned_job_support()
        self.assertIs(actual, family)
        self.assertIs(actual.jobs.JobProcess, sys.modules[actual.prefix + ".audio.windows_job"].JobProcess)
        self.assertIs(actual.process.start_owned_process,
                      sys.modules[actual.prefix + ".audio.capture_process"].start_owned_process)
        self.assertEqual(len(actual.records), 4)
        for record, (_, relative, expected) in zip(actual.records, support_module.SOURCES, strict=True):
            raw = (ROOT / relative).read_bytes()
            blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
            self.assertEqual((record["path"], record["git_blob_sha1"]), (relative, expected))
            self.assertEqual(blob, expected)
            self.assertEqual(record["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertFalse(any(name == "carr_library" or name.startswith("carr_library.")
                             for name in sys.modules))

    def test_changed_source_or_replaced_loaded_module_cannot_supply_owner_authority(self):
        copied = self.root / "source-copy"
        for _, relative, _ in support_module.SOURCES:
            target = copied / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((ROOT / relative).read_bytes())
        with patch.object(support_module, "ROOT", copied):
            self.assertEqual(len(support_module._sources()), 4)
            target = copied / support_module.SOURCES[-1][1]
            target.write_bytes(target.read_bytes() + b"\n# not the reviewed source\n")
            with self.assertRaises(ValueError):
                support_module._sources()
        name = family.prefix + ".audio.windows_job"
        with patch.dict(sys.modules, {name: SimpleNamespace(JobProcess=family.jobs.JobProcess)}):
            with self.assertRaises(ValueError):
                m.owned_job_support()
        self.assertIs(m.owned_job_support(), family)

    def test_actual_start_boundary_keeps_creation_time_job_and_child_only_environment(self):
        observed, sentinel = {}, object()
        before = dict(os.environ)
        def constructor(args, **kwargs):
            observed.update(args=args, kwargs=kwargs)
            return sentinel
        selected = dict(PATH="owned", FFREPORT="forbidden", SSLKEYLOGFILE="forbidden", KEEP="yes")
        with patch.object(family.process, "os", SimpleNamespace(name="nt")), \
                patch.object(family.jobs, "JobProcess", side_effect=constructor):
            result = family.process.start_owned_process(
                [str(self.image), "--minimal"], env=selected,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.assertIs(result, sentinel)
        self.assertEqual(observed["args"], [str(self.image), "--minimal"])
        self.assertEqual(observed["kwargs"]["env"], {"PATH": "owned", "KEEP": "yes"})
        self.assertFalse(observed["kwargs"]["stdin_pipe"])
        self.assertIsNone(observed["kwargs"]["stdin_file"])
        self.assertEqual(selected["FFREPORT"], "forbidden")
        self.assertEqual(os.environ, before)

    def test_explicit_job_entry_refuses_other_owner_types_and_closed_native_fields(self):
        class Other(family.jobs.JobProcess):
            pass
        impostors = (201, True, old.popen_fixture(), object(), Other.__new__(Other))
        with patch.object(m.sys, "platform", "win32"), patch.object(m, "_NativeJobProcessLoopback") as backend:
            for value in impostors:
                with self.subTest(owner=type(value).__name__), self.assertRaises(m.Error):
                    m.capture_owned_job_process(value, self.image, self.root / "never.wav", seconds=.25)
            for field, value in (("_job", None), ("_job", 0), ("_carr_family_quiescent", True)):
                with self.subTest(field=field, value=value), patch.object(self.owner, field, value, create=True):
                    with self.assertRaises(m.Error):
                        m.capture_owned_job_process(self.owner, self.image, self.root / "never.wav", seconds=.25)
            with native_field(self.owner._process, "hProcess", None):
                with self.assertRaises(m.Error):
                    m.capture_owned_job_process(self.owner, self.image, self.root / "never.wav", seconds=.25)
            with patch.object(self.owner, "pid", 202):
                with self.assertRaises(m.Error):
                    m.capture_owned_job_process(self.owner, self.image, self.root / "never.wav", seconds=.25)
            backend.assert_not_called()
        self.assertFalse((self.root / "never.wav").exists())

    def test_job_handle_observation_duplicates_only_retained_native_identity(self):
        api = old.Api(self.image)
        with m._OwnedJobNvda(self.owner, self.image, api.kernel) as target:
            self.assertEqual(target.observe()["pid"], 201)
            self.assertEqual(target.original_handle, 11)
            self.assertEqual(target.original_job, 9)
            self.assertFalse(self.owner._cleanup_lock.locked())
        self.assertEqual(api.closed, [77])
        self.assertEqual(self.native_family.closed, [])
        self.assertIn(("duplicate", 11, 0x00101000, False, 0), api.events)
        self.assertTrue(self.native_family.calls)
        self.assertTrue(all(row[0] == "membership" for row in self.native_family.calls))
        self.assertEqual((self.owner._job, self.owner._process.hProcess), (9, 11))

    def test_foreign_job_failed_membership_and_changed_handles_are_refused(self):
        for failure in ("foreign", "query"):
            api = old.Api(self.image)
            with self.subTest(failure=failure):
                self.native_family.membership = failure != "foreign"
                self.native_family.member_query = failure != "query"
                with self.assertRaises(m.Error):
                    with m._OwnedJobNvda(self.owner, self.image, api.kernel):
                        self.fail("unowned native leader admitted")
                self.assertFalse(any(row[0] == "duplicate" for row in api.events))
        self.native_family.membership = self.native_family.member_query = True
        for field in ("job", "handle", "pid", "dead", "image", "created"):
            api = old.Api(self.image)
            with self.subTest(field=field), m._OwnedJobNvda(self.owner, self.image, api.kernel) as target:
                if field == "job":
                    with patch.object(self.owner, "_job", 10), self.assertRaises(m.Error):
                        target.observe()
                elif field == "handle":
                    with native_field(self.owner._process, "hProcess", 12), self.assertRaises(m.Error):
                        target.observe()
                elif field == "pid":
                    with patch.object(self.owner, "pid", 202), self.assertRaises(m.Error):
                        target.observe()
                elif field == "dead":
                    api.live = False
                    with self.assertRaises(m.Error):
                        target.observe()
                elif field == "image":
                    other = self.root / "other.exe"
                    other.write_bytes(b"other image")
                    api.path = str(other)
                    with self.assertRaises(m.Error):
                        target.observe()
                else:
                    api.created += 1
                    with self.assertRaises(m.Error):
                        target.observe()

    def test_real_native_adapter_releases_family_lock_before_activation_and_callbacks(self):
        api = old.Api(self.image)
        activate = api.audio.ActivateAudioInterfaceAsync
        def checked(*args):
            self.assertFalse(self.owner._cleanup_lock.locked())
            return activate(*args)
        api.audio.ActivateAudioInterfaceAsync = checked
        with patch.object(m, "_WinApi", return_value=api):
            with m._NativeJobProcessLoopback(self.owner, self.image) as native:
                self.assertEqual(native.observe()["pid"], 201)
                self.assertEqual(native.params.mode, m.INCLUDE_TARGET_PROCESS_TREE)
                self.assertFalse(self.owner._cleanup_lock.locked())
        self.assertTrue(native.cleanup_complete)
        self.assertEqual(self.native_family.closed, [])
        self.assertIn(77, api.closed)
        self.assertTrue(all(not value.errors for value in (api.client, api.capture, api.operation, api.marshaler)))

    def test_public_job_capture_keeps_original_wav_and_popen_api_does_not_adopt_job(self):
        block = struct.pack("<hh", 123, -123) * 441
        packets = [m.pcm.Packet(block, 441, 0, 0, 12345)]
        backend = old.Backend(packets)
        ready = []
        with patch.object(m.sys, "platform", "win32"), \
                patch.object(m, "_NativeJobProcessLoopback", return_value=backend):
            result = m.capture_owned_job_process(self.owner, self.image, self.root / "capture.wav",
                seconds=.25, on_ready=lambda value: ready.append(value))
            with self.assertRaises(m.Error):
                m.capture_owned_process(self.owner, self.image, self.root / "not-popen.wav", seconds=.25)
        self.assertEqual(len(ready), 1)
        self.assertEqual(result["caller_family_owner"], "CREATION_TIME_PRIVATE_WINDOWS_JOB")
        self.assertEqual((self.root / "capture.wav").read_bytes()[58:], block)
        self.assertTrue(result["native_cleanup_complete"])
        self.assertFalse((self.root / "not-popen.wav").exists())
        self.assertEqual(self.native_family.closed, [])

    def test_job_action_error_retains_worker_scope_until_its_real_close(self):
        block = struct.pack("<hh", 123, -123) * 441
        first = RuntimeError("original keyboard action")
        closed, observed = threading.Event(), []
        backend = old.Backend([m.pcm.Packet(block, 441, 0, 0, 99)], on_close=closed.set)
        source = self.root / "retained.bin"
        source.write_bytes(b"retained source")
        original_open = Path.open
        def opened(path, *args, **kwargs):
            value = original_open(path, *args, **kwargs)
            if path == source:
                observed.append(value)
            return value
        def action(value):
            self.assertFalse(self.owner._cleanup_lock.locked())
            self.assertTrue(all(not stream.closed for stream in observed))
            raise first
        with patch.object(caller.Path, "open", opened), caller.held_file(source, 1024):
            with patch.object(m.sys, "platform", "win32"), \
                    patch.object(m, "_NativeJobProcessLoopback", return_value=backend):
                with self.assertRaises(RuntimeError) as caught:
                    m.capture_owned_job_process(self.owner, self.image, self.root / "action.wav",
                                                seconds=.25, on_ready=action)
            self.assertIs(caught.exception, first)
            self.assertTrue(closed.is_set())
            self.assertTrue(all(not stream.closed for stream in observed))
        self.assertTrue(all(stream.closed for stream in observed))
        self.assertEqual(self.native_family.closed, [])

    def _retained_shutdown(self, *, first=None, interrupts=False):
        source = self.root / "held-runtime.bin"
        source.write_bytes(b"original retained runtime")
        native, reader = self.native_family.native()
        observation, outcome, streams = {}, {}, []
        finished, entered = threading.Event(), threading.Event()
        original_open, original_probe = Path.open, caller._job_settled
        calls = 0
        def opened(path, *args, **kwargs):
            value = original_open(path, *args, **kwargs)
            if path == source:
                streams.append(value)
            return value
        def probe(*args):
            nonlocal calls
            calls += 1
            if interrupts and calls in (1, 2):
                raise (KeyboardInterrupt("secondary predicate") if calls == 1
                       else SystemExit("second predicate interruption"))
            return original_probe(*args)
        def target():
            try:
                with patch.object(caller.Path, "open", opened), caller.held_file(source, 1024):
                    entered.set()
                    with patch.object(family.process, "os", SimpleNamespace(name="nt")), \
                            patch.object(caller, "_job_settled", side_effect=probe):
                        outcome["first"] = caller.stop_job_and_retain(
                            self.owner, family, reader, native, observation, first)
                    outcome["inside"] = all(not stream.closed for stream in streams)
            except BaseException as error:
                outcome["error"] = error
            finally:
                finished.set()
        thread = threading.Thread(target=target)
        thread.start()
        try:
            self.assertTrue(entered.wait(5))
            self.assertTrue(self.native_family.child_waiting.wait(5))
            self.assertFalse(finished.is_set())
            self.assertEqual(self.owner.returncode, 0)
            self.assertIsNotNone(self.owner._job)
            self.assertEqual(self.owner._members.get(202), 1202)
            self.assertTrue(streams and all(not stream.closed for stream in streams))
            self.native_family.child_done.set()
            self.assertTrue(finished.wait(5))
        finally:
            self.native_family.child_done.set()
            thread.join(10)
        self.assertFalse(thread.is_alive())
        self.assertNotIn("error", outcome)
        self.assertTrue(outcome["inside"])
        self.assertTrue(all(stream.closed for stream in streams))
        self.assertTrue(observation["whole_family_settled"])
        self.assertTrue(observation["private_job_closed"])
        self.assertTrue(caller._job_settled(self.owner, family))
        self.assertEqual(set(self.native_family.closed), {9, 11, 1202})
        return outcome["first"], observation

    def test_normal_leader_exit_still_retains_runtime_until_actual_descendant_settles(self):
        first, observation = self._retained_shutdown()
        self.assertIsNone(first)
        self.assertEqual(observation["status"], "PASS")
        self.assertFalse(observation["forced_leader_termination"])
        self.assertTrue(observation["family_stop_requested"])

    def test_original_error_survives_repeated_interrupts_until_real_family_quiescence(self):
        original = RuntimeError("original selected action failure")
        first, observation = self._retained_shutdown(first=original, interrupts=True)
        self.assertIs(first, original)
        notes = "\n".join(original.__notes__)
        self.assertIn("secondary predicate", notes)
        self.assertIn("second predicate interruption", notes)
        self.assertTrue(observation["retained_owner_settled"])

    def test_failed_leader_observation_does_not_skip_whole_family_cleanup(self):
        self.native_family.child_done.set()
        native, reader = self.native_family.native(wrong_window=True)
        original = OSError("original action failure")
        poll = self.owner.poll
        count = 0
        def interrupted_poll():
            nonlocal count
            count += 1
            if count == 2:
                raise KeyboardInterrupt("leader query interrupted")
            return poll()
        observation = {}
        with patch.object(family.process, "os", SimpleNamespace(name="nt")), \
                patch.object(self.owner, "poll", side_effect=interrupted_poll):
            first = caller.stop_job_and_retain(self.owner, family, reader, native, observation, original)
        self.assertIs(first, original)
        self.assertTrue(caller._job_settled(self.owner, family))
        self.assertIn(("terminate", 1201, 1), self.native_family.calls)
        self.assertIn("leader query interrupted", "\n".join(original.__notes__))
        self.assertEqual(observation["status"], "FAIL")

    def test_a_true_cleanup_return_without_closed_native_owners_is_not_a_witness(self):
        self.native_family.child_done.set()
        native, reader = self.native_family.native()
        real_stop = family.process.stop_owned_process
        calls = 0
        def stopped(process):
            nonlocal calls
            calls += 1
            if calls == 1:
                return True
            return real_stop(process)
        observation = {}
        with patch.object(family.process, "os", SimpleNamespace(name="nt")), \
                patch.object(family.process, "stop_owned_process", side_effect=stopped):
            first = caller.stop_job_and_retain(self.owner, family, reader, native, observation, None)
        self.assertIsInstance(first, ValueError)
        self.assertIn("remain pending", str(first))
        self.assertEqual(calls, 2)
        self.assertTrue(caller._job_settled(self.owner, family))


if __name__ == "__main__":
    unittest.main()
