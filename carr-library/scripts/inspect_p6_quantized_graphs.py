"""DIAGNOSTIC_ONLY: inspect two fixed publisher ONNX graphs without inference.

The official pinned ONNX reader decodes protobuf metadata. It never executes an
operator, imports ONNX Runtime, reads external tensor data, or changes a model.
The first P6 development, ordinary FAIL and qualifier INVALID remain unchanged.
"""
import argparse
import base64
from collections import Counter
import gc
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPOSITORY = "onnx-community/gte-multilingual-reranker-base"
REVISION = "5807a06097ed1e68331fec2201751ccaf356d96b"
GRAPHS = (
    {"label": "original_p6", "path": "onnx/model_quantized.onnx",
     "bytes": 340858200, "sha256": "ccf51dba7f8aa9205753761cfaa68c55f741792501463a3bf25d7e5bcdac7c35"},
    {"label": "publisher_uint8", "path": "onnx/model_uint8.onnx",
     "bytes": 340858200, "sha256": "42593339249e2d0c3e3e0a28fe12c0b099d78ebc594e6d710db00d941580063f"},
)
READER_VERSIONS = {
    "onnx": "1.20.1", "numpy": "2.3.5", "protobuf": "6.33.2",
    "typing_extensions": "4.15.0", "ml_dtypes": "0.5.4",
}
ONNX_WHEEL_SHA256 = "9336b6b8e6efcf5c490a845f6afd7e041c89a56199aeda384ed7d58fb953b080"
ACQUISITION_SECONDS = 330.0
PARSE_SECONDS = 120.0
HARD_SECONDS = 480.0
KILL_SECONDS = 10.0
SOCKET_SECONDS = 20.0
CHUNK_BYTES = 64 * 1024
MAX_RECEIPT_BYTES = 1024 * 1024
MAX_GRAPH_RECEIPT_BYTES = 448 * 1024
MAX_NODES = 100000
MAX_INITIALIZERS = 100000
ALLOWED_HOSTS = frozenset({
    "huggingface.co", "cdn-lfs.huggingface.co", "cdn-lfs-us-1.huggingface.co",
    "cdn-lfs-eu-1.huggingface.co", "cas-bridge.xethub.hf.co",
    "us.aws.cdn.hf.co", "us.gcp.cdn.hf.co",
})
HEADERS = {"User-Agent": "Resonance-P6-Graph-Inspection/1", "Accept-Encoding": "identity"}
ROLES = {
    "MatMulInteger": {"A": 0, "B": 1, "A_zero_point": 2, "B_zero_point": 3},
    "ConvInteger": {"A": 0, "B": 1, "A_zero_point": 2, "B_zero_point": 3},
    "QLinearMatMul": {"A": 0, "A_scale": 1, "A_zero_point": 2,
                     "B": 3, "B_scale": 4, "B_zero_point": 5,
                     "Y_scale": 6, "Y_zero_point": 7},
    "QLinearConv": {"A": 0, "A_scale": 1, "A_zero_point": 2,
                   "B": 3, "B_scale": 4, "B_zero_point": 5,
                   "Y_scale": 6, "Y_zero_point": 7, "bias": 8},
}
SOURCE_PATHS = (
    "carr-library/scripts/inspect_p6_quantized_graphs.py",
    ".github/workflows/res11-p6-graph-inspection.yml",
)


class InspectionError(ValueError):
    """Only controlled local reasons are included in receipts."""


def require(condition, reason):
    if not condition:
        raise InspectionError(reason)


def safe_error(exc):
    return {"type": type(exc).__name__,
            "reason": str(exc) if isinstance(exc, InspectionError) else "Original exception message omitted to avoid signed transport URLs."}


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8")


def checkpoint(path, report):
    raw = canonical(report)
    require(len(raw) <= MAX_RECEIPT_BYTES, "Diagnostic receipt exceeds its frozen byte limit.")
    temporary = path.with_suffix(".partial")
    temporary.write_bytes(raw)
    temporary.replace(path)


def remaining(deadline):
    value = deadline - monotonic()
    require(value > 0, "Cooperative diagnostic deadline expired.")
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
        # A fresh public GET carries no original headers, credentials or body.
        return Request(newurl, headers=dict(HEADERS), method="GET")


