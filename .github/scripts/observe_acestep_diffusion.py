"""Read original ACE conditioning and eight Euler steps without changing tensors.

This diagnostic retains only bounded activations from the fixed public caption,
the original authored WAV, and source-bound observations. It changes no model,
worker text, seed, sampling parameter, gain, or quality threshold.
"""
from __future__ import annotations

import argparse
from array import array
from contextlib import contextmanager
from hashlib import sha1, sha256
import importlib
import json
import math
import os
from pathlib import Path
import stat
import struct
import sys
import threading
import time
import types

PRODUCT = "763b4589646bb92a1cfdcfecb939874535f32a58"
WORKER_SHA = "000a4f8e5b870cb802fbfb153eeeac9688cdec691f0717d09bb64418cd09e212"
UPSTREAM = "ca1e85fe9430179831e6bc6be790c332190a3866"
SILENCE_SHA = "d3dc2f3fe57f01917624cab1da7f44b4017032eea9981a95342d0c5ac633d5cf"
SUPPORT = {
    "observe_acestep_latents.py": "b80b3bc82d6251706878b839600bc9bfbf9ed1f8",
    "observe_acestep_signal.py": "45f3f7c6043d7ac88ed953a4b46f71740b1b1af6",
}
QUALIFIER = "48e08e8cdda3d813630c2d4674c6de08b9920768"
MODEL_PATH = "acestep/models/turbo/modeling_acestep_v15_turbo.py"
SOURCE_PINS = {
    "acestep/core/generation/handler/generate_music_request.py": "673fa22f1888389d678c764c51912cb90b6cc66b",
    "acestep/core/generation/handler/conditioning_batch.py": "9a4115adfc6c4fb6caa7e8072adb2ad0090197d9",
    "acestep/core/generation/handler/conditioning_embed.py": "ef9e4a572233ce3646782f8cd397c1ae080e0121",
    MODEL_PATH: "013217ac1978b8a44c160df682997dc15f78238c",
    "acestep/audio_utils.py": "45d9a7ae9f31a76d4fbde0fe29b5eaa644935eb6",
    "acestep/core/generation/handler/init_service_loader.py": "040c5ce114c7c25b03e3d1b0a3afa15e8eb1cc35",
    "acestep/core/generation/handler/init_service_loader_components.py": "8d8b19d86299b58709c7d5de806af16005de937b",
}
METHODS = {
    "GenerateMusicRequestMixin._resolve_generate_music_task":
        "acestep/core/generation/handler/generate_music_request.py",
    "ConditioningBatchMixin._prepare_batch":
        "acestep/core/generation/handler/conditioning_batch.py",
    "ConditioningEmbedMixin.preprocess_batch":
        "acestep/core/generation/handler/conditioning_embed.py",
    "AceStepConditionGenerationModel.generate_audio": MODEL_PATH,
    "AceStepConditionGenerationModel.prepare_condition": MODEL_PATH,
    "AceStepConditionGenerationModel.prepare_noise": MODEL_PATH,
    "AceStepDiTModel.forward": MODEL_PATH,
    "AudioSaver.save_audio": "acestep/audio_utils.py",
    "InitServiceLoaderMixin._load_main_model_from_checkpoint":
        "acestep/core/generation/handler/init_service_loader.py",
    "InitServiceLoaderComponentsMixin._load_text_encoder_and_tokenizer":
        "acestep/core/generation/handler/init_service_loader_components.py",
}
MAX_TENSOR_BYTES = 8 * 1024**2
MAX_NEW_BUFFER_BYTES = 4 * MAX_TENSOR_BYTES
MAX_RETAINED_BYTES = 12 * 1024**2
MAX_REPORT = 1024**2
MAX_FILES = 40
SHAPE = (1, 250, 64)
BASE = WAVE = None
CHECKPOINTS = {
    "dit": {"bytes": 4787825604, "sha256": "3f6e0797fad420a39bd33979eb6e840e30989e34a3794e843d23b60ec6e422d7"},
    "text": {"bytes": 1191586416, "sha256": "0437e45c94563b09e13cb7a64478fc406947a93cb34a7e05870fc8dcd48e23fd"},
}
MAX_MODEL_KEYS = 20000
MAX_HEADER = 8 * 1024**2


def require(value, message):
    if not value:
        raise ValueError(message)


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_nlink, getattr(info, "st_file_attributes", 0))


def ordinary(path, maximum):
    value = Path(path).lstat()
    require(stat.S_ISREG(value.st_mode) and value.st_nlink == 1
            and not getattr(value, "st_file_attributes", 0) & 0x400
            and 0 <= value.st_size <= maximum, "Use one bounded ordinary unlinked file.")
    return value


def directory(path):
    path = Path(path)
    value = path.lstat()
    require(stat.S_ISDIR(value.st_mode) and not path.is_symlink()
            and not getattr(value, "st_file_attributes", 0) & 0x400,
            "Do not follow a redirected diagnostic directory.")
    return path.resolve(strict=True)


def read_bytes(path, maximum=262144):
    path = Path(path)
    before = ordinary(path, maximum)
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as stream:
        require(identity(os.fstat(stream.fileno())) == identity(before), "File changed before held read.")
        raw = stream.read(maximum + 1)
        require(len(raw) == before.st_size and identity(os.fstat(stream.fileno())) == identity(before)
                and identity(ordinary(path, maximum)) == identity(before), "File changed during held read.")
    return raw


def blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def write_new(path, raw):
    path = Path(path)
    require(len(raw) <= MAX_RETAINED_BYTES, "The retained byte string is oversized.")
    with path.open("xb") as stream:
        stream.write(raw)
    require(read_bytes(path, len(raw)) == raw, "The retained bytes changed.")


def write_json(path, value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False, indent=2) + "\n").encode("ascii")
    require(len(raw) <= MAX_REPORT, "The complete diagnostic JSON is oversized.")
    write_new(path, raw)
    return raw


