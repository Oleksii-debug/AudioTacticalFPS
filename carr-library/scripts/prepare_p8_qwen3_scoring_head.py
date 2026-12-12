"""PREPARATION_ONLY: derive one bounded Qwen3 yes/no scoring head without inference.

The immutable publisher graph and official tokenizer are acquired once. The ONNX
reader changes only the validated final quantized head and graph outputs. Original
P7 FAIL results remain authoritative. No native model operator is executed here.
"""
import argparse
import base64
from collections import Counter
import gc
from hashlib import sha1, sha256
import importlib.metadata
import json
import math
import os
from pathlib import Path
import re
import resource
import signal
import stat
import subprocess
import sys
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

OFFICIAL_REPO = "Qwen/Qwen3-Reranker-0.6B"
OFFICIAL_REVISION = "e61197ed45024b0ed8a2d74b80b4d909f1255473"
SOURCE_REPO = "onnx-community/Qwen3-Reranker-0.6B-ONNX"
SOURCE_REVISION = "1d86c0cfd8b1c30a69ae213873bdf11d6cbc78b6"
GRAPH_BYTES = 1219344796
GRAPH_SHA256 = "c9428382bb48bb31e01a6034647c86d6270761781735cafbf6d5cb4a396d0450"
TOKENIZER_BYTES = 11422654
TOKENIZER_SHA256 = "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4"
OFFICIAL_WEIGHT_BYTES = 1191588280
OFFICIAL_WEIGHT_SHA256 = "27cd75a405b9c1b46b59abfd88aaa209e6fed2a1972cde9b70e7659537c5e65b"
NO_TOKEN = 2152
YES_TOKEN = 9693
VOCABULARY_SIZE = 151669
HIDDEN_SIZE = 1024
MAX_PAIR_TOKENS = 512
MAX_PAIRS = 4
ACQUISITION_SECONDS = 420.0
TRANSFORM_SECONDS = 240.0
HARD_SECONDS = 900.0
KILL_SECONDS = 10.0
SOCKET_SECONDS = 20.0
MAX_METADATA_BYTES = 2 * 1024 * 1024
MAX_DOWNLOAD_BYTES = GRAPH_BYTES + TOKENIZER_BYTES + MAX_METADATA_BYTES
MAX_ADDRESS_BYTES = 8 * 1024 ** 3
MAX_SCRATCH_BYTES = 6 * 1024 ** 3
MAX_DERIVED_BYTES = GRAPH_BYTES + 1024 * 1024
MAX_RECEIPT_BYTES = 16 * 1024 * 1024
MAX_NODES = 100000
MAX_INITIALIZERS = 100000
CHUNK_BYTES = 64 * 1024
READER_VERSIONS = {
    "onnx": "1.20.1", "numpy": "2.3.5", "protobuf": "6.33.2",
    "typing_extensions": "4.15.0", "ml_dtypes": "0.5.4",
}
ONNX_WHEEL_SHA256 = "9336b6b8e6efcf5c490a845f6afd7e041c89a56199aeda384ed7d58fb953b080"
SOURCE_PATHS = (
    "carr-library/scripts/prepare_p8_qwen3_scoring_head.py",
    ".github/workflows/res11-p8-qwen3-resource-preparation.yml",
)
PRIOR_P7 = {
    "source": "8812860db7ba03cc9dc9fe213017eabbeba1bf50",
    "run": 48468655819, "attempt": 1, "status": "FAIL",
    "archive": "6c5e713dcf567663058710e290bcd0b77c02aaaf",
    "root_intake_blob": "4106d6103aaf8cc1fe3766681a91a79cdad41f6d",
    "root_intake_sha256": "bd89f9e17e21f91b2f30f316eac8b657fc14ac29cab358999ea0f072c6922aaf",
}
HEADERS = {"User-Agent": "Resonance-P8-Qwen3-Resource-Preparation/1", "Accept-Encoding": "identity"}
ALLOWED_HOSTS = frozenset({
    "huggingface.co", "cdn-lfs.huggingface.co", "cdn-lfs-us-1.huggingface.co",
    "cdn-lfs-eu-1.huggingface.co", "cas-bridge.xethub.hf.co",
    "us.aws.cdn.hf.co", "us.gcp.cdn.hf.co",
})
OFFICIAL_SMALL = (
    ("README.md", "official-README.md", 14742, "b8bfdef6c3cd9297bf8f5965c87edbee65a444aa"),
    ("config.json", "official-config.json", 727, "39784456e9de7a06590f8a4a38760ac1fb38d65e"),
    ("tokenizer_config.json", "official-tokenizer_config.json", 9706, "7345216a0785dc7086e8c245b2a9d3896ce2b756"),
    ("1_LogitScore/config.json", "official-logit-config.json", 57, "d2c77fa4fc4e2bdba0fbd2caa97f7272f7c9e967"),
    ("chat_template.jinja", "official-chat_template.jinja", 741, "63b97f268a9ddb9c6b34e6d7d8ef531d1fee9cf4"),
)


class PreparationError(ValueError):
    """Controlled reasons contain no signed redirect URL."""


def require(condition, reason):
    if not condition:
        raise PreparationError(reason)


def safe_error(exc):
    return {"type": type(exc).__name__,
            "reason": str(exc) if isinstance(exc, PreparationError)
            else "Original exception message omitted to avoid signed transport URLs."}


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8")


def decode(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "Duplicate JSON member.")
            result[key] = value
        return result
    def constant(_):
        raise PreparationError("Nonfinite JSON value.")
    return json.loads(raw.decode("utf-8", errors="strict"), object_pairs_hook=pairs,
                      parse_constant=constant)


def checkpoint(path, report):
    raw = canonical(report)
    require(len(raw) <= MAX_RECEIPT_BYTES, "Preparation receipt exceeds its fixed byte limit.")
    temporary = path.with_suffix(".partial")
    temporary.write_bytes(raw)
    temporary.replace(path)


def remaining(deadline):
    value = deadline - monotonic()
    require(value > 0, "Cooperative preparation deadline expired.")
    return value


def checked_url(url):
    try:
        value = urlsplit(url)
        valid = (value.scheme == "https" and value.hostname in ALLOWED_HOSTS
                 and value.username is None and value.password is None
                 and value.port in (None, 443) and not value.fragment)
    except ValueError:
        valid = False
    require(valid, "Unexpected publisher transport destination.")
    return value.hostname


class PublisherRedirects(HTTPRedirectHandler):
    def __init__(self):
        super().__init__()
        self.hosts = []

    def redirect_request(self, request, response, code, message, headers, newurl):
        host = checked_url(newurl)
        require(len(self.hosts) < 5, "Publisher redirect count exceeded five.")
        self.hosts.append(host)
        return Request(newurl, headers=dict(HEADERS), method="GET")


def git_blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def file_identity(path, deadline):
    remaining(deadline)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and not stat.S_ISLNK(before.st_mode)
            and before.st_nlink == 1, "Preparation requires a regular unlinked file.")
    digest = sha256()
    size = 0
    with path.open("rb") as stream:
        while True:
            remaining(deadline)
            block = stream.read(CHUNK_BYTES)
            if not block:
                break
            digest.update(block)
            size += len(block)
    after = path.lstat()
    require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
            == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
            "File changed while its identity was observed.")
    require(size == after.st_size, "File length changed during preparation.")
    return {"bytes": size, "sha256": digest.hexdigest()}


def verify_identity(actual, row):
    require(actual == {"bytes": row["bytes"], "sha256": row["sha256"]},
            "Resource bytes differ from the exact publisher pin.")


def scratch_size(*roots):
    total = 0
    for root in roots:
        if not root.exists():
            continue
        for directory, dirs, files in os.walk(root, followlinks=False):
            require(all(not (Path(directory) / name).is_symlink() for name in dirs),
                    "Unexpected linked scratch directory.")
            for name in files:
                info = (Path(directory) / name).lstat()
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                        "Unexpected linked or special scratch file.")
                total += info.st_size
    require(total <= MAX_SCRATCH_BYTES, "Preparation scratch bytes exceed six GiB.")
    return total


