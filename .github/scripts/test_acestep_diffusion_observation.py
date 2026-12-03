"""Bounded real byte/file and CPU-tensor contracts for the read-only ACE probe.

Source tests do not load Torch or model assets. Tensor tests run only with the
already prepared original isolated CPU runtime, before checkpoint acquisition.
Synthetic frames/models in these contracts are never native music evidence.
"""
from __future__ import annotations

from array import array
from contextlib import ExitStack
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ace_diffusion_contracts", HERE / "observe_acestep_diffusion.py")
C = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = C
spec.loader.exec_module(C)


def record(rows, payload=b"\0" * 8):
    header = json.dumps(rows, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    header += b" " * ((-len(header)) % 8)
    return struct.pack("<Q", len(header)) + header + payload


def one_weight():
    return {"weight": {"dtype": "F32", "shape": [2], "data_offsets": [0, 8]}}


def expected(raw):
    return {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve(strict=True)
        self.addCleanup(self.tmp.cleanup)

    def checkpoint(self, raw):
        path = self.root / "weights.safetensors"
        path.write_bytes(raw)
        return path

    def test_complete_original_checkpoint_bytes_and_metadata(self):
        raw = record(one_weight())
        path = self.checkpoint(raw)
        got = C.checkpoint_inventory(path, expected(raw))
        self.assertEqual(got["tensors"], one_weight())
        self.assertEqual(got["sha256"], sha256(raw).hexdigest())
        self.assertEqual(path.read_bytes(), raw)

    def test_checkpoint_whole_digest_refuses_changed_payload(self):
        raw = record(one_weight())
        path = self.checkpoint(raw[:-1] + b"\1")
        with self.assertRaisesRegex(ValueError, "digest"):
            C.checkpoint_inventory(path, expected(raw))

    def test_checkpoint_fixed_size_precedes_header(self):
        raw = record(one_weight())
        path = self.checkpoint(raw + b"x")
        with self.assertRaises(ValueError):
            C.checkpoint_inventory(path, expected(raw))

    def test_checkpoint_duplicate_keys_are_not_normalized(self):
        header = b'{"weight":{"dtype":"F32","shape":[2],"data_offsets":[0,8]},"weight":{"dtype":"F32","shape":[2],"data_offsets":[0,8]}}'
        raw = struct.pack("<Q", len(header)) + header + b"\0" * 8
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            C.checkpoint_inventory(self.checkpoint(raw), expected(raw))

    def test_checkpoint_overlap_is_refused(self):
        rows = one_weight()
        rows["another"] = dict(rows["weight"])
        raw = record(rows)
        with self.assertRaisesRegex(ValueError, "overlap"):
            C.checkpoint_inventory(self.checkpoint(raw), expected(raw))

    def test_checkpoint_unexplained_data_is_refused(self):
        raw = record(one_weight(), b"\0" * 12)
        with self.assertRaisesRegex(ValueError, "complete original"):
            C.checkpoint_inventory(self.checkpoint(raw), expected(raw))

    def test_checkpoint_shape_must_match_original_offsets(self):
        rows = one_weight()
        rows["weight"]["shape"] = [3]
        raw = record(rows)
        with self.assertRaisesRegex(ValueError, "bounds"):
            C.checkpoint_inventory(self.checkpoint(raw), expected(raw))

    def test_checkpoint_header_is_bounded_before_parse(self):
        raw = struct.pack("<Q", C.MAX_HEADER + 1) + b"{}"
        with self.assertRaisesRegex(ValueError, "header exceeds"):
            C.checkpoint_inventory(self.checkpoint(raw), expected(raw))

    def test_checkpoint_hardlink_alias_is_refused(self):
        raw = record(one_weight())
        path = self.checkpoint(raw)
        alias = self.root / "linked"
        os.link(path, alias)
        with self.assertRaisesRegex(ValueError, "ordinary"):
            C.checkpoint_inventory(path, expected(raw))
        self.assertEqual(alias.read_bytes(), raw)

    def test_checkpoint_unknown_tensor_metadata_is_refused(self):
        rows = one_weight()
        rows["weight"]["unsafe"] = "ignored"
        raw = record(rows)
        with self.assertRaisesRegex(ValueError, "Unexpected checkpoint"):
            C.checkpoint_inventory(self.checkpoint(raw), expected(raw))

    def test_float64_predicted_clean_is_diagnostic_only(self):
        count = 250 * 64
        raw = array("f", [2.] * count).tobytes()
        velocity = array("f", [3.] * count).tobytes()
        silence = array("f", [.5] * count).tobytes()
        output, info = C.flow_prediction(raw, velocity, .5, silence)
        values = array("d")
        values.frombytes(output)
        self.assertEqual(set(values), {.5})
        self.assertEqual(info["versus_original_silence"]["rmse"], 0)
        self.assertFalse(info["model_tensor_replaced"])
        self.assertEqual(raw, array("f", [2.] * count).tobytes())

    def test_predicted_clean_requires_actual_positive_timestep(self):
        raw = array("f", [0.] * (250 * 64)).tobytes()
        for timestep in (0, -1, 2, float("nan"), True):
            with self.subTest(timestep=timestep), self.assertRaises(ValueError):
                C.flow_prediction(raw, raw, timestep, raw)

    def test_temporal_stats_distinguish_dc_from_change(self):
        raw = array("f", [1., 5., -1., 5.]).tobytes()
        info = C.compact_float(raw, (1, 2, 2))
        self.assertEqual(info["per_channel"][0]["ac_rms"], 1)
        self.assertEqual(info["per_channel"][1]["ac_rms"], 0)
        self.assertEqual(info["temporal_ac_rms"]["maximum"], 1)

    def test_nonfinite_observation_is_not_music_success(self):
        with self.assertRaisesRegex(ValueError, "nonfinite"):
            C.compact_float(array("f", [float("nan")]).tobytes(), (1, 1, 1))

    def test_comparison_rejects_geometry_and_nonfinite(self):
        for left, right in (([1.], [1., 2.]), ([float("inf")], [1.])):
            with self.subTest(left=left), self.assertRaises(ValueError):
                C.compare_values(left, right)

    def make_observation(self):
        stage = self.root / ".ace-step-test"
        stage.mkdir()
        output = stage / ".readonly-diffusion"
        output.mkdir()
        data = b"original bounded activation"
        (output / "step-01.f32le").write_bytes(data)
        report = {"worker_sha256": C.WORKER_SHA, "source_pins": C.SOURCE_PINS,
                  "files": {"step-01.f32le": expected(data)}, "status": "FAIL"}
        C.write_json(output / "diffusion-child.json", report)
        target = self.root / "retained"
        target.mkdir()
        return stage, output, target, data

    def test_retains_actual_failed_observation_without_relabel(self):
        stage, output, target, data = self.make_observation()
        row = {}
        C.copy_observations(stage, target, row)
        self.assertEqual(row["child"]["status"], "FAIL")
        self.assertEqual((target / "step-01.f32le").read_bytes(), data)
        self.assertEqual((output / "step-01.f32le").read_bytes(), data)

    def test_observation_refuses_extra_actual_file(self):
        stage, output, target, data = self.make_observation()
        (output / "extra").write_bytes(b"unadmitted")
        with self.assertRaisesRegex(ValueError, "inventory"):
            C.copy_observations(stage, target, {})
        self.assertEqual(list(target.iterdir()), [])

    def test_changed_original_activation_is_refused(self):
        stage, output, target, data = self.make_observation()
        (output / "step-01.f32le").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            C.copy_observations(stage, target, {})

    def test_late_original_activation_change_is_refused(self):
        stage, output, target, data = self.make_observation()
        original = C.write_new
        def copied(path, raw):
            original(path, raw)
            if Path(path).name == "step-01.f32le":
                (output / "step-01.f32le").write_bytes(b"x" * len(data))
        with patch.object(C, "write_new", copied), self.assertRaisesRegex(ValueError, "during copying"):
            C.copy_observations(stage, target, {})

    def test_retention_never_overwrites_existing_evidence(self):
        stage, output, target, data = self.make_observation()
        (target / "step-01.f32le").write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            C.copy_observations(stage, target, {})
        self.assertEqual((target / "step-01.f32le").read_bytes(), b"keep")

    def test_report_cannot_borrow_other_worker_authority(self):
        stage, output, target, data = self.make_observation()
        value = json.loads((output / "diffusion-child.json").read_bytes())
        value["worker_sha256"] = "0" * 64
        (output / "diffusion-child.json").write_text(json.dumps(value), encoding="ascii")
        with self.assertRaisesRegex(ValueError, "source-bound"):
            C.copy_observations(stage, target, {})

    def test_bootstrap_executes_exact_held_source_and_literal_worker(self):
        target = self.root / "inert-observer.py"
        saved = self.root / "called.json"
        worker = "original literal \u03a9\nnot executed"
        source = ("import json\nfrom pathlib import Path\n"
                  "def run_child(worker, package, stage):\n"
                  "    Path(" + repr(str(saved)) + ").write_text(json.dumps([worker,package,stage]),encoding='ascii')\n")
        raw = source.encode()
        target.write_bytes(raw)
        code = C.bootstrap(worker, self.root, self.root, target, sha256(raw).hexdigest())
        exec(compile(code, "<actual-bootstrap-fixture>", "exec", dont_inherit=True), {})
        self.assertEqual(json.loads(saved.read_bytes()), [worker, str(self.root), str(self.root)])
        self.assertEqual(target.read_bytes(), raw)

    def test_bootstrap_refuses_source_substitution_before_entry(self):
        target = self.root / "observer.py"
        target.write_bytes(b"raise AssertionError('must not execute')\n")
        code = C.bootstrap("literal", self.root, self.root, target, "0" * 64)
        with self.assertRaisesRegex(ValueError, "Observer source changed"):
            exec(compile(code, "<actual-bootstrap-fixture>", "exec", dont_inherit=True), {})

    def test_actual_class_code_identity_refuses_different_function(self):
        package = self.root / "package"
        package.mkdir()
        path = package / C.METHODS["AudioSaver.save_audio"]
        path.parent.mkdir(parents=True)
        raw = b"class AudioSaver:\n    def save_audio(self):\n        return 1\n"
        path.write_bytes(raw)
        compiled = compile(raw, str(path), "exec", dont_inherit=True, optimize=sys.flags.optimize)
        base, _ = C.supports()
        code = next(v for v in base.code_objects(compiled) if v.co_qualname == "AudioSaver.save_audio")
        probe = C.Trace.__new__(C.Trace)
        probe.package = package
        probe.codes = {"AudioSaver.save_audio": code}
        good = types.SimpleNamespace(f_code=code)
        C.Trace.verify_frame(probe, good)
        bad = compile(raw.replace(b"return 1", b"return 2"), str(path), "exec", dont_inherit=True)
        frame = types.SimpleNamespace(f_code=next(v for v in base.code_objects(bad) if v.co_qualname == code.co_qualname))
        with self.assertRaisesRegex(ValueError, "executing handler"):
            C.Trace.verify_frame(probe, frame)

    def actual_child_observation(self, *, fail=False, cleanup_fail=False):
        worker = "print('inert original fixture')"
        child = "import sys; sys.stderr.buffer.write(b'actual child bytes\\n'); sys.stdout.buffer.write(b'done')"
        engines = types.SimpleNamespace()
        live = []
        def start(command, **options):
            result = subprocess.Popen(command, **options)
            live.append(result)
            return result
        def stop(process, *args, **kwargs):
            process.wait(timeout=10)
            if cleanup_fail:
                raise RuntimeError("original cleanup refusal")
        engines.start_owned_process, engines.stop_owned_process = start, stop
        original_import = C.importlib.import_module
        def selected_import(name, *args, **kwargs):
            return engines if name == "carr_library.audio.engines" else original_import(name, *args, **kwargs)
        def run(command, *args, **kwargs):
            with tempfile.TemporaryFile("w+b") as stderr:
                process = engines.start_owned_process(command, stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=stderr, cwd=kwargs["cwd"])
                try:
                    output, _ = process.communicate(timeout=10)
                    if fail:
                        raise RuntimeError("original process refusal")
                    return output
                finally:
                    engines.stop_owned_process(process)
        music = types.SimpleNamespace(_run=run, _ACESTEP_WORKER=worker)
        qualifier = types.SimpleNamespace(observe_public_worker=object(), MAX_TAIL=65536)
        stage = self.root / ".ace-step-test"
        stage.mkdir()
        original_run, original_observer = music._run, qualifier.observe_public_worker
        rows, observations = [], []
        with ExitStack() as stack:
            stack.enter_context(patch.object(C, "WORKER_SHA", sha256(worker.encode()).hexdigest()))
            stack.enter_context(patch.object(C, "bootstrap", return_value=child))
            stack.enter_context(patch.object(C, "copy_observations", lambda *args: None))
            stack.enter_context(patch.object(C.importlib, "import_module", selected_import))
            try:
                with C.instrument(music, qualifier, self.root, rows):
                    with qualifier.observe_public_worker(music, observations):
                        result = music._run([sys.executable, "-I", "-S", "-B", "-u", "-c", worker],
                            data=json.dumps({"stage": str(stage), "package_dir": str(self.root)}).encode(), cwd=stage)
            finally:
                self.assertIs(music._run, original_run)
                self.assertIs(qualifier.observe_public_worker, original_observer)
                self.assertIs(engines.start_owned_process, start)
                self.assertIs(engines.stop_owned_process, stop)
                self.assertTrue(live and all(p.poll() is not None for p in live))
        return result, rows, observations

    def test_actual_redirected_child_bootstrap_is_observed_once(self):
        output, rows, observations = self.actual_child_observation()
        self.assertEqual(output, b"done")
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0]["returncode"], 0)
        self.assertEqual(observations[0]["stderr_tail"], "actual child bytes\n")
        self.assertEqual(observations[0]["tail_sha256"], sha256(b"actual child bytes\n").hexdigest())
        self.assertEqual(observations[0]["diagnostic_bootstrap_sha256"], rows[0]["bootstrap_sha256"])

    def test_original_child_failure_is_not_replaced(self):
        with self.assertRaisesRegex(RuntimeError, "^original process refusal$"):
            self.actual_child_observation(fail=True)

    def test_original_cleanup_refusal_is_not_hidden(self):
        with self.assertRaisesRegex(RuntimeError, "^original cleanup refusal$"):
            self.actual_child_observation(cleanup_fail=True)

    def test_loading_comparison_reports_distinct_key_shape_and_dtype_facts(self):
        checkpoint = {"tensors": {"common": {"shape": [2], "dtype": "BF16"},
                                  "unused": {"shape": [1], "dtype": "F32"}}}
        actual = {"tensors": {"common": {"shape": [3], "dtype": "torch.float32", "device": "cpu"},
                              "new": {"shape": [1], "dtype": "torch.float32", "device": "cpu"}},
                  "modules": {"": {"training": False}}}
        value = C.loading_comparison(checkpoint, actual)
        self.assertFalse(value["key_shape_match"])
        self.assertEqual(value["loaded_keys_absent_in_checkpoint"], ["new"])
        self.assertEqual(value["checkpoint_keys_absent_in_loaded_model"], ["unused"])
        self.assertEqual(len(value["mismatched_shapes"]), 1)
        self.assertEqual(value["dtype_pairs"], {"BF16 -> torch.float32": 1})
        self.assertEqual(value["loaded_weight_value_equality"], "NOT_ATTESTED")