def load_source(path, expected, name):
    raw = read_bytes(path)
    require(blob(raw) == expected, "Use the separately pinned original source: " + str(path))
    module = types.ModuleType(name)
    module.__file__ = str(path)
    require(name not in sys.modules, "Do not replace an imported source module.")
    sys.modules[name] = module
    try:
        exec(compile(raw, str(path), "exec", dont_inherit=True, optimize=sys.flags.optimize), module.__dict__)
    except BaseException:
        del sys.modules[name]
        raise
    return module


def supports():
    global BASE, WAVE
    if BASE is None:
        root = Path(__file__).resolve().parent
        BASE = load_source(root / "observe_acestep_latents.py", SUPPORT["observe_acestep_latents.py"],
                           "_ace_original_tensor_support")
        WAVE = load_source(root / "observe_acestep_signal.py", SUPPORT["observe_acestep_signal.py"],
                           "_ace_original_wave_support")
    return BASE, WAVE


def f32(raw):
    require(sys.byteorder == "little" and array("f").itemsize == 4 and len(raw) % 4 == 0,
            "Require complete little-endian float32 data.")
    value = array("f")
    value.frombytes(raw)
    return value


def tensor_read(value):
    import torch
    require(isinstance(value, torch.Tensor) and value.device.type == "cpu"
            and value.layout == torch.strided, "Observe an original dense CPU tensor without transfer.")
    kinds = {torch.float32: ("f32le", 4), torch.int64: ("i64le", 8), torch.bool: ("bool8", 1)}
    require(value.dtype in kinds, "No tensor dtype conversion is permitted.")
    shape, strides = tuple(value.shape), tuple(value.stride())
    require(shape and all(type(n) is int and n > 0 for n in shape)
            and value.numel() * value.element_size() <= MAX_TENSOR_BYTES,
            "The original tensor exceeds the explicit read budget.")
    # At most one bounded contiguous copy, one bytes copy, one array, and the
    # independent second bytes read. Never .cpu(), .float(), or tensor mutation.
    raw = value.detach().contiguous().numpy().tobytes(order="C")
    digest = sha256(raw).hexdigest()
    again = value.detach().contiguous().numpy().tobytes(order="C")
    require(tuple(value.shape) == shape and tuple(value.stride()) == strides
            and len(again) == len(raw) and sha256(again).hexdigest() == digest,
            "An original tensor changed during observation.")
    return raw, {"shape": list(shape), "strides": list(strides), "dtype": str(value.dtype),
                 "encoding": kinds[value.dtype][0], "device": str(value.device),
                 "bytes": len(raw), "sha256": digest, "unchanged_during_read": True}