def file_identity(path, deadline):
    remaining(deadline)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and not stat.S_ISLNK(before.st_mode),
            "Inspection requires an unlinked regular file.")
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
    require(size == after.st_size, "File length changed during inspection.")
    return {"bytes": size, "sha256": digest.hexdigest()}


def verify_identity(actual, row):
    require(actual == {"bytes": row["bytes"], "sha256": row["sha256"]},
            "Graph bytes differ from the exact publisher pin.")


def download_first(row, destination, output, deadline, record, save):
    """One GET and its bounded redirects, with no retry, resume or fallback."""
    url = "https://huggingface.co/" + REPOSITORY + "/resolve/" + REVISION + "/" + row["path"]
    checked_url(url)
    record.update(status="STARTED", requests_started=0, bytes_received=0,
                  sha256=None, response_status=None, redirects=[])
    save()
    partial = destination.with_suffix(".onnx.partial")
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
            request = Request(url, headers=dict(HEADERS), method="GET")
            with opener.open(request, timeout=min(SOCKET_SECONDS, remaining(deadline))) as response:
                record["response_status"] = response.status
                record["final_host"] = checked_url(response.geturl())
                record["redirects"] = list(redirects.hosts)
                require(response.status == 200, "Expected one complete HTTP 200 body.")
                require(response.headers.get("Content-Encoding") in (None, "identity"),
                        "Publisher response used a transformed content encoding.")
                length = response.headers.get("Content-Length")
                if length is not None:
                    require(length.isascii() and length.isdecimal() and int(length) == row["bytes"],
                            "Publisher Content-Length differs from the frozen graph size.")
                    record["content_length"] = int(length)
                while True:
                    remaining(deadline)
                    block = response.read(min(CHUNK_BYTES, row["bytes"] - record["bytes_received"] + 1))
                    if not block:
                        break
                    stream.write(block)
                    digest.update(block)
                    record["bytes_received"] += len(block)
                    require(record["bytes_received"] <= row["bytes"],
                            "Publisher body exceeds the exact graph byte limit.")
                stream.flush()
                os.fsync(stream.fileno())
        remaining(deadline)
        record["sha256"] = digest.hexdigest()
        verify_identity({"bytes": record["bytes_received"], "sha256": record["sha256"]}, row)
        partial.rename(destination)
        record["status"] = "VERIFIED"
    except BaseException as exc:
        record.update(status="ERROR", sha256=digest.hexdigest(),
                      redirects=list(redirects.hosts), error=safe_error(exc))
        if isinstance(exc, HTTPError):
            record["response_status"] = exc.code
            if monotonic() < deadline:
                try:
                    body = exc.read(8193)
                    name = row["label"] + "-first-http-error.bin"
                    (output / name).write_bytes(body[:8192])
                    record["first_http_error_body"] = {
                        "path": name, "bytes": len(body[:8192]),
                        "sha256": sha256(body[:8192]).hexdigest(), "truncated": len(body) > 8192}
                except Exception as body_error:
                    record["first_http_error_body"] = {"unavailable": type(body_error).__name__}
        save()
        raise
    save()


def dtype(onnx, value):
    try:
        name = onnx.TensorProto.DataType.Name(int(value))
    except ValueError:
        name = "UNRECOGNIZED"
    return {"number": int(value), "name": name}


def tensor_metadata(onnx, tensor):
    return {
        "dtype": dtype(onnx, tensor.data_type), "shape": list(tensor.dims),
        "data_location": int(tensor.data_location),
        "external_data": [{"key": x.key, "value": x.value} for x in tensor.external_data],
    }


