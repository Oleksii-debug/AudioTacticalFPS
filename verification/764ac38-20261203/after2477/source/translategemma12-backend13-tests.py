"""Focused lifecycle controls using the real dedicated core and backend.

All93 source bodies are the byte-pinned original workload. Native calls here
use finite synthetic replies only; no model, tokenizer, payload or network.
"""
from copy import deepcopy
from hashlib import sha1, sha256
from pathlib import Path
import json
import os
import tempfile
import types
import unittest
from unittest.mock import patch

REPOSITORY = Path(os.environ.get("TRANSLATION_DIAGNOSTIC_ROOT",
                                Path(__file__).resolve().parents[3]))


def load_source(path, expected, name):
    raw = Path(path).read_bytes()
    actual = sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    if actual != expected:
        raise ValueError("Pinned backend-test source changed")
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


fixture = load_source(
    REPOSITORY / "carr-library/tests/qualification/test_translategemma_protocol.py",
    "9f1560ea99643d6dc54e632d6098ff5a18e672cd", "_dedicated_finite_fixtures")
core = fixture.core
backend = load_source(
    REPOSITORY / "carr-library/scripts/qualification/translategemma12/translategemma_backend.py",
    "a7094b7aba5c26aa5d26b342d1e41ed7358a3402", "_dedicated_backend_under_test")
geometry_raw = (REPOSITORY /
    "carr-library/scripts/qualification/translation_diagnostic/frozen-request-geometry.json").read_bytes()
if (len(geometry_raw) != 226434
        or sha256(geometry_raw).hexdigest() !=
        "5c2ec4dc58b32badf31847969f356f09bd65febc6eb73ef38281db52b2e77e56"):
    raise ValueError("Original complete diagnostic geometry changed")
geometry = json.loads(geometry_raw)
BODIES = tuple({key: row[key] for key in ("q", "source", "target")} | {"format": "text"}
               for row in geometry["all_expected_ordered_requests"])
if len(BODIES) != 93:
    raise ValueError("Original93 requests required")


def identity():
    return {
        "schema": "resonance-translategemma12-admitted-runtime/1",
        "admission": "PASS", "manifest_sha256": "a" * 64,
        "model": deepcopy(core.MODEL),
        "runtime": {"device": "cpu", "threads": 2, "context_tokens": 4096,
                    "native_commit": core.NATIVE["commit"],
                    "native_archive_sha256": core.NATIVE["archive_sha256"]},
        "metadata": {"metadata_sha256": core.HEADER_METADATA_SHA256,
                     "template_sha256": core.CHAT_TEMPLATE_SHA256},
        "fixture_scope": "finite controls, no actual runtime admission",
    }