def compact_float(raw, shape):
    base, _wave = supports()
    require(math.prod(shape) * 4 == len(raw), "Float geometry differs from retained bytes.")
    values = f32(raw)
    result = {"overall": base.moments(values)}
    if len(shape) == 3 and shape[0] == 1:
        frames, channels = shape[1:]
        require(1 <= channels <= 4096, "Feature width exceeds its diagnostic scope.")
        moments = [base.moments(values[t * channels + c] for t in range(frames)) for c in range(channels)]
        ordered = sorted(x["ac_rms"] for x in moments)
        result["temporal_ac_rms"] = {
            "channels": channels, "minimum": ordered[0], "maximum": ordered[-1],
            "median": (ordered[(channels - 1) // 2] + ordered[channels // 2]) / 2,
            "root_mean_square": math.sqrt(sum(x * x for x in ordered) / channels),
        }
        if channels <= 64:
            result["per_channel"] = moments
    return result


def compare_values(left, right):
    require(len(left) == len(right) and 0 < len(left) <= MAX_TENSOR_BYTES // 4,
            "Comparison requires complete equal geometry.")
    require(all(math.isfinite(x) for x in left) and all(math.isfinite(x) for x in right),
            "A diagnostic comparison contains nonfinite values.")
    n = len(left)
    lm, rm = sum(left) / n, sum(right) / n
    square = sum((a - b) ** 2 for a, b in zip(left, right))
    ll = sum((x - lm) ** 2 for x in left)
    rr = sum((x - rm) ** 2 for x in right)
    covariance = sum((a - lm) * (b - rm) for a, b in zip(left, right))
    return {"elements": n, "rmse": math.sqrt(square / n),
            "maximum_absolute_difference": max(abs(a - b) for a, b in zip(left, right)),
            "correlation": None if not ll or not rr else max(-1., min(1., covariance / math.sqrt(ll * rr)))}


def flow_prediction(x_raw, velocity_raw, timestep, silence_raw):
    require(type(timestep) in (int, float) and math.isfinite(timestep) and 0 < timestep <= 1,
            "Use the actual bounded positive flow timestep.")
    x, velocity, silence = f32(x_raw), f32(velocity_raw), f32(silence_raw)
    require(len(x) == len(velocity) == len(silence) == math.prod(SHAPE),
            "Only the original ten-second latent geometry is compared.")
    # This is explicitly diagnostic float64 arithmetic, not a replacement or
    # an assertion of float32 bit identity with the model's sampler result.
    predicted = array("d", (a - float(timestep) * b for a, b in zip(x, velocity)))
    require(predicted.itemsize == 8 and all(math.isfinite(v) for v in predicted),
            "Predicted-clean diagnostic arithmetic is nonfinite.")
    base, _wave = supports()
    return predicted.tobytes(), {
        "scope": "DIAGNOSTIC_FLOAT64_x_t_minus_t_velocity",
        "model_tensor_replaced": False, "shape": list(SHAPE), "encoding": "f64le",
        "timestep": timestep, "overall": base.moments(predicted),
        "versus_original_silence": compare_values(predicted, silence),
    }


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate metadata key.")
        result[key] = value
    return result


def checkpoint_inventory(path, expected):
    """Hash the held original checkpoint, then parse only bounded inert metadata."""
    path = Path(path)
    before = ordinary(path, expected["bytes"])
    require(before.st_size == expected["bytes"], "The original checkpoint size changed.")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as stream:
        require(identity(os.fstat(stream.fileno())) == identity(before), "Checkpoint changed before held read.")
        digest, total = sha256(), 0
        while block := stream.read(1024 * 1024):
            total += len(block)
            require(total <= before.st_size, "The original checkpoint grew during hashing.")
            digest.update(block)
        require(total == before.st_size and digest.hexdigest() == expected["sha256"], "The original checkpoint digest changed.")
        stream.seek(0)
        prefix = stream.read(8)
        require(len(prefix) == 8, "The original safetensors prefix is incomplete.")
        length = struct.unpack("<Q", prefix)[0]
        require(2 <= length <= MAX_HEADER and 8 + length <= before.st_size,
                "The inert checkpoint header exceeds its bound.")
        raw = stream.read(length)
        require(len(raw) == length, "The inert checkpoint header ended.")
        data = json.loads(raw, object_pairs_hook=unique_object)
        require(type(data) is dict and 1 <= len(data) <= MAX_MODEL_KEYS + 1,
                "The complete checkpoint key inventory exceeds its bound.")
        sizes = {"BOOL": 1, "U8": 1, "I8": 1, "I16": 2, "I32": 4, "I64": 8,
                 "F16": 2, "BF16": 2, "F32": 4, "F64": 8}
        rows, intervals = {}, []
        for name, value in data.items():
            if name == "__metadata__":
                require(type(value) is dict and all(type(k) is str and type(v) is str for k, v in value.items()),
                        "Invalid inert checkpoint metadata.")
                continue
            require(type(name) is str and 0 < len(name) <= 512 and type(value) is dict
                    and set(value) == {"dtype", "shape", "data_offsets"},
                    "Unexpected checkpoint tensor metadata.")
            shape, offsets, dtype = value["shape"], value["data_offsets"], value["dtype"]
            require(type(shape) is list and len(shape) <= 8
                    and all(type(n) is int and 0 <= n <= before.st_size for n in shape)
                    and dtype in sizes and type(offsets) is list and len(offsets) == 2
                    and all(type(n) is int for n in offsets), "Invalid original tensor geometry.")
            start, end = offsets
            require(0 <= start <= end <= before.st_size - 8 - length
                    and end - start == math.prod(shape) * sizes[dtype],
                    "The original checkpoint tensor bounds disagree.")
            rows[name] = {"shape": shape, "dtype": dtype, "data_offsets": offsets}
            intervals.append((start, end))
        require(rows, "The checkpoint contains no tensor keys.")
        cursor = 0
        for start, end in sorted(intervals):
            require(start == cursor, "Checkpoint tensors overlap or leave unexplained bytes.")
            cursor = end
        require(cursor == before.st_size - 8 - length
                and identity(os.fstat(stream.fileno())) == identity(before)
                and identity(ordinary(path, expected["bytes"])) == identity(before),
                "The complete original checkpoint or its identity changed.")
    return {"bytes": before.st_size, "sha256": digest.hexdigest(),
            "header_bytes": length, "header_sha256": sha256(raw).hexdigest(),
            "tensor_count": len(rows), "tensors": rows, "metadata": data.get("__metadata__", {}),
            "scope": "FULL_ORIGINAL_BYTE_HASH_AND_INERT_KEY_SHAPE_INVENTORY; NOT_LOADED_VALUE_EQUALITY"}


def model_inventory(model):
    """Read registered state metadata directly; do not run hooks or copy weights."""
    import torch
    rows, modules, stack = {}, {}, [("", model, ())]
    while stack:
        prefix, module, ancestors = stack.pop()
        require(isinstance(module, torch.nn.Module) and id(module) not in ancestors
                and len(ancestors) <= 32 and len(modules) < 10000,
                "The actual registered model tree is cyclic or exceeds its bound.")
        modules[prefix] = {"class": type(module).__module__ + "." + type(module).__qualname__,
                           "training": bool(module.training)}
        for kind, collection in (("parameter", module._parameters), ("buffer", module._buffers)):
            for name, value in collection.items():
                if value is None or (kind == "buffer" and name in module._non_persistent_buffers_set):
                    continue
                key = prefix + name
                require(isinstance(value, torch.Tensor) and key not in rows
                        and len(rows) < MAX_MODEL_KEYS, "The actual registered state exceeds its bound.")
                rows[key] = {"shape": list(value.shape), "dtype": str(value.dtype),
                             "device": str(value.device), "kind": kind,
                             "requires_grad": bool(value.requires_grad)}
        for name, child in reversed(tuple(module._modules.items())):
            if child is not None:
                stack.append((prefix + name + ".", child, (*ancestors, id(module))))
    require(rows, "The actual loaded model has no registered state.")
    return {"tensors": rows, "modules": modules, "tensor_count": len(rows),
            "scope": "REGISTERED_PARAMETERS_AND_PERSISTENT_BUFFERS; NO_STATE_HOOKS_OR_WEIGHT_COPIES"}


def loading_comparison(checkpoint, model):
    original, actual = checkpoint["tensors"], model["tensors"]
    common = sorted(set(original) & set(actual))
    missing = sorted(set(actual) - set(original))
    unexpected = sorted(set(original) - set(actual))
    mismatched = [{"key": name, "checkpoint": original[name]["shape"], "loaded": actual[name]["shape"]}
                  for name in common if original[name]["shape"] != actual[name]["shape"]]
    conversions = {}
    for name in common:
        key = original[name]["dtype"] + " -> " + actual[name]["dtype"]
        conversions[key] = conversions.get(key, 0) + 1
    return {"checkpoint_keys": len(original), "loaded_keys": len(actual), "matched_keys": len(common),
            "loaded_keys_absent_in_checkpoint": missing, "checkpoint_keys_absent_in_loaded_model": unexpected,
            "mismatched_shapes": mismatched, "dtype_pairs": conversions,
            "devices": sorted({v["device"] for v in actual.values()}),
            "dtypes": sorted({v["dtype"] for v in actual.values()}),
            "training_modules": sorted(k for k, v in model["modules"].items() if v["training"]),
            "key_shape_match": not missing and not unexpected and not mismatched,
            "loading_info_requested": False, "loaded_weight_value_equality": "NOT_ATTESTED"}


class Trace:
    def __init__(self, package, stage):
        base, _wave = supports()
        self.package, self.stage = directory(package), directory(stage)
        self.runtime_root = directory(self.package.parents[2])
        require(self.package == self.runtime_root / "runtime/Lib/site-packages",
                "Use the original sealed runtime package directory.")
        self.output = self.stage / ".readonly-diffusion"
        self.output.mkdir()
        self.directory_id = (self.output.stat().st_dev, self.output.stat().st_ino)
        self.raw_sources, self.codes, self.dynamic = {}, {}, {}
        for path, expected in SOURCE_PINS.items():
            raw = read_bytes(self.package / path)
            require(blob(raw) == expected, "The original ACE source differs: " + path)
            self.raw_sources[path] = raw
            code = compile(raw, str(self.package / path), "exec", dont_inherit=True, optimize=sys.flags.optimize)
            for name, selected in METHODS.items():
                if selected == path:
                    matches = [x for x in base.code_objects(code) if x.co_qualname == name]
                    require(len(matches) == 1, "The exact original function is missing or ambiguous.")
                    self.codes[name] = matches[0]
        self.names = frozenset(x.rsplit(".", 1)[1] for x in METHODS)
        self.active = None
        self.pending = {}
        self.silence = None
        self.previous = None
        self.loaded = {}
        self.report = {
            "schema": "resonance-acestep-original-diffusion-observation/1", "status": "FAIL",
            "worker_sha256": WORKER_SHA, "upstream_revision": UPSTREAM, "source_pins": SOURCE_PINS,
            "maximum_tensor_bytes": MAX_TENSOR_BYTES, "maximum_new_buffer_bytes": MAX_NEW_BUFFER_BYTES,
            "maximum_retained_bytes": MAX_RETAINED_BYTES, "files": {},
            "loading": {}, "task": [], "batch": [], "preprocessed": [], "conditions": [], "noise": [],
            "steps": [], "generated": [], "authored_wave": [], "errors": [],
            "original_worker_returned": False, "gain_or_normalization_modified": False,
            "quality": "NOT_ATTESTED", "listening": "NOT_RUN",
        }

    def verify_frame(self, frame):
        name = frame.f_code.co_qualname
        source = METHODS[name]
        filename = frame.f_code.co_filename
        if source != MODEL_PATH or filename == str(self.package / source):
            require(filename == str(self.package / source) and frame.f_code == self.codes[name],
                    "The executing handler differs from its exact source.")
            return
        path = Path(filename)
        anchor = self.stage / "hf-cache" / "modules"
        require(path.is_absolute() and path.name == Path(MODEL_PATH).name
                and path.is_relative_to(anchor), "A dynamic model frame is outside its original owned cache.")
        for parent in (path.parent, *path.parent.parents):
            directory(parent)
            if parent == self.stage:
                break
        if filename not in self.dynamic:
            require(len(self.dynamic) < 2, "Too many dynamic model source copies.")
            raw = read_bytes(path)
            require(raw == self.raw_sources[MODEL_PATH], "The actual dynamic model source changed.")
            module = compile(raw, filename, "exec", dont_inherit=True, optimize=sys.flags.optimize)
            base, _wave = supports()
            self.dynamic[filename] = {x.co_qualname: x for x in base.code_objects(module)
                                      if x.co_qualname in METHODS and METHODS[x.co_qualname] == MODEL_PATH}
        require(frame.f_code == self.dynamic[filename].get(name),
                "The executing dynamic frame differs from its separately pinned original bytes.")

    def save(self, name, raw, geometry=None):
        require(type(name) is str and "/" not in name and "\\" not in name and name
                and name[0].isalnum() and len(name) <= 80 and ".." not in name,
                "Use one fixed ordinary diagnostic basename.")
        files = self.report["files"]
        require(name not in files and len(files) < MAX_FILES
                and sum(x["bytes"] for x in files.values()) + len(raw) <= MAX_RETAINED_BYTES,
                "Duplicate or oversized retained observation.")
        require((self.output.stat().st_dev, self.output.stat().st_ino) == self.directory_id,
                "The owned observation directory changed.")
        write_new(self.output / name, raw)
        row = {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}
        if geometry:
            row.update(geometry)
        files[name] = row
        return row

    def tensor(self, value, name=None):
        raw, row = tensor_read(value)
        if row["encoding"] == "f32le":
            row["statistics"] = compact_float(raw, tuple(row["shape"]))
        else:
            if row["encoding"] == "bool8":
                values = tuple(raw)
                require(all(v in (0, 1) for v in values), "Invalid bool storage.")
            else:
                values = tuple(v[0] for v in struct.iter_unpack("<q", raw))
            row["minimum"], row["maximum"] = min(values), max(values)
            row["nonzero_elements"] = sum(x != 0 for x in values)
            if len(values) <= 2048:
                row["values"] = list(values)
        if name:
            require(row["encoding"] == "f32le", "Only original float activations are retained as tensor files.")
            self.save(name, raw, {"shape": row["shape"], "encoding": "f32le"})
        return raw, row

    def record_loading(self, role, model, checkpoint_directory):
        require(role not in self.loaded, "Only one postload observation per original component.")
        path = directory(checkpoint_directory) / "model.safetensors"
        require(path.is_relative_to(self.runtime_root / "checkpoints"),
                "The original loader checkpoint is outside its sealed component.")
        checkpoint = checkpoint_inventory(path, CHECKPOINTS[role])
        actual = model_inventory(model)
        comparison = loading_comparison(checkpoint, actual)
        value = {"role": role, "checkpoint": checkpoint, "model": actual, "comparison": comparison,
                 "loader_kwargs_changed": False, "model_state_changed": False}
        raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False, indent=2) + "\n").encode("ascii")
        require(len(raw) <= MAX_REPORT, "The complete loading metadata exceeds its bound.")
        self.save("load-" + role + ".json", raw)
        self.report["loading"][role] = comparison
        self.loaded[role] = (model, actual)

    def event(self, frame, event, argument):
        name, v = frame.f_code.co_qualname, frame.f_locals
        if name.endswith("._load_main_model_from_checkpoint") and event == "return" and argument is not None:
            self.record_loading("dit", v["self"].model, v["model_checkpoint_path"])
            self.report["loading"]["dit"]["attention_implementation"] = argument
        elif name.endswith("._load_text_encoder_and_tokenizer") and event == "return" and argument is not None:
            self.record_loading("text", v["self"].text_encoder, argument)
        elif name.endswith("._resolve_generate_music_task") and event == "return" and argument is not None:
            require(len(self.report["task"]) == 0, "The fixed request was resolved more than once.")
            self.report["task"].append({"input": v["task_type"], "audio_codes": v["audio_code_string"],
                                        "output_task": argument[0], "instruction": argument[1]})
        elif name.endswith("._prepare_batch") and event == "return" and argument is not None:
            require(not self.report["batch"], "Only one actual conditioned batch is admitted.")
            self.report["batch"].append({
                "task_type": v["task_type"], "audio_code_hints": v["audio_code_hints"],
                "chunk_mask_modes": v["chunk_mask_modes"], "captions": argument["captions"],
                "lyrics": argument["lyrics"], "metas": argument["metas"], "text_inputs": argument["text_inputs"],
                "src_latents": self.tensor(argument["src_latents"])[1],
                "chunk_masks": self.tensor(argument["chunk_masks"])[1],
                "is_covers": self.tensor(argument["is_covers"])[1],
                "text_tokens": self.tensor(argument["text_token_idss"])[1],
                "text_mask": self.tensor(argument["text_attention_masks"])[1],
                "lyric_tokens": self.tensor(argument["lyric_token_idss"])[1],
                "lyric_mask": self.tensor(argument["lyric_attention_masks"])[1],
                "repaint_mask_present": argument["repaint_mask"] is not None,
                "precomputed_lm_hints_present": argument["precomputed_lm_hints_25Hz"] is not None,
            })
        elif name.endswith(".preprocess_batch") and event == "return" and argument is not None:
            require(not self.report["preprocessed"] and len(argument) == 20, "The original preprocessing tuple changed.")
            self.report["preprocessed"].append({
                "text_embeddings": self.tensor(argument[4])[1], "lyric_embeddings": self.tensor(argument[6])[1],
                "reference_latents": self.tensor(argument[9])[1], "reference_order": self.tensor(argument[10])[1],
                "expanded_chunk_mask": self.tensor(argument[11])[1],
            })
        elif name.endswith(".generate_audio"):
            if event == "call":
                require(self.active is None and not self.report.get("generation"), "Only one original diffusion call is admitted.")
                self.active = frame
                fields = ("seed", "infer_steps", "infer_method", "shift", "sampler_mode",
                          "audio_cover_strength", "cover_noise_strength", "retake_variance",
                          "velocity_norm_threshold", "velocity_ema_factor", "dcw_enabled", "dcw_mode",
                          "dcw_scaler", "dcw_high_scaler", "dcw_wavelet",
                          "diffusion_guidance_scale", "use_adg", "cfg_interval_start", "cfg_interval_end")
                self.report["generation"] = {key: v[key] for key in fields}
                self.report["generation"]["repaint_mask_present"] = v["repaint_mask"] is not None
                self.silence, row = self.tensor(v["silence_latent"][:, :250, :], "original-silence.f32le")
                require(tuple(row["shape"]) == SHAPE and row["sha256"] == SILENCE_SHA,
                        "The actual original silence slice differs from its independent observed pin.")
                self.report["silence"] = row
            elif event == "return":
                if argument is not None:
                    raw, row = self.tensor(argument["target_latents"], "actual-predicted.f32le")
                    require(tuple(row["shape"]) == SHAPE, "The original generated latent geometry changed.")
                    row["versus_original_silence"] = compare_values(f32(raw), f32(self.silence))
                    self.report["generated"].append(row)
                self.active = None
        elif name.endswith(".prepare_condition") and event == "return" and argument is not None:
            require(len(self.report["conditions"]) < 2 and len(argument) == 3,
                    "Only the original service and diffusion condition calls are admitted.")
            inside = self.active is not None
            raw, row = self.tensor(argument[2], "condition-context.f32le" if inside else None)
            require(tuple(row["shape"]) == (1, 250, 128), "Unexpected original context geometry.")
            vals = f32(raw)
            source = array("f", (vals[t * 128 + c] for t in range(250) for c in range(64))).tobytes()
            mask = [vals[t * 128 + c] for t in range(250) for c in range(64, 128)]
            item = {"inside_actual_diffusion": inside, "context": row,
                    "context_source_sha256": sha256(source).hexdigest(),
                    "context_mask": {"minimum": min(mask), "maximum": max(mask),
                                     "unique_values": sorted(set(mask))[:8]},
                    "encoder_states": self.tensor(argument[0])[1],
                    "encoder_mask": self.tensor(argument[1])[1],
                    "is_covers": self.tensor(v["is_covers"])[1]}
            if self.silence is not None:
                item["context_source_versus_original_silence"] = compare_values(f32(source), f32(self.silence))
            self.report["conditions"].append(item)
        elif name.endswith(".prepare_noise") and event == "return" and self.active is not None and argument is not None:
            require(not self.report["noise"], "Only one original fixed-seed draw is admitted.")
            raw, row = self.tensor(argument, "initial-noise.f32le")
            row["versus_original_silence"] = compare_values(f32(raw), f32(self.silence))
            self.report["noise"].append(row)
        elif name == "AceStepDiTModel.forward" and self.active is not None:
            if event == "call":
                require(len(self.report["steps"]) < 8 and not self.pending, "The eight decoder calls overlap or exceed scope.")
                number = len(self.report["steps"]) + 1
                raw, row = self.tensor(v["hidden_states"], "step-%02d-x-t.f32le" % number)
                require(tuple(row["shape"]) == SHAPE, "The actual diffusion latent shape changed.")
                t_raw, t_row = tensor_read(v["timestep"])
                require(t_row["encoding"] == "f32le" and len(t_raw) == 4, "One original float32 timestep is required.")
                timestep = f32(t_raw)[0]
                _rraw, timestep_r = self.tensor(v["timestep_r"])
                item = {"step": number, "timestep": timestep, "timestep_r": timestep_r, "x_t": row,
                        "x_t_versus_original_silence": compare_values(f32(raw), f32(self.silence))}
                if self.previous is not None:
                    previous_x, previous_v, previous_t = self.previous
                    expected = array("d", (a - (previous_t - timestep) * b
                                          for a, b in zip(f32(previous_x), f32(previous_v))))
                    item["versus_previous_diagnostic_euler_step"] = compare_values(f32(raw), expected)
                    item["comparison_scope"] = "actual_x_t versus float64 original Euler formula; no tensor replacement"
                self.pending[id(frame)] = (raw, timestep, item)
            elif event == "return" and argument is not None:
                x_raw, timestep, item = self.pending.pop(id(frame))
                velocity, row = self.tensor(argument[0], "step-%02d-velocity.f32le" % item["step"])
                require(tuple(row["shape"]) == SHAPE, "The original velocity geometry changed.")
                diagnostic, predicted = flow_prediction(x_raw, velocity, timestep, self.silence)
                self.save("step-%02d-predicted-clean.f64le" % item["step"], diagnostic,
                          {"shape": list(SHAPE), "encoding": "f64le", "actual_model_tensor": False})
                item["velocity"], item["predicted_clean"] = row, predicted
                if item["step"] == 1:
                    # These are the actual masks after the original forward has
                    # built its SDPA inputs, including its explicit None resets.
                    item["resolved_attention"] = {
                        "implementation": v["self"].config._attn_implementation,
                        "training": bool(v["self"].training), "use_cache": v["use_cache"],
                        "input_attention_reset_to_none": v["attention_mask"] is None,
                        "full": None if v["full_attn_mask"] is None else self.tensor(v["full_attn_mask"])[1],
                        "sliding": None if v["sliding_attn_mask"] is None else self.tensor(v["sliding_attn_mask"])[1],
                        "encoder": None if v["encoder_attention_mask"] is None else self.tensor(v["encoder_attention_mask"])[1],
                    }
                self.report["steps"].append(item)
                self.previous = (x_raw, velocity, timestep)
        elif name == "AudioSaver.save_audio" and event == "return" and argument is not None:
            require(not self.report["authored_wave"] and v["sample_rate"] == 48000 and v["channels_first"] is True,
                    "Require the single original authored WAV.")
            path = Path(argument)
            require(path.parent.resolve(strict=True) == self.stage and path.suffix.lower() == ".wav",
                    "The authored WAV is outside the actual worker stage.")
            info = WAVE.signal_statistics(path)
            require((info["frames"], info["sample_rate"], info["channels"], info["format"]) == (480000, 48000, 2, "FLOAT"),
                    "The original upstream WAV geometry changed.")
            raw = read_bytes(path, 4 * 1024**2)
            require(len(raw) == info["bytes"] and sha256(raw).hexdigest() == info["sha256"],
                    "The original authored WAV changed before retention.")
            saved = self.save("authored-original.wav", raw)
            require(saved["sha256"] == info["sha256"], "The copied authored WAV differs.")
            self.report["authored_wave"].append(info)

    def profile(self, frame, event, argument):
        if event not in ("call", "return") or frame.f_code.co_name not in self.names:
            return
        if frame.f_code.co_qualname not in METHODS:
            return
        try:
            self.verify_frame(frame)
            self.event(frame, event, argument)
        except Exception as error:
            if len(self.report["errors"]) < 12:
                self.report["errors"].append({"method": frame.f_code.co_qualname, "event": event,
                    "type": type(error).__name__, "message": str(error)[:1024]})

    def finish(self):
        for role, (model, expected) in self.loaded.items():
            require(model_inventory(model) == expected, "The observed model state metadata changed: " + role)
        for path, raw in self.raw_sources.items():
            require(read_bytes(self.package / path) == raw, "An original source changed during generation.")
        for path in self.dynamic:
            require(read_bytes(path) == self.raw_sources[MODEL_PATH], "The dynamic model source changed.")
        self.report["dynamic_model_files"] = {path: blob(self.raw_sources[MODEL_PATH]) for path in self.dynamic}
        require((self.output.stat().st_dev, self.output.stat().st_ino) == self.directory_id,
                "The owned observation directory was replaced.")
        require({p.name for p in self.output.iterdir()} == set(self.report["files"]),
                "The observation output inventory is not exact.")
        for name, row in self.report["files"].items():
            raw = read_bytes(self.output / name, row["bytes"])
            require(len(raw) == row["bytes"] and sha256(raw).hexdigest() == row["sha256"],
                    "An observation output changed.")
        complete = (not self.report["errors"] and self.report["original_worker_returned"]
                    and set(self.report["loading"]) == {"dit", "text"}
                    and len(self.report["task"]) == len(self.report["batch"]) == len(self.report["preprocessed"]) == 1
                    and len(self.report["conditions"]) == 2 and len(self.report["noise"]) == 1
                    and len(self.report["steps"]) == 8 and not self.pending
                    and len(self.report["generated"]) == len(self.report["authored_wave"]) == 1)
        if complete:
            self.report["status"] = "OBSERVED"
        return self.report


