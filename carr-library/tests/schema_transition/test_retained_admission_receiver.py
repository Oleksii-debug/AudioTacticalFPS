"""Portable rejection contracts for the Windows-only paired receiver.

These are deliberately synthetic documents and observer callbacks. They do not
exercise a native lock or qualify the product; only the separate actual Windows
baseline and complete fixed modules can do that.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import sys
import types
import unittest

PROJECT = Path(__file__).resolve().parents[2]
DRIVER = PROJECT / "scripts/qualify_retained_admission.py"
receiver = types.ModuleType("retained_admission_receiver_contract_subject")
receiver.__file__ = str(DRIVER)
exec(compile(DRIVER.read_bytes(), str(DRIVER), "exec"), receiver.__dict__)


def baseline_document():
    return dict(
        schema="res11-retained-admission-observation/1", pytest_exit=1,
        observer_errors=[], normal_owner_release_observed=True,
        witness=dict(function="file_snapshot", source_sha256="a" * 64,
                     exception_type="PermissionError", errno=13, winerror=None,
                     relative_path="runtime/resources/.admission.lock",
                     line="if stream.read(1):", size=0, read_position=0, read_bytes=1,
                     gate_held=True, writer_held=True, native_windows_backend=True),
        reports=[
            dict(nodeid=receiver.NODE, when="setup", outcome="passed",
                 exception_type=None, same_observed_exception=False),
            dict(nodeid=receiver.NODE, when="call", outcome="failed",
                 exception_type="PermissionError", same_observed_exception=True),
            dict(nodeid=receiver.NODE, when="teardown", outcome="passed",
                 exception_type=None, same_observed_exception=False),
        ])


def baseline_xml(*, extra="", failure="failure", name=None):
    name = name or receiver.NODE.split("::")[1]
    return ('<testsuites><testsuite><testcase name="' + name + '">'
            '<' + failure + ' message="synthetic parser input"/>'
            '</testcase>' + extra + '</testsuite></testsuites>').encode("utf-8")


def fixed_log(*, newline="\n", passed=(8, 11), skip=(0, 0), suites=None):
    return "".join(
        "PASS: " + suite + ": junit_passed=" + str(count) +
        ", failed=0, skipped=" + str(skipped) + ", pytest_exit=0, elapsed_seconds=0.25" + newline
        for suite, count, skipped in zip(suites or receiver.SUITES, passed, skip)
    ).encode("ascii")


class ReceiverContracts(unittest.TestCase):
    def test_exact_synthetic_parser_document_remains_a_reproduction_not_a_pass(self):
        result = receiver.validate_baseline(1, baseline_document(), baseline_xml())
        self.assertEqual(result["status"], "REPRODUCED")
        self.assertEqual(result["actual_pytest_exit"], 1)
        self.assertEqual(result["actual_failures"], 1)
        self.assertTrue(result["original_failure_preserved"])

    def test_exit_or_permission_error_without_exact_native_witness_is_rejected(self):
        for code in (0, 2, True, None):
            with self.subTest(code=code), self.assertRaises(AssertionError):
                receiver.validate_baseline(code, baseline_document(), baseline_xml())
        variants = []
        for key, value in (
            ("function", "unrelated_reader"), ("source_sha256", ""),
            ("exception_type", "RuntimeError"), ("errno", 5),
            ("relative_path", "runtime/other/.admission.lock"),
            ("line", "other.read(1)"), ("size", 1), ("read_position", 1),
            ("read_bytes", 0), ("gate_held", False), ("writer_held", False),
            ("native_windows_backend", False),
        ):
            item = baseline_document()
            item["witness"][key] = value
            variants.append((key, item))
        item = baseline_document()
        item["witness"] = None
        variants.append(("missing witness", item))
        for key, value in variants:
            with self.subTest(field=key), self.assertRaises(AssertionError):
                receiver.validate_baseline(1, value, baseline_xml())

    def test_observer_error_or_unsettled_original_owners_invalidates_reproduction(self):
        for key, value in (("observer_errors", ["native owner not found"]),
                           ("normal_owner_release_observed", False)):
            document = baseline_document()
            document[key] = value
            with self.subTest(field=key), self.assertRaises(AssertionError):
                receiver.validate_baseline(1, document, baseline_xml())

    def test_secondary_cleanup_or_assertion_failure_cannot_reuse_an_earlier_read_error(self):
        for index, key, value in (
            (0, "outcome", "failed"), (2, "outcome", "failed"),
            (1, "outcome", "passed"), (1, "exception_type", "AssertionError"),
            (1, "same_observed_exception", False),
            (1, "nodeid", "tests/security/unrelated.py::test_other"),
        ):
            document = baseline_document()
            document["reports"][index][key] = value
            with self.subTest(index=index, field=key), self.assertRaises(AssertionError):
                receiver.validate_baseline(1, document, baseline_xml())

    def test_original_junit_must_contain_one_exact_failed_case(self):
        variants = (
            baseline_xml(failure="skipped"), baseline_xml(failure="error"),
            baseline_xml(name="test_unrelated"),
            baseline_xml(extra='<testcase name="extra"/>'),
            b"<testsuites><testsuite/></testsuites>",
        )
        for raw in variants:
            with self.subTest(xml=raw), self.assertRaises(AssertionError):
                receiver.validate_baseline(1, baseline_document(), raw)

    def test_observer_callback_failure_never_replaces_the_actual_exception(self):
        observer = receiver.Observation.__new__(receiver.Observation)
        observer.source = Path(__file__).resolve()
        observer.errors = []
        observer.error = None
        original = PermissionError(13, "actual synthetic callback input")
        frame = SimpleNamespace(
            f_code=SimpleNamespace(co_name="file_snapshot", co_filename=__file__),
            f_locals={})  # the independent observation must fail closed
        returned = observer.trace(frame, "exception", (PermissionError, original, None))
        self.assertEqual(returned, observer.trace)
        self.assertIsNone(observer.error)
        self.assertEqual(original.args, (13, "actual synthetic callback input"))
        self.assertEqual(len(observer.errors), 1)
        self.assertIn("KeyError", observer.errors[0])

    def test_pytest_observer_keeps_original_exception_identity(self):
        observer = receiver.Observation.__new__(receiver.Observation)
        original = PermissionError(13, "read")
        observer.error, observer.reports, observer.errors = original, [], []
        for exception, same in ((original, True), (RuntimeError("cleanup"), False)):
            callback = observer.pytest_runtest_makereport(
                SimpleNamespace(nodeid=receiver.NODE),
                SimpleNamespace(excinfo=SimpleNamespace(value=exception)))
            next(callback)
            with self.assertRaises(StopIteration):
                callback.send(SimpleNamespace(get_result=lambda: SimpleNamespace(
                    when="call", outcome="failed")))
            self.assertEqual(observer.reports[-1]["same_observed_exception"], same)
            self.assertEqual(observer.reports[-1]["exception_type"], type(exception).__name__)
        self.assertEqual(observer.errors, [])

    def test_complete_fixed_modules_accept_actual_windows_line_endings(self):
        for newline in ("\n", "\r\n"):
            result = receiver.validate_fixed(0, fixed_log(newline=newline))
            self.assertEqual(result["totals"], dict(modules=2, passed=19, failed=0, skipped=0))

    def test_recorded_actual_windows_a_and_b_verdict_rows_are_accepted(self):
        # Copied from job144212968251/run47094845597; these are log-parser
        # fixtures, not a rerun or a replacement of that workflow's FAIL.
        observed = (
            (
                "PASS: tests/security/test_schema_transition_admission_snapshot.py: junit_passed=8, failed=0, skipped=0, pytest_exit=0, elapsed_seconds=0.97",
                "PASS: tests/security/test_schema_transition_snapshot_mutex.py: junit_passed=11, failed=0, skipped=0, pytest_exit=0, elapsed_seconds=0.38",
            ),
            (
                "PASS: tests/security/test_schema_transition_admission_snapshot.py: junit_passed=8, failed=0, skipped=0, pytest_exit=0, elapsed_seconds=1.12",
                "PASS: tests/security/test_schema_transition_snapshot_mutex.py: junit_passed=11, failed=0, skipped=0, pytest_exit=0, elapsed_seconds=0.42",
            ),
        )
        for rows in observed:
            for newline in ("\n", "\r\n"):
                with self.subTest(rows=rows, newline=repr(newline)):
                    result = receiver.validate_fixed(0, (newline.join(rows) + newline).encode("ascii"))
                    self.assertEqual(result["status"], "PASS")
                    self.assertEqual(result["totals"],
                                     dict(modules=2, passed=19, failed=0, skipped=0))
                    self.assertEqual([row["passed"] for row in result["module_results"]], [8, 11])

    def test_missing_or_malformed_actual_elapsed_field_is_not_a_complete_verdict(self):
        raw = fixed_log()
        for replacement in (b"", b", elapsed_seconds=nan", b", elapsed_seconds=inf",
                            b", elapsed_seconds=-1.00", b", elapsed_seconds=0.2",
                            b", elapsed_seconds=0.25 trailing"):
            changed = raw.replace(b", elapsed_seconds=0.25", replacement)
            with self.subTest(replacement=replacement), self.assertRaises(AssertionError):
                receiver.validate_fixed(0, changed)

    def test_partial_skipped_duplicate_or_nonzero_fixed_result_is_rejected(self):
        variants = (
            (1, fixed_log()), (True, fixed_log()),
            (0, fixed_log(passed=(7, 11))), (0, fixed_log(skip=(1, 0))),
            (0, fixed_log().splitlines(keepends=True)[0]),
            (0, fixed_log(suites=(receiver.SUITES[0], receiver.SUITES[0]))),
            (0, fixed_log() + fixed_log()),
        )
        for code, raw in variants:
            with self.subTest(code=code, raw=raw), self.assertRaises(AssertionError):
                receiver.validate_fixed(code, raw)

    def _evidence(self, root):
        control = "c" * 40
        for phase, pin in receiver.PINS.items():
            folder = root / phase
            folder.mkdir()
            identity = dict(
                product={key: pin[key] for key in ("commit", "tree", "source_tree")},
                control_commit=control, control_tree="d" * 40, driver_sha256="e" * 64)
            if phase == "baseline":
                raw = b"Synthetic contract log; no actual native execution.\n"
                observed = baseline_document()
                observed.update(source_before=identity, source_after=identity)
                receiver.save(folder / "observed-native-failure.json", observed)
                (folder / "baseline.xml").write_bytes(baseline_xml())
                outcome = receiver.validate_baseline(1, observed, baseline_xml())
                code = 1
            else:
                raw = fixed_log(newline="\r\n")
                outcome = receiver.validate_fixed(0, raw)
                code = 0
            (folder / "source.log").write_bytes(raw)
            receiver.save(folder / "result.json", dict(
                outcome, identity_before=identity, identity_after=identity,
                source_log=dict(bytes=len(raw), sha256=sha256(raw).hexdigest()),
                exit_code=code))
        return control

    def test_final_revalidates_retained_raw_results_and_exact_source(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            control = self._evidence(root)
            self.assertEqual(receiver.final(root, control)["status"], "PASS")
            path = root / "fixed-a/source.log"
            path.write_bytes(fixed_log(passed=(7, 11)))
            with self.assertRaisesRegex(AssertionError, "original phase log"):
                receiver.final(root, control)

    def test_final_rejects_partial_or_rebound_phase_despite_an_asserted_pass(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            control = self._evidence(root)
            path = root / "fixed-b/result.json"
            original = json.loads(path.read_text(encoding="utf-8"))
            for change in ("totals", "source", "missing"):
                value = deepcopy(original)
                if change == "totals":
                    value["totals"]["passed"] = 1
                elif change == "source":
                    value["identity_before"]["product"]["commit"] = "f" * 40
                else:
                    value["status"] = "RUNNING"
                path.write_text(json.dumps(value), encoding="utf-8")
                with self.subTest(change=change), self.assertRaises(AssertionError):
                    receiver.final(root, control)


if __name__ == "__main__":
    unittest.main(verbosity=2)
