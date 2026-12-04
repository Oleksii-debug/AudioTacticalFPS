"""Bounded observation of one original ACE cross-attention and Euler boundary.

This module is diagnostic tooling, not a model implementation. It returns every
original attention/decoder result unchanged. The second decoder attempt raises a
distinct stop BEFORE the original second forward; no VAE/audio is permitted.
"""
from __future__ import annotations

from array import array
from contextlib import contextmanager
import ctypes
from hashlib import sha1, sha256
import math
import os
from pathlib import Path
import stat
import struct
import sys
import threading
import types

UPSTREAM = "ca1e85fe9430179831e6bc6be790c332190a3866"
MODEL_PATH = "acestep/models/turbo/modeling_acestep_v15_turbo.py"
SOURCES = {
    MODEL_PATH: "013217ac1978b8a44c160df682997dc15f78238c",
    "transformers/models/qwen3/modeling_qwen3.py": "81b16c4ee6b6eb30acc531bf8cddd31d07065ac1",
    "transformers/integrations/sdpa_attention.py": "e2eb69b2db8feb2cc19fba8a7daa50a520c25b70",
}
MAX_TENSOR_BYTES = 4 * 1024**2
MAX_RETAINED_BYTES = 24 * 1024**2
MAX_REFERENCE_BYTES = 32 * 1024**2
MAX_TOTAL_NEW_BUFFER_BYTES = 2*MAX_RETAINED_BYTES + MAX_REFERENCE_BYTES + 3*MAX_TENSOR_BYTES
MAX_RECORDS = 20
_MISSING = object()


def require(value, message):
    if not value:
        raise ValueError(message)


def blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_nlink, getattr(info, "st_file_attributes", 0))


def checked_directory(path):
    path = Path(path)
    require(path.is_absolute(), "Use an absolute owned source directory.")
    for item in (path, *path.parents):
        info = item.lstat()
        require(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "A source directory is not ordinary.")
    return path


def read_source(path):
    path = Path(path)
    checked_directory(path.parent)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and not getattr(before, "st_file_attributes", 0) & 0x400
            and 0 < before.st_size <= 262144, "Source must be a bounded ordinary single-link file.")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb", buffering=0) as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "Source open identity changed.")
        raw = stream.read(before.st_size + 1)
        require(len(raw) == before.st_size and stamp(os.fstat(stream.fileno())) == stamp(before)
                and stamp(path.lstat()) == stamp(before), "Source bytes or identity changed.")
    return raw


def code_objects(code):
    yield code
    for value in code.co_consts:
        if isinstance(value, types.CodeType):
            yield from code_objects(value)


def bound_function(function, raw, path, qualname):
    function = getattr(function, "__func__", function)
    require(type(function) is types.FunctionType and function.__code__.co_filename == str(path),
            "The actual callable has a different origin.")
    root = compile(raw, str(path), "exec", dont_inherit=True, optimize=sys.flags.optimize)
    selected = [item for item in code_objects(root) if item.co_qualname == qualname]
    require(len(selected) == 1 and function.__code__ == selected[0],
            "The actual callable differs from the exact original source.")
    return function


