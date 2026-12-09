"""Portable tests of the real passive wrapper with ctypes-owned live buffers."""

from __future__ import annotations

import ctypes
import importlib.util
import json
from pathlib import Path
import threading
from types import ModuleType
import unittest
from unittest import mock


_PATH = Path(__file__).resolve().parents[2] / "scripts" / "nvda_pcm_observer.py"
_SPEC = importlib.util.spec_from_file_location("tested_nvda_pcm_observer", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
observer_module = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(observer_module)


class NativeFeedObserverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = ModuleType("owned_test_wasapi")
        self.current = [0x1234]
        self.calls = []
        self.result = object()

        def original(*args, **kwargs):
            self.calls.append((args, kwargs))
            return self.result

        self.original = original
        self.module.wasPlay_feed = original

    def observe(self, **kwargs):
        observer = observer_module.NativeFeedObserver(
            self.module, lambda: self.current[0], **kwargs,
        )
        self.assertTrue(observer.install())
        self.addCleanup(observer.uninstall)
        return observer

    @staticmethod
    def buffer(data):
        owned = ctypes.create_string_buffer(data, len(data))
        return owned, ctypes.cast(owned, ctypes.c_char_p)

    def test_exact_arguments_id_pointer_and_return_are_preserved(self):
        observed = []
        returned = object()

        def original(*args, **kwargs):
            observed.append((args, kwargs))
            ctypes.cast(args[3], ctypes.POINTER(ctypes.c_uint)).contents.value = 19
            return returned

        self.module.wasPlay_feed = original
        observer = self.observe()
        owned, data = self.buffer(b"\x00\x01\x00\x02")
        handle = ctypes.c_void_p(self.current[0])
        identifier = ctypes.c_uint()
        identifier_pointer = ctypes.byref(identifier)
        args = (handle, data, 4, identifier_pointer)
        self.assertIs(self.module.wasPlay_feed(*args), returned)
        self.assertEqual(len(observed), 1)
        for actual, expected in zip(observed[0][0], args):
            self.assertIs(actual, expected)
        self.assertEqual(observed[0][1], {})
        self.assertEqual(identifier.value, 19)
        self.assertEqual(owned.raw, b"\x00\x01\x00\x02")
        self.assertEqual(observer.snapshot()["native_returned_calls"], 1)

    def test_embedded_nuls_do_not_truncate_binary_prefix(self):
        observer = self.observe()
        owned, data = self.buffer(b"\x00\x00\x80\x00\xff\x00")
        self.module.wasPlay_feed(self.current[0], data, 6, None)
        summary = observer.snapshot()
        self.assertEqual(summary["prefix_observed_bytes"], 6)
        self.assertEqual(summary["nonzero_prefix_bytes"], 2)
        self.assertEqual(summary["nonzero_prefix_calls"], 1)
        self.assertEqual(owned.raw, b"\x00\x00\x80\x00\xff\x00")

    def test_ctypes_function_abi_and_attributes_are_not_replaced(self):
        received = []
        identifier_type = ctypes.POINTER(ctypes.c_uint)
        native_type = ctypes.CFUNCTYPE(
            ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, identifier_type,
        )

        @native_type
        def native(handle, data, size, identifier):
            received.append((handle, ctypes.string_at(data, size), size))
            identifier.contents.value = 37
            return 23

        # Enter through the exact public pointer argument types. The callback's
        # internal void-pointer view lets it inspect binary data without the
        # automatic c_char_p-to-Python-bytes conversion used for callbacks.
        boundary_type = ctypes.CFUNCTYPE(
            ctypes.c_int32, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint, identifier_type,
        )
        original = boundary_type(ctypes.cast(native, ctypes.c_void_p).value)
        original_argtypes = original.argtypes
        original_restype = original.restype
        self.module.wasPlay_feed = original
        observer = self.observe()
        owned, data = self.buffer(b"\x00\x80\x00\xff")
        identifier = ctypes.c_uint()
        self.assertEqual(self.module.wasPlay_feed(self.current[0], data, 4, ctypes.byref(identifier)), 23)
        self.assertEqual(received, [(self.current[0], b"\x00\x80\x00\xff", 4)])
        self.assertEqual(identifier.value, 37)
        self.assertIs(original.argtypes, original_argtypes)
        self.assertIs(original.restype, original_restype)
        self.assertEqual(observer.snapshot()["nonzero_prefix_bytes"], 2)
        self.assertEqual(owned.raw, b"\x00\x80\x00\xff")

    def test_short_and_zero_prefixes_are_not_render_or_silence_acceptance(self):
        observer = self.observe(max_prefix_bytes=2)
        owned, data = self.buffer(b"\x00\x00\x01")
        self.module.wasPlay_feed(self.current[0], data, 3, None)
        short, short_data = self.buffer(b"\xff")
        self.module.wasPlay_feed(self.current[0], short_data, 1, None)
        summary = observer.snapshot()
        self.assertEqual(summary["prefix_observed_bytes"], 3)
        self.assertEqual(summary["all_zero_observed_prefix_calls"], 1)
        self.assertEqual(summary["nonzero_prefix_bytes"], 1)
        self.assertEqual(summary["truncated_prefix_calls"], 1)
        self.assertFalse(summary["zero_prefix_proves_full_silence"])
        self.assertEqual(summary["render_audio_acceptance"], "NOT_ESTABLISHED")
        self.assertEqual((owned.raw, short.raw), (b"\x00\x00\x01", b"\xff"))

    def test_pointer_is_read_before_original_and_never_after_return(self):
        owned, data = self.buffer(b"\x00\x7f\x00\x00")
        pointer_reads = []
        real_read = ctypes.string_at

        def read(pointer, count):
            self.assertEqual(len(self.calls), 0)
            pointer_reads.append(count)
            return real_read(pointer, count)

        def original(*args):
            self.calls.append(args)
            ctypes.memset(ctypes.addressof(owned), 0, len(owned))
            return self.result

        self.module.wasPlay_feed = original
        observer = self.observe()
        with mock.patch.object(observer_module.ctypes, "string_at", side_effect=read):
            self.assertIs(self.module.wasPlay_feed(self.current[0], data, 4, None), self.result)
        self.assertEqual(pointer_reads, [4])
        self.assertEqual(observer.snapshot()["nonzero_prefix_bytes"], 1)
        self.assertEqual(owned.raw, b"\x00" * 4)

    def test_other_handle_bypasses_even_an_unreadable_pointer(self):
        observer = self.observe()
        dangerous = ctypes.c_char_p(1)
        with mock.patch.object(observer_module.ctypes, "string_at") as read:
            self.assertIs(self.module.wasPlay_feed(0x5678, dangerous, 64, None), self.result)
            read.assert_not_called()
        self.assertEqual(observer.snapshot()["observed_calls"], 0)
        self.assertEqual(len(self.calls), 1)

    def test_current_handle_is_resolved_again_after_player_replacement(self):
        observer = self.observe()
        owned, data = self.buffer(b"\x01\x00")
        self.module.wasPlay_feed(0x1234, data, 2, None)
        self.current[0] = ctypes.c_void_p(0x5678)
        self.module.wasPlay_feed(0x1234, ctypes.c_char_p(1), 2, None)
        self.module.wasPlay_feed(ctypes.c_void_p(0x5678), data, 2, None)
        self.assertEqual(observer.snapshot()["observed_calls"], 2)
        self.assertEqual(observer.snapshot()["prefix_observed_bytes"], 4)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(owned.raw, b"\x01\x00")

    def test_missing_null_and_invalid_handles_never_match(self):
        observer = self.observe()
        for handle in (None, 0, ctypes.c_void_p(), -1, True, "4660", 1 << (ctypes.sizeof(ctypes.c_void_p) * 8)):
            with self.subTest(handle=repr(handle)):
                self.current[0] = handle
                self.module.wasPlay_feed(handle, ctypes.c_char_p(1), 8, None)
        self.assertEqual(observer.snapshot()["observed_calls"], 0)
        self.assertEqual(len(self.calls), 7)

    def test_keywords_and_unexpected_call_shapes_forward_untouched(self):
        observer = self.observe()
        marker = object()
        self.assertIs(self.module.wasPlay_feed(self.current[0], marker, 8, None, extra=marker), self.result)
        self.assertIs(self.module.wasPlay_feed(self.current[0], marker), self.result)
        self.assertIs(self.calls[0][1]["extra"], marker)
        self.assertEqual(self.calls[1][0], (self.current[0], marker))
        self.assertEqual(observer.snapshot()["observed_calls"], 0)

    def test_invalid_uint32_sizes_do_not_dereference(self):
        observer = self.observe()
        invalid = (-1, 1 << 32, True, 1.0, "4", object())
        with mock.patch.object(observer_module.ctypes, "string_at") as read:
            for size in invalid:
                self.module.wasPlay_feed(self.current[0], ctypes.c_char_p(1), size, None)
            read.assert_not_called()
        summary = observer.snapshot()
        self.assertEqual(summary["invalid_size_calls"], len(invalid))
        self.assertEqual(summary["native_returned_calls"], len(invalid))
        self.assertEqual(summary["prefix_reserved_bytes"], 0)

    def test_unsupported_pointer_types_do_not_dereference(self):
        observer = self.observe()
        owned = (ctypes.c_ubyte * 4)(1, 2, 3, 4)
        values = (1, b"binary", "text", object(), ctypes.pointer(owned), ctypes.c_wchar_p())
        with mock.patch.object(observer_module.ctypes, "string_at") as read:
            for data in values:
                self.module.wasPlay_feed(self.current[0], data, 4, None)
            read.assert_not_called()
        self.assertEqual(observer.snapshot()["unsupported_data_calls"], len(values))
        self.assertEqual(len(self.calls), len(values))

    def test_null_buffers_and_zero_length_calls_remain_valid(self):
        observer = self.observe()
        with mock.patch.object(observer_module.ctypes, "string_at") as read:
            for data in (None, ctypes.c_char_p(), ctypes.c_void_p()):
                self.module.wasPlay_feed(self.current[0], data, 16, None)
            self.module.wasPlay_feed(self.current[0], ctypes.c_char_p(1), 0, None)
            read.assert_not_called()
        summary = observer.snapshot()
        self.assertEqual(summary["null_data_calls"], 3)
        self.assertEqual(summary["zero_size_calls"], 1)
        self.assertEqual(summary["native_returned_calls"], 4)

    def test_c_void_p_data_and_c_uint_size_follow_the_same_binary_budget(self):
        observer = self.observe()
        owned, data = self.buffer(b"\x00\xff\x00")
        supplied = ctypes.cast(data, ctypes.c_void_p)
        size = ctypes.c_uint(3)
        self.module.wasPlay_feed(self.current[0], supplied, size, None)
        self.assertIs(self.calls[0][0][1], supplied)
        self.assertIs(self.calls[0][0][2], size)
        self.assertEqual(observer.snapshot()["prefix_observed_bytes"], 3)
        self.assertEqual(owned.raw, b"\x00\xff\x00")

    def test_prefix_and_total_byte_quotas_bound_actual_reads(self):
        observer = self.observe(max_prefix_bytes=4, max_total_bytes=6)
        owned, data = self.buffer(b"\x01" * 4)
        real_read = ctypes.string_at
        with mock.patch.object(observer_module.ctypes, "string_at", wraps=real_read) as read:
            for _ in range(3):
                self.module.wasPlay_feed(self.current[0], data, (1 << 32) - 1, None)
        self.assertEqual([call.args[1] for call in read.call_args_list], [4, 2])
        summary = observer.snapshot()
        self.assertEqual(summary["prefix_reserved_bytes"], 6)
        self.assertEqual(summary["prefix_observed_bytes"], 6)
        self.assertEqual(summary["truncated_prefix_calls"], 3)
        self.assertTrue(summary["byte_budget_exhausted"])
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(owned.raw, b"\x01" * 4)

    def test_call_quota_stops_recording_but_not_original_calls(self):
        observer = self.observe(max_calls=1)
        owned, data = self.buffer(b"\x01")
        self.module.wasPlay_feed(self.current[0], data, 1, None)
        self.module.wasPlay_feed(self.current[0], ctypes.c_char_p(1), 64, None)
        self.assertEqual(len(self.calls), 2)
        summary = observer.snapshot()
        self.assertEqual(summary["observed_calls"], 1)
        self.assertEqual(summary["native_returned_calls"], 1)
        self.assertTrue(summary["call_budget_exhausted"])
        self.assertEqual(owned.raw, b"\x01")

    def test_zero_budgets_are_valid_and_never_read(self):
        observer = self.observe(max_prefix_bytes=0, max_total_bytes=0, max_reports=0)
        with mock.patch.object(observer_module.ctypes, "string_at") as read:
            self.module.wasPlay_feed(self.current[0], ctypes.c_char_p(1), 4, None)
            read.assert_not_called()
        self.assertEqual(observer.snapshot()["prefix_observed_bytes"], 0)
        self.assertFalse(observer.emit_summary())

    def test_original_oserror_object_is_preserved(self):
        primary = OSError(5, "native failure")

        def original(*args):
            self.calls.append(args)
            raise primary

        self.module.wasPlay_feed = original
        observer = self.observe()
        owned, data = self.buffer(b"\x00\x01")
        with self.assertRaises(OSError) as caught:
            self.module.wasPlay_feed(self.current[0], data, 2, None)
        self.assertIs(caught.exception, primary)
        summary = observer.snapshot()
        self.assertEqual(summary["native_raised_calls"], 1)
        self.assertEqual(summary["native_returned_calls"], 0)
        self.assertEqual(summary["in_flight_calls"], 0)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(owned.raw, b"\x00\x01")

    def test_recorder_failure_does_not_replace_primary_baseexception(self):
        primary = KeyboardInterrupt("primary feed interruption")

        def original(*args):
            self.calls.append(args)
            raise primary

        self.module.wasPlay_feed = original
        observer = self.observe(max_total_bytes=2)
        owned, data = self.buffer(b"\x01\x00")
        with mock.patch.object(observer_module.ctypes, "string_at", side_effect=RuntimeError("reader")):
            with self.assertRaises(KeyboardInterrupt) as caught:
                self.module.wasPlay_feed(self.current[0], data, 2, None)
        self.assertIs(caught.exception, primary)
        summary = observer.snapshot()
        self.assertEqual(summary["native_raised_calls"], 1)
        self.assertEqual(summary["observer_errors"], 1)
        self.assertEqual(summary["prefix_reserved_bytes"], 2)
        self.assertEqual(summary["prefix_observed_bytes"], 0)
        self.assertEqual(owned.raw, b"\x01\x00")

    def test_recorder_and_clock_errors_do_not_change_normal_return(self):
        observer = self.observe()
        owned, data = self.buffer(b"\x01")
        with mock.patch.object(observer_module.ctypes, "string_at", side_effect=ValueError("read")):
            with mock.patch.object(observer_module.time, "perf_counter_ns", side_effect=SystemExit("clock")):
                self.assertIs(self.module.wasPlay_feed(self.current[0], data, 1, None), self.result)
        summary = observer.snapshot()
        self.assertEqual(summary["native_returned_calls"], 1)
        self.assertEqual(summary["observer_errors"], 4)
        self.assertEqual(summary["in_flight_calls"], 0)
        self.assertEqual(owned.raw, b"\x01")

    def test_resolver_failure_bypasses_without_reading_or_changing_return(self):
        def resolver():
            raise RuntimeError("no current player")

        observer = observer_module.NativeFeedObserver(self.module, resolver)
        self.assertTrue(observer.install())
        self.addCleanup(observer.uninstall)
        self.assertIs(self.module.wasPlay_feed(self.current[0], ctypes.c_char_p(1), 64, None), self.result)
        self.assertEqual(observer.snapshot()["observed_calls"], 0)
        self.assertEqual(observer.snapshot()["observer_errors"], 1)
        self.assertEqual(len(self.calls), 1)

    def test_summary_is_explicit_bounded_and_sink_failure_consumes_attempt(self):
        received = []

        def sink(summary):
            received.append(summary)
            self.assertEqual(observer.snapshot()["report_attempts"], len(received))
            raise OSError("diagnostic sink")

        observer = self.observe(on_summary=sink, max_reports=2)
        owned, data = self.buffer(b"\x01")
        self.module.wasPlay_feed(self.current[0], data, 1, None)
        self.assertEqual(received, [])
        self.assertFalse(observer.emit_summary())
        self.assertFalse(observer.emit_summary())
        self.assertFalse(observer.emit_summary())
        self.assertEqual(len(received), 2)
        self.assertEqual(observer.snapshot()["observer_errors"], 2)
        self.assertEqual(owned.raw, b"\x01")

    def test_snapshot_is_detached_fixed_size_and_never_retains_audio(self):
        observer = self.observe()
        owned, data = self.buffer(b"private speech\x00\x01")
        self.module.wasPlay_feed(self.current[0], data, len(owned), None)
        first = observer.snapshot()
        encoded = json.dumps(first).encode("utf-8")
        self.assertLessEqual(len(encoded), observer_module.MAX_SNAPSHOT_BYTES)
        self.assertNotIn(b"private speech", encoded)
        self.assertNotIn("data", first)
        self.assertTrue(all(type(value) is int for value in observer._counts.values()))
        first["observed_calls"] = 999
        first["limits"]["calls"] = 999
        self.assertEqual(observer.snapshot()["observed_calls"], 1)
        self.assertEqual(observer.snapshot()["limits"]["calls"], 256)

    def test_elapsed_counts_are_bounded_and_not_a_playback_verdict(self):
        observer = self.observe()
        owned, data = self.buffer(b"\x01")
        with mock.patch.object(observer_module.time, "perf_counter_ns", side_effect=(0, 0, 1 << 70, 0, 0, 1 << 70)):
            for _ in range(2):
                self.module.wasPlay_feed(self.current[0], data, 1, None)
        summary = observer.snapshot()
        self.assertEqual(summary["native_elapsed_ns"], (1 << 63) - 1)
        self.assertEqual(summary["native_max_elapsed_ns"], (1 << 63) - 1)
        self.assertEqual(summary["render_audio_acceptance"], "NOT_ESTABLISHED")
        self.assertEqual(owned.raw, b"\x01")

    def test_prefix_time_bounds_and_ready_baseline_separate_startup_observations(self):
        observer = self.observe(max_total_bytes=observer_module.MAX_TOTAL_BYTES, max_calls=observer_module.MAX_CALLS)
        zero, zero_data = self.buffer(b"\x00\x00")
        pcm, pcm_data = self.buffer(b"\x00\x01")
        times = (10, 11, 12, 20, 21, 22, 30, 31, 32)
        with mock.patch.object(observer_module.time, "perf_counter_ns", side_effect=times):
            self.module.wasPlay_feed(self.current[0], pcm_data, 2, None)
            ready = observer.snapshot()
            self.module.wasPlay_feed(self.current[0], zero_data, 2, None)
            self.module.wasPlay_feed(self.current[0], pcm_data, 2, None)
        final = observer.snapshot()
        self.assertEqual(final["clock"], "time.perf_counter_ns")
        self.assertEqual(ready["nonzero_prefix_calls"], 1)
        self.assertEqual(ready["last_nonzero_prefix_perf_counter_ns"], 10)
        self.assertEqual(final["nonzero_prefix_calls"] - ready["nonzero_prefix_calls"], 1)
        self.assertEqual(final["first_prefix_perf_counter_ns"], 10)
        self.assertEqual(final["last_prefix_perf_counter_ns"], 30)
        self.assertEqual(final["first_nonzero_prefix_perf_counter_ns"], 10)
        self.assertEqual(final["last_nonzero_prefix_perf_counter_ns"], 30)
        self.assertEqual(final["prefix_timestamp_missing_calls"], 0)
        self.assertEqual(final["render_audio_acceptance"], "NOT_ESTABLISHED")
        self.assertEqual((zero.raw, pcm.raw), (b"\x00\x00", b"\x00\x01"))

    def test_prefix_clock_failure_still_counts_bytes_and_preserves_return(self):
        observer = self.observe()
        owned, data = self.buffer(b"\x00\x01")
        with mock.patch.object(observer_module.time, "perf_counter_ns", side_effect=(OSError("clock"), 5, 6)):
            self.assertIs(self.module.wasPlay_feed(self.current[0], data, 2, None), self.result)
        summary = observer.snapshot()
        self.assertEqual(summary["nonzero_prefix_calls"], 1)
        self.assertEqual(summary["prefix_timestamp_missing_calls"], 1)
        self.assertEqual(summary["observer_errors"], 1)
        self.assertIsNone(summary["first_prefix_perf_counter_ns"])
        self.assertIsNone(summary["last_nonzero_prefix_perf_counter_ns"])
        self.assertEqual(summary["native_elapsed_ns"], 1)
        self.assertEqual(summary["native_returned_calls"], 1)
        self.assertEqual(owned.raw, b"\x00\x01")

    def test_prefix_time_bounds_survive_reads_finishing_out_of_order(self):
        observer = self.observe()
        owned, data = self.buffer(b"\x01")
        first_read = threading.Event()
        release_first = threading.Event()
        real_read = ctypes.string_at
        clocks = {"first": iter((10, 11, 12)), "second": iter((20, 21, 22))}
        results = []

        def clock():
            return next(clocks[threading.current_thread().name])

        def read(pointer, count):
            if threading.current_thread().name == "first":
                first_read.set()
                if not release_first.wait(2):
                    raise AssertionError("first prefix read was not released")
            return real_read(pointer, count)

        def feed():
            results.append(self.module.wasPlay_feed(self.current[0], data, 1, None))

        self.addCleanup(release_first.set)
        with mock.patch.object(observer_module.time, "perf_counter_ns", side_effect=clock):
            with mock.patch.object(observer_module.ctypes, "string_at", side_effect=read):
                first = threading.Thread(target=feed, name="first")
                second = threading.Thread(target=feed, name="second")
                first.start()
                self.assertTrue(first_read.wait(2))
                second.start()
                second.join(2)
                self.assertFalse(second.is_alive())
                release_first.set()
                first.join(2)
                self.assertFalse(first.is_alive())
        summary = observer.snapshot()
        self.assertEqual(len(results), 2)
        self.assertEqual(summary["first_prefix_perf_counter_ns"], 10)
        self.assertEqual(summary["last_prefix_perf_counter_ns"], 20)
        self.assertEqual(summary["first_nonzero_prefix_perf_counter_ns"], 10)
        self.assertEqual(summary["last_nonzero_prefix_perf_counter_ns"], 20)
        self.assertEqual(summary["observer_errors"], 0)
        self.assertEqual(owned.raw, b"\x01")

    def test_install_is_idempotent_and_owned_cleanup_restores_exact_original(self):
        observer = self.observe()
        wrapper = self.module.wasPlay_feed
        self.assertTrue(observer.install())
        self.assertIs(self.module.wasPlay_feed, wrapper)
        self.assertTrue(observer.uninstall())
        self.assertIs(self.module.wasPlay_feed, self.original)
        self.assertFalse(observer.uninstall())
        self.assertFalse(observer.install())

    def test_install_does_not_replace_a_newer_hook(self):
        observer = observer_module.NativeFeedObserver(self.module, lambda: self.current[0])
        newer = lambda *args: "newer"
        self.module.wasPlay_feed = newer
        self.assertFalse(observer.install())
        self.assertFalse(observer.uninstall())
        self.assertIs(self.module.wasPlay_feed, newer)
        self.assertTrue(observer.snapshot()["install_conflict"])

    def test_uninstall_preserves_newer_hook_and_retires_nested_observation(self):
        observer = self.observe()
        wrapper = self.module.wasPlay_feed

        def newer(*args):
            return wrapper(*args)

        self.module.wasPlay_feed = newer
        self.assertFalse(observer.uninstall())
        self.assertIs(self.module.wasPlay_feed, newer)
        self.assertIs(self.module.wasPlay_feed(self.current[0], ctypes.c_char_p(1), 4, None), self.result)
        self.assertEqual(observer.snapshot()["observed_calls"], 0)
        self.assertEqual(len(self.calls), 1)

    def test_native_call_holds_no_observer_lock_and_inflight_cleanup_is_safe(self):
        entered = threading.Event()
        release = threading.Event()
        result = []

        def original(*args):
            entered.set()
            if not release.wait(2):
                raise AssertionError("test native call was not released")
            return self.result

        self.module.wasPlay_feed = original
        observer = self.observe()
        owned, data = self.buffer(b"\x00\x01")
        worker = threading.Thread(target=lambda: result.append(self.module.wasPlay_feed(self.current[0], data, 2, None)))
        worker.start()
        self.addCleanup(release.set)
        self.assertTrue(entered.wait(2))
        self.assertEqual(observer.snapshot()["in_flight_calls"], 1)
        self.assertTrue(observer.uninstall())
        self.assertIs(self.module.wasPlay_feed, original)
        release.set()
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result, [self.result])
        self.assertEqual(observer.snapshot()["native_returned_calls"], 1)
        self.assertEqual(observer.snapshot()["in_flight_calls"], 0)
        self.assertEqual(owned.raw, b"\x00\x01")

    def test_concurrent_calls_reserve_one_shared_total_read_budget(self):
        gate = threading.Barrier(3)

        def original(*args):
            gate.wait(2)
            return self.result

        self.module.wasPlay_feed = original
        observer = self.observe(max_prefix_bytes=4, max_total_bytes=5)
        owned, data = self.buffer(b"\x01" * 4)
        results = []
        workers = [threading.Thread(target=lambda: results.append(self.module.wasPlay_feed(self.current[0], data, 4, None))) for _ in range(2)]
        for worker in workers:
            worker.start()
        gate.wait(2)
        for worker in workers:
            worker.join(2)
            self.assertFalse(worker.is_alive())
        summary = observer.snapshot()
        self.assertEqual(summary["prefix_observed_bytes"], 5)
        self.assertEqual(summary["prefix_reserved_bytes"], 5)
        self.assertEqual(summary["native_returned_calls"], 2)
        self.assertEqual(len(results), 2)
        self.assertEqual(owned.raw, b"\x01" * 4)

    def test_limits_reject_unbounded_or_ambiguous_values_before_install(self):
        limits = {
            "max_prefix_bytes": observer_module.MAX_PREFIX_BYTES,
            "max_total_bytes": observer_module.MAX_TOTAL_BYTES,
            "max_calls": observer_module.MAX_CALLS,
            "max_reports": observer_module.MAX_REPORTS,
        }
        for name, ceiling in limits.items():
            for value in (-1, ceiling + 1, True, 1.0):
                with self.subTest(name=name, value=value):
                    with self.assertRaises(ValueError):
                        observer_module.NativeFeedObserver(self.module, lambda: self.current[0], **{name: value})
                    self.assertIs(self.module.wasPlay_feed, self.original)


if __name__ == "__main__":
    unittest.main()
