"""Read-only, bounded value identity for the two original ACE checkpoints.

This module does not load a model, change a tensor, generate audio, or acquire
inputs. The caller must supply the actual original postload model. Production
entry is compare_original_model(); compare_checkpoint() is the small-file core.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import stat
import struct
import sys
from dataclasses import dataclass

BLOCK_ELEMENTS = 16384
CHECKPOINT_BLOCK_BYTES = 2 * BLOCK_ELEMENTS
LOADED_BLOCK_BYTES = 4 * BLOCK_ELEMENTS
MAX_SIMULTANEOUS_BLOCK_BYTES = 8 * LOADED_BLOCK_BYTES
MAX_HEADER_BYTES = 128 * 1024
MAX_KEYS = 2048
MAX_MODULES = 10000
MAX_DEPTH = 32
MAX_MISMATCHES_PER_KEY = 4
CHECKPOINTS = {
    "dit": {"bytes": 4787825604,
            "sha256": "3f6e0797fad420a39bd33979eb6e840e30989e34a3794e843d23b60ec6e422d7",
            "tensor_count": 677,
            "header_sha256": "f553aed252d8074892aea0474dd44f834ef583c56e92f6767f92adb8e2da9908"},
    "text": {"bytes": 1191586416,
             "sha256": "0437e45c94563b09e13cb7a64478fc406947a93cb34a7e05870fc8dcd48e23fd",
             "tensor_count": 310,
             "header_sha256": "61f0cd4e262a6899a646a2e72e8f034615358608c8bf24867bf65249cf40942b"},
}
MODEL_CLASSES = {
    "dit": "transformers_modules.acestep_hyphen_v15_hyphen_turbo.modeling_acestep_v15_turbo.AceStepConditionGenerationModel",
    "text": "transformers.models.qwen3.modeling_qwen3.Qwen3Model",
}


def require(value, message):
    if not value:
        raise ValueError(message)


def file_stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_nlink, getattr(info, "st_file_attributes", 0))


def ordinary(path, maximum):
    info = Path(path).lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not getattr(info, "st_file_attributes", 0) & 0x400
            and 0 <= info.st_size <= maximum,
            "The checkpoint must remain one ordinary unlinked bounded file.")
    return info


def checked_file_path(path):
    """Admit lexical directory spellings before resolving any component."""
    path = Path(path).absolute()
    for parent in (path.parent, *path.parent.parents):
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "The checkpoint parent must not be redirected.")
    return path


def unique_object(pairs):
    result = {}
    for name, value in pairs:
        require(name not in result, "Duplicate safetensors metadata key.")
        result[name] = value
    return result


def widen_finite_bf16(raw):
    """Exact little-endian BF16 -> float32 bit widening, without arithmetic."""
    require(type(raw) is bytes and len(raw) % 2 == 0
            and len(raw) <= CHECKPOINT_BLOCK_BYTES,
            "The original BF16 block exceeds its even byte bound.")
    high = raw[1::2]
    for token in (b"\x7f", b"\xff"):
        index = high.find(token)
        while index >= 0:
            require(not raw[2 * index] & 0x80,
                    "The original checkpoint contains a nonfinite BF16 value.")
            index = high.find(token, index + 1)
    result = bytearray(2 * len(raw))
    result[2::4] = raw[0::2]
    result[3::4] = high
    return bytes(result)


def full_file_hash(stream, path, expected, initial):
    require(file_stamp(os.fstat(stream.fileno())) == initial
            and file_stamp(ordinary(path, expected["bytes"])) == initial,
            "The held checkpoint identity changed before hashing.")
    stream.seek(0)
    digest, count = hashlib.sha256(), 0
    while block := stream.read(LOADED_BLOCK_BYTES):
        count += len(block)
        require(count <= expected["bytes"], "The held checkpoint grew.")
        digest.update(block)
    require(count == expected["bytes"] and digest.hexdigest() == expected["sha256"]
            and file_stamp(os.fstat(stream.fileno())) == initial
            and file_stamp(ordinary(path, expected["bytes"])) == initial,
            "The held original checkpoint bytes or identity changed.")
    return digest.hexdigest()


def read_header(stream, expected):
    stream.seek(0)
    raw_length = stream.read(8)
    require(len(raw_length) == 8, "The safetensors prefix is incomplete.")
    length = struct.unpack("<Q", raw_length)[0]
    require(2 <= length <= MAX_HEADER_BYTES and 8 + length <= expected["bytes"],
            "The inert checkpoint header exceeds its bound.")
    raw = stream.read(length)
    require(len(raw) == length and hashlib.sha256(raw).hexdigest() == expected["header_sha256"],
            "The independently admitted checkpoint header differs.")
    parsed = json.loads(raw, object_pairs_hook=unique_object)
    require(type(parsed) is dict and 1 <= len(parsed) <= MAX_KEYS + 1,
            "The inert checkpoint key count exceeds its bound.")
    rows, intervals = {}, []
    for name, item in parsed.items():
        if name == "__metadata__":
            require(type(item) is dict and all(type(k) is type(v) is str for k, v in item.items()),
                    "Unexpected original checkpoint metadata.")
            continue
        require(type(name) is str and 0 < len(name) <= 512 and type(item) is dict
                and set(item) == {"dtype", "shape", "data_offsets"}
                and item["dtype"] == "BF16",
                "Only the original BF16 checkpoint records are admitted.")
        shape, offsets = item["shape"], item["data_offsets"]
        require(type(shape) is list and len(shape) <= 8
                and all(type(n) is int and 0 <= n <= expected["bytes"] for n in shape)
                and type(offsets) is list and len(offsets) == 2
                and all(type(n) is int for n in offsets),
                "Invalid original checkpoint shape or range.")
        begin, end = offsets
        require(0 <= begin <= end <= expected["bytes"] - 8 - length
                and end - begin == math.prod(shape) * 2,
                "The checkpoint tensor range is not exact.")
        rows[name] = item
        intervals.append((begin, end))
    require(len(rows) == expected["tensor_count"] and len(rows) <= MAX_KEYS,
            "The original checkpoint tensor count differs.")
    cursor = 0
    for begin, end in sorted(intervals):
        require(begin == cursor, "Checkpoint tensor ranges overlap or leave gaps.")
        cursor = end
    require(cursor == expected["bytes"] - 8 - length,
            "The checkpoint payload has unexplained trailing bytes.")
    return rows, 8 + length


@dataclass(frozen=True)
class TorchView:
    """Hold a real registered tensor and its storage; do not call state hooks."""
    value: object
    torch: object
    storage: object

    @classmethod
    def create(cls, value, torch):
        require(type(value) in (torch.Tensor, torch.nn.Parameter),
                "Use a plain registered PyTorch tensor, without subclass hooks.")
        require(value.device.type == "cpu" and value.dtype == torch.float32
                and value.layout == torch.strided and value.is_contiguous()
                and sys.byteorder == "little",
                "Only the actually observed contiguous CPU float32 state is admitted.")
        storage = value.untyped_storage()
        result = cls(value, torch, storage)
        result.stamp()
        return result

    @property
    def shape(self):
        return tuple(self.value.shape)

    def stamp(self):
        value, storage = self.value, self.storage
        require(value.device.type == "cpu" and value.dtype == self.torch.float32
                and value.layout == self.torch.strided and value.is_contiguous()
                and value.element_size() == 4,
                "The held registered tensor geometry changed.")
        offset, count, address = value.storage_offset(), value.numel(), value.data_ptr()
        require(offset >= 0 and count >= 0 and (offset + count) * 4 <= storage.nbytes()
                and (count == 0 or address == storage.data_ptr() + offset * 4),
                "The held registered tensor storage changed.")
        return (id(value), tuple(value.shape), tuple(value.stride()), offset, count,
                address, storage.data_ptr(), storage.nbytes(), value._version,
                str(value.dtype), str(value.device), bool(value.requires_grad))

    def read(self, offset, length):
        require(type(offset) is int and type(length) is int and offset >= 0
                and length % 4 == 0 and offset % 4 == 0
                and 0 <= length <= LOADED_BLOCK_BYTES
                and offset + length <= math.prod(self.shape) * 4,
                "The loaded tensor block exceeds its declared range.")
        before = self.stamp()
        raw = ctypes.string_at(before[5] + offset, length) if length else b""
        require(self.stamp() == before and len(raw) == length,
                "The actual tensor changed during its bounded read.")
        return raw


def registered_views(model):
    import torch
    rows, modules, stack = {}, {}, [("", model, ())]
    while stack:
        prefix, module, ancestors = stack.pop()
        require(isinstance(module, torch.nn.Module) and id(module) not in ancestors
                and len(ancestors) <= MAX_DEPTH and len(modules) < MAX_MODULES
                and module.training is False,
                "The actual model tree is not bounded and in evaluation mode.")
        modules[prefix] = id(module)
        for kind, collection in (("parameter", module._parameters), ("buffer", module._buffers)):
            for name, value in collection.items():
                if value is None or (kind == "buffer" and name in module._non_persistent_buffers_set):
                    continue
                key = prefix + name
                require(key not in rows and len(rows) < MAX_KEYS,
                        "The actual registered tensor inventory is not exact.")
                rows[key] = TorchView.create(value, torch)
        for name, child in reversed(tuple(module._modules.items())):
            if child is not None:
                stack.append((prefix + name + ".", child, (*ancestors, id(module))))
    require(rows, "The actual model has no registered tensor values.")
    return rows, modules


def mismatch_samples(expected, actual, element_offset, remaining):
    """At most four coordinates per key; no unbounded Python value loop."""
    samples = []
    if not remaining:
        return samples
    for index in range(0, len(expected), 4):
        wanted, observed = expected[index:index + 4], actual[index:index + 4]
        if wanted != observed:
            samples.append({"element": element_offset + index // 4,
                            "expected_f32le": wanted.hex(), "actual_f32le": observed.hex()})
            if len(samples) == remaining:
                break
    return samples


def compare_checkpoint(path, expected, views):
    """Compare every payload value and re-read loaded state, using held bytes.

    This lower-level function admits small inert fixtures in source contracts.
    Native entry never takes caller-selected pins: compare_original_model()
    selects the independent fixed CHECKPOINTS record for the actual role.
    """
    require(type(expected) is dict and set(expected) ==
            {"bytes", "sha256", "tensor_count", "header_sha256"},
            "Use the complete independent checkpoint authority.")
    require(type(expected["bytes"]) is int and expected["bytes"] >= 10
            and type(expected["tensor_count"]) is int and 1 <= expected["tensor_count"] <= MAX_KEYS
            and all(type(expected[k]) is str and len(expected[k]) == 64
                    and all(c in "0123456789abcdef" for c in expected[k])
                    for k in ("sha256", "header_sha256")),
            "Invalid independent checkpoint authority.")
    path = checked_file_path(path)
    before = ordinary(path, expected["bytes"])
    require(before.st_size == expected["bytes"], "The original checkpoint size differs.")
    initial = file_stamp(before)
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
    result = {"schema": "resonance-acestep-loaded-values/1", "status": "FAIL",
              "checkpoint": dict(expected), "cast_rule": "FINITE_BF16_BITS_WIDENED_TO_F32LE",
              "maximum_block_bytes": LOADED_BLOCK_BYTES,
              "maximum_simultaneous_block_bytes": MAX_SIMULTANEOUS_BLOCK_BYTES,
              "model_state_changed": False, "loader_kwargs_changed": False,
              "generation": "NOT_RUN", "quality": "NOT_ATTESTED", "tensors": {}}
    with os.fdopen(fd, "rb", buffering=0) as stream:
        full_file_hash(stream, path, expected, initial)
        header, payload_start = read_header(stream, expected)
        require(set(header) == set(views), "Loaded and checkpoint keys are not exactly equal.")
        stamps = {name: view.stamp() for name, view in views.items()}
        for name, item in sorted(header.items()):
            view = views[name]
            require(tuple(item["shape"]) == tuple(view.shape),
                    "Loaded and checkpoint tensor shapes differ: " + name)
            begin, end = item["data_offsets"]
            stream.seek(payload_start + begin)
            checkpoint_hash = hashlib.sha256()
            expected_hash = hashlib.sha256()
            actual_hash = hashlib.sha256()
            different_blocks, samples, read = 0, [], 0
            while read < end - begin:
                raw = stream.read(min(CHECKPOINT_BLOCK_BYTES, end - begin - read))
                require(raw and len(raw) % 2 == 0, "The held checkpoint tensor ended early.")
                widened = widen_finite_bf16(raw)
                actual = view.read(2 * read, 2 * len(raw))
                require(type(actual) is bytes and len(actual) == len(widened),
                        "The real loaded tensor block is incomplete.")
                checkpoint_hash.update(raw)
                expected_hash.update(widened)
                actual_hash.update(actual)
                if widened != actual:
                    different_blocks += 1
                    samples.extend(mismatch_samples(widened, actual, read // 2,
                                                   MAX_MISMATCHES_PER_KEY - len(samples)))
                read += len(raw)
            require(view.stamp() == stamps[name], "A loaded tensor identity or version changed: " + name)
            result["tensors"][name] = {
                "shape": item["shape"], "elements": math.prod(item["shape"]),
                "checkpoint_bf16_sha256": checkpoint_hash.hexdigest(),
                "expected_f32_sha256": expected_hash.hexdigest(),
                "loaded_f32_sha256": actual_hash.hexdigest(),
                "equal": different_blocks == 0, "different_blocks": different_blocks,
                "first_mismatches": samples}
        # Re-read all loaded values after the first complete comparison; keep the
        # same held view/storage and refuse any version or byte change.
        for name, view in sorted(views.items()):
            require(view.stamp() == stamps[name], "A loaded tensor changed before final re-read: " + name)
            digest, size = hashlib.sha256(), math.prod(view.shape) * 4
            for offset in range(0, size, LOADED_BLOCK_BYTES):
                digest.update(view.read(offset, min(LOADED_BLOCK_BYTES, size - offset)))
            require(view.stamp() == stamps[name]
                    and digest.hexdigest() == result["tensors"][name]["loaded_f32_sha256"],
                    "A loaded tensor changed across the complete comparison: " + name)
        full_file_hash(stream, path, expected, initial)
    result["loaded_state_unchanged"] = True
    result["checkpoint_unchanged"] = True
    result["tensor_count"] = len(result["tensors"])
    result["matching_tensors"] = sum(row["equal"] for row in result["tensors"].values())
    result["value_identity"] = "EXACT" if result["matching_tensors"] == result["tensor_count"] else "MISMATCH"
    result["status"] = "OBSERVED"
    return result



def storage_alias_groups(views):
    """Describe logical aliases without leaking addresses or dropping any key."""
    groups = {}
    for name, view in sorted(views.items()):
        stamp = view.stamp()
        address, size = view.storage.data_ptr(), view.storage.nbytes()
        if size:
            groups.setdefault((address, size), []).append({
                "key": name, "byte_offset": stamp[3] * 4, "bytes": stamp[4] * 4})
    return [{"keys": [row["key"] for row in rows], "regions": rows}
            for rows in groups.values() if len(rows) > 1]


def compare_original_model(role, model, checkpoint):
    """The native entry: independent original pins and exact original class."""
    require(role in CHECKPOINTS, "Only the original DiT/text roles are admitted.")
    require(type(model).__module__ + "." + type(model).__qualname__ == MODEL_CLASSES[role],
            "The observed native model is not the original admitted class.")
    views, modules = registered_views(model)
    initial = {name: view.stamp() for name, view in views.items()}
    result = compare_checkpoint(checkpoint, CHECKPOINTS[role], views)
    after, after_modules = registered_views(model)
    require(modules == after_modules and set(views) == set(after)
            and all(views[name].stamp() == after[name].stamp() == initial[name] for name in views),
            "The registered original model or storage was replaced.")
    result["storage_alias_groups"] = storage_alias_groups(views)
    result["role"] = role
    result["class"] = MODEL_CLASSES[role]
    return result