def inspect_model(onnx, model, deadline):
    """Read declared graph structure only; no shape inference or tensor conversion."""
    graph = model.graph
    require(len(graph.node) <= MAX_NODES and len(graph.initializer) <= MAX_INITIALIZERS,
            "Publisher graph exceeds the frozen structural inspection limit.")
    initializers = {}
    for tensor in graph.initializer:
        require(tensor.name and tensor.name not in initializers, "Duplicate or unnamed initializer.")
        initializers[tensor.name] = tensor
    producers = {}
    for index, node in enumerate(graph.node):
        remaining(deadline)
        for output_index, name in enumerate(node.output):
            if name:
                require(name not in producers and name not in initializers,
                        "Ambiguous tensor producer in publisher graph.")
                producers[name] = (index, output_index, node)
    opsets = {}
    for entry in model.opset_import:
        require(entry.domain not in opsets, "Duplicate model opset domain.")
        opsets[entry.domain] = int(entry.version)
    declared = {}
    for value in (*graph.input, *graph.value_info, *graph.output):
        if value.type.HasField("tensor_type"):
            item = dtype(onnx, value.type.tensor_type.elem_type)
            require(value.name not in declared or declared[value.name] == item,
                    "Conflicting declared tensor dtypes.")
            declared[value.name] = item
    tensors = {}

    def resolve(name):
        if name in tensors:
            return name
        record = {"status": "UNRESOLVED", "dtype": None}
        tensors[name] = record
        if name in declared:
            record["declared_dtype"] = declared[name]
        if name in initializers:
            record.update(source="initializer", **tensor_metadata(onnx, initializers[name]))
        elif name in producers:
            index, output_index, producer = producers[name]
            record["producer"] = {"index": index, "name": producer.name, "op": producer.op_type,
                                  "domain": producer.domain, "output_index": output_index,
                                  "inputs": list(producer.input)}
            standard = producer.domain in ("", "ai.onnx")
            version = opsets.get(producer.domain, opsets.get("") if standard else None)
            if (standard and producer.op_type == "DynamicQuantizeLinear"
                    and version is not None and version >= 11
                    and len(producer.input) == 1 and len(producer.output) == 3
                    and output_index in (0, 1, 2)):
                record.update(source="DynamicQuantizeLinear_schema",
                              dtype=dtype(onnx, 1 if output_index == 1 else 2),
                              schema_since_version=11, declared_opset=version)
            elif standard and producer.op_type == "Constant" and output_index == 0:
                values = [x.t for x in producer.attribute if x.name == "value"
                          and x.type == onnx.AttributeProto.TENSOR]
                if len(values) == 1:
                    record.update(source="Constant_tensor", **tensor_metadata(onnx, values[0]))
        if record["dtype"] is not None and record["dtype"]["name"] not in ("UNDEFINED", "UNRECOGNIZED"):
            record["status"] = "RESOLVED"
            if "declared_dtype" in record:
                require(record["declared_dtype"] == record["dtype"],
                        "Producer dtype conflicts with declared tensor dtype.")
        return name

    quantized = []
    pairs = Counter()
    unknown = []
    for index, node in enumerate(graph.node):
        remaining(deadline)
        if node.op_type not in ROLES or node.domain not in ("", "ai.onnx"):
            continue
        role_map = {}
        for role, input_index in ROLES[node.op_type].items():
            name = node.input[input_index] if input_index < len(node.input) else ""
            if role in ("A", "B"):
                require(bool(name), "Quantized operator lacks an operand.")
            role_map[role] = resolve(name) if name else None
        a = tensors[role_map["A"]]
        b = tensors[role_map["B"]]
        pair = (a["dtype"]["name"] + "/" + b["dtype"]["name"]
                if a["status"] == b["status"] == "RESOLVED" else "UNRESOLVED")
        pairs[pair] += 1
        quantized.append({"index": index, "name": node.name, "op": node.op_type,
                          "domain": node.domain, "inputs": list(node.input),
                          "outputs": list(node.output), "roles": role_map, "operand_types": pair})
    for name, record in tensors.items():
        if record["status"] == "UNRESOLVED":
            unknown.append(name)
    histogram = Counter((node.domain or "ai.onnx") + ":" + node.op_type for node in graph.node)
    initializer_types = Counter(dtype(onnx, t.data_type)["name"] for t in graph.initializer)
    nested = sum(1 if attribute.type == onnx.AttributeProto.GRAPH else len(attribute.graphs)
                 if attribute.type == onnx.AttributeProto.GRAPHS else 0
                 for node in graph.node for attribute in node.attribute)
    result = {
        "status": "DIAGNOSTIC_ONLY", "ir_version": int(model.ir_version),
        "producer_name": model.producer_name, "producer_version": model.producer_version,
        "domain": model.domain, "model_version": int(model.model_version),
        "opsets": opsets, "metadata": [{"key": p.key, "value": p.value} for p in model.metadata_props],
        "graph_name": graph.name, "node_count": len(graph.node),
        "initializer_count": len(graph.initializer),
        "initializer_dtype_counts": dict(sorted(initializer_types.items())),
        "node_op_counts": dict(sorted(histogram.items())),
        "quantized_node_count": len(quantized), "quantized_nodes": quantized,
        "referenced_tensors": tensors, "operand_type_counts": dict(sorted(pairs.items())),
        "unresolved_tensor_names": sorted(unknown),
        "external_initializers": [{"name": t.name, **tensor_metadata(onnx, t)}
                                  for t in graph.initializer if t.external_data or t.data_location == 1],
        "graph_inputs": [{"name": v.name, "dtype": declared.get(v.name)} for v in graph.input],
        "graph_outputs": [{"name": v.name, "dtype": declared.get(v.name)} for v in graph.output],
        "scope": "main graph; nested graphs and local functions explicitly counted, not traversed",
        "nested_graph_count_not_inspected": nested,
        "local_function_count_not_inspected": len(model.functions),
        "sparse_initializer_count_not_inspected": len(graph.sparse_initializer),
        "training_info_count_not_inspected": len(model.training_info),
        "external_tensor_files_read": 0, "operator_executions": 0,
        "unknown_types_are_not_inferred_from_filenames": True,
    }
    require(len(canonical(result)) <= MAX_GRAPH_RECEIPT_BYTES,
            "Graph metadata exceeds its frozen receipt byte limit.")
    return result