def download_first(row, destination, output, deadline, record, budget, save):
    """One public GET plus bounded redirects; no retry, resume or fallback."""
    checked_url(row["url"])
    maximum = row["maximum_bytes"]
    record.update(status="STARTED", requests_started=0, bytes_received=0,
                  sha256=None, response_status=None, redirects=[])
    save()
    partial = destination.with_name(destination.name + ".partial")
    digest = sha256()
    redirects = PublisherRedirects()
    try:
        remaining(deadline)
        require(not destination.exists() and not partial.exists(),
                "Refusing to overwrite an original acquisition.")
        opener = build_opener(redirects)
        with partial.open("xb") as stream:
            record["requests_started"] = 1
            save()
            request = Request(row["url"], headers=dict(HEADERS), method="GET")
            with opener.open(request, timeout=min(SOCKET_SECONDS, remaining(deadline))) as response:
                record["response_status"] = response.status
                record["final_host"] = checked_url(response.geturl())
                record["redirects"] = list(redirects.hosts)
                require(response.status == 200, "Expected one complete HTTP 200 body.")
                require(response.headers.get("Content-Encoding") in (None, "identity"),
                        "Publisher response used a transformed content encoding.")
                length = response.headers.get("Content-Length")
                if length is not None:
                    require(length.isascii() and length.isdecimal() and int(length) <= maximum,
                            "Publisher Content-Length exceeds the fixed body size.")
                    if row.get("bytes") is not None:
                        require(int(length) == row["bytes"], "Publisher Content-Length differs from the exact pin.")
                    record["content_length"] = int(length)
                while True:
                    remaining(deadline)
                    block = response.read(min(CHUNK_BYTES, maximum - record["bytes_received"] + 1))
                    if not block:
                        break
                    record["bytes_received"] += len(block)
                    budget["bytes"] += len(block)
                    if row["metadata"]:
                        budget["metadata_bytes"] += len(block)
                    require(record["bytes_received"] <= maximum
                            and budget["bytes"] <= MAX_DOWNLOAD_BYTES
                            and budget["metadata_bytes"] <= MAX_METADATA_BYTES,
                            "Publisher body exceeds its fixed aggregate or per-file byte bound.")
                    stream.write(block)
                    digest.update(block)
                stream.flush()
                os.fsync(stream.fileno())
        record["sha256"] = digest.hexdigest()
        if row.get("bytes") is not None:
            require(record["bytes_received"] == row["bytes"], "Publisher body is incomplete.")
        if row.get("sha256") is not None:
            require(record["sha256"] == row["sha256"], "Publisher body SHA256 differs from its pin.")
        if row.get("git_blob") is not None:
            require(git_blob(partial.read_bytes()) == row["git_blob"], "Publisher Git blob identity differs.")
        remaining(deadline)
        partial.rename(destination)
        record["status"] = "VERIFIED"
    except BaseException as exc:
        record.update(status="ERROR", sha256=digest.hexdigest(),
                      redirects=list(redirects.hosts), error=safe_error(exc))
        if isinstance(exc, HTTPError):
            record["response_status"] = exc.code
        save()
        raise
    save()


def lfs_pointer(digest, size):
    return ("version https://git-lfs.github.com/spec/v1\n"
            + "oid sha256:" + digest + "\nsize " + str(size) + "\n").encode("ascii")


def exact_small_row(repo, revision, path, local, size, blob):
    return {"url": "https://huggingface.co/" + repo + "/resolve/" + revision + "/" + path,
            "local": local, "metadata": True, "bytes": size,
            "maximum_bytes": size, "git_blob": blob}


def validate_config(official, derivative, logit):
    require(logit == {"true_token_id": YES_TOKEN, "false_token_id": NO_TOKEN},
            "Official yes/no token mapping differs.")
    expected = {"architectures": ["Qwen3ForCausalLM"], "model_type": "qwen3",
                "vocab_size": VOCABULARY_SIZE, "hidden_size": HIDDEN_SIZE,
                "num_hidden_layers": 28, "num_attention_heads": 16,
                "num_key_value_heads": 8, "head_dim": 128,
                "attention_bias": False, "tie_word_embeddings": True}
    for config in (official, derivative):
        require(type(config) is dict and all(config.get(k) == v for k, v in expected.items()),
                "Qwen3 architecture metadata differs from the prospective fixed model.")


def top_header(raw):
    text = raw.decode("utf-8", errors="strict")
    require(text.startswith("---\n") or text.startswith("---\r\n"), "Publisher card lacks its YAML header.")
    pieces = re.split(r"(?m)^---[ \t]*\r?$", text, maxsplit=2)
    require(len(pieces) == 3, "Publisher card YAML header is incomplete.")
    result = {}
    for line in pieces[1].splitlines():
        if not line or line[0].isspace() or ":" not in line:
            continue
        key, value = line.split(":", 1)
        require(key not in result, "Duplicate top-level publisher card declaration.")
        result[key] = value.strip(" \t")
    return result


def verify_tokenizer(raw):
    tokenizer = decode(raw)
    require(type(tokenizer) is dict and type(tokenizer.get("model")) is dict
            and tokenizer["model"].get("type") == "BPE"
            and type(tokenizer["model"].get("vocab")) is dict,
            "Official tokenizer must retain its complete BPE vocabulary.")
    vocab = tokenizer["model"]["vocab"]
    require(vocab.get("no") == NO_TOKEN and vocab.get("yes") == YES_TOKEN,
            "Official tokenizer yes/no IDs differ from the official scoring head.")
    require(all(type(key) is str and type(value) is int and 0 <= value < VOCABULARY_SIZE
                for key, value in vocab.items()), "Invalid official tokenizer vocabulary.")
    require(tokenizer.get("truncation") is None and tokenizer.get("padding") is None,
            "Official tokenizer contains a hidden truncation or padding policy.")
    return {"model_type": "BPE", "vocabulary_entries": len(vocab),
            "no_token": NO_TOKEN, "yes_token": YES_TOKEN,
            "truncation": None, "padding": None}

def proto_bytes(value):
    return value.SerializeToString(deterministic=True)


def proto_identity(value):
    raw = proto_bytes(value)
    return {"protobuf_bytes": len(raw), "protobuf_sha256": sha256(raw).hexdigest()}


def tensor_record(onnx, tensor):
    row = {"name": tensor.name, "dtype": onnx.TensorProto.DataType.Name(tensor.data_type),
           "shape": list(tensor.dims), "data_location": int(tensor.data_location),
           "external_data": [{"key": p.key, "value": p.value} for p in tensor.external_data],
           **proto_identity(tensor)}
    return row


def value_record(onnx, value):
    require(value.type.HasField("tensor_type"), "Only dense tensor graph IO is supported.")
    tensor = value.type.tensor_type
    shape = [int(d.dim_value) if d.HasField("dim_value") else d.dim_param
             if d.HasField("dim_param") else None for d in tensor.shape.dim]
    return {"name": value.name, "dtype": onnx.TensorProto.DataType.Name(tensor.elem_type),
            "shape": shape, **proto_identity(value)}


def graph_inventory(onnx, model, deadline):
    graph = model.graph
    remaining(deadline)
    require(len(graph.node) <= MAX_NODES and len(graph.initializer) <= MAX_INITIALIZERS,
            "Graph exceeds the fixed structural bound.")
    require(not model.functions and not model.training_info and not graph.sparse_initializer,
            "Local functions, training graphs or sparse initializers are unsupported.")
    require(all(a.type not in (onnx.AttributeProto.GRAPH, onnx.AttributeProto.GRAPHS)
                for node in graph.node for a in node.attribute),
            "Nested control-flow graphs are unsupported.")
    for node in graph.node:
        for attribute in node.attribute:
            require(attribute.type not in (onnx.AttributeProto.SPARSE_TENSOR, onnx.AttributeProto.SPARSE_TENSORS),
                    "Sparse tensor attributes are unsupported.")
            attribute_tensors = ([attribute.t] if attribute.type == onnx.AttributeProto.TENSOR
                                 else list(attribute.tensors) if attribute.type == onnx.AttributeProto.TENSORS else [])
            require(all(not t.external_data and t.data_location != onnx.TensorProto.EXTERNAL
                        for t in attribute_tensors), "External tensor attributes are forbidden.")
    tensors = []
    names = set()
    for tensor in graph.initializer:
        remaining(deadline)
        require(tensor.name and tensor.name not in names, "Duplicate or unnamed initializer.")
        require(not tensor.external_data and tensor.data_location != onnx.TensorProto.EXTERNAL,
                "External tensor data is forbidden.")
        names.add(tensor.name)
        tensors.append(tensor_record(onnx, tensor))
    nodes = []
    outputs = set(names)
    for index, node in enumerate(graph.node):
        remaining(deadline)
        for name in node.output:
            if name:
                require(name not in outputs, "Duplicate graph tensor producer.")
                outputs.add(name)
        nodes.append({"index": index, "name": node.name, "domain": node.domain,
                      "op": node.op_type, "inputs": list(node.input), "outputs": list(node.output),
                      "attributes": [{"name": a.name, "type": int(a.type), **proto_identity(a)}
                                     for a in node.attribute], **proto_identity(node)})
    opsets = {}
    for entry in model.opset_import:
        require(entry.domain not in opsets, "Duplicate graph opset.")
        opsets[entry.domain] = int(entry.version)
    return {"graph_name": graph.name, "ir_version": int(model.ir_version),
            "producer_name": model.producer_name, "producer_version": model.producer_version,
            "domain": model.domain, "model_version": int(model.model_version),
            "opsets": opsets, "metadata": [{"key": p.key, "value": p.value} for p in model.metadata_props],
            "nodes": nodes, "initializers": tensors,
            "inputs": [value_record(onnx, v) for v in graph.input],
            "outputs": [value_record(onnx, v) for v in graph.output],
            "node_op_counts": dict(sorted(Counter((n.domain or "ai.onnx") + ":" + n.op_type
                                                 for n in graph.node).items())),
            "external_tensor_files_read": 0, "native_model_operator_executions": 0}


def _standard(node, operation, inputs, outputs=1):
    return (node.domain in ("", "ai.onnx") and node.op_type == operation
            and len(node.input) == inputs and all(node.input)
            and len(node.output) == outputs and all(node.output))


def _copy_node(onnx, node):
    result = onnx.NodeProto()
    result.CopyFrom(node)
    return result