class Clock:
    def __init__(self):
        self.now = 100.0

    def monotonic(self):
        return self.now


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.model = Path(self.temporary.name) / "model.gguf"
        self.model.write_bytes(b"finite-path-only-not-model")
        self.clock = Clock()
        timer = patch.object(backend, "time", self.clock)
        timer.start()
        self.addCleanup(timer.stop)
        self.events = []

    def candidate(self):
        native = fixture.FiniteNative(self.model, BODIES)
        selected = backend.Backend(core, native, self.model, identity())
        return selected, native

    def preflight(self, selected, cancelled=lambda: False):
        return selected.preflight(BODIES, emit=self.events.append, cancelled=cancelled)

    def test_complete_frozen93_uses_seven_admission_and_all_preflight_before_inference(self):
        selected, native = self.candidate()
        before = selected.identity
        report = self.preflight(selected)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["requests"], 93)
        self.assertEqual(report["completions_during_preflight"], 0)
        self.assertTrue(report["all_sources_fit_without_truncation"])
        self.assertEqual(len(native.calls), 100)
        self.assertFalse(any(row[1] == "/completion" for row in native.calls))
        self.assertEqual(len(report["complete_prompt_token_counts"]), 93)
        self.assertEqual(native.started, 1)
        self.assertEqual(native.ready_deadline, 400.0)
        for original, row in zip(BODIES, native.calls[7:], strict=True):
            self.assertEqual(row[1], "/tokenize")
            self.assertEqual(row[2]["content"],
                fixture.INSTRUCTIONS[(original["source"], original["target"])] + original["q"])
            self.assertFalse(row[2]["parse_special"])
        for body in BODIES:
            self.assertEqual(selected.translate(deepcopy(body), emit=self.events.append,
                                                cancelled=lambda: False), native.output)
        self.assertEqual(len(native.calls), 286)
        self.assertEqual(sum(row[1] == "/completion" for row in native.calls), 93)
        self.assertEqual(sum(row[1] == "/detokenize" for row in native.calls), 93)
        self.assertEqual(selected.identity, before)
        selected.close(emit=self.events.append)
        selected.close(emit=self.events.append)
        self.assertEqual(native.stopped, 1)
        final = self.events[-1]
        self.assertEqual(final["phase"], "native_stopped")
        self.assertEqual(final["completed_requests"], 93)
        self.assertEqual(final["native_calls_excluding_health"], 286)
        self.assertTrue(final["native_cleanup_complete"])
        self.assertEqual(final["held_input_after_audit"],
                         "required from surrounding admitted runtime context")
        self.assertEqual([e["sequence"] for e in self.events if e["phase"] == "native_returned"],
                         list(range(1, 287)))

    def test_runtime_identity_is_exact_and_private_copy_cannot_be_rewritten(self):
        for change in (
            lambda v: v.update(schema="other"),
            lambda v: v.update(admission="UNKNOWN"),
            lambda v: v.update(manifest_sha256="A" * 64),
            lambda v: v["model"].update(sha256="b" * 64),
            lambda v: v["model"].update(bytes=True),
            lambda v: v["runtime"].update(threads=True),
            lambda v: v["runtime"].update(device="cuda"),
            lambda v: v["metadata"].update(template_sha256="c" * 64),
        ):
            with self.subTest(change=change):
                native = fixture.FiniteNative(self.model, BODIES)
                value = identity()
                change(value)
                with self.assertRaises(ValueError):
                    backend.Backend(core, native, self.model, value)
                self.assertEqual((native.started, native.calls), (0, []))
        value = identity()
        native = fixture.FiniteNative(self.model, BODIES)
        selected = backend.Backend(core, native, self.model, value)
        original = selected.identity
        value["model"]["bytes"] = 0
        returned = selected.identity
        returned["recipe"]["sampling"]["top_k"] = 64
        self.assertEqual(selected.identity, original)
        selected.close(emit=self.events.append)

    def test_complete_request_admission_precedes_any_native_start(self):
        invalid = [list(BODIES), BODIES[:-1]]
        for change in (
            lambda b: b.pop("format"),
            lambda b: b.update(format="html"),
            lambda b: b.update(reference="not allowed"),
            lambda b: b.update(source="ru"),
            lambda b: b.update(q=" leading whitespace"),
            lambda b: b.update(q="x" * 1001),
        ):
            values = list(deepcopy(BODIES))
            change(values[-1])
            invalid.append(tuple(values))
        for values in invalid:
            with self.subTest(shape=type(values).__name__):
                selected, native = self.candidate()
                with self.assertRaises((ValueError, core.ProtocolError)):
                    selected.preflight(values, emit=self.events.append, cancelled=lambda: False)
                self.assertEqual((native.started, native.calls), (0, []))
                with self.assertRaises(RuntimeError):
                    self.preflight(selected)
                selected.close(emit=self.events.append)

    def test_last_source_preflight_refusal_has_zero_completions_and_cannot_restart(self):
        selected, native = self.candidate()
        count = [0]
        def hook(method, route, value, result):
            if route == "/tokenize" and value["parse_special"] is False:
                count[0] += 1
                if count[0] == 93:
                    result["tokens"][0]["id"] = 105
            return result
        native.hook = hook
        with self.assertRaises(core.ProtocolError):
            self.preflight(selected)
        self.assertEqual(count[0], 93)
        self.assertEqual(len(native.calls), 100)
        self.assertFalse(any(row[1] == "/completion" for row in native.calls))
        with self.assertRaises(RuntimeError):
            selected.translate(BODIES[0], emit=self.events.append, cancelled=lambda: False)
        with self.assertRaises(RuntimeError):
            self.preflight(selected)
        selected.close(emit=self.events.append)
        self.assertEqual((native.started, native.stopped), (1, 1))

    def test_startup_or_template_failure_settles_without_generation(self):
        for failure in ("health", "template"):
            with self.subTest(failure=failure):
                selected, native = self.candidate()
                if failure == "health":
                    def fail_wait(native):
                        raise TimeoutError("finite startup refusal")
                    native.wait_hook = fail_wait
                    expected = TimeoutError
                else:
                    native.props["chat_template"] = core.CHAT_TEMPLATE
                    expected = core.ProtocolError
                with self.assertRaises(expected):
                    self.preflight(selected)
                self.assertFalse(any(row[1] == "/completion" for row in native.calls))
                with self.assertRaises(RuntimeError):
                    self.preflight(selected)
                selected.close(emit=self.events.append)
                self.assertEqual(native.stopped, 1)

    def test_request_order_or_content_changes_refuse_before_completion(self):
        for altered in (BODIES[1], dict(BODIES[0], q=BODIES[0]["q"] + "!")):
            with self.subTest(altered=altered["q"][:20]):
                selected, native = self.candidate()
                self.preflight(selected)
                with self.assertRaises(ValueError):
                    selected.translate(altered, emit=self.events.append, cancelled=lambda: False)
                self.assertEqual(len(native.calls), 100)
                with self.assertRaises(RuntimeError):
                    selected.translate(BODIES[0], emit=self.events.append, cancelled=lambda: False)
                selected.close(emit=self.events.append)

    def test_recipe_mutation_before_start_or_after_preflight_refuses(self):
        for after_preflight in (False, True):
            with self.subTest(after_preflight=after_preflight):
                selected, native = self.candidate()
                if after_preflight:
                    self.preflight(selected)
                count = len(native.calls)
                with patch.dict(core.RECIPE, {"top_k": 64}):
                    with self.assertRaises(ValueError):
                        if after_preflight:
                            selected.translate(BODIES[0], emit=self.events.append, cancelled=lambda: False)
                        else:
                            self.preflight(selected)
                self.assertEqual(len(native.calls), count)
                selected.close(emit=self.events.append)

    def test_cancellation_at_each_native_boundary_discards_unreturned_result(self):
        for stage in ("before_start", "health", "preflight", "completion", "detokenize"):
            with self.subTest(stage=stage):
                selected, native = self.candidate()
                state = {"cancelled": stage == "before_start"}
                if stage == "health":
                    native.wait_hook = lambda native: state.update(cancelled=True)
                def hook(method, route, value, result):
                    if (stage == "preflight" and route == "/tokenize" and not value["parse_special"]
                            or stage == "completion" and route == "/completion"
                            or stage == "detokenize" and route == "/detokenize"):
                        state["cancelled"] = True
                    return result
                native.hook = hook
                cancelled = lambda: state["cancelled"]
                with self.assertRaises(InterruptedError):
                    self.preflight(selected, cancelled)
                    selected.translate(BODIES[0], emit=self.events.append, cancelled=cancelled)
                self.assertFalse(any(e["phase"] == "translation_returned" for e in self.events))
                self.assertLessEqual(sum(row[1] == "/completion" for row in native.calls), 1)
                with self.assertRaises(RuntimeError):
                    selected.translate(BODIES[0], emit=self.events.append, cancelled=lambda: False)
                selected.close(emit=self.events.append)
                self.assertEqual(self.events[-1]["completed_requests"], 0)
                self.assertEqual(native.stopped, 1)

    def test_native_error_records_single_exact_attempt_and_forbids_replay(self):
        selected, native = self.candidate()
        self.preflight(selected)
        def fail(method, route, value, result):
            if route == "/completion":
                raise TimeoutError("finite native refusal")
            return result
        native.hook = fail
        with self.assertRaises(TimeoutError):
            selected.translate(BODIES[0], emit=self.events.append, cancelled=lambda: False)
        failures = [event for event in self.events if event["phase"] == "native_failed"]
        self.assertEqual(len(failures), 1)
        failed = failures[0]
        last = native.calls[-1]
        raw = core.encoded(last[2])
        self.assertEqual((failed["sequence"], failed["route"], failed["error_type"]),
                         (101, "/completion", "TimeoutError"))
        self.assertEqual((failed["request_bytes"], failed["request_sha256"]),
                         (len(raw), sha256(raw).hexdigest()))
        with self.assertRaises(RuntimeError):
            selected.translate(BODIES[0], emit=self.events.append, cancelled=lambda: False)
        self.assertEqual(len(native.calls), 101)
        selected.close(emit=self.events.append)

    def test_completion_and_detokenization_share570_and_whole6900_deadline(self):
        for near_total in (False, True):
            with self.subTest(near_total=near_total):
                selected, original = self.candidate()
                self.preflight(selected)
                if near_total:
                    self.clock.now = selected._deadline - 5
                start = self.clock.now
                expected_deadline = min(start + 570, selected._deadline)
                original_call = original.call
                def timed_call(method, route, value, *, deadline, cancelled):
                    result = original_call(method, route, value, deadline=deadline, cancelled=cancelled)
                    if route == "/completion":
                        self.clock.now += 1 if near_total else 400
                    elif route == "/detokenize":
                        self.clock.now += 5 if near_total else 180
                    # Finite equivalent of the unchanged Native's final deadline admission.
                    if self.clock.now >= deadline:
                        raise TimeoutError("finite final native deadline refusal")
                    return result
                original.call = timed_call
                with self.assertRaises(TimeoutError):
                    selected.translate(BODIES[0], emit=self.events.append, cancelled=lambda: False)
                last = original.calls[-2:]
                self.assertEqual([row[1] for row in last], ["/completion", "/detokenize"])
                self.assertEqual([row[3] for row in last], [expected_deadline, expected_deadline])
                self.assertIsNone(selected._translation_deadline)
                self.assertFalse(any(e["phase"] == "translation_returned" for e in self.events))
                selected.close(emit=self.events.append)
                self.clock.now = 100.0

    def test_whole_deadline_expiry_admits_no_new_native_exchange(self):
        selected, native = self.candidate()
        self.preflight(selected)
        self.clock.now = selected._deadline
        with self.assertRaises(InterruptedError):
            selected.translate(BODIES[0], emit=self.events.append, cancelled=lambda: False)
        self.assertEqual(len(native.calls), 100)
        self.assertIsNone(selected._translation_deadline)
        selected.close(emit=self.events.append)
        self.assertEqual(self.events[-1]["completed_requests"], 0)

    def test_evidence_callback_failure_prevents_result_retention_and_retry(self):
        selected, native = self.candidate()
        self.preflight(selected)
        def emit(event):
            if event["phase"] == "native_returned" and event["route"] == "/completion":
                raise OSError("finite evidence write refusal")
            self.events.append(event)
        with self.assertRaises(OSError):
            selected.translate(BODIES[0], emit=emit, cancelled=lambda: False)
        self.assertEqual(len(native.calls), 101)
        self.assertFalse(any(e["phase"] == "translation_returned" for e in self.events))
        with self.assertRaises(RuntimeError):
            selected.translate(BODIES[0], emit=self.events.append, cancelled=lambda: False)
        selected.close(emit=self.events.append)

    def test_native_cleanup_failure_cannot_emit_successful_settlement(self):
        for failure in ("exception", "incomplete", "running"):
            with self.subTest(failure=failure):
                selected, native = self.candidate()
                self.preflight(selected)
                self.events.clear()
                if failure == "exception":
                    def fail_stop():
                        raise OSError("finite cleanup refusal")
                    native.stop = fail_stop
                    expected = OSError
                elif failure == "incomplete":
                    native.stop = lambda: None
                    expected = RuntimeError
                else:
                    native.process = types.SimpleNamespace(poll=lambda: None)
                    expected = RuntimeError
                with self.assertRaises(expected):
                    selected.close(emit=self.events.append)
                self.assertEqual(self.events, [])


if __name__ == "__main__":
    unittest.main()