def verify_reader():
    versions = {name: importlib.metadata.version(name) for name in READER_VERSIONS}
    require(versions == READER_VERSIONS, "Graph reader dependencies differ from their frozen versions.")
    require(sys.version_info[:2] == (3, 12), "Graph inspection requires the fixed Python 3.12 runtime.")
    require(not any(name == "onnxruntime" or name.startswith("onnxruntime.")
                    for name in sys.modules), "Inference runtime must not be imported.")
    import onnx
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
    require(not git("status", "--porcelain", "--untracked-files=no"),
            "Tracked source changed before or during inspection.")
    deadline = monotonic() + 20
    return {"commit": head, "tree": git("rev-parse", "HEAD^{tree}"),
            "files": {path: file_identity(root / path, deadline) for path in SOURCE_PATHS},
            "tracked_diff_empty": True}


def inspect_once(expected, output, graph_directory):
    began = monotonic()
    report = {
        "schema": "res11-p6-published-graph-inspection/1", "status": "DIAGNOSTIC_ONLY",
        "execution_status": "STARTED", "first_error": None, "secondary_errors": [],
        "stage": "preflight", "source_commit": expected, "repository": REPOSITORY,
        "revision": REVISION, "fixed_graphs": list(GRAPHS), "graphs": [],
        "onnx_reader_wheel_sha256": ONNX_WHEEL_SHA256, "reader_versions": READER_VERSIONS,
        "download_attempts_per_graph": 1, "maximum_total_graph_bytes": 681716400,
        "acquisition_cooperative_seconds": ACQUISITION_SECONDS,
        "parse_cooperative_seconds": PARSE_SECONDS, "child_hard_seconds": HARD_SECONDS,
        "model_calls": 0, "operator_executions": 0, "external_tensor_files_read": 0,
        "production_activation": False, "quality_assessment": "NOT_PERFORMED",
        "previous_first_outcomes": "UNCHANGED: first P6 ordinary FAIL and qualification INVALID",
        "numeric_or_hardware_cause": "NOT_ESTABLISHED_BY_STRUCTURAL_INSPECTION",
    }
    receipt = output / "graph-inspection.json"
    def save():
        report["elapsed_seconds"] = round(monotonic() - began, 6)
        checkpoint(receipt, report)
    save()
    try:
        report["source_before"] = source_identity(expected)
        onnx, versions = verify_reader()
        report["reader_versions"] = versions
        graph_directory.mkdir(mode=0o700, parents=False, exist_ok=False)
        report["stage"] = "acquisition"
        acquisition_deadline = monotonic() + ACQUISITION_SECONDS
        for row in GRAPHS:
            entry = {"label": row["label"], "pin": dict(row), "download": {}}
            report["graphs"].append(entry)
            destination = graph_directory / Path(row["path"]).name
            download_first(row, destination, output, acquisition_deadline, entry["download"], save)
        report["stage"] = "protobuf_inspection"
        parse_deadline = monotonic() + PARSE_SECONDS
        for row, entry in zip(GRAPHS, report["graphs"]):
            destination = graph_directory / Path(row["path"]).name
            entry["before"] = file_identity(destination, parse_deadline)
            verify_identity(entry["before"], row)
            save()
            remaining(parse_deadline)
            model = onnx.load_model(str(destination), format="protobuf", load_external_data=False)
            try:
                entry["structure"] = inspect_model(onnx, model, parse_deadline)
            finally:
                del model
                gc.collect()
            entry["after"] = file_identity(destination, parse_deadline)
            verify_identity(entry["after"], row)
            require(entry["before"] == entry["after"], "Graph changed during metadata inspection.")
            save()
        remaining(parse_deadline)
        report["execution_status"] = "COMPLETE"
        report["stage"] = "complete"
    except BaseException as exc:
        report["execution_status"] = "ERROR"
        report["first_error"] = {"stage": report["stage"], **safe_error(exc)}
        if report["stage"] == "protobuf_inspection" and not isinstance(exc, InspectionError):
            report["first_error"]["decoder_message"] = str(exc)[:2000]
    finally:
        try:
            report["source_after"] = source_identity(expected)
            report["source_unchanged"] = report.get("source_before") == report["source_after"]
            require(report["source_unchanged"], "Source identity changed during graph inspection.")
        except BaseException as exc:
            error = {"stage": "source_after", **safe_error(exc)}
            if report["first_error"] is None:
                report["first_error"] = error
            else:
                report["secondary_errors"].append(error)
            report["execution_status"] = "ERROR"
        for entry in report["graphs"]:
            destination = graph_directory / Path(entry["pin"]["path"]).name
            if entry["download"].get("status") == "VERIFIED" and "after" not in entry:
                try:
                    entry["after"] = file_identity(destination, began + HARD_SECONDS - 5)
                    verify_identity(entry["after"], entry["pin"])
                except BaseException as exc:
                    report["secondary_errors"].append({"stage": "graph_after", "label": entry["label"],
                                                       **safe_error(exc)})
                    report["execution_status"] = "ERROR"
        save()
    return 0 if report["execution_status"] == "COMPLETE" else 2