def compact_head(onnx, model, deadline, *, vocabulary_size=VOCABULARY_SIZE,
                 hidden_size=HIDDEN_SIZE, token_ids=(NO_TOKEN, YES_TOKEN)):
    """One checked MatMulInteger head rewrite; no inference or new quantization.

    The entire original DynamicQuantizeLinear input and its three outputs remain
    byte-exact. Gather selects the final already-quantized activation row. Only
    the no/yes weight columns and matching existing scales/zero-points are kept.
    """
    import numpy as np
    remaining(deadline)
    graph = model.graph
    require(type(vocabulary_size) is int and type(hidden_size) is int
            and 0 < hidden_size <= HIDDEN_SIZE and 2 <= vocabulary_size <= VOCABULARY_SIZE
            and len(token_ids) == 2 and len(set(token_ids)) == 2
            and all(type(i) is int and 0 <= i < vocabulary_size for i in token_ids),
            "Invalid fixed scoring-head dimensions or token order.")
    original = graph_inventory(onnx, model, deadline)
    opset = original["opsets"].get("", original["opsets"].get("ai.onnx"))
    require(type(opset) is int and 13 <= opset <= 25, "Unsupported standard ONNX opset for the fixed rewrite.")
    outputs = {v.name: v for v in graph.output}
    require("logits" in outputs, "Publisher graph has no named logits output.")
    logits_info = value_record(onnx, outputs["logits"])
    require(logits_info["dtype"] == "FLOAT" and len(logits_info["shape"]) == 3
            and logits_info["shape"][2] == vocabulary_size,
            "Publisher logits must have the exact [batch,sequence,vocabulary] float ABI.")
    producers = {name: (i, node) for i, node in enumerate(graph.node) for name in node.output if name}
    consumers = {}
    for i, node in enumerate(graph.node):
        for name in node.input:
            consumers.setdefault(name, set()).add(i)
    tensors = {t.name: t for t in graph.initializer}

    def produced(name):
        require(name in producers, "Unsupported scoring tail: expected a node-produced tensor.")
        return producers[name]

    final_index, final = produced("logits")
    require(_standard(final, "Mul", 2) and not final.attribute,
            "Unsupported scoring tail: logits must be the original dequantizing Mul.")
    options = []
    for cast_side in (0, 1):
        if final.input[cast_side] not in producers or final.input[1 - cast_side] not in producers:
            continue
        cast_index, cast = produced(final.input[cast_side])
        scale_index, scale = produced(final.input[1 - cast_side])
        if _standard(cast, "Cast", 1) and _standard(scale, "Mul", 2):
            options.append((cast_index, cast, scale_index, scale))
    require(len(options) == 1, "Unsupported or ambiguous scoring-tail scale/cast structure.")
    cast_index, cast, scale_index, scale = options[0]
    require(len(cast.attribute) == 1 and cast.attribute[0].name == "to"
            and cast.attribute[0].type == onnx.AttributeProto.INT
            and cast.attribute[0].i == onnx.TensorProto.FLOAT and not scale.attribute,
            "Scoring-tail cast or scale attributes differ from the fixed form.")
    matmul_index, matmul = produced(cast.input[0])
    require(_standard(matmul, "MatMulInteger", 4) and not matmul.attribute,
            "Only one original MatMulInteger with explicit zero-points is supported.")
    quantizer_index, quantizer = produced(matmul.input[0])
    require(_standard(quantizer, "DynamicQuantizeLinear", 1, 3) and not quantizer.attribute
            and matmul.input[0] == quantizer.output[0]
            and matmul.input[2] == quantizer.output[2],
            "The original whole-hidden DynamicQuantizeLinear must directly supply A and its zero-point.")
    require(quantizer.output[1] in scale.input and list(scale.input).count(quantizer.output[1]) == 1,
            "The original activation scale must directly multiply the original weight scale.")
    weight_scale_name = scale.input[1 - list(scale.input).index(quantizer.output[1])]
    weight_name, weight_zero_name = matmul.input[1], matmul.input[3]
    require(all(name in tensors for name in (weight_name, weight_scale_name, weight_zero_name)),
            "Head weights, scales and zero-points must be fixed inline initializers.")
    require(consumers.get(weight_name) == {matmul_index},
            "A shared or tied quantized output weight cannot be rewritten.")
    require(consumers.get(matmul.output[0]) == {cast_index}
            and consumers.get(cast.output[0]) == {final_index}
            and consumers.get(scale.output[0]) == {final_index}
            and not consumers.get(final.output[0]),
            "Head intermediates are shared or followed by an unsupported operation.")
    tail_indexes = {matmul_index, cast_index, scale_index, final_index}
    require(len(tail_indexes) == 4 and quantizer_index not in tail_indexes
            and quantizer_index < matmul_index < cast_index < final_index
            and scale_index < final_index, "The scoring tail is not the required acyclic form.")

    weight = tensors[weight_name]
    zero = tensors[weight_zero_name]
    scale_tensor = tensors[weight_scale_name]
    require(weight.data_type in (onnx.TensorProto.INT8, onnx.TensorProto.UINT8)
            and list(weight.dims) == [hidden_size, vocabulary_size],
            "Head weight orientation must be the exact [hidden,vocabulary] integer matrix.")
    require(zero.data_type == weight.data_type and scale_tensor.data_type == onnx.TensorProto.FLOAT,
            "Original head zero-point or scale dtype differs.")
    for tensor in (zero, scale_tensor):
        require(list(tensor.dims) in ([], [1], [vocabulary_size]),
                "Only original scalar or per-output-channel quantization parameters are supported.")
    weight_array = onnx.numpy_helper.to_array(weight)
    zero_array = onnx.numpy_helper.to_array(zero)
    scale_array = onnx.numpy_helper.to_array(scale_tensor)
    require(np.all(np.isfinite(scale_array)) and np.all(scale_array > 0),
            "Original output scales must be positive finite values.")
    require(np.max(np.abs(zero_array.astype(np.int64))) <= 255,
            "Invalid integer output zero-point.")
    # A 1024-term U8 x I8/U8 dot product stays within int32 without overflow.
    require(hidden_size * 255 * 255 < 2 ** 31, "Integer accumulation bound is unsafe.")
    selected_weight = np.ascontiguousarray(weight_array[:, list(token_ids)])

    def selected_parameter(array):
        if array.size == vocabulary_size:
            return np.ascontiguousarray(array[list(token_ids)])
        return array.copy()

    selected_zero = selected_parameter(zero_array)
    selected_scale = selected_parameter(scale_array)
    prefix = "__res11_p8_no_yes__"
    original_names = set(tensors) | set(producers) | {v.name for v in graph.input}
    new_names = {prefix + name for name in ("last_index", "last_quantized", "weight",
                                           "zero", "scale", "squeeze_axis", "logits")}
    require(not original_names.intersection(new_names), "Reserved scoring-head names already exist.")
    new_weight = onnx.numpy_helper.from_array(selected_weight, prefix + "weight")
    new_zero = onnx.numpy_helper.from_array(selected_zero, prefix + "zero")
    new_scale = onnx.numpy_helper.from_array(selected_scale, prefix + "scale")
    last_index = onnx.numpy_helper.from_array(np.asarray([-1], dtype=np.int64), prefix + "last_index")
    squeeze_axis = onnx.numpy_helper.from_array(np.asarray([1], dtype=np.int64), prefix + "squeeze_axis")
    gather = onnx.helper.make_node("Gather", [quantizer.output[0], last_index.name],
                                  [prefix + "last_quantized"], axis=1, name=prefix + "gather_last_after_quantizer")
    squeeze = onnx.helper.make_node("Squeeze", ["logits", squeeze_axis.name],
                                   [prefix + "logits"], name=prefix + "squeeze_single_position")
    changed_matmul = _copy_node(onnx, matmul)
    changed_matmul.input[0] = prefix + "last_quantized"
    changed_matmul.input[1] = new_weight.name
    changed_matmul.input[3] = new_zero.name
    changed_scale = _copy_node(onnx, scale)
    changed_scale.input[list(scale.input).index(weight_scale_name)] = new_scale.name
    original_tail = [{"index": i, "protobuf_base64": base64.b64encode(proto_bytes(graph.node[i])).decode("ascii"),
                      **proto_identity(graph.node[i])}
                     for i in sorted(tail_indexes | {quantizer_index})]
    nodes = []
    for i, node in enumerate(graph.node):
        remaining(deadline)
        if i == matmul_index:
            nodes.append(gather)
            nodes.append(changed_matmul)
        elif i == scale_index:
            nodes.append(changed_scale)
        else:
            nodes.append(_copy_node(onnx, node))
    nodes.append(squeeze)
    # These tensors are replaced for the output head only. Shared scale/zero
    # initializers remain untouched if another original node still needs them.
    removed = {weight_name}
    remaining_consumers = {}
    for node in nodes:
        for name in node.input:
            remaining_consumers.setdefault(name, 0)
            remaining_consumers[name] += 1
    for name in (weight_scale_name, weight_zero_name):
        if not remaining_consumers.get(name):
            removed.add(name)
    keep_tensors = [t for t in graph.initializer if t.name not in removed]
    del graph.node[:]
    graph.node.extend(nodes)
    del graph.initializer[:]
    graph.initializer.extend(keep_tensors)
    graph.initializer.extend([new_weight, new_zero, new_scale, last_index, squeeze_axis])
    del graph.output[:]
    graph.output.extend([onnx.helper.make_tensor_value_info(prefix + "logits", onnx.TensorProto.FLOAT, [1, 2])])
    changed_values = {name for i in tail_indexes for name in original["nodes"][i]["outputs"]}
    keep_values = [v for v in graph.value_info if v.name not in changed_values]
    del graph.value_info[:]
    graph.value_info.extend(keep_values)
    remaining(deadline)
    derived = graph_inventory(onnx, model, deadline)
    original_nodes = original["nodes"]
    derived_nodes = derived["nodes"]
    original_to_derived = {}
    for i, row in enumerate(original_nodes):
        target_index = i + (1 if i >= matmul_index else 0)
        original_to_derived[str(i)] = target_index
        if i not in (matmul_index, scale_index):
            require(row["protobuf_sha256"] == derived_nodes[target_index]["protobuf_sha256"],
                    "A preceding, quantizer or unchanged tail node was modified.")
    require(original["nodes"][quantizer_index]["protobuf_sha256"]
            == derived_nodes[original_to_derived[str(quantizer_index)]]["protobuf_sha256"],
            "The complete original activation quantizer changed.")
    original_tensors = {t["name"]: t for t in original["initializers"]}
    for tensor in derived["initializers"]:
        if tensor["name"] in original_tensors:
            require(tensor["protobuf_sha256"] == original_tensors[tensor["name"]]["protobuf_sha256"],
                    "An unrelated original initializer changed.")
    require(derived["inputs"] == original["inputs"], "Original graph input ABI changed.")
    require(len(derived_nodes) == len(original_nodes) + 2, "Unexpected scoring-head node count.")
    return {"original_graph": original, "derived_graph": derived,
            "tail": {"original_nodes": original_tail, "original_to_derived_node_indices": original_to_derived,
                     "modified_original_node_indices": [matmul_index, scale_index],
                     "unchanged_quantizer_original_index": quantizer_index,
                     "quantizer_input_scope": "COMPLETE_ORIGINAL_HIDDEN_TENSOR",
                     "last_position_gather_scope": "AFTER_ORIGINAL_DYNAMIC_QUANTIZER",
                     "removed_initializer_names": sorted(removed),
                     "selected_token_ids_in_output_order": list(token_ids),
                     "original_head_weight": tensor_record(onnx, weight),
                     "original_weight_scale": tensor_record(onnx, scale_tensor),
                     "original_weight_zero_point": tensor_record(onnx, zero),
                     "new_small_initializers": [
                         {"name": t.name, "protobuf_base64": base64.b64encode(proto_bytes(t)).decode("ascii"),
                          **tensor_record(onnx, t)}
                         for t in (new_weight, new_zero, new_scale, last_index, squeeze_axis)]},
            "output_contract": {"name": prefix + "logits", "dtype": "float32", "shape": [1, 2],
                                "order": ["no", "yes"], "score": "float64(yes)-float64(no)"},
            "equivalence": "Structural integer-head restriction; original activation quantization and original scales/zero-points retained. No native equivalence result is claimed.",
            "native_model_operator_executions": 0, "model_calls": 0}