@contextmanager
def profile_execution(callback):
    """Observe the original main thread and its subsequently created threads."""
    previous, previous_thread = sys.getprofile(), threading.getprofile()
    require(previous is None and previous_thread is None,
            "Do not replace another active current-thread or future-thread profiler.")
    try:
        threading.setprofile(callback)
        sys.setprofile(callback)
        yield
    finally:
        sys.setprofile(previous)
        threading.setprofile(previous_thread)


def run_child(worker, package, stage):
    require(sha256(worker.encode("utf-8")).hexdigest() == WORKER_SHA, "The original worker text changed.")
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 18) and struct.calcsize("P") == 8
            and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,
            "Use the original isolated full f317 native worker.")
    require(sys.getprofile() is None and threading.getprofile() is None,
            "Do not replace another active current-thread or future-thread profiler.")
    trace = Trace(package, stage)
    primary = None
    try:
        with profile_execution(trace.profile):
            exec(compile(worker, "<string>", "exec", dont_inherit=True, optimize=sys.flags.optimize),
                 {"__name__": "__main__"})
        trace.report["original_worker_returned"] = True
    except BaseException as error:
        primary = error
        trace.report["original_error"] = {"type": type(error).__name__, "message": str(error)[:2048]}
        raise
    finally:
        try:
            try:
                trace.finish()
            except Exception as error:
                trace.report["status"] = "FAIL"
                trace.report["finalization_error"] = {"type": type(error).__name__, "message": str(error)[:2048]}
            write_json(trace.output / "diffusion-child.json", trace.report)
        except BaseException as error:
            if primary is None:
                raise
            primary.add_note("Read-only diffusion retention failed: " + type(error).__name__)


