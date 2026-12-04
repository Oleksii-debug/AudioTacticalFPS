"""Actual pytest subtest records and strict complete-parent admission."""
from __future__ import annotations
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("actual_audio_partitions", HERE / "qualify-canonical-audio-shards.py")
API = importlib.util.module_from_spec(spec)
spec.loader.exec_module(API)

SAMPLE = r"""
import pytest

def test_pass_subtests(subtests):
    for index in range(3):
        with subtests.test(msg="original child", index=index):
            assert index >= 0

def test_failed_subtest(subtests):
    with subtests.test(msg="passing child"):
        assert True
    with subtests.test(msg="intentional failing child"):
        assert False, "intentional diagnostic regression specimen"

def test_skipped_parent():
    pytest.skip("intentional platform specimen")

def test_xfailed_parent():
    pytest.xfail("intentional expected-failure specimen")

def test_skipped_subtest(subtests):
    with subtests.test(msg="intentional skipped child"):
        pytest.skip("retained original subtest skip")
    with subtests.test(msg="later passing child"):
        assert True
"""

def observe(directory):
    import pytest
    root = Path(directory)
    specimen = root / "test_observed.py"
    specimen.write_text(SAMPLE, encoding="utf-8")
    partition = API.Partition("run", 0, None, root, None)
    selected = []

    class Capture:
        def pytest_collection_finish(self, session):
            selected.extend(item.nodeid for item in session.items)

        def pytest_runtest_logreport(self, report):
            partition.pytest_runtest_logreport(report)

    with (root / "reports.jsonl").open("x", encoding="utf-8", newline="\n") as stream:
        partition.writer = stream
        code = pytest.main([str(specimen), "-q", "-ra", "--junitxml=" + str(root / "actual.xml")],
                           plugins=[Capture()])
    (root / "observed.json").write_text(json.dumps({"exit": int(code), "nodes": selected}),
                                        encoding="utf-8")
    return int(code)

class ActualReports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory(prefix="audio-report-contract-")
        cls.root = Path(cls.directory.name)
        environment = dict(os.environ)
        environment["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        observed = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8",
                                   str(Path(__file__).resolve()), "--observe", str(cls.root)],
                                  cwd=cls.root, env=environment, capture_output=True,
                                  text=True, encoding="utf-8", timeout=120)
        if observed.returncode != 1:
            raise AssertionError("The deliberate actual pytest failure was lost: " +
                                 str(observed.returncode) + "\n" + observed.stdout + observed.stderr)
        cls.actual = json.loads((cls.root / "observed.json").read_text(encoding="utf-8"))
        if cls.actual["exit"] != 1 or len(cls.actual["nodes"]) != 5:
            raise AssertionError("The original diagnostic specimen population changed.")
        cls.original = [json.loads(line) for line in
                        (cls.root / "reports.jsonl").read_text(encoding="utf-8").splitlines()]
        cls.passing = next(node for node in cls.actual["nodes"] if node.endswith("::test_pass_subtests"))
        cls.failing = next(node for node in cls.actual["nodes"] if node.endswith("::test_failed_subtest"))

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def rows(self, phases=None):
        phases = self.original if phases is None else phases
        raw = "".join(json.dumps(row) + "\n" for row in phases).encode("utf-8")
        return API.outcomes(self.root, self.actual["nodes"], raw)

    def test_real_pytest_preserves_all_subtests_and_parent_results(self):
        rows = {row["nodeid"]: row for row in self.rows()}
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[self.passing]["outcome"], "PASSED")
        self.assertEqual(len(rows[self.passing]["subtests"]), 3)
        self.assertEqual(rows[self.failing]["outcome"], "FAILED")
        self.assertEqual(len(rows[self.failing]["subtests"]), 2)
        self.assertTrue(any(row["outcome"] == "failed" for row in rows[self.failing]["subtests"]))
        self.assertEqual(sum(len(row["subtests"]) for row in rows.values()), 7)
        self.assertEqual(sorted(row["outcome"] for row in rows.values()),
                         ["FAILED", "PASSED", "SKIPPED", "SKIPPED", "XFAIL"])

    def test_actual_junit_has_one_case_for_passing_parent_and_its_subtests(self):
        cases = [case for case in ET.parse(self.root / "actual.xml").iter("testcase")
                 if case.attrib["name"] == "test_pass_subtests"]
        self.assertEqual(len(cases), 1)
        self.assertFalse(any(cases[0].find(tag) is not None for tag in ("failure", "error", "skipped")))

    def test_duplicate_parent_call_is_rejected(self):
        phases = copy.deepcopy(self.original)
        index = next(i for i, row in enumerate(phases)
                     if row["nodeid"] == self.passing and row["when"] == "call" and row["report_kind"] == "case")
        phases.insert(index, copy.deepcopy(phases[index]))
        with self.assertRaisesRegex(ValueError, "Duplicate, incomplete"):
            self.rows(phases)

    def test_subtests_cannot_replace_missing_parent_call(self):
        phases = [row for row in self.original if not
                  (row["nodeid"] == self.passing and row["when"] == "call" and row["report_kind"] == "case")]
        with self.assertRaisesRegex(ValueError, "outside its original parent"):
            self.rows(phases)

    def test_subtest_after_parent_call_is_rejected(self):
        phases = copy.deepcopy(self.original)
        index = next(i for i, row in enumerate(phases)
                     if row["nodeid"] == self.passing and row["report_kind"] == "subtest")
        subtest = phases.pop(index)
        end = next(i for i, row in enumerate(phases)
                   if row["nodeid"] == self.passing and row["when"] == "teardown")
        phases.insert(end, subtest)
        with self.assertRaisesRegex(ValueError, "outside its original parent"):
            self.rows(phases)

    def test_subtest_cannot_claim_setup_phase(self):
        phases = copy.deepcopy(self.original)
        next(row for row in phases if row["report_kind"] == "subtest")["when"] = "setup"
        with self.assertRaisesRegex(ValueError, "lost its original identity"):
            self.rows(phases)

    def test_failed_subtest_cannot_be_hidden_by_passing_parent(self):
        phases = copy.deepcopy(self.original)
        for row in phases:
            if row["nodeid"] == self.failing and row["report_kind"] == "case" and row["when"] == "call":
                row["outcome"] = "passed"
        verdict = next(row for row in self.rows(phases) if row["nodeid"] == self.failing)
        self.assertEqual(verdict["outcome"], "FAILED")

    def test_unknown_report_kind_is_rejected(self):
        phases = copy.deepcopy(self.original)
        phases[0]["report_kind"] = "unclassified"
        with self.assertRaisesRegex(ValueError, "Unknown original"):
            self.rows(phases)

    def test_foreign_executed_case_is_rejected(self):
        phases = copy.deepcopy(self.original)
        phases[0]["nodeid"] = "foreign.py::test_foreign"
        with self.assertRaisesRegex(ValueError, "Missing or foreign"):
            self.rows(phases)

    def test_subtest_identity_is_required(self):
        phases = copy.deepcopy(self.original)
        next(row for row in phases if row["report_kind"] == "subtest")["subtest"] = None
        with self.assertRaisesRegex(ValueError, "lost its original identity"):
            self.rows(phases)

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--observe":
        raise SystemExit(observe(sys.argv[2]))
    unittest.main(verbosity=2)