def center_positive_boundary(scores, positives):
    """Predeclared development-only interval; no negative-label optimization.

    The positive minimum first fixes the inclusive development prediction mask.
    The midpoint uses only its adjacent distinct score below that boundary. It
    preserves every development decision, but puts no observed score on cutoff.
    """
    require(type(scores) is list and type(positives) is list and len(scores) == len(positives)
            and bool(scores) and any(positives)
            and all(type(x) in (int, float) and math.isfinite(x) for x in scores)
            and all(type(x) is bool for x in positives), "Invalid development boundary inputs.")
    high = min(float(score) for score, positive in zip(scores, positives) if positive)
    below = [float(score) for score in scores if score < high]
    require(bool(below), "No finite observed lower neighbour for an interior development cutoff.")
    low = max(below)
    cutoff = low / 2.0 + high / 2.0
    require(math.isfinite(cutoff) and low < cutoff < high,
            "No representable strict midpoint between the adjacent development scores.")
    original = [score >= high for score in scores]
    centered = [score >= cutoff for score in scores]
    require(centered == original and all(hit for hit, positive in zip(centered, positives) if positive),
            "Midpoint changed the positive-minimum development mask.")
    return {"rule": "positive-minimum mask; midpoint of immediately lower distinct score interval",
            "lower": low, "upper": high, "cutoff": cutoff, "cutoff_hex": cutoff.hex(),
            "predictions": centered, "negative_labels_used_to_choose_interval": False,
            "epsilon": None, "ordinary_parity": "EXACT_REQUIRED"}


def observed_tail(model, maximum_nodes=32):
    producers = {name: (i, node) for i, node in enumerate(model.graph.node) for name in node.output if name}
    pending, seen, result = ["logits"], set(), []
    while pending and len(result) < maximum_nodes:
        name = pending.pop()
        if name not in producers:
            continue
        index, node = producers[name]
        if index in seen:
            continue
        seen.add(index)
        raw = proto_bytes(node)
        require(len(raw) <= 1024 * 1024, "Output-tail node metadata exceeds one MiB.")
        result.append({"index": index, "name": node.name, "op": node.op_type,
                       "protobuf_base64": base64.b64encode(raw).decode("ascii"),
                       **proto_identity(node)})
        if node.op_type != "DynamicQuantizeLinear":
            pending.extend(node.input)
    return {"nodes": sorted(result, key=lambda row: row["index"]),
            "remaining_unvisited_names": sorted(set(pending)),
            "stops_at": "DynamicQuantizeLinear; maximum32 observed nodes"}


def verify_reader():
    versions = {name: importlib.metadata.version(name) for name in READER_VERSIONS}
    require(versions == READER_VERSIONS, "Preparation reader dependencies differ from their fixed versions.")
    require(sys.version_info[:2] == (3, 12) and sys.platform == "linux",
            "Preparation requires the fixed Linux Python3.12 runtime.")
    require(not any(name == "onnxruntime" or name.startswith("onnxruntime.")
                    or name == "torch" or name.startswith("torch.") for name in sys.modules),
            "Inference packages must not be imported.")
    import onnx
    from onnx import numpy_helper
    require(onnx.__version__ == READER_VERSIONS["onnx"], "Imported ONNX reader version differs.")
    return onnx, versions


def source_identity(expected):
    require(re.fullmatch("[0-9a-f]{40}", expected) is not None, "Expected source must be a full Git commit.")
    root = Path(__file__).resolve().parents[2]
    def git(*arguments):
        return subprocess.run(["git", "-C", str(root), *arguments], check=True,
                              capture_output=True, timeout=20).stdout.decode("utf-8").strip()
    head = git("rev-parse", "HEAD")
    require(head == expected, "Checked-out source differs from the fixed workflow commit.")
    git("diff", "--exit-code", "HEAD", "--")
    require(not git("status", "--porcelain", "--untracked-files=no"), "Tracked source changed during preparation.")
    deadline = monotonic() + 20
    return {"commit": head, "tree": git("rev-parse", "HEAD^{tree}"),
            "files": {path: file_identity(root / path, deadline) for path in SOURCE_PATHS},
            "tracked_diff_empty": True}


def set_process_bounds():
    resource.setrlimit(resource.RLIMIT_AS, (MAX_ADDRESS_BYTES, MAX_ADDRESS_BYTES))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_SCRATCH_BYTES, MAX_SCRATCH_BYTES))
    available = sorted(os.sched_getaffinity(0))
    require(len(available) >= 2, "The preparation host does not expose two CPUs.")
    os.sched_setaffinity(0, available[:2])
    return {"address_space_bytes": list(resource.getrlimit(resource.RLIMIT_AS)),
            "single_file_bytes": list(resource.getrlimit(resource.RLIMIT_FSIZE)),
            "cpu_affinity": sorted(os.sched_getaffinity(0)),
            "aggregate_scratch_bytes": MAX_SCRATCH_BYTES}