def bootstrap(worker, package, stage, path, expected):
    return ("from pathlib import Path as _P\nfrom hashlib import sha256 as _H\n"
            "_p=" + repr(str(path)) + "\n_r=_P(_p).read_bytes()\n"
            "if len(_r)>262144 or _H(_r).hexdigest()!=" + repr(expected) + ": raise ValueError('Observer source changed')\n"
            "_n={'__name__':'ace_readonly_diffusion_child','__file__':_p}\n"
            "exec(compile(_r,_p,'exec',dont_inherit=True),_n)\n"
            "_n['run_child'](" + repr(worker) + "," + repr(str(package)) + "," + repr(str(stage)) + ")\n")


def copy_observations(stage, destination, row):
    root = directory(stage / ".readonly-diffusion")
    before = (root.stat().st_dev, root.stat().st_ino)
    raw = read_bytes(root / "diffusion-child.json", MAX_REPORT)
    report = json.loads(raw)
    require(report["worker_sha256"] == WORKER_SHA and report["source_pins"] == SOURCE_PINS,
            "The child observation is not source-bound.")
    files = report["files"]
    require(type(files) is dict and len(files) <= MAX_FILES
            and sum(x["bytes"] for x in files.values()) <= MAX_RETAINED_BYTES,
            "The child retained inventory exceeds its bound.")
    require({p.name for p in root.iterdir()} == set(files) | {"diffusion-child.json"},
            "The child's observation inventory changed.")
    for name, item in files.items():
        require(type(name) is str and name and name[0].isalnum() and "/" not in name and "\\" not in name
                and ".." not in name and len(name) <= 80, "Unsafe retained child filename.")
        data = read_bytes(root / name, item["bytes"])
        require(len(data) == item["bytes"] and sha256(data).hexdigest() == item["sha256"],
                "Retained child bytes differ from their actual receipt.")
        write_new(destination / name, data)
    require((root.stat().st_dev, root.stat().st_ino) == before
            and {p.name for p in root.iterdir()} == set(files) | {"diffusion-child.json"}
            and read_bytes(root / "diffusion-child.json", MAX_REPORT) == raw,
            "The original observation directory or receipt changed.")
    for name, item in files.items():
        data = read_bytes(root / name, item["bytes"])
        require(len(data) == item["bytes"] and sha256(data).hexdigest() == item["sha256"],
                "An original retained observation changed during copying.")
    write_new(destination / "diffusion-child.json", raw)
    row.update(child_report_bytes=len(raw), child_report_sha256=sha256(raw).hexdigest(), child=report)