def original_binding(model, package, stage):
    """Bind actual installed/dynamic code before any observation hook is installed."""
    package, stage = checked_directory(package), checked_directory(stage)
    raw = {name: read_source(package / name) for name in SOURCES}
    require(all(blob(raw[name]) == expected for name, expected in SOURCES.items()),
            "An independently pinned original attention source differs.")
    module = sys.modules.get(type(model).__module__)
    require(type(module) is types.ModuleType and type(model).__name__ == "AceStepConditionGenerationModel",
            "Use the actual loaded original turbo model.")
    actual_path = Path(type(model).forward.__code__.co_filename)
    if actual_path != package / MODEL_PATH:
        require(actual_path.is_relative_to(stage / "hf-cache/modules")
                and actual_path.name == Path(MODEL_PATH).name,
                "The dynamic original model is outside its owned cache.")
    actual_raw = read_source(actual_path)
    require(actual_raw == raw[MODEL_PATH], "The loaded dynamic model source is not original.")
    decoder = vars(model)["_modules"].get("decoder")
    layers = vars(decoder)["_modules"].get("layers")
    first = vars(layers)["_modules"].get("0")
    target = vars(first)["_modules"].get("cross_attn")
    before = vars(first)["_modules"].get("cross_attn_norm")
    after = vars(first)["_modules"].get("mlp_norm")
    require(len({id(x) for x in (model, decoder, first, target, before, after)}) == 6,
            "The exact first decoder boundary contains an alias.")
    for item, expected in ((decoder, "AceStepDiTModel.forward"), (first, "AceStepDiTLayer.forward"),
                           (target, "AceStepAttention.forward")):
        bound_function(item.forward, actual_raw, actual_path, expected)
        require("forward" not in vars(item), "Do not replace an existing instance forward.")
    qwen_path = package / "transformers/models/qwen3/modeling_qwen3.py"
    for item in (before, after):
        bound_function(item.forward, raw["transformers/models/qwen3/modeling_qwen3.py"],
                       qwen_path, "Qwen3RMSNorm.forward")
        require("forward" not in vars(item), "Do not replace a norm forward override.")
    registry = vars(module).get("ALL_ATTENTION_FUNCTIONS")
    eager = vars(module).get("eager_attention_forward")
    sdpa = registry["sdpa"]
    bound_function(eager, raw["transformers/models/qwen3/modeling_qwen3.py"],
                   qwen_path, "eager_attention_forward")
    bound_function(sdpa, raw["transformers/integrations/sdpa_attention.py"],
                   package / "transformers/integrations/sdpa_attention.py", "sdpa_attention_forward")
    require(target.layer_idx == 0 and target.is_cross_attention is True
            and target.is_causal is False and target.training is False
            and target.config._attn_implementation == "sdpa",
            "Observe only the original first evaluation-mode SDPA cross-attention.")
    require(target.head_dim == 128 and target.config.num_attention_heads == 16
            and target.config.num_key_value_heads == 8 and target.num_key_value_groups == 2
            and target.scaling == 128**-0.5,
            "The admitted original turbo attention geometry changed.")
    return {"model": model, "decoder": decoder, "target": target, "before": before, "after": after,
            "module": module, "registry": registry, "sdpa": sdpa, "eager": eager,
            "sources": [(package / name, data) for name, data in raw.items()] + [(actual_path, actual_raw)]}


def f32_values(raw):
    require(sys.byteorder == "little" and len(raw) % 4 == 0, "Require complete little-endian FLOAT32.")
    result = array("f")
    result.frombytes(raw)
    require(result.itemsize == 4, "Require IEEE FLOAT32 array storage.")
    return result


def statistics(raw):
    values = f32_values(raw)
    finite_count = sum(math.isfinite(x) for x in values)
    row = {"elements": len(values), "finite": finite_count, "nonfinite": len(values) - finite_count,
           "nan": sum(math.isnan(x) for x in values),
           "positive_infinity": sum(x == math.inf for x in values),
           "negative_infinity": sum(x == -math.inf for x in values),
           "sha256": sha256(raw).hexdigest(), "bytes": len(raw)}
    if finite_count:
        mean = math.fsum(x for x in values if math.isfinite(x)) / finite_count
        row.update(mean=mean, rms=math.sqrt(math.fsum(x*x for x in values if math.isfinite(x)) / finite_count),
                   global_ac_rms=math.sqrt(math.fsum((x-mean)**2 for x in values if math.isfinite(x)) / finite_count),
                   peak=max(abs(x) for x in values if math.isfinite(x)),
                   nonzero=sum(math.isfinite(x) and x != 0 for x in values))
    return row