def prepare_once(expected, output, graph_directory):
    began = monotonic()
    report = {
        "schema": "res11-p8-qwen3-scoring-head-preparation/1",
        "status": "PREPARATION_ONLY", "execution_status": "STARTED",
        "first_error": None, "secondary_errors": [], "stage": "preflight",
        "source_commit": expected, "official_repository": OFFICIAL_REPO,
        "official_revision": OFFICIAL_REVISION, "source_repository": SOURCE_REPO,
        "source_revision": SOURCE_REVISION, "prior_p7": PRIOR_P7,
        "reader_versions": READER_VERSIONS, "onnx_reader_wheel_sha256": ONNX_WHEEL_SHA256,
        "bounds": {"acquisition_seconds": ACQUISITION_SECONDS, "transform_seconds": TRANSFORM_SECONDS,
                   "hard_seconds": HARD_SECONDS, "address_bytes": MAX_ADDRESS_BYTES,
                   "scratch_bytes": MAX_SCRATCH_BYTES, "maximum_download_bytes": MAX_DOWNLOAD_BYTES,
                   "metadata_bytes": MAX_METADATA_BYTES, "attempts_per_body": 1, "automatic_retry": False},
        "downloads": [], "download_budget": {"bytes": 0, "metadata_bytes": 0},
        "model_calls": 0, "native_model_operator_executions": 0,
        "quality_evaluations": 0, "quality_acceptance": "NOT_ASSESSED",
        "production_activation": False, "prior_results_replaced": False,
        "prospective_runtime": {
            "CPU_threads": 2, "native_batch": 1, "maximum_pairs": MAX_PAIRS,
            "maximum_tokens_including_all_template_tokens": MAX_PAIR_TOKENS,
            "truncation": False, "padding": False, "generated_tokens": 0,
            "query_and_window": "Complete original strings; no rewriting or decomposition",
            "scope_and_embedding_floors": "Existing topic/selected scope and first4 whole windows unchanged",
            "score": "float64(yes_logit)-float64(no_logit); no softmax probability claim",
            "latency_and_quality_policy": "UNCHANGED; preparation grants no quality credit"},
        "prospective_development_selection": {
            "cohort": "Only the existing frozen first384 development scopes; all36 positives retained",
            "rule": "Positive-minimum inclusive mask; strict midpoint to the immediately lower distinct development score",
            "negative_label_optimization": False, "exposed_regressions_used": False,
            "no_interior_midpoint": "NO_FEASIBLE_CANDIDATE",
            "ordinary_prediction_parity": "EXACT_REQUIRED", "epsilon": None},
    }
    receipt = output / "preparation.json"
    def save():
        report["elapsed_seconds"] = round(monotonic() - began, 6)
        checkpoint(receipt, report)
    save()
    graph_row = {"url": "https://huggingface.co/" + SOURCE_REPO + "/resolve/" + SOURCE_REVISION
                       + "/onnx/model_quantized.onnx",
                 "local": "source-model_quantized.onnx", "metadata": False,
                 "bytes": GRAPH_BYTES, "maximum_bytes": GRAPH_BYTES, "sha256": GRAPH_SHA256}
    tokenizer_row = {"url": "https://huggingface.co/" + OFFICIAL_REPO + "/resolve/" + OFFICIAL_REVISION
                           + "/tokenizer.json",
                     "local": "tokenizer.json", "metadata": False, "bytes": TOKENIZER_BYTES,
                     "maximum_bytes": TOKENIZER_BYTES, "sha256": TOKENIZER_SHA256}
    source_path = graph_directory / graph_row["local"]
    resource_directory = output / "resource"
    metadata_directory = output / "metadata"
    try:
        report["process_bounds"] = set_process_bounds()
        report["source_before"] = source_identity(expected)
        onnx, versions = verify_reader()
        report["reader_versions"] = versions
        graph_directory.mkdir(mode=0o700, parents=False, exist_ok=False)
        resource_directory.mkdir(mode=0o700, exist_ok=False)
        metadata_directory.mkdir(mode=0o700, exist_ok=False)
        deadline = monotonic() + ACQUISITION_SECONDS
        report["stage"] = "metadata"
        def acquire(row, destination):
            entry = {"pin": dict(row), "download": {}}
            report["downloads"].append(entry)
            download_first(row, destination, output, deadline, entry["download"], report["download_budget"], save)
            report["scratch_bytes"] = scratch_size(output, graph_directory)
            return destination
        apis = {}
        for label, repo, revision in (("official", OFFICIAL_REPO, OFFICIAL_REVISION),
                                      ("publisher", SOURCE_REPO, SOURCE_REVISION)):
            row = {"url": "https://huggingface.co/api/models/" + repo + "/revision/" + revision + "?blobs=true",
                   "local": label + "-api.json", "metadata": True, "maximum_bytes": 512 * 1024}
            path = acquire(row, metadata_directory / row["local"])
            value = decode(path.read_bytes())
            require(type(value) is dict and value.get("id") == repo and value.get("sha") == revision
                    and value.get("gated") is False and value.get("private") is False
                    and type(value.get("siblings")) is list and len(value["siblings"]) <= 128,
                    "Frozen public publisher API identity differs.")
            rows = {}
            for item in value["siblings"]:
                require(type(item) is dict and type(item.get("rfilename")) is str
                        and item["rfilename"] not in rows, "Invalid or duplicate publisher file inventory.")
                rows[item["rfilename"]] = item
            apis[label] = rows
        def require_pointer(label, path, size, digest):
            row = apis[label].get(path, {})
            require(row.get("size") == size and type(row.get("lfs")) is dict
                    and row["lfs"].get("size") == size and row["lfs"].get("sha256") == digest,
                    "Published immutable LFS object identity differs.")
        require_pointer("publisher", "onnx/model_quantized.onnx", GRAPH_BYTES, GRAPH_SHA256)
        require_pointer("publisher", "tokenizer.json", TOKENIZER_BYTES, TOKENIZER_SHA256)
        require_pointer("official", "tokenizer.json", TOKENIZER_BYTES, TOKENIZER_SHA256)
        require_pointer("official", "model.safetensors", OFFICIAL_WEIGHT_BYTES, OFFICIAL_WEIGHT_SHA256)
        for path, local, size, blob in OFFICIAL_SMALL:
            item = apis["official"].get(path, {})
            require(item.get("size") == size and item.get("blobId") == blob,
                    "Official small-file Git identity differs.")
            row = exact_small_row(OFFICIAL_REPO, OFFICIAL_REVISION, path, local, size, blob)
            acquire(row, metadata_directory / local)
        for path, local in (("README.md", "publisher-README.md"), ("config.json", "publisher-config.json")):
            item = apis["publisher"].get(path, {})
            require(type(item.get("size")) is int and 0 < item["size"] <= 65536
                    and type(item.get("blobId")) is str and re.fullmatch("[0-9a-f]{40}", item["blobId"]),
                    "Publisher metadata file identity is unavailable.")
            row = exact_small_row(SOURCE_REPO, SOURCE_REVISION, path, local, item["size"], item["blobId"])
            acquire(row, metadata_directory / local)
        for label, repo, revision, path, size, digest in (
                ("source-graph", SOURCE_REPO, SOURCE_REVISION, "onnx/model_quantized.onnx", GRAPH_BYTES, GRAPH_SHA256),
                ("official-tokenizer", OFFICIAL_REPO, OFFICIAL_REVISION, "tokenizer.json", TOKENIZER_BYTES, TOKENIZER_SHA256)):
            expected_pointer = lfs_pointer(digest, size)
            row = {"url": "https://huggingface.co/" + repo + "/raw/" + revision + "/" + path,
                   "local": label + ".lfs", "metadata": True,
                   "bytes": len(expected_pointer), "maximum_bytes": len(expected_pointer),
                   "sha256": sha256(expected_pointer).hexdigest()}
            pointer_path = acquire(row, metadata_directory / row["local"])
            require(pointer_path.read_bytes() == expected_pointer, "Original LFS pointer bytes differ.")
        official = decode((metadata_directory / "official-config.json").read_bytes())
        publisher = decode((metadata_directory / "publisher-config.json").read_bytes())
        logit = decode((metadata_directory / "official-logit-config.json").read_bytes())
        validate_config(official, publisher, logit)
        official_header = top_header((metadata_directory / "official-README.md").read_bytes())
        publisher_header = top_header((metadata_directory / "publisher-README.md").read_bytes())
        require(official_header.get("license") == "apache-2.0"
                and publisher_header.get("license") == "apache-2.0"
                and publisher_header.get("base_model") == OFFICIAL_REPO,
                "Original licensing or derivative base-model declaration differs.")
        report["metadata_verification"] = {
            "status": "PASS", "official_license": official_header["license"],
            "publisher_license": publisher_header["license"], "publisher_base_model": publisher_header["base_model"],
            "official_weight_pointer_only": {"bytes": OFFICIAL_WEIGHT_BYTES, "sha256": OFFICIAL_WEIGHT_SHA256,
                                             "weight_body_downloaded": False},
            "official_scoring_tokens": logit,
            "official_and_publisher_tokenizer_bytes_identical": True}
        report["stage"] = "acquisition"
        save()
        acquire(graph_row, source_path)
        tokenizer_path = acquire(tokenizer_row, resource_directory / "tokenizer.json")
        report["tokenizer_contract"] = verify_tokenizer(tokenizer_path.read_bytes())
        remaining(deadline)
        report["stage"] = "protobuf_transform"
        transform_deadline = monotonic() + TRANSFORM_SECONDS
        report["source_graph_before"] = file_identity(source_path, transform_deadline)
        verify_identity(report["source_graph_before"], graph_row)
        save()
        model = onnx.load_model(str(source_path), format="protobuf", load_external_data=False)
        try:
            report["original_graph"] = graph_inventory(onnx, model, transform_deadline)
            report["observed_output_tail"] = observed_tail(model)
            save()
            transformed = compact_head(onnx, model, transform_deadline)
            require(transformed.pop("original_graph") == report["original_graph"],
                    "Original graph provenance changed before the fixed rewrite.")
            report["transformation"] = transformed
            output_bytes = model.ByteSize()
            require(0 < output_bytes <= MAX_DERIVED_BYTES, "Derived graph exceeds its fixed file bound.")
            temporary = resource_directory / "model_no_yes.onnx.partial"
            destination = resource_directory / "model_no_yes.onnx"
            require(not temporary.exists() and not destination.exists(), "Refusing to overwrite a derived resource.")
            remaining(transform_deadline)
            onnx.save_model(model, str(temporary), save_as_external_data=False)
            remaining(transform_deadline)
            require(temporary.stat().st_size == output_bytes, "Derived protobuf size differs from its computed size.")
            temporary.rename(destination)
        finally:
            del model
            gc.collect()
        # The checker reads serialized structure only and executes no model op.
        onnx.checker.check_model(str(destination), full_check=False)
        remaining(transform_deadline)
        report["derived_graph"] = file_identity(destination, transform_deadline)
        report["derived_graph"]["path"] = "resource/model_no_yes.onnx"
        report["tokenizer_after"] = file_identity(tokenizer_path, transform_deadline)
        verify_identity(report["tokenizer_after"], tokenizer_row)
        report["source_graph_after"] = file_identity(source_path, transform_deadline)
        verify_identity(report["source_graph_after"], graph_row)
        require(report["source_graph_before"] == report["source_graph_after"],
                "The original publisher graph changed during transformation.")
        report["scratch_bytes"] = scratch_size(output, graph_directory)
        report["stage"] = "complete"
        report["execution_status"] = "COMPLETE"
    except BaseException as exc:
        report["execution_status"] = "ERROR"
        report["first_error"] = {"stage": report["stage"], **safe_error(exc)}
        if report["stage"] == "protobuf_transform" and not isinstance(exc, PreparationError):
            report["first_error"]["local_decoder_message"] = str(exc)[:2000]
    finally:
        try:
            report["source_after"] = source_identity(expected)
            report["source_unchanged"] = report.get("source_before") == report["source_after"]
            require(report["source_unchanged"], "Source identity changed during preparation.")
        except BaseException as exc:
            error = {"stage": "source_after", **safe_error(exc)}
            if report["first_error"] is None:
                report["first_error"] = error
            else:
                report["secondary_errors"].append(error)
            report["execution_status"] = "ERROR"
        if source_path.is_file() and "source_graph_after" not in report:
            try:
                report["source_graph_after"] = file_identity(source_path, began + HARD_SECONDS - 10)
                verify_identity(report["source_graph_after"], graph_row)
            except BaseException as exc:
                report["secondary_errors"].append({"stage": "source_graph_after", **safe_error(exc)})
                report["execution_status"] = "ERROR"
        save()
    return 0 if report["execution_status"] == "COMPLETE" else 2