class Tensors(unittest.TestCase):
    def setUp(self):
        import torch
        self.torch = torch

    def test_actual_float_bits_and_shape_are_unchanged(self):
        value = self.torch.tensor([[[0., -0., 1., -2.]]], dtype=self.torch.float32)
        original = value.numpy().tobytes()
        raw, row = C.tensor_read(value)
        self.assertEqual(raw, original)
        self.assertEqual(value.numpy().tobytes(), original)
        self.assertEqual(row["shape"], [1, 1, 4])
        self.assertTrue(row["unchanged_during_read"])

    def test_noncontiguous_tensor_retains_original_stride_and_values(self):
        value = self.torch.arange(24, dtype=self.torch.float32).reshape(1, 4, 6).transpose(1, 2)
        strides = tuple(value.stride())
        raw, row = C.tensor_read(value)
        self.assertEqual(row["shape"], [1, 6, 4])
        self.assertEqual(tuple(value.stride()), strides)
        self.assertEqual(raw, value.numpy().tobytes(order="C"))

    def test_dtype_promotion_is_not_admitted(self):
        with self.assertRaisesRegex(ValueError, "dtype conversion"):
            C.tensor_read(self.torch.ones(2, dtype=self.torch.float64))

    def test_actual_boolean_and_integer_masks_are_observed_exactly(self):
        for value, encoding, raw in (
                (self.torch.tensor([True, False]), "bool8", b"\1\0"),
                (self.torch.tensor([0, 7], dtype=self.torch.int64), "i64le", struct.pack("<qq", 0, 7))):
            observed, row = C.tensor_read(value)
            self.assertEqual((observed, row["encoding"]), (raw, encoding))

    def test_tensor_read_refuses_oversized_geometry_before_copy(self):
        value = self.torch.ones(8, dtype=self.torch.float32)
        with patch.object(C, "MAX_TENSOR_BYTES", 16), self.assertRaisesRegex(ValueError, "read budget"):
            C.tensor_read(value)
        self.assertEqual(value.tolist(), [1.] * 8)

    def test_actual_model_inventory_ignores_nonpersistent_and_runs_no_hooks(self):
        torch = self.torch
        class Small(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.weight = torch.nn.Parameter(torch.tensor([1., 2.]))
                self.register_buffer("persistent", torch.tensor([3.]))
                self.register_buffer("temporary", torch.tensor([4.]), persistent=False)
            def state_dict(self, *args, **kwargs):
                raise AssertionError("The observer must not run state hooks.")
        model = Small().eval()
        original = model.weight.detach().clone()
        value = C.model_inventory(model)
        self.assertEqual(set(value["tensors"]), {"weight", "persistent"})
        self.assertFalse(value["modules"][""]["training"])
        self.assertTrue(torch.equal(model.weight, original))
        self.assertTrue(all(v["device"] == "cpu" for v in value["tensors"].values()))

    def test_complete_actual_registered_alias_names_are_retained(self):
        torch = self.torch
        model = torch.nn.Module()
        sub = torch.nn.Linear(2, 1)
        model.first = sub
        model.second = sub
        inventory = C.model_inventory(model)
        self.assertEqual(set(inventory["tensors"]), {"first.weight", "first.bias", "second.weight", "second.bias"})
        self.assertEqual(set(inventory["modules"]), {"", "first.", "second."})

    def test_actual_cpu_latent_flow_observation_does_not_mutate(self):
        torch = self.torch
        x = torch.linspace(-1, 1, 16000, dtype=torch.float32).reshape(1, 250, 64)
        velocity = torch.ones_like(x) * .25
        silence = torch.zeros_like(x)
        original = x.clone()
        xr, _ = C.tensor_read(x)
        vr, _ = C.tensor_read(velocity)
        sr, _ = C.tensor_read(silence)
        raw, report = C.flow_prediction(xr, vr, .5, sr)
        actual = array("d")
        actual.frombytes(raw)
        self.assertAlmostEqual(actual[0], -1.125)
        self.assertAlmostEqual(actual[-1], .875)
        self.assertTrue(torch.equal(x, original))
        self.assertFalse(report["model_tensor_replaced"])


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("source", "tensor"))
    parser.add_argument("--package-dir", type=Path)
    args = parser.parse_args()
    if args.phase == "tensor":
        if (sys.platform != "win32" or sys.version_info[:3] != (3, 11, 18)
                or not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode
                or args.package_dir is None):
            raise ValueError("Use the original isolated f317 prepared CPU runtime for tensor contracts.")
        sys.path.insert(0, str(C.directory(args.package_dir)))
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Files if args.phase == "source" else Tensors)
    expected_count = 28 if args.phase == "source" else 8
    if suite.countTestCases() != expected_count:
        raise ValueError("The declared complete contract count changed.")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if (not result.wasSuccessful() or result.testsRun != expected_count or result.skipped
            or result.expectedFailures or result.unexpectedSuccesses):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
