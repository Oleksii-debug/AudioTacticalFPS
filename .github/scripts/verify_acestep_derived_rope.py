"""Read-only audit of the six original ACE nonpersistent RoPE instances.

No model is loaded, forwarded, moved, repaired or reinitialized here. The native
caller supplies the original initialized models, pinned source environment and
the already-reviewed loaded-value core. Only tiny fresh reference RoPE modules
are constructed. These references have no learned parameters.

The independent formula follows Transformers v4.57.6 modeling_rope_utils.py.
AceStep defaults and the five 2B constructor paths are fixed by
ACE-Music/ACE-Step-1.5@ca1e85fe9430179831e6bc6be790c332190a3866.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import struct
from types import SimpleNamespace

CONFIGS = {
    "dit": {
        "path": "checkpoints/acestep-v15-turbo/config.json",
        "bytes": 1968,
        "sha256": "74745ff704ea49164c3d2d1c99fc0670f3fc635a869f0aec2d1311e6a52d400a",
        "git_blob": "6a0b5c09a654614302947fd1d7041f7ed0764d8c",
    },
    "text": {
        "path": "checkpoints/Qwen3-Embedding-0.6B/config.json",
        "bytes": 1359,
        "sha256": "bb23c1607cfe059a58d8f0196cf1cebb52082b1056b8e358a579da80a5759420",
        "git_blob": "21bd712c76114dc22587c6eeb84ab64186c9d245",
    },
}
PATHS = {
    "dit": (
        "decoder.rotary_emb",
        "detokenizer.rotary_emb",
        "encoder.lyric_encoder.rotary_emb",
        "encoder.timbre_encoder.rotary_emb",
        "tokenizer.attention_pooler.rotary_emb",
    ),
    "text": ("rotary_emb",),
}
DEFAULTS = {
    "dit": dict(hidden_size=2048, num_attention_heads=16, head_dim=128,
                rope_theta=1000000, max_position_embeddings=32768),
    "text": dict(hidden_size=4096, num_attention_heads=32, head_dim=128,
                 rope_theta=10000.0, max_position_embeddings=32768),
}
ROPE_CLASS = "transformers.models.qwen3.modeling_qwen3.Qwen3RotaryEmbedding"
MAX_CONFIG = 8192
MAX_DIM = 512
MAX_MODULES = 10000
MAX_DEPTH = 32
# A separate double-precision pow reference is rounded once to float32. The
# original constructor rounds its exponent, power and reciprocal in float32.
# The analytic check allows four positive-float ULPs; loaded-vs-fresh bits must
# nevertheless match EXACTLY, so this allowance never hides a loaded mismatch.
MAX_ANALYTIC_ULPS = 4


class DerivedStateMismatch(ValueError):
    def __init__(self, report):
        super().__init__("Original nonpersistent RoPE state differs; no model forward is authorized.")
        self.report = report


def require(value, message):
    if not value:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate original configuration key.")
        result[key] = value
    return result


def parse_config(raw):
    require(type(raw) is bytes and 2 <= len(raw) <= MAX_CONFIG,
            "The inert configuration exceeds its byte bound.")
    value = json.loads(raw, object_pairs_hook=unique_object,
                       parse_constant=lambda value: (_ for _ in ()).throw(
                           ValueError("Nonfinite original configuration constant.")))
    require(type(value) is dict, "The original configuration must be an object.")
    return value


@contextmanager
def held_config(path, expected, core):
    """Hash the same unbuffered descriptor before AND after the whole audit."""
    require(type(expected["bytes"]) is int and 2 <= expected["bytes"] <= MAX_CONFIG,
            "An independently bounded original config is required.")
    path = core.checked_file_path(path)
    initial = core.file_stamp(core.ordinary(path, expected["bytes"]))
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0)
                 | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb", buffering=0) as stream:
        core.full_file_hash(stream, path, expected, initial)
        stream.seek(0)
        raw = stream.read(expected["bytes"] + 1)
        require(len(raw) == expected["bytes"], "The held original config length changed.")
        if "git_blob" in expected:
            actual = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii")
                                  + b"\0" + raw).hexdigest()
            require(actual == expected["git_blob"], "The original config Git identity changed.")
        document = parse_config(raw)
        primary = None
        try:
            yield document
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                core.full_file_hash(stream, path, expected, initial)
            except Exception as verification:
                if primary is None:
                    raise
                primary.add_note("Final original-config proof also failed: " + str(verification))


def profile(role, document):
    """Independent fixed constructor defaults, from held JSON, not model state."""
    require(role in DEFAULTS and type(document) is dict, "Unknown original model profile.")
    result = {key: document.get(key, value) for key, value in DEFAULTS[role].items()}
    for key in ("hidden_size", "num_attention_heads", "max_position_embeddings"):
        require(type(result[key]) is int and 0 < result[key] <= 2**24,
                "Invalid original RoPE integer: " + key)
    head = result["head_dim"]
    require(head is None or type(head) is int and 2 <= head <= MAX_DIM,
            "Invalid original RoPE head dimension.")
    if head is None:
        require(result["hidden_size"] % result["num_attention_heads"] == 0,
                "The independent head width is not integral.")
        head = result["hidden_size"] // result["num_attention_heads"]
    require(type(head) is int and 2 <= head <= MAX_DIM and head % 2 == 0,
            "The independent RoPE dimension is not bounded and even.")
    theta = result["rope_theta"]
    require(type(theta) in (float, int) and math.isfinite(theta) and 1 < theta <= 1e9,
            "Invalid original RoPE theta.")
    partial = document.get("partial_rotary_factor", 1.0)
    require(type(partial) in (float, int) and partial == 1.0,
            "This original audit does not admit a different partial RoPE profile.")
    scaling = document.get("rope_scaling")
    require(scaling is None or type(scaling) is dict and (
        scaling == {"rope_type": "default"} or scaling == {"type": "default"}),
        "This original audit admits only the source's default RoPE.")
    if role == "dit":
        encoder_width = document.get("encoder_hidden_size") or result["hidden_size"]
        require(type(encoder_width) is int and encoder_width == result["hidden_size"],
                "The independently pinned 2B shared encoder profile is required.")
    result.update(rope_theta=float(theta), partial_rotary_factor=1.0,
                  rope_scaling=None, resolved_head_dim=head)
    return result


def analytic_values(spec):
    dim = spec["resolved_head_dim"]
    theta = spec["rope_theta"]
    # Independent scalar libm path; no torch operation or original rope_init_fn.
    result = [struct.unpack("<f", struct.pack("<f", math.pow(theta, -index / dim)))[0]
              for index in range(0, dim, 2)]
    require(result[0] == 1.0 and all(math.isfinite(x) and x > 0 for x in result)
            and all(left > right for left, right in zip(result, result[1:])),
            "The independent analytic RoPE values are not positive and decreasing.")
    return result


def describe(raw):
    require(type(raw) is bytes and len(raw) % 4 == 0 and len(raw) <= 2 * MAX_DIM,
            "The tiny derived-state byte observation exceeds its bound.")
    values = list(struct.unpack("<" + "f" * (len(raw) // 4), raw))
    return {"sha256": hashlib.sha256(raw).hexdigest(),
            "float32_le_hex": raw.hex(),
            "finite": all(math.isfinite(value) for value in values),
            "values": [value if math.isfinite(value) else repr(value) for value in values]}


def positive_ulp_distances(actual, expected):
    require(len(actual) == len(expected), "Different analytic vector lengths.")
    result = []
    for left, right in zip(actual, expected):
        require(math.isfinite(left) and left > 0 and math.isfinite(right) and right > 0,
                "RoPE frequencies must be finite and positive.")
        a = struct.unpack("<I", struct.pack("<f", left))[0]
        b = struct.unpack("<I", struct.pack("<f", right))[0]
        result.append(abs(a - b))
    return result


def registered_ropes(model, rope_class):
    """Direct registry walk: no named_modules/state_dict or user state hooks."""
    result, visits = {}, 0
    def visit(module, path, ancestors):
        nonlocal visits
        visits += 1
        require(visits <= MAX_MODULES and len(ancestors) <= MAX_DEPTH
                and id(module) not in ancestors, "The original module graph is cyclic or exceeds its bound.")
        data = vars(module)
        children = data.get("_modules")
        require(type(children) is dict, "The original module registry is not ordinary.")
        if "RotaryEmbedding" in type(module).__name__:
            require(type(module) is rope_class, "An unexplained rotary module class was loaded.")
        if type(module) is rope_class:
            require(path not in result, "A rotary module path is duplicated.")
            result[path] = module
        for name, child in sorted(children.items()):
            require(type(name) is str and name and "." not in name,
                    "Invalid original module path component.")
            if child is not None:
                visit(child, name if not path else path + "." + name, ancestors + (id(module),))
    visit(model, "", ())
    return result


def module_state(module, expected, rope_class):
    require(type(module) is rope_class, "Use the exact original rotary class.")
    data = vars(module)
    require(data.get("training") is False and type(data.get("_buffers")) is dict
            and set(data["_buffers"]) == {"inv_freq"}
            and data.get("_non_persistent_buffers_set") == {"inv_freq"},
            "The actual RoPE must remain eval with its sole nonpersistent inv_freq.")
    config = data.get("config")
    require(config is not None, "The actual RoPE configuration is missing.")
    raw = vars(config)
    mandatory = {"hidden_size", "num_attention_heads", "head_dim", "rope_theta",
                 "max_position_embeddings", "rope_scaling"}
    require(mandatory <= set(raw), "Actual RoPE constructor fields are missing.")
    actual = profile("text", {key: raw[key] for key in mandatory}
                     | {"partial_rotary_factor": raw.get("partial_rotary_factor", 1.0)})
    require(actual == expected, "Actual RoPE constructor fields differ from held original JSON.")
    require(data.get("rope_type") == "default"
            and type(data.get("attention_scaling")) in (int, float)
            and data["attention_scaling"] == 1.0
            and type(data.get("max_seq_len_cached")) is int
            and data["max_seq_len_cached"] == expected["max_position_embeddings"]
            and type(data.get("original_max_seq_len")) is int
            and data["original_max_seq_len"] == expected["max_position_embeddings"],
            "Actual RoPE type, scale or cache initialization differs.")
    return (id(config), tuple(sorted((key, repr(raw.get(key))) for key in
             ("hidden_size", "num_attention_heads", "head_dim", "rope_theta",
              "max_position_embeddings", "partial_rotary_factor", "rope_scaling"))),
            id(data.get("rope_init_fn")), data["training"], data["rope_type"],
            data["attention_scaling"], data["max_seq_len_cached"], data["original_max_seq_len"],
            id(data["_buffers"]["inv_freq"]), id(data.get("original_inv_freq")))


def audit_models(models, specs, core, torch, rope_class):
    """Small real-tensor core; production authority is audit_original_models()."""
    report = {"schema": 1, "status": "OBSERVING", "scope": "SIX_NONPERSISTENT_ROPE_MODULES_ONLY",
              "model_forwards": 0, "repairs": 0, "learned_weights": "PREVIOUS_SEPARATE_AUDIT",
              "quality": "NOT_ATTESTED", "analytic_max_ulps": MAX_ANALYTIC_ULPS, "modules": []}
    try:
        return _audit_models(models, specs, core, torch, rope_class, report)
    except DerivedStateMismatch:
        raise
    except Exception as error:
        report["status"] = "REFUSED"
        report["error"] = type(error).__name__ + ": " + str(error)
        raise DerivedStateMismatch(report) from error


def _audit_models(models, specs, core, torch, rope_class, report):
    require(set(models) == set(specs) == set(PATHS), "Both original model roles are required.")
    require(not torch.is_inference_mode_enabled(),
            "Observe postload state before entering an inference-mode context.")
    retained, graph = [], {}
    for role in ("dit", "text"):
        current = registered_ropes(models[role], rope_class)
        require(set(current) == set(PATHS[role]), "The original rotary module path set differs.")
        graph[role] = current
    require(len({id(module) for current in graph.values() for module in current.values()}) == 6,
            "The six original rotary module paths must hold six distinct module identities.")
    for role in ("dit", "text"):
        current = graph[role]
        report["current"] = {"role": role, "path": "FRESH_REFERENCE", "buffer": "inv_freq"}
        spec = specs[role]
        expected_values = analytic_values(spec)
        constructor = {key: value for key, value in spec.items() if key != "resolved_head_dim"}
        reference = rope_class(SimpleNamespace(**constructor), device=torch.device("cpu"))
        reference.eval()
        fresh = core.TorchView.create(reference.inv_freq, torch)
        fresh_raw = fresh.read(0, spec["resolved_head_dim"] * 2)
        fresh_row = describe(fresh_raw)
        analytic_ulps = positive_ulp_distances(fresh_row["values"], expected_values)
        require(max(analytic_ulps, default=0) <= MAX_ANALYTIC_ULPS,
                "The fresh source constructor contradicts the independent analytic frequencies.")
        for path in PATHS[role]:
            module = current[path]
            report["current"] = {"role": role, "path": path, "buffer": None}
            row = {"role": role, "path": path, "profile": spec,
                   "analytic_values": expected_values, "fresh": fresh_row,
                   "fresh_analytic_ulps": analytic_ulps}
            report["modules"].append(row)
            initial = module_state(module, spec, rope_class)
            data = vars(module)
            require(data.get("rope_init_fn") is vars(reference)["rope_init_fn"],
                    "The actual rotary initializer differs from the pinned fresh source.")
            views = []
            for name, value in (("inv_freq", data["_buffers"]["inv_freq"]),
                                ("original_inv_freq", data.get("original_inv_freq"))):
                report["current"]["buffer"] = name
                metadata = {"class": type(value).__module__ + "." + type(value).__name__}
                if type(value) in (torch.Tensor, torch.nn.Parameter):
                    metadata.update(dtype=str(value.dtype), device=str(value.device),
                                    shape=list(value.shape), is_meta=bool(value.is_meta))
                row[name] = {"tensor": metadata}
                view = core.TorchView.create(value, torch)
                require(view.shape == (spec["resolved_head_dim"] // 2,)
                        and view.value.requires_grad is False,
                        "The actual nonpersistent vector geometry or gradient flag differs.")
                before = view.stamp()
                raw = view.read(0, spec["resolved_head_dim"] * 2)
                row[name].update(describe(raw))
                row[name]["exact_fresh_bits"] = raw == fresh_raw
                # Zero, negative and nonfinite states are useful failed evidence.
                if row[name]["finite"] and all(x > 0 for x in row[name]["values"]):
                    row[name]["analytic_ulps"] = positive_ulp_distances(row[name]["values"], expected_values)
                else:
                    row[name]["analytic_ulps"] = None
                views.append((name, view, before, raw))
            row["same_tensor_object"] = views[0][1].value is views[1][1].value
            row["same_storage"] = views[0][1].storage.data_ptr() == views[1][1].storage.data_ptr()
            row["exact"] = all(row[name]["exact_fresh_bits"] for name in ("inv_freq", "original_inv_freq"))
            retained.append((role, path, module, spec, initial, views))
    for role, path, module, spec, initial, views in retained:
        report["current"] = {"role": role, "path": path, "buffer": None, "phase": "SECOND_READ"}
        require(module_state(module, spec, rope_class) == initial,
                "The retained original RoPE registry or configuration changed.")
        for name, view, before, raw in views:
            report["current"]["buffer"] = name
            require(view.stamp() == before and view.read(0, len(raw)) == raw and view.stamp() == before,
                    "The retained actual derived-state bytes or storage changed.")
    for role in ("dit", "text"):
        require(registered_ropes(models[role], rope_class) == graph[role],
                "The retained original model module graph changed.")
    report["current"] = None
    report["status"] = "EXACT_DERIVED_ROPE" if all(row["exact"] for row in report["modules"]) else "MISMATCH"
    if report["status"] != "EXACT_DERIVED_ROPE":
        raise DerivedStateMismatch(report)
    return report


def audit_original_models(dit, text, root, core, torch, rope_class):
    require(type(rope_class).__name__ == "type"
            and rope_class.__module__ + "." + rope_class.__name__ == ROPE_CLASS,
            "Use the pinned original Qwen3 rotary class.")
    models = {"dit": dit, "text": text}
    for role, model in models.items():
        actual = type(model).__module__ + "." + type(model).__name__
        require(actual == core.MODEL_CLASSES[role], "The original initialized model class differs.")
    with ExitStack() as held:
        documents = {role: held.enter_context(held_config(
            Path(root) / row["path"], row, core)) for role, row in CONFIGS.items()}
        specs = {role: profile(role, value) for role, value in documents.items()}
        report = audit_models(models, specs, core, torch, rope_class)
        report["configs"] = CONFIGS
    report["original_config_final_hashes"] = "UNCHANGED"
    return report
