"""Finite contracts for the complete frozen93 diagnostic driver; no model."""
import copy
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

ROOT = Path(os.environ.get("TRANSLATION_DIAGNOSTIC_ROOT",
                           str(Path(__file__).resolve().parents[3])))
PATH = ROOT / "carr-library/scripts/qualification/translation_diagnostic/diagnostic_driver.py"
SPEC = importlib.util.spec_from_file_location("_diagnostic_driver_tests", PATH)
driver = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(driver)


class FixtureBackend:
    def __init__(self, *, fail_at=None, close_error=None, whitespace=False):
        self.identity = {"schema": "resonance-translation-diagnostic-backend/1",
                         "backend": "finite-test-fixture/no-inference",
                         "runtime_admission": {"source_fixture_only": True},
                         "recipe": {"source_fixture_only": True}}
        self.bodies = []
        self.preflight_bodies = None
        self.closed = 0
        self.fail_at = fail_at
        self.error = RuntimeError("DO_NOT_LOG_EXCEPTION_DETAIL")
        self.close_error = close_error
        self.whitespace = whitespace

    def preflight(self, bodies, *, emit, cancelled):
        self.preflight_bodies = copy.deepcopy(bodies)
        emit({"phase": "fixture_preflight", "count": len(bodies)})
        return {"status": "PASS", "source_fixture_only": True}

    def translate(self, body, *, emit, cancelled):
        self.bodies.append(copy.deepcopy(body))
        emit({"phase": "fixture_observed_call", "count": len(self.bodies)})
        if len(self.bodies) == self.fail_at:
            raise self.error
        return "\t" + body["q"] + "\r\n" if self.whitespace else body["q"]

    def close(self, *, emit):
        self.closed += 1
        emit({"phase": "fixture_settled", "source_fixture_only": True})
        if self.close_error is not None:
            raise self.close_error


class DiagnosticContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.output = self.base / "result"
        self.workload, self.corpus = driver.load_frozen_inputs(ROOT)

    def run_fixture(self, backend, **kwargs):
        return driver.run_diagnostic(backend, self.workload, self.corpus, self.output, **kwargs)

    def events(self):
        return [json.loads(line) for line in (self.output / "events.jsonl").read_text("ascii").splitlines()]

    def test_complete93_order_all64_notes_and_longs_without_quality_claim(self):
        backend = FixtureBackend()
        result = self.run_fixture(backend)
        expected = [{"q": row["q"], "source": row["source"], "target": row["target"], "format": "text"}
                    for row in self.workload["all_expected_ordered_requests"]]
        self.assertEqual(backend.bodies, expected)
        self.assertEqual(list(backend.preflight_bodies), expected)
        self.assertTrue(all(set(body) == {"q", "source", "target", "format"} for body in backend.bodies))
        self.assertEqual(result["completed_requests"], list(range(2, 95)))
        self.assertEqual(result["linguistic_quality"], "NOT_REVIEWED")
        self.assertEqual(result["provider_or_UI_qualification"], "NOT_RUN")
        self.assertEqual(backend.closed, 1)
        self.assertEqual(len(list((self.output / "requests").glob("*.json"))), 93)
        review = json.loads((self.output / "all64-review.json").read_text("ascii"))
        self.assertEqual(len(review["rows"]), 64)
        self.assertTrue(all(row["source"] == row["derivative"] for row in review["rows"]))
        self.assertTrue(all(row["semantic_review"] == "NOT_RUN" for row in review["rows"]))
        for direction, chars in (("en-uk", 7140), ("uk-en", 6660)):
            long = json.loads((self.output / direction / "long-review.json").read_text("ascii"))
            self.assertEqual(len(long["source"]), chars)
            self.assertEqual(long["source"], long["derivative"])
            introductions = json.loads((self.output / direction / "note-introduction-review.json").read_text("ascii"))
            self.assertEqual(len(introductions), 3)
            self.assertEqual((self.output / direction / "original.txt").read_bytes(),
                             (self.output / direction / "translated.txt").read_bytes())

    def test_returned_whitespace_and_raw_request_are_not_repaired(self):
        backend = FixtureBackend(whitespace=True)
        self.run_fixture(backend)
        first = json.loads((self.output / "requests/002.json").read_text("ascii"))
        self.assertEqual(first["request"]["q"], "Research note")
        self.assertEqual(first["derivative"], "\tResearch note\r\n")
        self.assertEqual(first["derivative_sha256"], sha256(b"\tResearch note\r\n").hexdigest())
        self.assertTrue((self.output / "en-uk/translated.txt").read_bytes().startswith(b"# \tResearch note\r\n\n"))
        self.assertFalse(first["output_repaired"])

    def test_modified_resealed_or_reordered_workload_refuses_before_calls(self):
        for change in ("source", "order", "literal", "metadata"):
            with self.subTest(change=change):
                workload = copy.deepcopy(self.workload)
                if change == "source":
                    row = workload["all_expected_ordered_requests"][0]
                    row["q"] = "Changed"
                    row["characters"] = len(row["q"])
                    row["source_sha256"] = sha256(row["q"].encode()).hexdigest()
                elif change == "order":
                    workload["all_expected_ordered_requests"].reverse()
                elif change == "literal":
                    workload["all_source_parts"][0]["q"] = "## "
                else:
                    workload["directions"][0]["source_sha256"] = "0" * 64
                backend = FixtureBackend()
                with self.assertRaises(ValueError):
                    driver.run_diagnostic(backend, workload, self.corpus, self.base / change)
                self.assertEqual(backend.closed, 1)
                self.assertEqual(backend.bodies, [])
                self.assertFalse((self.base / change).exists())

    def test_existing_destination_is_not_replaced_and_backend_closes(self):
        self.output.mkdir()
        (self.output / "foreign").write_bytes(b"original")
        backend = FixtureBackend()
        with self.assertRaises(FileExistsError):
            self.run_fixture(backend)
        self.assertEqual((self.output / "foreign").read_bytes(), b"original")
        self.assertEqual(list(self.output.iterdir()), [self.output / "foreign"])
        self.assertEqual(backend.closed, 1)
        self.assertEqual(backend.bodies, [])

    def test_preflight_refusal_retains_error_and_makes_zero_inference(self):
        backend = FixtureBackend()
        backend.preflight = lambda *_args, **_kwargs: {"status": "FAIL"}
        with self.assertRaises(ValueError):
            self.run_fixture(backend)
        self.assertEqual(backend.bodies, [])
        self.assertEqual(backend.closed, 1)
        self.assertEqual(json.loads((self.output / "failure.json").read_text("ascii"))["completed_requests"], [])
        self.assertFalse((self.output / "summary.json").exists())
        self.assertTrue(any(r["event"].get("phase") == "diagnostic_error" for r in self.events()))

    def test_translation_failure_retains_exact_completed_prefix_and_journal(self):
        backend = FixtureBackend(fail_at=3)
        with self.assertRaises(RuntimeError) as caught:
            self.run_fixture(backend)
        self.assertIs(caught.exception, backend.error)
        self.assertEqual(len(backend.bodies), 3)
        self.assertEqual(backend.closed, 1)
        self.assertEqual(sorted(p.name for p in (self.output / "requests").iterdir()), ["002.json", "003.json"])
        failure = json.loads((self.output / "failure.json").read_text("ascii"))
        self.assertEqual(failure["outer_index"], 4)
        self.assertEqual(failure["completed_requests"], [2, 3])
        raw = (self.output / "events.jsonl").read_text("ascii")
        self.assertNotIn("DO_NOT_LOG_EXCEPTION_DETAIL", raw)
        self.assertIn("fixture_settled", raw)
        self.assertFalse((self.output / "summary.json").exists())

    def test_cancellation_after_return_retains_native_result_before_stopping(self):
        backend = FixtureBackend()
        with self.assertRaises(InterruptedError):
            self.run_fixture(backend, cancelled=lambda: len(backend.bodies) >= 2)
        self.assertEqual(len(backend.bodies), 2)
        self.assertEqual(backend.closed, 1)
        self.assertEqual(sorted(p.name for p in (self.output / "requests").iterdir()), ["002.json", "003.json"])
        self.assertEqual(json.loads((self.output / "failure.json").read_text("ascii"))["completed_requests"], [2, 3])

    def test_preexisting_cancellation_closes_without_native_calls(self):
        backend = FixtureBackend()
        with self.assertRaises(InterruptedError):
            self.run_fixture(backend, cancelled=lambda: True)
        self.assertEqual(backend.closed, 1)
        self.assertIsNone(backend.preflight_bodies)
        self.assertEqual(backend.bodies, [])

    def test_primary_exception_survives_cleanup_failure_with_both_events(self):
        cleanup = OSError("CLOSE_DETAIL_NOT_FOR_JOURNAL")
        backend = FixtureBackend(fail_at=1, close_error=cleanup)
        with self.assertRaises(RuntimeError) as caught:
            self.run_fixture(backend)
        self.assertIs(caught.exception, backend.error)
        phases = [row["event"].get("phase") for row in self.events()]
        self.assertIn("diagnostic_error", phases)
        self.assertIn("backend_close_error", phases)
        self.assertEqual(backend.closed, 1)

    def test_cleanup_failure_cannot_produce_success_summary(self):
        backend = FixtureBackend(close_error=OSError("close"))
        with self.assertRaises(OSError):
            self.run_fixture(backend)
        self.assertEqual(len(backend.bodies), 93)
        self.assertTrue((self.output / "all64-review.json").is_file())
        self.assertTrue((self.output / "cleanup-failure.json").is_file())
        self.assertFalse((self.output / "summary.json").exists())
        self.assertEqual(backend.closed, 1)

    def test_backend_identity_mutation_refuses_after_retaining_results(self):
        backend = FixtureBackend()
        original = backend.translate
        def changed(body, **kwargs):
            result = original(body, **kwargs)
            backend.identity["recipe"]["mutated"] = True
            return result
        backend.translate = changed
        with self.assertRaisesRegex(ValueError, "identity changed"):
            self.run_fixture(backend)
        self.assertEqual(len(list((self.output / "requests").glob("*.json"))), 93)
        self.assertFalse((self.output / "summary.json").exists())
        self.assertEqual(backend.closed, 1)

    def test_invalid_derivatives_are_retained_as_failure_without_followup(self):
        for label, value in (("empty", ""), ("nonstring", None), ("nul_character", "a\0b"), ("surrogate", "\ud800")):
            with self.subTest(label=label):
                backend = FixtureBackend()
                backend.translate = lambda _body, **_kwargs: value
                with self.assertRaises((ValueError, UnicodeError)):
                    driver.run_diagnostic(backend, self.workload, self.corpus, self.base / label)
                self.assertEqual(backend.closed, 1)
                self.assertFalse((self.base / label / "summary.json").exists())

    def test_journal_budget_refuses_without_overwriting_complete_events(self):
        path = self.base / "journal"
        journal = driver.Journal(path)
        with mock.patch.object(driver, "MAX_EVENTS", 2):
            journal.emit({"phase": "first"})
            journal.emit({"phase": "second"})
            with self.assertRaises(ValueError):
                journal.emit({"phase": "third"})
        journal.close()
        self.assertEqual([json.loads(s)["event"]["phase"] for s in path.read_text("ascii").splitlines()], ["first", "second"])
        self.assertEqual(journal.records, 2)

    def test_pinned_read_rejects_mutated_and_hardlinked_real_file(self):
        path = self.base / "corpus.py"
        original = (ROOT / "carr-library/scripts/res09_quality_cases.py").read_bytes()
        path.write_bytes(original)
        self.assertEqual(driver._read(path, driver.CORPUS_BYTES, driver.CORPUS_SHA256, driver.CORPUS_BLOB), original)
        path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
        with self.assertRaises(ValueError):
            driver._read(path, driver.CORPUS_BYTES, driver.CORPUS_SHA256, driver.CORPUS_BLOB)
        path.write_bytes(original)
        os.link(path, self.base / "alias")
        with self.assertRaises(ValueError):
            driver._read(path, driver.CORPUS_BYTES, driver.CORPUS_SHA256, driver.CORPUS_BLOB)

    def test_backend_identity_schema_refuses_before_workload_execution(self):
        backend = FixtureBackend()
        backend.identity["unreviewed"] = True
        with self.assertRaises(ValueError):
            self.run_fixture(backend)
        self.assertEqual(backend.closed, 1)
        self.assertEqual(backend.bodies, [])
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