def frame_receipt(raw):
    require(len(raw) <= MAX_RECEIPT_BYTES, "Receipt frame exceeds its byte limit.")
    digest = sha256(raw).hexdigest()
    encoded = base64.b64encode(raw).decode("ascii")
    chunks = [encoded[i:i + 16384] for i in range(0, len(encoded), 16384)]
    lines = ["P6_GRAPH_DIAGNOSTIC_ONLY_BEGIN " + json.dumps(
        {"bytes": len(raw), "sha256": digest, "chunks": len(chunks)}, sort_keys=True)]
    lines.extend("P6_GRAPH_DIAGNOSTIC_ONLY_CHUNK %d/%d %s" % (i + 1, len(chunks), chunk)
                 for i, chunk in enumerate(chunks))
    lines.append("P6_GRAPH_DIAGNOSTIC_ONLY_END " + digest)
    return "\n".join(lines) + "\n"


def supervise(expected, output, graph_directory):
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    began = monotonic()
    record = {"status": "DIAGNOSTIC_ONLY", "child_attempts": 1, "hard_seconds": HARD_SECONDS,
              "termination_grace_seconds": KILL_SECONDS, "timed_out": False,
              "exit_code": None, "stop_confirmed": False, "model_calls": 0}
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
    receipt = output / "graph-inspection.json"
    if receipt.is_file():
        raw = receipt.read_bytes()
        report = json.loads(raw)
        summary = {"status": "DIAGNOSTIC_ONLY", "execution_status": report.get("execution_status"),
                   "first_error": report.get("first_error"), "process": record,
                   "graphs": [{"label": g["label"], "pin": g["pin"],
                               "download": g["download"].get("status"),
                               "quantized_nodes": g.get("structure", {}).get("quantized_node_count"),
                               "operand_type_counts": g.get("structure", {}).get("operand_type_counts"),
                               "unresolved_tensor_count": len(g.get("structure", {}).get("unresolved_tensor_names", []))
                               if "structure" in g else None} for g in report.get("graphs", [])],
                   "receipt_bytes": len(raw), "receipt_sha256": sha256(raw).hexdigest(),
                   "model_calls": 0, "previous_first_outcomes": "UNCHANGED"}
        print(json.dumps(summary, sort_keys=True), flush=True)
        print(frame_receipt(raw), end="", flush=True)
    else:
        print(json.dumps({"status": "DIAGNOSTIC_ONLY", "receipt": "UNAVAILABLE", "process": record},
                         sort_keys=True), flush=True)
    stderr_path = output / "stderr.txt"
    if stderr_path.is_file() and stderr_path.stat().st_size:
        print("DIAGNOSTIC_ONLY bounded original stderr follows:", file=sys.stderr)
        print(stderr_path.read_bytes()[:16384].decode("utf-8", errors="replace"), file=sys.stderr)
    return 0 if (record["exit_code"] == 0 and record["stop_confirmed"] and not record["timed_out"]
                 and "source_after_error" not in record) else 2