def frame_receipt(raw):
    require(len(raw) <= MAX_RECEIPT_BYTES, "Preparation frame exceeds its fixed byte limit.")
    digest = sha256(raw).hexdigest()
    encoded = base64.b64encode(raw).decode("ascii")
    chunks = [encoded[i:i + 16384] for i in range(0, len(encoded), 16384)]
    lines = ["P8_QWEN3_PREPARATION_ONLY_BEGIN " + json.dumps(
        {"bytes": len(raw), "sha256": digest, "chunks": len(chunks)}, sort_keys=True)]
    lines.extend("P8_QWEN3_PREPARATION_ONLY_CHUNK %d/%d %s" % (i + 1, len(chunks), chunk)
                 for i, chunk in enumerate(chunks))
    lines.append("P8_QWEN3_PREPARATION_ONLY_END " + digest)
    return "\n".join(lines) + "\n"


def supervise(expected, output, graph_directory):
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    began = monotonic()
    record = {"status": "PREPARATION_ONLY", "child_attempts": 1, "hard_seconds": HARD_SECONDS,
              "termination_grace_seconds": KILL_SECONDS, "timed_out": False,
              "exit_code": None, "stop_confirmed": False, "model_calls": 0,
              "automatic_retry": False}
    process_path = output / "process.json"
    checkpoint(process_path, record)
    child = None
    try:
        with (output / "stdout.txt").open("xb") as stdout, (output / "stderr.txt").open("xb") as stderr:
            child = subprocess.Popen(
                [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "run",
                 "--expected-source", expected, "--output", str(output),
                 "--graph-directory", str(graph_directory)],
                stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, start_new_session=True)
            record["pid"] = child.pid
            checkpoint(process_path, record)
            try:
                record["exit_code"] = child.wait(timeout=HARD_SECONDS)
            except subprocess.TimeoutExpired:
                record["timed_out"] = True
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    record["exit_code"] = child.wait(timeout=KILL_SECONDS)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    record["exit_code"] = child.wait(timeout=KILL_SECONDS)
            record["stop_confirmed"] = child.poll() is not None
    except BaseException as exc:
        record["supervisor_error"] = safe_error(exc)
        if child is not None and child.poll() is None:
            os.killpg(child.pid, signal.SIGKILL)
            try:
                child.wait(timeout=KILL_SECONDS)
            except subprocess.TimeoutExpired:
                pass
        record["stop_confirmed"] = child is not None and child.poll() is not None
    try:
        record["source_after"] = source_identity(expected)
    except BaseException as exc:
        record["source_after_error"] = safe_error(exc)
    record["elapsed_seconds"] = round(monotonic() - began, 6)
    checkpoint(process_path, record)
    receipt = output / "preparation.json"
    if receipt.is_file():
        raw = receipt.read_bytes()
        report = decode(raw)
        summary = {"status": "PREPARATION_ONLY", "execution_status": report.get("execution_status"),
                   "first_error": report.get("first_error"), "process": record,
                   "metadata": report.get("metadata_verification"),
                   "download_budget": report.get("download_budget"),
                   "derived_graph": report.get("derived_graph"),
                   "output_contract": report.get("transformation", {}).get("output_contract"),
                   "quantizer_scope": report.get("transformation", {}).get("tail", {}).get("quantizer_input_scope"),
                   "source_unchanged": report.get("source_unchanged"),
                   "receipt_bytes": len(raw), "receipt_sha256": sha256(raw).hexdigest(),
                   "model_calls": 0, "quality_acceptance": "NOT_ASSESSED", "previous_first_outcomes": "UNCHANGED"}
        print(json.dumps(summary, sort_keys=True), flush=True)
        print(frame_receipt(raw), end="", flush=True)
    else:
        print(json.dumps({"status": "PREPARATION_ONLY", "receipt": "UNAVAILABLE", "process": record},
                         sort_keys=True), flush=True)
    stderr_path = output / "stderr.txt"
    if stderr_path.is_file() and stderr_path.stat().st_size:
        print("PREPARATION_ONLY bounded original stderr follows:", file=sys.stderr)
        with stderr_path.open("rb") as stream:
            print(stream.read(16384).decode("utf-8", errors="replace"), file=sys.stderr)
    return 0 if (record["exit_code"] == 0 and record["stop_confirmed"] and not record["timed_out"]
                 and "source_after_error" not in record) else 2

