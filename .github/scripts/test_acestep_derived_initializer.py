"""Inert integration contracts for the original-prefix derived RoPE driver.

Synthetic reports below test receipt rejection, never native model correctness.
The only child is a harmless source-bound bootstrap fixture; no model is loaded.
"""
from __future__ import annotations
import ast
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
RUNNER_BLOB = "d934bf0ae216b6a93815ee4a92f724c41815044f"
CHECKER_BLOB = "c8e3e02a3cd3f8223d82b7e216f37c7e7a8756ce"
ORIGINAL_BLOB = "7562f623b9f08fc150e719ced7822ea3959463c1"


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def load(name, path, expected):
    raw = path.read_bytes()
    if git_blob(raw) != expected:
        raise ValueError("Independently reviewed integration source differs.")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(raw, str(path), "exec", dont_inherit=True, optimize=sys.flags.optimize), module.__dict__)
    return module


RUNNER = load("rope_native_inert_runner", HERE / "observe_acestep_derived_rope.py", RUNNER_BLOB)
CHECKER = load("rope_native_inert_checker", HERE / "verify_acestep_derived_rope.py", CHECKER_BLOB)


def raw_json(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n").encode("ascii")


def synthetic_result():
    fresh = CHECKER.describe(struct.pack("<ffff", 1.0, .1, .01, .001))
    rows = []
    for role in ("dit", "text"):
        for path in CHECKER.PATHS[role]:
            rows.append({"role": role, "path": path, "exact": True,
                         "fresh": copy.deepcopy(fresh),
                         "inv_freq": copy.deepcopy(fresh) | {"exact_fresh_bits": True},
                         "original_inv_freq": copy.deepcopy(fresh) | {"exact_fresh_bits": True}})
    return {"schema": 1, "status": "EXACT_DERIVED_ROPE",
            "scope": "SIX_NONPERSISTENT_ROPE_MODULES_ONLY",
            "model_forwards": 0, "repairs": 0, "quality": "NOT_ATTESTED",
            "configs": copy.deepcopy(CHECKER.CONFIGS),
            "original_config_final_hashes": "UNCHANGED", "current": None, "modules": rows}


class DriverContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve(strict=True)

    def stage(self, result=None, status="OBSERVED_EXACT_DERIVED_ROPE"):
        stage = self.root / "stage"
        stage.mkdir()
        source = stage / ".derived-rope"
        source.mkdir()
        value = synthetic_result() if result is None else result
        body = raw_json(value)
        (source / "derived-rope.json").write_bytes(body)
        child = {"schema": "explicit-inert-test-child", "status": status,
                 "files": {"derived-rope.json": {"bytes": len(body),
                           "sha256": hashlib.sha256(body).hexdigest()}}}
        (source / "derived-rope-child.json").write_bytes(raw_json(child))
        return stage, source, body

    def test_original_prefix_and_owned_process_functions_are_byte_identical(self):
        original_raw = (HERE / "observe_acestep_loaded_values.py").read_bytes()
        self.assertEqual(git_blob(original_raw), ORIGINAL_BLOB)
        actual_raw = (HERE / "observe_acestep_derived_rope.py").read_bytes()
        def functions(raw):
            source = raw.decode("utf-8")
            return {node.name: ast.get_source_segment(source, node)
                    for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)}
        original, actual = functions(original_raw), functions(actual_raw)
        for name in ("initializer_source", "execute_initializer", "observe_owned_launch",
                     "installed_identity"):
            self.assertEqual(actual[name], original[name], name)
        self.assertNotIn("compare_original_model(", actual_raw.decode("utf-8"))

    def test_actual_production_worker_stops_at_the_exact_original_prefix(self):
        raw = (REPO / "carr-library/src/carr_library/audio/music.py").read_bytes()
        self.assertEqual(git_blob(raw), RUNNER.MUSIC_BLOB)
        tree = ast.parse(raw)
        candidates = [node.value for node in tree.body if isinstance(node, ast.Assign)
                      and any(isinstance(target, ast.Name) and target.id == "_ACESTEP_WORKER"
                              for target in node.targets)]
        self.assertEqual(len(candidates), 1)
        worker = ast.literal_eval(candidates[0])
        prefix = RUNNER.initializer_source(worker)
        self.assertEqual(len(prefix.encode("utf-8")), 7874)
        self.assertEqual(hashlib.sha256(prefix.encode("utf-8")).hexdigest(), RUNNER.PREFIX_SHA)
        with self.assertRaisesRegex(ValueError, "whole worker"):
            RUNNER.initializer_source(worker + "\n")

    def test_complete_synthetic_receipt_is_only_a_six_module_no_forward_result(self):
        value = synthetic_result()
        self.assertEqual(RUNNER.require_derived_report(value, CHECKER), {"dit": 5, "text": 1})
        self.assertEqual((value["model_forwards"], value["repairs"], value["quality"]),
                         (0, 0, "NOT_ATTESTED"))

    def test_missing_alias_foreign_configuration_and_forward_claims_are_refused(self):
        altered = []
        for name, changed in (("schema", True), ("model_forwards", True),
                              ("model_forwards", 1), ("repairs", 1),
                              ("quality", "PASS"), ("status", "MISMATCH"),
                              ("current", {"path": "decoder.rotary_emb"}),
                              ("original_config_final_hashes", "PENDING")):
            value = synthetic_result()
            value[name] = changed
            altered.append(value)
        value = synthetic_result()
        value["configs"]["dit"]["sha256"] = "0" * 64
        altered.append(value)
        value = synthetic_result()
        value["modules"].pop()
        altered.append(value)
        value = synthetic_result()
        value["modules"][1] = copy.deepcopy(value["modules"][0])
        altered.append(value)
        for value in altered:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    RUNNER.require_derived_report(value, CHECKER)

    def test_actual_vector_or_fresh_reference_claim_cannot_be_relabelled_exact(self):
        for name in ("inv_freq", "original_inv_freq"):
            for field, wrong in (("exact_fresh_bits", False), ("finite", False),
                                 ("float32_le_hex", "00" * 16), ("sha256", "0" * 64),
                                 ("values", [0.0] * 4)):
                value = synthetic_result()
                value["modules"][0][name][field] = wrong
                with self.subTest(name=name, field=field):
                    with self.assertRaises(ValueError):
                        RUNNER.require_derived_report(value, CHECKER)
        value = synthetic_result()
        value["modules"][0]["exact"] = False
        with self.assertRaises(ValueError):
            RUNNER.require_derived_report(value, CHECKER)

    def test_real_complete_and_failed_partial_reports_round_trip_without_relabelling(self):
        for success in (True, False):
            with self.subTest(success=success):
                self.root = self.root / ("success" if success else "failure")
                self.root.mkdir()
                result = (synthetic_result() if success else
                          {"schema": 1, "status": "REFUSED", "current": {
                              "role": "dit", "path": "decoder.rotary_emb", "buffer": "original_inv_freq"},
                           "modules": [{"role": "dit", "path": "decoder.rotary_emb",
                                        "inv_freq": CHECKER.describe(struct.pack("<ffff", 1, .1, .01, .001))}]})
                stage, source, body = self.stage(result, "OBSERVED_EXACT_DERIVED_ROPE" if success else "FAIL")
                before = {path.name: path.read_bytes() for path in source.iterdir()}
                destination = self.root / "retained"
                receipt = RUNNER.copy_reports(stage, destination)
                self.assertEqual(receipt["status"], "RETAINED")
                self.assertEqual((destination / "derived-rope.json").read_bytes(), body)
                self.assertEqual({path.name: path.read_bytes() for path in source.iterdir()}, before)
                if not success:
                    self.assertEqual(receipt["child"]["status"], "FAIL")
                    self.assertEqual(json.loads(body)["current"]["buffer"], "original_inv_freq")

    def test_real_late_source_change_after_copy_is_refused(self):
        stage, source, body = self.stage()
        destination = self.root / "retained"
        original_write = RUNNER.write_new
        changed = body.replace(b"EXACT_DERIVED_ROPE", b"OTHER_DERIVED_ROPE")
        self.assertEqual(len(changed), len(body))
        def write(path, raw):
            result = original_write(path, raw)
            if Path(path).name == "derived-rope.json":
                (source / "derived-rope.json").write_bytes(changed)
            return result
        with mock.patch.object(RUNNER, "write_new", side_effect=write):
            with self.assertRaisesRegex(ValueError, "changed during retention"):
                RUNNER.copy_reports(stage, destination)
        self.assertEqual((source / "derived-rope.json").read_bytes(), changed)

    def test_real_inverse_inventory_hash_and_hardlink_refusals(self):
        for mode in ("extra", "hash", "link", "existing"):
            with self.subTest(mode=mode):
                self.root = self.root / mode
                self.root.mkdir()
                stage, source, _ = self.stage()
                destination = self.root / "retained"
                if mode == "extra":
                    (source / "unexpected.txt").write_bytes(b"unadmitted")
                elif mode == "hash":
                    (source / "derived-rope.json").write_bytes(b"{}")
                elif mode == "link":
                    os.link(source / "derived-rope.json", self.root / "second-link.json")
                else:
                    destination.mkdir()
                    (destination / "keep.txt").write_bytes(b"original")
                with self.assertRaises((ValueError, FileExistsError)):
                    RUNNER.copy_reports(stage, destination)
                if mode == "existing":
                    self.assertEqual((destination / "keep.txt").read_bytes(), b"original")

    def test_real_isolated_bootstrap_binds_source_and_forwards_exact_original_arguments(self):
        fixture = self.root / "fixture.py"
        raw = (b"import json\n"
               b"def child(worker, root, stage, core_path):\n"
               b"    print(json.dumps([worker, root, stage, core_path], sort_keys=True))\n")
        fixture.write_bytes(raw)
        expected = hashlib.sha256(raw).hexdigest()
        core = self.root / "core.py"
        worker = "original untouched worker text"
        code = RUNNER.bootstrap(worker, self.root, self.root, fixture, expected, core)
        command = [str(Path(sys.executable).resolve(strict=True)), "-I", "-S", "-B", "-X", "utf8", "-c", code]
        result = subprocess.run(command, cwd=self.root, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=10, check=True)
        self.assertEqual(json.loads(result.stdout), [worker, str(self.root), str(self.root), str(core)])
        fixture.write_bytes(raw + b"# changed\n")
        refused = subprocess.run(command, cwd=self.root, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, timeout=10, check=False)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn(b"runner source changed", refused.stderr)
        self.assertEqual(refused.stdout, b"")


def main():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DriverContracts)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    record = {"schema": 1, "scope": "INERT_DERIVED_DRIVER_CONTRACTS", "expected": 9,
              "tests": result.testsRun, "failures": len(result.failures),
              "errors": len(result.errors), "skipped": len(result.skipped),
              "expected_failures": len(result.expectedFailures),
              "unexpected_successes": len(result.unexpectedSuccesses),
              "native_model": "NOT_RUN", "generation": "NOT_RUN"}
    print(json.dumps(record, sort_keys=True), flush=True)
    if (not result.wasSuccessful() or result.testsRun != 9 or result.skipped
            or result.expectedFailures or result.unexpectedSuccesses):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