def self_test():
    """Synthetic structure and inert transport controls; no publisher requests."""
    import io
    import tempfile
    import unittest
    from unittest.mock import patch
    onnx, versions = verify_reader()

    class Controls(unittest.TestCase):
        def fixture(self, weight_type=3, *, domain="", op="MatMulInteger", external=False):
            weight = onnx.helper.make_tensor("w", weight_type, [1, 1], [1])
            zero = onnx.helper.make_tensor("z", weight_type, [], [0])
            if external:
                weight.ClearField("int32_data")
                weight.data_location = onnx.TensorProto.EXTERNAL
                entry = weight.external_data.add()
                entry.key, entry.value = "location", "DOES_NOT_EXIST.bin"
            q = onnx.helper.make_node("DynamicQuantizeLinear", ["x"], ["q", "s", "qz"], name="quantize", domain=domain)
            inputs = ["q", "w", "qz", "z"] if op in ("MatMulInteger", "ConvInteger") else ["q", "s", "qz", "w", "s", "z", "s", "qz"]
            m = onnx.helper.make_node(op, inputs, ["y"], name="matmul")
            graph = onnx.helper.make_graph([q, m], "inert", [], [], [weight, zero])
            return onnx.helper.make_model(graph, opset_imports=[onnx.helper.make_opsetid("", 13)])
        def inspect(self, model):
            return inspect_model(onnx, model, monotonic() + 10)
        def test_fixed_pins_and_total(self):
            self.assertEqual(len(GRAPHS), 2)
            self.assertEqual(sum(x["bytes"] for x in GRAPHS), 681716400)
            self.assertEqual(len({x["sha256"] for x in GRAPHS}), 2)
            for row in GRAPHS:
                self.assertRegex(row["sha256"], "^[0-9a-f]{64}$")
        def test_signed_weights(self):
            result = self.inspect(self.fixture())
            self.assertEqual(result["operand_type_counts"], {"UINT8/INT8": 1})
            self.assertEqual(result["referenced_tensors"]["qz"]["dtype"]["name"], "UINT8")
            self.assertEqual(result["referenced_tensors"]["z"]["dtype"]["name"], "INT8")
        def test_unsigned_weights(self):
            self.assertEqual(self.inspect(self.fixture(2))["operand_type_counts"], {"UINT8/UINT8": 1})
        def test_qlinear_operand_positions(self):
            result = self.inspect(self.fixture(2, op="QLinearMatMul"))
            self.assertEqual(result["quantized_nodes"][0]["roles"]["B"], "w")
            self.assertEqual(result["operand_type_counts"], {"UINT8/UINT8": 1})
        def test_conv_positions(self):
            for op in ("ConvInteger", "QLinearConv"):
                self.assertEqual(self.inspect(self.fixture(op=op))["operand_type_counts"], {"UINT8/INT8": 1})
        def test_custom_domain_not_guessed(self):
            result = self.inspect(self.fixture(domain="custom"))
            self.assertEqual(result["operand_type_counts"], {"UNRESOLVED": 1})
            self.assertIsNone(result["referenced_tensors"]["q"]["dtype"])
        def test_unknown_enum_explicit(self):
            model = self.fixture()
            model.graph.initializer[0].data_type = 999
            result = self.inspect(model)
            self.assertEqual(result["referenced_tensors"]["w"]["dtype"]["name"], "UNRECOGNIZED")
            self.assertEqual(result["operand_type_counts"], {"UNRESOLVED": 1})
        def test_unresolved_producer_explicit(self):
            model = self.fixture()
            model.graph.node[0].op_type = "Unknown"
            self.assertEqual(self.inspect(model)["operand_type_counts"], {"UNRESOLVED": 1})
        def test_no_dtype_claim_from_filename(self):
            model = self.fixture()
            model.graph.name = "uint8.onnx"
            self.assertEqual(self.inspect(model)["operand_type_counts"], {"UINT8/INT8": 1})
        def test_external_data_never_loaded(self):
            model = self.fixture(external=True)
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "inert.onnx"
                path.write_bytes(model.SerializeToString())
                parsed = onnx.load_model(str(path), format="protobuf", load_external_data=False)
                result = self.inspect(parsed)
            self.assertEqual(result["external_initializers"][0]["name"], "w")
            self.assertEqual(result["external_tensor_files_read"], 0)
        def test_duplicate_initializer_rejected(self):
            model = self.fixture()
            model.graph.initializer.add().CopyFrom(model.graph.initializer[0])
            with self.assertRaises(InspectionError):
                self.inspect(model)
        def test_duplicate_producer_rejected(self):
            model = self.fixture()
            model.graph.node[1].output[0] = "q"
            with self.assertRaises(InspectionError):
                self.inspect(model)
        def test_missing_operand_rejected(self):
            model = self.fixture()
            model.graph.node[1].input[1] = ""
            with self.assertRaises(InspectionError):
                self.inspect(model)
        def test_omitted_zero_points_explicit(self):
            model = self.fixture()
            del model.graph.node[1].input[2:]
            roles = self.inspect(model)["quantized_nodes"][0]["roles"]
            self.assertIsNone(roles["A_zero_point"])
            self.assertIsNone(roles["B_zero_point"])
        def test_deadline_before_structure(self):
            with self.assertRaises(InspectionError):
                inspect_model(onnx, self.fixture(), monotonic() - 1)
        def test_identity_mismatch_rejected(self):
            with self.assertRaises(InspectionError):
                verify_identity({"bytes": 1, "sha256": "0" * 64}, GRAPHS[0])
        def test_url_boundaries(self):
            self.assertEqual(checked_url("https://huggingface.co/test"), "huggingface.co")
            for url in ("http://huggingface.co/test", "https://evil.example/test",
                        "https://huggingface.co.evil.example/test", "https://user@huggingface.co/test",
                        "https://huggingface.co:444/test", "https://huggingface.co/test#fragment"):
                with self.assertRaises(InspectionError):
                    checked_url(url)
        def test_redirect_strips_headers(self):
            original = Request("https://huggingface.co/test", headers={"Authorization": "inert-secret", "Cookie": "inert"})
            result = PublisherRedirects().redirect_request(original, None, 302, "", {},
                                                           "https://cas-bridge.xethub.hf.co/test")
            self.assertNotIn("Authorization", result.headers)
            self.assertNotIn("Cookie", result.headers)
            self.assertEqual(result.get_method(), "GET")
        def test_redirect_limit(self):
            redirect = PublisherRedirects()
            request = Request("https://huggingface.co/test")
            for _ in range(5):
                redirect.redirect_request(request, None, 302, "", {}, request.full_url)
            with self.assertRaises(InspectionError):
                redirect.redirect_request(request, None, 302, "", {}, request.full_url)
        def fake_download(self, body=b"abc", *, digest=None, length="3", encoding=None, status=200):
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
            row = {"label": "synthetic", "path": "inert.onnx", "bytes": 3,
                   "sha256": digest or sha256(b"abc").hexdigest()}
            with tempfile.TemporaryDirectory() as directory:
                record = {}
                root = Path(directory)
                with patch(__name__ + ".build_opener") as factory:
                    factory.return_value.open.return_value = response
                    download_first(row, root / "inert.onnx", root, monotonic() + 5, record, lambda: None)
                    self.assertEqual(factory.return_value.open.call_count, 1)
                    self.assertEqual((root / "inert.onnx").read_bytes(), b"abc")
            return record
        def test_inert_download_exact_first_bytes(self):
            self.assertEqual(self.fake_download()["status"], "VERIFIED")
        def test_inert_download_hash_rejects(self):
            with self.assertRaises(InspectionError):
                self.fake_download(digest="0" * 64)
        def test_inert_download_overrun_rejects(self):
            with self.assertRaises(InspectionError):
                self.fake_download(body=b"abcd", length=None)
        def test_inert_download_truncation_rejects(self):
            with self.assertRaises(InspectionError):
                self.fake_download(body=b"ab", length=None)
        def test_inert_download_header_rejects(self):
            for kwargs in ({"length": "4"}, {"length": "x"}, {"encoding": "gzip"}, {"status": 206}):
                with self.assertRaises(InspectionError):
                    self.fake_download(**kwargs)
        def test_frame_hash_and_exact_bytes(self):
            raw = canonical({"status": "DIAGNOSTIC_ONLY", "value": "\u0442\u0435\u0441\u0442"})
            lines = frame_receipt(raw).splitlines()
            metadata = json.loads(lines[0].split(" ", 1)[1])
            encoded = "".join(line.split(" ", 2)[2] for line in lines[1:-1])
            self.assertEqual(base64.b64decode(encoded, validate=True), raw)
            self.assertEqual(metadata["sha256"], sha256(raw).hexdigest())
        def test_nonfinite_json_rejected(self):
            with self.assertRaises(ValueError):
                canonical({"invalid": float("nan")})
        def test_receipt_bound(self):
            with self.assertRaises(InspectionError):
                frame_receipt(b"x" * (MAX_RECEIPT_BYTES + 1))
        def test_generic_error_does_not_leak_signed_url(self):
            self.assertNotIn("secret", json.dumps(safe_error(ValueError("https://example/?secret"))))
        def test_empty_file_hash_is_valid(self):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "empty"
                path.write_bytes(b"")
                self.assertEqual(file_identity(path, monotonic() + 5),
                                 {"bytes": 0, "sha256": sha256(b"").hexdigest()})
        def test_source_scope_is_two_additions(self):
            self.assertEqual(len(SOURCE_PATHS), 2)
            self.assertFalse(any("onnxruntime" in name for name in sys.modules))

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Controls)
    result = unittest.TextTestRunner(verbosity=2, stream=sys.stderr).run(suite)
    summary = {"status": "DIAGNOSTIC_ONLY", "execution_status": "PASS" if result.wasSuccessful() else "FAIL",
               "controls": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
               "skipped": len(result.skipped), "reader_versions": versions,
               "publisher_requests": 0, "model_calls": 0, "production_activation": False}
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
        return self_test()
    require(args.expected_source is not None and args.output is not None and args.graph_directory is not None,
            "Source, output and graph directory are required.")
    require(os.environ.get("GITHUB_RUN_ATTEMPT") == "1", "Only the first workflow attempt may inspect these graphs.")
    output = args.output.absolute()
    graph_directory = args.graph_directory.absolute()
    if args.mode == "supervise":
        return supervise(args.expected_source, output, graph_directory)
    require(output.is_dir(), "Supervisor output directory is missing.")
    return inspect_once(args.expected_source, output, graph_directory)


if __name__ == "__main__":
    raise SystemExit(main())