def self_test():
    """Only tiny synthetic protobufs, inert transport and pure arithmetic."""
    import io
    import tempfile
    import unittest
    from unittest.mock import patch
    import numpy as np
    onnx, versions = verify_reader()

    class Controls(unittest.TestCase):
        def fixture(self, *, unsigned=False, per_channel=False):
            dtype = np.uint8 if unsigned else np.int8
            weights = (np.arange(32).reshape(4, 8) - 15 + (120 if unsigned else 0)).astype(dtype)
            zeros = (np.arange(8) + (110 if unsigned else -3)).astype(dtype) if per_channel else np.asarray(110 if unsigned else -3, dtype=dtype)
            scales = np.asarray([0.125, 0.25, 0.5, 1, 2, 4, 8, 16] if per_channel else 0.125, dtype=np.float32)
            tensors = [onnx.numpy_helper.from_array(weights, "weight"),
                       onnx.numpy_helper.from_array(zeros, "zero"),
                       onnx.numpy_helper.from_array(scales, "weight_scale"),
                       onnx.numpy_helper.from_array(np.asarray(0.5, dtype=np.float32), "prior_bias")]
            nodes = [
                onnx.helper.make_node("Add", ["input_hidden", "prior_bias"], ["whole_hidden"], name="prior"),
                onnx.helper.make_node("DynamicQuantizeLinear", ["whole_hidden"], ["qa", "as", "az"], name="original_quantizer"),
                onnx.helper.make_node("MatMulInteger", ["qa", "weight", "az", "zero"], ["integer"], name="original_head"),
                onnx.helper.make_node("Cast", ["integer"], ["cast"], to=onnx.TensorProto.FLOAT, name="original_cast"),
                onnx.helper.make_node("Mul", ["as", "weight_scale"], ["combined_scale"], name="original_scale"),
                onnx.helper.make_node("Mul", ["cast", "combined_scale"], ["logits"], name="original_dequantize"),
            ]
            graph = onnx.helper.make_graph(
                nodes, "inert_no_yes_fixture",
                [onnx.helper.make_tensor_value_info("input_hidden", onnx.TensorProto.FLOAT, [1, 3, 4])],
                [onnx.helper.make_tensor_value_info("logits", onnx.TensorProto.FLOAT, [1, 3, 8])], tensors)
            return onnx.helper.make_model(graph, opset_imports=[onnx.helper.make_opsetid("", 13)])

        def rewrite(self, model):
            return compact_head(onnx, model, monotonic() + 10,
                                vocabulary_size=8, hidden_size=4, token_ids=(2, 5))

        def reject(self, change):
            model = self.fixture()
            change(model)
            with self.assertRaises(PreparationError):
                self.rewrite(model)

        def test_scalar_signed_head_arithmetic(self):
            self.check_arithmetic(unsigned=False, per_channel=False)

        def test_scalar_unsigned_head_arithmetic(self):
            self.check_arithmetic(unsigned=True, per_channel=False)

        def test_channel_signed_head_arithmetic(self):
            self.check_arithmetic(unsigned=False, per_channel=True)

        def test_channel_unsigned_head_arithmetic(self):
            self.check_arithmetic(unsigned=True, per_channel=True)

        def check_arithmetic(self, *, unsigned, per_channel):
            model = self.fixture(unsigned=unsigned, per_channel=per_channel)
            original = {t.name: onnx.numpy_helper.to_array(t).copy() for t in model.graph.initializer}
            full_quantized = [[0, 3, 9, 255], [22, 54, 66, 177], [8, 16, 32, 64]]
            activation_zero, activation_scale = 11, np.float32(0.25)
            def parameter(value, column):
                return value.item() if value.ndim == 0 else value[column].item()
            def reference(row, weights, zero, scale, column):
                total = sum((int(row[k]) - activation_zero) *
                            (int(weights[k, column]) - int(parameter(zero, column))) for k in range(4))
                return np.float32(np.float32(total) * np.float32(activation_scale * parameter(scale, column))).item()
            expected = [reference(full_quantized[-1], original["weight"], original["zero"],
                                  original["weight_scale"], i) for i in (2, 5)]
            result = self.rewrite(model)
            selected = {t.name: onnx.numpy_helper.to_array(t) for t in model.graph.initializer}
            actual = [reference(full_quantized[-1], selected["__res11_p8_no_yes__weight"],
                                selected["__res11_p8_no_yes__zero"], selected["__res11_p8_no_yes__scale"], i)
                      for i in (0, 1)]
            self.assertEqual(actual, expected)
            self.assertNotEqual(expected[0], expected[1])
            self.assertEqual(float(actual[1]) - float(actual[0]), float(expected[1]) - float(expected[0]))
            self.assertEqual(result["tail"]["selected_token_ids_in_output_order"], [2, 5])
            self.assertEqual(result["output_contract"]["order"], ["no", "yes"])
            onnx.checker.check_model(model, full_check=False)

        def test_preceding_nodes_and_quantizer_bytes_exact(self):
            model = self.fixture()
            before = [proto_bytes(node) for node in model.graph.node]
            result = self.rewrite(model)
            mapping = result["tail"]["original_to_derived_node_indices"]
            for index in (0, 1, 3, 5):
                self.assertEqual(before[index], proto_bytes(model.graph.node[mapping[str(index)]]))
            self.assertEqual(model.graph.node[1].input[0], "whole_hidden")
            self.assertEqual(result["tail"]["quantizer_input_scope"], "COMPLETE_ORIGINAL_HIDDEN_TENSOR")

        def test_gather_after_quantization_at_final_position(self):
            model = self.fixture()
            self.rewrite(model)
            gather = model.graph.node[2]
            self.assertEqual(gather.op_type, "Gather")
            self.assertEqual(list(gather.input), ["qa", "__res11_p8_no_yes__last_index"])
            self.assertEqual([(a.name, a.i) for a in gather.attribute], [("axis", 1)])
            indices = next(t for t in model.graph.initializer if t.name == gather.input[1])
            self.assertEqual(onnx.numpy_helper.to_array(indices).tolist(), [-1])
            self.assertEqual(model.graph.node[3].input[0], gather.output[0])

        def test_moving_quantizer_before_whole_sequence_would_change_scale(self):
            # A nonfinal extreme is intentionally part of the original scale.
            whole = [-20.0, 40.0, 1.0, 2.0, 3.0, 4.0]
            final = whole[-4:]
            original_scale = (max(0.0, max(whole)) - min(0.0, min(whole))) / 255.0
            wrongly_local_scale = (max(0.0, max(final)) - min(0.0, min(final))) / 255.0
            self.assertNotEqual(original_scale, wrongly_local_scale)
            model = self.fixture()
            self.rewrite(model)
            self.assertEqual(model.graph.node[1].op_type, "DynamicQuantizeLinear")
            self.assertEqual(model.graph.node[1].input[0], "whole_hidden")

        def test_no_yes_weight_order_and_orientation(self):
            model = self.fixture()
            weight = onnx.numpy_helper.to_array(model.graph.initializer[0]).copy()
            self.rewrite(model)
            reduced = next(t for t in model.graph.initializer if t.name == "__res11_p8_no_yes__weight")
            self.assertEqual(list(reduced.dims), [4, 2])
            self.assertEqual(onnx.numpy_helper.to_array(reduced).tolist(), weight[:, [2, 5]].tolist())

        def test_wrong_weight_orientation_rejected(self):
            self.reject(lambda m: m.graph.initializer[0].dims.__setitem__(slice(None), [8, 4]))

        def test_shared_or_tied_weight_rejected(self):
            def change(model):
                model.graph.node.extend([onnx.helper.make_node("Identity", ["weight"], ["other_weight_use"])])
            self.reject(change)

        def test_shared_scale_and_zero_preserved(self):
            model = self.fixture()
            model.graph.node.extend([
                onnx.helper.make_node("Identity", ["weight_scale"], ["other_scale"]),
                onnx.helper.make_node("Identity", ["zero"], ["other_zero"])])
            before = {t.name: proto_bytes(t) for t in model.graph.initializer}
            self.rewrite(model)
            retained = {t.name: proto_bytes(t) for t in model.graph.initializer}
            for name in ("weight_scale", "zero", "prior_bias"):
                self.assertEqual(retained[name], before[name])

        def test_float_or_implicit_integer_head_rejected(self):
            self.reject(lambda m: setattr(m.graph.node[2], "op_type", "MatMul"))
            self.reject(lambda m: m.graph.node[2].input.__delitem__(slice(2, None)))

        def test_head_attributes_and_custom_domain_rejected(self):
            self.reject(lambda m: m.graph.node[2].attribute.extend([onnx.helper.make_attribute("transB", 1)]))
            self.reject(lambda m: setattr(m.graph.node[2], "domain", "custom"))

        def test_changed_activation_quantizer_rejected(self):
            self.reject(lambda m: setattr(m.graph.node[1], "op_type", "QuantizeLinear"))
            self.reject(lambda m: m.graph.node[2].input.__setitem__(2, "zero"))
            self.reject(lambda m: m.graph.node[4].input.__setitem__(0, "prior_bias"))

        def test_nonfloat_cast_or_extra_tail_rejected(self):
            self.reject(lambda m: setattr(m.graph.node[3].attribute[0], "i", onnx.TensorProto.DOUBLE))
            def extra(model):
                model.graph.node[5].output[0] = "before_extra"
                model.graph.node.extend([onnx.helper.make_node("Identity", ["before_extra"], ["logits"])])
            self.reject(extra)

        def test_shared_intermediates_rejected(self):
            for name in ("integer", "cast", "combined_scale", "logits"):
                with self.subTest(name=name):
                    self.reject(lambda m: m.graph.node.extend([onnx.helper.make_node("Identity", [name], ["extra"])]))

        def test_bad_parameter_shape_dtype_and_scale_rejected(self):
            self.reject(lambda m: m.graph.initializer[1].dims.extend([2, 4]))
            self.reject(lambda m: setattr(m.graph.initializer[1], "data_type", onnx.TensorProto.UINT8))
            for value in (0.0, -1.0, float("inf"), float("nan")):
                with self.subTest(value=value):
                    self.reject(lambda m: m.graph.initializer[2].CopyFrom(
                        onnx.numpy_helper.from_array(np.asarray(value, dtype=np.float32), "weight_scale")))

        def test_missing_or_wrong_logits_abi_rejected(self):
            self.reject(lambda m: setattr(m.graph.output[0], "name", "other"))
            self.reject(lambda m: setattr(m.graph.output[0].type.tensor_type, "elem_type", onnx.TensorProto.DOUBLE))
            self.reject(lambda m: setattr(m.graph.output[0].type.tensor_type.shape.dim[2], "dim_value", 7))

        def test_other_outputs_removed_but_nodes_preserved(self):
            model = self.fixture()
            model.graph.output.extend([onnx.helper.make_tensor_value_info("whole_hidden", onnx.TensorProto.FLOAT, [1, 3, 4])])
            inputs = [proto_bytes(value) for value in model.graph.input]
            result = self.rewrite(model)
            self.assertEqual([proto_bytes(value) for value in model.graph.input], inputs)
            self.assertEqual(len(model.graph.output), 1)
            self.assertEqual(value_record(onnx, model.graph.output[0])["shape"], [1, 2])
            self.assertEqual(result["output_contract"]["dtype"], "float32")

        def test_external_data_and_nested_graph_rejected(self):
            def external(model):
                model.graph.initializer[0].data_location = onnx.TensorProto.EXTERNAL
                entry = model.graph.initializer[0].external_data.add()
                entry.key, entry.value = "location", "NEVER_OPEN.bin"
            self.reject(external)
            def external_constant(model):
                tensor = onnx.helper.make_tensor("outside", onnx.TensorProto.FLOAT, [1], [0.0])
                tensor.data_location = onnx.TensorProto.EXTERNAL
                entry = tensor.external_data.add()
                entry.key, entry.value = "location", "NEVER_OPEN_ATTRIBUTE.bin"
                model.graph.node.extend([onnx.helper.make_node("Constant", [], ["outside_value"], value=tensor)])
            self.reject(external_constant)
            def nested(model):
                model.graph.node[0].attribute.extend([onnx.helper.make_attribute("body", onnx.helper.make_graph([], "nested", [], []))])
            self.reject(nested)

        def test_duplicate_producer_initializer_and_reserved_names_rejected(self):
            self.reject(lambda m: m.graph.initializer.add().CopyFrom(m.graph.initializer[0]))
            self.reject(lambda m: m.graph.node[0].output.__setitem__(0, "qa"))
            def reserved(model):
                model.graph.initializer.extend([onnx.numpy_helper.from_array(np.asarray(0, dtype=np.int64),
                                                                             "__res11_p8_no_yes__last_index")])
            self.reject(reserved)

        def test_opset_and_cooperative_deadline_rejected(self):
            self.reject(lambda m: setattr(m.opset_import[0], "version", 12))
            with self.assertRaises(PreparationError):
                compact_head(onnx, self.fixture(), monotonic() - 1, vocabulary_size=8, hidden_size=4, token_ids=(2, 5))

        def test_observed_unsupported_tail_retains_original_protobuf(self):
            model = self.fixture()
            model.graph.node[5].op_type = "Add"
            observed = observed_tail(model)
            original = next(row for row in observed["nodes"] if row["index"] == 5)
            self.assertEqual(base64.b64decode(original["protobuf_base64"], validate=True), proto_bytes(model.graph.node[5]))
            with self.assertRaises(PreparationError):
                self.rewrite(model)

        def test_midpoint_preserves_inclusive_mask_without_observed_boundary(self):
            result = center_positive_boundary([-7.0, -3.0, 1.0, 1.0, 2.0], [False, False, True, False, True])
            self.assertEqual(result["cutoff"], -1.0)
            self.assertEqual(result["predictions"], [False, False, True, True, True])
            self.assertNotIn(result["cutoff"], [-7.0, -3.0, 1.0, 1.0, 2.0])
            self.assertEqual(result["ordinary_parity"], "EXACT_REQUIRED")
            self.assertIsNone(result["epsilon"])

        def test_midpoint_uses_positive_minimum_and_adjacent_score(self):
            result = center_positive_boundary([-100.0, 0.0, 2.0, 10.0], [False, False, True, True])
            self.assertEqual((result["lower"], result["upper"], result["cutoff"]), (0.0, 2.0, 1.0))
            self.assertFalse(result["negative_labels_used_to_choose_interval"])

        def test_no_midpoint_or_nonfinite_values_fail_closed(self):
            for scores, positives in (([1.0, 1.0], [True, False]),
                                       ([1.0, math.nextafter(1.0, math.inf)], [False, True]),
                                       ([float("nan"), 2.0], [False, True]),
                                       ([0.0, 1.0], [False, False])):
                with self.subTest(scores=scores), self.assertRaises(PreparationError):
                    center_positive_boundary(scores, positives)

        def tokenizer_bytes(self, **changes):
            value = {"model": {"type": "BPE", "vocab": {"no": NO_TOKEN, "yes": YES_TOKEN}},
                     "truncation": None, "padding": None}
            value.update(changes)
            return canonical(value)

        def test_official_token_ids_and_no_hidden_truncation(self):
            actual = verify_tokenizer(self.tokenizer_bytes())
            self.assertEqual((actual["no_token"], actual["yes_token"]), (2152, 9693))
            for key in ("truncation", "padding"):
                with self.subTest(key=key), self.assertRaises(PreparationError):
                    verify_tokenizer(self.tokenizer_bytes(**{key: {"max_length": 512}}))

        def test_wrong_tokenizer_ids_rejected(self):
            with self.assertRaises(PreparationError):
                verify_tokenizer(self.tokenizer_bytes(model={"type": "BPE", "vocab": {"no": YES_TOKEN, "yes": NO_TOKEN}}))

        def test_fixed_budgets_and_no_resource_choice(self):
            self.assertEqual(MAX_DOWNLOAD_BYTES, 1232864602)
            self.assertEqual((GRAPH_BYTES, TOKENIZER_BYTES), (1219344796, 11422654))
            self.assertEqual((MAX_PAIR_TOKENS, MAX_PAIRS), (512, 4))
            self.assertEqual((ACQUISITION_SECONDS, TRANSFORM_SECONDS, HARD_SECONDS), (420.0, 240.0, 900.0))
            self.assertEqual((MAX_ADDRESS_BYTES, MAX_SCRATCH_BYTES), (8589934592, 6442450944))
            self.assertEqual(len(SOURCE_PATHS), 2)
            self.assertFalse(any(name == "onnxruntime" or name.startswith("onnxruntime.")
                                 or name == "torch" or name.startswith("torch.") for name in sys.modules))

        def test_url_and_redirect_boundaries(self):
            for url in ("http://huggingface.co/file", "https://evil.example/file",
                        "https://huggingface.co.evil.example/file", "https://x@huggingface.co/file",
                        "https://huggingface.co:444/file", "https://huggingface.co/file#fragment"):
                with self.subTest(url=url), self.assertRaises(PreparationError):
                    checked_url(url)
            redirect = PublisherRedirects()
            original = Request("https://huggingface.co/test", data=b"never-forward",
                               headers={"Authorization": "inert-secret", "Cookie": "inert"})
            for _ in range(5):
                request = redirect.redirect_request(original, None, 302, "", {}, "https://cas-bridge.xethub.hf.co/test")
                self.assertEqual(request.get_method(), "GET")
                self.assertIsNone(request.data)
                self.assertNotIn("Authorization", request.headers)
                self.assertNotIn("Cookie", request.headers)
            with self.assertRaises(PreparationError):
                redirect.redirect_request(original, None, 302, "", {}, "https://huggingface.co/test")

        def fake_download(self, body=b"abc", *, digest=None, length="3", encoding=None,
                          status=200, metadata=False, initial_metadata=0, blob=None):
            class Response(io.BytesIO):
                def geturl(self):
                    return "https://huggingface.co/test"
            response = Response(body)
            response.status = status
            response.headers = {}
            if length is not None:
                response.headers["Content-Length"] = length
            if encoding is not None:
                response.headers["Content-Encoding"] = encoding
            row = {"url": "https://huggingface.co/test", "metadata": metadata,
                   "bytes": 3, "maximum_bytes": 3, "sha256": digest or sha256(b"abc").hexdigest()}
            if blob is not None:
                row["git_blob"] = blob
            budget = {"bytes": 0, "metadata_bytes": initial_metadata}
            with tempfile.TemporaryDirectory() as directory:
                root, record = Path(directory), {}
                with patch(__name__ + ".build_opener") as factory:
                    factory.return_value.open.return_value = response
                    try:
                        download_first(row, root / "body", root, monotonic() + 5, record, budget, lambda: None)
                        self.assertEqual((root / "body").read_bytes(), b"abc")
                    finally:
                        self.assertEqual(factory.return_value.open.call_count, 1)
            return record

        def test_inert_exact_single_body_and_git_pin(self):
            self.assertEqual(self.fake_download(blob=git_blob(b"abc"))["status"], "VERIFIED")

        def test_inert_body_hash_size_and_git_mismatches(self):
            for kwargs in ({"digest": "0" * 64}, {"body": b"ab", "length": None},
                           {"body": b"abcd", "length": None}, {"blob": "0" * 40}):
                with self.subTest(kwargs=kwargs), self.assertRaises(PreparationError):
                    self.fake_download(**kwargs)

        def test_inert_body_header_and_aggregate_bound(self):
            for kwargs in ({"length": "4"}, {"length": "x"}, {"encoding": "gzip"},
                           {"status": 206}, {"metadata": True, "initial_metadata": MAX_METADATA_BYTES - 2}):
                with self.subTest(kwargs=kwargs), self.assertRaises(PreparationError):
                    self.fake_download(**kwargs)

        def test_lfs_pointer_is_exact_and_metadata_json_is_strict(self):
            pointer = lfs_pointer(GRAPH_SHA256, GRAPH_BYTES)
            self.assertTrue(pointer.endswith(b"\n"))
            self.assertIn(b"size 1219344796\n", pointer)
            for raw in (b'{"a":1,"a":2}', b'{"a":NaN}'):
                with self.assertRaises(PreparationError):
                    decode(raw)
            with self.assertRaises(ValueError):
                canonical({"bad": float("nan")})

        def test_receipt_framing_preserves_full_unicode_and_multiple_chunks(self):
            raw = canonical({"status": "PREPARATION_ONLY", "test": "\u0442\u0435\u0441\u0442" * 2000})
            lines = frame_receipt(raw).splitlines()
            metadata = json.loads(lines[0].split(" ", 1)[1])
            encoded = "".join(line.split(" ", 2)[2] for line in lines[1:-1])
            self.assertGreater(metadata["chunks"], 1)
            self.assertEqual(base64.b64decode(encoded, validate=True), raw)
            self.assertEqual(metadata["bytes"], len(raw))
            self.assertEqual(metadata["sha256"], sha256(raw).hexdigest())
            self.assertEqual(lines[-1].split(" ", 1)[1], metadata["sha256"])

        def test_receipt_limit_and_error_url_redaction(self):
            with self.assertRaises(PreparationError):
                frame_receipt(b"x" * (MAX_RECEIPT_BYTES + 1))
            self.assertNotIn("secret", json.dumps(safe_error(ValueError("https://example/?secret"))))

        def test_regular_empty_file_is_a_valid_identity(self):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "empty"
                path.write_bytes(b"")
                self.assertEqual(file_identity(path, monotonic() + 5),
                                 {"bytes": 0, "sha256": sha256(b"").hexdigest()})
                link = Path(directory) / "link"
                link.symlink_to(path)
                with self.assertRaises(PreparationError):
                    file_identity(link, monotonic() + 5)

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Controls)
    result = unittest.TextTestRunner(verbosity=2, stream=sys.stderr).run(suite)
    summary = {"status": "PREPARATION_ONLY", "execution_status": "PASS" if result.wasSuccessful() else "FAIL",
               "controls": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
               "skipped": len(result.skipped), "reader_versions": versions,
               "publisher_requests": 0, "model_calls": 0, "quality_evaluations": 0,
               "quality_acceptance": "NOT_ASSESSED", "production_activation": False}
    print(json.dumps(summary, sort_keys=True), flush=True)
    return 0 if result.wasSuccessful() and not result.skipped else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("self-test", "supervise", "run"))
    parser.add_argument("--expected-source")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--graph-directory", type=Path)
    args = parser.parse_args()
    if args.mode == "self-test":
        require(args.expected_source is None and args.output is None and args.graph_directory is None,
                "Inert controls accept no resource or source override.")
        return self_test()
    require(os.environ.get("GITHUB_RUN_ATTEMPT") == "1", "Only the original first workflow attempt is eligible.")
    require(args.expected_source is not None and args.output is not None and args.graph_directory is not None,
            "Preparation requires the fixed workflow source and two fresh output directories.")
    require(args.output.resolve() != args.graph_directory.resolve()
            and not args.output.resolve().is_relative_to(args.graph_directory.resolve())
            and not args.graph_directory.resolve().is_relative_to(args.output.resolve()),
            "Output receipts and original graph directories must be disjoint.")
    if args.mode == "supervise":
        return supervise(args.expected_source, args.output, args.graph_directory)
    require(args.output.is_dir() and not args.output.is_symlink(), "Child output directory must already exist.")
    return prepare_once(args.expected_source, args.output, args.graph_directory)


if __name__ == "__main__":
    raise SystemExit(main())
