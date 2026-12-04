"""Inert GGUF v3 observation after caller-owned whole-file authentication.

The parser reads metadata and the complete tensor directory. It never reads
tensor payloads for computation, changes token roles, imports a model runtime or
evaluates an embedded template. Type layouts are pinned to llama.cpp b6099
25726898e855ec6dffba227f2233a63c57184036.
"""
from __future__ import annotations

from hashlib import sha256
import json
import math
import re
import struct

MAX_HEADER = 64 * 1024**2
MAX_STRING = 512 * 1024
MAX_KEYS = 512
MAX_ARRAY = 400_000
MAX_TENSORS = 8192
MAX_FILE = 10 * 1024**3
MAX_REPORT = 8 * 1024**2
FORMATS = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i",
           6: "f", 7: "B", 10: "Q", 11: "q", 12: "d"}
# (name, elements per block, storage bytes per block). Removed IDs stay absent.
# ggml.h enum; ggml.c type_traits and ggml_row_size; ggml-common.h static_asserts.
LAYOUTS = {
    0: ("f32", 1, 4), 1: ("f16", 1, 2),
    2: ("q4_0", 32, 18), 3: ("q4_1", 32, 20),
    6: ("q5_0", 32, 22), 7: ("q5_1", 32, 24),
    8: ("q8_0", 32, 34), 9: ("q8_1", 32, 36),
    10: ("q2_K", 256, 84), 11: ("q3_K", 256, 110),
    12: ("q4_K", 256, 144), 13: ("q5_K", 256, 176),
    14: ("q6_K", 256, 210), 15: ("q8_K", 256, 292),
    16: ("iq2_xxs", 256, 66), 17: ("iq2_xs", 256, 74),
    18: ("iq3_xxs", 256, 98), 19: ("iq1_s", 256, 50),
    20: ("iq4_nl", 32, 18), 21: ("iq3_s", 256, 110),
    22: ("iq2_s", 256, 82), 23: ("iq4_xs", 256, 136),
    24: ("i8", 1, 1), 25: ("i16", 1, 2), 26: ("i32", 1, 4),
    27: ("i64", 1, 8), 28: ("f64", 1, 8), 29: ("iq1_m", 256, 56),
    30: ("bf16", 1, 2), 34: ("tq1_0", 256, 54),
    35: ("tq2_0", 256, 66), 39: ("mxfp4", 32, 17),
}
SPECIAL_IDS = tuple(range(127957, 128166))
ROLE_NAMES = ("bos", "eos", "eot", "eom", "padding", "seperator",
              "fim_pad", "fim_rep", "fim_sep")
UPSTREAM = {
    "commit": "25726898e855ec6dffba227f2233a63c57184036",
    "ggml/include/ggml.h": "2f06e1e39b225a022f0d4e813844d1326503ee13",
    "ggml/src/ggml.c": "55a76f8248c09a85b6f5c82ae3376f47750220d8",
    "ggml/src/ggml-common.h": "93ab7ea446e26a33550a323f4c4d14d8266a3293",
    "ggml/src/gguf.cpp": "53504399c57f429d6dfdcc0488350d9379ef4926",
}


def require(value, message):
    if not value:
        raise ValueError(message)


