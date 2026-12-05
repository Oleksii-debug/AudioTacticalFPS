"""Finite real-Git contracts for the separate three-fixture source checkout.

These tests exercise the actual composed-source driver without running a source
suite, application, model, installer or native qualification. The final-phase
records below are explicitly synthetic reader inputs, never source proof.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/qualify_composed_source.py"
COMMITTED_MANIFEST = ROOT / "tests/composed_source_cases.json"


def load_driver():
    spec = importlib.util.spec_from_file_location("_finite_composed_fixture_driver", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    # Execute the actual complete source without writing into the clean control.
    exec(compile(SCRIPT.read_bytes(), str(SCRIPT), "exec"), module.__dict__)
    return module


def fingerprint(raw):
    return {
        "mode": "100644", "bytes": len(raw),
        "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest(),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def command(root, *arguments, input_bytes=None):
    result = subprocess.run(
        ["git", "--no-replace-objects", "-c", "core.autocrlf=false",
         "-c", "commit.gpgsign=false", "-c", "user.name=Finite source fixture",
         "-c", "user.email=finite@example.invalid", *arguments],
        cwd=root, input=input_bytes, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=15, check=True)
    return result.stdout.decode("utf-8", "strict").strip()


class Repositories:
    def __init__(self, root, driver):
        self.root, self.driver = root, driver
        self.release = root / "release"
        self.product = root / "product"
        self.control = root / "control"
        self.base = {
            "README.txt": b"Complete tracked repository metadata.\n",
            "carr-library/src/finite_package/__init__.py": b"VALUE = 1\n",
            "carr-library/bootstrap/__init__.py": b"BOOTSTRAP = 1\n",
            "carr-library/scripts/ci_check.py": b"CI_SOURCE = 1\n",
            "carr-library/docs/finite.txt": b"Unchanged tracked non-executable input.\n",
        }
        for index, name in enumerate(driver.FIXTURE_PATHS):
            self.base[name] = ("def test_original_" + str(index) + "():\n    assert True\n").encode()
        self.release.mkdir()
        command(self.release, "init", "--quiet")
        command(self.release, "config", "core.autocrlf", "false")
        command(self.release, "config", "core.hooksPath", str(root / "absent-hooks"))
        for name, raw in self.base.items():
            path = self.release / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        command(self.release, "add", "--all")
        command(self.release, "commit", "--quiet", "-m", "Finite exact release")
        self.release_commit = command(self.release, "rev-parse", "HEAD")
        for target in (self.product, self.control):
            command(root, "clone", "--quiet", "--no-hardlinks", str(self.release), str(target))
            command(target, "config", "core.autocrlf", "false")
            command(target, "config", "core.hooksPath", str(root / "absent-hooks"))
        self.after = dict(self.base)
        for index, name in enumerate(driver.FIXTURE_PATHS):
            self.after[name] = self.base[name] + ("# reviewed whole fixture " + str(index) + "\n").encode()
            (self.product / name).write_bytes(self.after[name])
        command(self.product, "add", "--all")
        command(self.product, "commit", "--quiet", "-m", "Only three finite fixtures")
        self.product_commit = command(self.product, "rev-parse", "HEAD")
        self.changes = [
            {"path": name, "before": fingerprint(self.base[name]), "after": fingerprint(self.after[name])}
            for name in driver.FIXTURE_PATHS
        ]
        self.manifest = {
            "product": self.checkout(self.release),
            "qualification_checkout": self.checkout(self.product),
            "tracked_leaves": len(self.base),
            "fixture_changes": deepcopy(self.changes),
            "groups": {"finite": [name.removeprefix("carr-library/") for name in driver.FIXTURE_PATHS]},
        }
        self.manifest_path = self.control / "carr-library/tests/composed_source_cases.json"
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        self.manifest_path.write_text(json.dumps(self.manifest, sort_keys=True) + "\n", encoding="utf-8")
        command(self.control, "add", "--all")
        command(self.control, "commit", "--quiet", "-m", "Separate finite control")
        self.control_commit = command(self.control, "rev-parse", "HEAD")

    @staticmethod
    def checkout(root):
        return {
            "commit": command(root, "rev-parse", "HEAD"),
            "tree": command(root, "rev-parse", "HEAD^{tree}"),
            "source_tree": command(root, "rev-parse", "HEAD:carr-library/src"),
            "bootstrap_tree": command(root, "rev-parse", "HEAD:carr-library/bootstrap"),
            "ci_check_blob": fingerprint((root / "carr-library/scripts/ci_check.py").read_bytes())["git_blob"],
        }

    def reset(self):
        for root, revision in ((self.release, self.release_commit),
                               (self.product, self.product_commit),
                               (self.control, self.control_commit)):
            command(root, "reset", "--hard", "--quiet", revision)
            command(root, "clean", "-fd", "--quiet")

    def commit_product(self):
        command(self.product, "add", "--all")
        command(self.product, "commit", "--quiet", "--amend", "--no-edit")

    def inventories(self):
        return (self.driver.tracked_inventory(self.release / "carr-library"),
                self.driver.tracked_inventory(self.product / "carr-library"))

    def observe(self, manifest=None, control_commit=None):
        return self.driver.identity(
            self.product / "carr-library",
            deepcopy(self.manifest) if manifest is None else manifest,
            self.control_commit if control_commit is None else control_commit)


class FixtureEquivalenceContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="composed-fixture-contract-")
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.driver = load_driver()
        cls.repositories = Repositories(Path(cls.temporary.name).resolve(), cls.driver)
        cls.full_manifest = json.loads(COMMITTED_MANIFEST.read_text(encoding="utf-8"))

    def setUp(self):
        self.r = self.repositories
        self.r.reset()
        self.paths = mock.patch.multiple(
            self.driver, CONTROL=self.r.control / "carr-library", MANIFEST=self.r.manifest_path)
        self.paths.start()
        self.addCleanup(self.paths.stop)

    def test_actual_git_checkout_identity_and_complete_tracked_map(self):
        for root, expected_files in ((self.r.release, self.r.base), (self.r.product, self.r.after)):
            with self.subTest(root=root.name):
                project = root / "carr-library"
                self.assertEqual(self.driver.checkout_identity(project), self.r.checkout(root))
                actual = self.driver.tracked_inventory(project)
                expected = {
                    name: {key: fingerprint(raw)[key] for key in ("mode", "bytes", "git_blob")}
                    for name, raw in expected_files.items()
                }
                self.assertEqual(actual, expected)
                self.assertIn("README.txt", actual)  # --full-tree includes paths above carr-library.
        parents = command(self.r.product, "rev-list", "--parents", "-n", "1", "HEAD").split()
        self.assertEqual(parents, [self.r.product_commit, self.r.release_commit])

    def test_actual_identity_retains_both_checkouts_and_all_closed_fixture_originals(self):
        before = self.r.observe()
        self.assertEqual(before, self.r.observe())
        self.assertEqual(before["product"], self.r.manifest["product"])
        self.assertEqual(before["qualification_checkout"], self.r.manifest["qualification_checkout"])
        self.assertEqual(before["fixture_changes"], self.r.changes)
        self.assertEqual(before["tracked_leaves"], len(self.r.base))
        self.assertEqual(before["control_commit"], self.r.control_commit)
        self.assertEqual(before["manifest_sha256"], hashlib.sha256(self.r.manifest_path.read_bytes()).hexdigest())
        self.assertEqual(before["driver_sha256"], hashlib.sha256(SCRIPT.read_bytes()).hexdigest())
        for key in ("source_tree", "bootstrap_tree", "ci_check_blob"):
            self.assertEqual(before["product"][key], before["qualification_checkout"][key])

    def test_actual_git_inventory_refuses_executable_and_symbolic_link_modes(self):
        name = self.driver.FIXTURE_PATHS[0]
        for mode in ("100755", "120000"):
            with self.subTest(mode=mode):
                self.r.reset()
                object_id = command(self.r.product, "hash-object", "-w", "--stdin", input_bytes=b"finite target\n")
                command(self.r.product, "update-index", "--add", "--cacheinfo", mode + "," + object_id + "," + name)
                command(self.r.product, "commit", "--quiet", "--amend", "--no-edit")
                with self.assertRaisesRegex(AssertionError, "ordinary Git blob"):
                    self.driver.tracked_inventory(self.r.product / "carr-library")

    def test_actual_git_map_refuses_added_removed_or_undeclared_tracked_changes(self):
        for mutation in ("extra", "missing", "renamed", "nonfixture", "unchanged_fixture"):
            with self.subTest(mutation=mutation):
                self.r.reset()
                path = self.r.product / ("extra-root.txt" if mutation == "extra" else "README.txt")
                if mutation == "missing":
                    path.unlink()
                elif mutation == "renamed":
                    os.replace(path, self.r.product / "renamed-root.txt")
                elif mutation == "unchanged_fixture":
                    name = self.driver.FIXTURE_PATHS[0]
                    (self.r.product / name).write_bytes(self.r.base[name])
                else:
                    path.write_bytes(b"An actual committed nonfixture change.\n")
                self.r.commit_product()
                release, qualification = self.r.inventories()
                with self.assertRaises(AssertionError):
                    self.driver.fixture_map_equivalence(
                        release, qualification, deepcopy(self.r.changes), len(self.r.base))

    def test_fixture_declaration_is_exact_closed_ordered_and_complete(self):
        release, qualification = self.r.inventories()
        for mutation in ("missing", "extra", "reordered", "other_path", "parent_path",
                         "extra_field", "missing_field", "bool_total", "wrong_total"):
            with self.subTest(mutation=mutation):
                changes, total = deepcopy(self.r.changes), len(self.r.base)
                if mutation == "missing":
                    changes.pop()
                elif mutation == "extra":
                    changes.append(deepcopy(changes[-1]))
                elif mutation == "reordered":
                    changes.reverse()
                elif mutation == "other_path":
                    changes[0]["path"] = "README.txt"
                elif mutation == "parent_path":
                    changes[0]["path"] = "carr-library/../README.txt"
                elif mutation == "extra_field":
                    changes[0]["permission"] = "unreviewed"
                elif mutation == "missing_field":
                    del changes[0]["before"]
                elif mutation == "bool_total":
                    total = True
                else:
                    total += 1
                with self.assertRaises(AssertionError):
                    self.driver.fixture_map_equivalence(release, qualification, changes, total)

    def test_declared_mode_length_and_hash_cannot_replace_actual_fixture_bytes(self):
        release, qualification = self.r.inventories()
        for field, wrong in (("mode", "100755"), ("bytes", True), ("bytes", 0),
                             ("bytes", 1024**2 + 1), ("git_blob", "f" * 40),
                             ("sha256", "F" * 64), ("sha256", "f" * 64)):
            with self.subTest(field=field, wrong=wrong):
                changes = deepcopy(self.r.changes)
                changes[0]["after"][field] = wrong
                if field == "sha256" and wrong == "f" * 64:
                    # A well-formed SHA cannot bypass the actual closed-file read.
                    self.driver.fixture_map_equivalence(release, qualification, changes, len(self.r.base))
                    with self.assertRaisesRegex(AssertionError, "bytes differ"):
                        self.driver.fixture_original(
                            self.r.product / "carr-library", changes[0]["path"], changes[0]["after"])
                else:
                    with self.assertRaises(AssertionError):
                        self.driver.fixture_map_equivalence(release, qualification, changes, len(self.r.base))

    def test_actual_file_growth_during_bounded_read_is_rejected_and_closed(self):
        row = self.r.changes[0]
        target = self.r.product / row["path"]
        opening = Path.open
        counts, streams = [], []

        class Reader:
            def __init__(self, inner):
                self.inner = inner
            def __enter__(self):
                return self
            def fileno(self):
                return self.inner.fileno()
            def read(self, count):
                counts.append(count)
                raw = self.inner.read(count)
                with opening(target, "ab") as writer:
                    writer.write(b"changed after the admitted bounded read")
                return raw
            def __exit__(self, *details):
                self.inner.close()

        def opened(path, *args, **kwargs):
            inner = opening(path, *args, **kwargs)
            if path == target and args == ("rb",):
                streams.append(inner)
                return Reader(inner)
            return inner

        with mock.patch.object(Path, "open", opened):
            with self.assertRaisesRegex(AssertionError, "during its bounded read"):
                self.driver.fixture_original(self.r.product / "carr-library", row["path"], row["after"])
        self.assertEqual(counts, [row["after"]["bytes"] + 1])
        self.assertEqual(len(streams), 1)
        self.assertTrue(streams[0].closed)

    def test_real_same_bytes_replacement_before_open_and_after_close_is_rejected(self):
        row = self.r.changes[0]
        target = self.r.product / row["path"]
        opening = Path.open
        for when in ("before_open", "after_close"):
            with self.subTest(when=when):
                self.r.reset()
                original = target.read_bytes()
                streams, replacements = [], []

                def replace():
                    temporary = target.with_name(target.name + ".replacement")
                    with opening(temporary, "xb") as writer:
                        writer.write(original)
                    os.replace(temporary, target)
                    replacements.append(True)

                class Reader:
                    def __init__(self, inner):
                        self.inner = inner
                    def __enter__(self):
                        return self
                    def fileno(self):
                        return self.inner.fileno()
                    def read(self, count):
                        return self.inner.read(count)
                    def __exit__(self, *details):
                        self.inner.close()
                        if when == "after_close":
                            replace()

                def opened(path, *args, **kwargs):
                    if path == target and args == ("rb",):
                        if when == "before_open":
                            replace()
                        inner = opening(path, *args, **kwargs)
                        streams.append(inner)
                        return Reader(inner)
                    return opening(path, *args, **kwargs)

                with mock.patch.object(Path, "open", opened):
                    with self.assertRaisesRegex(AssertionError, "descriptor opened|closed readmission"):
                        self.driver.fixture_original(
                            self.r.product / "carr-library", row["path"], row["after"])
                self.assertEqual(replacements, [True])
                self.assertEqual(len(streams), 1)
                self.assertTrue(streams[0].closed)
                self.assertEqual(target.read_bytes(), original)

    def test_identity_refuses_dirty_checked_and_other_tracked_source(self):
        for root_name, relative in (
                ("product", self.driver.FIXTURE_PATHS[0]), ("release", self.driver.FIXTURE_PATHS[1]),
                ("product", "README.txt"), ("product", "carr-library/src/untracked.py")):
            with self.subTest(root=root_name, path=relative):
                self.r.reset()
                root = getattr(self.r, root_name)
                (root / relative).write_bytes(b"Actual uncommitted source difference.\n")
                with self.assertRaises((AssertionError, subprocess.CalledProcessError)):
                    self.r.observe()

    def test_identity_requires_actual_release_qualification_and_control_commits(self):
        for mutation in ("release", "qualification", "control", "leaf_count"):
            with self.subTest(mutation=mutation):
                manifest, control = deepcopy(self.r.manifest), self.r.control_commit
                if mutation == "release":
                    manifest["product"]["commit"] = "f" * 40
                elif mutation == "qualification":
                    manifest["qualification_checkout"]["commit"] = "f" * 40
                elif mutation == "control":
                    control = "f" * 40
                else:
                    manifest["tracked_leaves"] += 1
                with self.assertRaises(AssertionError):
                    self.r.observe(manifest, control)

    def test_actual_source_bootstrap_or_ci_change_cannot_be_declared_as_fixture_work(self):
        for relative in ("carr-library/src/finite_package/__init__.py",
                         "carr-library/bootstrap/__init__.py", "carr-library/scripts/ci_check.py"):
            with self.subTest(path=relative):
                self.r.reset()
                (self.r.product / relative).write_bytes(b"ACTUAL_UNAPPROVED_CODE = 2\n")
                self.r.commit_product()
                manifest = deepcopy(self.r.manifest)
                manifest["qualification_checkout"] = self.r.checkout(self.r.product)
                with self.assertRaisesRegex(AssertionError, "changed executable release source"):
                    self.r.observe(manifest)

    def test_only_actual_git_header_parents_control_direct_parent_admission(self):
        with self.subTest(kind="message-is-not-a-parent"):
            command(self.r.product, "commit", "--quiet", "--amend", "-m",
                    "Finite fixture message\n\nparent " + "f" * 40)
            manifest = deepcopy(self.r.manifest)
            manifest["qualification_checkout"] = self.r.checkout(self.r.product)
            observed = self.r.observe(manifest)
            self.assertEqual(observed["qualification_checkout"], manifest["qualification_checkout"])
        with self.subTest(kind="actual-extra-parent"):
            self.r.reset()
            command(self.r.product, "commit", "--quiet", "--allow-empty", "-m", "A different intervening parent")
            manifest = deepcopy(self.r.manifest)
            manifest["qualification_checkout"] = self.r.checkout(self.r.product)
            with self.assertRaisesRegex(AssertionError, "only the exact release as its parent"):
                self.r.observe(manifest)

    def final_records(self, directory):
        # Synthetic records exercise only the actual final reader's identity
        # predicates. They are never emitted as execution evidence.
        manifest = deepcopy(self.full_manifest)
        for key in ("product", "qualification_checkout", "fixture_changes", "tracked_leaves"):
            manifest[key] = deepcopy(self.r.manifest[key])
        observed = self.r.observe()
        records = {}
        for phase in ("identity", "common", "platform", "media", "loopback", "mixed"):
            status = "NOT_SCHEDULED" if phase == "media" and os.name != "nt" else "PASS"
            record = {"phase": phase, "status": status, "identity_before": deepcopy(observed),
                      "identity_after": deepcopy(observed)}
            if phase != "identity":
                record["module_results"] = [
                    {"suite": suite, "passed": 1, "failed": 0, "skipped": 0, "pytest_exit": 0}
                    for suite in self.driver.group_modules(manifest, phase)]
            if phase == "mixed":
                row = manifest["mixed_platform"]["windows" if os.name == "nt" else "linux"]
                record.update(expected_skip_ids=row["expected_skip_ids"],
                              passed=row["expected_passed"], skipped=row["expected_skipped"])
            records[phase] = record
            (directory / (phase + ".json")).write_text(json.dumps(record), encoding="utf-8")
        return manifest, records

    def test_final_reader_accepts_only_matching_complete_before_and_after_records(self):
        with tempfile.TemporaryDirectory(prefix="finite-fixture-final-") as temporary:
            directory = Path(temporary)
            manifest, records = self.final_records(directory)
            report = {}
            self.driver.finalize(directory, manifest, self.r.control_commit, report)
            self.assertEqual(report["status"], "PASS")
            expected = sum(len(self.driver.group_modules(manifest, phase))
                           for phase in ("common", "platform", "media", "loopback", "mixed"))
            self.assertEqual(report["totals"]["modules"], expected)
            self.assertEqual(report["totals"]["loopback_modules"], 8)
            self.assertEqual(set(report["groups"]), set(records))
            self.assertEqual(report["strict_groups_skipped"], 0)

    def test_final_reader_refuses_missing_or_changed_fixture_identity_after_any_phase(self):
        mutations = ("missing_after", "changed_after", "changed_before_product",
                     "changed_before_qualification", "changed_fixture", "changed_leaf_count")
        with tempfile.TemporaryDirectory(prefix="finite-fixture-final-") as temporary:
            directory = Path(temporary)
            manifest, records = self.final_records(directory)
            for phase in ("identity", "common", "platform", "media", "loopback", "mixed"):
                for mutation in mutations:
                    with self.subTest(phase=phase, mutation=mutation):
                        record = deepcopy(records[phase])
                        if mutation == "missing_after":
                            del record["identity_after"]
                        elif mutation == "changed_after":
                            record["identity_after"]["control_tree"] = "f" * 40
                        else:
                            before = record["identity_before"]
                            if mutation == "changed_before_product":
                                before["product"]["commit"] = "f" * 40
                            elif mutation == "changed_before_qualification":
                                before["qualification_checkout"]["commit"] = "f" * 40
                            elif mutation == "changed_fixture":
                                before["fixture_changes"][0]["after"]["sha256"] = "f" * 64
                            else:
                                before["tracked_leaves"] += 1
                            record["identity_after"] = deepcopy(before)
                        (directory / (phase + ".json")).write_text(json.dumps(record), encoding="utf-8")
                        try:
                            with self.assertRaisesRegex(AssertionError, "required exact-source group"):
                                self.driver.finalize(directory, manifest, self.r.control_commit, {})
                        finally:
                            (directory / (phase + ".json")).write_text(
                                json.dumps(records[phase]), encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
