"""Passively inspect one pinned ACE silence tensor; never load pickle or model code."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import sha1, sha256
import io
import json
import math
import os
from pathlib import Path
import pickletools
import re
import stat
import struct
import sys
import time
import unittest
import urllib.parse
import urllib.request
import zipfile

BASE_SHA = "17026623a190cbe0f4fb8dcda0f34974343f0b83"
PRODUCT_SHA = "0eb9fa05721885e83b79dd007ed70ddc49909e71"
UPSTREAM_SHA = "ca1e85fe9430179831e6bc6be790c332190a3866"
MODEL_SHA = "19671f406d603126926c1b7e2adc169acbcade22"
INPUT_BLOB = "a8f2676d9368fabef8f0d921cc4f8ea2815104a7"
WORKER_SHA = "5864d427eb048914ef46386c2e5b9ce6214326d566c2f56a394f0b2be1fd5d75"
REFERENCE_SHA = "09467ed8f3a13ac6e17d59f47520082f8d312893f216204f0337eff2ae1f3e88"
REFERENCE_SIZE = 64466
PREDICTED_SHA = "50691e775f914ba06d4c17890a41c7f6f4158628440890d230d5d37b27c0427e"
SILENCE_SHA = "a778e9dd942f5e8b2c09c55370782d318834432b03dabbcdf70e6ed49ad6358b"
SILENCE_SIZE = 3841215
SILENCE_PATH = "acestep-v15-turbo/silence_latent.pt"
SILENCE_URL = (
    "https://huggingface.co/ACE-Music/Ace-Step1.5/resolve/"
    + MODEL_SHA + "/" + SILENCE_PATH + "?download=true"
)
SOURCE_RULES = {
    "acestep/core/generation/handler/init_service_loader.py":
        "040c5ce114c7c25b03e3d1b0a3afa15e8eb1cc35",
    "acestep/core/generation/handler/conditioning_target.py":
        "4446b2897e818c8f3ac55b1b152035a41720a6aa",
}
MAX_ARCHIVE = 4 * 1024**2
MAX_STORAGE = 4 * 1024**2
MAX_MEMBERS = 16
MAX_PICKLE = 32768
MAX_OPCODES = 256
FRAMES = 250
CHANNELS = 64
MARK = object()
EMPTY_HOOKS = object()


@dataclass(frozen=True)
class GlobalRef:
    module: str
    name: str


@dataclass(frozen=True)
class StorageRef:
    key: str
    count: int


@dataclass(frozen=True)
class TensorRef:
    storage: StorageRef
    offset: int
    shape: tuple
    strides: tuple


REBUILD = GlobalRef("torch._utils", "_rebuild_tensor_v2")
FLOAT = GlobalRef("torch", "FloatStorage")
ORDERED = GlobalRef("collections", "OrderedDict")
ALLOWED_GLOBALS = {REBUILD, FLOAT, ORDERED}


def digest(raw):
    return sha256(raw).hexdigest()


def git_blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def identity(value):
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns,
            value.st_ctime_ns)


def ordinary_bytes(path, maximum):
    path = Path(path)
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or getattr(before, "st_file_attributes", 0) & 1024
            or not 0 <= before.st_size <= maximum):
        raise ValueError("Use a bounded ordinary single-link input.")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as stream:
        held = os.fstat(stream.fileno())
        raw = stream.read(maximum + 1)
        after = os.fstat(stream.fileno())
    current = path.lstat()
    if not (identity(before) == identity(held) == identity(after) == identity(current)):
        raise ValueError("The held input changed.")
    if held.st_nlink != 1 or len(raw) != before.st_size:
        raise ValueError("The held input has an alias or changed length.")
    return raw


def checked_bytes(raw, size, expected):
    if len(raw) != size or digest(raw) != expected:
        raise ValueError("The independently pinned complete bytes do not match.")
    return raw


def opcode_rows(raw):
    if not raw or len(raw) > MAX_PICKLE:
        raise ValueError("The passive pickle description exceeds its bound.")
    rows = []
    for op, argument, position in pickletools.genops(raw):
        if len(rows) >= MAX_OPCODES:
            raise ValueError("Too many passive pickle opcodes.")
        rows.append((op.name, argument, position))
    if not rows or rows[-1][0] != "STOP" or rows[-1][2] != len(raw) - 1:
        raise ValueError("The bounded pickle must end exactly at STOP.")
    return rows


def tensor_description(raw):
    """Interpret only inert tensor metadata tokens. REDUCE never calls anything."""
    stack, memo = [], {}
    protocol_seen = False
    storage_count = 0
    rebuilt = 0
    for index, (name, arg, position) in enumerate(opcode_rows(raw)):
        if name == "PROTO":
            if index or arg not in (2, 3, 4, 5):
                raise ValueError("Use one initial supported protocol token.")
            protocol_seen = True
        elif not protocol_seen:
            raise ValueError("An explicit protocol token is required.")
        elif name == "FRAME":
            if type(arg) is not int or not 0 <= arg <= len(raw) - position - 9:
                raise ValueError("The passive frame exceeds the held bytes.")
        elif name == "GLOBAL":
            parts = arg.split(" ")
            if len(parts) != 2:
                raise ValueError("Malformed inert global name.")
            value = GlobalRef(*parts)
            if value not in ALLOWED_GLOBALS:
                raise ValueError("An unapproved callable name is never imported.")
            stack.append(value)
        elif name == "STACK_GLOBAL":
            if len(stack) < 2:
                raise ValueError("Truncated inert global.")
            name_value, module = stack.pop(), stack.pop()
            if type(module) is not str or type(name_value) is not str:
                raise ValueError("Inert global identifiers must be text.")
            value = GlobalRef(module, name_value)
            if value not in ALLOWED_GLOBALS:
                raise ValueError("An unapproved callable name is never imported.")
            stack.append(value)
        elif name in ("BINUNICODE", "SHORT_BINUNICODE", "BINUNICODE8"):
            if type(arg) is not str or len(arg) > 128 or not arg.isascii():
                raise ValueError("Metadata text exceeds the ASCII bound.")
            stack.append(arg)
        elif name in ("BININT", "BININT1", "BININT2", "LONG1", "LONG4"):
            if type(arg) is not int or not 0 <= arg <= MAX_STORAGE:
                raise ValueError("Metadata integer exceeds the storage bound.")
            stack.append(arg)
        elif name in ("NEWTRUE", "NEWFALSE"):
            stack.append(name == "NEWTRUE")
        elif name == "NONE":
            stack.append(None)
        elif name == "MARK":
            stack.append(MARK)
        elif name == "EMPTY_TUPLE":
            stack.append(())
        elif name == "TUPLE":
            try:
                start = len(stack) - 1 - stack[::-1].index(MARK)
            except ValueError as error:
                raise ValueError("Missing tuple mark.") from error
            values = tuple(stack[start + 1:])
            if len(values) > 8:
                raise ValueError("A tensor tuple exceeds its fixed field bound.")
            stack[start:] = [values]
        elif name in ("TUPLE1", "TUPLE2", "TUPLE3"):
            count = int(name[-1])
            if len(stack) < count or any(v is MARK for v in stack[-count:]):
                raise ValueError("Truncated fixed tuple.")
            values = tuple(stack[-count:])
            stack[-count:] = [values]
        elif name in ("BINPUT", "LONG_BINPUT", "MEMOIZE"):
            key = len(memo) if name == "MEMOIZE" else arg
            if (not stack or type(key) is not int or not 0 <= key < 64
                    or key in memo or stack[-1] is MARK):
                raise ValueError("The bounded memo is ambiguous.")
            memo[key] = stack[-1]
        elif name in ("BINGET", "LONG_BINGET"):
            if arg not in memo:
                raise ValueError("Unknown bounded memo reference.")
            stack.append(memo[arg])
        elif name == "BINPERSID":
            if not stack:
                raise ValueError("Missing storage description.")
            value = stack.pop()
            if (type(value) is not tuple or len(value) != 5
                    or value[:4] != ("storage", FLOAT, "0", "cpu")
                    or type(value[4]) is not int
                    or not 1 <= value[4] <= MAX_STORAGE // 4):
                raise ValueError("Only one CPU float32 storage description is admitted.")
            storage_count += 1
            if storage_count != 1:
                raise ValueError("Only one independently bounded storage is admitted.")
            stack.append(StorageRef("0", value[4]))
        elif name == "REDUCE":
            if len(stack) < 2:
                raise ValueError("Truncated inert reducer description.")
            args, target = stack.pop(), stack.pop()
            if target == ORDERED and args == ():
                stack.append(EMPTY_HOOKS)
            elif target == REBUILD and type(args) is tuple and len(args) == 6:
                storage, offset, shape, strides, requires_grad, hooks = args
                if (not isinstance(storage, StorageRef) or type(offset) is not int
                        or offset != 0 or requires_grad is not False or hooks is not EMPTY_HOOKS
                        or type(shape) is not tuple or type(strides) is not tuple
                        or len(shape) != 3 or len(strides) != 3
                        or any(type(v) is not int for v in shape + strides)):
                    raise ValueError("Use only the exact inert contiguous tensor fields.")
                batch, channels, frames = shape
                if (batch != 1 or channels != CHANNELS or not FRAMES <= frames <= 16384
                        or storage.count != batch * channels * frames
                        or strides != (channels * frames, frames, 1)):
                    raise ValueError("The stored tensor is not the bounded BCT float32 layout.")
                rebuilt += 1
                if rebuilt != 1:
                    raise ValueError("Only one inert tensor can be described.")
                stack.append(TensorRef(storage, offset, shape, strides))
            else:
                raise ValueError("No callable or arbitrary reducer is executed.")
        elif name == "STOP":
            if len(stack) != 1 or not isinstance(stack[0], TensorRef) or rebuilt != 1:
                raise ValueError("The passive stream did not describe one tensor.")
            return stack[0]
        else:
            raise ValueError("Unsupported passive metadata opcode: " + name)
        if len(stack) > 32 or len(memo) > 64:
            raise ValueError("Passive metadata exceeded its stack or memo bound.")
    raise ValueError("No complete passive tensor description.")


def member_key(info):
    name = info.orig_filename
    if (name != info.filename or not name.isascii() or len(name) > 180
            or "\\" in name or "\0" in name or ":" in name or name.startswith("/")
            or info.is_dir() or info.flag_bits & 1
            or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
        raise ValueError("Use only unambiguous ordinary bounded ZIP members.")
    parts = name.split("/")
    if any(not part or part in (".", "..") for part in parts) or len(parts) > 3:
        raise ValueError("The archive member has an alias or escaping path.")
    mode = (info.external_attr >> 16) & 0xffff
    if stat.S_IFMT(mode) not in (0, stat.S_IFREG):
        raise ValueError("An archive link or special member is not admitted.")
    if info.file_size > MAX_STORAGE or info.compress_size > MAX_ARCHIVE:
        raise ValueError("The archive member exceeds its byte bound.")
    return name


def archive_parts(raw):
    if not raw or len(raw) > MAX_ARCHIVE:
        raise ValueError("The held archive exceeds its fixed byte bound.")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        infos = archive.infolist()
        if not 1 <= len(infos) <= MAX_MEMBERS:
            raise ValueError("The archive inventory exceeds its member bound.")
        named, aliases = {}, set()
        total = 0
        for info in infos:
            name = member_key(info)
            if name.casefold() in aliases:
                raise ValueError("Duplicate or case-aliased archive member.")
            aliases.add(name.casefold())
            named[name] = info
            total += info.file_size
        if total > MAX_STORAGE + MAX_PICKLE + 4096:
            raise ValueError("The complete uncompressed inventory exceeds its bound.")
        prefixes = {name.split("/")[0] for name in named}
        if len(prefixes) != 1:
            raise ValueError("Use one exact serialization root.")
        prefix = prefixes.pop() + "/"
        rows = {name[len(prefix):]: info for name, info in named.items()}
        required = {"data.pkl", "data/0", "byteorder", "version"}
        optional = {".data/serialization_id", ".format_version", ".storage_alignment"}
        if not required <= rows.keys() or not rows.keys() <= required | optional:
            raise ValueError("The archive does not have one fixed tensor closure.")
        if rows["data.pkl"].file_size > MAX_PICKLE:
            raise ValueError("Passive metadata exceeds its bound.")
        for name, info in rows.items():
            if name not in ("data.pkl", "data/0") and info.file_size > 128:
                raise ValueError("Serialization text exceeds its bound.")
        payloads, inventory = {}, []
        for name, info in sorted(rows.items()):
            with archive.open(info, "r") as stream:
                value = stream.read(info.file_size + 1)
                if len(value) != info.file_size or stream.read(1):
                    raise ValueError("The held member length changed.")
            payloads[name] = value
            inventory.append({"name": prefix + name, "bytes": len(value), "sha256": digest(value)})
        if payloads["byteorder"] != b"little" or payloads["version"].strip() != b"3":
            raise ValueError("Use only the original little-endian version-3 storage.")
        for name in optional & payloads.keys():
            if not re.fullmatch(rb"[0-9]+\n?", payloads[name]):
                raise ValueError("Serialization metadata must be bounded numeric text.")
        return payloads, inventory


def passive_slice(payloads):
    description = tensor_description(payloads["data.pkl"])
    storage = payloads["data/0"]
    if len(storage) != description.storage.count * 4:
        raise ValueError("The described storage byte length is not exact.")
    # Reproduce only original transpose(1, 2), then [0, :250, :] into contiguous BTC.
    # No import, unpickling, tensor constructor, model, or decoder is called.
    frames = description.shape[2]
    output = bytearray(FRAMES * CHANNELS * 4)
    for frame in range(FRAMES):
        for channel in range(CHANNELS):
            source = 4 * (channel * frames + frame)
            target = 4 * (frame * CHANNELS + channel)
            output[target:target + 4] = storage[source:source + 4]
    return description, bytes(output)


def vector_statistics(values):
    if not values or not all(math.isfinite(value) for value in values):
        raise ValueError("The observed slice must contain finite float32 values.")
    mean = math.fsum(values) / len(values)
    return {"elements": len(values), "minimum": min(values), "maximum": max(values),
        "mean": mean, "rms": math.sqrt(math.fsum(v * v for v in values) / len(values)),
        "ac_rms": math.sqrt(math.fsum((v - mean)**2 for v in values) / len(values)),
        "peak": max(abs(v) for v in values), "nonzero_elements": sum(v != 0 for v in values)}


def slice_statistics(raw):
    if len(raw) != FRAMES * CHANNELS * 4:
        raise ValueError("The observed BTC slice has the wrong geometry.")
    values = [item[0] for item in struct.iter_unpack("<f", raw)]
    return {"shape": [1, FRAMES, CHANNELS], "layout": "BTC", "dtype": "float32",
        "bytes": len(raw), "sha256": digest(raw), "overall": vector_statistics(values),
        "per_channel": [vector_statistics(values[channel::CHANNELS])
                        for channel in range(CHANNELS)]}


def comparison(observed, predicted):
    if (predicted.get("shape") != [1, FRAMES, CHANNELS]
            or observed.get("shape") != [1, FRAMES, CHANNELS]
            or len(predicted.get("per_channel", [])) != CHANNELS
            or len(observed.get("per_channel", [])) != CHANNELS):
        raise ValueError("Compare only the same exact channel/time geometry.")
    rows = []
    for channel, (original, reference) in enumerate(zip(predicted["per_channel"], observed["per_channel"])):
        row = {"channel": channel}
        for key in ("mean", "rms", "ac_rms"):
            left, right = original[key], reference[key]
            if not all(type(v) in (int, float) and math.isfinite(v) for v in (left, right)):
                raise ValueError("Only finite actually retained statistics are compared.")
            row["predicted_minus_silence_" + key] = left - right
        rows.append(row)
    return {"exact_contiguous_slice_bytes_equal": observed["sha256"] == predicted["sha256"],
        "predicted_sha256": predicted["sha256"], "silence_slice_sha256": observed["sha256"],
        "channel_statistic_differences": rows,
        "channel_mean_vector_rmse": math.sqrt(math.fsum(
            row["predicted_minus_silence_mean"]**2 for row in rows) / CHANNELS),
        "channel_ac_rms_vector_rmse": math.sqrt(math.fsum(
            row["predicted_minus_silence_ac_rms"]**2 for row in rows) / CHANNELS),
        "limits": "Statistics-vector differences are not samplewise tensor distance, decoded audio, or quality."}


def reference_inputs(checkout):
    checkout = Path(checkout)
    input_path = checkout / "carr-library/packaging/acestep-cpu-inputs.json"
    inputs_raw = ordinary_bytes(input_path, 128 * 1024)
    if git_blob(inputs_raw) != INPUT_BLOB:
        raise ValueError("Use the exact reviewed acquisition lock.")
    inputs = json.loads(inputs_raw)
    if (inputs["product_sha"] != PRODUCT_SHA or inputs["source"]["revision"] != UPSTREAM_SHA
            or inputs["model"]["revision"] != MODEL_SHA
            or inputs["model"]["repository"] != "ACE-Music/Ace-Step1.5"):
        raise ValueError("The exact original source and model revisions are required.")
    assets = [row for row in inputs["model"]["files"] if row["path"] == SILENCE_PATH]
    if len(assets) != 1 or assets[0] != {
            "path": SILENCE_PATH, "bytes": SILENCE_SIZE, "sha256": SILENCE_SHA, "url": SILENCE_URL}:
        raise ValueError("Only the one original pinned silence file may be acquired.")
    path = checkout / ".github/scripts/acestep-latent-observed-reference.json"
    raw = checked_bytes(ordinary_bytes(path, REFERENCE_SIZE), REFERENCE_SIZE, REFERENCE_SHA)
    reference = json.loads(raw)
    workers = reference.get("owned_workers", [])
    if (reference.get("status") != "FAIL" or reference.get("product_sha") != PRODUCT_SHA
            or reference.get("worker_sha256") != WORKER_SHA or len(workers) != 1):
        raise ValueError("Retain the exact original failed qualifier and one observed worker.")
    worker = workers[0]
    child = worker["child"]
    if (worker["original_worker_source_unchanged"] is not True or worker["errors"]
            or worker["worker_sha256"] != WORKER_SHA or child["errors"]
            or child["original_worker_returned"] is not True
            or child["upstream_revision"] != UPSTREAM_SHA
            or child["worker_sha256"] != WORKER_SHA):
        raise ValueError("The original source-bound worker observation is required.")
    tensors = child["tensors"]
    if [row["role"] for row in tensors] != [
            "raw_predicted_latents", "validated_predicted_latents", "actual_vae_return",
            "decoded_waveform", "audio_saver_input"]:
        raise ValueError("Keep all five exact original causal observations.")
    predicted = tensors[0]["statistics"]
    if (predicted["sha256"] != PREDICTED_SHA or predicted["bytes"] != 64000
            or predicted["dtype"] != "torch.float32" or predicted["layout"] != "BTC"
            or predicted["bytes_unchanged_during_observation"] is not True):
        raise ValueError("The actual original predicted latent identity changed.")
    return predicted, {"bytes": len(raw), "sha256": digest(raw), "status": reference["status"],
        "error": reference["error"], "run_id": 47171021658, "job_id": 144484092936,
        "worker_sha256": WORKER_SHA}


def allowed_url(value):
    parsed = urllib.parse.urlsplit(value)
    host = (parsed.hostname or "").lower()
    if (parsed.scheme != "https" or parsed.username or parsed.password or parsed.fragment
            or parsed.port not in (None, 443)
            or not (host == "huggingface.co" or host.endswith(".huggingface.co")
                    or host == "hf.co" or host.endswith(".hf.co"))):
        raise ValueError("Only credential-free official HTTPS asset storage is permitted.")
    return value


class FixedRedirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 5
    max_repeats = 1

    def redirect_request(self, request, fp, code, message, headers, newurl):
        return super().redirect_request(request, fp, code, message, headers, allowed_url(newurl))


def download():
    deadline = time.monotonic() + 120
    request = urllib.request.Request(allowed_url(SILENCE_URL), headers={
        "User-Agent": "Resonance-passive-silence-reference/1", "Accept-Encoding": "identity"})
    chunks, size = [], 0
    with urllib.request.build_opener(FixedRedirects()).open(request, timeout=20) as response:
        allowed_url(response.geturl())
        if response.status != 200:
            raise ValueError("The original public asset GET did not succeed.")
        declared = response.headers.get("Content-Length")
        if declared is not None and int(declared) != SILENCE_SIZE:
            raise ValueError("The original asset advertised a different exact size.")
        while True:
            if time.monotonic() >= deadline:
                raise TimeoutError("The bounded original asset GET expired.")
            chunk = response.read(min(128 * 1024, SILENCE_SIZE + 1 - size))
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
            if size > SILENCE_SIZE:
                raise ValueError("The original asset exceeded its independent size.")
    return checked_bytes(b"".join(chunks), SILENCE_SIZE, SILENCE_SHA)


def write_new(path, value):
    raw = (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2, allow_nan=False) + "\n").encode("ascii")
    if len(raw) > 512 * 1024:
        raise ValueError("The complete text observation exceeds its retention bound.")
    with Path(path).open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def observe(checkout, output):
    report = {"schema": "resonance-acestep-passive-silence-reference/1", "status": "FAIL",
        "product_sha": PRODUCT_SHA, "source_revision": UPSTREAM_SHA, "model_revision": MODEL_SHA,
        "source_rule_git_blobs": SOURCE_RULES, "new_inference": "NOT_RUN",
        "quality": "NOT_ATTESTED", "listening": "NOT_RUN", "unpickling": "NOT_PERFORMED",
        "model_code_execution": "NOT_PERFORMED", "binary_publication": "NONE",
        "original_native_qualification_status": "FAIL", "gain_or_normalization_modified": False}
    error = None
    try:
        predicted, reference = reference_inputs(checkout)
        report["retained_actual_reference"] = reference
        raw = download()
        report["source_asset"] = {"path": SILENCE_PATH, "bytes": len(raw), "sha256": digest(raw)}
        payloads, inventory = archive_parts(raw)
        report["archive_members"] = inventory
        rows = opcode_rows(payloads["data.pkl"])
        report["passive_opcodes"] = [
            {"opcode": name, "argument": repr(argument)[:160], "offset": offset}
            for name, argument, offset in rows]
        description, sliced = passive_slice(payloads)
        report["storage"] = {"key": description.storage.key, "elements": description.storage.count,
            "offset": description.offset, "shape": description.shape, "strides": description.strides,
            "sha256": digest(payloads["data/0"])}
        report["slice_rule"] = "Original BCT transpose(1,2), then [0,:250,:], recorded as contiguous BTC."
        statistics = slice_statistics(sliced)
        report["silence_slice_statistics"] = statistics
        report["comparison"] = comparison(statistics, predicted)
        report["status"] = "PASSIVE_REFERENCE_OBSERVED"
    except BaseException as caught:
        error = caught
        report["error"] = type(caught).__name__ + ": " + str(caught)[:4096]
    finally:
        write_new(Path(output) / "silence-reference.json", report)
    if error is not None:
        raise error
    print(json.dumps({"status": report["status"], "exact_slice_equal":
        report["comparison"]["exact_contiguous_slice_bytes_equal"],
        "new_inference": report["new_inference"], "original_native_status": "FAIL"}))


def fixture_metadata(*, frames=251, channels=CHANNELS, count=None, strides=None,
                     location="cpu", requires_grad=False):
    """Write an inert protocol-2 description, without importing pickle or torch."""
    def text(value):
        raw = value.encode("ascii")
        return b"X" + struct.pack("<I", len(raw)) + raw
    def integer(value):
        return b"J" + struct.pack("<i", value)
    def triple(values):
        return b"(" + b"".join(integer(value) for value in values) + b"t"
    count = channels * frames if count is None else count
    strides = (channels * frames, frames, 1) if strides is None else strides
    storage = (b"(" + text("storage") + b"ctorch\nFloatStorage\n" + text("0")
               + text(location) + integer(count) + b"tQ")
    return (b"\x80\x02ctorch._utils\n_rebuild_tensor_v2\nq\x00("
        + storage + integer(0) + triple((1, channels, frames)) + triple(strides)
        + (b"\x88" if requires_grad else b"\x89")
        + b"ccollections\nOrderedDict\n)RtR.")


def fixture_payloads(**kwargs):
    frames = kwargs.get("frames", 251)
    channels = kwargs.get("channels", CHANNELS)
    storage = b"".join(struct.pack("<f", (channel + 1) / 128 + (frame % 7 - 3) / 1024)
                       for channel in range(channels) for frame in range(frames))
    return {"data.pkl": fixture_metadata(**kwargs), "data/0": storage,
            "byteorder": b"little", "version": b"3\n",
            ".data/serialization_id": b"0123456789012345678901234567890123456789"}


def fixture_archive(payloads, additions=()):
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, raw in payloads.items():
            archive.writestr("tensor/" + name, raw)
        for name, raw in additions:
            archive.writestr(name, raw)
    return result.getvalue()


class Contracts(unittest.TestCase):
    def test_contiguous_transpose_uses_exact_original_float_bits(self):
        payloads = fixture_payloads()
        description, raw = passive_slice(payloads)
        self.assertEqual(description.shape, (1, 64, 251))
        expected = b"".join(struct.pack("<f", (channel + 1) / 128 + (frame % 7 - 3) / 1024)
                            for frame in range(FRAMES) for channel in range(CHANNELS))
        self.assertEqual(raw, expected)
        self.assertEqual(len(raw), 64000)
        self.assertNotEqual(raw, payloads["data/0"][:64000])

    def test_protocol2_memo_reference_is_only_inert_metadata(self):
        raw = fixture_metadata()
        token = b"J" + struct.pack("<i", 1)
        raw = raw.replace(token, token + b"q\x01", 1)
        position = raw.rfind(token)
        raw = raw[:position] + b"h\x01" + raw[position + len(token):]
        value = tensor_description(raw)
        self.assertEqual(value.shape, (1, 64, 251))
        self.assertEqual(value.strides, (16064, 251, 1))

    def test_unapproved_global_is_refused_without_calling_it(self):
        with self.assertRaisesRegex(ValueError, "never imported"):
            tensor_description(b"\x80\x02cos\nsystem\n)R.")

    def test_approved_name_with_unapproved_reduce_is_refused(self):
        with self.assertRaisesRegex(ValueError, "arbitrary reducer"):
            tensor_description(b"\x80\x02ccollections\nOrderedDict\n(K\x01tR.")

    def test_trailing_pickle_data_is_refused(self):
        with self.assertRaisesRegex(ValueError, "exactly at STOP"):
            tensor_description(fixture_metadata() + b"unexpected")

    def test_metadata_and_opcode_limits_are_enforced(self):
        for raw in (b"x" * (MAX_PICKLE + 1), b"\x80\x02" + b"N" * MAX_OPCODES + b"."):
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                tensor_description(raw)

    def test_repeated_memo_identity_is_refused(self):
        with self.assertRaisesRegex(ValueError, "memo is ambiguous"):
            tensor_description(fixture_metadata().replace(b"q\x00(", b"q\x00q\x00(", 1))

    def test_non_cpu_storage_is_refused(self):
        with self.assertRaisesRegex(ValueError, "CPU float32"):
            tensor_description(fixture_metadata(location="cuda:0"))

    def test_inconsistent_independent_storage_count_is_refused(self):
        with self.assertRaisesRegex(ValueError, "BCT float32"):
            tensor_description(fixture_metadata(count=16000))

    def test_non_contiguous_stride_is_refused(self):
        with self.assertRaisesRegex(ValueError, "BCT float32"):
            tensor_description(fixture_metadata(strides=(16064, 251, 2)))

    def test_gradient_hooks_and_wrong_channel_geometry_are_refused(self):
        cases = (
            fixture_metadata(requires_grad=True),
            fixture_metadata().replace(b"OrderedDict\n)R", b"OrderedDict\n(K\x01tR"),
            fixture_metadata(channels=63),
            fixture_metadata(frames=249),
        )
        for raw in cases:
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                tensor_description(raw)

    def test_truncated_storage_cannot_produce_a_slice(self):
        payloads = fixture_payloads()
        payloads["data/0"] = payloads["data/0"][:-4]
        with self.assertRaisesRegex(ValueError, "byte length"):
            passive_slice(payloads)

    def test_nonfinite_observation_is_refused(self):
        payloads = fixture_payloads()
        payloads["data/0"] = struct.pack("<f", float("nan")) + payloads["data/0"][4:]
        _, raw = passive_slice(payloads)
        with self.assertRaisesRegex(ValueError, "finite float32"):
            slice_statistics(raw)

    def test_real_zip_inventory_and_passive_read_preserve_every_byte(self):
        original = fixture_payloads()
        payloads, inventory = archive_parts(fixture_archive(original))
        self.assertEqual(payloads, original)
        self.assertEqual(len(inventory), len(original))
        self.assertEqual({row["name"]: row["sha256"] for row in inventory},
                         {"tensor/" + name: digest(raw) for name, raw in original.items()})
        self.assertEqual(passive_slice(payloads)[1], passive_slice(original)[1])

    def test_raw_zip_nul_and_backslash_aliases_are_refused(self):
        raw = fixture_archive(fixture_payloads())
        original = b"tensor/data.pkl"
        self.assertEqual(raw.count(original), 2)
        for changed in (b"tensor/data\0pkl", b"tensor\\data.pkl"):
            self.assertEqual(len(original), len(changed))
            with self.subTest(name=repr(changed)), self.assertRaises(ValueError):
                archive_parts(raw.replace(original, changed))

    def test_archive_links_and_traversal_are_refused(self):
        link = zipfile.ZipInfo("tensor/link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for name in (link, "tensor/../escape"):
            with self.subTest(name=str(name)), self.assertRaises(ValueError):
                archive_parts(fixture_archive(fixture_payloads(), [(name, b"target")]))

    def test_duplicate_case_and_second_storage_are_refused(self):
        for name in ("tensor/DATA/0", "tensor/data/1"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                archive_parts(fixture_archive(fixture_payloads(), [(name, b"extra")]))

    def test_byteorder_and_serialization_version_are_explicit(self):
        for name, value in (("byteorder", b"big"), ("version", b"2\n"),
                            ("byteorder", b"x" * 129)):
            payloads = fixture_payloads()
            payloads[name] = value
            with self.subTest(name=name, value=value[:8]), self.assertRaises(ValueError):
                archive_parts(fixture_archive(payloads))

    def test_complete_byte_hash_and_size_precede_interpretation(self):
        raw = fixture_archive(fixture_payloads())
        self.assertIs(checked_bytes(raw, len(raw), digest(raw)), raw)
        for size, expected in ((len(raw) + 1, digest(raw)), (len(raw), "0" * 64)):
            with self.subTest(size=size), self.assertRaisesRegex(ValueError, "independently pinned"):
                checked_bytes(raw, size, expected)

    def test_statistics_comparison_is_not_decoding_or_samplewise_distance(self):
        _, raw = passive_slice(fixture_payloads())
        observed = slice_statistics(raw)
        same = comparison(observed, observed)
        self.assertTrue(same["exact_contiguous_slice_bytes_equal"])
        self.assertEqual(same["channel_mean_vector_rmse"], 0)
        changed = slice_statistics(struct.pack("<f", 0.5) + raw[4:])
        different = comparison(observed, changed)
        self.assertFalse(different["exact_contiguous_slice_bytes_equal"])
        self.assertGreater(different["channel_mean_vector_rmse"], 0)
        self.assertIn("not samplewise tensor distance", different["limits"])

    def test_real_held_source_file_refuses_hardlink_alias(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "source.json"
            path.write_bytes(b"original")
            self.assertEqual(ordinary_bytes(path, 32), b"original")
            os.link(path, Path(root) / "alias.json")
            with self.assertRaisesRegex(ValueError, "single-link"):
                ordinary_bytes(path, 32)

    def test_credential_free_official_redirect_admission(self):
        for url in (SILENCE_URL, "https://cas-bridge.xethub.hf.co/held?signature=public"):
            self.assertEqual(allowed_url(url), url)
        for url in ("http://huggingface.co/a", "https://huggingface.co.evil.invalid/a",
                    "https://user:secret@huggingface.co/a", "https://huggingface.co/a#part",
                    "https://huggingface.co:444/a"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                allowed_url(url)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if not sys.flags.isolated or not sys.dont_write_bytecode or not sys.flags.utf8_mode:
        raise RuntimeError("Use an isolated UTF-8 interpreter without bytecode writes.")
    checkout = args.checkout.resolve(strict=True)
    output = args.output.resolve(strict=True)
    if output.is_relative_to(checkout) or checkout.is_relative_to(output):
        raise ValueError("Keep bounded observation output separate from exact source.")
    reference_inputs(checkout)
    if args.self_test:
        result = unittest.TextTestRunner(verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(Contracts))
        report = {"tests": result.testsRun, "failures": len(result.failures),
            "errors": len(result.errors), "skipped": len(result.skipped),
            "source_reference_sha256": REFERENCE_SHA, "model_acquisition": "NOT_RUN"}
        passed = (result.wasSuccessful() and result.testsRun == 22 and not result.skipped)
        report["status"] = "PASS" if passed else "FAIL"
        write_new(output / "source-contracts.json", report)
        print(json.dumps(report, sort_keys=True))
        return 0 if passed else 1
    observe(checkout, output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
