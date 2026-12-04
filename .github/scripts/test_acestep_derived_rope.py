"""Small file/registry contracts and separate real-CPU derived RoPE contracts.

SourceContracts use only the standard library. CpuContracts require the already
pinned original torch/transformers closure and never acquire or load weights.
All tiny models here are explicit synthetic fixtures, not native ACE evidence.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
CORE_BLOB = "eed0db4979cf0a265cd58a6bcc2b66a1c0eda5d4"
CHECKER_BLOB = "c8e3e02a3cd3f8223d82b7e216f37c7e7a8756ce"


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def load(name, path, expected):
    raw = path.read_bytes()
    if git_blob(raw) != expected:
        raise ValueError("The independently reviewed test subject changed.")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(raw, str(path), "exec", dont_inherit=True, optimize=sys.flags.optimize), module.__dict__)
    return module


CORE = load("rope_test_original_values", HERE / "verify_acestep_loaded_values.py", CORE_BLOB)
CHECK = load("rope_test_derived", HERE / "verify_acestep_derived_rope.py", CHECKER_BLOB)


def pin(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "git_blob": git_blob(raw)}


class PlainModule:
    def __init__(self):
        self._modules = {}


class FixtureRotaryEmbedding(PlainModule):
    pass


class OtherRotaryEmbedding(PlainModule):
    pass


class SourceContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve(strict=True)
        self.path = self.root / "config.json"
        self.raw = b'{"head_dim":8,"rope_theta":10000}\n'
        self.path.write_bytes(self.raw)

    def test_held_config_reads_exact_original_bytes_and_final_identity(self):
        with CHECK.held_config(self.path, pin(self.raw), CORE) as actual:
            self.assertEqual(actual, {"head_dim": 8, "rope_theta": 10000})
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_config_admission_rejects_independent_digest_length_and_git_changes(self):
        for field, changed in (("bytes", len(self.raw) - 1), ("sha256", "0" * 64),
                               ("git_blob", "0" * 40), ("bytes", True)):
            with self.subTest(field=field, changed=changed):
                expected = pin(self.raw) | {field: changed}
                with self.assertRaises(ValueError):
                    with CHECK.held_config(self.path, expected, CORE):
                        self.fail("Wrong independent original authority was admitted.")

    def test_primed_unbuffered_config_detects_same_size_write_with_frozen_metadata(self):
        original_stamp = CORE.file_stamp
        initial = original_stamp(self.path.stat())
        changed = self.raw.replace(b"10000", b"20000")
        self.assertEqual(len(changed), len(self.raw))
        with mock.patch.object(CORE, "file_stamp", return_value=initial):
            with self.assertRaisesRegex(ValueError, "bytes or identity changed"):
                with CHECK.held_config(self.path, pin(self.raw), CORE):
                    # The actual same file is changed after the initial complete
                    # read. Only metadata is frozen; all descriptor reads are real.
                    self.path.write_bytes(changed)
        self.assertEqual(self.path.read_bytes(), changed)

    def test_duplicate_nonfinite_and_malformed_json_are_refused(self):
        for raw in (b'{"a":1,"a":2}', b'{"x":{"a":1,"a":2}}',
                    b'{"x":NaN}', b'{"x":Infinity}', b'{"x":',
                    b'[]', b'\xff\xff'):
            with self.subTest(raw=raw):
                with self.assertRaises((ValueError, UnicodeDecodeError)):
                    CHECK.parse_config(raw)

    def test_real_hardlink_is_not_an_original_ordinary_config(self):
        second = self.root / "alias.json"
        os.link(self.path, second)
        with self.assertRaisesRegex(ValueError, "ordinary"):
            with CHECK.held_config(self.path, pin(self.raw), CORE):
                self.fail("A multiply linked configuration was admitted.")

    def test_original_exception_survives_a_later_held_config_refusal(self):
        first = RuntimeError("actual primary failure")
        with self.assertRaises(RuntimeError) as caught:
            with CHECK.held_config(self.path, pin(self.raw), CORE):
                self.path.write_bytes(self.raw.replace(b"10000", b"20000"))
                raise first
        self.assertIs(caught.exception, first)
        self.assertTrue(any("Final original-config proof also failed" in note
                            for note in first.__notes__))

    def test_independent_constructor_defaults_and_head_fallback(self):
        dit = CHECK.profile("dit", {})
        text = CHECK.profile("text", {})
        self.assertEqual((dit["hidden_size"], dit["num_attention_heads"],
                          dit["resolved_head_dim"], dit["rope_theta"]),
                         (2048, 16, 128, 1000000.0))
        self.assertEqual((text["hidden_size"], text["num_attention_heads"],
                          text["resolved_head_dim"], text["rope_theta"]),
                         (4096, 32, 128, 10000.0))
        actual = CHECK.profile("text", {"hidden_size": 48, "num_attention_heads": 6,
                                       "head_dim": None})
        self.assertEqual(actual["resolved_head_dim"], 8)
        self.assertIsNone(actual["head_dim"])

    def test_invalid_and_foreign_rope_profiles_are_refused(self):
        cases = [
            {"head_dim": True}, {"head_dim": 3}, {"head_dim": 1024},
            {"rope_theta": False}, {"rope_theta": float("inf")}, {"rope_theta": 1},
            {"max_position_embeddings": False}, {"num_attention_heads": 0},
            {"partial_rotary_factor": .5}, {"rope_scaling": {"rope_type": "dynamic"}},
            {"encoder_hidden_size": 4096},
        ]
        for document in cases:
            with self.subTest(document=document):
                with self.assertRaises(ValueError):
                    CHECK.profile("dit", document)

    def test_independent_scalar_frequencies_have_known_four_dimensional_values(self):
        spec = CHECK.profile("text", {"head_dim": 4, "rope_theta": 10000})
        expected = [1.0, struct.unpack("<f", struct.pack("<f", .01))[0]]
        self.assertEqual(CHECK.analytic_values(spec), expected)
        self.assertEqual(CHECK.positive_ulp_distances(expected, expected), [0, 0])
        next_float = struct.unpack("<f", struct.pack("<I",
            struct.unpack("<I", struct.pack("<f", expected[1]))[0] + 1))[0]
        self.assertEqual(CHECK.positive_ulp_distances([next_float], [expected[1]]), [1])

    def test_nonfinite_observation_retains_bits_without_invalid_json(self):
        raw = struct.pack("<IIII", 0, 0x7F800000, 0xFF800000, 0x7FC01234)
        report = CHECK.describe(raw)
        self.assertEqual(bytes.fromhex(report["float32_le_hex"]), raw)
        self.assertFalse(report["finite"])
        self.assertEqual(report["values"], [0.0, "inf", "-inf", "nan"])
        json.dumps(report, allow_nan=False)

    def test_direct_module_walk_refuses_cycles_depth_and_unknown_rope_class(self):
        root = PlainModule()
        child = FixtureRotaryEmbedding()
        root._modules["rotary_emb"] = child
        self.assertEqual(CHECK.registered_ropes(root, FixtureRotaryEmbedding),
                         {"rotary_emb": child})
        child._modules["again"] = root
        with self.assertRaisesRegex(ValueError, "cyclic"):
            CHECK.registered_ropes(root, FixtureRotaryEmbedding)
        child._modules.clear()
        root._modules["unknown"] = OtherRotaryEmbedding()
        with self.assertRaisesRegex(ValueError, "unexplained rotary"):
            CHECK.registered_ropes(root, FixtureRotaryEmbedding)
        root = PlainModule()
        leaf = root
        for index in range(CHECK.MAX_DEPTH + 2):
            other = PlainModule()
            leaf._modules["child"] = other
            leaf = other
        with self.assertRaisesRegex(ValueError, "bound"):
            CHECK.registered_ropes(root, FixtureRotaryEmbedding)

    def test_actual_constructor_fields_cannot_be_filled_from_expected_defaults(self):
        spec = CHECK.profile("text", {"head_dim": 8})
        module = FixtureRotaryEmbedding()
        module.training = False
        module._buffers = {"inv_freq": object()}
        module._non_persistent_buffers_set = {"inv_freq"}
        module.config = SimpleNamespace(**{key: value for key, value in spec.items()
                                          if key not in {"resolved_head_dim", "rope_theta"}})
        with self.assertRaisesRegex(ValueError, "fields are missing"):
            CHECK.module_state(module, spec, FixtureRotaryEmbedding)


class CpuContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import torch
        import transformers.models.qwen3.modeling_qwen3 as original
        if torch.__version__ != "2.7.1+cpu":
            raise ValueError("These cases require the original pinned CPU torch.")
        if git_blob(Path(original.__file__).read_bytes()) != "81b16c4ee6b6eb30acc531bf8cddd31d07065ac1":
            raise ValueError("The real original rotary class source changed.")
        cls.torch = torch
        cls.original = original
        cls.rope_class = original.Qwen3RotaryEmbedding

    def fixture(self):
        torch = self.torch
        specs = {role: CHECK.profile(role, {"head_dim": 8, "hidden_size": 32,
                  "num_attention_heads": 4, "rope_theta": 10000,
                  "max_position_embeddings": 128}) for role in CHECK.PATHS}
        models = {role: torch.nn.Module() for role in CHECK.PATHS}
        for role, paths in CHECK.PATHS.items():
            config = SimpleNamespace(**{key: value for key, value in specs[role].items()
                                        if key != "resolved_head_dim"})
            for path in paths:
                parent = models[role]
                bits = path.split(".")
                for name in bits[:-1]:
                    if name not in parent._modules:
                        parent.add_module(name, torch.nn.Module())
                    parent = parent._modules[name]
                parent.add_module(bits[-1], self.rope_class(config, device=torch.device("cpu")))
            models[role].eval()
        return models, specs

    def get(self, models, role="dit", path="decoder.rotary_emb"):
        return CHECK.registered_ropes(models[role], self.rope_class)[path]

    def call(self, models, specs, core=CORE):
        return CHECK.audit_models(models, specs, core, self.torch, self.rope_class)

    def test_six_real_original_constructor_vectors_pass_without_any_mutation(self):
        models, specs = self.fixture()
        held = [(CORE.TorchView.create(module.inv_freq, self.torch), module)
                for role in CHECK.PATHS for module in
                CHECK.registered_ropes(models[role], self.rope_class).values()]
        before = [(view.stamp(), view.read(0, 16)) for view, _ in held]
        report = self.call(models, specs)
        self.assertEqual(report["status"], "EXACT_DERIVED_ROPE")
        self.assertEqual(len(report["modules"]), 6)
        self.assertTrue(all(row["exact"] for row in report["modules"]))
        self.assertEqual((report["model_forwards"], report["repairs"]), (0, 0))
        self.assertEqual([(view.stamp(), view.read(0, 16)) for view, _ in held], before)

    def test_actual_zeroed_buffer_is_reported_and_never_repaired(self):
        models, specs = self.fixture()
        module = self.get(models)
        module.inv_freq.zero_()
        with self.assertRaises(CHECK.DerivedStateMismatch) as caught:
            self.call(models, specs)
        report = caught.exception.report
        self.assertEqual(report["status"], "MISMATCH")
        row = next(row for row in report["modules"] if row["path"] == "decoder.rotary_emb")
        self.assertEqual(row["inv_freq"]["values"], [0.0] * 4)
        self.assertEqual(module.inv_freq.tolist(), [0.0] * 4)

    def test_separately_replaced_original_vector_is_independently_compared(self):
        models, specs = self.fixture()
        module = self.get(models)
        module.original_inv_freq = module.inv_freq.clone()
        module.original_inv_freq[0] = .5
        with self.assertRaises(CHECK.DerivedStateMismatch) as caught:
            self.call(models, specs)
        row = caught.exception.report["modules"][0]
        self.assertTrue(row["inv_freq"]["exact_fresh_bits"])
        self.assertFalse(row["original_inv_freq"]["exact_fresh_bits"])
        self.assertFalse(row["same_tensor_object"])

    def test_actual_cache_type_scale_and_constructor_changes_refuse_before_forward(self):
        for field, value in (("attention_scaling", .5), ("rope_type", "dynamic"),
                             ("max_seq_len_cached", 129), ("original_max_seq_len", 129)):
            with self.subTest(field=field):
                models, specs = self.fixture()
                setattr(self.get(models), field, value)
                with self.assertRaises(CHECK.DerivedStateMismatch) as caught:
                    self.call(models, specs)
                self.assertEqual(caught.exception.report["status"], "REFUSED")
        models, specs = self.fixture()
        self.get(models).config.rope_theta = 20000
        with self.assertRaises(CHECK.DerivedStateMismatch):
            self.call(models, specs)

    def test_actual_meta_dtype_shape_gradient_and_nonfinite_states_refuse(self):
        operations = [
            lambda value: value.to(device="meta"),
            lambda value: value.to(dtype=self.torch.float64),
            lambda value: value.reshape(1, 4),
            lambda value: value.clone().requires_grad_(True),
        ]
        for name in ("inv_freq", "original_inv_freq"):
            for transform in operations:
                models, specs = self.fixture()
                module = self.get(models)
                setattr(module, name, transform(getattr(module, name)))
                with self.assertRaises(CHECK.DerivedStateMismatch) as caught:
                    self.call(models, specs)
                report = caught.exception.report
                self.assertEqual(report["current"],
                                 {"role": "dit", "path": "decoder.rotary_emb", "buffer": name})
                self.assertEqual(report["modules"][0]["path"], "decoder.rotary_emb")
                actual = getattr(module, name)
                observed = report["modules"][0][name]["tensor"]
                self.assertEqual(observed["dtype"], str(actual.dtype))
                self.assertEqual(observed["device"], str(actual.device))
                self.assertEqual(observed["shape"], list(actual.shape))
                self.assertEqual(observed["is_meta"], bool(actual.is_meta))
                if name == "original_inv_freq":
                    self.assertTrue(report["modules"][0]["inv_freq"]["exact_fresh_bits"])
                    self.assertEqual(len(report["modules"][0]["inv_freq"]["float32_le_hex"]), 32)
        models, specs = self.fixture()
        self.get(models).inv_freq[1] = float("nan")
        with self.assertRaises(CHECK.DerivedStateMismatch) as caught:
            self.call(models, specs)
        raw = caught.exception.report
        self.assertEqual(raw["status"], "MISMATCH")
        self.assertFalse(raw["modules"][0]["inv_freq"]["finite"])
        json.dumps(raw, allow_nan=False)

    def test_actual_mid_audit_value_or_registry_replacement_is_detected(self):
        for mode in ("value", "registry"):
            with self.subTest(mode=mode):
                models, specs = self.fixture()
                module = self.get(models)
                target = module.inv_freq
                original_factory = CORE.TorchView.create
                mutated = []
                class Watched:
                    def __init__(self, view):
                        self.view = view
                    def __getattr__(self, key):
                        return getattr(self.view, key)
                    def read(self, offset, length):
                        raw = self.view.read(offset, length)
                        if self.view.value is target and not mutated:
                            mutated.append(True)
                            if mode == "value":
                                target[0] = .5
                            else:
                                module.inv_freq = target.clone()
                        return raw
                proxy = SimpleNamespace(TorchView=SimpleNamespace(
                    create=lambda value, torch: Watched(original_factory(value, torch))))
                with self.assertRaises(CHECK.DerivedStateMismatch) as caught:
                    self.call(models, specs, proxy)
                self.assertEqual(mutated, [True])
                self.assertEqual(caught.exception.report["status"], "REFUSED")

    def test_real_missing_extra_and_aliased_module_paths_are_refused(self):
        for mode in ("missing", "extra", "alias", "expected_alias"):
            with self.subTest(mode=mode):
                models, specs = self.fixture()
                if mode == "missing":
                    del models["dit"].decoder._modules["rotary_emb"]
                elif mode == "expected_alias":
                    models["dit"].detokenizer._modules["rotary_emb"] = self.get(models)
                else:
                    other = (self.get(models) if mode == "alias" else
                             self.rope_class(self.get(models).config, device=self.torch.device("cpu")))
                    other.eval()
                    models["dit"].add_module("extra", other)
                with self.assertRaises(CHECK.DerivedStateMismatch) as caught:
                    self.call(models, specs)
                self.assertIn("distinct module identities" if mode == "expected_alias" else "path set",
                              caught.exception.report["error"])

    def test_independent_formula_rejects_a_broken_fresh_initializer(self):
        models, specs = self.fixture()
        mapping = self.original.ROPE_INIT_FUNCTIONS
        original = mapping["default"]
        def broken(config, device=None):
            values, scale = original(config, device=device)
            return self.torch.zeros_like(values), scale
        with mock.patch.dict(mapping, {"default": broken}):
            with self.assertRaises(CHECK.DerivedStateMismatch) as caught:
                self.call(models, specs)
        self.assertEqual(caught.exception.report["status"], "REFUSED")
        self.assertEqual(self.get(models).inv_freq[0].item(), 1.0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cpu", action="store_true")
    args = parser.parse_args()
    selected = CpuContracts if args.cpu else SourceContracts
    expected = 8 if args.cpu else 12
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(selected)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    record = {"schema": 1, "scope": "REAL_TINY_CPU_ONLY" if args.cpu else "STDLIB_SOURCE_ONLY",
              "expected": expected, "tests": result.testsRun,
              "failures": len(result.failures), "errors": len(result.errors),
              "skipped": len(result.skipped), "expected_failures": len(result.expectedFailures),
              "unexpected_successes": len(result.unexpectedSuccesses),
              "native_loaded_model": "NOT_RUN", "inference": "NOT_RUN"}
    print(json.dumps(record, sort_keys=True), flush=True)
    if (not result.wasSuccessful() or result.testsRun != expected or result.skipped
            or result.expectedFailures or result.unexpectedSuccesses):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