@contextmanager
def instrument(music, qualifier, destination, rows):
    original_run = music._run
    original_observer = qualifier.observe_public_worker
    worker = music._ACESTEP_WORKER
    require(sha256(worker.encode("utf-8")).hexdigest() == WORKER_SHA, "The actual installed original worker changed.")
    path = Path(__file__).resolve(strict=True)
    source = read_bytes(path)
    expected = sha256(source).hexdigest()
    expected_command = None

    def run(command, *args, **kwargs):
        nonlocal expected_command
        if (len(command) != 7 or list(command[1:6]) != ["-I", "-S", "-B", "-u", "-c"] or command[-1] != worker):
            return original_run(command, *args, **kwargs)
        require(not rows, "Only one original fixed worker is observed.")
        data = kwargs.get("data")
        require(type(data) is bytes and len(data) <= 65536, "The original request must remain bounded bytes.")
        request = json.loads(data)
        stage, package = directory(request["stage"]), directory(request["package_dir"])
        require(stage == directory(kwargs["cwd"]) and stage.name.startswith(".ace-step-"),
                "The actual original worker stage changed.")
        child = bootstrap(worker, package, stage, path, expected)
        forwarded = list(command)
        forwarded[-1] = child
        # The unchanged engines._run normalizes each argv item with str before launch.
        expected_command = tuple(str(item) for item in forwarded)
        row = {"worker_sha256": WORKER_SHA, "observer_sha256": expected,
               "bootstrap_sha256": sha256(child.encode("utf-8")).hexdigest(),
               "stdin_sha256": sha256(data).hexdigest(), "request": request,
               "argv_scope": "ONLY_C_BODY_REPLACED_BY_EXPLICIT_READ_ONLY_BOOTSTRAP",
               "original_worker_source_unchanged": True, "errors": []}
        rows.append(row)
        primary = None
        try:
            return original_run(forwarded, *args, **kwargs)
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                copy_observations(stage, destination, row)
                require(read_bytes(path) == source, "The observer source changed during the owned child.")
            except Exception as error:
                row["errors"].append({"type": type(error).__name__, "message": str(error)[:2048]})
                if primary is not None:
                    primary.add_note("Diffusion evidence capture failed: " + type(error).__name__)

    @contextmanager
    def observed_worker(actual_music, observations):
        require(actual_music is music, "Do not substitute another product module.")
        engines = importlib.import_module("carr_library.audio.engines")
        old_start, old_stop = engines.start_owned_process, engines.stop_owned_process
        selected = {}
        def start(command, **options):
            match = expected_command is not None and tuple(command) == expected_command
            if match:
                require(not selected, "Only one actual owned worker may be observed.")
                stream = options["stderr"]
            process = old_start(command, **options)
            if match:
                selected[id(process)] = (process, stream, time.monotonic())
            return process
        def stop(process, *args, **kwargs):
            result = old_stop(process, *args, **kwargs)
            row = selected.pop(id(process), None)
            if row is not None:
                _process, stream, started = row
                try:
                    position = stream.tell()
                    try:
                        size = os.fstat(stream.fileno()).st_size
                        stream.seek(max(0, size - qualifier.MAX_TAIL))
                        tail = stream.read(qualifier.MAX_TAIL)
                    finally:
                        stream.seek(position)
                    observations.append({"returncode": process.returncode,
                        "elapsed_seconds": time.monotonic() - started, "owned_cleanup_completed": True, "total_stderr_bytes": size,
                        "retained_bytes": len(tail), "tail_sha256": sha256(tail).hexdigest(),
                        "stderr_tail": tail.decode("utf-8", "backslashreplace"), "worker_sha256": WORKER_SHA,
                        "diagnostic_bootstrap_sha256": rows[0]["bootstrap_sha256"],
                        "scope": "ACTUAL_ORIGINAL_OWNED_PROCESS_WITH_SOURCE_BOUND_DIAGNOSTIC_BOOTSTRAP"})
                except Exception as error:
                    observations.append({"observation_error": type(error).__name__})
            return result
        engines.start_owned_process, engines.stop_owned_process = start, stop
        try:
            yield
        finally:
            engines.start_owned_process, engines.stop_owned_process = old_start, old_stop
    music._run, qualifier.observe_public_worker = run, observed_worker
    try:
        yield
    finally:
        music._run, qualifier.observe_public_worker = original_run, original_observer


