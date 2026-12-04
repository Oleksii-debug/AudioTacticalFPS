"""Complete inert GGUF/data-acquisition contracts; synthetic bytes, no model execution."""
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

LIBRARY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIBRARY / "scripts"))
import inspect_hymt3_gguf as subject
import res09_hymt3_gguf as parser


def string(value):
    raw = value.encode("utf-8")
    return struct.pack("<Q", len(raw)) + raw


def scalar(kind, value):
    return string(value) if kind == 8 else struct.pack("<" + parser.FORMATS[kind], value)


def entries(*, full=False):
    tokens = ["ordinary-zero", "<|eos|>", "<|startoftext|>", "$"]
    types = [1, 3, 3, 1]
    if full:
        tokens = ["ordinary-" + str(index) for index in range(128167)]
        raw = (subject.ROOT / subject.INPUTS["hf/base/tokenizer_config.json"]["path"]).read_bytes()
        for token, row in subject.decode(raw)["added_tokens_decoder"].items():
            tokens[int(token)] = row["content"]
        types = [1] * len(tokens)
        for token in parser.SPECIAL_IDS:
            types[token] = 3
    return [
        ("general.architecture", 8, "hunyuan-dense"),
        ("general.alignment", 4, 32),
        ("observed.boolean", 7, 1),
        ("observed.float", 6, 0.5),
        ("tokenizer.ggml.model", 8, "gpt2"),
        ("tokenizer.ggml.pre", 8, "synthetic-unaccepted"),
        ("tokenizer.ggml.tokens", 9, (8, tokens)),
        ("tokenizer.ggml.token_type", 9, (5, types)),
        ("tokenizer.ggml.merges", 9, (8, ["a b", "b c"])),
        ("tokenizer.ggml.bos_token_id", 4, 127958 if full else 2),
        ("tokenizer.ggml.eos_token_id", 4, 127967 if full else 1),
        ("tokenizer.ggml.eot_token_id", 4, 127960 if full else 3),
        ("tokenizer.chat_template", 8, "synthetic template is never evaluated"),
    ]


def synthetic(metadata=None, tensors=None, *, full=False, trailing=0, extra_gap=0):
    metadata = entries(full=full) if metadata is None else metadata
    tensors = ([("token_embd.weight", [32, 2], 8, 0),
                ("blk.0.attn_q_norm.weight", [4], 0, 96),
                ("output.weight", [32, 1], 1, 128)] if tensors is None else tensors)
    raw = [struct.pack("<4sIQQ", b"GGUF", 3, len(tensors), len(metadata))]
    for key, kind, value in metadata:
        raw.append(string(key) + struct.pack("<I", kind))
        if kind == 9:
            element, values = value
            raw.append(struct.pack("<IQ", element, len(values)))
            if element != 9:
                raw.extend(scalar(element, item) for item in values)
        else:
            raw.append(scalar(kind, value))
    for name, dimensions, kind, offset in tensors:
        raw.append(string(name) + struct.pack("<I", len(dimensions)))
        raw.extend(struct.pack("<Q", dimension) for dimension in dimensions)
        raw.append(struct.pack("<IQ", kind, offset + extra_gap))
    header = b"".join(raw)
    # Fixed finite inert payload, never a runnable tensor/model fixture.
    return header + b"\0" * (-len(header) % 32) + b"\0" * (192 + extra_gap + trailing)


def changed(key, kind, value):
    return [(name, kind, value) if name == key else (name, typ, item)
            for name, typ, item in entries()]


def observation(raw):
    return parser.inspect(io.BytesIO(raw), len(raw))


def row(raw):
    return dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())


class Socket:
    def __init__(self):
        self.timeouts = []
    def settimeout(self, value):
        self.timeouts.append(value)


class Response:
    def __init__(self, raw=b"", *, status=200, headers=None, close_error=None):
        self.raw, self.position, self.status = raw, 0, status
        self.headers = headers or {}
        self.close_error, self.closed = close_error, False
    def getheader(self, name, default=None):
        return self.headers.get(name, default)
    def isclosed(self):
        return self.closed
    def read1(self, maximum):
        value = self.raw[self.position:self.position + maximum]
        self.position += len(value)
        return value
    def close(self):
        self.closed = True
        if self.close_error is not None:
            raise self.close_error


class Connection:
    def __init__(self, response, *, close_error=None, connect_error=None):
        self.sock, self.response = Socket(), response
        self.close_error, self.connect_error = close_error, connect_error
        self.closed, self.connected, self.requests = False, False, []
    def connect(self):
        if self.connect_error is not None:
            raise self.connect_error
        self.connected = True
    def request(self, method, target, headers):
        self.requests.append((method, target, dict(headers)))
    def getresponse(self):
        return self.response
    def close(self):
        self.closed = True
        if self.close_error is not None:
            raise self.close_error


@contextmanager
def model_constants(raw):
    with patch.object(subject, "MODEL_BYTES", len(raw)), \
            patch.object(subject, "MODEL_SHA256", hashlib.sha256(raw).hexdigest()), \
            patch.object(subject.shutil, "disk_usage", return_value=type("Disk", (), {"free": 2**40})()):
        yield


