"""Focused source contracts plus four tiny real-CPU attention fixtures.

Fixtures exercise observer boundaries, not ACE model values or music quality.
The CPU cases import only the already pinned original runtime; no weights load.
"""
from __future__ import annotations

import argparse
from array import array
from hashlib import sha1
import importlib.util
import json
import math
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
CORE_BLOB = "a6938bbcfc85e2d029098cfb45955e0b8fa35934"


def git_blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


raw = (HERE / "observe_acestep_first_attention.py").read_bytes()
if git_blob(raw) != CORE_BLOB:
    raise ValueError("The reviewed attention observer source changed.")
spec = importlib.util.spec_from_file_location("ace_first_attention_tested", HERE / "observe_acestep_first_attention.py")
CORE = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = CORE
exec(compile(raw, str(HERE / "observe_acestep_first_attention.py"), "exec", dont_inherit=True), CORE.__dict__)


class FixtureFailure(RuntimeError):
    pass


class FixtureCancellation(BaseException):
    pass


def source_fixture(error=None):
    calls = []
    class Plain:
        def forward(self, *args, **kwargs):
            return args[0] if args else None
    class Decoder:
        def forward(self, *args, **kwargs):
            calls.append("decoder")
            if error is not None:
                raise error
            return object(), object()
    target, before, after, decoder = Plain(), Plain(), Plain(), Decoder()
    target.training, target.is_causal = False, False
    target.scaling = .5
    marker = (object(), None)
    def original(*args, **kwargs):
        calls.append("attention")
        if error is not None:
            raise error
        return marker
    registry = {"sdpa": original, "other": object()}
    module = SimpleNamespace(ALL_ATTENTION_FUNCTIONS=registry)
    binding = {"decoder": decoder, "target": target, "before": before, "after": after,
               "module": module, "registry": registry, "sdpa": original, "eager": original, "sources": []}
    return binding, calls, marker


class SourceContracts(unittest.TestCase):
    def restored(self, binding):
        self.assertIs(binding["module"].ALL_ATTENTION_FUNCTIONS, binding["registry"])
        for key in ("decoder", "target", "before", "after"):
            self.assertNotIn("forward", vars(binding[key]))

    def test_complete_original_code_binding_rejects_same_path_changed_function(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary).resolve(strict=True) / "original.py"
            raw = b"def sample(value):\n    return value + 1\n"
            path.write_bytes(raw)
            namespace = {}
            exec(compile(raw, str(path), "exec", dont_inherit=True), namespace)
            self.assertEqual(CORE.read_source(path), raw)
            self.assertIs(CORE.bound_function(namespace["sample"], raw, path, "sample"), namespace["sample"])
            exec(compile(raw.replace(b"+ 1", b"+ 2"), str(path), "exec", dont_inherit=True), namespace)
            with self.assertRaisesRegex(ValueError, "exact original"):
                CORE.bound_function(namespace["sample"], raw, path, "sample")

    def test_reference_allocation_plan_refuses_geometry_before_any_tensor_copy(self):
        self.assertLess(CORE.reference_budget((1,16,125,128), (1,8,98,128),
                                             (1,8,98,128), (1,1,125,98), 2), CORE.MAX_REFERENCE_BYTES)
        for query, key, value, mask, groups in (
            ((1,16,251,128), (1,8,98,128), (1,8,98,128), None, 2),
            ((1,16,250,128), (1,8,256,128), (1,8,256,128), (1,1,250,256), 2),
            ((1,16,125,128), (1,8,98,128), (1,8,98,128), (1,1,125,97), 2),
            ((1,16,125,128), (1,8,98,128), (1,8,98,128), None, True),
        ):
            with self.subTest(query=query, mask=mask, groups=groups), self.assertRaises(ValueError):
                CORE.reference_budget(query, key, value, mask, groups)

    def test_float_statistics_retain_nonfinite_bits_without_health_threshold(self):
        raw = array("f", [1.0, -1.0, -math.inf, math.inf, math.nan]).tobytes()
        row = CORE.statistics(raw)
        self.assertEqual((row["finite"], row["negative_infinity"], row["positive_infinity"], row["nan"]),
                         (2, 1, 1, 1))
        result = CORE.difference(array("f", [1,2]).tobytes(), array("f", [1,1]).tobytes())
        self.assertFalse(result["bitwise_equal"])
        self.assertEqual(result["max_absolute"], 1)
        self.assertIn("NO_HEALTH_OR_QUALITY", result["scope"])
        self.assertNotIn("healthy", result)

    def test_unselected_modules_and_registry_names_delegate_original_return_identity(self):
        binding, calls, marker = source_fixture()
        probe = CORE.FirstAttention(binding, None)
        probe.active, probe.owner = True, threading.get_ident()
        with probe.installed():
            registry = binding["module"].ALL_ATTENTION_FUNCTIONS
            self.assertIs(registry["other"], binding["registry"]["other"])
            result = registry["sdpa"](object(), None, None, None, None)
            self.assertIs(result, marker)
        self.assertEqual(calls, ["attention"])
        self.assertEqual(probe.report["tensors"], {})
        self.restored(binding)

    def test_original_attention_decoder_and_cancellation_errors_survive_observer_failure(self):
        for phase in ("attention", "decoder", "cancel"):
            error = FixtureCancellation("original cancellation") if phase == "cancel" else FixtureFailure("original " + phase)
            binding, calls, _ = source_fixture(error)
            probe = CORE.FirstAttention(binding, None)
            with self.subTest(phase=phase), self.assertRaises(type(error)) as caught:
                with probe.installed():
                    if phase == "attention":
                        probe.active, probe.owner = True, threading.get_ident()
                        binding["module"].ALL_ATTENTION_FUNCTIONS["sdpa"](
                            binding["target"], None, None, None, None,
                            dropout=0.0, scaling=.5, sliding_window=None)
                    else:
                        binding["decoder"].forward()
            self.assertIs(caught.exception, error)
            self.assertEqual(calls, ["attention" if phase == "attention" else "decoder"])
            self.assertEqual(probe.report["status"], "FAIL")
            self.assertTrue(probe.report["hooks_restored"])
            self.restored(binding)

    def test_second_decoder_stop_precedes_original_even_when_an_observation_refuses(self):
        binding, calls, _ = source_fixture()
        probe = CORE.FirstAttention(binding, None)
        with self.assertRaisesRegex(CORE.FirstStepStop, "STOP_BEFORE_SECOND"):
            with probe.installed():
                result = binding["decoder"].forward()
                self.assertIsInstance(result, tuple)
                binding["decoder"].forward()
        self.assertEqual(calls, ["decoder"])
        self.assertTrue(probe.report["stopped_before_second_decoder"])
        self.assertFalse(probe.report["second_decoder_forward_executed"])
        self.assertEqual(probe.report["status"], "FAIL")
        self.restored(binding)


class CpuContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import torch
        import transformers.models.qwen3.modeling_qwen3 as qwen
        import transformers.integrations.sdpa_attention as sdpa
        if torch.__version__ != "2.7.1+cpu":
            raise ValueError("Use the original pinned CPU Torch.")
        for module, path in ((qwen, "transformers/models/qwen3/modeling_qwen3.py"),
                             (sdpa, "transformers/integrations/sdpa_attention.py")):
            if git_blob(Path(module.__file__).read_bytes()) != CORE.SOURCES[path]:
                raise ValueError("Use the exact original eager/SDPA implementation.")
        cls.torch, cls.qwen, cls.sdpa = torch, qwen, sdpa

    def fixture(self):
        torch = self.torch
        returns = []
        def original(*args, **kwargs):
            result = self.sdpa.sdpa_attention_forward(*args, **kwargs)
            returns.append(result)
            return result
        registry = {"sdpa": original}
        module = SimpleNamespace(ALL_ATTENTION_FUNCTIONS=registry)
        class Norm(torch.nn.Module):
            def forward(self, value):
                return value
        class Attention(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.num_key_value_groups, self.scaling, self.is_causal = 2, .5, False
                self.query = torch.arange(48, dtype=torch.float32).reshape(1,3,4,4).transpose(1,2) / 12
                self.key = torch.arange(40, dtype=torch.float32).reshape(1,5,2,4).transpose(1,2) / 20
                self.value = (torch.arange(40, dtype=torch.float32).reshape(1,5,2,4).transpose(1,2)-20) / 7
                self.mask = torch.zeros((1,1,3,5), dtype=torch.float32)
                self.mask[:,:,:,-1] = -math.inf
            def forward(self, value):
                output = module.ALL_ATTENTION_FUNCTIONS["sdpa"](
                    self, self.query, self.key, self.value, self.mask,
                    dropout=0.0, scaling=self.scaling, sliding_window=None)
                self.returned_original = output
                return output[0].reshape(1,3,16), output[1]
        before, after, target = Norm().eval(), Norm().eval(), Attention().eval()
        class Decoder(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.calls = 0
            def forward(self, **kwargs):
                self.calls += 1
                residual = torch.arange(48, dtype=torch.float32).reshape(1,3,16) / 40
                projected, _ = target(before(residual))
                after(residual + projected)
                self.original_result = (kwargs["hidden_states"] * .5 + .25, kwargs["past_key_values"])
                return self.original_result
        decoder = Decoder().eval()
        binding = {"decoder": decoder, "target": target, "before": before, "after": after,
                   "module": module, "registry": registry, "sdpa": original,
                   "eager": self.qwen.eager_attention_forward, "sources": []}
        request = {"hidden_states": torch.arange(16000, dtype=torch.float32).reshape(1,250,64) / 16000,
                   "timestep": torch.tensor([1.0]), "timestep_r": torch.tensor([1.0]),
                   "encoder_hidden_states": torch.ones((1,5,16)), "use_cache": True,
                   "past_key_values": object()}
        return binding, request, returns

    def test_real_original_sdpa_and_eager_share_masked_strided_inputs_and_preserve_euler(self):
        torch = self.torch
        binding, request, returns = self.fixture()
        probe = CORE.FirstAttention(binding, torch)
        rng = torch.random.get_rng_state()
        with self.assertRaises(CORE.FirstStepStop):
            with probe.installed(), torch.no_grad():
                result = binding["decoder"](**request)
                self.assertIs(result, binding["decoder"].original_result)
                self.assertIs(binding["target"].returned_original, returns[0])
                following = torch.tensor([.9545454382896423], dtype=torch.float32)
                dt = (request["timestep"][0].item()-following[0].item()) * torch.ones((1,1,1))
                next_request = request | {"hidden_states": request["hidden_states"]-result[0]*dt,
                                          "timestep": following, "timestep_r": following}
                binding["decoder"](**next_request)
        self.assertEqual(binding["decoder"].calls, 1)
        self.assertEqual(len(returns), 1)
        self.assertEqual(probe.report["status"], "OBSERVED_FIRST_BOUNDARY")
        self.assertTrue(probe.report["residual_sum"]["bitwise_equal"])
        self.assertTrue(probe.report["first_euler"]["comparison"]["bitwise_equal"])
        self.assertEqual(probe.report["tensors"]["mask"]["negative_infinity"], 3)
        self.assertEqual(probe.report["tensors"]["reference_eager"]["nonfinite"], 0)
        self.assertTrue(torch.equal(rng, torch.random.get_rng_state()))
        self.assertIn("relative_l2", probe.report["sdpa_vs_eager"])
        self.assertNotIn("healthy", probe.report)

    def test_real_tensor_memory_and_dtype_refusal_precede_contiguous_copy(self):
        torch = self.torch
        binding, _, _ = self.fixture()
        probe = CORE.FirstAttention(binding, torch)
        probe.attention_calls = 1
        query = torch.empty((1,4,251,4), dtype=torch.float32)
        target = binding["target"]
        with mock.patch.object(torch.Tensor, "contiguous", side_effect=AssertionError("copy must not occur")):
            with self.assertRaisesRegex(ValueError, "geometry"):
                probe.attention_inputs(target, query, target.key, target.value, None,
                                       {"dropout":0.0, "scaling":.5, "sliding_window":None})
            for value in (torch.zeros(4, dtype=torch.float16), torch.empty(4, device="meta"),
                          torch.zeros(4, requires_grad=True)):
                with self.subTest(dtype=str(value.dtype), device=str(value.device)), self.assertRaises(ValueError):
                    probe.capture("refused", value)
        self.assertEqual(probe.raw, {})

    def test_reference_input_mutation_is_detected_without_substituting_original_result(self):
        torch = self.torch
        binding, _, returns = self.fixture()
        eager = binding["eager"]
        def changed(module, query, *args, **kwargs):
            result = eager(module, query, *args, **kwargs)
            query.add_(1)
            return result
        binding["eager"] = changed
        probe = CORE.FirstAttention(binding, torch)
        target = binding["target"]
        with probe.installed(), torch.no_grad():
            probe.active, probe.owner = True, threading.get_ident()
            result = binding["module"].ALL_ATTENTION_FUNCTIONS["sdpa"](
                target, target.query, target.key, target.value, target.mask,
                dropout=0.0, scaling=.5, sliding_window=None)
            probe.active = False
        self.assertIs(result, returns[0])
        self.assertEqual(probe.report["status"], "FAIL")
        self.assertTrue(any("activation changed" in row["message"] for row in probe.report["errors"]))
        self.assertTrue(probe.report["hooks_restored"])

    def test_only_negative_infinity_mask_is_admitted_and_bad_reference_preserves_original(self):
        torch = self.torch
        for changed in (math.inf, math.nan):
            binding, _, returns = self.fixture()
            probe = CORE.FirstAttention(binding, torch)
            target = binding["target"]
            target.mask[0,0,0,0] = changed
            with probe.installed(), torch.no_grad():
                probe.active, probe.owner = True, threading.get_ident()
                result = binding["module"].ALL_ATTENTION_FUNCTIONS["sdpa"](
                    target, target.query, target.key, target.value, target.mask,
                    dropout=0.0, scaling=.5, sliding_window=None)
                probe.active = False
            self.assertIs(result, returns[0])
            self.assertEqual(probe.report["status"], "FAIL")
            self.assertTrue(any("additive mask" in row["message"] for row in probe.report["errors"]))
            self.assertNotIn("reference_eager", probe.raw)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cpu", action="store_true")
    args = parser.parse_args()
    selected, expected = (CpuContracts, 4) if args.cpu else (SourceContracts, 6)
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(selected))
    record = {"schema": 1, "scope": "TINY_REAL_CPU_ATTENTION" if args.cpu else "STDLIB_BOUNDARY_CONTRACTS",
              "expected": expected, "tests": result.testsRun,
              "failures": len(result.failures), "errors": len(result.errors), "skipped": len(result.skipped),
              "expected_failures": len(result.expectedFailures), "unexpected_successes": len(result.unexpectedSuccesses),
              "actual_model_weights": "NOT_LOADED", "music_inference": "NOT_RUN"}
    print(json.dumps(record, sort_keys=True, allow_nan=False), flush=True)
    if (not result.wasSuccessful() or result.testsRun != expected or result.skipped
            or result.expectedFailures or result.unexpectedSuccesses):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