def observe(args):
    supports()
    qualifier = load_source(args.qualifier, QUALIFIER, "_ace_original_diffusion_qualifier")
    from carr_library.audio import music
    destination = Path(args.evidence) / "diffusion-authored"
    destination.mkdir()
    report = {"schema": "resonance-acestep-diffusion-native/1", "status": "FAIL", "product_sha": PRODUCT,
              "worker_sha256": WORKER_SHA, "upstream_revision": UPSTREAM, "owned_workers": [],
              "scope": "ONE_INFERENCE_SHIFT_COMPARISON", "product_qualification": "NOT_RUN",
              "historical_five_stage_run": {"run_id": 47171021658, "job_id": 144484092936, "status": "FAIL"},
              "baseline_diffusion_run": {
                  "run_id": 47212496426, "job_id": 144633300384, "shift": 1.0,
                  "source_commit": "0eb9fa05721885e83b79dd007ed70ddc49909e71",
                  "worker_sha256": "5864d427eb048914ef46386c2e5b9ce6214326d566c2f56a394f0b2be1fd5d75",
                  "child_bytes": 552712,
                  "child_sha256": "7343ecdbaf230c48f33920366ebf74641fd6f2e2a3a6d82acab5636f675a896e",
                  "observed_peak_pcm16": 9, "music_quality": "NOT_ATTESTED"},
              "candidate_turbo_shift": 3.0, "nonquiet_audio": "NOT_ATTESTED",
              "production_cancel_resume_export_acceptance": "NOT_RUN",
              "original_vae_causal_run": {"run_id": 47194786552, "job_id": 144569762302, "status": "SUCCESS"},
              "quality": "NOT_ATTESTED", "listening": "NOT_RUN", "gain_or_normalization_modified": False,
              "retained_values_scope": "ONLY_FIXED_PUBLIC_CAPTION_ACTIVATIONS_AND_ORIGINAL_AUTHORED_WAV"}
    primary = None
    try:
        with instrument(music, qualifier, destination, report["owned_workers"]):
            result = qualifier.main(args.arguments)
        report["original_qualification_exit"] = result
        require(result == 0 and len(report["owned_workers"]) == 1
                and not report["owned_workers"][0]["errors"]
                and report["owned_workers"][0]["child"]["status"] == "OBSERVED",
                "Require the actual original qualification and complete read-only step observation.")
        report["status"] = "OBSERVED"
    except BaseException as error:
        primary = error
        report["error"] = {"type": type(error).__name__, "message": str(error)[:2048]}
        raise
    finally:
        try:
            raw = write_json(Path(args.evidence) / "diffusion-observation.json", report)
            print(raw.decode("ascii"), end="", flush=True)
        except BaseException as error:
            if primary is None:
                raise
            primary.add_note("Diffusion summary retention failed: " + type(error).__name__)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qualifier", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.arguments[:1] == ["--"]:
        args.arguments = args.arguments[1:]
    require(os.name == "nt" and sys.version_info[:3] == (3, 11, 9)
            and struct.calcsize("P") == 8 and sys.flags.isolated and sys.dont_write_bytecode,
            "Use the unchanged isolated Windows x64 controller role.")
    return observe(args)


if __name__ == "__main__":
    raise SystemExit(main())