def difference(left, right):
    a, b = f32_values(left), f32_values(right)
    require(len(a) == len(b) and a, "Comparison geometry differs.")
    require(all(math.isfinite(x) for x in a) and all(math.isfinite(x) for x in b),
            "Do not compare nonfinite attention values.")
    squares = math.fsum((x-y)**2 for x, y in zip(a, b))
    reference = math.fsum(y*y for y in b)
    return {"bitwise_equal": left == right, "max_absolute": max(abs(x-y) for x, y in zip(a, b)),
            "rmse": math.sqrt(squares / len(a)),
            "relative_l2": math.sqrt(squares / reference) if reference else None,
            "reference_l2_zero": reference == 0,
            "scope": "NUMERIC_DIFFERENCE_ONLY_NO_HEALTH_OR_QUALITY_THRESHOLD"}


def cast_f32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def rounded_binary(left, right, operation):
    a, b = f32_values(left), f32_values(right)
    require(len(a) == len(b), "Residual geometry differs.")
    result = array("f", (operation(x, y) for x, y in zip(a, b)))
    return result.tobytes()


def reference_budget(query_shape, key_shape, value_shape, mask_shape, groups):
    """Bound all known eager materializations BEFORE calling either reader copy or reference."""
    require(len(query_shape) == len(key_shape) == len(value_shape) == 4
            and key_shape == value_shape, "Q/K/V geometry differs.")
    batch, heads, length, width = query_shape
    kb, kh, keys, kw = key_shape
    require(batch == kb == 1 and 0 < heads <= 16 and 0 < kh <= 16
            and 0 < length <= 250 and 0 < keys <= 256 and 0 < width <= 128
            and width == kw and type(groups) is int and 0 < groups <= 16 and heads == kh * groups,
            "The fixed diagnostic geometry is exceeded.")
    require(mask_shape is None or (len(mask_shape) == 4 and mask_shape[0] == 1
            and mask_shape[1] in (1, heads) and mask_shape[2] in (1, length)
            and mask_shape[3] == keys), "Only the actual bounded additive cross mask is admitted.")
    logits = batch * heads * length * keys * 4
    q_bytes = math.prod(query_shape) * 4
    kv_bytes = math.prod(key_shape) * 4
    mask_bytes = 0 if mask_shape is None else math.prod(mask_shape) * 4
    # Raw snapshots, repeat_kv K/V, QK + masked QK + softmax, output/transposed
    # copies, and rereads are conservatively counted even when views alias.
    total = 4 * (q_bytes + 2*kv_bytes + mask_bytes) + 2*kv_bytes*groups + 4*logits + 4*q_bytes
    require(total <= MAX_REFERENCE_BYTES, "Reference allocation budget would be exceeded.")
    return total


class FirstStepStop(RuntimeError):
    """Intentional diagnostic boundary, never a successful music result."""


class RegistryProxy:
    def __init__(self, original, selected):
        self.original, self.selected = original, selected

    def __getitem__(self, name):
        return self.selected if name == "sdpa" else self.original[name]