@contextmanager
def local_server(raw, *, header_delay=0, body_delay=0, split=False,
                 content_length="actual", observations=None, after_read=None):
    requests, errors = [], []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_GET(self):
            requests.append(dict(self.headers))
            try:
                time.sleep(header_delay)
                self.send_response(200)
                declared = len(raw) if content_length == "actual" else content_length
                if declared is not None:
                    self.send_header("Content-Length", str(declared))
                self.send_header("Connection", "close")
                self.end_headers()
                if split:
                    self.wfile.write(raw[:1])
                    self.wfile.flush()
                    time.sleep(body_delay)
                    self.wfile.write(raw[1:])
                else:
                    time.sleep(body_delay)
                    self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except BaseException as error:
                errors.append(error)
    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.timeout = 1
    thread = threading.Thread(target=server.handle_request)
    thread.start()
    try:
        def connect(parsed, timeout):
            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=timeout)
            if observations is not None or after_read is not None:
                original_response = connection.getresponse
                def getresponse():
                    transport = connection.sock
                    response = original_response()
                    original_read = response.read1
                    def read1(maximum=-1):
                        before_closed = response.isclosed()
                        block = original_read(maximum)
                        item = dict(actual_http_response=type(response) is http.client.HTTPResponse,
                            before_closed=before_closed, after_closed=response.isclosed(),
                            bytes=len(block), remaining=response.length,
                            transport_fileno=transport.fileno())
                        if observations is not None:
                            observations.append(item)
                        if after_read is not None:
                            after_read(item)
                        return block
                    response.read1 = read1
                    return response
                connection.getresponse = getresponse
            return connection
        yield connect, requests
    finally:
        thread.join(3)
        server.server_close()
        if thread.is_alive():
            raise AssertionError("The finite loopback server did not settle.")
        if errors:
            raise errors[0]