def encode(value):
    # Same scalar JSONL encoding as the retained Hy-MT2 observation.
    return json.dumps(value, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def retain(first, later, label):
    if first is None:
        return later
    if later is not first:
        try:
            notes = getattr(first, "__notes__", ())
            if isinstance(notes, (list, tuple)) and len(notes) < 32:
                first.add_note(label + ": " + type(later).__name__ + ": " + str(later))
        except BaseException:
            pass
    return first


class Reader:
    def __init__(self, stream, file_size, cancelled):
        require(type(file_size) is int and 24 <= file_size <= MAX_FILE,
                "The authenticated GGUF file size is outside its unchanged allowance.")
        self.stream, self.size, self.cancelled = stream, file_size, cancelled
        self.position, self.raw_hash, self.tap = 0, sha256(), None
        stream.seek(0)

    def read(self, length):
        if self.cancelled():
            raise InterruptedError("Inert GGUF observation cancelled.")
        require(type(length) is int and length >= 0
                and self.position + length <= min(self.size, MAX_HEADER),
                "GGUF metadata exceeds the authenticated file/header bound.")
        raw = self.stream.read(length)
        require(type(raw) is bytes and len(raw) == length, "Truncated GGUF metadata.")
        self.position += length
        self.raw_hash.update(raw)
        if self.tap is not None:
            self.tap.update(raw)
        return raw

    def number(self, code):
        return struct.unpack("<" + code, self.read(struct.calcsize("<" + code)))[0]

    def string(self, maximum=MAX_STRING):
        length = self.number("Q")
        require(length <= maximum, "An inert GGUF string exceeds its byte allowance.")
        try:
            return self.read(length).decode("utf-8", errors="strict")
        except UnicodeError as error:
            raise ValueError("GGUF metadata contains invalid UTF-8.") from error

    def scalar(self, kind):
        if kind == 8:
            return self.string()
        require(kind in FORMATS, "Unsupported GGUF scalar type.")
        value = self.number(FORMATS[kind])
        if kind == 7:
            require(value in (0, 1), "Noncanonical GGUF boolean.")
            return bool(value)
        require(kind not in (6, 12) or math.isfinite(value), "Nonfinite GGUF metadata.")
        return value


def _inspect(stream, file_size, cancelled):
    reader = Reader(stream, file_size, cancelled)
    require(reader.read(4) == b"GGUF" and reader.number("I") == 3,
            "Require little-endian GGUF v3 metadata.")
    tensor_count, metadata_count = reader.number("Q"), reader.number("Q")
    require(0 < tensor_count <= MAX_TENSORS and 0 < metadata_count <= MAX_KEYS,
            "The metadata/tensor inventory exceeds its unchanged allowance.")
    metadata, scalar_types, arrays = {}, {}, {}
    vocabulary, token_types = None, None
    for _ in range(metadata_count):
        key = reader.string(256)
        require(key and "\x00" not in key and key not in metadata and key not in arrays,
                "Duplicate or invalid GGUF metadata key.")
        kind = reader.number("I")
        if kind != 9:
            metadata[key], scalar_types[key] = reader.scalar(kind), kind
            continue
        element, length = reader.number("I"), reader.number("Q")
        require(element in (*FORMATS, 8) and length <= MAX_ARRAY,
                "Unsupported nested or oversized GGUF metadata array.")
        if key in ("tokenizer.ggml.tokens", "tokenizer.ggml.merges"):
            require(element == 8, "Vocabulary/merge metadata must be a string array.")
        if key == "tokenizer.ggml.token_type":
            require(element in (4, 5), "Token-type metadata must be an integer array.")
        values = [] if key in ("tokenizer.ggml.tokens", "tokenizer.ggml.token_type") else None
        canonical, raw = sha256(), sha256()
        start = reader.position
        reader.tap = raw
        try:
            for _ in range(length):
                value = reader.scalar(element)
                canonical.update(encode(value))
                canonical.update(b"\n")
                if values is not None:
                    values.append(value)
        finally:
            reader.tap = None
        arrays[key] = dict(element_type=element, count=length,
            observed_jsonl_sha256=canonical.hexdigest(), raw_values_offset=start,
            raw_values_bytes=reader.position - start, raw_values_sha256=raw.hexdigest())
        if key == "tokenizer.ggml.tokens":
            vocabulary = values
        elif key == "tokenizer.ggml.token_type":
            token_types = values

    directory_start, names, raw_rows, rows = reader.position, set(), [], []
    for index in range(tensor_count):
        name, dimensions = reader.string(256), reader.number("I")
        require(name and "\x00" not in name and name not in names and 1 <= dimensions <= 4,
                "Invalid GGUF tensor directory name or dimensionality.")
        names.add(name)
        shape = [reader.number("Q") for _ in range(dimensions)]
        kind, offset = reader.number("I"), reader.number("Q")
        require(all(0 < axis <= 2**32 for axis in shape) and offset < file_size,
                "A GGUF tensor shape or offset exceeds the authenticated file.")
        require(kind in LAYOUTS, "The tensor type has no supported pinned b6099 storage layout.")
        type_name, block, block_bytes = LAYOUTS[kind]
        require(shape[0] % block == 0, "The tensor row is not divisible by its type block size.")
        elements = math.prod(shape)
        storage = shape[0] // block * block_bytes * math.prod(shape[1:])
        require(elements < 2**63 and 0 < storage <= file_size,
                "A tensor's complete storage size exceeds the authenticated file.")
        raw_rows.append(dict(name=name, shape=shape, type=kind, offset=offset))
        rows.append(dict(index=index, name=name, type=kind, type_name=type_name,
            dimensions=shape, elements=elements, block_elements=block, block_bytes=block_bytes,
            offset=offset, storage_bytes=storage))

    directory_end = reader.position
    alignment = metadata.get("general.alignment", 32)
    require(type(alignment) is int and 1 <= alignment <= 4096
            and alignment & (alignment - 1) == 0, "Invalid GGUF alignment.")
    data_start = (directory_end + alignment - 1) // alignment * alignment
    require(data_start < file_size, "The GGUF header leaves no authenticated tensor payload.")
    padding = reader.read(data_start - directory_end)
    expected_offset, by_type = 0, {}
    for row in rows:
        storage = row["storage_bytes"]
        padded = (storage + alignment - 1) // alignment * alignment
        require(row["offset"] % alignment == 0
                and data_start + row["offset"] + padded <= file_size,
                "A complete aligned tensor extent exceeds the authenticated payload.")
        row.update(absolute_offset=data_start + row["offset"], padded_bytes=padded,
                   alignment_padding_bytes=padded - storage,
                   b6099_expected_offset=expected_offset,
                   b6099_contiguous_offset=(row["offset"] == expected_offset))
        expected_offset += padded
        item = by_type.setdefault(row["type_name"],
            dict(type=row["type"], tensors=0, elements=0, storage_bytes=0, padded_bytes=0))
        item["tensors"] += 1
        item["elements"] += row["elements"]
        item["storage_bytes"] += storage
        item["padded_bytes"] += padded

    ordered, end, gaps = sorted(rows, key=lambda row: row["offset"]), 0, []
    for row in ordered:
        require(row["offset"] >= end, "Authenticated tensor extents overlap or alias.")
        if row["offset"] != end:
            gaps.append(dict(offset=end, bytes=row["offset"] - end))
        end = row["offset"] + row["padded_bytes"]
    trailing = file_size - data_start - end
    require(trailing >= 0, "The complete tensor layout exceeds the authenticated file.")
    storage_total = sum(row["storage_bytes"] for row in rows)
    alignment_total = sum(row["alignment_padding_bytes"] for row in rows)
    gaps_total = sum(row["bytes"] for row in gaps)
    require(data_start + storage_total + alignment_total + gaps_total + trailing == file_size,
            "Whole-file byte accounting is inconsistent.")

    vocabulary = [] if vocabulary is None else vocabulary
    require(token_types is None or len(token_types) == len(vocabulary),
            "The actual vocabulary/token-type array lengths differ.")
    def token_row(token):
        return dict(id=token,
            piece=vocabulary[token] if type(token) is int and 0 <= token < len(vocabulary) else None,
            token_type=token_types[token] if token_types is not None
                and type(token) is int and 0 <= token < len(token_types) else None)
    roles = {}
    for role in ROLE_NAMES:
        key = "tokenizer.ggml." + role + "_token_id"
        roles[role] = (dict(declaration="DECLARED", **token_row(metadata[key]),
                           scalar_type=scalar_types[key]) if key in metadata
                       else dict(declaration="ABSENT"))
    special = [token_row(token) for token in SPECIAL_IDS]
    template = metadata.get("tokenizer.chat_template")
    result = dict(schema="resonance-hymt3-inert-gguf-observation/1",
        file_bytes=file_size, gguf_version=3, architecture=metadata.get("general.architecture"),
        metadata_count=metadata_count, metadata=metadata, scalar_types=scalar_types, arrays=arrays,
        vocabulary_size=len(vocabulary), all209_control_observations=special,
        declared_runtime_roles=roles, native_effective_eog="NOT_OBSERVED",
        role_overrides=[], header_rewritten=False,
        tensor_count=tensor_count, tensor_directory=rows,
        tensor_directory_sha256=sha256(encode(raw_rows)).hexdigest(),
        tensor_directory_hash_encoding="Hy-MT2-compatible ordered name/shape/type/offset compact UTF-8 JSON",
        tensor_directory_offset=directory_start, tensor_directory_end=directory_end,
        metadata_bytes=data_start, header_sha256=reader.raw_hash.hexdigest(),
        alignment=alignment, header_alignment_padding_bytes=len(padding),
        header_alignment_padding_sha256=sha256(padding).hexdigest(),
        byte_accounting=dict(file_bytes=file_size, header_bytes=data_start,
            tensor_storage_bytes=storage_total, tensor_alignment_padding_bytes=alignment_total,
            inter_tensor_gap_bytes=gaps_total, inter_tensor_gaps=gaps,
            trailing_bytes=trailing, reconciled=True),
        b6099_contiguous_directory=all(row["b6099_contiguous_offset"] for row in rows),
        tensor_types=by_type,
        qk_norm_tensors=sorted(name for name in names
            if re.fullmatch(r"blk\.[0-9]+\.attn_[qk]_norm\.weight", name)),
        kv_tensors=sorted(name for name in names
            if re.fullmatch(r"blk\.[0-9]+\.attn_[kv]\.weight", name)),
        output_weight_declared="output.weight" in names,
        token_embedding_declared="token_embd.weight" in names,
        embedded_template_sha256=sha256(template.encode("utf-8")).hexdigest()
            if type(template) is str else None,
        storage_layout_authority=UPSTREAM,
        embedded_template_execution="NEVER", tensor_execution="NOT_RUN",
        runtime_compatibility="NOT_ESTABLISHED", quality="NOT_ACCEPTED")
    require(len(encode(result)) <= MAX_REPORT, "The full inert observation exceeds its fixed output bound.")
    return result


def inspect(stream, file_size, *, cancelled=lambda: False):
    """The caller must authenticate and retain this same reader before calling."""
    first, result = None, None
    try:
        result = _inspect(stream, file_size, cancelled)
    except BaseException as error:
        first = error
    try:
        stream.seek(0)
    except BaseException as error:
        first = retain(first, error, "Borrowed GGUF reader rewind")
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    return result


def compare_prior(current, prior, *, prior_file_bytes):
    """Compare only observations actually retained by the historical parser."""
    require(type(prior) is dict and prior.get("schema") == "res09-hymt2-gguf-observation/1"
            and type(prior.get("tensor_count")) is int
            and type(prior.get("metadata_bytes")) is int
            and type(prior_file_bytes) is int,
            "The original Hy-MT2 metadata authority is invalid.")
    previous_arrays = prior.get("arrays", {})
    array_comparison = {}
    for key in sorted(set(previous_arrays) | set(current["arrays"])):
        old, new = previous_arrays.get(key), current["arrays"].get(key)
        observed_new = None if new is None else {k: new[k] for k in
            ("element_type", "count", "observed_jsonl_sha256")}
        array_comparison[key] = dict(previous=old, current=observed_new,
                                    exact_observation_equal=(old == observed_new))
    old_meta, new_meta = prior.get("metadata", {}), current["metadata"]
    scalar_changes = {key: dict(previous_present=key in old_meta, previous=old_meta.get(key),
                               current_present=key in new_meta, current=new_meta.get(key))
                      for key in sorted(set(old_meta) | set(new_meta))
                      if key not in old_meta or key not in new_meta
                      or type(old_meta[key]) is not type(new_meta[key]) or old_meta[key] != new_meta[key]}
    return dict(schema="resonance-hymt3-prior-gguf-observation-comparison/1",
        previous_model_bytes=prior_file_bytes, current_model_bytes=current["file_bytes"],
        file_size_difference_bytes=current["file_bytes"] - prior_file_bytes,
        previous_header_bytes=prior["metadata_bytes"], current_header_bytes=current["metadata_bytes"],
        header_size_difference_bytes=current["metadata_bytes"] - prior["metadata_bytes"],
        previous_tensor_count=prior["tensor_count"], current_tensor_count=current["tensor_count"],
        previous_tensor_directory_sha256=prior.get("tensor_directory_sha256"),
        current_tensor_directory_sha256=current["tensor_directory_sha256"],
        directory_digest_equal=(prior.get("tensor_directory_sha256") == current["tensor_directory_sha256"]),
        retained_subset_comparison={key: dict(previous=prior.get(key), current=current[key],
            equal=(prior.get(key) == current[key])) for key in ("qk_norm_tensors", "kv_tensors")},
        scalar_changes=scalar_changes, arrays=array_comparison,
        previous_full_tensor_directory="NOT_RETAINED",
        per_tensor_old_new_comparison="NOT_AVAILABLE_FROM_RETAINED_OLD_ORIGINAL",
        current_complete_byte_accounting=current["byte_accounting"],
        size_difference_cause="REQUIRES_ROOT_REVIEW_OF_ACTUAL_NEW_LAYOUT_AND_LIMITED_OLD_OBSERVATIONS",
        native_execution="NOT_RUN", quality="NOT_ACCEPTED")