class FirstAttention:
    """Scope hooks to one verified model and preserve original return/exception semantics."""
    def __init__(self, binding, torch):
        self.binding, self.torch = binding, torch
        self.raw, self.objects = {}, {}
        self.active = False
        self.owner = None
        self.decoder_calls = 0
        self.attention_calls = 0
        self.report = {
            "schema": "resonance-acestep-first-cross-attention/1", "status": "FAIL",
            "scope": "FIRST_DECODER_ONLY_STOP_BEFORE_SECOND_NO_VAE_NO_WAV",
            "quality": "NOT_ATTESTED", "source_pins": dict(SOURCES),
            "tensors": {}, "errors": [], "original_attention_result_returned": False,
            "original_decoder_result_returned": False, "second_decoder_forward_executed": False,
            "learned_or_derived_state_modified": False,
            "maximum_tensor_bytes": MAX_TENSOR_BYTES, "maximum_retained_bytes": MAX_RETAINED_BYTES,
            "maximum_reference_bytes": MAX_REFERENCE_BYTES,
            "maximum_total_new_buffer_bytes": MAX_TOTAL_NEW_BUFFER_BYTES,
        }

    def error(self, phase, error):
        if len(self.report["errors"]) < 32:
            self.report["errors"].append({"phase": phase, "type": type(error).__name__, "message": str(error)[:1024]})
        else:
            self.report["additional_observer_errors_omitted"] = True

    def observe(self, phase, function, *args):
        try:
            return True, function(*args)
        except Exception as error:
            self.error(phase, error)
            return False, None

    def metadata(self, value):
        torch = self.torch
        require(type(value) in (torch.Tensor, torch.nn.Parameter), "Use an original ordinary Tensor.")
        shape = tuple(value.shape)
        require(value.device.type == "cpu" and value.dtype is torch.float32 and not value.is_meta
                and value.layout is torch.strided and not value.requires_grad
                and 0 < len(shape) <= 4 and all(type(x) is int and x > 0 for x in shape)
                and 0 < math.prod(shape)*4 <= MAX_TENSOR_BYTES,
                "Observe only bounded, non-meta, nongradient CPU FLOAT32 activations.")
        return (shape, tuple(value.stride()), value.storage_offset(), value.data_ptr())

    def read(self, value):
        before = self.metadata(value)
        with self.torch.no_grad():
            contiguous = value.contiguous()
            raw = ctypes.string_at(contiguous.data_ptr(), math.prod(before[0])*4)
        require(self.metadata(value) == before, "A tensor storage/geometry changed during observation.")
        return raw, before

    def capture(self, name, value):
        require(name not in self.raw and len(self.raw) < MAX_RECORDS, "Duplicate activation record.")
        shape = self.metadata(value)[0]
        length = math.prod(shape)*4
        require(sum(len(x) for x in self.raw.values()) + length <= MAX_RETAINED_BYTES,
                "Retained activation bytes would exceed the bound.")
        raw, identity = self.read(value)
        self.raw[name] = raw
        self.objects[name] = (value, identity)
        row = statistics(raw)
        row.update(shape=list(shape), dtype="FLOAT32", device="cpu")
        self.report["tensors"][name] = row
        if name == "mask":
            require(row["nan"] == row["positive_infinity"] == 0,
                    "The additive mask contains NaN or positive infinity.")
            row["negative_infinity_scope"] = "ORIGINAL_ADDITIVE_MASK_EXCLUSION_ONLY"
        else:
            require(row["nonfinite"] == 0, "The original activation is nonfinite: " + name)
        return raw

    def recheck(self, names):
        for name in names:
            value, before = self.objects[name]
            raw, after = self.read(value)
            require(before == after and raw == self.raw[name], "An observed original activation changed: " + name)

    def attention(self, module, query, key, value, mask, **kwargs):
        original = self.binding["sdpa"]
        if module is not self.binding["target"] or not self.active:
            return original(module, query, key, value, mask, **kwargs)
        require(threading.get_ident() == self.owner, "Cross-attention moved to another thread.")
        self.attention_calls += 1
        ready, _ = self.observe("attention_inputs", self.attention_inputs, module, query, key, value, mask, kwargs)
        result = original(module, query, key, value, mask, **kwargs)
        if ready:
            self.observe("same_input_eager_reference", self.reference, module, query, key, value, mask, kwargs, result)
        self.report["original_attention_result_returned"] = True
        return result

    def attention_inputs(self, module, query, key, value, mask, kwargs):
        require(self.attention_calls == 1 and module.training is False and module.is_causal is False,
                "Require exactly one original first-layer cross-attention.")
        require(kwargs.get("dropout") == 0.0 and kwargs.get("scaling") == module.scaling
                and kwargs.get("sliding_window") is None and not kwargs.get("output_attentions", False)
                and kwargs.get("head_mask") is None and kwargs.get("is_causal") in (None, False),
                "The original cross-attention mode changed.")
        shapes = [self.metadata(x)[0] for x in (query, key, value)]
        mask_shape = None if mask is None else self.metadata(mask)[0]
        self.report["reference_allocation_bound"] = reference_budget(*shapes, mask_shape, module.num_key_value_groups)
        self.report["attention_controls"] = {
            "dropout": kwargs["dropout"], "scaling": kwargs["scaling"], "training": module.training,
            "is_causal": module.is_causal, "num_key_value_groups": module.num_key_value_groups,
            "mask_present": mask is not None, "query_shape": list(shapes[0]),
            "key_shape": list(shapes[1]), "value_shape": list(shapes[2]),
        }
        for name, tensor in (("query", query), ("key", key), ("value", value)):
            self.capture(name, tensor)
        if mask is not None:
            self.capture("mask", mask)

    def reference(self, module, query, key, value, mask, kwargs, result):
        require(type(result) is tuple and len(result) == 2 and result[1] is None,
                "The original SDPA return contract changed.")
        self.capture("original_sdpa", result[0])
        rng_before = self.torch.random.get_rng_state()
        try:
            with self.torch.no_grad():
                comparison = self.binding["eager"](module, query, key, value, mask, **kwargs)
            require(type(comparison) is tuple and len(comparison) == 2, "Original eager result differs.")
            self.capture("reference_eager", comparison[0])
            self.capture("reference_weights", comparison[1])
            self.report["sdpa_vs_eager"] = difference(self.raw["original_sdpa"], self.raw["reference_eager"])
        finally:
            require(self.torch.equal(rng_before, self.torch.random.get_rng_state()),
                    "The diagnostic eager call changed CPU RNG state.")
            self.recheck([x for x in ("query", "key", "value", "mask", "original_sdpa") if x in self.raw])

    def decoder(self, original, *args, **kwargs):
        require(not args, "Use the unchanged original keyword decoder call.")
        self.decoder_calls += 1
        if self.decoder_calls == 2:
            require(threading.get_ident() == self.owner, "The next decoder attempt moved threads.")
            self.observe("first_euler_boundary", self.euler, kwargs)
            self.report["stopped_before_second_decoder"] = True
            raise FirstStepStop("ACE_FIRST_DECODER_OBSERVED_STOP_BEFORE_SECOND")
        require(self.decoder_calls == 1, "No additional decoder call is admitted.")
        self.owner = threading.get_ident()
        self.observe("first_decoder_inputs", self.decoder_inputs, kwargs)
        self.active = True
        try:
            result = original(*args, **kwargs)
        finally:
            self.active = False
        self.observe("first_decoder_result", self.decoder_result, result)
        self.report["original_decoder_result_returned"] = True
        return result

    def decoder_inputs(self, kwargs):
        for name, key in (("initial_latent", "hidden_states"), ("initial_timestep", "timestep"),
                          ("initial_timestep_r", "timestep_r"), ("encoder_input", "encoder_hidden_states")):
            self.capture(name, kwargs[key])
        require(self.report["tensors"]["initial_latent"]["shape"] == [1, 250, 64]
                and self.report["tensors"]["initial_timestep"]["shape"] == [1]
                and self.raw["initial_timestep"] == self.raw["initial_timestep_r"],
                "The original fixed first decoder geometry changed.")
        self.report["decoder_controls"] = {"use_cache": kwargs.get("use_cache"),
                                           "cache_present": kwargs.get("past_key_values") is not None}

    def decoder_result(self, result):
        require(type(result) is tuple and len(result) == 2, "The original decoder return shape changed.")
        self.capture("velocity", result[0])
        require(self.report["tensors"]["velocity"]["shape"] == [1, 250, 64],
                "The original first velocity geometry changed.")
        expected = rounded_binary(self.raw["residual_before"], self.raw["cross_projection"], lambda x, y: x+y)
        self.report["residual_sum"] = difference(self.raw["residual_after"], expected)
        self.recheck(("initial_latent", "initial_timestep", "initial_timestep_r", "encoder_input"))

    def euler(self, kwargs):
        self.capture("next_latent", kwargs["hidden_states"])
        self.capture("next_timestep", kwargs["timestep"])
        require(self.report["tensors"]["next_latent"]["shape"] == [1, 250, 64]
                and self.report["tensors"]["next_timestep"]["shape"] == [1], "Next decoder geometry changed.")
        current = f32_values(self.raw["initial_timestep"])[0]
        following = f32_values(self.raw["next_timestep"])[0]
        dt = cast_f32(current - following)
        x, v = f32_values(self.raw["initial_latent"]), f32_values(self.raw["velocity"])
        expected = array("f", (cast_f32(a - cast_f32(b*dt)) for a, b in zip(x, v))).tobytes()
        self.report["first_euler"] = {"current_timestep": current, "next_timestep": following, "dt_float32": dt,
                                     "comparison": difference(self.raw["next_latent"], expected),
                                     "scope": "READ_ONLY_ORIGINAL_EULER_ARITHMETIC_REFERENCE"}
        self.recheck(("velocity",))

    @contextmanager
    def installed(self):
        binding, saved = self.binding, []
        registry_before = vars(binding["module"])["ALL_ATTENTION_FUNCTIONS"]
        require(registry_before is binding["registry"], "The original attention registry changed.")
        primary = None
        proxy = RegistryProxy(registry_before, self.attention)

        def patch(instance, function):
            previous = vars(instance).get("forward", _MISSING)
            saved.append((instance, previous, function))
            vars(instance)["forward"] = function

        def norm_forward(instance, name):
            original = instance.forward
            def call(*args, **kwargs):
                if self.active:
                    require(threading.get_ident() == self.owner, "The original residual moved threads.")
                    self.observe(name, self.capture, name, args[0] if args else kwargs["hidden_states"])
                return original(*args, **kwargs)
            return call

        target = binding["target"]
        original_cross = target.forward
        def cross(*args, **kwargs):
            result = original_cross(*args, **kwargs)
            if self.active:
                self.observe("cross_projection", self.capture, "cross_projection", result[0])
            return result

        original_decoder = binding["decoder"].forward
        def decoder(*args, **kwargs):
            return self.decoder(original_decoder, *args, **kwargs)

        try:
            patch(binding["decoder"], decoder)
            patch(target, cross)
            patch(binding["before"], norm_forward(binding["before"], "residual_before"))
            patch(binding["after"], norm_forward(binding["after"], "residual_after"))
            vars(binding["module"])["ALL_ATTENTION_FUNCTIONS"] = proxy
            yield self
        except BaseException as error:
            primary = error
            if not isinstance(error, FirstStepStop):
                self.report["original_error"] = {"type": type(error).__name__, "message": str(error)[:2048]}
            raise
        finally:
            failures = []
            if vars(binding["module"]).get("ALL_ATTENTION_FUNCTIONS") is not proxy:
                failures.append("attention registry replaced while observed")
            else:
                vars(binding["module"])["ALL_ATTENTION_FUNCTIONS"] = registry_before
            for instance, previous, own in reversed(saved):
                if vars(instance).get("forward", _MISSING) is not own:
                    failures.append("an owned forward wrapper was replaced")
                elif previous is _MISSING:
                    del vars(instance)["forward"]
                else:
                    vars(instance)["forward"] = previous
            for path, raw in binding.get("sources", ()):
                try:
                    require(read_source(path) == raw, "An original source changed.")
                except Exception as error:
                    failures.append(type(error).__name__ + ": " + str(error)[:256])
            self.report["hooks_restored"] = not failures
            for message in failures:
                self.error("restoration", ValueError(message))
            complete = (not self.report["errors"] and "original_error" not in self.report
                        and self.report.get("stopped_before_second_decoder")
                        and self.decoder_calls == 2 and self.attention_calls == 1
                        and self.report["original_attention_result_returned"]
                        and self.report["original_decoder_result_returned"]
                        and "sdpa_vs_eager" in self.report and "first_euler" in self.report
                        and "residual_sum" in self.report and not failures)
            self.report["status"] = "OBSERVED_FIRST_BOUNDARY" if complete else "FAIL"
            self.report["decoder_forward_calls"] = min(self.decoder_calls, 1)
            if failures and primary is None:
                raise ValueError("Original observation hooks/source were not restored.")