@contextmanager
def observer_scene(raw=None):
    """Explicit inert orchestration boundary, never a real 8.7 GB/model claim."""
    raw = synthetic() if raw is None else raw
    fixed = {name: (subject.ROOT / entry["path"]).read_bytes() for name, entry in subject.INPUTS.items()}
    metadata, controls = subject.fixed_metadata(fixed)
    source = dict(commit="a" * 40, tree="b" * 40, clean=True)
    with tempfile.TemporaryDirectory() as folder, model_constants(raw), \
            patch.object(subject, "fixed_metadata", return_value=(metadata, controls)):
        work = Path(folder) / "new-observation"
        output = io.StringIO()
        def acquire(path, *, cancelled, report):
            path.write_bytes(raw)
            report.update(status="WHOLE_FILE_AUTHENTICATED", whole_file_authenticated=True,
                          received_bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
        yield dict(raw=raw, work=work, output=output,
                   kwargs=dict(output=output, source=lambda: dict(source), acquire=acquire))


class InertGgufContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = synthetic()
        cls.full_raw = synthetic(full=True)
        cls.full = observation(cls.full_raw)

    def test_complete_directory_and_independent_storage_accounting(self):
        value = observation(self.raw)
        rows = value["tensor_directory"]
        self.assertEqual([r["name"] for r in rows],
                         ["token_embd.weight", "blk.0.attn_q_norm.weight", "output.weight"])
        self.assertEqual([r["storage_bytes"] for r in rows], [68, 16, 64])
        self.assertEqual([r["padded_bytes"] for r in rows], [96, 32, 64])
        self.assertEqual([r["offset"] for r in rows], [0, 96, 128])
        self.assertEqual([r["elements"] for r in rows], [64, 4, 32])
        self.assertTrue(value["b6099_contiguous_directory"])
        self.assertTrue(value["output_weight_declared"])
        self.assertEqual(value["byte_accounting"], dict(file_bytes=len(self.raw),
            header_bytes=len(self.raw) - 192, tensor_storage_bytes=148,
            tensor_alignment_padding_bytes=44, inter_tensor_gap_bytes=0,
            inter_tensor_gaps=[], trailing_bytes=0, reconciled=True))
        self.assertEqual(value["header_sha256"],
                         hashlib.sha256(self.raw[:-192]).hexdigest())
        expected = [{"name": r["name"], "shape": r["dimensions"], "type": r["type"], "offset": r["offset"]}
                    for r in rows]
        self.assertEqual(value["tensor_directory_sha256"],
                         hashlib.sha256(parser.encode(expected)).hexdigest())
        # Pinned gguf.cpp adds the padded final tensor too: a final Q8_0
        # row of 32 elements occupies 34 bytes and requires 30 final pad bytes.
        last = synthetic(tensors=[("first", [32, 2], 8, 0),
                                  ("last", [32], 8, 96)])[:-32]
        observed = observation(last)
        self.assertEqual(observed["tensor_directory"][-1]["storage_bytes"], 34)
        self.assertEqual(observed["tensor_directory"][-1]["padded_bytes"], 64)
        self.assertEqual(observed["tensor_directory"][-1]["alignment_padding_bytes"], 30)
        self.assertEqual(observed["byte_accounting"]["tensor_storage_bytes"], 102)
        self.assertEqual(observed["byte_accounting"]["tensor_alignment_padding_bytes"], 58)
        self.assertEqual(observed["byte_accounting"]["trailing_bytes"], 0)
        self.assertTrue(observed["b6099_contiguous_directory"])
        with self.assertRaises(ValueError):
            observation(last[:-1])

    def test_scalar_and_raw_array_hashes_retain_exact_metadata_without_template_execution(self):
        value = observation(self.raw)
        self.assertIs(value["metadata"]["observed.boolean"], True)
        self.assertEqual(value["scalar_types"]["observed.boolean"], 7)
        self.assertEqual(value["metadata"]["observed.float"], 0.5)
        merge = value["arrays"]["tokenizer.ggml.merges"]
        self.assertEqual(merge["count"], 2)
        self.assertEqual(merge["observed_jsonl_sha256"],
            hashlib.sha256(b'"a b"\n"b c"\n').hexdigest())
        self.assertEqual(merge["raw_values_sha256"],
            hashlib.sha256(string("a b") + string("b c")).hexdigest())
        self.assertEqual(merge["raw_values_bytes"], len(string("a b") + string("b c")))
        self.assertEqual(value["embedded_template_execution"], "NEVER")
        self.assertEqual(value["tensor_execution"], "NOT_RUN")

    def test_all209_actual_controls_and_different_declared_roles_are_observed_without_override(self):
        rows = self.full["all209_control_observations"]
        self.assertEqual([r["id"] for r in rows], list(range(127957, 128166)))
        raw = (subject.ROOT / subject.INPUTS["hf/base/tokenizer_config.json"]["path"]).read_bytes()
        tokens = subject.decode(raw)["added_tokens_decoder"]
        self.assertTrue(all(r["piece"] == tokens[str(r["id"])]["content"]
                            and r["token_type"] == 3 for r in rows))
        roles = self.full["declared_runtime_roles"]
        self.assertEqual(roles["eos"]["id"], 127967)
        self.assertEqual(roles["eos"]["piece"], "<|extra_5|>")
        self.assertEqual(roles["eot"]["id"], 127960)
        self.assertEqual(roles["eom"], {"declaration": "ABSENT"})
        self.assertEqual(self.full["role_overrides"], [])
        self.assertFalse(self.full["header_rewritten"])
        self.assertEqual(self.full["native_effective_eog"], "NOT_OBSERVED")

    def test_absent_extra_or_nonstandard_role_values_remain_original_observations(self):
        values = [r for r in entries() if not r[0].endswith("_token_id")]
        values += [("tokenizer.ggml.eos_token_id", 4, 3),
                   ("tokenizer.ggml.eom_token_id", 4, 2)]
        actual = observation(synthetic(values))
        self.assertEqual(actual["declared_runtime_roles"]["bos"], {"declaration": "ABSENT"})
        self.assertEqual(actual["declared_runtime_roles"]["eos"]["piece"], "$")
        self.assertEqual(actual["declared_runtime_roles"]["eom"]["piece"], "<|startoftext|>")
        self.assertEqual(actual["role_overrides"], [])
        self.assertEqual(actual["runtime_compatibility"], "NOT_ESTABLISHED")

    def test_tensor_names_shapes_removed_types_and_complete_row_blocks_are_checked(self):
        candidates = [
            [("same", [32], 8, 0), ("same", [32], 8, 64)],
            [("bad\0name", [32], 8, 0)], [("zero", [0], 0, 0)],
            [("five", [1] * 5, 0, 0)], [("huge", [2**32 + 1], 0, 0)],
            [("removed", [32], 4, 0)], [("removed", [32], 31, 0)],
            [("unknown", [32], 40, 0)], [("fractional-block", [33], 8, 0)],
        ]
        for tensors in candidates:
            with self.subTest(tensors=tensors), self.assertRaises(ValueError):
                observation(synthetic(tensors=tensors))

    def test_full_extent_overlap_alignment_and_truncation_refuse(self):
        for tensors in (
                [("first", [32, 2], 8, 0), ("overlap", [4], 0, 64)],
                [("unaligned", [4], 0, 1)], [("outside", [64, 4], 8, 0)],
                [("outside-offset", [4], 0, 2**32)]):
            with self.subTest(tensors=tensors), self.assertRaises(ValueError):
                observation(synthetic(tensors=tensors))
        for raw in (self.raw[:-1], self.raw[:24], self.raw[:8], b"NOPE" + self.raw[4:]):
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                observation(raw)

    def test_gaps_and_trailing_bytes_are_counted_without_claiming_native_layout(self):
        raw = synthetic(extra_gap=32, trailing=16)
        value = observation(raw)
        self.assertFalse(value["b6099_contiguous_directory"])
        self.assertEqual(value["byte_accounting"]["inter_tensor_gaps"], [{"offset": 0, "bytes": 32}])
        self.assertEqual(value["byte_accounting"]["trailing_bytes"], 16)
        self.assertEqual(value["byte_accounting"]["tensor_storage_bytes"], 148)
        self.assertTrue(value["byte_accounting"]["reconciled"])
        self.assertEqual(value["runtime_compatibility"], "NOT_ESTABLISHED")

    def test_pinned_quantized_storage_formulas_use_rows_and_real_block_sizes(self):
        # Independent primary static_assert anchors: Q4_0=18/32, Q2_K=84/256,
        # IQ3_S=110/256 and MXFP4=17/32. Payload is finite inert zeros.
        for kind, dimensions, expected in ((2, [32, 2], 36), (10, [256, 2], 168),
                                           (21, [256], 110), (39, [32, 3], 51)):
            raw = synthetic(tensors=[("observed", dimensions, kind, 0)])
            with self.subTest(kind=kind):
                value = observation(raw)["tensor_directory"][0]
                self.assertEqual(value["storage_bytes"], expected)

    def test_vocabulary_token_type_shape_nonfinite_and_utf8_refuse(self):
        invalid = [
            changed("tokenizer.ggml.tokens", 9, (4, [1, 2])),
            changed("tokenizer.ggml.token_type", 9, (5, [1])),
            changed("tokenizer.ggml.merges", 9, (4, [1])),
            changed("observed.boolean", 7, 2),
            changed("observed.float", 6, float("nan")),
        ]
        for item in invalid:
            with self.subTest(last=repr(item[-1])[:40]), self.assertRaises(ValueError):
                observation(synthetic(item))
        raw = self.raw.replace(b"ordinary-zero", b"\xffrdinary-zero", 1)
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            observation(raw)

    def test_duplicate_keys_nested_arrays_and_all_header_bounds_refuse(self):
        for item in (entries() + [entries()[0]],
                     entries() + [("nested", 9, (9, [[]]))],
                     changed("general.alignment", 4, 3)):
            with self.assertRaises(ValueError):
                observation(synthetic(item))
        for attr, allowance in (("MAX_HEADER", 32), ("MAX_KEYS", 2), ("MAX_ARRAY", 2),
                                ("MAX_TENSORS", 1), ("MAX_REPORT", 10)):
            with self.subTest(attr=attr), patch.object(parser, attr, allowance), self.assertRaises(ValueError):
                observation(self.raw)
        # The default argument captures the real fixed ceiling at definition.
        # Exercise actual encoded input lengths, including the inclusive boundary.
        boundary = entries() + [("observed.string-boundary", 8, "x" * parser.MAX_STRING)]
        self.assertEqual(len(observation(synthetic(boundary))["metadata"]["observed.string-boundary"]),
                         parser.MAX_STRING)
        oversized = entries() + [("observed.string-boundary", 8, "x" * (parser.MAX_STRING + 1))]
        with self.assertRaisesRegex(ValueError, "string exceeds"):
            observation(synthetic(oversized))
        with self.assertRaises(ValueError):
            parser.inspect(io.BytesIO(self.raw), parser.MAX_FILE + 1)
        raw = self.raw[:4] + struct.pack("<I", 2) + self.raw[8:]
        with self.assertRaises(ValueError):
            observation(raw)

    def test_cancellation_and_rewind_failure_preserve_borrowed_stream_and_first_error(self):
        stream, calls = io.BytesIO(self.raw), 0
        def cancelled():
            nonlocal calls
            calls += 1
            return calls == 5
        with self.assertRaises(InterruptedError):
            parser.inspect(stream, len(self.raw), cancelled=cancelled)
        self.assertFalse(stream.closed)
        self.assertEqual(stream.tell(), 0)
        class Broken(io.BytesIO):
            def __init__(self, raw):
                super().__init__(raw)
                self.seeks = 0
            def seek(self, *args):
                self.seeks += 1
                if self.seeks > 1:
                    raise OSError("late rewind")
                return super().seek(*args)
        stream = Broken(b"BAD!" + self.raw[4:])
        with self.assertRaisesRegex(ValueError, "little-endian") as caught:
            parser.inspect(stream, len(self.raw))
        self.assertTrue(any("late rewind" in note for note in caught.exception.__notes__))
        self.assertFalse(stream.closed)

    def test_prior_comparison_uses_only_the_real_retained_354_tensor_observation(self):
        raw = (subject.ROOT / subject.INPUTS["prior-hymt2-gguf.json"]["path"]).read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
            "5bdd1cb4766dd741748919befbb285e823b03d9c5638f1fee2ffe9c1f2ea8d0a")
        prior = subject.decode(raw)
        self.assertEqual(prior["tensor_count"], 354)
        self.assertNotIn("tensor_directory", prior)
        result = parser.compare_prior(self.full, prior, prior_file_bytes=7981928896)
        self.assertEqual(result["previous_header_bytes"], 7518912)
        self.assertEqual(result["previous_full_tensor_directory"], "NOT_RETAINED")
        self.assertEqual(result["per_tensor_old_new_comparison"], "NOT_AVAILABLE_FROM_RETAINED_OLD_ORIGINAL")
        self.assertFalse(result["directory_digest_equal"])
        self.assertEqual(result["native_execution"], "NOT_RUN")
        self.assertEqual(result["quality"], "NOT_ACCEPTED")

    def test_exact_committed_metadata_binds_all12_originals_and209_controls(self):
        raw = {name: (subject.ROOT / entry["path"]).read_bytes() for name, entry in subject.INPUTS.items()}
        report, controls = subject.fixed_metadata(raw)
        self.assertEqual(len(raw), 12)
        self.assertEqual(len(controls), 209)
        self.assertEqual(report["result"]["metadata"]["generation_bos"]["declaration"], "ABSENT")
        self.assertEqual(report["result"]["metadata"]["model_pointer"]["bytes"], 8725748608)
        self.assertEqual(report["result"]["metadata"]["model_pointer"]["size_difference_bytes"], 743819712)
        self.assertEqual(report["quality"], "NOT_ACCEPTED")

    def test_modified_missing_extra_or_stale_original_metadata_is_refused_before_download(self):
        raw = {name: (subject.ROOT / entry["path"]).read_bytes() for name, entry in subject.INPUTS.items()}
        candidates = [dict(raw), dict(raw), dict(raw), dict(raw)]
        candidates[0]["inspection.json"] += b" "
        candidates[1].pop("hf/base/LICENSE.txt")
        candidates[2]["unexpected"] = b"extra"
        candidates[3]["prior-hymt2-gguf.json"] = b"{}"
        for candidate in candidates:
            with self.subTest(keys=len(candidate)), self.assertRaises(ValueError):
                subject.fixed_metadata(candidate)

    def test_real_held_reader_authenticates_before_yield_and_rehashes_before_close(self):
        raw = b"ordinary retained input \xc3\xa9"
        with tempfile.TemporaryDirectory() as folder:
            path, record = Path(folder) / "plain.bin", {}
            path.write_bytes(raw)
            with subject.authenticated_reader(path, row(raw), record=record) as stream:
                self.assertEqual(record["status"], "WHOLE_FILE_AUTHENTICATED")
                self.assertEqual(record["before"], row(raw))
                self.assertFalse(stream.closed)
                self.assertEqual(stream.read(), raw)
            self.assertTrue(stream.closed)
            self.assertEqual(record["status"], "PASS")
            self.assertEqual(record["after"], row(raw))
            self.assertTrue(record["closed"])
        for when in ("data", "eof"):
            class Late(io.BytesIO):
                late = False
                def read(self, maximum):
                    value = super().read(maximum)
                    self.late = bool(value) if when == "data" else not value
                    return value
            stream = Late(raw)
            with self.subTest(when=when), self.assertRaises(InterruptedError):
                subject.hash_reader(stream, row(raw), lambda: stream.late)
            self.assertFalse(stream.closed)

    def test_held_reader_mutation_wrong_hash_and_hardlink_refuse(self):
        raw = b"finite original"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "plain.bin"
            path.write_bytes(raw)
            entered = False
            with self.assertRaises(ValueError):
                with subject.authenticated_reader(path, dict(bytes=len(raw), sha256="0" * 64)):
                    entered = True
            self.assertFalse(entered)
            with self.assertRaises(ValueError):
                with subject.authenticated_reader(path, row(raw)):
                    path.write_bytes(b"changed longer original")
            path.write_bytes(raw)
            alias = Path(folder) / "hardlink.bin"
            os.link(path, alias)
            with self.assertRaises(ValueError):
                with subject.authenticated_reader(path, row(raw)):
                    self.fail("Hard-linked input was admitted.")

    def test_original_parse_failure_survives_real_descriptor_close_failure(self):
        raw, primary = b"finite input", ValueError("original parser refusal")
        real_fdopen = subject.os.fdopen
        class Closing:
            def __init__(self, wrapped):
                self.wrapped = wrapped
            def __getattr__(self, name):
                return getattr(self.wrapped, name)
            def close(self):
                self.wrapped.close()
                raise OSError("late real descriptor close")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "input.bin"
            path.write_bytes(raw)
            wrappers = []
            def fdopen(*args):
                wrapped = Closing(real_fdopen(*args))
                wrappers.append(wrapped)
                return wrapped
            with patch.object(subject.os, "fdopen", side_effect=fdopen):
                with self.assertRaises(ValueError) as caught:
                    with subject.authenticated_reader(path, row(raw)):
                        raise primary
            self.assertIs(caught.exception, primary)
            self.assertTrue(wrappers[0].wrapped.closed)
            self.assertTrue(any("late real descriptor close" in note for note in primary.__notes__))

    def test_only_fixed_initial_url_and_existing_public_redirect_hosts_are_admitted(self):
        self.assertEqual(subject.checked_url(subject.MODEL_URL, initial=True).hostname, "huggingface.co")
        self.assertEqual(subject.checked_url("https://cas-bridge.xethub.hf.co/x?Signature=opaque").hostname,
                         "cas-bridge.xethub.hf.co")
        for value in (subject.MODEL_URL.replace("4447cb3", "0000000"),
                      "http://huggingface.co/a", "https://user:pass@huggingface.co/a",
                      "https://huggingface.co:444/a", "https://huggingface.co/a#x",
                      "https://example.org/a", "https://huggingface.co.evil.invalid/a"):
            with self.subTest(url=value), self.assertRaises(ValueError):
                subject.checked_url(value, initial=True)

    def test_complete_download_uses_fixed_get_no_credentials_and_exact_bytes(self):
        raw = b"finite authenticated model-shaped bytes"
        response = Response(raw, headers={"Content-Length": str(len(raw))})
        connection, report = Connection(response), {}
        with tempfile.TemporaryDirectory() as folder, model_constants(raw), \
                patch.dict(os.environ, {"GITHUB_TOKEN": "excluded", "GH_READ_TOKEN": "excluded",
                                        "HTTPS_PROXY": "http://untrusted.invalid"}):
            path = Path(folder) / "inert.gguf"
            subject.download_model(path, report=report, connect=lambda *args: connection)
            self.assertEqual(path.read_bytes(), raw)
            self.assertEqual(report["status"], "WHOLE_FILE_AUTHENTICATED")
            self.assertEqual(report["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertTrue(connection.closed)
        self.assertTrue(response.closed)
        self.assertEqual(len(connection.requests), 1)
        method, target, headers = connection.requests[0]
        self.assertEqual(method, "GET")
        self.assertNotIn("Authorization", headers)
        self.assertNotIn("Range", headers)
        self.assertIn("/resolve/4447cb3fa166b0a9b7219fe942a7fa979ac46423/", target)
        self.assertTrue(all(0 < value <= 30 for value in connection.sock.timeouts))

    def test_redirect_response_and_connection_close_before_next_fixed_host(self):
        raw = b"finite redirect input"
        first = Connection(Response(status=302, headers={
            "Location": "https://cas-bridge.xethub.hf.co/fixed?Signature=never-recorded"}))
        second = Connection(Response(raw))
        calls, report = [], {}
        def connect(parsed, timeout):
            calls.append(parsed.hostname)
            if len(calls) == 2:
                self.assertTrue(first.closed)
                self.assertTrue(first.response.closed)
                return second
            return first
        with tempfile.TemporaryDirectory() as folder, model_constants(raw):
            subject.download_model(Path(folder) / "inert.gguf", report=report, connect=connect)
        self.assertEqual(calls, ["huggingface.co", "cas-bridge.xethub.hf.co"])
        self.assertEqual(report["redirect_hosts"], ["cas-bridge.xethub.hf.co"])
        self.assertNotIn("Signature", json.dumps(report))
        self.assertTrue(second.closed)

    def test_download_wrong_headers_size_hash_and_redirect_refuse_without_acceptance(self):
        raw = b"fixed bytes"
        candidates = [
            Response(raw, status=206), Response(raw, headers={"Content-Range": "bytes 0-9/20"}),
            Response(raw, headers={"Content-Encoding": "gzip"}),
            Response(raw, headers={"Content-Length": str(len(raw) + 1)}),
            Response(raw + b"growth"), Response(raw[:-1]), Response(b"X" * len(raw)),
            Response(status=302, headers={"Location": "https://example.org/wrong"}),
        ]
        for index, response in enumerate(candidates):
            with self.subTest(index=index), tempfile.TemporaryDirectory() as folder, model_constants(raw):
                connection, report = Connection(response), {}
                with self.assertRaises(ValueError):
                    subject.download_model(Path(folder) / "inert.gguf", report=report,
                                           connect=lambda *args: connection)
                self.assertEqual(report["status"], "FAIL")
                self.assertFalse(report["whole_file_authenticated"])
                self.assertTrue(connection.closed)
                self.assertTrue(response.closed)
        chained, report = [], {}
        def redirect(*args):
            item = Connection(Response(status=302, headers={"Location": subject.MODEL_URL}))
            chained.append(item)
            return item
        with tempfile.TemporaryDirectory() as folder, model_constants(raw), self.assertRaises(ValueError):
            subject.download_model(Path(folder) / "inert.gguf", report=report, connect=redirect)
        self.assertEqual(len(chained), 5)
        self.assertTrue(all(item.closed and item.response.closed for item in chained))

    def test_original_connect_or_write_error_survives_secondary_response_and_output_closes(self):
        raw, primary = b"finite original", OSError("original connection failure")
        connection = Connection(Response(raw), connect_error=primary, close_error=OSError("late connection close"))
        with tempfile.TemporaryDirectory() as folder, model_constants(raw):
            with self.assertRaises(OSError) as caught:
                subject.download_model(Path(folder) / "inert.gguf", report={},
                                       connect=lambda *args: connection)
        self.assertIs(caught.exception, primary)
        self.assertTrue(connection.closed)
        self.assertTrue(any("late connection close" in note for note in primary.__notes__))
        primary = OSError("original write failure")
        response = Response(raw, close_error=OSError("late response close"))
        connection = Connection(response, close_error=OSError("second connection close"))
        real_open, held = Path.open, []
        class Output:
            def __init__(self, stream):
                self.stream = stream
            def __getattr__(self, name):
                return getattr(self.stream, name)
            def write(self, value):
                raise primary
            def close(self):
                self.stream.close()
                raise OSError("late output close")
        def opening(path, *args, **kwargs):
            value = Output(real_open(path, *args, **kwargs))
            held.append(value)
            return value
        with tempfile.TemporaryDirectory() as folder, model_constants(raw), patch.object(Path, "open", opening):
            with self.assertRaises(OSError) as caught:
                subject.download_model(Path(folder) / "inert.gguf", report={},
                                       connect=lambda *args: connection)
        self.assertIs(caught.exception, primary)
        self.assertTrue(held[0].stream.closed and response.closed and connection.closed)
        self.assertEqual(len(primary.__notes__), 3)

    def test_actual_finite_loopback_delayed_headers_respect_remaining_deadline(self):
        raw, report = b"finite deadline", {}
        with tempfile.TemporaryDirectory() as folder, model_constants(raw), \
                patch.object(subject, "ACQUIRE_SECONDS", 0.08), \
                local_server(raw, header_delay=0.18) as (connect, requests):
            start = time.monotonic()
            with self.assertRaises(TimeoutError):
                subject.download_model(Path(folder) / "inert.gguf", report=report, connect=connect)
            self.assertLess(time.monotonic() - start, 1.5)
        self.assertEqual(len(requests), 1)
        self.assertEqual(report["status"], "FAIL")
        self.assertFalse(report["whole_file_authenticated"])

    def test_actual_finite_loopback_partial_body_cannot_extend_absolute_acquisition(self):
        raw, report = b"two finite chunks", {}
        with tempfile.TemporaryDirectory() as folder, model_constants(raw), \
                patch.object(subject, "ACQUIRE_SECONDS", 0.12), \
                local_server(raw, body_delay=0.22, split=True) as (connect, requests):
            path = Path(folder) / "inert.gguf"
            with self.assertRaises(TimeoutError):
                subject.download_model(path, report=report, connect=connect)
            self.assertEqual(path.read_bytes(), raw[:1])
        self.assertEqual(len(requests), 1)
        self.assertEqual(report["received_bytes"], 1)
        self.assertFalse(report["whole_file_authenticated"])

    def test_late_data_and_eof_are_rejected_before_output_or_acceptance(self):
        for data in (b"x", b""):
            with self.subTest(data=data), tempfile.TemporaryDirectory() as folder:
                now = [0.0]
                class Late(Response):
                    def read1(self, maximum):
                        now[0] = 2.0
                        return data
                path, report = Path(folder) / "empty", {}
                with path.open("wb") as output, self.assertRaises(TimeoutError):
                    subject._receive(Late(), Socket(), output, row(b"x"), 1.0, report,
                                     lambda: False, clock=lambda: now[0])
                self.assertEqual(path.read_bytes(), b"")
                self.assertNotIn("whole_file_authenticated", report)

    def test_preflight_disk_and_total_cancellation_refuse_before_download_side_effects(self):
        raw = b"finite ordinary input"
        with tempfile.TemporaryDirectory() as folder, model_constants(raw):
            path = Path(folder) / "inert.gguf"
            with patch.object(subject.shutil, "disk_usage", return_value=type("Disk", (), {"free": 1})()):
                with self.assertRaises(ValueError):
                    subject.download_model(path, report={}, connect=lambda *args: self.fail("network before disk"))
            self.assertFalse(path.exists())
            with self.assertRaises(InterruptedError):
                subject.download_model(path, report={}, cancelled=lambda: True,
                                       connect=lambda *args: self.fail("network after cancellation"))
            self.assertFalse(path.exists())

    def test_source_identity_checks_direct_parent_corpus_clean_tree_and_sanitized_git(self):
        calls, expected = [], "a" * 40
        answers = {
            ("rev-parse", "HEAD"): expected,
            ("rev-parse", "HEAD^1"): subject.PARENT,
            ("rev-parse", "HEAD^1^{tree}"): subject.PARENT_TREE,
            ("rev-parse", "HEAD^:carr-library/src"): subject.PRODUCT_SOURCE,
            ("rev-parse", "HEAD:carr-library/src"): subject.PRODUCT_SOURCE,
            ("rev-parse", "HEAD:carr-library/scripts/res09_quality_cases.py"): subject.CORPUS_BLOB,
            ("status", "--porcelain=v1", "--untracked-files=all", "--ignored=matching"): "",
            ("rev-parse", "HEAD^{tree}"): "b" * 40,
        }
        def run(argv, **kwargs):
            calls.append((argv, kwargs))
            operation = tuple(argv[argv.index("-C") + 2:])
            return type("Result", (), {"stdout": answers[operation].encode("utf-8") + b"\n", "stderr": b""})()
        with patch.dict(os.environ, {"GITHUB_SHA": expected, "GH_READ_TOKEN": "excluded",
                                     "GIT_CONFIG_COUNT": "9"}), \
                patch.object(subject.shutil, "which", return_value=sys.executable), \
                patch.object(subject.subprocess, "run", side_effect=run):
            self.assertEqual(subject.source_identity(), dict(commit=expected, tree="b" * 40, clean=True))
            answers[("rev-parse", "HEAD^1")] = "c" * 40
            with self.assertRaises(ValueError):
                subject.source_identity()
        self.assertTrue(calls)
        for argv, kwargs in calls:
            self.assertEqual(argv[0], sys.executable)
            self.assertIn("--no-replace-objects", argv)
            self.assertEqual(kwargs["timeout"], 20)
            self.assertNotIn("GH_READ_TOKEN", kwargs["env"])
            self.assertNotIn("GIT_CONFIG_COUNT", kwargs["env"])
            self.assertEqual(kwargs["env"]["GIT_NO_LAZY_FETCH"], "1")

    def test_complete_inert_observation_closes_every_source_and_model_reader_before_framing(self):
        actual_reader, streams = subject.authenticated_reader, []
        @contextmanager
        def reader(*args, **kwargs):
            with actual_reader(*args, **kwargs) as stream:
                streams.append(stream)
                yield stream
        emitter = subject.originals.emit_original
        emitted = []
        def emit(name, raw, output):
            self.assertTrue(streams and all(stream.closed for stream in streams))
            emitted.append((name, raw))
            return emitter(name, raw, output)
        with observer_scene() as scene, patch.object(subject, "authenticated_reader", reader), \
                patch.object(subject.originals, "emit_original", side_effect=emit):
            report = subject.observe(scene["work"], **scene["kwargs"])
            self.assertEqual(report["status"], "OBSERVED_NOT_EXECUTED")
            self.assertEqual(report["held_model"]["before"], row(scene["raw"]))
            self.assertEqual(report["held_model"]["after"], row(scene["raw"]))
            self.assertTrue(report["held_model"]["closed"])
            self.assertEqual(report["quality"], "NOT_ACCEPTED")
            self.assertEqual(report["model_inference"], "NOT_RUN")
            self.assertEqual(len(emitted), 16)
            for name, raw in emitted:
                self.assertEqual((scene["work"] / "observations" / name).read_bytes(), raw)
            frames = [json.loads(line.split(" ", 1)[1]) for line in scene["output"].getvalue().splitlines()]
            self.assertEqual(frames[-1]["kind"], "gguf-inspection-complete")
            self.assertEqual(frames[-1]["status"], "OBSERVED_NOT_EXECUTED")
        self.assertEqual(len(streams), 14)  # helper +12 fixed originals +model

    def test_original_parser_failure_keeps_partial_originals_and_closed_input_authority(self):
        primary = ValueError("actual original inert parser refusal")
        def fail(*args, **kwargs):
            raise primary
        with observer_scene() as scene:
            with self.assertRaises(ValueError) as caught:
                subject.observe(scene["work"], parser=fail, **scene["kwargs"])
            self.assertIs(caught.exception, primary)
            report = json.loads((scene["work"] / "observations/inspection.json").read_text("utf-8"))
            self.assertEqual(report["status"], "FAIL")
            self.assertTrue(report["held_model"]["closed"])
            self.assertNotIn("gguf-observation.json", report["originals"])
            self.assertEqual(len(report["originals"]), 12)
            self.assertEqual(report["error"]["message"], str(primary))
            self.assertIn('"status":"FAIL"', scene["output"].getvalue().splitlines()[-1])

    def test_preexisting_output_path_never_receives_new_observation_files(self):
        with observer_scene() as scene:
            scene["work"].mkdir()
            sentinel = scene["work"] / "existing.txt"
            sentinel.write_bytes(b"untouched")
            with self.assertRaisesRegex(ValueError, "fresh external"):
                subject.observe(scene["work"], **scene["kwargs"])
            self.assertEqual(list(scene["work"].iterdir()), [sentinel])
            self.assertEqual(sentinel.read_bytes(), b"untouched")

    def test_secondary_evidence_write_framing_and_source_errors_do_not_replace_first_failure(self):
        primary = ValueError("first parser error")
        def fail(*args, **kwargs):
            raise primary
        with observer_scene() as scene, \
                patch.object(subject, "write_original", side_effect=OSError("late retention")), \
                patch.object(subject.originals, "emit_original", side_effect=OSError("late framing")):
            calls = 0
            def source():
                nonlocal calls
                calls += 1
                if calls > 1:
                    raise OSError("late source")
                return dict(commit="a" * 40, tree="b" * 40, clean=True)
            options = dict(scene["kwargs"], source=source)
            with self.assertRaises(ValueError) as caught:
                subject.observe(scene["work"], parser=fail, **options)
            self.assertIs(caught.exception, primary)
            self.assertTrue(any("late source" in note for note in primary.__notes__))
            self.assertTrue(any("late retention" in note for note in primary.__notes__))
            self.assertTrue(any("late framing" in note for note in primary.__notes__))
            self.assertLessEqual(len(primary.__notes__), 32)

    def test_real_isolated_cli_help_exits_before_inputs_network_or_model_work(self):
        script = LIBRARY / "scripts/inspect_hymt3_gguf.py"
        bootstrap = ("import runpy,sys;from pathlib import Path;"
                     "p=Path(sys.argv[1]);sys.path.insert(0,str(p.parent));"
                     "sys.argv=[str(p),*sys.argv[2:]];runpy.run_path(str(p),run_name='__main__')")
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c",
                bootstrap, str(script), "--help"], cwd=folder, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10, check=False)
            self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
            self.assertIn(b"--output", result.stdout)
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_false_download_receipt_cannot_skip_actual_whole_file_hash_before_parser(self):
        called = []
        with observer_scene() as scene:
            original = scene["kwargs"]["acquire"]
            def acquire(path, **kwargs):
                original(path, **kwargs)
                path.write_bytes(b"X" * len(scene["raw"]))
            options = dict(scene["kwargs"], acquire=acquire)
            with self.assertRaisesRegex(ValueError, "whole input"):
                subject.observe(scene["work"], parser=lambda *args, **kwargs: called.append(True), **options)
            self.assertEqual(called, [])
            report = json.loads((scene["work"] / "observations/inspection.json").read_text("utf-8"))
            self.assertTrue(report["held_model"]["closed"])
            self.assertEqual(report["status"], "FAIL")
            self.assertNotIn("gguf-observation.json", report["originals"])


    def test_real_http_response_exact_length_auto_close_and_lengthless_eof_authenticate(self):
        raw = b"finite original HTTPResponse bytes\n" * 128
        for length in ("actual", None):
            with self.subTest(content_length=length), tempfile.TemporaryDirectory() as folder, \
                    model_constants(raw), local_server(raw, content_length=length,
                                                       observations=(events := [])) as (connect, requests):
                path, report = Path(folder) / "inert.gguf", {}
                subject.download_model(path, report=report, connect=connect)
                self.assertEqual(path.read_bytes(), raw)
                self.assertTrue(report["whole_file_authenticated"])
                self.assertEqual(report["sha256"], hashlib.sha256(raw).hexdigest())
                self.assertEqual(report["received_bytes"], len(raw))
                self.assertEqual(report["status"], "WHOLE_FILE_AUTHENTICATED")
            self.assertEqual(len(requests), 1)
            self.assertTrue(events and all(item["actual_http_response"] for item in events))
            self.assertEqual(sum(item["bytes"] for item in events), len(raw))
            self.assertEqual(events[-1]["bytes"], 0)
            self.assertTrue(events[-1]["after_closed"])
            self.assertEqual(events[-1]["transport_fileno"], -1)
            if length == "actual":
                final_data = next(item for item in reversed(events) if item["bytes"])
                self.assertTrue(final_data["after_closed"])
                self.assertEqual(final_data["remaining"], 0)
                self.assertEqual(final_data["transport_fileno"], -1)
                self.assertTrue(events[-1]["before_closed"])
            else:
                self.assertFalse(events[-1]["before_closed"])
                self.assertIsNone(events[-1]["remaining"])

    def test_real_http_response_short_excess_wrong_length_and_hash_refuse(self):
        raw = b"finite complete expected body"
        cases = (
            ("short-declared", raw[:-1], len(raw), "byte/SHA256"),
            ("short-until-eof", raw[:-1], None, "byte/SHA256"),
            ("excess-until-eof", raw + b"X", None, "exact byte bound"),
            ("wrong-declared-length", raw, len(raw) + 1, "wrong model size"),
            ("wrong-complete-hash", b"X" * len(raw), len(raw), "byte/SHA256"),
        )
        for label, body, length, message in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as folder, \
                    model_constants(raw), local_server(body, content_length=length,
                                                       observations=(events := [])) as (connect, requests):
                path, report = Path(folder) / "inert.gguf", {}
                with self.assertRaisesRegex(ValueError, message):
                    subject.download_model(path, report=report, connect=connect)
                self.assertEqual(report["status"], "FAIL")
                self.assertFalse(report["whole_file_authenticated"])
                self.assertNotIn("sha256", report)
                if label == "wrong-declared-length":
                    self.assertFalse(path.exists())
                    self.assertEqual(events, [])
                elif label.startswith("short"):
                    self.assertEqual(report["received_bytes"], len(raw) - 1)
                    self.assertEqual(events[-1]["bytes"], 0)
                    self.assertTrue(events[-1]["after_closed"])
                elif label == "excess-until-eof":
                    self.assertEqual(report["received_bytes"], len(raw) + 1)
                else:
                    self.assertEqual(report["received_bytes"], len(raw))
                    self.assertTrue(events[-1]["before_closed"])
            self.assertEqual(len(requests), 1)

    def test_real_closed_http_response_late_data_and_eof_keep_absolute_deadline(self):
        raw = b"finite actual response before deadline"
        for phase in ("data", "eof"):
            now, events, report = [0.0], [], {}
            def after_read(item):
                if item["after_closed"] and ((phase == "data" and item["bytes"] > 0)
                                             or (phase == "eof" and item["bytes"] == 0)):
                    now[0] = subject.ACQUIRE_SECONDS + 1.0
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as folder, \
                    model_constants(raw), local_server(raw, observations=events,
                                                       after_read=after_read) as (connect, requests):
                path = Path(folder) / "inert.gguf"
                with self.assertRaises(TimeoutError):
                    subject.download_model(path, report=report, clock=lambda: now[0], connect=connect)
                self.assertEqual(report["status"], "FAIL")
                self.assertFalse(report["whole_file_authenticated"])
                self.assertNotIn("sha256", report)
                admitted_prefix = sum(item["bytes"] for item in events[:-1])
                self.assertEqual(path.read_bytes(), raw[:admitted_prefix])
                self.assertEqual(report["received_bytes"], admitted_prefix)
            self.assertEqual(len(requests), 1)
            self.assertTrue(events[-1]["actual_http_response"] and events[-1]["after_closed"])
            self.assertEqual(events[-1]["transport_fileno"], -1)
            if phase == "eof":
                self.assertTrue(events[-1]["before_closed"])
                self.assertEqual(events[-1]["bytes"], 0)



if __name__ == "__main__":
    unittest.main(verbosity=2)
