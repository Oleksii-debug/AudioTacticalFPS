"""Real tiny-file and byte-level contracts; no VAE/model execution is represented."""
from __future__ import annotations

from array import array
from contextlib import ExitStack
from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import runpy
import struct
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
C = runpy.run_path(str(HERE / "observe_acestep_vae.py"))


class Contracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve(strict=True)

    def file(self, name="input.bin", raw=b"original"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return path, len(raw), hashlib.sha256(raw).hexdigest()

    def lock(self):
        return json.loads((HERE.parents[1] / "carr-library/packaging/acestep-cpu-inputs.json").read_text(encoding="utf-8"))

    def selected(self):
        return C["selected_assets"](self.lock())

    def test_exact_original_three_assets_only(self):
        selected = self.selected()
        self.assertEqual(set(selected), set(C["ASSETS"]))
        self.assertEqual(sum(row["bytes"] for row in selected.values()), 341273028)
        self.assertFalse(any("Qwen" in name or name.endswith("turbo/model.safetensors") for name in selected))

    def test_changed_original_model_hash_is_refused(self):
        lock = self.lock()
        next(row for row in lock["model"]["files"] if row["path"] == "vae/diffusion_pytorch_model.safetensors")["sha256"] = "b" * 64
        with self.assertRaises(ValueError):
            C["selected_assets"](lock)

    def test_changed_original_model_size_is_refused(self):
        lock = self.lock()
        next(row for row in lock["model"]["files"] if row["path"] == "vae/config.json")["bytes"] += 1
        with self.assertRaises(ValueError):
            C["selected_assets"](lock)

    def test_mutable_revision_or_url_is_refused(self):
        for field in ("revision", "url"):
            lock = self.lock()
            if field == "revision":
                lock["model"][field] = "main"
            else:
                next(row for row in lock["model"]["files"] if row["path"] == "vae/config.json")[field] = "https://example.invalid/config.json"
            with self.subTest(field=field), self.assertRaises(ValueError):
                C["selected_assets"](lock)

    def test_duplicate_selected_input_is_refused(self):
        lock = self.lock()
        lock["model"]["files"][0] = dict(next(row for row in lock["model"]["files"] if row["path"] == "vae/config.json"))
        with self.assertRaises(ValueError):
            C["selected_assets"](lock)

    def test_held_original_bytes_and_cursor(self):
        path, size, sha = self.file()
        with ExitStack() as stack:
            value = C["Held"](path, size, sha, stack)
            self.assertEqual(value.bytes(size), b"original")
            self.assertEqual(value.verify(), {"bytes": size, "sha256": sha})
            self.assertEqual(value.stream.tell(), 0)
        self.assertTrue(value.stream.closed)

    def test_rehashed_unapproved_bytes_cannot_borrow_pin(self):
        path, size, sha = self.file()
        path.write_bytes(b"modified")
        with ExitStack() as stack, self.assertRaises(ValueError):
            C["Held"](path, size, sha, stack)

    def test_large_model_never_enters_small_bytes_api(self):
        path, size, sha = self.file(raw=b"x" * 32)
        with ExitStack() as stack:
            value = C["Held"](path, size, sha, stack)
            with self.assertRaises(ValueError):
                value.bytes(31)

    def test_held_mutation_is_blocked_or_refused(self):
        path, size, sha = self.file()
        with ExitStack() as stack:
            value = C["Held"](path, size, sha, stack)
            try:
                path.write_bytes(b"modified")
            except PermissionError:
                self.assertEqual(value.verify()["sha256"], sha)
            else:
                with self.assertRaises(ValueError):
                    value.verify()

    def test_held_path_replacement_is_blocked_or_refused(self):
        path, size, sha = self.file()
        other, _, _ = self.file("other.bin")
        with ExitStack() as stack:
            value = C["Held"](path, size, sha, stack)
            try:
                os.replace(other, path)
            except PermissionError:
                self.assertEqual(value.verify()["sha256"], sha)
            else:
                with self.assertRaises(ValueError):
                    value.verify()

    def test_hardlinked_input_is_refused(self):
        path, size, sha = self.file()
        os.link(path, self.root / "alias.bin")
        with ExitStack() as stack, self.assertRaises(ValueError):
            C["Held"](path, size, sha, stack)

    def tiny_acquisition(self, mutate=None):
        root = self.root / "inputs"
        runtime, _, _ = self.file("runtime/original.bin", b"runtime")
        selected = {"vae/a.bin": {"path": "vae/a.bin", "bytes": 3, "sha256": C["digest"](b"abc")}}
        checks = []
        def verify():
            checks.append(True)
            if runtime.read_bytes() != b"runtime":
                raise ValueError("Prepared original runtime changed")
        def downloader(row, target):
            target.parent.mkdir(parents=True)
            target.write_bytes(b"abc")
            if mutate:
                mutate(root, runtime)
        return root, selected, checks, verify, downloader

    def test_acquisition_preserves_original_runtime_before_and_after(self):
        root, chosen, checks, verify, download = self.tiny_acquisition()
        result = C["acquire_selected"](root, chosen, download, verify)
        self.assertEqual(result["vae/a.bin"]["sha256"], C["digest"](b"abc"))
        self.assertEqual(len(checks), 2)

    def test_late_prepared_runtime_mutation_refuses_acquisition(self):
        root, chosen, checks, verify, download = self.tiny_acquisition(
            lambda _root, runtime: runtime.write_bytes(b"changed"))
        with self.assertRaisesRegex(ValueError, "Prepared original"):
            C["acquire_selected"](root, chosen, download, verify)
        self.assertEqual(len(checks), 2)

    def test_unlisted_model_or_code_refuses_inverse_inventory(self):
        root, chosen, _, verify, download = self.tiny_acquisition(
            lambda path, _runtime: (path / "unlisted.py").write_bytes(b"unadmitted"))
        with self.assertRaisesRegex(ValueError, "Only the three"):
            C["acquire_selected"](root, chosen, download, verify)

    def test_acquisition_never_reuses_existing_destination(self):
        root, chosen, checks, verify, download = self.tiny_acquisition()
        root.mkdir()
        marker = root / "keep"
        marker.write_bytes(b"owner")
        with self.assertRaises(ValueError):
            C["acquire_selected"](root, chosen, download, verify)
        self.assertEqual(marker.read_bytes(), b"owner")
        self.assertEqual(checks, [])

    def test_loading_information_retains_every_original_list(self):
        value = {name: [] for name in C["LOADING_FIELDS"]}
        value["missing_keys"] = ["encoder.conv1.weight_g"]
        self.assertEqual(C["checked_loading"](value), value)
        self.assertEqual(C["checked_loading"](value)["missing_keys"], ["encoder.conv1.weight_g"])

    def test_loading_information_unknown_or_unbounded_is_refused(self):
        for value in ({}, {"missing_keys": []}, {name: None for name in C["LOADING_FIELDS"]},
                      {name: ["x" * 131073] for name in C["LOADING_FIELDS"]}):
            with self.subTest(value_type=type(value).__name__), self.assertRaises(ValueError):
                C["checked_loading"](value)

    def test_authored_sine_is_deterministic_and_has_independent_channels(self):
        raw = C["sine_bytes"](4800)
        self.assertEqual(raw, C["sine_bytes"](4800))
        values = array("f")
        values.frombytes(raw)
        self.assertEqual(len(values), 9600)
        for channel, frequency in enumerate((440, 660)):
            observed = values[channel * 4800:(channel + 1) * 4800]
            self.assertAlmostEqual(math.sqrt(math.fsum(x*x for x in observed)/4800), .1 / math.sqrt(2), places=7)
            self.assertAlmostEqual(observed[37], .1 * math.sin(2 * math.pi * frequency * 37 / 48000), places=7)
        self.assertNotEqual(values[:4800], values[4800:])

    def test_authored_sine_rejects_unbounded_or_nonintegral_geometry(self):
        for value in (0, -1, True, 1.5, C["FRAMES"] + 1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                C["sine_bytes"](value)

    def test_real_float_wav_preserves_every_sample_bit_and_geometry(self):
        planar = struct.pack("<8f", 0.0, -0.0, .25, -.5, .125, -.125, .75, -.75)
        raw = C["float_wav_bytes"](planar, 4)
        path = self.root / "authored.wav"
        C["write_new"](path, raw)
        retained = path.read_bytes()
        self.assertEqual(retained[:4], b"RIFF")
        self.assertEqual(struct.unpack_from("<I", retained, 4)[0], len(retained) - 8)
        self.assertEqual(struct.unpack_from("<HHIIHH", retained, 20), (3, 2, 48000, 384000, 8, 32))
        self.assertEqual(retained[36:40], b"fact")
        self.assertEqual(struct.unpack_from("<I", retained, 44)[0], 4)
        self.assertEqual(retained[48:52], b"data")
        for frame in range(4):
            for channel in range(2):
                start = 56 + 4 * (frame * 2 + channel)
                source = 4 * (channel * 4 + frame)
                self.assertEqual(retained[start:start + 4], planar[source:source + 4])

    def test_nonfinite_or_incomplete_wav_is_refused(self):
        for raw in (b"x", struct.pack("<2f", math.nan, 0), struct.pack("<2f", math.inf, 0)):
            with self.subTest(raw_size=len(raw)), self.assertRaises(ValueError):
                C["float_wav_bytes"](raw, 1)

    def test_existing_authored_output_is_not_overwritten(self):
        path, _, _ = self.file("original.wav", b"original audio")
        with self.assertRaises(FileExistsError):
            C["write_new"](path, b"new")
        self.assertEqual(path.read_bytes(), b"original audio")

    def test_zero_roundtrip_records_loss_without_gain_or_quality_pass(self):
        original = struct.pack("<8f", 1, -1, 1, -1, .5, -.5, .5, -.5)
        zero = b"\0" * len(original)
        rows = C["compare_audio"](original, zero, 4)
        self.assertEqual([row["output_ac_rms"] for row in rows], [0.0, 0.0])
        self.assertEqual([row["correlation"] for row in rows], [None, None])
        self.assertTrue(all(row["sample_shift_or_gain_applied"] is False for row in rows))
        self.assertEqual([row["rmse"] for row in rows], [1.0, .5])
        self.assertEqual(original, struct.pack("<8f", 1, -1, 1, -1, .5, -.5, .5, -.5))

    def test_exact_roundtrip_has_zero_error_without_alignment(self):
        raw = C["sine_bytes"](480)
        for row in C["compare_audio"](raw, raw, 480):
            self.assertEqual(row["rmse"], 0.0)
            self.assertAlmostEqual(row["correlation"], 1.0, places=12)
            self.assertEqual(row["output_to_input_ac_rms_ratio"], 1.0)

    def sample_report(self):
        inputs = {"vae/config.json": {"bytes": 425, "sha256": "a" * 64}}
        report = {"status": "OBSERVED", "product_sha": C["PRODUCT"], "product_tree": C["PRODUCT_TREE"],
            "model_revision": C["MODEL_REVISION"], "errors": [], "original_inputs_unchanged": True,
            "inputs_before": inputs, "inputs_after": inputs, "actual_encode_calls": 1, "actual_decode_calls": 2,
            "gain_or_normalization_modified": False, "dit_or_text_inference": "NOT_RUN",
            "audio": {name: {} for name in C["WAV_NAMES"]},
            "loading_info": {name: [] for name in C["LOADING_FIELDS"]}}
        return inputs, report

    def test_explicit_synthetic_complete_receipt(self):
        inputs, report = self.sample_report()
        self.assertIs(C["require_native_report"](report, inputs), report)

    def test_partial_or_modified_receipts_remain_refused(self):
        changes = {"status": "FAIL", "actual_encode_calls": 0, "actual_decode_calls": 1,
                   "original_inputs_unchanged": False, "gain_or_normalization_modified": True,
                   "dit_or_text_inference": "PASS", "errors": [{"original": "failure"}], "audio": {}}
        for key, value in changes.items():
            inputs, report = self.sample_report()
            report[key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                C["require_native_report"](report, inputs)
        inputs, report = self.sample_report()
        report["loading_info"]["missing_keys"] = ["decoder.conv2.weight_g"]
        with self.assertRaises(ValueError):
            C["require_native_report"](report, inputs)

    def test_exact_module_does_not_inherit_diagnostic_future_flags(self):
        path, _, _ = self.file("plain.py", b"value: Missing = 1\n")
        with self.assertRaises(NameError):
            C["module"](path, "causal_contract_plain", C["blob"](path.read_bytes()))
        path.write_bytes(b"from __future__ import annotations\nvalue: Missing = 1\n")
        actual = C["module"](path, "causal_contract_own_future", C["blob"](path.read_bytes()))
        self.addCleanup(sys.modules.pop, "causal_contract_own_future", None)
        self.assertEqual(actual.__annotations__["value"], "Missing")

    def test_complete_json_never_overwrites_previous_failure(self):
        path, _, _ = self.file("failure.json", b'{"status":"FAIL"}\n')
        with self.assertRaises(FileExistsError):
            C["write_json"](path, {"status": "OBSERVED"})
        self.assertEqual(json.loads(path.read_bytes())["status"], "FAIL")


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Contracts))
    if result.testsRun != 28 or result.failures or result.errors or result.skipped or result.expectedFailures or result.unexpectedSuccesses or not result.wasSuccessful():
        raise SystemExit(1)
    print(json.dumps({"status": "PASS", "cases": result.testsRun, "skips": 0,
                      "model_execution": "NOT_RUN", "fixture_scope": "TINY_FILES_AND_RAW_FLOAT_BYTES"}))
